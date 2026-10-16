"use strict";
const test = require("node:test");
const assert = require("node:assert/strict");
const { classifyErrors } = require("./quality_capture.cjs");
const base = "http://127.0.0.1:1234";
const expected = [{method:"POST", path:"/auth/login", status:401, count:1}];
const response = {type:"HTTP_ERROR", method:"POST", url:base+"/auth/login", status:401};
test("exact planned rejection preserves response and passes; missing/duplicate responses fail", () => {
  const result = classifyErrors([response], expected, base);
  assert.equal(result.passed, true);
  assert.deepEqual(result.expected_responses, [response]);
  assert.equal(classifyErrors([], expected, base).passed, false);
  assert.equal(classifyErrors([response, response], expected, base).passed, false);
  assert.equal(classifyErrors([response], [], base).passed, false);
});
test("wrong origin/path/method/status and arbitrary console errors are not excused", () => {
  for (const altered of [{url:"http://example.org/auth/login"}, {url:base+"/projects"},
      {method:"GET"}, {status:500}]) {
    assert.equal(classifyErrors([{...response,...altered}], expected, base).passed, false);
  }
  assert.equal(classifyErrors([response,{type:"CONSOLE_ERROR",url:response.url,message:"Application crashed"}],
    expected, base).passed, false);
  assert.equal(classifyErrors([response,{type:"REQUIRED_ELEMENT_MISSING",selector:".error"}],
    expected, base).passed, false);
});
test("resource console message needs exact observed response, URL and status", () => {
  const consoleError = {type:"CONSOLE_ERROR",url:response.url,
    message:"Failed to load resource: the server responded with a status of 401 (Unauthorized)"};
  assert.equal(classifyErrors([response,consoleError], expected, base).passed, true);
  assert.equal(classifyErrors([consoleError], expected, base).passed, false);
  assert.equal(classifyErrors([response,{...consoleError,url:base+"/projects"}], expected, base).passed, false);
  assert.equal(classifyErrors([response,{...consoleError,message:"Failed to load resource: the server responded with a status of 500 (Error)"}], expected, base).passed, false);
});
