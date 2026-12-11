"use strict";

const $ = (id) => document.getElementById(id);
const clock = (value) => new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
const percent = (value) => `${Math.round(value * 100)}%`;
const ACTION_NAMES = { restart: "Restart application", scale: "Scale out", rollback: "Roll back release", none: "No action" };
/* One pod is only ever proposed when removing idle capacity. */
const actionName = (d) => (d.action === "scale" && d.replicas === 1 ? "Scale in" : ACTION_NAMES[d.action]);

/* Every value from logs or a model is added as text, never as markup. */
function el(tag, attributes = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

async function call(path, { method = "GET", body, token } = {}) {
  const headers = { "X-Selfheal": "1" };
  if (body) headers["Content-Type"] = "application/json";
  if (token) headers["X-Admin-Token"] = token;
  const response = await fetch(path, { method, headers, body: body && JSON.stringify(body) });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = Array.isArray(data.detail) ? data.detail.map((d) => d.msg).join(". ") : data.detail;
    throw new Error(detail || `Request failed (${response.status})`);
  }
  return data;
}

/* ---------- status band ---------- */
const HEADLINES = { up: "Service operational", failing: "Service degraded", down: "Service unavailable", unknown: "Status unknown" };

function showStatus(data) {
  $("status").dataset.state = data.service;
  $("headline").textContent = HEADLINES[data.service];
  $("risk").hidden = !data.risk;
  $("risk").textContent = data.risk
    ? `Decision model estimate: ${percent(data.risk.probability)} chance of failing requests within two minutes (asked because of ${data.risk.signals.join(", ")}). An opinion, not a measurement; it triggers no action.`
    : "";
  const watching = data.analysis_model ? `Diagnosis model: ${data.analysis_model}` : "Diagnosis: built-in rules";
  $("subline").textContent = data.settling ? "Environment reset in progress. Automated actions resume in about one minute." : watching;
  $("fact-pods").textContent = data.replicas ?? "-";
  $("fact-image").textContent = data.image ? data.image.split(":")[1] : "-";
  $("fact-mode").textContent = data.mode === "reactive" ? "Alert only" : data.dry_run ? "Dry run" : "Live";
  $("problem").hidden = !data.problem;
  $("problem").textContent = data.problem || "";
  $("model-warning").hidden = !data.model_warning;
  $("model-warning").textContent = data.model_warning
    ? `Model warning: metrics look abnormal compared with the last ten minutes (score ${percent(data.model_warning.score)}). Advice only; it triggers no action.`
    : "";
}

/* ---------- stage track ---------- */
function stageList(data) {
  const stages = data.story?.stages || {};
  const detected = stages.incident_detected;
  const diagnosis = stages.diagnosis?.details;
  const gate = stages.policy_decision?.details;
  const done = stages.execution?.details;
  const verified = stages.verification;
  const at = (event) => (event ? clock(event.timestamp) : "");
  const trend = detected?.details.memory_forecast;
  const list = [
    ["Observe", data.problem ? "waiting" : "done", "Metrics and logs"],
    ["Detect", detected ? "alert" : "waiting", at(detected) || "No anomalies"],
    ["Predict", trend ? "hold" : "waiting", trend ? `Threshold in ~${trend.seconds_to_threshold} s` : "Memory trend"],
    ["Diagnose", diagnosis ? "done" : "waiting", at(stages.diagnosis)],
    ["Plan", diagnosis ? "done" : "waiting", diagnosis ? actionName(diagnosis) : ""],
    ["Govern", gate ? (gate.allowed ? "done" : gate.requires_approval ? "hold" : "alert") : "waiting",
      gate ? (gate.allowed ? "Allowed" : gate.requires_approval ? "Approval required" : "Blocked") : ""],
    ["Execute", done ? "done" : "waiting", done ? (done.dry_run ? "Simulated" : at(stages.execution)) : ""],
    ["Verify", verified ? (verified.details.verified ? "done" : "alert") : "waiting",
      verified ? (verified.details.verified ? at(verified) : "Not recovered") : ""],
  ];
  if (data.story) {
    const next = list.findIndex(([name, state]) => state === "waiting" && name !== "Predict");
    const stopped = gate && !gate.allowed;
    if (next > 0 && !stopped) list[next][1] = "active";
  }
  return list;
}

function showTrack(data) {
  $("track").replaceChildren(...stageList(data).map(([name, state, note], index) =>
    el("li", { "data-state": state },
      el("span", { class: "dot", "aria-hidden": "true" }, String(index + 1)),
      el("b", {}, name),
      el("span", { class: "when" }, note || " "))));
}

/* ---------- incident detail ---------- */
function verdict(title, text, tone) {
  return el("div", { class: "verdict", "data-tone": tone || "" }, el("h3", {}, title), el("p", {}, text));
}

function suggestionBlock(fix) {
  const block = el("section", { class: "suggestion" }, el("h2", {}, "Suggested code fix (unverified)"));
  if (fix.status !== "suggested") {
    block.append(el("p", { class: "meta" }, fix.check));
    return block;
  }
  block.append(el("p", {}, el("strong", {}, fix.problem)), el("p", { class: "rationale" }, fix.explanation));
  if (fix.diff) {
    const lines = fix.diff.split("\n").filter((line) => !line.startsWith("+++") && !line.startsWith("---"));
    block.append(el("pre", { class: "diff" }, ...lines.map((line) =>
      el("span", { class: line[0] === "+" ? "add" : line[0] === "-" ? "remove" : "same" }, line + "\n"))));
  }
  block.append(el("p", { class: "meta" }, `${fix.check} Suggested by ${fix.model}. Nothing has been changed.`));
  return block;
}

function showIncident(data) {
  const box = $("incident");
  const story = data.story;
  if (!story) {
    box.replaceChildren(el("h2", {}, "No active incident"),
      el("p", { class: "empty" }, "Deploy a release or inject a fault. Diagnosis and recovery details will be shown here."));
    return;
  }
  const trigger = story.trigger;
  const what = trigger.event_type === "fault_injected"
    ? `Fault injected: ${trigger.details.title} at ${clock(trigger.timestamp)}`
    : `Release deployed: ${trigger.details.filename} at ${clock(trigger.timestamp)}`;
  const stages = story.stages;
  const parts = [el("p", { class: "meta" }, what)];
  if (story.early_warning) {
    const warning = story.early_warning;
    parts.push(el("p", { class: "warning" }, `Early warning at ${clock(warning.timestamp)}: ${warning.details.cause}`));
  }
  const trend = stages.incident_detected?.details.memory_forecast;
  if (trend) {
    parts.push(el("p", { class: "meta" },
      `Trend forecast: memory rising at ${trend.growth_mb_per_second} MB per second, alert threshold expected in about ${trend.seconds_to_threshold} seconds.`));
  }
  const diagnosis = stages.diagnosis?.details;
  if (!diagnosis) {
    parts.push(el("h2", {}, stages.incident_detected ? "Diagnosis in progress" : "Monitoring: no failure detected"));
    box.replaceChildren(...parts);
    return;
  }
  const who = diagnosis.source === "llm" ? diagnosis.model : "built-in rules";
  parts.push(
    el("p", { class: "cause" }, diagnosis.cause),
    el("p", { class: "rationale" }, diagnosis.rationale),
    el("pre", { class: "evidence" }, diagnosis.evidence.join("\n")),
    el("p", { class: "meta" }, `Diagnosis source: ${who}. Confidence: ${percent(diagnosis.confidence)}.`));

  const verdicts = [];
  const opinion = stages.decision_review?.details;
  if (opinion) {
    verdicts.push(opinion.status === "unavailable"
      ? verdict("Secondary validation", "Unavailable", "hold")
      : verdict("Secondary validation", `Action justification score: ${percent(opinion.probability)}`, opinion.status === "agrees" ? "ok" : "hold"));
  }
  const gate = stages.policy_decision?.details;
  if (gate) verdicts.push(verdict("Policy decision", gate.reason, gate.allowed ? "ok" : gate.requires_approval ? "hold" : "bad"));
  const action = stages.execution?.details;
  if (action) {
    const target = action.image ? ` to ${action.image.split(":")[1]}` : action.replicas ? ` to ${action.replicas} ${action.replicas === 1 ? "pod" : "pods"}` : "";
    verdicts.push(verdict("Action", `${actionName(action)}${target}${action.dry_run ? " (simulated)" : ""}`, "ok"));
  }
  const check = stages.verification?.details;
  if (check) verdicts.push(verdict("Result", check.verified ? "Recovery verified by post-action telemetry" : "Recovery could not be verified", check.verified ? "ok" : "bad"));
  else if (action) verdicts.push(verdict("Result", "Verification in progress", ""));
  parts.push(el("div", { class: "verdicts" }, ...verdicts));
  const fix = stages.code_suggestion?.details;
  if (fix) parts.push(suggestionBlock(fix));
  else if (action?.rolled_back_from) parts.push(el("p", { class: "meta" }, "Reviewing the withdrawn code for a suggested fix."));
  box.replaceChildren(...parts);
}

/* ---------- traffic chart ---------- */
const SVG = "http://www.w3.org/2000/svg";
let hoverX = null;
let history = [];

function shape(tag, attributes, text) {
  const node = document.createElementNS(SVG, tag);
  for (const [key, value] of Object.entries(attributes)) node.setAttribute(key, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function drawChart() {
  const box = $("chart");
  if (history.length < 2) {
    box.replaceChildren(el("p", { class: "empty" }, "Awaiting traffic data."));
    return;
  }
  const width = box.clientWidth, height = box.clientHeight;
  const pad = { left: 30, right: 8, top: 8, bottom: 20 };
  const start = history[0][0], end = history.at(-1)[0];
  const top = Math.max(4, Math.ceil(Math.max(...history.flatMap((r) => [r[1], r[2]])) / 2) * 2);
  const x = (t) => pad.left + ((t - start) / (end - start || 1)) * (width - pad.left - pad.right);
  const y = (v) => height - pad.bottom - (v / top) * (height - pad.top - pad.bottom);
  const svg = shape("svg", { viewBox: `0 0 ${width} ${height}`, role: "img", "aria-label": "Successful and failed requests over the last ten minutes" });
  for (const value of [0, top / 2, top]) {
    svg.append(shape("line", { x1: pad.left, x2: width - pad.right, y1: y(value), y2: y(value), stroke: "#d5dce2" }),
      shape("text", { x: pad.left - 6, y: y(value) + 4, "text-anchor": "end" }, String(value)));
  }
  for (const [t, anchor] of [[start, "start"], [(start + end) / 2, "middle"], [end, "end"]]) {
    svg.append(shape("text", { x: x(t), y: height - 4, "text-anchor": anchor }, clock(t * 1000)));
  }
  for (const [column, colour] of [[1, "var(--series-ok)"], [2, "var(--series-failed)"]]) {
    const points = history.map((row) => `${x(row[0]).toFixed(1)},${y(row[column]).toFixed(1)}`).join(" ");
    svg.append(shape("polyline", { points, fill: "none", stroke: colour, "stroke-width": 2.5, "stroke-linejoin": "round" }));
  }
  const nodes = [svg];
  if (hoverX !== null) {
    const row = history.reduce((best, r) => (Math.abs(x(r[0]) - hoverX) < Math.abs(x(best[0]) - hoverX) ? r : best));
    svg.append(shape("line", { x1: x(row[0]), x2: x(row[0]), y1: pad.top, y2: height - pad.bottom, stroke: "#54636f" }));
    const tip = el("div", { class: "tip" }, `${clock(row[0] * 1000)}  successful ${row[1].toFixed(1)}, failed ${row[2].toFixed(1)}`);
    tip.style.left = `${Math.min(x(row[0]) + 8, width - 280)}px`;
    nodes.push(tip);
  }
  box.replaceChildren(...nodes);
}

$("chart").addEventListener("pointermove", (event) => {
  hoverX = event.clientX - $("chart").getBoundingClientRect().left;
  drawChart();
});
$("chart").addEventListener("pointerleave", () => { hoverX = null; drawChart(); });
window.addEventListener("resize", drawChart);

/* ---------- approvals ---------- */
let shownApprovals = "";

function showApprovals(pending) {
  const box = $("approvals");
  const ids = Object.keys(pending);
  box.hidden = ids.length === 0;
  // Redraw only when the list changes, so a half-typed token is not wiped.
  if (ids.join() === shownApprovals) return;
  shownApprovals = ids.join();
  const token = el("input", { type: "password", placeholder: "Administrator token", "aria-label": "Administrator token", autocomplete: "off" });
  const message = el("p", { class: "toast", role: "status" });
  box.replaceChildren(el("h2", {}, "Approval required"), token);
  for (const id of ids) {
    const proposal = pending[id].proposal;
    const button = el("button", { class: "button main" }, `Approve: ${actionName(proposal)}`);
    button.addEventListener("click", async () => {
      button.disabled = true;
      message.textContent = "Executing the action and verifying the result.";
      try {
        await call(`/approve/${id}`, { method: "POST", token: token.value });
        message.textContent = "Action approved and completed.";
      } catch (error) {
        button.disabled = false;
        message.className = "toast error";
        message.textContent = error.message;
      }
    });
    box.append(el("p", { class: "meta" }, proposal.cause), button);
  }
  box.append(message);
}

/* ---------- demo controls ---------- */
function say(text, failed = false) {
  $("toast").textContent = text;
  $("toast").className = failed ? "toast error" : "toast";
}

async function run(button, working, finished, request) {
  const buttons = document.querySelectorAll(".controls .faults button, #deploy, #reset");
  buttons.forEach((b) => (b.disabled = true));
  say(working);
  try {
    await request();
    say(finished);
  } catch (error) {
    say(error.message, true);
  }
  buttons.forEach((b) => (b.disabled = false));
  $("deploy").disabled = !$("file").files.length;
  refresh();
}

document.querySelectorAll("[data-scenario]").forEach((button) => button.addEventListener("click", () =>
  run(button, "Injecting fault.", "Fault injected. Progress is shown in the recovery stages.",
    () => call(`/api/scenarios/${button.dataset.scenario}`, { method: "POST", token: $("admin-token").value }))));

$("reset").addEventListener("click", () =>
  run($("reset"), "Resetting the environment.", "Environment reset. Allow about 90 seconds before the next test.",
    () => call("/api/reset", { method: "POST", token: $("admin-token").value })));

function fileChosen() {
  const file = $("file").files[0];
  $("file-name").textContent = file ? file.name : "Select or drop a Python (.py) file";
  $("deploy").disabled = !file;
}
$("file").addEventListener("change", fileChosen);
for (const type of ["dragover", "dragleave", "drop"]) {
  $("drop").addEventListener(type, (event) => {
    event.preventDefault();
    $("drop").classList.toggle("over", type === "dragover");
    if (type === "drop" && event.dataTransfer.files.length) {
      $("file").files = event.dataTransfer.files;
      fileChosen();
    }
  });
}
$("deploy").addEventListener("click", () => {
  const file = $("file").files[0];
  run($("deploy"), "Building and deploying the release. This takes about 30 seconds.", "Release deployed. Monitoring the new version.",
    async () => call("/api/release", { method: "POST", token: $("admin-token").value, body: { filename: file.name, code: await file.text() } }));
});

/* ---------- policy gate ---------- */
const POLICY_ACTIONS = ["restart", "scale", "rollback"];
const MODES = ["automatic", "approval", "blocked"];
const form = $("policy-form");

function policyMessage(text, failed = false) {
  $("policy-message").textContent = text;
  $("policy-message").className = failed ? "toast error" : "toast";
}

async function loadPolicy() {
  const { policy, editable, error } = await call("/api/policy");
  $("action-rows").replaceChildren(...POLICY_ACTIONS.map((action) =>
    el("tr", {}, el("th", { scope: "row" }, ACTION_NAMES[action]),
      ...MODES.map((mode) => {
        const radio = el("input", { type: "radio", name: `mode-${action}`, value: mode, "aria-label": `${ACTION_NAMES[action]}: ${mode}` });
        radio.checked = policy.actions[action] === mode;
        return el("td", {}, radio);
      }))));
  form.elements.min_confidence.value = Math.round(policy.min_confidence * 100);
  form.elements.max_replicas.value = policy.max_replicas;
  form.elements.cooldown_seconds.value = policy.cooldown_seconds;
  form.elements.second_opinion_min.value = Math.round(policy.second_opinion_min * 100);
  form.elements.when_second_opinion_missing.value = policy.when_second_opinion_missing;
  policyMessage(error || (editable ? "" : "Policy editing is disabled. Configure an administrator token on the server and restart the API."), Boolean(error));
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const fields = form.elements;
  const policy = {
    actions: Object.fromEntries(POLICY_ACTIONS.map((a) => [a, form.querySelector(`[name="mode-${a}"]:checked`).value])),
    min_confidence: Number(fields.min_confidence.value) / 100,
    max_replicas: Number(fields.max_replicas.value),
    cooldown_seconds: Number(fields.cooldown_seconds.value),
    second_opinion_min: Number(fields.second_opinion_min.value) / 100,
    when_second_opinion_missing: fields.when_second_opinion_missing.value,
  };
  try {
    await call("/api/policy", { method: "PUT", token: $("policy-token").value, body: { policy, changed_by: fields.changed_by.value } });
    policyMessage("Policy saved. It takes effect from the next decision.");
  } catch (error) {
    policyMessage(error.message, true);
  }
});

/* ---------- audit trail ---------- */
const STEP_NAMES = {
  release_deployed: "Release deployed", fault_injected: "Fault injected", incident_detected: "Anomaly detected",
  diagnosis: "Diagnosis", decision_review: "Secondary validation", policy_decision: "Policy decision",
  execution: "Action", verification: "Verification", human_approval: "Approval",
  policy_changed: "Policy updated", model_warning: "Model warning", risk_estimate: "Failure risk estimate", notification_failed: "Notification failed", code_suggestion: "Code suggestion", demo_reset: "Environment reset", observer_error: "Monitoring error",
};

function describe(type, d) {
  switch (type) {
    case "release_deployed": return `${d.filename} as ${d.current_image}`;
    case "fault_injected": return d.title;
    case "incident_detected": return d.anomaly_reasons.join("; ");
    case "diagnosis": return `${d.cause}. Proposed: ${actionName(d)}`;
    case "decision_review": return d.probability == null ? d.status : `${d.status}, ${percent(d.probability)}`;
    case "policy_decision": return d.reason;
    case "execution": return `${actionName(d)}${d.dry_run ? " (simulated)" : ""}`;
    case "verification": return d.verified ? "Healthy" : d.status;
    case "human_approval": return d.decision.reason;
    case "policy_changed": return `Updated by ${d.changed_by}`;
    case "model_warning": return `Metrics look abnormal, score ${percent(d.score)}`;
    case "risk_estimate": return d.probability == null ? "Unavailable" : `${percent(d.probability)} chance of failure within two minutes`;
    case "observer_error": return d.error;
    case "notification_failed": return d.error;
    case "code_suggestion": return d.problem || d.check;
    default: return "";
  }
}

async function loadAudit() {
  const { events } = await call("/api/history?limit=100");
  $("audit-rows").replaceChildren(...events.map((e) =>
    el("tr", {}, el("td", {}, clock(e.timestamp)), el("td", {}, STEP_NAMES[e.event_type] || e.event_type),
      el("td", {}, describe(e.event_type, e.details)))));
}

/* ---------- views and polling ---------- */
document.querySelectorAll("button.tab").forEach((tab) => tab.addEventListener("click", () => {
  document.querySelectorAll(".tab").forEach((t) => t.removeAttribute("aria-current"));
  tab.setAttribute("aria-current", "page");
  document.querySelectorAll(".view").forEach((view) => (view.hidden = view.id !== `view-${tab.dataset.view}`));
  if (tab.dataset.view === "policy") loadPolicy().catch((e) => policyMessage(e.message, true));
  if (tab.dataset.view === "audit") loadAudit();
  if (tab.dataset.view === "live") drawChart();
}));

let busy = false;

async function refresh() {
  if (busy) return;
  busy = true;
  try {
    const data = await call("/api/overview");
    history = data.history;
    showStatus(data);
    showTrack(data);
    showIncident(data);
    showApprovals(data.pending);
    const last = history.at(-1);
    $("now-ok").textContent = last ? last[1].toFixed(1) : "-";
    $("now-failed").textContent = last ? last[2].toFixed(1) : "-";
    if (!$("view-live").hidden) drawChart();
  } catch (error) {
    $("status").dataset.state = "unknown";
    $("headline").textContent = "Console unavailable";
    $("subline").textContent = "The control API is not responding. Verify that the service is running.";
  }
  busy = false;
}

refresh();
setInterval(refresh, 2000);
