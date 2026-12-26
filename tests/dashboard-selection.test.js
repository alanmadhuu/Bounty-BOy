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
