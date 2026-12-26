const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

test("double clicks and a lost response reuse one submission ID", async () => {
  const elements = {};
  const element = id => elements[id] ??= {
    value: "visit", button: {}, querySelector() { return this.button; },
    addEventListener(type, fn) { this[type] = fn; }, replaceChildren() {}
  };
  const calls = [];
  let release;
  const waiting = new Promise(resolve => { release = resolve; });
  const request = async (path, data) => {
    calls.push(data);
    if (calls.length === 1) {
      await waiting;
      throw new Error("Connection interrupted");
    }
    return {run: "saved"};
  };
  let generated = 0;
  const context = {
    element, request, document: {addEventListener() {}}, overview: element("overview"),
    projectPicker: element("project"), sessionPicker: element("session"),
    crypto: {randomUUID: () => String(++generated).padStart(32, "0")},
    load: async (_, selected) => { element("run").value = selected.run; }
  };
  runInNewContext(readFileSync("bountyboy/dashboard_assets/reviews.js", "utf8"), context);
  const submit = () => context.submitReview("/run", {project: "alpha"}, element("run-form"));
  const first = submit();
  await submit();
  assert.equal(calls.length, 1);
  release();
  await first;
  await submit();
  assert.equal(calls.length, 2);
  assert.equal(calls[0].submission, calls[1].submission);
  assert.equal(generated, 1);
  assert.equal(element("run").value, "saved");
});
