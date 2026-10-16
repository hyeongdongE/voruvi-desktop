"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.join(__dirname, "../..");
const schema = JSON.parse(fs.readFileSync(path.join(root,
  "web_control_plane/assets/manifest.schema.json"), "utf8"));
const manifestPath = path.join(root, "web_control_plane/static/assets/manifest.json");
const manifest = JSON.parse(fs.readFileSync(manifestPath, "utf8"));

test("asset manifest v1 requires provenance, licensing, integrity, and byte metadata", () => {
  assert.equal(schema.properties.schema_version.const, 1);
  const required = new Set(schema.$defs.asset.required);
  for (const field of ["source_url", "author", "license_id", "license_url",
    "commercial_use_allowed", "redistribution_allowed", "bundled_web_delivery_allowed",
    "attribution_required", "runtime_dependency", "file", "sha256", "bytes"])
    assert.ok(required.has(field), `missing ${field}`);
  assert.deepEqual(schema.$defs.asset.properties.type.enum,
    ["human", "animation", "furniture", "material", "illustration"]);
  assert.match(schema.$defs.asset.properties.file.pattern, /humans/);
});

test("production static allowlist does not expose the staging schema or arbitrary assets", () => {
  const server = fs.readFileSync(path.join(root, "web_control_plane/server.py"), "utf8");
  assert.doesNotMatch(server, /manifest\.schema\.json/);
  assert.doesNotMatch(server, /static\/assets.*glob|rglob\(/);
});

test("fixture scenarios are test-only and not reachable from the production allowlist", () => {
  const fixture = fs.readFileSync(path.join(__dirname, "office_2d_slice_fixture.js"), "utf8");
  const page = fs.readFileSync(path.join(__dirname, "office_2d_slice_fixture.html"), "utf8");
  const server = fs.readFileSync(path.join(root, "web_control_plane/server.py"), "utf8");
  assert.match(page, /실제 회사 상태 아님/);
  assert.match(fixture, /fixture_runtime_assignment/);
  assert.doesNotMatch(server, /office_2d_slice_fixture/);
});

test("production visual assets are local, license-recorded, hash-pinned, and individually bounded", () => {
  assert.equal(manifest.schema_version, 1);
  assert.equal(manifest.assets.length, 12);
  const files = new Set(manifest.assets.map(asset => asset.file));
  assert.deepEqual([...files].sort(), ["office-2d/engineering-background-v1.png",
    "office-2d/rowan-seated-idle-v1.png", "office-2d/dae-seated-work-v1.png",
    "office-2d/iris-seated-idle-v1.png", "office-2d/rowan-standing-idle-v1.png",
    "office-2d/rowan-walk-a-v1.png", "office-2d/rowan-walk-b-v1.png",
    "office-2d/rowan-seated-work-v1.png", "office-2d/dae-seated-idle-v1.png",
    "office-2d/task-folder-v1.png", "office-2d/engineering-background-v1.webp",
    "office-2d/engineering-actors-atlas-v1.webp"].sort());
  const crypto = require("node:crypto");
  for (const asset of manifest.assets) {
    assert.ok(["CC0-1.0", "OPENAI-TERMS-OUTPUT"].includes(asset.license_id));
    assert.equal(asset.runtime_dependency, false);
    assert.equal(asset.bundled_web_delivery_allowed, true);
    const local = path.join(root, "web_control_plane/static/assets", asset.file);
    const bytes = fs.readFileSync(local);
    assert.equal(bytes.length, asset.bytes);
    assert.equal(crypto.createHash("sha256").update(bytes).digest("hex"), asset.sha256);
    assert.ok(bytes.length <= 4 * 1024 * 1024);
  }
});

test("2D runtime URLs remain fixed local allowlist entries", () => {
  const server = fs.readFileSync(path.join(root, "web_control_plane/server.py"), "utf8");
  assert.doesNotMatch(server, /assets\/humans|assets\/materials|office-2_5d|vendor\/three/);
  for (const file of ["engineering-background-v1.png", "rowan-seated-idle-v1.png",
    "dae-seated-work-v1.png", "iris-seated-idle-v1.png", "rowan-standing-idle-v1.png",
    "rowan-walk-a-v1.png", "rowan-walk-b-v1.png", "rowan-seated-work-v1.png",
    "dae-seated-idle-v1.png", "task-folder-v1.png"])
    assert.match(server, new RegExp(file.replace(".", "\\.")));
  for (const file of ["engineering-background-v1.webp", "engineering-actors-atlas-v1.webp"])
    assert.match(server, new RegExp(file.replace(".", "\\.")));
  assert.doesNotMatch(server, /static\/assets.*(?:glob|rglob)/);
});
