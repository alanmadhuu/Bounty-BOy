"use strict";

const selectors = ["project", "session", "run"].map(id => document.getElementById(id));
const message = document.getElementById("message");
const overview = document.getElementById("overview");
const endpoints = ["projects", "sessions", "runs", "review"];
const empty = ["No projects found.", "No sessions in this project.", "No saved reviews in this session."];
let generation = 0;
let controller;

async function load(start, preferred = {}) {
  const current = ++generation;
  controller?.abort();
  controller = new AbortController();
  overview.replaceChildren();
  for (const select of selectors.slice(start)) {
    select.replaceChildren();
    select.disabled = true;
  }
  try {
    for (let step = start; step < endpoints.length; step++) {
      message.textContent = "Loading " + endpoints[step] + "…";
      const params = new URLSearchParams();
      for (const select of selectors.slice(0, step)) params.set(select.id, select.value);
      const response = await fetch("/" + endpoints[step] + "?" + params, {
        headers: {"X-Dashboard-Token": sessionStorage.getItem("dashboardToken") || ""},
        signal: controller.signal
      });
      const body = await response.text();
      if (current !== generation) return;
      if (!response.ok) {
        message.textContent = body;
        return;
      }
      if (step === selectors.length) {
        overview.innerHTML = body;
        message.textContent = "";
        return;
      }
      const select = selectors[step];
      select.innerHTML = body;
      if (!select.options.length) {
        message.textContent = empty[step];
        return;
      }
      select.disabled = false;
      if (preferred[select.id]) select.value = preferred[select.id];
    }
  } catch {
    if (current === generation) message.textContent = "Dashboard unavailable. Reload to retry.";
  } finally {
    if (current === generation && typeof document.dispatchEvent === "function") {
      document.dispatchEvent(new Event("review-ready"));
      if (start < 2) {
        document.dispatchEvent(new Event("selection-ready"));
      }
    }
  }
}

selectors.forEach((select, index) => select.addEventListener("change", () => load(index + 1)));
overview.addEventListener("click", event => {
  const button = event.target.closest("button[data-status]");
  if (!button) return;
  const active = button.getAttribute("aria-pressed") !== "true";
  for (const item of overview.querySelectorAll("button[data-status]")) {
    item.setAttribute("aria-pressed", String(active && item === button));
  }
  let visible = 0;
  for (const row of overview.querySelectorAll("#coverage tbody tr")) {
    row.hidden = active && row.dataset.status !== button.dataset.status;
    if (!row.hidden) visible++;
  }
  document.getElementById("empty-filter").hidden = visible > 0;
});

overview.addEventListener("change", event => {
  if (event.target.id !== "result-filter") return;
  const result = event.target.value;
  let visible = 0;
  for (const row of overview.querySelectorAll("#actions tbody tr")) {
    row.hidden = Boolean(result && row.dataset.result !== result);
    if (!row.hidden) visible++;
  }
  document.getElementById("empty-results").hidden = visible > 0;
});

if (/^#[A-Za-z0-9_-]{43}$/.test(location.hash)) {
  sessionStorage.setItem("dashboardToken", location.hash.slice(1));
  history.replaceState(null, "", location.pathname);
}
load(0);
