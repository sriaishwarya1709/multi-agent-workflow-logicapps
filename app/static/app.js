"use strict";
const $ = (id) => document.getElementById(id);
let selected = "unauthorized", caseId = null, timer = null, busy = false;
let lastRendered = "", samplePolicy = null;
const terminal = new Set(["completed", "rejected", "expired", "failed"]);
function text(tag, value, className) {
  const element = document.createElement(tag);
  element.textContent = value;
  if (className) element.className = className;
  return element;
}
function showError(error) {
  $("error").hidden = false;
  $("error").textContent = error.message;
}
async function api(path, options = {}, role = "operator") {
  const key = $(role === "approver" ? "approver-key" : "operator-key").value;
  const response = await fetch(path, {
    ...options,
    headers: {"Content-Type": "application/json", "X-API-Key": key},
  });
  const body = await response.json();
  if (!response.ok) {
    throw new Error(typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail));
  }
  $("error").hidden = true;
  return body;
}
async function loadScenarios() {
  const data = await api("/api/scenarios");
  samplePolicy = data.policy;
  $("scenarios").replaceChildren();
  Object.entries(data.scenarios).forEach(([id, scenario]) => {
    const button = document.createElement("button");
    button.className = `scenario${id === selected ? " selected" : ""}`;
    button.append(text("span", `$${scenario.amount}`, "amount"), text("strong", scenario.title),
      text("small", scenario.narrative));
    button.addEventListener("click", () => {
      selected = id;
      document.querySelectorAll(".scenario").forEach((item) => item.classList.remove("selected"));
      button.classList.add("selected");
    });
    $("scenarios").append(button);
  });
  $("start").disabled = false;
}
function node(id, done, waiting = false) {
  $(id).classList.toggle("done", Boolean(done));
  $(id).classList.toggle("waiting", waiting);
}
function render(data) {
  const serialized = JSON.stringify(data);
  if (serialized === lastRendered) return;
  lastRendered = serialized;
  $("status").textContent = data.status.replaceAll("_", " ");
  $("case-meta").hidden = false;
  $("case-meta").textContent = `Case ${data.id} | ${data.request.member_alias} | ${data.orchestrator}`;
  $("resume-id").value = data.id;
  node("node-intake", true);
  ["investigation", "policy", "recommendation"].forEach((role) => node(`node-${role}`, data.stages[role]));
  node("node-approval", data.approval, data.status === "awaiting_approval");
  node("node-complete", data.status === "completed");
  $("review-panel").hidden = data.status !== "awaiting_approval";
  $("deadline").textContent = data.approval_deadline ?
    `Review deadline: ${new Date(data.approval_deadline).toLocaleTimeString()}. No decision means no action.` : "";
  $("findings").replaceChildren();
  $("results-panel").hidden = !Object.keys(data.stages).length;
  Object.entries(data.stages).forEach(([role, finding]) => {
    const block = text("article", "", "finding");
    block.append(text("h3", `${role} agent`), text("p", finding.summary));
    finding.evidence_ids.forEach((id) => block.append(text("span", id, "citation")));
    if (finding.member_message) block.append(text("p", finding.member_message));
    const details = document.createElement("details");
    details.append(text("summary", "Inspect structured output"), text("pre", JSON.stringify(finding, null, 2)));
    block.append(details);
    $("findings").append(block);
  });
  if (Object.keys(data.stages).length) {
    const sources = document.createElement("details");
    sources.className = "finding";
    sources.append(text("summary", "Source evidence and sample policy"));
    data.request.evidence.forEach((item) => sources.append(text("p", `${item.id}: ${item.fact}`)));
    if (samplePolicy) {
      sources.append(text("h3", samplePolicy.id), text("p", samplePolicy.title));
      samplePolicy.rules.forEach((rule) => sources.append(text("p", rule)));
    }
    $("findings").append(sources);
  }
  $("journal").replaceChildren();
  data.events.forEach((event) => {
    const entry = text("div", "", "journal-entry");
    entry.append(text("strong", event.name.replaceAll("_", " ")),
      text("time", new Date(event.at).toLocaleTimeString()), text("p", event.detail));
    $("journal").append(entry);
  });
  $("outcome").hidden = !terminal.has(data.status);
  $("outcome").textContent = data.result ?
    `${data.result.case_reference} | ${data.result.disposition}: ${data.result.action}` :
    `${data.status.toUpperCase()}: No simulated case update or financial action performed.`;
}
async function poll() {
  try {
    const data = await api(`/api/cases/${caseId}`);
    render(data);
    if (!terminal.has(data.status)) timer = setTimeout(poll, 1800);
    else $("start").disabled = false;
  } catch (error) {
    showError(error);
    $("start").disabled = false;
  }
}
async function start() {
  if (busy) return;
  busy = true;
  $("start").disabled = true;
  clearTimeout(timer);
  try {
    const data = await api("/api/cases", {method: "POST", body: JSON.stringify({scenario: selected})});
    caseId = data.case_id;
    await poll();
  } catch (error) {
    showError(error);
    $("start").disabled = false;
  } finally { busy = false; }
}
async function decide(decision) {
  if (busy) return;
  const comment = $("comment").value.trim();
  if (comment.length < 5) { showError(new Error("Please enter a rationale of at least 5 characters.")); return; }
  busy = true;
  $("approve").disabled = $("reject").disabled = true;
  try {
    await api(`/api/cases/${caseId}/approval`, {
      method: "POST", body: JSON.stringify({decision, reviewer: $("reviewer").value, comment}),
    }, "approver");
    clearTimeout(timer);
    await poll();
  } catch (error) { showError(error); }
  finally { busy = false; $("approve").disabled = $("reject").disabled = false; }
}
$("connect").addEventListener("click", () => loadScenarios().catch(showError));
$("start").addEventListener("click", start);
$("approve").addEventListener("click", () => decide("approved"));
$("reject").addEventListener("click", () => decide("rejected"));
$("resume").addEventListener("click", () => {
  const id = $("resume-id").value.trim();
  if (!/^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(id)) {
    showError(new Error("Enter a valid case UUID.")); return;
  }
  clearTimeout(timer);
  caseId = id;
  poll();
});
fetch("/health").then((response) => response.json()).then((data) => {
  const agents = data.agent_mode === "mock" ? "mock agents" :
    data.agent_mode === "foundry-native" ? "Foundry agents (preview)" : "direct model calls";
  $("mode").textContent = `${data.orchestrator === "local" ? "Local simulator" : "Azure Logic Apps"} / ${agents}`;
}).catch(showError);
loadScenarios().catch((error) => {
  if (error.message !== "A valid role-specific X-API-Key header is required") showError(error);
});
