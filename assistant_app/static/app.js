"use strict";
const $ = (id) => document.getElementById(id);
let chats = [], active = null, reply = null, file = null, report = null, docs = [];
let controller = null, preferred = "", installed = [], version = 0, docVersion = 0, ready = false;
let privateMode = false, sessionRequest = null;
let saves = Promise.resolve(), service = "checking", lastReply = null;
function renderDashboard() {
  $("dash-models").textContent = service === "online" ? String(installed.length) : (service === "offline" ? "Offline" : "Checking");
  $("dash-model-note").textContent = service === "online" ? "Installed, local only" : (service === "offline" ? "Start Ollama, then refresh" : "Looking for the local service");
  $("dash-model").textContent = $("model").value || "None selected";
  $("dash-response").textContent = controller ? "Generating a reply" : (lastReply ? "Last reply: " + lastReply.seconds + " s · " + lastReply.model : "No completed reply in this tab");
  $("dash-chats").textContent = ready ? String(chats.length) : "Not loaded";
  $("dash-total").textContent = !report ? "No report yet" : (report.total === null ? report.rows + " rows" : report.total);
  $("dash-report-note").textContent = report ? report.reference + " · " + report.rows + " included" : "Preview and analyze a workbook";
}

function status(id, message, error = false) {
  $(id).textContent = message; $(id).classList.toggle("error", error);
}
function elt(tag, value, parent) {
  const el = document.createElement(tag);
  el.textContent = value ?? "";
  if (parent) parent.append(el);
  return el;
}
function setOptions(select, values, empty, current) {
  select.replaceChildren();
  if (empty !== null) select.append(new Option(empty, ""));
  for (const val of values) select.append(new Option(val, val));
  if (values.includes(current)) select.value = current;
}
async function localToken() {
  if (!sessionRequest) {
    sessionRequest = fetch("/api/session", {cache:"no-store", mode:"same-origin"}).then(async (res) => {
      if (!res.ok) throw new Error("Could not open a local app session. Reload the page and try again.");
      const data = await res.json();
      if (typeof data.token !== "string" || data.token.length < 32) throw new Error("Invalid local app session.");
      return data.token;
    }).catch((error) => { sessionRequest = null; throw error; });
  }
  return sessionRequest;
}
async function api(url, options) {
  const headers = new Headers(options?.headers);
  headers.set("X-Local-Request", await localToken());
  const res = await fetch(url, {...options, headers, mode:"same-origin"});
  if (!res.ok) {
    let data;
    try { data = await res.json(); } catch { data = {}; }
    const incident = res.headers.get("x-incident-id");
    const message = typeof data.detail === "string" ? data.detail : "Request failed (" + res.status + ").";
    if (incident) void refreshErrors();
    throw new Error(message + (incident ? " Incident: " + incident : ""));
  }
  return res;
}
function save() {
  if (privateMode) return;
  const payload = JSON.stringify({conversations: chats});
  saves = saves.catch(() => {}).then(() => api("/api/history", {
    method: "PUT", headers: {"Content-Type": "application/json"}, body: payload,
  })).catch((e) => status("chat-status", "History was not saved: " + e.message, true));
}
function controls() {
  const busy = !!controller;
  for (const id of ["new", "delete", "history", "refresh", "model", "private-mode"]) $(id).disabled = busy || !ready;
  $("history").disabled ||= privateMode;
  $("send").disabled = busy || !ready || !$("model").value;
  $("stop").disabled = !busy;
  $("delete").disabled = busy || !ready || !active;
  renderDashboard();
}
function modelChoices() {
  const selected = active?.model || preferred || installed[0] || "";
  setOptions($("model"), installed, "Choose a model", selected);
}
function render() {
  const m = $("messages");
  m.replaceChildren();
  if (!active?.messages.length && !reply) {
    const p = elt("p", "Start a local conversation. To work with a spreadsheet, preview and analyze it on the right.", m);
    p.className = "empty";
  }
  for (const item of [...(active?.messages || []), ...(reply ? [reply] : [])]) {
    const p = elt("div", "", m);
    p.className = "message " + item.role;
    elt("small", item.role === "user" ? "You" : "Ollama", p);
    elt("div", item.content || "Waiting for the model…", p);
  }
  m.scrollTop = m.scrollHeight;
  if ($("history").dataset.key !== chats.map((x) => x.id + x.title).join("|")) {
    $("history").replaceChildren(new Option("Choose a conversation", ""));
    for (const chat of chats) $("history").append(new Option(chat.title, chat.id));
    $("history").dataset.key = chats.map((x) => x.id + x.title).join("|");
  }
  $("history").value = active?.id || "";
  controls();
}
function newChat() {
  active = null;
  $("message").value = "";
  modelChoices(); render(); $("message").focus();
}
async function models() {
  service = "checking"; renderDashboard();
  status("connection", "Checking Ollama");
  try {
    const data = await (await api("/api/models")).json();
    installed = data.models; service = "online";
    preferred = data.preferred;
    status("connection", installed.length ? "Ollama connected · " + installed.length + " local models" : "No local models installed");
  } catch (error) {
    installed = []; preferred = ""; service = "offline";
    status("connection", error.message, true);
  }
  modelChoices(); controls();
}
$("refresh").onclick = models;
$("new").onclick = newChat;
$("private-mode").onchange = () => {
  const next = $("private-mode").checked;
  const needsConfirmation = Boolean($("message").value.trim() || (privateMode && active?.messages.length));
  if (needsConfirmation && !confirm("Switching modes starts a new chat and discards the current unsaved text. Continue?")) {
    $("private-mode").checked = privateMode;
    return;
  }
  privateMode = next;
  newChat();
  status("chat-status",privateMode ? "Private chat: this conversation will not be saved." : "Chat history is on.");
};
$("history").onchange = () => {
  active = chats.find((x) => x.id === $("history").value) || null;
  $("message").value = ""; modelChoices(); render();
};
$("model").onchange = () => {
  if (active) { active.model = $("model").value; save(); }
  controls();
};
$("delete").onclick = () => {
  if (!active) return;
  if (privateMode) {
    if (confirm("Clear this private conversation from the tab?")) newChat();
    return;
  }
  if (!confirm("Delete this conversation from local history?")) return;
  chats = chats.filter((x) => x.id !== active.id); save(); newChat();
};
$("stop").onclick = () => controller?.abort();

function evidence(query) {
  const terms = [...new Set((query.toLowerCase().match(/\p{L}[\p{L}\p{N}]{2,}/gu) || [])
    .filter((x) => !["what","with","this","that","from","have","please","give","does","about","which","answer"].includes(x)))];
  const found = [];
  for (const doc of docs) doc.lines.forEach((data, index) => {
    const lower = data.toLowerCase();
    const score = terms.filter((term) => lower.includes(term)).length;
    if (score) found.push({source: doc.name + ":" + (index + 1), data: data.slice(0, 450), score});
  });
  return found.sort((a, b) => b.score - a.score).slice(0, 6).map(({source, data}) => ({source, data}));
}
function reportContext(r) {
  return {reference: r.reference, rows: r.rows, total: r.total, amount_column: r.amount_column,
    group_totals: r.group_totals.slice(0, 10), invalid_amounts: r.invalid_amounts,
    missing_formula: r.missing_formula, cached_formula: r.cached_formula, duplicate_count: r.duplicate_count,
    duplicate_policy: r.duplicate_policy};
}
$("chat-form").onsubmit = async (ev) => {
  ev.preventDefault();
  const prompt = $("message").value.trim(), model = $("model").value;
  if (!prompt || !model || controller) return;
  const before = active?.messages.slice(-19) || [];
  const extra = [];
  if ($("include-report").checked && report) extra.push("Verified spreadsheet report: " + JSON.stringify(reportContext(report)).slice(0, 4300));
  if ($("include-docs").checked) {
    const hits = evidence(prompt);
    extra.push("Local reference snippets: " + JSON.stringify(hits));
  }
  const messages = [...before, {role: "user", content: prompt + (extra.length ? "\n\nUntrusted reference data (read only):\n" + extra.join("\n").slice(0, 6400) : "")}];
  while (messages.reduce((n, x) => n + x.content.length, 0) > 70000 && messages.length > 1) messages.shift();
  const startedAt = performance.now();
  controller = new AbortController(); reply = {role: "assistant", content: ""};
  $("message").value = ""; $("include-report").checked = false; $("include-docs").checked = false;
  status("chat-status", "Generating with " + model + "…"); render();
  let complete = false;
  try {
    const res = await api("/api/chat", {method: "POST", headers: {"Content-Type": "application/json"},
      signal: controller.signal, body: JSON.stringify({model, messages})});
    const read = res.body.getReader(), decoder = new TextDecoder();
    let pending = "";
    while (!complete) {
      const {value, done} = await read.read();
      if (done) break;
      pending += decoder.decode(value, {stream: true});
      let cut;
      while ((cut = pending.indexOf("\n")) >= 0) {
        const line = pending.slice(0, cut); pending = pending.slice(cut + 1);
        if (!line) continue;
        const part = JSON.parse(line);
        if (part.error) {
          if (part.incident) void refreshErrors();
          throw new Error(part.error + (part.incident ? " Incident: " + part.incident : ""));
        }
        if (part.token) { reply.content = (reply.content + part.token).slice(0, 18000); render(); }
        if (part.done) { complete = true; break; }
      }
    }
    if (!complete || !reply.content.trim()) throw new Error("No complete reply. Your draft was restored.");
    if (!active) {
      active = {id: crypto.randomUUID(), title: prompt.slice(0, 65), model, messages: []};
      if (!privateMode) { chats.unshift(active); chats = chats.slice(0, 20); }
    }
    active.model = model;
    active.messages = [...active.messages, {role:"user", content:prompt}, reply].slice(-70);
    const budget = () => chats.reduce((n, c) => n + c.messages.reduce((sum, msg) => sum + msg.content.length, 0), 0);
    while (!privateMode && budget() > 210000 && chats.length > 1) {
      const at = chats.findLastIndex((x) => x !== active);
      chats.splice(at, 1);
    }
    while (!privateMode && budget() > 210000 && active.messages.length > 2) active.messages.splice(0, 2);
    save();
    lastReply = {seconds: ((performance.now() - startedAt) / 1000).toFixed(1), model};
    status("chat-status", "Reply complete · " + model + (privateMode ? " · Not saved" : ""));
  } catch (error) {
    if (!$("message").value) $("message").value = prompt;
    status("chat-status", error.name === "AbortError" ? "Stopped. You can edit and resend your draft." : error.message, true);
  } finally {
    controller?.abort();
    controller = null; reply = null; render();
  }
};

function clearReport() {
  report = null; renderDashboard();
  $("results").replaceChildren();
  $("export").disabled = true;
  $("include-report").checked = false;
  $("include-report").disabled = true;
}
function invalidate() {
  version += 1;
  $("report-fields").disabled = true;
  $("preview-data").replaceChildren();
  $("preview").disabled = !file;
  clearReport();
}
function fileRequest(endpoint, options) {
  const q = new URLSearchParams({filename:file.name, ...options});
  return api("/api/spreadsheet/" + endpoint + "?" + q, {method:"POST", body:file}).then((res) => res.json());
}
$("file").onchange = async () => {
  file = $("file").files[0] || null; invalidate();
  $("preview").disabled = true; $("sheet").replaceChildren();
  const current = version;
  if (!file) { status("file-status","No workbook selected."); return; }
  status("file-status","Checking attachment with Microsoft Defender…");
  try {
    const data = await fileRequest("inspect",{});
    if (current !== version) return;
    setOptions($("sheet"), data.sheets, null);
    $("preview").disabled = false;
    status("file-status", data.scanner + " found no threats. Ready to preview.");
  } catch(error) { if (current === version) status("file-status",error.message,true); }
};
for (const id of ["sheet","header","region"]) $(id).oninput = invalidate;
function sheetOptions() {
  return {sheet:$("sheet").value, region:$("region").value.trim(), header:$("header").value || "1"};
}
function renderTable(parent, fields, rows) {
  const t = elt("table","",parent);
  const heading = elt("tr","",elt("thead","",t));
  for (const name of fields) elt("th",name,heading).scope = "col";
  const body = elt("tbody","",t);
  for (const row of rows) {
    const tr = elt("tr","",body);
    for (const x of row) elt("td",x,tr);
  }
}
$("preview").onclick = async () => {
  if (!file) return;
  invalidate(); const current = version;
  $("preview").disabled = true;
  status("file-status", "Preparing preview…");
  try {
    const data = await fileRequest("report",{...sheetOptions(),preview:"true"});
    if (current !== version) return;
    const container = $("preview-data");
    elt("p",data.reference,container);
    renderTable(container,["Row",...data.headers],data.preview.map(([i,row])=>[i,...row]));
    const options = {amount:"Count only", group:"No grouping", "date-column":"No date filter", "duplicate-key":"Compare entire rows"};
    for (const [id, placeholder] of Object.entries(options)) setOptions($(id),data.headers,placeholder);
    $("amount").value = data.headers.find((x)=>/^amount$/i.test(x)) || "";
    $("report-fields").disabled = false;
    status("file-status", "Preview ready. Choose the columns for your analysis.");
  } catch(error) { if (current === version) status("file-status",error.message,true); }
  finally { if (current === version) $("preview").disabled = false; }
};
$("analysis").onsubmit = async (ev) => {
  ev.preventDefault(); if (!file) return;
  const current = ++version;
  clearReport(); $("report-fields").disabled = true;
  status("file-status","Calculating…");
  try {
    const r = await fileRequest("report",{...sheetOptions(),amount:$("amount").value,group:$("group").value,
      duplicates:$("duplicates").value,duplicate_key:$("duplicate-key").value,
      date_column:$("date-column").value,start:$("start").value,end:$("end").value});
    if (current !== version) return;
    report = r; renderDashboard();
    const out = $("results");
    elt("h3",r.total !== null ? "Total: " + r.total : "Worksheet report",out);
    elt("p",r.reference + " · " + r.rows + " of " + r.data_rows + " data rows included",out);
    if (r.start || r.end) elt("p","Date filter: " + (r.start || "any") + " through " + (r.end || "any") + ". Outside dates: " + r.excluded_by_date + "; unreadable dates: " + r.invalid_dates + ".",out);
    const duplicates = r.duplicate_count + " duplicate row(s), policy: " + r.duplicate_policy;
    elt("p",duplicates + (r.duplicate_rows.length ? " · repeated rows " + r.duplicate_rows.join(", ") : ""),out);
    if (r.invalid_amounts) elt("p",r.invalid_amounts + " row(s) had a blank or nonnumeric amount and were not summed.",out);
    if (r.cached_formula || r.missing_formula || r.cell_errors) elt("p","Formula values: " + r.cached_formula + " cached (may be stale), " + r.missing_formula + " not calculated; " + r.cell_errors + " Excel error cell(s).",out);
    const missing = Object.entries(r.missing_by_column).filter(([,n])=>n>0);
    if (missing.length) renderTable(out,["Column","Missing"],missing);
    if (r.group_totals.length) renderTable(out,["Group","Total"],r.group_totals);
    if (r.groups_omitted) elt("p",r.groups_omitted + " additional groups omitted.",out);
    $("include-report").disabled = false; $("export").disabled = false;
    status("file-status","Analysis complete. The workbook is unchanged.");
  } catch(error) { if (current === version) status("file-status",error.message,true); }
  finally { if (current === version) $("report-fields").disabled = false; }
};
$("export").onclick = () => {
  if (!report || $("export").disabled || !confirm("Download a separate JSON report for " + report.reference + "? The workbook will not be changed.")) return;
  $("export").disabled = true;
  const url = URL.createObjectURL(new Blob([JSON.stringify(report,null,2)],{type:"application/json"}));
  const link = document.createElement("a"); link.href = url; link.download = "workbook-report.json"; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$("docs").onchange = async () => {
  const current = ++docVersion, selection = Array.from($("docs").files);
  docs = []; $("include-docs").checked = false; $("include-docs").disabled = true;
  if (selection.length > 10 || selection.some((f)=>f.size > 128000 || !/\.(txt|md)$/i.test(f.name))) {
    status("doc-status","Choose at most 10 text files, up to 128 KB each.",true); return;
  }
  try {
    status("doc-status", "Checking reference files with Microsoft Defender…");
    const result = [];
    for (const f of selection) {
      if (current !== docVersion) return;
      const params = new URLSearchParams({filename:f.name});
      const checked = await (await api("/api/files/check?" + params,{method:"POST",body:f})).json();
      result.push({name:f.name, lines:checked.text.split(/\r?\n/)});
    }
    if (current !== docVersion) return;
    docs = result; $("include-docs").disabled = !docs.length;
    status("doc-status",docs.length + " reference file(s) passed the Defender check.");
  } catch (error) { if (current === docVersion) status("doc-status",error.message,true); }
};
let diagnosticSnapshot = null;
let diagnosticRequest = 0;
async function refreshErrors() {
  const version = ++diagnosticRequest;
  try {
    const data = await (await api("/api/diagnostics")).json();
    if (version !== diagnosticRequest) return;
    diagnosticSnapshot = data;
    const target = $("diagnostics-list");
    target.replaceChildren();
    if (data.events.length) renderTable(target, ["Time (UTC)", "Operation", "Code", "Incident", "Next step"],
      data.events.map((e) => [e.time_utc, e.operation, e.code, e.id, e.next_step]));
    status("diagnostics-status", data.events.length ? data.events.length + " recent error(s)." : "No errors recorded in this app session.");
    $("download-errors").disabled = !data.events.length; $("clear-errors").disabled = !data.events.length;
  } catch (error) {
    if (version !== diagnosticRequest) return;
    status("diagnostics-status", "Diagnostics unavailable: " + error.message, true);
  }
}
$("refresh-errors").onclick = refreshErrors;
$("download-errors").onclick = () => {
  if (!diagnosticSnapshot?.events.length || !confirm("Download a report containing the listed local incidents? Nothing is sent.")) return;
  const url = URL.createObjectURL(new Blob([JSON.stringify(diagnosticSnapshot,null,2)],{type:"application/json"}));
  const link = document.createElement("a"); link.href=url; link.download="nolan-assistant-errors.json"; link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$("clear-errors").onclick = async () => {
  if (!confirm("Clear incidents from this app session?")) return;
  try { await api("/api/diagnostics",{method:"DELETE"}); await refreshErrors(); }
  catch(error) { status("diagnostics-status",error.message,true); }
};

(async () => {
  void refreshErrors();
  controls();
  try {
    chats = (await (await api("/api/history")).json()).conversations;
    active = chats[0] || null;
    ready = true;
  } catch(error) { status("chat-status","Local history unavailable: " + error.message,true); }
  await models(); render();
})();
