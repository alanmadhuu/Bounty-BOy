const test = require("node:test");
const assert = require("node:assert/strict");
const {readFileSync} = require("node:fs");
const {runInNewContext} = require("node:vm");

test("live mapping discards old project data and submits explicit source pairs", async () => {
  const nodes = {};
  function element(id) {
    return nodes[id] ??= {
      value: "", open: true, children: [], elements: {version: {}, reference: {}, old: {}, new: {}},
      addEventListener(type, fn) { this[type] = fn; },
      querySelectorAll() { return []; },
      querySelector() { return {}; },
      replaceChildren() { this.children = []; },
      append(...items) { this.children.push(...items); },
      reset() {}
    };
  }
  let owner = {project: "alpha", session: "visit"};
  let release;
  const delayed = new Promise(resolve => { release = resolve; });
  const requests = [];
  const data = {project: "beta", session_id: "visit", context: {}, role: "member",
    actions: [], skipped: [], possible_overlaps: [], captures: []};
  for (const name of ["old", "new"]) {
    element("resolve-form").elements[name] = {options: [], replaceChildren() {}, add() {}};
  }
  const document = {addEventListener() {}};
  runInNewContext(readFileSync("bountyboy/dashboard_assets/mapping.js", "utf8"), {
    element, document, projectPicker: element("project"), sessionPicker: element("session"),
    selection: () => owner, URLSearchParams, Option: class {},
    sessionStorage: {getItem: () => "test"},
    fetch: async () => ({ok: true, json: async () => owner.project === "alpha" ? delayed : data}),
    request: async (path, payload) => { requests.push([path, payload]); return {saved: true}; },
    FormData: class {
      *[Symbol.iterator]() { yield* Object.entries({action: "1", version: "2.0", applicable: "true"}); }
      getAll() { return ["1/1", "2/1"]; }
      has() { return true; }
    }
  });
  element("session").value = "visit";
  const first = element("live").toggle();
  owner = {project: "beta", session: "visit"};
  await element("project").change();
  release({...data, project: "alpha"});
  await first;
  assert.match(element("live-context").textContent, /^beta/);
  await element("map-form").submit({preventDefault() {}});
  assert.deepEqual(JSON.parse(JSON.stringify(requests)), [["/map", {
    project: "beta", session: "visit", action: 1, applicable: true, version: "2.0",
    sources: [[1, 1], [2, 1]], group: true
  }]]);
});
