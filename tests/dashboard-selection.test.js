// Run with node --test tests/dashboard-selection.test.js.
const test = require("node:test");
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { runInNewContext } = require("node:vm");
const { setImmediate: tick } = require("node:timers/promises");

test("a delayed session response cannot replace the new project review", async () => {
  const elements = {};
  for (const id of ["project", "session", "run", "message", "overview"]) {
    elements[id] = {
      id,
      options: [],
      replaceChildren() {
        this.value = "";
        this.options = [];
        this.html = "";
      },
      set innerHTML(html) {
        this.html = html;
        this.options = html ? [html] : [];
        this.value = html;
      },
      addEventListener(type, callback) {
        this[type] = callback;
      }
    };
  }
  let release;
  const delayed = new Promise(resolve => { release = resolve; });
  const fetch = async path => {
    const url = new URL(path, "http://localhost");
    const project = url.searchParams.get("project");
    const bodies = {
      "/projects": "first",
      "/sessions": project === "first" ? delayed : "visit",
      "/runs": project + "-run",
      "/review": project + "-review"
    };
    // Ignore abort deliberately to exercise the generation check.
    return {ok: true, text: async () => bodies[url.pathname]};
  };
  runInNewContext(readFileSync("bountyboy/dashboard_assets/dashboard.js", "utf8"), {
    document: {getElementById: id => elements[id]},
    sessionStorage: {getItem: () => "test"},
    location: {hash: ""},
    AbortController, URLSearchParams, fetch
  });
  await tick();
  assert.equal(elements.message.textContent, "Loading sessions…");
  elements.project.value = "second";
  elements.project.change();
  await tick();
  assert.equal(elements.overview.html, "second-review");
  release("visit");
  await tick();
  assert.equal(elements.run.value, "second-run");
  assert.equal(elements.overview.html, "second-review");
});

test("result filtering keeps each decision and its explanation together", async () => {
  const rows = ["TRUE", "TRUE", "UNKNOWN", "UNKNOWN", "FALSE", "FALSE"].map(result => ({
    dataset: {result}
  }));
  const empty = {};
  const overview = {
    addEventListener(type, handler) { this[type] = handler; },
    querySelectorAll(selector) {
      assert.equal(selector, "#actions tbody tr");
      return rows;
    },
    replaceChildren() {}
  };
  const select = {addEventListener() {}, replaceChildren() {}};
  const elements = {overview, "empty-results": empty, message: {}};
  runInNewContext(readFileSync("bountyboy/dashboard_assets/dashboard.js", "utf8"), {
    document: {getElementById: id => elements[id] || select},
    location: {hash: ""}, AbortController, URLSearchParams,
    sessionStorage: {getItem: () => "test"},
    fetch: async () => ({ok: false, text: async () => "Unavailable"})
  });
  await tick();
  const filter = value => overview.change({target: {id: "result-filter", value}});
  filter("UNKNOWN");
  assert.deepEqual(rows.map(row => row.hidden), [true, true, false, false, true, true]);
  assert.equal(empty.hidden, true);
  filter("");
  assert.ok(rows.every(row => !row.hidden));
});
