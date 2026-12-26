"use strict";

const reviewTools = element("review-tools");
const runForm = element("run-form");
const reviewFeedback = element("review-feedback");
const savedPicker = element("run");
let plan = null;
let reviewGeneration = 0;
let submission = null;
let submitting = false;

function resetReview() {
  reviewGeneration++;
  plan = null;
  submission = null;
  runForm.hidden = true;
  element("review-policies").replaceChildren();
  reviewFeedback.textContent = "";
  reviewTools.hidden = !sessionPicker.value;
  element("rerun-review").disabled = !savedPicker.value;
}

document.addEventListener("review-ready", resetReview);
document.addEventListener("import-saved", resetReview);
for (const picker of [projectPicker, sessionPicker, savedPicker]) picker.addEventListener("change", resetReview);

async function previewReview(base) {
  resetReview();
  const current = reviewGeneration;
  reviewFeedback.textContent = "Checking review inputs…";
  try {
    const params = new URLSearchParams({...selection(), base: base || "live"});
    const response = await fetch("/plan?" + params, {
      headers: {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""}
    });
    if (!response.ok) throw new Error(await response.text());
    const preview = await response.json();
    if (current !== reviewGeneration) return;
    plan = preview;
    const actions = plan.scope.map(action => {
      const state = action.applicable === null ? "Undecided" : action.applicable ? "Applicable" : "Outside scope";
      return action.action + " · " + action.note + " · " + state;
    });
    element("review-scope").textContent = [
      plan.project + " / " + plan.session + " · " + plan.role,
      plan.base ? "Saved snapshot " + plan.base : "Live session",
      "Observed origins · " + (plan.origins.join(", ") || "None"),
      ...actions
    ].join("\n");
    for (const policy of plan.policies) {
      const scope = plan.scopes[policy.id];
      const label = policy.id + " v" + policy.version + " · " + policy.digest.slice(0, 12) +
        (scope ? " · Actions " + (scope.join(", ") || "none") : "");
      choice(element("review-policies"), "checkbox", "selected", policy.id, label).checked = true;
    }
    runForm.hidden = !plan.policies.length;
    reviewFeedback.textContent = plan.policies.length ? "" : "No installed playbooks.";
  } catch (error) {
    if (current === reviewGeneration) reviewFeedback.textContent = error.message;
  }
}

element("fresh-review").onclick = () => previewReview("");
element("rerun-review").onclick = () => previewReview(savedPicker.value);

async function submitReview(path, data, form) {
  if (submitting) return;
  const current = reviewGeneration;
  const payload = JSON.stringify([path, data]);
  if (submission?.payload !== payload) {
    submission = {payload, id: crypto.randomUUID().replaceAll("-", "")};
  }
  const button = form.querySelector("button");
  button.disabled = true;
  submitting = true;
  try {
    const result = await request(path, {...data, submission: submission.id});
    if (current !== reviewGeneration) return;
    submission = null;
    await load(2, {run: result.run});
    if (savedPicker.value === result.run) {
      reviewFeedback.textContent = path === "/note" ? "Note recorded." : "Review saved.";
    }
  } catch (error) {
    if (current === reviewGeneration) reviewFeedback.textContent = error.message;
  } finally {
    submitting = false;
    button.disabled = false;
  }
}

runForm.addEventListener("submit", event => {
  event.preventDefault();
  const selected = new FormData(runForm).getAll("selected");
  if (!selected.length) {
    reviewFeedback.textContent = "Select at least one playbook.";
    return;
  }
  submitReview("/run", {...selection(), selected, base: plan.base, revision: plan.revision}, runForm);
});

overview.addEventListener("submit", event => {
  const form = event.target;
  if (!["note-form", "confirm-form"].includes(form.id)) return;
  event.preventDefault();
  const fields = new FormData(form);
  const data = {...selection(), run: savedPicker.value, reviewer: fields.get("reviewer")};
  if (form.id === "note-form") {
    submitReview("/note", {...data, note: fields.get("note"), disposition: fields.get("disposition")}, form);
  } else {
    const checks = fields.getAll("checks").map(value => JSON.parse(value));
    if (!checks.length || !fields.has("confirmed")) {
      reviewFeedback.textContent = "Select checks and confirm the finding.";
      return;
    }
    submitReview("/confirm", {...data, checks, confirmed: true, finding: fields.get("finding"),
      rationale: fields.get("rationale")}, form);
  }
});
