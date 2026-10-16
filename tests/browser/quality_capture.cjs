"use strict";

// One bounded Chromium process per QA execution. This writes evidence only;
// Company/Harness own the Project, Task, Artifact, Review, and Gate decisions.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { chromium } = require("playwright");
const AxeBuilder = require("@axe-core/playwright").default;

function sha256(data) {
  return crypto.createHash("sha256").update(data).digest("hex");
}

function fail(message) {
  throw new Error(message);
}

function classifyErrors(errors, expected, baseUrl) {
  // Keep every raw error in evidence. Only exact, explicitly planned HTTP
  // rejection journeys count as expected, and each must actually occur.
  const localPath = url => {
    try { const parsed = new URL(url); return parsed.origin === new URL(baseUrl).origin ? parsed.pathname : null; }
    catch (_) { return null; }
  };
  const matches = (error, spec) => error.type === "HTTP_ERROR" &&
    error.method === spec.method && localPath(error.url) === spec.path && error.status === spec.status;
  const expectedResponses = errors.filter(error => expected.some(spec => matches(error, spec)));
  const missing = expected.filter(spec => errors.filter(error => matches(error, spec)).length !== spec.count);
  const unexpected = errors.filter(error => {
    if (expectedResponses.includes(error)) return false;
    // Chromium's resource console message is expected only with a recorded
    // matching HTTP response. An arbitrary console error is never ignored.
    return !(error.type === "CONSOLE_ERROR" && expectedResponses.some(response =>
      error.url === response.url && new RegExp(
        `^Failed to load resource: the server responded with a status of ${response.status} \\([^)]*\\)$`
      ).test(error.message)));
  });
  return { passed: missing.length === 0 && unexpected.length === 0,
    expected_responses: expectedResponses, missing_or_wrong_count: missing, unexpected };
}

async function applyAction(page, action) {
  const locator = page.locator(action.selector);
  if (action.kind === "click") await locator.click({ timeout: 10000 });
  else if (action.kind === "fill") await locator.fill(action.value, { timeout: 10000 });
  else if (action.kind === "press") await locator.press(action.value, { timeout: 10000 });
  else fail(`unsupported interaction: ${action.kind}`);
}

async function capture(browser, baseUrl, item, index, outputDir) {
  const context = await browser.newContext({
    viewport: { width: item.viewport.width, height: item.viewport.height },
    deviceScaleFactor: 1,
    isMobile: item.viewport.name === "MOBILE" || item.viewport.name === "SMALL_MOBILE",
    hasTouch: item.viewport.name === "MOBILE" || item.viewport.name === "SMALL_MOBILE",
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", error => errors.push({ type: "PAGE_ERROR", message: error.message }));
  page.on("console", message => {
    if (message.type() === "error") errors.push({ type: "CONSOLE_ERROR", message: message.text(),
      url: message.location().url || null });
  });
  page.on("requestfailed", request => errors.push({
    type: "REQUEST_FAILED", url: request.url(), message: request.failure()?.errorText || "failed",
  }));
  page.on("response", response => {
    if (response.status() >= 400) errors.push({
      type: "HTTP_ERROR", url: response.url(), status: response.status(),
      method: response.request().method(),
    });
  });
  try {
    const url = new URL(item.route, baseUrl);
    if (url.origin !== new URL(baseUrl).origin) fail("route escaped local app origin");
    const response = await page.goto(url.toString(), {
      waitUntil: "domcontentloaded", timeout: 15000,
    });
    if (!response || response.status() >= 400) fail(`navigation failed: ${response?.status() || "none"}`);
    if (item.ready_selector) await page.locator(item.ready_selector).waitFor({ timeout: 10000 });
    for (const action of item.actions) await applyAction(page, action);
    for (const selector of item.required_visible) {
      const required = page.locator(selector).first();
      // An interaction may complete before the app's async response renders.
      // Wait for the observable state, then record a deterministic failure.
      const visible = await required.waitFor({ state: "visible", timeout: 10000 })
        .then(() => true, () => false);
      if (!visible) {
        errors.push({ type: "REQUIRED_ELEMENT_MISSING", selector });
      }
    }
    // Mobile emulation can expand window.innerWidth to fit an over-wide page.
    // Compare against the *requested physical viewport* or the defect hides.
    const layout = await page.evaluate(targetWidth => ({
      document_width: document.documentElement.scrollWidth,
      layout_viewport_width: window.innerWidth,
      viewport_width: targetWidth,
      horizontal_overflow: document.documentElement.scrollWidth > targetWidth + 1,
    }), item.viewport.width);
    const interactionState = await page.evaluate(() => ({
      active_element_id: document.activeElement?.id || null,
      active_element_tag: document.activeElement?.tagName?.toLowerCase() || null,
      active_element_text: document.activeElement?.textContent?.trim().slice(0, 120) || null,
      live_status_announced: [...document.querySelectorAll('[role="status"], [aria-live]')]
        .some(node => Boolean(node.textContent?.trim())),
    }));
    if (item.focus_selector) {
      const focusTarget = page.locator(item.focus_selector).first();
      const focused = await focusTarget.evaluate(node => document.activeElement === node)
        .catch(() => false);
      interactionState.required_focus_selector = item.focus_selector;
      interactionState.required_focus_pass = focused;
      if (!focused) errors.push({ type: "REQUIRED_FOCUS_MISSING", selector: item.focus_selector });
    }
    const screenshot = `capture_${String(index).padStart(3, "0")}_${item.viewport.name}_${item.state}.png`;
    const screenshotPath = path.join(outputDir, screenshot);
    await page.screenshot({ path: screenshotPath, fullPage: true, timeout: 15000 });
    const finalUrl = page.url();
    const finalRoute = new URL(finalUrl).hash || new URL(finalUrl).pathname;
    const axe = await new AxeBuilder({ page }).analyze();
    const violations = axe.violations.map(issue => ({
      id: issue.id, impact: issue.impact, description: issue.description,
      nodes: issue.nodes.slice(0, 20).map(node => ({ target: node.target, summary: node.failureSummary })),
    }));
    if (item.state === "LOADING") {
      // Capture the real in-flight UI first; let its real request finish before
      // closing the browser context so teardown is not a fabricated failure.
      await page.waitForLoadState("networkidle", { timeout: 10000 });
    }
    const errorAssessment = classifyErrors(errors, item.expected_http_errors || [], baseUrl);
    return {
      route: item.route, screen: item.screen, state: item.state, viewport: item.viewport,
      entry_url: url.toString(), url: finalUrl, final_route: finalRoute,
      title: await page.title(),
      screenshot, screenshot_sha256: sha256(fs.readFileSync(screenshotPath)),
      layout, interaction_state: interactionState, errors, accessibility: { violations },
      expected_http_error_assessment: errorAssessment,
      functional_pass: errorAssessment.passed,
      responsive_pass: !layout.horizontal_overflow,
      accessibility_pass: violations.length === 0,
    };
  } finally {
    await context.close();
  }
}

async function main() {
  if (process.argv.length !== 4) fail("usage: quality_capture.cjs PLAN_JSON OUTPUT_DIR");
  const planPath = path.resolve(process.argv[2]);
  const outputDir = path.resolve(process.argv[3]);
  const planBytes = fs.readFileSync(planPath);
  const plan = JSON.parse(planBytes.toString("utf8"));
  if (!plan.base_url || !Array.isArray(plan.captures) || !plan.captures.length) fail("invalid QA plan");
  const parsed = new URL(plan.base_url);
  if (parsed.protocol !== "http:" || parsed.hostname !== "127.0.0.1") fail("browser QA requires loopback HTTP");
  const browser = await chromium.launch({ headless: true, timeout: 15000 });
  try {
    const captures = [];
    for (let index = 0; index < plan.captures.length; index++) {
      try {
        captures.push(await capture(browser, plan.base_url, plan.captures[index], index, outputDir));
      } catch (error) {
        captures.push({ route: plan.captures[index].route, screen: plan.captures[index].screen,
          state: plan.captures[index].state,
          viewport: plan.captures[index].viewport, capture_error: String(error),
          functional_pass: false, responsive_pass: false, accessibility_pass: false });
      }
    }
    const result = {
      schema_version: 1, plan_sha256: sha256(planBytes),
      browser: "chromium", browser_version: browser.version(),
      captured_at: new Date().toISOString(), captures,
    };
    fs.writeFileSync(path.join(outputDir, "browser-result.json"), JSON.stringify(result, null, 2), { flag: "wx", mode: 0o600 });
    console.log(JSON.stringify({ result_path: path.join(outputDir, "browser-result.json"), capture_count: captures.length }));
  } finally {
    await browser.close();
  }
}

if (require.main === module) {
  main().catch(error => { console.error(String(error)); process.exitCode = 1; });
}
module.exports = { classifyErrors };
