"use strict";
const $ = (id) => document.getElementById(id);
let chats = [], active = null, reply = null, file = null, report = null, docs = [];
let controller = null, preferred = "", installed = [], version = 0, docVersion = 0, ready = false;
let privateMode = false, sessionRequest = null;
let historyRevision = 0, historyConflict = false, savedNotes = new Map(), liveSourcesReply = null;
let notesReady = false, memorySources = null, hasSavedReport = false;
const workKeys = {draft:"nolan-assistant.v1.draft", note:"nolan-assistant.v1.note", report:"nolan-assistant.v1.report"};
function loadWork(key) {
  try { return JSON.parse(localStorage.getItem(workKeys[key])); }
  catch { return null; }
}
function saveWork(key, value) {
  if (privateMode) return;
  try {
    if (value === null || value === "") localStorage.removeItem(workKeys[key]);
    else localStorage.setItem(workKeys[key], JSON.stringify(value));
    if (key === "report") { hasSavedReport = value !== null; controls(); }
    status("autosave-status", "Autosave on · work saved in this browser.");
  } catch {
    status("autosave-status", "Browser storage is unavailable. Save important work separately.", true);
  }
}
function showMemorySources() {
  const box = $("memory-sources");
  box.replaceChildren();
  if (privateMode || !memorySources) return;
  if (!memorySources.length) { elt("p","No saved notes matched this message.",box); return; }
  const details = elt("details","",box);
  details.className = "memory-sources";
  elt("summary","Saved notes matched: " + memorySources.length,details);
  for (const source of memorySources) {
    elt("strong","[" + source.citation + "] " + source.title,details);
    elt("p",source.excerpt,details);
  }
}
function restoreWork() {
  $("message").value = typeof loadWork("draft") === "string" ? loadWork("draft").slice(0,10000) : "";
  const note = loadWork("note");
  $("note-title").value = typeof note?.title === "string" ? note.title.slice(0,90) : "";
  $("note-body").value = typeof note?.body === "string" ? note.body.slice(0,2000) : "";
  const last = loadWork("report");
  hasSavedReport = Boolean(last);
  if (last && typeof last.reference === "string" && Number.isFinite(last.rows) &&
      Array.isArray(last.group_totals) && Array.isArray(last.duplicate_rows) && last.missing_by_column) {
    displayReport(last);
    status("file-status","Recovered the last saved report. Select the workbook again to recalculate.");
  }
}
$("message").addEventListener("input", () => saveWork("draft",$("message").value));
for (const id of ["note-title","note-body"]) $(id).addEventListener("input", () => {
  const note = {title:$("note-title").value, body:$("note-body").value};
  saveWork("note", note.title || note.body ? note : null);
});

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
    if (res.status === 401 || (res.status === 403 && data.detail?.startsWith?.("Local session not recognized."))) returnToLogin();
    const incident = res.headers.get("x-incident-id");
    const message = typeof data.detail === "string" ? data.detail : "Request failed (" + res.status + ").";
    if (incident) void refreshErrors();
    const error = new Error(message + (incident ? " Incident: " + incident : ""));
    error.status = res.status;
    throw error;
  }
  return res;
}
const historyWarning = elt("div", "");
historyWarning.id = "history-conflict";
historyWarning.hidden = true;
$("chat-status").after(historyWarning);
elt("p","History changed in another tab. The saved copy was not overwritten. Download the work in this tab if you want to keep it before reloading.",historyWarning).role = "status";
const historyActions = elt("div","",historyWarning);
historyActions.className = "actions";
const downloadUnsaved = elt("button","Download work in this tab",historyActions);
downloadUnsaved.id = "download-unsaved-history";
downloadUnsaved.type = "button";
downloadUnsaved.onclick = () => {
  if (privateMode || !historyConflict) return;
  const recovery = {conversations:chats, draft:$("message").value};
  const url = URL.createObjectURL(new Blob([JSON.stringify(recovery,null,2)],{type:"application/json"}));
  const link = document.createElement("a");
  link.href = url; link.download = "unsaved-chat-recovery.json"; link.click();
  setTimeout(() => URL.revokeObjectURL(url),1000);
};
const reloadHistory = elt("button","Reload saved history",historyActions);
reloadHistory.id = "reload-history";
reloadHistory.type = "button";
reloadHistory.onclick = async () => {
  if (privateMode || !historyConflict || !confirm("Replace this tab's conversations with the latest saved history? The chat draft stays. Download any unsaved replies first.")) return;
  reloadHistory.disabled = true;
  try {
    const data = await (await api("/api/history")).json();
    historyRevision = data.revision;
    chats = data.conversations;
    active = chats.find((x) => x.id === active?.id) || chats[0] || null;
    memorySources = null;
    historyConflict = false;
    modelChoices(); showMemorySources(); render();
    status("chat-status","Latest saved history loaded.");
  } catch (error) { status("chat-status","Could not reload history: " + error.message,true); }
  finally { reloadHistory.disabled = false; }
};
function save() {
  if (privateMode) return Promise.resolve(false);
  // Snapshot now, choose the revision only when prior saves in this tab finish.
  const conversations = JSON.stringify(chats);
  saves = saves.then(async () => {
    if (historyConflict) return false;
    try {
      const res = await api("/api/history", {
        method:"PUT", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({revision:historyRevision, conversations:JSON.parse(conversations)}),
      });
      historyRevision = (await res.json()).revision;
      return true;
    } catch (error) {
      if (error.status === 409) { historyConflict = true; controls(); }
      status("chat-status","History was not saved: " + error.message,true);
      return false;
    }
  });
  return saves;
}
function controls() {
  const busy = !!controller;
  const conflict = historyConflict && !privateMode;
  historyWarning.hidden = !conflict;
  for (const id of ["new", "history", "refresh", "model", "private-mode"]) $(id).disabled = busy || !ready;
  $("new").disabled ||= conflict;
  $("model").disabled ||= conflict;
  $("private-mode").disabled ||= conflict;
  $("history").disabled ||= privateMode;
  $("use-memory").disabled = busy || privateMode || !notesReady;
  $("memory-panel").hidden = privateMode;
  $("memory-private-notice").hidden = !privateMode;
  $("forget-report").disabled = privateMode || !hasSavedReport;
  $("memory-link").hidden = privateMode;
  $("send").disabled = busy || conflict || !ready || !$("model").value;
  $("stop").disabled = !busy;
  $("delete").disabled = busy || conflict || !ready || !active;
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
    const displayedLive = item === liveSourcesReply && memorySources;
    if (!privateMode && item.role === "assistant" && item.memory_sources?.length && !displayedLive) {
      const detail = elt("details","",p);
      detail.className = "memory-sources saved-memory-sources";
      elt("summary","Saved notes matched: " + item.memory_sources.length,detail);
      for (const source of item.memory_sources) {
        const note = savedNotes.get(source.id);
        const label = "[" + source.citation + "] ";
        const line = elt("p",label,detail);
        if (note) {
          const link = elt("a",note.title,line);
          link.href = "#note-" + note.id;
          link.onclick = () => { const card = $("note-" + note.id); if (card) card.open = true; };
        } else {
          line.append(notesReady ? "Note was forgotten." : "Saved note unavailable.");
        }
      }
    }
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
  active = null; memorySources = null;
  const savedDraft = privateMode ? "" : loadWork("draft");
  $("message").value = typeof savedDraft === "string" ? savedDraft.slice(0,10000) : "";
  modelChoices(); render(); showMemorySources(); $("message").focus();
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
  const needsConfirmation = Boolean(privateMode && ($("message").value.trim() || active?.messages.length || report));
  if (needsConfirmation && !confirm("Leave Private Chat and discard this unsaved session?")) {
    $("private-mode").checked = privateMode;
    return;
  }
  if (next) saveWork("draft",$("message").value);
  privateMode = next;
  file = null; $("file").value = ""; $("sheet").replaceChildren(); invalidate();
  status("file-status", "No workbook selected.");
  docs = []; $("docs").value = ""; $("include-docs").checked = false; $("include-docs").disabled = true;
  status("doc-status","");
  newChat();
  if (!privateMode) restoreWork();
  status("autosave-status",privateMode ? "Private Chat · autosave is off." : "Autosave: on in this browser.");
  status("chat-status",privateMode ? "Private Chat: saved memory and autosave are off." : "Chat history is on.");
};
$("history").onchange = () => {
  active = chats.find((x) => x.id === $("history").value) || null;
  memorySources = null;
  const savedDraft = loadWork("draft");
  $("message").value = typeof savedDraft === "string" ? savedDraft.slice(0,10000) : "";
  modelChoices(); render(); showMemorySources();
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
  const shorten = (s, max) => s?.length > max ? s.slice(0, max - 1) + "…" : s;
  const data = {
    reference: shorten(r.reference, 120), data_rows: r.data_rows, rows: r.rows, total: r.total,
    amount_column: shorten(r.amount_column, 100), group_column: shorten(r.group_column, 100),
    date_column: shorten(r.date_column, 100), start: r.start, end: r.end,
    excluded_by_date: r.excluded_by_date, invalid_dates: r.invalid_dates,
    duplicate_count: r.duplicate_count, duplicate_key: shorten(r.duplicate_key, 100),
    duplicate_policy: r.duplicate_policy,
    duplicates_removed: r.duplicate_policy === "keep" ? 0 : r.duplicate_count,
    numeric_rows: r.numeric_rows, invalid_amounts: r.invalid_amounts,
    missing_formula: r.missing_formula, cached_formula: r.cached_formula, cell_errors: r.cell_errors,
    group_totals: [],
    groups_omitted: (r.groups_omitted || 0) + r.group_totals.length,
  };
  for (const [label, total] of r.group_totals.slice(0, 10)) {
    data.group_totals.push([shorten(label, 160), total]);
    if (JSON.stringify(data).length > 4200) { data.group_totals.pop(); break; }
    data.groups_omitted -= 1;
  }
  return data;
}
$("chat-form").onsubmit = async (ev) => {
  ev.preventDefault();
  const prompt = $("message").value.trim(), model = $("model").value;
  if (!prompt || !model || controller || (historyConflict && !privateMode)) return;
  const before = active?.messages.slice(-19).map(({role,content}) => ({role,content})) || [];
  const extra = [];
  if ($("include-report").checked && report) extra.push("Verified spreadsheet report: " + JSON.stringify(reportContext(report)));
  if ($("include-docs").checked) {
    const hits = evidence(prompt);
    extra.push("Local reference snippets: " + JSON.stringify(hits));
  }
  const messages = [...before, {role: "user", content: prompt + (extra.length ? "\n\nUntrusted reference data (read only):\n" + extra.join("\n").slice(0, 6400) : "")}];
  while (messages.reduce((n, x) => n + x.content.length, 0) > 70000 && messages.length > 1) messages.shift();
  const startedAt = performance.now();
  controller = new AbortController(); reply = {role: "assistant", content: ""};
  liveSourcesReply = reply;
  let turnSources = null;
  memorySources = null; showMemorySources(); saveWork("draft",prompt);
  $("message").value = ""; $("include-report").checked = false; $("include-docs").checked = false;
  status("chat-status", "Generating with " + model + "…"); render();
  let complete = false;
  try {
    const res = await api("/api/chat", {method: "POST", headers: {"Content-Type": "application/json"},
      signal: controller.signal, body: JSON.stringify({model, messages, private:privateMode,
        use_memory:!privateMode && notesReady && $("use-memory").checked, memory_query:prompt})});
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
        if (Array.isArray(part.memory_sources) && !privateMode) {
          turnSources = part.memory_sources;
          memorySources = turnSources; showMemorySources();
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
    if (!privateMode && turnSources?.length) reply.memory_sources = turnSources.map(({id,citation}) => ({id,citation}));
    active.messages = [...active.messages, {role:"user", content:prompt}, reply].slice(-70);
    reply = null;
    const budget = () => chats.reduce((n, c) => n + c.messages.reduce((sum, msg) => sum + msg.content.length, 0), 0);
    while (!privateMode && budget() > 210000 && chats.length > 1) {
      const at = chats.findLastIndex((x) => x !== active);
      chats.splice(at, 1);
    }
    while (!privateMode && budget() > 210000 && active.messages.length > 2) active.messages.splice(0, 2);
    const saved = await save();
    if (!privateMode && !saved && !$("message").value) $("message").value = prompt;
    saveWork("draft", $("message").value);
    lastReply = {seconds: ((performance.now() - startedAt) / 1000).toFixed(1), model};
    if (saved || privateMode) status("chat-status", "Reply complete · " + model + (privateMode ? " · Not saved" : ""));
  } catch (error) {
    memorySources = null; showMemorySources();
    if (!$("message").value) $("message").value = prompt;
    saveWork("draft", $("message").value);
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
function displayReport(r) {
  $("results").replaceChildren();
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
}
$("forget-report").onclick = () => {
  if (privateMode || !hasSavedReport || !confirm("Clear the last report saved in this browser? Downloaded reports will not be changed.")) return;
  saveWork("report",null); clearReport();
  status("file-status","Saved report cleared.");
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
    displayReport(r);
    saveWork("report",r);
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
let memoryListVersion = 0;
async function listNotes() {
  const current = ++memoryListVersion;
  try {
    const payload = await (await api("/api/memory")).json();
    if (current !== memoryListVersion) return;
    savedNotes = new Map(payload.notes.map((note) => [note.id,note]));
    if (memorySources?.some((source) => !savedNotes.has(source.id))) { memorySources = null; showMemorySources(); }
    const container = $("memory-list");
    container.replaceChildren();
    for (const note of payload.notes) {
      const card = elt("details","",container);
      card.className = "memory-note";
      card.id = "note-" + note.id;
      elt("summary",note.title,card);
      elt("pre",note.body,card);
      const drop = elt("button","Forget note",card);
      drop.type = "button";
      drop.onclick = async () => {
        if (privateMode || !confirm("Forget this saved note?")) return;
        drop.disabled = true;
        try {
          await api("/api/memory/" + encodeURIComponent(note.id), {method:"DELETE"});
          memorySources = null; showMemorySources(); await listNotes();
        } catch(error) { status("memory-status",error.message,true); drop.disabled=false; }
      };
    }
    notesReady = true;
    if (/^#note-[a-f0-9]{32}$/.test(location.hash) && !privateMode) navigateWorkspace(false);
    status("memory-status", payload.notes.length ? payload.notes.length + " saved note(s)." : "No saved notes yet.");
  } catch(error) {
    if (current !== memoryListVersion) return;
    notesReady = false;
    savedNotes = new Map();
    status("memory-status", "Saved Memory unavailable: " + error.message,true);
  }
  render();
}
window.addEventListener("focus", () => { if (!privateMode) void listNotes(); });
$("memory-form").onsubmit = async (ev) => {
  ev.preventDefault();
  if (privateMode) return;
  const title = $("note-title").value.trim(), body = $("note-body").value.trim();
  if (!title || !body) { status("memory-status","Enter both a title and note.",true); return; }
  $("memory-save").disabled = true;
  try {
    await api("/api/memory",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({title,body})});
    const latest = {title:$("note-title").value, body:$("note-body").value};
    if (latest.title.trim() === title && latest.body.trim() === body) {
      $("note-title").value = ""; $("note-body").value = ""; saveWork("note",null);
    }
    await listNotes();
  } catch(error) { status("memory-status",error.message,true); }
  finally { $("memory-save").disabled = false; }
};


let sqlFile = null, sqlTables = [], sqlVersion = 0, sqlWorking = false;
function setSqlBusy(busy) {
  sqlWorking = busy;
  for (const id of ["sql-draft", "sql-run", "sql-request", "sql-code"]) $(id).disabled = busy;
}
function resetSql() {
  ++sqlVersion;
  sqlFile = null;
  sqlTables = [];
  $("sql-source").hidden = true;
  $("sql-schema").replaceChildren();
  $("sql-results").replaceChildren();
  for (const id of ["sql-request","sql-code"]) $(id).value = "";
  setSqlBusy(false);
  status("sql-status", "");
}
async function sqlFileRequest(operation, chosen, headers) {
  const suffix = chosen.name.slice(chosen.name.lastIndexOf(".")).toLowerCase();
  return (await api("/api/sql/" + operation + "?" + new URLSearchParams({suffix}), {
    method:"POST", headers, body:chosen,
  })).json();
}
$("sql-clear").onclick = () => {
  if (sqlFile && !confirm("Clear the selected backup, request, query, and results from this tab? The file will not change.")) return;
  $("sql-file").value = "";
  resetSql();
};
$("sql-file").onchange = async () => {
  const chosen = $("sql-file").files[0];
  resetSql();
  if (!chosen) return;
  sqlFile = chosen;
  const epoch = sqlVersion;
  status("sql-status", "Checking the backup with Microsoft Defender.");
  try {
    if (chosen.size > 6 * 1024 * 1024) throw new Error("Select a backup no larger than 6 MiB.");
    const state = await sqlFileRequest("schema", chosen);
    if (epoch !== sqlVersion) return;
    sqlTables = state.tables;
    if (!sqlTables.length) throw new Error("No ordinary SQLite tables are available in this backup.");
    sqlTables.forEach((table, index) => {
      const group = elt("details","",$("sql-schema"));
      elt("summary",table.name,group);
      const row = elt("label","",group);
      row.className = "check";
      const toggle = elt("input","",row);
      toggle.type = "checkbox";
      toggle.checked = sqlTables.length <= 8 || index === 0;
      toggle.dataset.table = index;
      row.append(" Include this table in the local AI draft");
      const start = elt("button","Use this table in a query",group);
      start.type = "button";
      start.onclick = () => {
        if (sqlWorking) return;
        if ($("sql-code").value.trim() && !confirm("Replace the SQL currently in the editor?")) return;
        $("sql-code").value = 'SELECT * FROM "' + table.name.replaceAll('"', '""') + '" LIMIT 100;';
        $("sql-code").focus();
      };
      renderTable(group,["Column","Type"],table.columns.map(c => [c.name,c.type || "(unspecified)"]));
      if (table.more_columns) elt("p","More columns exist. Select only the columns you need.",group);
    });
    $("sql-source").hidden = false;
    status("sql-status","Backup ready. Draft or write a query; nothing runs until you choose Run.");
  } catch (error) {
    if (epoch === sqlVersion) status("sql-status",error.message,true);
  }
};
$("sql-draft-form").onsubmit = async (event) => {
  event.preventDefault();
  if (!sqlFile || sqlWorking) return;
  const request = $("sql-request").value.trim();
  const model = $("model").value || preferred || installed[0];
  const tables = [...$("sql-schema").querySelectorAll("input[data-table]:checked")]
    .map((input) => { const {name,columns} = sqlTables[Number(input.dataset.table)]; return {name,columns}; });
  if (!request || !model || !tables.length || tables.length > 8) {
    status("sql-status", "Enter a request, select one to eight tables, and make sure a local model is available.",true);
    return;
  }
  if ($("sql-code").value.trim() && !confirm("Replace the SQL currently in the editor with a new draft?")) return;
  const epoch = sqlVersion;
  setSqlBusy(true);
  status("sql-status","Drafting SQL with " + model + ". No query is running.");
  try {
    const data = await (await api("/api/sql/draft",{
      method:"POST", headers:{"Content-Type":"application/json"}, body:JSON.stringify({request,model,tables}),
    })).json();
    if (epoch !== sqlVersion) return;
    $("sql-code").value = data.sql;
    $("sql-results").replaceChildren();
    status("sql-status","Draft ready. Check the columns, filters, grouping, and order before running it.");
  } catch (error) {
    if (epoch === sqlVersion) status("sql-status",error.message,true);
  } finally {
    if (epoch === sqlVersion) setSqlBusy(false);
  }
};
$("sql-run-form").onsubmit = async (event) => {
  event.preventDefault();
  const sql = $("sql-code").value.trim();
  if (!sqlFile || sqlWorking) return;
  if (!sql) { status("sql-status","Enter or draft a SQL query first.",true); return; }
  const epoch = sqlVersion;
  setSqlBusy(true);
  $("sql-results").replaceChildren();
  status("sql-status","Running read-only SQL.");
  try {
    const encoded = btoa(String.fromCharCode(...new TextEncoder().encode(sql)));
    const result = await sqlFileRequest("query", sqlFile, {"X-SQL-Query": encoded});
    if (epoch !== sqlVersion) return;
    renderTable($("sql-results"),result.columns,result.rows.map(row => row.map(value => value ?? "(NULL)")));
    status("sql-status",result.rows.length + " row(s) shown." +
      (result.limited ? " Preview capped; refine the query for a smaller result." : "") +
      (result.cells_shortened ? " Some long values were shortened." : "") + " The database was not changed.");
  } catch (error) {
    if (epoch === sqlVersion) status("sql-status",error.message,true);
  } finally {
    if (epoch === sqlVersion) setSqlBusy(false);
  }
};


const lockChannel = typeof BroadcastChannel === "function" ? new BroadcastChannel("nolan.workspace.lock") : null;
let locking = false;
function returnToLogin() {
  if (locking) return;
  locking = true;
  controller?.abort();
  document.body.hidden = true;
  location.reload();
}
if (lockChannel) lockChannel.onmessage = () => { void checkLock(); };
async function checkLock() {
  if (locking) return;
  try {
    const response = await fetch("/api/session",{cache:"no-store",mode:"same-origin"});
    if (!response.ok || !(await response.json()).unlocked) returnToLogin();
  } catch {
    returnToLogin();
  }
}
window.addEventListener("focus", checkLock);
window.addEventListener("pageshow", (event) => { if (event.persisted) void checkLock(); });
setInterval(checkLock, 30000);
$("lock-workspace").onclick = async () => {
  if ((controller || (privateMode && active) || sqlFile || historyConflict) &&
      !confirm("Lock and close this workspace? Private chat, unsaved replies, and temporary SQL work will be cleared.")) return;
  const button = $("lock-workspace");
  button.disabled = true;
  try {
    await api("/api/login/lock",{method:"POST",body:""});
    lockChannel?.postMessage("locked");
    returnToLogin();
  } catch (error) {
    if (!locking) {
      button.disabled = false;
      status("chat-status","Could not lock: " + error.message,true);
    }
  }
};

$("audit-refresh").onclick = async () => {
  try {
    const report = await (await api("/api/audit")).json();
    const target = $("audit-events");
    target.replaceChildren();
    if (report.events.length) renderTable(target, ["UTC time","Action","Result","HTTP"],
      report.events.map(e => [e.time_utc,e.action.replaceAll("_"," "),e.result.replaceAll("_"," "),e.status]));
    status("audit-status", report.write_failed ? "Some activity could not be written to disk." :
      report.events.length + " recent event(s).", report.write_failed);
  } catch (error) {
    if (!locking) status("audit-status",error.message,true);
  }
};

const pageSections = [...document.querySelectorAll("[data-page]")];
const pageNav = [...document.querySelectorAll("[data-nav]")];
const oldPages = new Map([["chat-work","chat"],["workbook-work","spreadsheets"],["sql-work","sql"],
  ["memory-panel","memory"]]);
function navigateWorkspace(moveFocus) {
  const hash = location.hash.slice(1);
  const noteLink = /^note-[a-f0-9]{32}$/.test(hash) && !privateMode;
  const destination = noteLink ? "memory" : oldPages.get(hash) || hash;
  const current = pageSections.find(section => section.dataset.page === destination) || pageSections[0];
  for (const section of pageSections) section.hidden = section !== current;
  for (const link of pageNav) {
    if (link.dataset.nav === current.dataset.page) link.setAttribute("aria-current","page");
    else link.removeAttribute("aria-current");
  }
  const heading = $(current.getAttribute("aria-labelledby"));
  document.title = current.dataset.page === "home" ? "Nolan's AI Assistant" : heading.textContent + " | Nolan's AI Assistant";
  if (noteLink) {
    const note = $(hash);
    if (note) { note.open = true; note.scrollIntoView({block:"nearest"}); return; }
  }
  if (moveFocus) {
    heading.focus({preventScroll:true});
    window.scrollTo(0,0);
    // Updates continue off-page. Restore chat scroll when the pane is visible.
    if (current.dataset.page === "chat") $("messages").scrollTop = $("messages").scrollHeight;
  }
}
window.addEventListener("hashchange", () => navigateWorkspace(true));
navigateWorkspace(false);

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
  restoreWork(); void listNotes();
  controls();
  try {
    const state = await (await api("/api/history")).json();
    chats = state.conversations;
    historyRevision = state.revision;
    active = chats[0] || null;
    ready = true;
  } catch(error) { status("chat-status","Local history unavailable: " + error.message,true); }
  await models(); render();
})();
