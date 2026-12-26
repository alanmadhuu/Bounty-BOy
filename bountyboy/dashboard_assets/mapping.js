"use strict";

const livePanel = element("live");
const liveStatus = element("live-status");
const liveContent = element("live-content");
const evidenceSource = element("evidence-source");
const mapForm = element("map-form");
let liveRevision = 0;
let liveData;

function choice(container, type, name, value, description) {
  const label = document.createElement("label");
  label.className = "choice";
  const input = document.createElement("input");
  Object.assign(input, {type, name, value});
  if (type === "radio") input.required = true;
  label.append(input, document.createTextNode(description));
  container.append(label);
  return input;
}

function option(container, value, label) {
  container.add(new Option(label, value));
}

function renderLive(data, selectedSource) {
  liveData = data;
  const actions = element("actions-list");
  const captures = element("captures-list");
  const evidence = element("live-evidence");
  const resolve = element("resolve-form");
  for (const node of [actions, captures, evidence, evidenceSource, element("outputs"),
                      resolve.elements.old, resolve.elements.new]) node.replaceChildren();
  element("live-context").textContent = [data.project, data.session_id, data.role,
    data.context.build, data.context.environment].filter(Boolean).join(" · ");
  element("skipped-list").textContent = data.skipped.length ? "Skipped · " + data.skipped.join(", ") : "";
  element("overlaps").textContent = data.possible_overlaps.length ?
    "Possible overlaps · " + data.possible_overlaps.map(group => group.map(pair => pair.join("/")).join(", ")).join(" · ") : "";
  for (const action of data.actions) {
    const state = action.applicable === null ? "Undecided" : action.applicable ? "Applicable" : "Outside scope";
    const refs = action.sources.map(pair => pair.join("/")).join(", ") || "Missing capture";
    choice(actions, "radio", "action", action.action_id, action.action_id + " · " + action.note + " · " + state + " · " + refs);
  }
  if (!data.actions.length) actions.textContent = "No visited actions.";
  for (const capture of data.captures) {
    const ref = capture.import_id + "/" + capture.position;
    const owner = capture.action_id === null ? "Unmapped" : "Action " + capture.action_id;
    const description = [ref, capture.method, capture.origin, capture.route, capture.status ?? "No status",
      owner, capture.app_version, capture.cases.join(", ")].filter(Boolean).join(" · ");
    const input = choice(captures, "checkbox", "sources", ref, description);
    input.disabled = capture.route === "unlabeled";
    if (capture.action_id !== null) option(evidenceSource, ref, ref + " · " + owner + " · " + capture.route);
    for (const item of capture.evidence) {
      const row = document.createElement("li");
      const history = item.replacement_id ? "Superseded by " + item.replacement_id + " · " + item.reviewer + " · " + item.rationale : "";
      const verified = item.kind === "test" ? (item.output_verified ? "Verified output" : "Unverified output") : "";
      row.textContent = [item.id, ref, item.source_label, item.summary, item.app_version, item.case_id,
        item.outcome, item.build, item.environment, item.role, verified, history].filter(Boolean).join(" · ");
      evidence.append(row);
      if (item.output_verified && !item.replacement_id) {
        for (const select of [resolve.elements.old, resolve.elements.new]) {
          option(select, item.id, item.id + " · " + item.case_id + " · " + item.outcome);
        }
      }
    }
  }
  if (!data.captures.length) captures.textContent = "No imported captures.";
  if (!evidence.children.length) evidence.textContent = "No attached evidence.";
  resolve.hidden = resolve.elements.old.options.length < 2;
  for (const select of [resolve.elements.old, resolve.elements.new]) {
    select.add(new Option("Choose…", ""), 0);
    select.value = "";
  }
  for (const id of ["cases-form", "document-form", "result-form"]) element(id).hidden = !evidenceSource.value;
  evidenceSource.disabled = !evidenceSource.value;
  if (selectedSource && data.captures.some(c => c.action_id !== null &&
      c.import_id + "/" + c.position === selectedSource)) evidenceSource.value = selectedSource;
  evidenceSource.onchange();
  liveContent.hidden = false;
}

evidenceSource.onchange = () => {
  const capture = liveData.captures.find(c => c.import_id + "/" + c.position === evidenceSource.value);
  element("document-form").elements.version.value = capture?.app_version || "";
  const outputs = element("outputs");
  outputs.replaceChildren();
  for (const ref of capture?.outputs || []) outputs.append(new Option(ref));
  element("result-form").elements.reference.value = "";
};

mapForm.addEventListener("change", event => {
  if (event.target.name !== "action") return;
  const action = liveData.actions.find(a => a.action_id === Number(event.target.value));
  mapForm.elements.applicable.value = action.applicable === null ? "" : String(action.applicable);
  mapForm.elements.group.checked = false;
  const linked = liveData.captures.find(c => c.action_id === action.action_id);
  mapForm.elements.version.value = linked?.app_version || "";
  for (const source of element("captures-list").querySelectorAll("input")) source.checked = false;
});

async function loadLive(selectedSource = "") {
  const current = ++liveRevision;
  if (typeof selectedSource !== "string") selectedSource = "";
  liveContent.hidden = true;
  livePanel.hidden = !sessionPicker.value;
  liveStatus.textContent = "";
  liveData = null;
  for (const id of ["actions-list", "captures-list", "live-evidence", "evidence-source", "outputs"]) {
    element(id).replaceChildren();
  }
  for (const form of livePanel.querySelectorAll("form")) form.reset();
  if (livePanel.hidden || !livePanel.open) return;
  liveStatus.textContent = "Loading session…";
  try {
    const params = new URLSearchParams(selection());
    const response = await fetch("/live?" + params, {
      headers: {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""}
    });
    if (!response.ok) throw new Error(await response.text());
    const data = await response.json();
    if (current !== liveRevision) return;
    renderLive(data, selectedSource);
    liveStatus.textContent = "";
  } catch (error) {
    if (current === liveRevision) liveStatus.textContent = error.message;
  }
}

livePanel.addEventListener("toggle", loadLive);
document.addEventListener("selection-ready", loadLive);
document.addEventListener("import-saved", loadLive);
for (const picker of [projectPicker, sessionPicker]) picker.addEventListener("change", loadLive);

for (const path of ["map", "context", "cases", "document", "result", "resolve"]) {
  const form = element(path + "-form");
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const current = liveRevision;
    const fields = new FormData(form);
    const data = {...selection(), ...Object.fromEntries(fields)};
    if (path === "map") {
      data.action = Number(data.action);
      data.applicable = data.applicable === "true";
      data.sources = fields.getAll("sources").map(value => value.split("/").map(Number));
      data.group = fields.has("group");
    } else if (path === "resolve") {
      data.old = Number(data.old);
      data.new = Number(data.new);
    } else if (path !== "context") {
      data.source = evidenceSource.value.split("/").map(Number);
      if (path === "cases") data.cases = data.cases.split(/\s+/).filter(Boolean);
    }
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      const result = await request("/" + path, data);
      if (current !== liveRevision) return;
      await loadLive(evidenceSource.value);
      if (liveRevision === current + 1) {
        liveStatus.textContent = result.evidence_id ? "Evidence " + result.evidence_id + " saved." : "Session updated.";
      }
    } catch (error) {
      if (current === liveRevision) liveStatus.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}
