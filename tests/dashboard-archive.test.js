const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

test("report preview requires replacement approval and clears on selection change", async () => {
  const elements = {};
  const element = id => elements[id] ??= {
    value: "", lastChild: {}, addEventListener(type, callback) { this[type] = callback; },
    replaceChildren() {}
  };
  const projectPicker = element("project");
  const sessionPicker = element("session");
  const savedPicker = element("run");
  projectPicker.value = "alpha";
  sessionPicker.value = "first";
  savedPicker.value = "original";
  element("report-name").value = "first";
  element("report-format").value = "both";
  const preview = {name: "first", existing: ["first.md"], revision: "abc",
    documents: {md: "<b>Text</b>", json: "{}"}};
  let release;
  const delayed = new Promise(resolve => { release = resolve; });
  let slow = false;
  const requests = [];
  runInNewContext(readFileSync("bountyboy/dashboard_assets/archive.js", "utf8"), {
    element, projectPicker, sessionPicker, savedPicker, URLSearchParams,
    document: {addEventListener() {}}, selection: () => ({project: "alpha", session: "first"}),
    sessionStorage: {getItem: () => "test"},
    fetch: async () => ({ok: true, json: async () => slow ? delayed : preview}),
    request: async (path, data) => { requests.push(data); return {files: ["first.md", "first.json"]}; }
  });
  const open = () => element("report-form").submit({preventDefault() {}});
  await open();
  assert.equal(element("markdown-preview").textContent, "<b>Text</b>");
  assert.equal(element("export").disabled, true);
  element("replace-report").checked = true;
  element("replace-report").onchange();
  assert.equal(element("export").disabled, false);
  await element("export").onclick();
  assert.equal(requests[0].replace, true);
  assert.equal(requests[0].run, "original");
  slow = true;
  const pending = open();
  savedPicker.value = "second";
  savedPicker.change();
  release(preview);
  await pending;
  assert.equal(element("report-preview").hidden, true);
  assert.equal(element("markdown-preview").textContent, "");
  assert.equal(element("replace-report").checked, false);
});
