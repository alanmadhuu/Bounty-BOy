"use strict";

const element = id => document.getElementById(id);
const projectPicker = element("project");
const sessionPicker = element("session");
const feedback = element("feedback");
const upload = element("upload");
const panel = element("preview");
let pending = null;
let revision = 0;
let page = 0;
let rows = [];

function selection() {
  return {project: projectPicker.value, session: sessionPicker.value};
}

async function request(path, data, file) {
  const headers = {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""};
  if (file) {
    headers["Content-Type"] = "application/xml";
    headers["X-Project"] = data.project;
    headers["X-Session"] = data.session;
    headers["X-Routes"] = encodeURIComponent(data.routes);
  } else {
    headers["Content-Type"] = "application/json";
  }
  const response = await fetch(path, {method: "POST", headers, body: file || JSON.stringify(data)});
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function clearPreview() {
  revision++;
  const old = pending;
  pending = null;
  rows = [];
  panel.hidden = true;
  element("records").replaceChildren();
  upload.reset();
  upload.hidden = false;
  upload.querySelector("button").disabled = false;
  if (old) request("/cancel", old).catch(() => {});
}

async function changed() {
  clearPreview();
  element("session-form").reset();
  feedback.textContent = "";
  element("new-session").hidden = !projectPicker.value;
  element("import").hidden = !sessionPicker.value;
  element("scope").textContent = "";
  upload.querySelector("button").disabled = true;
  if (!sessionPicker.value) return;
  const current = revision;
  const params = new URLSearchParams({project: projectPicker.value});
  try {
    const response = await fetch("/scope?" + params, {
      headers: {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""}
    });
    const scope = await response.text();
    if (current === revision) {
      element("scope").textContent = response.ok ? "Authorized origins · " + scope : scope;
      upload.querySelector("button").disabled = !response.ok;
    }
  } catch {
    if (current === revision) feedback.textContent = "Scope unavailable.";
  }
}

document.addEventListener("selection-ready", changed);
for (const picker of [projectPicker, sessionPicker]) picker.addEventListener("change", changed);

for (const [id, path] of [["create", "/create"], ["session-form", "/session"]]) {
  const form = element(id);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(form));
    if (path === "/session") data.project = projectPicker.value;
    const current = revision;
    const button = form.querySelector("button");
    button.disabled = true;
    try {
      await request(path, data);
      if (current !== revision) return;
      form.reset();
      form.closest("details").open = false;
      await load(path === "/create" ? 0 : 1, data);
      feedback.textContent = path === "/create" ? "Project created." : "Session created.";
    } catch (error) {
      if (current === revision) feedback.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  });
}

function renderPage() {
  const body = element("records");
  body.replaceChildren();
  const start = page * 50;
  for (const item of rows.slice(start, start + 50)) {
    const row = body.insertRow();
    for (const value of [item.position, item.origin, item.method, item.route, item.status ?? item.reason]) {
      row.insertCell().textContent = value ?? "—";
    }
  }
  element("page").textContent = rows.length ? (start + 1) + "–" + Math.min(rows.length, start + 50) + " of " + rows.length : "";
  element("previous").disabled = page === 0;
  element("next").disabled = start + 50 >= rows.length;
}

element("previous").onclick = () => { page--; renderPage(); };
element("next").onclick = () => { page++; renderPage(); };
upload.addEventListener("submit", async event => {
  event.preventDefault();
  const fields = new FormData(upload);
  const data = {...selection(), routes: fields.get("routes")};
  const current = ++revision;
  upload.querySelector("button").disabled = true;
  feedback.textContent = "Reading XML…";
  try {
    const preview = await request("/preview", data, fields.get("file"));
    const reference = {project: data.project, session: data.session, reference: preview.reference};
    if (current !== revision) {
      if (preview.reference) request("/cancel", reference).catch(() => {});
      return;
    }
    pending = preview.reference ? reference : null;
    rows = [...preview.records, ...preview.issues].sort((a, b) => a.position - b.position);
    page = 0;
    renderPage();
    element("counts").textContent = data.project + " / " + data.session + " · " +
      preview.accepted + " accepted · " + preview.excluded + " excluded · " + preview.unreadable + " unreadable";
    element("save").disabled = !pending;
    upload.reset();
    upload.hidden = true;
    panel.hidden = false;
    feedback.textContent = pending ? "Review labels and save within five minutes." : "No accepted records.";
  } catch (error) {
    if (current === revision) feedback.textContent = error.message;
  } finally {
    if (current === revision) upload.querySelector("button").disabled = false;
  }
});

element("cancel").onclick = () => {
  clearPreview();
  feedback.textContent = "Preview discarded.";
};
element("save").onclick = async () => {
  if (!pending) return;
  const current = revision;
  element("save").disabled = true;
  element("cancel").disabled = true;
  projectPicker.disabled = true;
  sessionPicker.disabled = true;
  try {
    const result = await request("/save", pending);
    if (current !== revision) return;
    pending = null;
    clearPreview();
    feedback.textContent = "Import " + result.import_id + " saved.";
    document.dispatchEvent(new Event("import-saved"));
  } catch (error) {
    if (current === revision) {
      feedback.textContent = error.message;
      element("save").disabled = false;
    }
  } finally {
    element("cancel").disabled = false;
    projectPicker.disabled = false;
    sessionPicker.disabled = false;
  }
};
