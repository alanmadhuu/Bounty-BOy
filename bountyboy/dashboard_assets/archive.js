"use strict";

const archiveTools = element("archive-tools");
const archiveStatus = element("archive-status");
const otherRun = element("other-run");
const comparison = element("comparison");
const reportPreview = element("report-preview");
const reportName = element("report-name");
const reportFormat = element("report-format");
const replaceReport = element("replace-report");
let archiveRevision = 0;
let reportRevision = 0;
let report = null;

function selectedArchive() {
  return {...selection(), run: savedPicker.value};
}

async function readArchive(path, params) {
  const response = await fetch(path + "?" + new URLSearchParams(params), {
    headers: {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""}
  });
  if (!response.ok) throw new Error(await response.text());
  return response.json();
}

function clearReport() {
  reportRevision++;
  report = null;
  reportPreview.hidden = true;
  replaceReport.checked = false;
  element("markdown-preview").textContent = "";
  element("json-preview").textContent = "";
}

async function refreshArchive() {
  const current = ++archiveRevision;
  clearReport();
  comparison.replaceChildren();
  comparison.hidden = true;
  otherRun.replaceChildren();
  element("compare").disabled = true;
  archiveStatus.textContent = "";
  archiveTools.hidden = !savedPicker.value;
  if (archiveTools.hidden) return;
  reportName.value = "review-" + savedPicker.value.slice(0, 12);
  try {
    const runs = await readArchive("/history", {project: projectPicker.value});
    if (current !== archiveRevision) return;
    for (const item of runs) {
      if (item.run === savedPicker.value) continue;
      const label = item.session + " · " + item.created_at.slice(0, 19).replace("T", " ") + " UTC · " + item.run.slice(0, 8);
      otherRun.add(new Option(label, JSON.stringify(item)));
    }
    element("compare").disabled = !otherRun.options.length;
    if (!otherRun.options.length) otherRun.add(new Option("No other reviews", ""));
  } catch (error) {
    if (current === archiveRevision) archiveStatus.textContent = error.message;
  }
}

document.addEventListener("review-ready", refreshArchive);
for (const picker of [projectPicker, sessionPicker, savedPicker]) {
  picker.addEventListener("change", () => {
    archiveRevision++;
    archiveTools.hidden = true;
    clearReport();
    comparison.replaceChildren();
    otherRun.replaceChildren();
  });
}

element("replay").onclick = async () => {
  const current = archiveRevision;
  archiveStatus.textContent = "Replaying archived inputs…";
  try {
    const result = await readArchive("/replay", selectedArchive());
    if (current === archiveRevision) {
      archiveStatus.textContent = "Replay matched " + result.run_id + " · " + result.review_items +
        " review items · " + result.confirmed_findings + " confirmed findings.";
    }
  } catch (error) {
    if (current === archiveRevision) archiveStatus.textContent = error.message;
  }
};

function addLine(container, tag, value) {
  const node = document.createElement(tag);
  node.textContent = value;
  container.append(node);
  return node;
}

function visitColumn(data) {
  const column = document.createElement("section");
  addLine(column, "h2", data.session_id);
  addLine(column, "code", data.run_id);
  addLine(column, "p", data.review_items + " review items · " + data.confirmed_findings + " confirmed findings");
  for (const book of data.playbooks) {
    addLine(column, "h3", book.playbook_id + " v" + book.version + " · " + book.status);
    for (const decision of book.decisions) {
      const action = data.manual_actions.find(a => a.action_id === decision.action_id);
      addLine(column, "p", [action?.note, decision.rule_id, decision.result,
        decision.sources.map(pair => pair.join("/")).join(", ")].join(" · "));
    }
    for (const gap of book.gaps) addLine(column, "p", gap.reason);
    if (book.error) addLine(column, "p", book.error);
  }
  for (const task of data.tasks || []) {
    addLine(column, "h3", [task.task, task.state, task.reviewer].join(" | "));
    for (const event of task.events) {
      addLine(column, "p", [event.verdict, event.reason, event.impact, event.limitations,
        event.evidence.length ? "Evidence " + event.evidence.join(", ") : ""].filter(Boolean).join(" | "));
    }
  }
  if (data.skipped.length) addLine(column, "p", "Skipped · " + data.skipped.join(", "));
  return column;
}

function showComparison(result) {
  comparison.replaceChildren();
  const columns = document.createElement("div");
  columns.className = "visit-columns";
  columns.append(visitColumn(result.before), visitColumn(result.after));
  comparison.append(columns);
  if (result.changes) {
    const changes = result.changes;
    addLine(comparison, "h3", changes.same_snapshot ? "Same snapshot" : "Different snapshots");
    for (const rule of changes.rules) {
      addLine(comparison, "p", rule.playbook_id + " · " + rule.rule_id);
      addLine(comparison, "pre", JSON.stringify(rule.before, null, 2) + "\n→\n" + JSON.stringify(rule.after, null, 2));
    }
    for (const item of changes.decisions) {
      addLine(comparison, "p", [item.playbook_id, "Action " + item.action_id, item.rule_id,
        (item.before ?? "Absent") + " → " + (item.after ?? "Absent")].join(" · "));
    }
    if (!changes.rules.length && !changes.decisions.length) addLine(comparison, "p", "No rule or decision changes.");
  }
  comparison.hidden = false;
}

otherRun.onchange = () => {
  comparison.hidden = true;
  comparison.replaceChildren();
};
element("compare").onclick = async () => {
  const current = archiveRevision;
  const selectionValue = otherRun.value;
  const other = JSON.parse(selectionValue);
  archiveStatus.textContent = "Comparing saved reviews…";
  try {
    const result = await readArchive("/compare", {...selectedArchive(), other_session: other.session, other: other.run});
    if (current !== archiveRevision || selectionValue !== otherRun.value) return;
    showComparison(result);
    archiveStatus.textContent = "";
  } catch (error) {
    if (current === archiveRevision) archiveStatus.textContent = error.message;
  }
};

function showFilenames() {
  if (!report) return;
  const formats = reportFormat.value === "both" ? ["md", "json"] : [reportFormat.value];
  const names = formats.map(ext => report.name + "." + ext);
  const existing = names.filter(name => report.existing.includes(name));
  element("filenames").textContent = "Reports · " + names.join(", ");
  element("replace-choice").hidden = !existing.length;
  element("replace-choice").lastChild.textContent = "Replace " + existing.join(", ");
  replaceReport.checked = false;
  element("export").disabled = existing.length > 0;
}

reportName.addEventListener("input", clearReport);
reportFormat.onchange = showFilenames;
replaceReport.onchange = () => { element("export").disabled = !replaceReport.checked; };
element("report-form").addEventListener("submit", async event => {
  event.preventDefault();
  clearReport();
  const current = reportRevision;
  archiveStatus.textContent = "Preparing report previews…";
  try {
    const preview = await readArchive("/documents", {...selectedArchive(), name: reportName.value});
    if (current !== reportRevision) return;
    report = preview;
    element("markdown-preview").textContent = report.documents.md;
    element("json-preview").textContent = report.documents.json;
    showFilenames();
    reportPreview.hidden = false;
    archiveStatus.textContent = "";
  } catch (error) {
    if (current === reportRevision) archiveStatus.textContent = error.message;
  }
});

element("export").onclick = async () => {
  if (!report) return;
  const current = reportRevision;
  const button = element("export");
  button.disabled = true;
  try {
    const result = await request("/export", {...selectedArchive(), name: report.name, revision: report.revision,
      existing: report.existing, replace: replaceReport.checked, format: reportFormat.value});
    if (current !== reportRevision) return;
    clearReport();
    archiveStatus.textContent = "Saved in " + projectPicker.value + "/reports · " + result.files.join(", ");
  } catch (error) {
    if (current === reportRevision) {
      archiveStatus.textContent = error.message;
      button.disabled = false;
    }
  }
};
