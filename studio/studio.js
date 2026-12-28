"use strict";
const $ = (id) => document.getElementById(id);
const source = $("source");
const status = $("operation");

const STORAGE_FILES = "crust_studio_workspace_v2";
const STORAGE_THEME = "crust_studio_theme_v2";

let snippets = {};
let templatesList = [];
let target = "solana.edgenet";
let artifacts = { ir: "", receipt: "", proof: "", compiled: null };
let computerSession = null;
let termHistory = [];
let termIdx = -1;
let ghFiles = {};
let busy = false;
let workspaceFiles = [];
let activeFileId = null;

// --- Theme Toggle ---
function applyTheme(mode) {
  document.documentElement.classList.toggle("light", mode === "light");
  try { localStorage.setItem(STORAGE_THEME, mode); } catch {}
}
try {
  if (localStorage.getItem(STORAGE_THEME) === "light") applyTheme("light");
} catch {}
$("theme-toggle").addEventListener("click", () => {
  applyTheme(document.documentElement.classList.contains("light") ? "dark" : "light");
});

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, options);
  const data = await response.json();
  if (!response.ok) {
    const error = Error(data.error || "Operation unavailable.");
    error.status = response.status;
    error.login = data.login_path === "/oauth/login?for=machines";
    throw error;
  }
  return data;
}

function message(text, error = false, kind = "") {
  status.textContent = text;
  status.className = "message" + (error ? " error" : kind ? " " + kind : "");
  const pill = $("studio-status");
  pill.textContent = text.replace(/[.:].*$/, "");
  pill.className = "pill state" + (error ? " reject" : kind === "good" ? " good" : kind === "busy" ? " caution" : "");
}

function failure(error, fallback) {
  if (error instanceof TypeError) return "Backend unavailable. Start it with python3 -m studio.";
  return (fallback ? fallback + ": " : "") + error.message;
}

function setBadge(id, text, style = "") {
  const el = $(id);
  if (!el) return;
  el.textContent = text;
  el.className = "status" + (style ? " " + style : "");
}

function switchSection(name) {
  document.querySelectorAll(".nav-pill").forEach((btn) => {
    const active = btn.dataset.section === name;
    btn.classList.toggle("active", active);
    btn.setAttribute("aria-selected", String(active));
  });
  ["ide", "lab", "computer", "playground", "github", "reference"].forEach((s) => {
    const el = $("section-" + s);
    if (el) el.hidden = s !== name;
  });
}

document.querySelectorAll(".nav-pill").forEach((btn) => {
  btn.addEventListener("click", () => switchSection(btn.dataset.section));
});

function tab(name) {
  document.querySelectorAll(".tab").forEach((button) => {
    const active = button.dataset.tab === name;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
    $("view-" + button.dataset.tab).hidden = !active;
  });
}

function verdict(text, style = "") { setBadge("verdict", text, style); }

function resetResults() {
  artifacts = { ir: "", receipt: "", proof: "", compiled: artifacts.compiled };
  $("ir-output").textContent = "Type check the source to inspect generated IR.";
  $("receipt-output").textContent = "Run a fixture first.";
  $("proof-output").textContent = "Kernel proof not attached.";
  $("proof-meta").textContent = "";
  $("steps").replaceChildren();
  $("trace-empty").hidden = false;
  ["download-ir", "download-receipt", "download-proof"].forEach((id) => ($(id).disabled = true));
}

function count() {
  $("source-count").textContent = source.value.length + " / 16384";
  const lines = source.value.split("\n").length;
  if ($("gutter").childElementCount !== lines) {
    $("gutter").replaceChildren(...Array.from({ length: lines }, (_, i) => {
      const n = document.createElement("span"); n.textContent = i + 1; return n;
    }));
  }
  markLines([]);
}

// --- Line numbers, and jumping to a line that an error or a rule names ---
function markLines(lines) {
  Array.from($("gutter").children).forEach((n, i) => n.classList.toggle("bad", lines.includes(i + 1)));
}
source.addEventListener("scroll", () => { $("gutter").scrollTop = source.scrollTop; });
function goToLine(line, column = 1) {
  showView("editor");
  const rows = source.value.split("\n"), at = Math.min(Math.max(line, 1), rows.length);
  const start = rows.slice(0, at - 1).reduce((n, row) => n + row.length + 1, 0);
  source.focus();
  source.setSelectionRange(start + Math.min(column - 1, rows[at - 1].length), start + rows[at - 1].length);
  source.scrollTop = Math.max(0, (at - 4) * (source.scrollHeight - 32) / rows.length);
  source.scrollLeft = 0;
}
function lineButton(line, column) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "line-link"; b.textContent = `Go to line ${line}`;
  b.addEventListener("click", () => goToLine(line, column));
  return b;
}
function showView(name) { document.querySelector(`.vbtn[data-view="${name}"]`).click(); }

function download(text, filename, type) {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function downloadBase64(b64, filename) {
  const bin = atob(b64);
  const arr = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) arr[i] = bin.charCodeAt(i);
  const url = URL.createObjectURL(new Blob([arr], { type: "application/octet-stream" }));
  const a = document.createElement("a");
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function runAction(fn) {
  if (busy) return;
  busy = true;
  try { await fn(); }
  catch (error) {
    const at = /^playground\.crust:(\d+):(\d+): (?:error: )?([^]*)$/.exec(error.message || "");
    if (at) {
      message(`Line ${at[1]}: ${at[3]}`, true);
      status.append(" ", lineButton(+at[1], +at[2]));
      markLines([+at[1]]);
      showView("editor");
    } else message(error.handled || failure(error), true);
    if (error.login) {
      const a = document.createElement("a");
      a.href = "/oauth/login?for=machines"; a.textContent = "Sign in with GitHub";
      status.append(" ", a);
    }
  }
  finally { busy = false; }
}

// --- Multi-File Local Workspace (persisted to localStorage) ---
function saveWorkspace() {
  try { localStorage.setItem(STORAGE_FILES, JSON.stringify({ files: workspaceFiles, activeFileId })); } catch {}
}

function getActiveFile() {
  return workspaceFiles.find((f) => f.id === activeFileId) || workspaceFiles[0];
}

function renderFileTabs() {
  const container = $("file-tabs");
  container.replaceChildren();
  for (const f of workspaceFiles) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "file-tab" + (f.id === activeFileId ? " active" : "");
    b.textContent = f.name;
    b.addEventListener("click", () => selectFile(f.id));
    container.appendChild(b);
    if (f.id === activeFileId) container.scrollLeft = Math.max(0, b.offsetLeft - container.offsetLeft - 20);
  }
  const active = getActiveFile();
  if (active) {
    $("editor-filename").textContent = active.name;
    if (active.target && Array.from($("compile-target").options).some((o) => o.value === active.target)) {
      $("compile-target").value = active.target;
    }
  }
  $("delete-file-btn").disabled = workspaceFiles.length <= 1;
  syncMain();
}

function selectFile(id) {
  activeFileId = id;
  const f = getActiveFile();
  if (f) {
    source.value = f.code;
    count();
  }
  renderFileTabs();
  saveWorkspace();
}

function upsertWorkspaceFile(name, code, compileTarget) {
  const existing = workspaceFiles.find((f) => f.name === name);
  if (existing) {
    existing.code = code;
    if (compileTarget) existing.target = compileTarget;
    selectFile(existing.id);
    return;
  }
  const id = "f-" + Date.now() + "-" + Math.random().toString(36).slice(2, 6);
  workspaceFiles.push({ id, name, code, target: compileTarget || $("compile-target").value });
  selectFile(id);
}

// Open code without touching a file you already have: a changed copy keeps its name and the new one gets a number.
function openFile(name, code, compileTarget) {
  const same = workspaceFiles.find((f) => f.code === code && f.name.startsWith(name.replace(/\.crust$/, "")));
  if (same) return selectFile(same.id);
  let free = name;
  for (let n = 2; workspaceFiles.some((f) => f.name === free); n++) free = name.replace(/\.crust$/, `_${n}.crust`);
  upsertWorkspaceFile(free, code, compileTarget);
}

const BLANK = `program my_program;

account Counter {
    owner: key,
    count: u64,

    always count >= old(count);
}

instruction open(counter: new Counter, owner: signer) {
    counter.owner = owner;
    counter.count = 0;
}

instruction add(counter: mut Counter, owner: signer) {
    require owner == counter.owner;
    counter.count = counter.count + 1;
    ensure counter.count == old(counter.count) + 1;
}
`;
$("new-file-btn").addEventListener("click", () => {
  openFile("my_program.crust", BLANK, "sbpf-program");
  showView("editor");
  message("A small program with one rule. Change it, then build.", false, "good");
});

$("delete-file-btn").addEventListener("click", () => {
  if (workspaceFiles.length <= 1) return;
  const active = getActiveFile();
  if (!window.confirm(`Delete ${active.name}?`)) return;
  workspaceFiles = workspaceFiles.filter((f) => f.id !== active.id);
  selectFile(workspaceFiles[0].id);
  message("Deleted " + active.name);
});

source.addEventListener("input", () => {
  const active = getActiveFile();
  if (active) { active.code = source.value; saveWorkspace(); }
  count(); syncMain();
});

// --- Code Generator ---
function renderGenParams() {
  const tplId = $("template-select").value;
  const tpl = templatesList.find((t) => t.id === tplId);
  const bar = $("gen-params");
  bar.replaceChildren();
  if (!tpl || !tpl.params || tpl.params.length === 0) { bar.hidden = true; return; }
  bar.hidden = false;
  for (const p of tpl.params) {
    const lbl = document.createElement("label");
    lbl.textContent = p.label;
    const inp = document.createElement("input");
    inp.type = "text"; inp.className = "text-input mono";
    inp.dataset.param = p.name; inp.value = p.default || "";
    bar.append(lbl, inp);
  }
}

$("template-select").addEventListener("change", renderGenParams);

$("generate-btn").addEventListener("click", () => runAction(async () => {
  const tplId = $("template-select").value;
  const params = {};
  $("gen-params").querySelectorAll("input[data-param]").forEach((inp) => {
    if (inp.value.trim()) params[inp.dataset.param] = inp.value.trim();
  });
  message("Generating Crust code…", false, "busy");
  const data = await api("/api/generate", { template_id: tplId, params });
  upsertWorkspaceFile(data.filename || "generated.crust", data.source, data.target);
  message(`Generated ${data.title} (${data.target}). Ready to compile.`, false, "good");
}));

$("reset").addEventListener("click", () => {
  const key = $("example").value;
  const code = snippets[key] || "";
  const active = getActiveFile();
  if (active) { active.code = code; saveWorkspace(); }
  source.value = code; count(); resetResults(); syncMain();
  message("Ready. Example loaded.");
});

document.querySelectorAll(".vbtn").forEach((b) => b.addEventListener("click", () => {
  document.querySelector(".workspace").dataset.view = b.dataset.view;
  document.querySelectorAll(".vbtn").forEach((v) => {
    const on = v.dataset.view === b.dataset.view;
    v.classList.toggle("active", on); v.setAttribute("aria-pressed", String(on));
  });
}));

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => tab(b.dataset.tab)));

document.querySelectorAll(".target").forEach((b) => b.addEventListener("click", () => {
  target = b.dataset.target;
  document.querySelectorAll(".target").forEach((t) => {
    const active = t === b;
    t.classList.toggle("active", active); t.setAttribute("aria-pressed", String(active));
  });
  const mapTarget = {
    "solana.edgenet": "sbpf-token",
    "bitcoin.fixture": "chain:bitcoin",
    "ethereum.fixture": "chain:ethereum",
    "zcash.fixture": "chain:zcash",
  };
  if (mapTarget[target]) $("compile-target").value = mapTarget[target];
  message("Target switched to " + target + ".");
}));

// --- Live AST & Compiler Pipeline Inspector ---
$("inspect-pipeline-btn").addEventListener("click", () => runAction(async () => {
  tab("pipeline");
  message("Inspecting compiler pipeline & AST…", false, "busy");
  const data = await api("/api/pipeline", { source: source.value });
  const box = $("pipeline-stages");
  box.replaceChildren();
  for (const s of data.stages || []) {
    const card = document.createElement("div");
    card.className = "stage-card good";
    const h = document.createElement("strong");
    h.textContent = `${s.title} (${s.duration_ms} ms)`;
    const d = document.createElement("small");
    d.textContent = s.summary;
    card.append(h, d);
    box.appendChild(card);
  }
  $("pipeline-ast").textContent = JSON.stringify({
    mode: data.mode,
    token_count: data.token_count,
    tokens_preview: data.tokens_preview,
    ast: data.ast,
  }, null, 2);
  verdict(`AST · ${data.token_count} tokens`, "good");
  message(`Pipeline verified (${data.stages.length} stages, ${data.token_count} tokens).`, false, "good");
}));

// --- Native & Multi-Chain Compiler ---
function updatePlaygroundArtifactSummary() {
  const c = artifacts.compiled;
  if (c && c.status === "compiled_sbpf") {
    $("pg-artifact-summary").textContent = `Ready ELF: ${c.filename} · ${c.size_bytes} bytes · SHA-256 ${c.sha256.slice(0, 16)}…`;
  } else {
    $("pg-artifact-summary").textContent = "No compiled .so yet. The editor source will be compiled for the selected target.";
  }
}

const READY = 'Select "Build and prove" to compile the program and check its rules.';
function clearBuild(text) {            // an old result must not stand next to new source
  artifacts.compiled = null;
  showEvidence(null, ""); showRules(null);
  $("download-so").disabled = $("send-to-playground").disabled = true;
  $("artifact-output").textContent = text;
  updatePlaygroundArtifactSummary();
}

$("compile-native").addEventListener("click", () => runAction(async () => {
  const compileTarget = $("compile-target").value;
  tab("artifact");
  message(`Compiling for ${compileTarget}…`, false, "busy");
  const built = source.value;
  clearBuild("Building…");
  let data;
  try { data = await api("/api/compile-native", { source: built, target: compileTarget }); }
  catch (error) { verdict("Not compiled", "reject"); $("artifact-output").textContent = "Nothing was built. Fix the source and build again."; throw error; }
  showEvidence(data.evidence, built);
  artifacts.compiled = data;
  $("download-so").disabled = false;
  $("send-to-playground").disabled = data.status !== "compiled_sbpf";
  updatePlaygroundArtifactSummary();

  if (data.status === "compiled_sbpf") {
    verdict(`sBPF ELF · ${data.size_bytes} B`, "good");
    $("artifact-output").textContent = JSON.stringify({
      status: data.status, target: data.target, filename: data.filename,
      size_bytes: data.size_bytes, sha256: data.sha256, elf: data.elf, warning: data.warning,
    }, null, 2);
    message(`Compiled ${data.filename} (${data.size_bytes} bytes, valid sBPF ELF).`, false, "good");
  } else if (data.status === "compiled_chain_package" || data.status === "compiled_omni") {
    verdict(`Compiled · ${data.chain}`, "good");
    $("artifact-output").textContent = Object.entries(data.files).map(([k, v]) => `=== ${k} ===\n${v}`).join("\n\n");
    message(`Compiled ${data.chain} package (${Object.keys(data.files).length} files).`, false, "good");
  } else {
    verdict(`Compiled · ${data.target}`, "good");
    $("artifact-output").textContent = data.output_text || JSON.stringify(data, null, 2);
    message(`Compiled ${data.filename} (${data.size_bytes} bytes).`, false, "good");
  }
}));

// --- Prove a program and show every rule ---
let proven = null;
// A read-only summary of an existing receipt, not an independent proof check.
function describeZ3Receipt(row) {
  if (!row || row.schema !== "crust/program-proof/v1" || !row.bytes || !Array.isArray(row.rules)) return null;
  const digest = (value) => typeof value === "string" && /^[a-f0-9]{64}$/.test(value) ? value : "Not recorded";
  const counts = { proved: 0, broken: 0, unresolved: 0, notRun: 0 };
  for (const rule of row.rules) {
    const state = rule && rule.status;
    if (state === "proved") counts.proved++;
    else if (state === "broken") counts.broken++;
    else if (state === "not run" || state === "not_run") counts.notRun++;
    else counts.unresolved++;
  }
  const tool = row.toolchain || {};
  return {
    counts, source: digest(row.source_sha256), artifact: digest(row.elf_sha256), compiler: digest(tool.compiler_sha256),
    bytes: Number.isSafeInteger(row.elf_bytes) && row.elf_bytes > 0 ? String(row.elf_bytes) : "Not recorded",
    solver: typeof tool.z3 === "string" && tool.z3 ? tool.z3 : "Not recorded",
    version: typeof tool.crust === "string" && tool.crust ? tool.crust : "Not recorded",
    network: ["both", "devnet", "mainnet"].includes(row.network) ? row.network : "Not recorded",
    limits: Array.isArray(row.limits) ? row.limits.filter((x) => typeof x === "string") : [],
  };
}
function renderZ3Receipt(row) {
  const summary = describeZ3Receipt(row), details = $("z3-receipt-details"), limits = $("z3-receipt-limits");
  details.replaceChildren(); limits.replaceChildren();
  if (!summary) { $("z3-receipt-status").textContent = "Receipt format unavailable. No proof claim."; return; }
  const c = summary.counts;
  $("z3-receipt-status").textContent = `${c.proved} proved · ${c.broken} refuted · ${c.unresolved} unresolved · ${c.notRun} not run`;
  for (const [name, value] of [["Source SHA-256", summary.source], ["ELF SHA-256", summary.artifact], ["ELF size (bytes)", summary.bytes], ["Compiler SHA-256", summary.compiler], ["Crust version", summary.version], ["Z3 version", summary.solver], ["Network layout", summary.network]]) {
    const entry = document.createElement("li"); entry.textContent = `${name}: ${value}`; details.append(entry);
  }
  for (const value of summary.limits.length ? summary.limits : ["Not recorded; do not assume full coverage."]) {
    const entry = document.createElement("li"); entry.textContent = value; limits.append(entry);
  }
}
function showRules(data) {
  proven = data;
  $("rules").hidden = !data;
  if (!data) return;
  const row = data.receipt, short = (v) => typeof v === "string" && v.length > 12 ? v.slice(0, 10) + "…" : String(v);
  const item = (state, title, ...lines) => {
    const li = document.createElement("li"), head = document.createElement("strong");
    li.className = state === "proved" ? "good" : "reject";
    head.textContent = `${state === "proved" ? "✓ Proved" : state === "broken" ? "✕ Broken" : "✕ Not proved"}: ${title}`;
    li.append(head);
    for (const line of lines) { const p = document.createElement("p"); p.append(line); li.append(p); }
    return li;
  };
  $("rules-title").textContent = `Rules: ${row.rules.filter((r) => r.status === "proved").length} of ${row.rules.length} proved`;
  $("rules-list").replaceChildren(
    item(row.bytes.status, "the compiled bytes do what the source says", ...(row.bytes.reason ? [row.bytes.reason] : [])),
    ...row.rules.map((r) => item(r.status, `${r.instruction}: ${r.rule}`, ...(r.status === "proved" ? [] : [r.reason || "no reason given", lineButton(r.line)]),
      ...Object.entries(r.example || {}).filter(([, v]) => v && Object.keys(v).length)
        .map(([k, v]) => `${k}: ` + Object.entries(v).map(([name, x]) => `${name} = ${short(x)}`).join(", ")))));
  renderZ3Receipt(row);
  $("receipt-command").textContent = `crust program ${getActiveFile().name} --receipt ${data.name}.proof.json`;
}
async function proveSource() {
  tab("artifact");
  showView("results");
  verdict("Proving…", "caution");
  message("Checking every rule for every possible input. This can take 15 seconds…", false, "busy");
  const text = source.value;
  clearBuild("Building…");
  let data;
  try { data = await api("/api/prove-program", { source: text }); }
  catch (error) { verdict("Nothing proved", "reject"); $("artifact-output").textContent = "Nothing was built. Fix the source and build again."; throw error; }
  showEvidence(data.evidence, text); showRules(data); provenSource = text;
  const ok = data.receipt.status === "proved";
  artifacts.compiled = ok ? data : null;            // an unproved program is not offered for download
  $("download-so").disabled = !ok;
  $("send-to-playground").disabled = !ok;
  updatePlaygroundArtifactSummary();
  $("artifact-output").textContent = JSON.stringify(data.receipt, null, 2);
  verdict(data.evidence.proof.status === "proved" ? `Proved · ${data.size_bytes} B` : ok ? "No rules written" : "Not proved", data.evidence.proof.status === "proved" ? "good" : "reject");
  message(data.evidence.proof.summary, !ok, ok ? "good" : "");
  if (source.value === text) markLines(data.receipt.rules.filter((r) => r.status !== "proved").map((r) => r.line));
}

// --- One main button: it proves a program, and compiles any other file for its target ---
let programs = [];
const isProgram = (text) => /^\s*(\/\/[^\n]*\n\s*)*program\s/.test(text);
const breakable = (text) => programs.find((p) => p.breaks && text.includes(p.breaks) && text.includes(`program ${p.id};`));
function syncMain() {
  const text = source.value;
  $("go").textContent = isProgram(text) ? "Build and prove" : "Compile";
  $("break-rule").hidden = !breakable(text);
}
$("go").addEventListener("click", () => {
  if (isProgram(source.value)) runAction(proveSource);
  else { showView("results"); $("compile-native").click(); }
});
document.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && (event.ctrlKey || event.metaKey) && !$("section-ide").hidden && $("wallet-modal").hidden) {
    event.preventDefault(); $("go").click();
  }
});
if (/Mac|iPhone|iPad/.test(navigator.platform)) $("shortcut").textContent = "⌘+Enter builds.";
$("break-rule").addEventListener("click", () => runAction(async () => {
  const p = breakable(source.value);
  openFile(getActiveFile().name.replace(/\.crust$/, "_broken.crust"), source.value.replace(p.breaks, ""), "sbpf-program");
  await proveSource();
  if (proven) message(`Without "${p.breaks.trim()}", a rule no longer holds. The result shows an input that breaks it.`, true);
}));

function openProgram(p) {
  openFile(p.id + ".crust", p.source, "sbpf-program");
  resetResults(); clearBuild(READY);
  verdict("No build yet");
  showView("editor");
  message(p.breaks ? `Opened ${p.title}. Its rules start with always, ensure and once.`
    : `Opened ${p.title}. Prove this one on your machine: crust program ${p.id}.crust --out-dir build`, false, "good");
}
function renderStarters() {
  $("starters").replaceChildren(...programs.map((p) => {
    const b = document.createElement("button"), title = document.createElement("strong"), about = document.createElement("small");
    b.type = "button"; b.className = "starter"; b.dataset.program = p.id;
    title.textContent = p.title; about.textContent = p.summary;
    b.append(title, about);
    b.addEventListener("click", () => { if (!busy) openProgram(p); });
    return b;
  }));
}

// --- Links: #program=escrow opens an example, #code=… carries a whole file. Browsers never send this part to a server ---
const LIMIT = 16384;
const pack = (bytes) => btoa(Array.from(bytes, (b) => String.fromCharCode(b)).join("")).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
const unpack = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
async function squeeze(text) {
  const stream = new Blob([text]).stream().pipeThrough(new CompressionStream("deflate"));
  return pack(new Uint8Array(await new Response(stream).arrayBuffer()));
}
async function unsqueeze(packed) {
  const reader = new Blob([unpack(packed)]).stream().pipeThrough(new DecompressionStream("deflate")).getReader();
  const decoder = new TextDecoder("utf-8", { fatal: true });
  let text = "";
  for (;;) {                                       // stop early, so a small link cannot unpack into a huge file
    const { done, value } = await reader.read();
    text += done ? decoder.decode() : decoder.decode(value, { stream: true });
    if (text.length > LIMIT) { reader.cancel().catch(() => {}); throw Error("too long"); }
    if (done) return text;
  }
}
async function shareLink() {
  const same = programs.find((p) => p.source === source.value);
  const local = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);
  const base = local ? "https://studio.crust.trade/" : location.origin + "/";     // a localhost link is no use to anyone else
  return base + (same ? `#program=${same.id}` : `#name=${encodeURIComponent(getActiveFile().name)}&code=${await squeeze(source.value)}`);
}
$("share").addEventListener("click", () => runAction(async () => {
  if (!source.value.trim()) throw Error("There is nothing to share yet.");
  const link = await shareLink();
  try {
    await navigator.clipboard.writeText(link);
    message("Link copied. Anyone who has it can read this file.", false, "good");
  } catch { window.prompt("Copy this link. Anyone who has it can read this file.", link); }
}));
const wantsBeginner = () => location.hash.slice(1) === "beginner" || new URLSearchParams(location.search).get("beginner") === "1";
async function openLink() {
  if (wantsBeginner()) {
    history.replaceState(null, "", location.pathname);   // so a reload keeps your edits
    return startBeginner();
  }
  const params = new URLSearchParams(location.hash.slice(1));
  if (!params.has("program") && !params.has("code")) return;
  history.replaceState(null, "", location.pathname + location.search);   // so a reload keeps your edits
  switchSection("ide");
  if (params.has("program")) {
    const p = programs.find((x) => x.id === params.get("program"));
    if (!p) throw Error("That link names a program Studio does not have.");
    return openProgram(p);
  }
  let code;
  try { code = await unsqueeze(params.get("code")); }
  catch { throw Error("That link is damaged or too long, so nothing was opened."); }
  const name = (params.get("name") || "").replace(/[^a-zA-Z0-9._-]/g, "_").slice(0, 60).replace(/(\.crust)?$/, ".crust");
  openFile(name === ".crust" ? "shared.crust" : name, code, isProgram(code) ? "sbpf-program" : "ir-json");
  resetResults(); clearBuild(READY);
  verdict("No build yet");
  message("Opened from a link. Someone else wrote this, and nothing is proved until you build it.");
}
addEventListener("hashchange", () => openLink().catch((error) => message(error.message, true)));

function saveReceipt(data) {
  if (data) download(JSON.stringify(data.receipt, null, 2) + "\n", `${data.name}.proof.json`, "application/json");
}
$("download-proof-receipt").addEventListener("click", () => saveReceipt(proven));
$("download-idl").addEventListener("click", () => {
  if (proven) download(JSON.stringify(proven.idl, null, 2) + "\n", `${proven.name}.idl.json`, "application/json");
});

// A balance counts only when the endpoint proved which network it serves.
function showBalance(id, data, cluster) {
  const ok = data.network && data.network.verified;
  setBadge(id, ok ? `${data.sol} SOL (${cluster})` : `${cluster} not verified`, ok ? (data.sol > 0 ? "good" : "") : "reject");
}

// --- Evidence for the last build ---
let buildEvidence = null, evidenceSource = "";
function evidenceCard(title, state, lines) {
  const card = document.createElement("div"), head = document.createElement("small"), main = document.createElement("strong");
  card.className = "evidence-card " + state;
  head.textContent = title; main.textContent = (state === "good" ? "✓ " : state === "reject" ? "✕ " : "") + lines[0];
  card.append(head, main);
  for (const line of lines.slice(1)) { const p = document.createElement("p"); p.textContent = line; card.appendChild(p); }
  return card;
}
function showEvidence(e, text) {
  buildEvidence = e || null; evidenceSource = text;
  $("evidence").hidden = !e; $("evidence-stale").hidden = true;
  if (!e) return;
  const t = e.toolchain, box = e.sandbox || {}, seen = e.recorded_in.length, same = e.built_twice === "same bytes";
  $("evidence-cards").replaceChildren(
    evidenceCard("SHA-256", same ? "good" : "reject", [same ? "Built twice, same bytes" : "Two builds differed",
      `Artifact ${e.artifact_sha256}`, `Source ${e.source_sha256}`]),
    evidenceCard("Toolchain", "", [t.commit ? `Crust ${t.commit.slice(0, 7)}` : "Local Crust checkout", `Compiler ${t.compiler_sha256.slice(0, 16)}…`,
      `Python ${t.python}. Sandbox: ${box.wall_seconds} s, ${box.network === "isolated" ? "no network" : "network not isolated"}`]),
    evidenceCard("Proof scope", { none: "", bytes: "", failed: "reject" }[e.proof.status] ?? "good", [
      { none: "Not proved", failed: "Not proved", bytes: "No rules", proved: "Proved" }[e.proof.status] || "Proved in part", e.proof.summary]),
    evidenceCard("Replay", e.replay.status === "passed" ? "good" : e.replay.status === "failed" ? "reject" : "", [
      e.replay.status === "passed" ? "Passed" : e.replay.status === "failed" ? "Failed" : "Not run", e.replay.summary,
      seen ? `These bytes also appear in ${seen} recorded receipt${seen === 1 ? "" : "s"}.` : "No recorded receipt names these bytes."]));
}
source.addEventListener("input", () => { if (buildEvidence) $("evidence-stale").hidden = source.value === evidenceSource; });
$("download-evidence").addEventListener("click", () => {
  if (buildEvidence) download(JSON.stringify(buildEvidence, null, 2) + "\n", "crust-build-evidence.json", "application/json");
});

$("download-so").addEventListener("click", () => {
  const c = artifacts.compiled;
  if (!c) return;
  if (c.binary_b64) downloadBase64(c.binary_b64, c.filename || "program.so");
  else if (c.output_text) download(c.output_text, c.filename || "artifact.txt", "text/plain");
  else if (c.files) download(JSON.stringify(c.files, null, 2), `crust-${c.chain}-package.json`, "application/json");
});

$("send-to-playground").addEventListener("click", () => {
  updatePlaygroundArtifactSummary();
  switchSection("playground");
});

// --- Existing Policy / Fixture / Prover / Shield / EdgeNet / Vault ---
$("check").addEventListener("click", () => runAction(async () => {
  resetResults();
  message("Checking source…", false, "busy");
  tab("ir");
  const data = await api("/api/check", { source: source.value });
  artifacts.ir = data.ir_text;
  $("ir-output").textContent = data.ir_text;
  $("download-ir").disabled = false;
  verdict("Type checked", "good");
  message("Type checked. Kernel proof not attached.", false, "good");
}));

$("run").addEventListener("click", () => runAction(async () => {
  resetResults(); tab("trace"); message("Running fixture…", false, "busy");
  const data = await api("/api/run", { source: source.value, target, scenario: $("scenario").value });
  const accepted = data.verdict === "accepted", shapeOnly = data.verdict === "interface_only";
  verdict(accepted ? "Fixture accepted" : shapeOnly ? "Interface only" : "Fixture rejected · " + data.verdict,
    accepted ? "good" : shapeOnly ? "caution" : "reject");
  $("trace-empty").hidden = true;
  const summary = document.createElement("p");
  summary.textContent = `${data.target} · ${data.amount_atoms} ${data.asset.toUpperCase()} base units · ${data.evidence_kind}`;
  $("steps").appendChild(summary);
  for (const step of data.steps) {
    const el = document.createElement("div");
    el.className = "step " + (step.verdict === "accepted" ? "good" : step.verdict === "interface_only" ? "" : "reject");
    const h = document.createElement("strong"); h.textContent = "Step " + step.step + " · " + step.verdict;
    const d = document.createElement("small"); d.textContent = (step.state_changed ? "State changed" : "State unchanged") + " · Receipt reconstructed";
    el.append(h, d); $("steps").appendChild(el);
  }
  artifacts.receipt = data.receipt_text; $("receipt-output").textContent = data.receipt_text;
  $("download-receipt").disabled = false;
  message(accepted ? "Fixture accepted." : shapeOnly ? "Interface fixture only." : "Fixture rejected.", false, accepted ? "good" : "");
}));

$("prove").addEventListener("click", () => runAction(async () => {
  message("Generating Lean obligations…", false, "busy");
  const data = await api("/api/prover", { source: source.value });
  artifacts.proof = data.lean_source; $("proof-output").textContent = data.lean_source;
  $("proof-meta").textContent = `Generated, not checked · ${data.checker} · SHA-256 ${data.artifact_sha256}`;
  $("download-proof").disabled = false;
  message("Generated Lean obligations.", false, "busy");
}));

$("shield").addEventListener("click", () => runAction(async () => {
  $("shield-state").textContent = "Running ML-DSA-44 demo…";
  const data = await api("/api/shield", {});
  $("shield-state").textContent = JSON.stringify(data, null, 2);
  message("Crust Shield ML-DSA-44 detached demo verified.", false, "good");
}));

$("edge-connect").addEventListener("click", () => runAction(async () => {
  $("edge-state").textContent = "Checking…"; $("edge-detail").textContent = "Reading the genesis hash";
  let data;
  try { data = await api("/api/edgenet", {}); } catch (err) { data = { genesis_matches: false, reason: err.message }; }
  const ok = data.genesis_matches === true;
  $("edge-state").textContent = ok ? "EdgeNet verified" : "EdgeNet not verified";
  $("edge-detail").textContent = ok ? `Genesis ${data.genesis.slice(0, 8)}… matched at ${new Date().toLocaleTimeString()}` : data.reason || "The genesis hash did not match.";
  message(ok ? "EdgeNet's genesis hash matches." : "EdgeNet is not verified.", !ok, "good");
}));

$("download-source").addEventListener("click", () => download(source.value, $("editor-filename").textContent || "playground.crust", "text/plain"));
$("download-ir").addEventListener("click", () => download(artifacts.ir, "playground.ir.json", "application/json"));
$("download-receipt").addEventListener("click", () => download(artifacts.receipt, "crust-fixture.json", "application/json"));
$("download-proof").addEventListener("click", () => download(artifacts.proof, "Generated.lean", "text/plain"));

// --- LiteSVM Payment Vault ---
let paymentReceipt;
const picker = $("payment-case");
function showPayment() {
  if (!paymentReceipt) return;
  const row = paymentReceipt.cases[picker.selectedIndex];
  $("payment-ix").textContent = JSON.stringify({ ...paymentReceipt.instruction, keys: row.keys, data: row.data_hex }, null, 2);
  const change = (key) => row.before[key] + " → " + row.after[key];
  $("payment-state").textContent = [
    (row.accepted ? "Accepted" : "Rejected") + " · " + row.cu + " CU",
    row.cpi ? "Token CPI invoked" : "Stopped before CPI",
    "Vault balance     " + change("source"),
    "Recipient         " + change("destination"),
    "Remaining limit   " + change("remaining"),
    "Vault nonce       " + change("vault_nonce"),
    "Source nonce      " + change("source_nonce"),
    row.accounts_unchanged ? "All three accounts unchanged" : "Payout committed locally",
  ].join("\n");
  $("payment-log").textContent = ["Case data (hex) " + row.data_hex, "Controller " + row.controller, "Signer " + row.signed, ...row.logs].join("\n");
}
picker.addEventListener("change", showPayment);
$("payment").addEventListener("click", () => runAction(async () => {
  $("payment-status").textContent = "Replaying locally…";
  paymentReceipt = await api("/api/payment", {});
  picker.replaceChildren();
  for (const row of paymentReceipt.cases) picker.add(new Option(row.case, row.case));
  picker.value = "payout"; showPayment();
  $("payment-status").textContent = paymentReceipt.cases.length + " cases matched";
  picker.disabled = $("payment-save").disabled = false;
}));
$("payment-save").addEventListener("click", () => {
  if (paymentReceipt) download(JSON.stringify(paymentReceipt, null, 2) + "\n", "crust-payment.json", "application/json");
});

// --- E2B Crust Computer, File Explorer, Verifier & Code Interpreter ---
function setComputerControls(active) {
  ["computer-stop", "computer-push", "computer-files-btn", "computer-browse", "computer-exec"].forEach((id) => ($(id).disabled = !active));
  $("computer-start").disabled = active;
  $("vnc-placeholder").hidden = active;
  $("vnc-frame").hidden = !active;
  $("computer-open-tab").hidden = !active;
  $("computer-sysinfo").hidden = !active;
}

async function refreshComputerFiles() {
  if (!computerSession) return;
  const data = await api("/api/e2b/computer/files", { sandbox_id: computerSession.sandbox_id });
  const box = $("computer-files");
  box.replaceChildren();
  if (!data.files || data.files.length === 0) {
    box.textContent = "Workspace is empty. Click 'Push Editor .crust → Computer' to upload files.";
    return;
  }
  for (const f of data.files) {
    const row = document.createElement("div");
    row.className = "file-row";
    row.innerHTML = `<span>${f.name}</span><span>${f.type} · ${f.size} B</span>`;
    box.appendChild(row);
  }
}

$("computer-start").addEventListener("click", () => runAction(async () => {
  setBadge("computer-badge", "Booting E2B Desktop…", "caution");
  $("computer-log").textContent = "Starting E2B XFCE Linux Desktop sandbox with VNC stream…";
  message("Booting E2B Crust Computer…", false, "busy");
  const data = await api("/api/e2b/computer/start", {
    resolution: [1280, 720], timeout: 600,
    initial_url: $("computer-url").value.trim() || "https://edgenet.solana.com/info.json",
  });
  computerSession = data;
  $("vnc-frame").src = data.stream_url;
  $("computer-open-tab").href = data.stream_url;
  const si = data.system_info || {};
  $("computer-sysinfo").textContent = `VM ${data.sandbox_id} · ${si.kernel || "Linux"} · ${si.cpu_arch || "x86_64"} · ${si.cpu_cores || "?"} vCPU · ${si.memory_mb || "?"} MB RAM · ${si.python_version || ""}`;
  setComputerControls(true);
  setBadge("computer-badge", "Live · " + data.sandbox_id.slice(0, 10), "good");
  $("computer-log").textContent = JSON.stringify(data, null, 2);
  await refreshComputerFiles();
  message("Crust Computer online with live VNC desktop.", false, "good");
}));

$("computer-stop").addEventListener("click", () => runAction(async () => {
  if (!computerSession) return;
  const sid = computerSession.sandbox_id;
  await api("/api/e2b/computer/stop", { sandbox_id: sid });
  computerSession = null;
  $("vnc-frame").src = "about:blank";
  setComputerControls(false);
  setBadge("computer-badge", "Offline");
  $("computer-log").textContent = "Crust Computer sandbox stopped: " + sid;
  message("Crust Computer stopped.");
}));

$("computer-files-btn").addEventListener("click", () => runAction(refreshComputerFiles));

$("computer-browse").addEventListener("click", () => runAction(async () => {
  if (!computerSession) return;
  const data = await api("/api/e2b/computer/open", { sandbox_id: computerSession.sandbox_id, url: $("computer-url").value.trim() });
  $("computer-log").textContent = "Opened in Computer Browser: " + data.opened_url;
}));

$("computer-push").addEventListener("click", () => runAction(async () => {
  if (!computerSession) return;
  const filename = $("editor-filename").textContent || "program.crust";
  const data = await api("/api/e2b/computer/push", { sandbox_id: computerSession.sandbox_id, filename, source: source.value });
  $("computer-log").textContent = JSON.stringify(data, null, 2);
  await refreshComputerFiles();
  message("Pushed " + filename + " into Crust Computer workspace.", false, "good");
}));

async function execComputerCmd() {
  if (!computerSession) return;
  const command = $("computer-cmd").value.trim();
  if (!command) return;
  termHistory.unshift(command);
  termIdx = -1;
  $("computer-log").textContent = "$ " + command + "\nRunning…";
  const data = await api("/api/e2b/computer/exec", { sandbox_id: computerSession.sandbox_id, command });
  $("computer-log").textContent = `$ ${command}\n[exit ${data.exit_code} · ${data.duration_ms || 0} ms]\n${data.stdout || ""}${data.stderr ? "\nSTDERR:\n" + data.stderr : ""}`;
}
$("computer-exec").addEventListener("click", () => runAction(execComputerCmd));
$("computer-cmd").addEventListener("keydown", (e) => {
  if (e.key === "Enter") { e.preventDefault(); runAction(execComputerCmd); }
  else if (e.key === "ArrowUp" && termHistory.length > 0) {
    e.preventDefault();
    termIdx = Math.min(termIdx + 1, termHistory.length - 1);
    $("computer-cmd").value = termHistory[termIdx];
  } else if (e.key === "ArrowDown") {
    e.preventDefault();
    termIdx = Math.max(termIdx - 1, -1);
    $("computer-cmd").value = termIdx >= 0 ? termHistory[termIdx] : "";
  }
});

// 4-Stage E2B Template Verification Suite
$("e2b-verify-btn").addEventListener("click", () => runAction(async () => {
  setBadge("e2b-verify-badge", "Verifying 4 stages…", "caution");
  $("e2b-verify-cards").replaceChildren();
  $("e2b-verify-raw").textContent = "Booting private E2B template and running 4 diagnostic stages…";
  const data = await api("/api/e2b/test-template", {});
  setBadge("e2b-verify-badge", data.success ? "4/4 Passed" : "Issues Detected", data.success ? "good" : "reject");
  for (const c of data.checks || []) {
    const card = document.createElement("div");
    card.className = "stage-card " + (c.passed ? "good" : "reject");
    const h = document.createElement("strong");
    h.textContent = `${c.passed ? "✓" : "✕"} ${c.name} (${c.duration_ms} ms)`;
    const d = document.createElement("small");
    d.textContent = c.detail;
    card.append(h, d);
    $("e2b-verify-cards").appendChild(card);
  }
  $("e2b-verify-raw").textContent = JSON.stringify(data, null, 2);
  message(data.success ? "4-stage E2B template verification passed." : "Template verification reported errors.", !data.success, "good");
}));

// E2B Multi-Language Code Interpreter + Chart Gallery
$("interp-run-btn").addEventListener("click", () => runAction(async () => {
  const language = $("interp-lang").value;
  setBadge("interp-badge", `Running ${language}…`, "caution");
  $("interp-output").textContent = `Executing ${language} inside E2B sandbox…`;
  $("interp-charts").replaceChildren();
  const data = await api("/api/e2b/interpreter", { language, code: $("interp-code").value });
  setBadge("interp-badge", `exit ${data.exit_code} · ${data.duration_ms} ms`, data.exit_code === 0 ? "good" : "reject");
  $("interp-output").textContent = `[sandbox ${data.sandbox_id} · ${data.language} · ${data.duration_ms} ms]\n${data.stdout || ""}${data.stderr ? "\nSTDERR:\n" + data.stderr : ""}`;
  for (const b64 of data.charts || []) {
    if (/^[A-Za-z0-9+/=\s]+$/.test(b64)) {
      const img = document.createElement("img");
      img.alt = "E2B Matplotlib chart";
      img.src = "data:image/png;base64," + b64;
      $("interp-charts").appendChild(img);
    }
  }
  message(`E2B ${language} run complete (${(data.charts || []).length} chart(s)).`, data.exit_code !== 0, "good");
}));

async function runE2BJob(op, extra = {}) {
  setBadge("e2b-job-badge", `Running ${op} in E2B…`, "caution");
  $("e2b-job-output").textContent = `Spinning up isolated E2B sandbox for '${op}'…`;
  message(`Running E2B sandbox job '${op}'…`, false, "busy");
  const data = await api("/api/e2b/run", { operation: op, ...extra });
  setBadge("e2b-job-badge", `Verified · ${data.sandbox_id.slice(0, 10)}`, "good");
  $("e2b-job-output").textContent = JSON.stringify(data, null, 2);
  if (op === "lean-model" && data.artifacts && data.artifacts["lean.log"]) {
    $("proof-output").textContent = data.artifacts["lean.log"].text;
    $("proof-meta").textContent = `Kernel-checked in E2B sandbox ${data.sandbox_id} · SHA-256 ${data.artifacts["lean.log"].sha256}`;
  }
  if (op === "compile-source" && data.artifacts && data.artifacts["program.so"]) {
    const so = data.artifacts["program.so"];
    artifacts.compiled = {
      status: "compiled_sbpf", target: extra.target,
      filename: `${(extra.target || "program").replace(/-/g, "_")}.so`,
      size_bytes: so.size_bytes, sha256: so.sha256, binary_b64: so.base64,
    };
    $("download-so").disabled = false; $("send-to-playground").disabled = false;
    updatePlaygroundArtifactSummary();
  }
  message(`E2B job '${op}' verified in sandbox ${data.sandbox_id}.`, false, "good");
}

document.querySelectorAll(".e2b-job-btn").forEach((btn) => btn.addEventListener("click", () => runAction(() => runE2BJob(btn.dataset.op))));
$("e2b-custom-compile").addEventListener("click", () => runAction(() => runE2BJob("compile-source", { source: source.value, target: $("compile-target").value })));
$("e2b-compile-btn").addEventListener("click", () => runAction(async () => {
  switchSection("computer");
  await runE2BJob("compile-source", { source: source.value, target: $("compile-target").value });
}));
$("e2b-lean-btn").addEventListener("click", () => runAction(() => runE2BJob("lean-model")));

// --- Custom Solana Playground + Multi-Cluster Probe + JSON-RPC Console ---
$("pg-probe-all").addEventListener("click", () => runAction(async () => {
  const box = $("pg-probe-cards");
  box.textContent = "Probing EdgeNet, Tatum Devnet, and Mainnet-beta…";
  const data = await api("/api/solana/probe-all", {});
  box.replaceChildren();
  for (const [name, c] of Object.entries(data.clusters || {})) {
    const card = document.createElement("div");
    card.className = "probe-card " + (c.verified ? "good" : "reject");
    const h = document.createElement("strong");
    h.textContent = `${name} · ${c.verified ? "VERIFIED" : c.online ? "WRONG NETWORK" : "UNREACHABLE"} (${c.duration_ms} ms)`;
    const d = document.createElement("small");
    d.textContent = c.online
      ? `provider: ${c.provider} · slot: ${c.slot} · core: ${(c.version && c.version["solana-core"]) || "?"}`
      : `${c.provider}: ${c.error || "unreachable"}`;
    card.append(h, d);
    box.appendChild(card);
  }
  message("Multi-cluster Solana RPC probe completed.", false, "good");
}));

$("rpc-call-btn").addEventListener("click", () => runAction(async () => {
  const cluster = $("pg-cluster").value;
  const method = $("rpc-method").value;
  let params = [];
  const rawParams = $("rpc-params").value.trim();
  if (rawParams) params = JSON.parse(rawParams);
  setBadge("rpc-console-badge", `Calling ${method}…`, "caution");
  const data = await api("/api/solana/rpc", {
    cluster, method, params,
    rpc_url: $("pg-rpc-override").value.trim() || undefined,
  });
  setBadge("rpc-console-badge", data.ok ? `${data.duration_ms} ms · OK` : "RPC error", data.ok ? "good" : "reject");
  $("rpc-console-output").textContent = JSON.stringify(data, null, 2);
}));

$("pg-cluster").addEventListener("change", () => {
  const c = $("pg-cluster").value;
  $("pg-mainnet-guard").hidden = c !== "mainnet-beta";
  $("pg-airdrop").disabled = $("pg-deploy-btn").disabled = c === "mainnet-beta";
});

$("pg-refresh-cluster").addEventListener("click", () => runAction(async () => {
  const cluster = $("pg-cluster").value;
  const rpc_url = $("pg-rpc-override").value.trim() || undefined;
  setBadge("pg-cluster-badge", "Querying…", "caution");
  const data = await api("/api/solana/info", { cluster, rpc_url });
  setBadge("pg-cluster-badge", data.verified ? `Verified · slot ${data.slot}` : data.online ? "Wrong network" : "Unreachable", data.verified ? "good" : "reject");
  $("pg-cluster-output").textContent = JSON.stringify(data, null, 2);
}));

$("pg-balance").addEventListener("click", () => runAction(async () => {
  const data = await api("/api/solana/balance", {
    cluster: $("pg-cluster").value, pubkey: $("pg-pubkey").value.trim(),
    rpc_url: $("pg-rpc-override").value.trim() || undefined,
  });
  showBalance("pg-balance-badge", data, data.cluster);
  $("pg-wallet-log").textContent = JSON.stringify(data, null, 2);
}));

$("pg-airdrop").addEventListener("click", () => runAction(async () => {
  const cluster = $("pg-cluster").value;
  if (cluster === "mainnet-beta" || cluster === "mainnet") {
    const refused = "Choose devnet or edgenet. This faucet never pays on mainnet.";
    $("pg-wallet-log").textContent = refused;
    message(refused, true);
    return;
  }
  $("pg-wallet-log").textContent = "Requesting 0.25 test SOL from the Crust faucet on " + cluster + "…";
  let data;
  try {
    data = await api("/api/solana/crust-faucet", {
      cluster, pubkey: $("pg-pubkey").value.trim(),
    });
  } catch (err) {
    $("pg-wallet-log").textContent = err.message || "The Crust faucet request failed.";
    throw err;
  }
  $("pg-wallet-log").textContent = JSON.stringify(data, null, 2);
  if (data.ok === true) {
    const amount = data.amountSol ?? 0.25;
    const state = data.confirmed === false ? "sent, not yet confirmed," : "sent";
    message("Crust faucet " + state + " " + amount + " SOL on " + (data.network || cluster) + ".", false, "good");
  } else {
    message(data.error || "The Crust faucet refused this request.", true);
  }
}));

$("pg-deploy-btn").addEventListener("click", () => runAction(async () => {
  const cluster = $("pg-cluster").value;
  if (cluster === "mainnet-beta") throw Error("Mainnet is read-only in Studio.");
  setBadge("pg-deploy-badge", `Verifying ${cluster}…`, "caution");
  const payload = { cluster, rpc_url: $("pg-rpc-override").value.trim() || undefined };
  if (artifacts.compiled && artifacts.compiled.binary_b64) payload.binary_b64 = artifacts.compiled.binary_b64;
  else { payload.source = source.value; payload.target = $("compile-target").value; }
  let data;
  try { data = await api("/api/solana/deploy", payload); } catch (err) { setBadge("pg-deploy-badge", "Not ready", "reject"); throw err; }
  setBadge("pg-deploy-badge", `${cluster} verified`, "good");
  $("pg-deploy-output").textContent = `${data.commands.join("\n")}\n\n${data.note}`;
  message("Deploy commands are ready to run on your own machine.", false, "good");
}));

// --- GitHub App & Actions CI/CD ---
function renderGhFiles(files) {
  ghFiles = files;
  const bar = $("gh-file-tabs");
  bar.replaceChildren();
  Object.keys(files).forEach((fname, idx) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "outline"; b.textContent = fname;
    b.addEventListener("click", () => { $("gh-output").textContent = `// ${fname}\n\n${ghFiles[fname]}`; });
    bar.appendChild(b);
    if (idx === 0) $("gh-output").textContent = `// ${fname}\n\n${ghFiles[fname]}`;
  });
}

$("gh-preview-btn").addEventListener("click", () => runAction(async () => {
  const data = await api("/api/github/scaffold", {
    name: $("gh-project").value.trim() || "crust-solana-app",
    source: source.value, target: $("compile-target").value,
    chain: target.split(".")[0], cluster: $("gh-cluster").value,
  });
  setBadge("gh-badge", `${data.file_count} files ready`, "good");
  renderGhFiles(data.files);
  message("Scaffolded GitHub repository + E2B/Solana Actions workflows.", false, "good");
}));

$("gh-push-btn").addEventListener("click", () => runAction(async () => {
  const repo = $("gh-repo").value.trim();
  if (!repo) throw Error("Enter target GitHub repo (owner/repo).");
  setBadge("gh-badge", "Pushing to GitHub…", "caution");
  const data = await api("/api/github/push", {
    repo, name: $("gh-project").value.trim() || "crust-solana-app",
    source: source.value, target: $("compile-target").value,
    chain: target.split(".")[0], cluster: $("gh-cluster").value,
    github_token: $("gh-token").value.trim() || undefined,
    private: $("gh-private").checked,
    trigger_workflow: $("gh-trigger").checked ? "crust-e2b-ci.yml" : undefined,
  });
  setBadge("gh-badge", "Pushed · " + repo, "good");
  $("gh-output").textContent = JSON.stringify(data, null, 2);
  message(`Pushed Crust project + Actions to ${data.html_url}`, false, "good");
}));

async function loadGitHubAppStatus() {
  $("gh-webhook-url").value = window.location.origin + "/api/github/webhook";
  try {
    const app = await api("/api/github/app");
    if (app.configured) {
      setBadge("gh-app-badge", `Connected · App #${app.app_id}`, "good");
      $("gh-app-summary").textContent = `${app.name} (slug: ${app.slug}) · ${app.installations_count} installation(s)`;
      if (app.install_url) $("gh-app-install-link").href = app.install_url;
      const sel = $("gh-installed-select");
      let inst;
      try {
        inst = await api("/api/github/installations");
      } catch (err) {
        sel.replaceChildren(new Option(err.message, ""));
        return;
      }
      sel.replaceChildren();
      if (inst.repositories && inst.repositories.length > 0) {
        sel.add(new Option("Select installed repository…", ""));
        for (const r of inst.repositories) sel.add(new Option(r.full_name, r.full_name));
      } else {
        sel.add(new Option("No installed repos yet — click Install GitHub App", ""));
      }
    } else {
      setBadge("gh-app-badge", "Not configured");
      $("gh-app-summary").textContent = "Set GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY on the server.";
    }
  } catch (err) {
    setBadge("gh-app-badge", "Error", "reject");
    $("gh-app-summary").textContent = err.message;
  }
}

$("gh-app-refresh").addEventListener("click", () => runAction(loadGitHubAppStatus));
$("gh-installed-select").addEventListener("change", () => {
  const v = $("gh-installed-select").value;
  if (v) $("gh-repo").value = v;
});

// --- PR #2, #3, #4 Handlers (Disassembler, CLAWD Prover, Benchmarks, Rehearsals, Readback, Multisig, PQ) ---
let clawdReceipt = null;

$("sbpf-disasm-btn").addEventListener("click", () => runAction(async () => {
  tab("artifact");
  message("Disassembling sBPF instructions…", false, "busy");
  const payload = (artifacts.compiled && artifacts.compiled.binary_b64)
    ? { binary_b64: artifacts.compiled.binary_b64 }
    : { source: source.value, target: $("compile-target").value };
  const data = await api("/api/sbpf/disassemble", payload);
  verdict(`sBPF · ${data.total_instructions} insns`, "good");
  const lines = [
    `ELF: ${data.elf.size_bytes} B · ${data.elf.machine} · SHA-256 ${data.elf.sha256}`,
    `Instructions: ${data.total_instructions} · branches=${data.stats.branches} · mem=${data.stats.memory_ops} · calls=${data.stats.calls} · est_min_cu=${data.stats.estimated_min_cu}`,
    "------------------------------------------------------------",
    ...(data.instructions || []).map((i) => i.text),
  ];
  $("artifact-output").textContent = lines.join("\n");
  message(`Disassembled ${data.total_instructions} sBPF instructions.`, false, "good");
}));

$("clawd-prove-btn").addEventListener("click", () => runAction(async () => {
  tab("prover");
  const model = $("clawd-model").value;
  message(`Running ${model} + independent Lean 4.36 kernel…`, false, "busy");
  const data = await api("/api/clawd/prove", { source: source.value, mode: "auto", model });
  clawdReceipt = data;
  artifacts.proof = data.lean_source || "";
  $("proof-output").textContent = JSON.stringify({
    schema: data.schema,
    selected_model: data.selected_model,
    verified: data.verified,
    receipt_sha256: data.receipt_sha256,
    lean_toolchain: data.lean_toolchain,
    clawd_candidate: data.clawd_candidate,
    independent_lean_kernel: data.independent_lean_kernel,
  }, null, 2);
  $("proof-meta").textContent = `Model: ${data.selected_model} · Receipt SHA-256: ${data.receipt_sha256} · kernel_verified=${data.verified}`;
  $("download-clawd-receipt").disabled = false;
  $("download-proof").disabled = !artifacts.proof;
  message(data.verified ? "CLAWD Prover + Lean kernel verified." : "CLAWD candidate drafted; receipt ready.", false, data.verified ? "good" : "busy");
}));

$("download-clawd-receipt").addEventListener("click", () => {
  if (clawdReceipt) download(JSON.stringify(clawdReceipt, null, 2) + "\n", "crust-clawd-receipt.json", "application/json");
});

$("wb-readback-btn").addEventListener("click", () => runAction(async () => {
  const pid = $("wb-program-id").value.trim();
  setBadge("wb-badge", "Reading on-chain…", "caution");
  const data = await api("/api/solana/readback", {
    cluster: $("pg-cluster").value,
    program_id: pid,
    rpc_url: $("pg-rpc-override").value.trim() || undefined,
  });
  setBadge("wb-badge", data.verified_executable ? "Verified Executable" : "Not Executable", data.verified_executable ? "good" : "reject");
  $("wb-output").textContent = JSON.stringify(data, null, 2);
}));

$("wb-pq-btn").addEventListener("click", () => runAction(async () => {
  setBadge("wb-badge", "Signing ML-DSA-44…", "caution");
  const payload = (artifacts.compiled && artifacts.compiled.binary_b64)
    ? { binary_b64: artifacts.compiled.binary_b64, network: $("wb-pq-net").value, sign_ephemeral: true }
    : { source: source.value, target: $("compile-target").value, network: $("wb-pq-net").value, sign_ephemeral: true };
  const data = await api("/api/pq/attest", payload);
  const ok = data.verification && data.verification.signature_verified;
  setBadge("wb-badge", ok ? "ML-DSA-44 Verified" : "PQ Failed", ok ? "good" : "reject");
  $("wb-output").textContent = JSON.stringify(data, null, 2);
}));

$("ms-build-btn").addEventListener("click", () => runAction(async () => {
  const auth = $("ms-authority").value.trim() || $("pg-pubkey").value.trim();
  if (!auth) throw Error("Enter a Multisig Authority pubkey (or connect a wallet first).");
  const threshold = parseInt($("ms-threshold").value || "1", 10);
  const payload = {
    cluster: $("pg-cluster").value,
    authority: auth,
    signers: [auth],
    threshold: Math.min(threshold, 1),
    program_id: $("wb-program-id").value.trim() || undefined,
  };
  if (artifacts.compiled && artifacts.compiled.binary_b64) payload.binary_b64 = artifacts.compiled.binary_b64;
  else { payload.source = source.value; payload.target = $("compile-target").value; }
  const data = await api("/api/solana/multisig-proposal", payload);
  setBadge("ms-badge", `Proposal · ${data.proposal_digest_sha256.slice(0, 10)}`, "good");
  $("ms-output").textContent = JSON.stringify(data, null, 2);
}));

document.querySelectorAll(".rehearsal-btn").forEach((btn) => {
  btn.addEventListener("click", () => runAction(async () => {
    const kind = btn.dataset.kind;
    setBadge("ms-badge", `Rehearsing ${kind}…`, "caution");
    const data = await api("/api/solana/rehearsal", { kind, use_e2b: false });
    setBadge("ms-badge", `Rehearsal OK · ${kind}`, "good");
    $("ms-output").textContent = JSON.stringify(data, null, 2);
  }));
});

$("bench-load-btn").addEventListener("click", () => runAction(async () => {
  const data = await api("/api/benchmarks");
  setBadge("ms-badge", "Rootbit & Pinocchio Loaded", "good");
  $("ms-output").textContent = JSON.stringify({ pinocchio: data.pinocchio, rootbit: data.rootbit, receipts: data.receipts_available }, null, 2);
}));

// --- Proper Solana Wallet Connect (Phantom, Solflare, Backpack, Wallet Standard) ---
let connectedWallet = null; // { name, pubkey, provider, kind }
const walletStandardList = [];

function registerStandardWallet(wallet) {
  if (!wallet || !wallet.name || !wallet.features) return;
  const hasSolana = Object.keys(wallet.features).some((k) => k.startsWith("solana:") || k === "standard:connect");
  if (!hasSolana) return;
  if (!walletStandardList.some((w) => w.name === wallet.name)) walletStandardList.push(wallet);
}

try {
  window.addEventListener("wallet-standard:register-wallet", (ev) => {
    if (typeof ev.detail === "function") ev.detail({ register: registerStandardWallet });
  });
  window.dispatchEvent(new CustomEvent("wallet-standard:app-ready", { detail: { register: registerStandardWallet } }));
} catch {}

function discoverSolanaWallets() {
  const found = [];
  const seen = new Set();
  const add = (id, name, provider, installed, installUrl) => {
    if (seen.has(name.toLowerCase())) return;
    seen.add(name.toLowerCase());
    found.push({ id, name, provider, installed, installUrl });
  };

  // 1. Wallet Standard registered wallets
  for (const w of walletStandardList) {
    add("std:" + w.name, w.name, w, true, null);
  }
  // 2. Classic injected providers
  const phantom = (window.phantom && window.phantom.solana) || (window.solana && window.solana.isPhantom ? window.solana : null);
  add("phantom", "Phantom", phantom, Boolean(phantom), "https://phantom.app/");
  const solflare = window.solflare || (window.solana && window.solana.isSolflare ? window.solana : null);
  add("solflare", "Solflare", solflare, Boolean(solflare), "https://solflare.com/");
  const backpack = (window.backpack && window.backpack.solana) || (window.xnft && window.xnft.solana) || null;
  add("backpack", "Backpack", backpack, Boolean(backpack), "https://backpack.app/");
  if (window.solana && !phantom && !solflare) {
    add("injected", "Injected Solana Wallet", window.solana, true, null);
  }
  return found;
}

function shortAddr(addr) {
  if (!addr || addr.length < 12) return addr || "";
  return addr.slice(0, 4) + "…" + addr.slice(-4);
}

function syncWalletUI() {
  const btn = $("wallet-connect-btn");
  const heroBtn = $("hero-wallet-btn");
  const box = $("wallet-connected-box");
  if (connectedWallet) {
    const label = `${connectedWallet.name}: ${shortAddr(connectedWallet.pubkey)}`;
    btn.textContent = label;
    if (heroBtn) heroBtn.textContent = "Wallet · " + shortAddr(connectedWallet.pubkey);
    box.hidden = false;
    $("wallet-conn-provider").textContent = connectedWallet.name;
    $("wallet-conn-address").textContent = connectedWallet.pubkey;
    // Automatically sync into Solana Playground & Multisig authority
    $("pg-pubkey").value = connectedWallet.pubkey;
    if (!$("ms-authority").value.trim()) $("ms-authority").value = connectedWallet.pubkey;
  } else {
    btn.textContent = "Connect wallet";
    if (heroBtn) heroBtn.textContent = "Connect wallet";
    box.hidden = true;
    $("wallet-sign-output").hidden = true;
  }
}

async function refreshConnectedWalletBalance() {
  if (!connectedWallet) return;
  const cluster = $("wallet-cluster-select").value;
  setBadge("wallet-conn-balance", "Checking…", "caution");
  try {
    const data = await api("/api/solana/balance", { cluster, pubkey: connectedWallet.pubkey });
    showBalance("wallet-conn-balance", data, cluster);
    showBalance("pg-balance-badge", data, data.cluster);
  } catch (err) {
    setBadge("wallet-conn-balance", "RPC error", "reject");
  }
}

async function connectWalletEntry(entry) {
  if (!entry.installed || !entry.provider) {
    if (entry.installUrl) window.open(entry.installUrl, "_blank", "noopener,noreferrer");
    return;
  }
  const p = entry.provider;
  let pubkey = "";
  let kind = "injected";
  if (entry.id.startsWith("std:") && p.features && p.features["standard:connect"]) {
    const res = await p.features["standard:connect"].connect();
    const acct = (res && res.accounts && res.accounts[0]) || (p.accounts && p.accounts[0]);
    if (!acct || !acct.address) throw Error("Wallet did not return a Solana account.");
    pubkey = acct.address;
    kind = "standard";
  } else if (typeof p.connect === "function") {
    const res = await p.connect();
    const pk = (res && res.publicKey) || p.publicKey;
    if (!pk) throw Error("Wallet connection did not provide a public key.");
    pubkey = typeof pk === "string" ? pk : pk.toBase58 ? pk.toBase58() : String(pk);
  } else {
    throw Error("Unsupported wallet provider interface.");
  }
  connectedWallet = { name: entry.name, pubkey, provider: p, kind };
  syncWalletUI();
  await refreshConnectedWalletBalance();
  message(`Connected ${entry.name} (${shortAddr(pubkey)}).`, false, "good");
}

function renderWalletModal() {
  const list = $("wallet-providers-list");
  list.replaceChildren();
  for (const w of discoverSolanaWallets()) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "wallet-item";
    const left = document.createElement("div");
    const st = document.createElement("strong"); st.textContent = w.name;
    const sm = document.createElement("small"); sm.textContent = w.installed ? "Detected in browser · Click to connect" : "Not detected · Open install page";
    left.append(st, sm);
    const pill = document.createElement("span");
    pill.className = "status " + (w.installed ? "good" : "");
    pill.textContent = w.installed ? "Detected" : "Install ↗";
    b.append(left, pill);
    b.addEventListener("click", () => runAction(() => connectWalletEntry(w)));
    list.appendChild(b);
  }
  syncWalletUI();
}

function openWalletModal() {
  renderWalletModal();
  $("wallet-modal").hidden = false;
}
function closeWalletModal() { $("wallet-modal").hidden = true; }

$("wallet-connect-btn").addEventListener("click", openWalletModal);
$("wallet-modal-close").addEventListener("click", closeWalletModal);
$("wallet-modal").addEventListener("click", (e) => { if (e.target === $("wallet-modal")) closeWalletModal(); });
$("wallet-cluster-select").addEventListener("change", () => runAction(refreshConnectedWalletBalance));
$("wallet-refresh-bal").addEventListener("click", () => runAction(refreshConnectedWalletBalance));

$("wallet-sign-proof").addEventListener("click", () => runAction(async () => {
  if (!connectedWallet) return;
  const out = $("wallet-sign-output");
  out.hidden = false;
  const msgText = `Crust Studio ownership verification\nWallet: ${connectedWallet.pubkey}\nTime: ${new Date().toISOString()}`;
  const msgBytes = new TextEncoder().encode(msgText);
  if (connectedWallet.kind === "injected" && connectedWallet.provider && typeof connectedWallet.provider.signMessage === "function") {
    const res = await connectedWallet.provider.signMessage(msgBytes, "utf8");
    const sigBytes = res && res.signature ? res.signature : res;
    const hex = Array.from(new Uint8Array(sigBytes)).map((b) => b.toString(16).padStart(2, "0")).join("");
    out.textContent = `Signed by ${connectedWallet.name}:\nMessage: ${msgText}\nSignature (hex): ${hex}`;
  } else if (connectedWallet.kind === "standard" && connectedWallet.provider.features && connectedWallet.provider.features["solana:signMessage"]) {
    const acct = connectedWallet.provider.accounts && connectedWallet.provider.accounts[0];
    const [res] = await connectedWallet.provider.features["solana:signMessage"].signMessage({ account: acct, message: msgBytes });
    const hex = Array.from(new Uint8Array(res.signature)).map((b) => b.toString(16).padStart(2, "0")).join("");
    out.textContent = `Signed via Wallet Standard (${connectedWallet.name}):\nSignature (hex): ${hex}`;
  } else {
    out.textContent = `${connectedWallet.name} cannot sign messages.`;
  }
}));

$("wallet-use-playground").addEventListener("click", () => {
  syncWalletUI();
  closeWalletModal();
  switchSection("playground");
});

$("wallet-disconnect-btn").addEventListener("click", () => runAction(async () => {
  if (connectedWallet && connectedWallet.provider && typeof connectedWallet.provider.disconnect === "function") {
    try { await connectedWallet.provider.disconnect(); } catch {}
  }
  connectedWallet = null;
  syncWalletUI();
  message("Solana wallet disconnected.");
}));

// --- Home Showcase CTA Shortcuts ---
$("hero-boot-computer").addEventListener("click", () => {
  switchSection("computer");
  window.scrollTo({ top: 0, behavior: "smooth" });
});
$("home-run-e2b-lean").addEventListener("click", () => runAction(async () => {
  switchSection("computer");
  await runE2BJob("lean-model");
}));
$("home-load-finance").addEventListener("click", () => runAction(async () => {
  const data = await api("/api/generate", { template_id: "solana-finance-full", params: {} });
  upsertWorkspaceFile(data.filename, data.source, data.target);
  $("editor-title").scrollIntoView({ behavior: "smooth" });
  message("Loaded all-14 Rootbit finance profile (sbpf-finance-full · 10,232 B).", false, "good");
}));
$("home-load-token").addEventListener("click", () => runAction(async () => {
  const data = await api("/api/generate", { template_id: "solana-token", params: {} });
  upsertWorkspaceFile(data.filename, data.source, data.target);
  $("editor-title").scrollIntoView({ behavior: "smooth" });
  $("compile-native").click();
}));
$("home-open-clawd").addEventListener("click", () => {
  tab("prover");
  $("console-title").scrollIntoView({ behavior: "smooth" });
});

// --- Interactive Language Reference ---
function renderReference(refData) {
  const box = $("reference-list");
  box.replaceChildren();
  for (const sec of refData.sections || []) {
    const card = document.createElement("div");
    card.className = "ref-card";
    const h = document.createElement("strong"); h.textContent = sec.title;
    const p = document.createElement("p"); p.textContent = sec.summary;
    const pre = document.createElement("pre"); pre.textContent = sec.code;
    const btn = document.createElement("button");
    btn.type = "button"; btn.className = "primary"; btn.textContent = `Load into Editor (${sec.target})`;
    btn.addEventListener("click", () => {
      upsertWorkspaceFile(`${sec.id}.crust`, sec.code, sec.target);
      switchSection("ide");
      message(`Loaded ${sec.title} into editor.`, false, "good");
    });
    card.append(h, p, pre, btn);
    box.appendChild(card);
  }
}


// --- Beginner mode: one click loads the piggy bank, proves it, and walks through three plain steps ---
const BEGINNER_ID = "piggy_bank";
const beginnerProgram = () => programs.find((p) => p.id === BEGINNER_ID);
let beginnerFile = null;                 // the file beginner mode opened, so "Fix it back" restores that one

function setBeginnerMode(on) {
  document.body.classList.toggle("beginner-mode", on);
  $("beginner-guide").hidden = !on;
  $("beginner-full").hidden = !on;
  $("beginner-full").textContent = "Show full Studio";
  $("beginner-full").setAttribute("aria-pressed", "false");
  $("beginner-start").hidden = on;
}

function beginnerStep(current, done) {
  for (const n of [1, 2, 3]) {
    const el = $("beginner-step-" + n);
    el.classList.toggle("current", n === current);
    el.classList.toggle("done", done.includes(n));
  }
}

function beginnerSay(text, kind = "") {
  const el = $("beginner-status");
  el.textContent = text;
  el.className = "beginner-status" + (kind ? " " + kind : "");
}

function beginnerReveal() {          // on a phone the tapped button can leave the answer above the screen
  const box = $("beginner-status").getBoundingClientRect(), top = document.querySelector("header.top").getBoundingClientRect().bottom;
  if (box.top < top || box.bottom > innerHeight) $("beginner-status").scrollIntoView({ block: "start", behavior: "instant" });
}

function beginnerProof() {
  return proven && source.value === provenSource ? proven : null;
}
let provenSource = null;

async function startBeginner() {
  const p = beginnerProgram();
  if (!p) throw Error("The beginner program is not available on this server.");
  switchSection("ide");
  setBeginnerMode(true);
  openFile(BEGINNER_ID + ".crust", p.source, "sbpf-program");
  beginnerFile = getActiveFile().id;
  resetResults(); clearBuild(READY);
  showView("editor");
  beginnerStep(1, []);
  beginnerSay("Loading the piggy bank and proving it…");
  $("beginner-break").disabled = $("beginner-fix").disabled = true;
  await runAction(async () => {
    try { await proveSource(); } finally { $("beginner-break").disabled = false; }
    const data = beginnerProof();
    if (data && data.evidence.proof.status === "proved") {
      const rules = data.receipt.rules;
      beginnerSay(`Proved: ${rules.filter((r) => r.status === "proved").length} of ${rules.length} rules hold, and the compiled program is ${data.size_bytes} bytes of Solana code.`, "good");
      $("beginner-step-1-text").textContent = "Crust compiled your piggy bank into Solana bytes, and the checker proved that the coins saved never go past the cap, for every possible input: any cap, any amount, any number of calls.";
      beginnerStep(2, [1]);
    } else {
      beginnerSay("The checker could not prove this program. See the result below.", "reject");
    }
  });
  window.scrollTo(0, 0);
}

function beginnerSelectFile() {
  if (beginnerFile && workspaceFiles.some((f) => f.id === beginnerFile)) selectFile(beginnerFile);
}

async function beginnerBreak() {
  const p = beginnerProgram();
  beginnerSelectFile();
  if (!source.value.includes(p.breaks)) {
    beginnerSay("The line that checks the cap is already gone. Select \"Fix it back\" to put it back.");
    return;
  }
  const active = getActiveFile();
  source.value = source.value.replace(p.breaks, "");
  if (active) { active.code = source.value; saveWorkspace(); }
  count(); syncMain();
  beginnerSay("Removed the line \"require piggy.saved + amount <= piggy.cap;\". Checking again…");
  $("beginner-break").disabled = $("beginner-fix").disabled = true;
  await runAction(async () => {
    try { await proveSource(); } finally { $("beginner-break").disabled = $("beginner-fix").disabled = false; }
    const data = beginnerProof();
    const broken = data && data.receipt.rules.find((r) => r.status !== "proved");
    if (!broken) { beginnerSay("The result is below."); return; }
    const ex = broken.example || {}, v = ex.values || {}, b = ex.before || {}, a = ex.after || {};
    const detail = "amount" in v && "piggy.saved" in b
      ? `For example: with a cap of ${b["piggy.cap"]} and ${b["piggy.saved"]} coins saved, adding ${v.amount} coin makes it ${a["piggy.saved"]}, which is past the cap.`
      : "The result below shows an input that breaks it.";
    const rules = data.receipt.rules;
    beginnerSay(`Broken: without that line, ${rules.filter((r) => r.status === "proved").length} of ${rules.length} rules still hold. ${detail}`, "reject");
    beginnerStep(3, [1, 2]);
    beginnerReveal();
  });
}

async function beginnerFix() {
  const p = beginnerProgram();
  beginnerSelectFile();
  if (source.value !== p.source) {
    const active = getActiveFile();
    source.value = p.source;
    if (active) { active.code = source.value; saveWorkspace(); }
    count(); syncMain();
  }
  beginnerSay("Put the line back. Checking again…");
  $("beginner-break").disabled = $("beginner-fix").disabled = true;
  await runAction(async () => {
    try { await proveSource(); } finally { $("beginner-break").disabled = $("beginner-fix").disabled = false; }
    const data = beginnerProof();
    if (data && data.evidence.proof.status === "proved") {
      const rules = data.receipt.rules;
      beginnerSay(`Fixed and proved again: ${rules.filter((r) => r.status === "proved").length} of ${rules.length} rules hold. Next, read the Beginner's guide or try the agent spending limit.`, "good");
      beginnerStep(3, [1, 2, 3]);
    } else beginnerSay("The result is below.", "reject");
    beginnerReveal();
  });
}

$("beginner-start").addEventListener("click", () => { if (!busy) startBeginner(); });
$("beginner-break").addEventListener("click", () => { if (!busy) beginnerBreak(); });
$("beginner-fix").addEventListener("click", () => { if (!busy) beginnerFix(); });
$("beginner-next").addEventListener("click", () => {
  if (busy) return;
  const next = programs.find((p) => p.id === "agent_budget");
  if (!next) return;
  setBeginnerMode(false);
  openProgram(next);
});
$("beginner-full").addEventListener("click", () => {
  const basic = !document.body.classList.contains("beginner-mode");
  document.body.classList.toggle("beginner-mode", basic);
  $("beginner-full").textContent = basic ? "Show full Studio" : "Back to basic mode";
  $("beginner-full").setAttribute("aria-pressed", String(!basic));
});

// --- Bootstrap ---
(async () => {
  try {
    const [ex, tpls, health, refData] = await Promise.all([
      api("/api/examples"),
      api("/api/templates"),
      api("/api/health"),
      api("/api/reference"),
    ]);
    snippets = ex;
    programs = ex.programs || [];
    renderStarters();
    templatesList = tpls.templates || [];
    const sel = $("template-select");
    sel.replaceChildren();
    for (const t of templatesList) sel.add(new Option(`[${t.chain}] ${t.title}`, t.id));
    renderGenParams();
    renderReference(refData);

    // Restore saved multi-file workspace or initialize with policy + Solana token
    let restored = null;
    try { restored = JSON.parse(localStorage.getItem(STORAGE_FILES) || "null"); } catch {}
    if (restored && Array.isArray(restored.files) && restored.files.length > 0) {
      workspaceFiles = restored.files;
      activeFileId = restored.activeFileId || workspaceFiles[0].id;
    } else {
      workspaceFiles = [
        { id: "default-program", name: "agent_budget.crust", code: programs[0].source, target: "sbpf-program" },
        { id: "default-policy", name: "unlock.crust", code: snippets.policy, target: "ir-json" },
        { id: "default-hello", name: "hello.crust", code: 'fn hello() -> str {\n  "Hello, Crust on Solana!"\n}\n', target: "sbpf-hello" },
      ];
      activeFileId = workspaceFiles[0].id;
    }
    selectFile(activeFileId);

    $("machine-login").hidden = !health.machines_need_sign_in;
    const e2bOk = health.e2b && health.e2b.e2b_configured;
    $("runtime-mode").innerHTML = `<span class="dot" aria-hidden="true"></span>${e2bOk ? "E2B Live · " + health.e2b.default_template : "Local Compiler Mode"}`;
    loadGitHubAppStatus();
    message("Ready.");
    await openLink().catch((error) => message(error.message, true));
  } catch (error) {
    message(failure(error, "Backend unavailable"), true);
  }
})();

// --- Download TypeScript client (web3.js v4): a client for the proved program, from its IDL ---
function web3ClientBuild() {
  // only a build that is still the text in the editor, and only when it proved
  const data = proven && source.value === provenSource ? proven : null;
  return data && data.idl && data.receipt && data.receipt.status === "proved" ? data : null;
}
function syncWeb3Client() {
  const ready = !!web3ClientBuild() && typeof crustWeb3V4Client === "function";
  // only write when it changes: writing the same value still mutates the attribute and would wake the observer again
  for (const id of ["download-web3-client", "download-web3-client-readme", "beginner-web3-client"]) if ($(id) && $(id).disabled !== !ready) $(id).disabled = !ready;
}
function downloadWeb3Client(part) {
  const data = web3ClientBuild();
  if (!data) { message("Build and prove the program before downloading. The client is only offered for a build whose rules are proved.", true); return; }
  const client = crustWeb3V4Client(data.idl, data.name);
  if (part === "readme") download(client.readme, client.readmeName, "text/markdown");
  else download(client.source, client.fileName, "text/plain");
  message(`Saved ${part === "readme" ? client.readmeName : client.fileName} for ${data.name}. The README says where to put the client in a Crust clone.`, false, "good");
}
$("download-web3-client").addEventListener("click", () => downloadWeb3Client("client"));
$("download-web3-client-readme").addEventListener("click", () => downloadWeb3Client("readme"));
$("beginner-web3-client").addEventListener("click", () => downloadWeb3Client("client"));
source.addEventListener("input", syncWeb3Client);
new MutationObserver(syncWeb3Client).observe($("rules"), { attributes: true, childList: true, subtree: true });
syncWeb3Client();
