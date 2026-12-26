const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");
const {setImmediate: tick} = require("node:timers/promises");

test("switching projects discards a delayed preview using its original owner", async () => {
  const elements = {};
  const element = id => elements[id] ??= {
    value: "", hidden: false, button: {},
    addEventListener(type, callback) { this[type] = callback; },
    querySelector() { return this.button; },
    replaceChildren() {},
    reset() {}
  };
  element("project").value = "alpha";
  element("session").value = "visit";
  let release;
  const delayed = new Promise(resolve => { release = resolve; });
  const calls = [];
  const fetch = async (path, options) => {
    calls.push([path, options]);
    return {ok: true, text: async () => "https://demo.test", json: async () => path === "/preview" ? delayed : {}};
  };
  runInNewContext(readFileSync("bountyboy/dashboard_assets/imports.js", "utf8"), {
    document: {getElementById: element, addEventListener() {}},
    sessionStorage: {getItem: () => "test"},
    URLSearchParams, fetch,
    FormData: class {
      get(name) { return name === "file" ? {} : "/settings=settings"; }
    }
  });
  const request = element("upload").submit({preventDefault() {}});
  await tick();
  element("project").value = "beta";
  await element("project").change();
  release({reference: "late", accepted: 1, records: [], issues: []});
  await request;
  assert.equal(element("preview").hidden, true);
  assert.equal(element("upload").hidden, false);
  assert.equal(calls[0][1].headers["X-Project"], "alpha");
  assert.equal(calls.at(-1)[0], "/cancel");
  assert.deepEqual(JSON.parse(calls.at(-1)[1].body), {project: "alpha", session: "visit", reference: "late"});
  assert.equal(calls.some(([path]) => path === "/save"), false);
});
