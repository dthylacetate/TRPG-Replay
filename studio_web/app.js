/* TRPG-Replay Studio — VS Code Desktop IDE Frontend
 * Full parity with 回声工坊 (MediaDef / CharTable / RplGenLog / Config / Preferences)
 * + Storyboard, 1080p Frame Preview, Local TTS, SealDice Log Parser, AI Copilot
 */

const THEME_LABELS = {
  light: "亮色工坊",
  "dark-hc": "VS Code 高对比",
  "dark-modern": "VS Code 深灰",
};
const THEME_ORDER = ["light", "dark-hc", "dark-modern"];

const state = {
  schema: null,
  preferences: {},
  uiTheme: localStorage.getItem("trpg_ui_theme") || "light",
  engineInfo: { engine: "Python", version: "0.1.0", rust_available: false },
  rglEditor: null,
  projects: [],
  projectPath: null,
  project: null,
  projectMtime: 0,
  voices: [],
  emotions: ["neutral", "happy", "angry", "sad", "panic", "whisper", "sarcastic", "serious"],
  agentBusy: false,
  // Multi-tab workbench
  tabs: [],          // [{ id, kind: 'script'|'media'|'char'|'settings', title, key, subkey? }]
  activeTabId: null,
  // Script & Rust telemetry state
  scriptMode: "storyboard", // 'storyboard' | 'code'
  selectedLines: new Set(),
  lastPreviewLine: null,
  lastAnalysis: null,
  sbFilter: "all",
  sbQuery: "",
  sbOffset: 0,
  sbLimit: 200,
  charSearchQuery: "",
  // Media editor state
  mediaSelectedKey: null,
  // Char editor state
  charSelectedSub: null,
  // Settings state
  settingsCat: "project",
  // Templates state
  templates: [],
  selectedTemplateId: null,
  // Manual & RGL Command Reference state
  manual: null,
  manualMode: "commands", // 'commands' | 'guides'
  manualCat: "all",
  manualQuery: "",
  // Bottom panel & live console log state
  bottomTab: "preview", // 'preview' | 'console'
  logSeq: 0,
  logEntries: [],
  logFilter: "ALL",
  unreadErrors: 0,
  // Agent state
  chatMessages: [],
  agentConfig: {},
};

const CAT_COLORS = {
  Pos: "#eda63b",
  Text: "#e384e3",
  Bubble: "#729acc",
  Animation: "#29d698",
  Background: "#a690e0",
  Audio: "#51b858",
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function toast(msg, type = "info", ms = 3200) {
  const c = $("toast-container");
  const el = document.createElement("div");
  el.className = `toast ${type}`;
  el.textContent = msg;
  c.appendChild(el);
  setTimeout(() => el.remove(), ms);
}

async function api(url, opts = {}) {
  const init = { cache: "no-store", headers: { "Content-Type": "application/json" }, ...opts };
  if (init.body && typeof init.body !== "string") init.body = JSON.stringify(init.body);
  const res = await fetch(url, init);
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = j.detail || j.error || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("application/json") ? res.json() : res;
}

function hasNativeDialog() {
  return !!(window.pywebview && window.pywebview.api);
}

function _openUiDialog({ title = "提示", message = "", mode = "prompt", defaultValue = "", placeholder = "", danger = false }) {
  return new Promise((resolve) => {
    const backdrop = $("modal-ui-dialog");
    const titleEl = $("uidlg-title");
    const msgEl = $("uidlg-msg");
    const inputWrap = $("uidlg-input-wrap");
    const inputEl = $("uidlg-input");
    const okBtn = $("uidlg-ok");
    const cancelBtn = $("uidlg-cancel");
    const closeBtn = $("uidlg-close");

    titleEl.textContent = title;
    msgEl.textContent = message;
    msgEl.classList.toggle("hidden", !message);

    if (mode === "prompt") {
      inputWrap.classList.remove("hidden");
      inputEl.value = defaultValue || "";
      inputEl.placeholder = placeholder || "";
    } else {
      inputWrap.classList.add("hidden");
    }

    okBtn.className = danger ? "vsc-btn danger" : "vsc-btn primary";
    okBtn.textContent = danger ? "确认删除" : "确定";
    backdrop.classList.remove("hidden");

    const cleanup = (val) => {
      backdrop.classList.add("hidden");
      okBtn.onclick = null;
      cancelBtn.onclick = null;
      closeBtn.onclick = null;
      inputEl.onkeydown = null;
      window.removeEventListener("keydown", onEsc, true);
      resolve(val);
    };
    const confirmOk = () => cleanup(mode === "prompt" ? inputEl.value : true);
    const cancelOut = () => cleanup(mode === "prompt" ? null : false);
    const onEsc = (e) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        cancelOut();
      } else if (e.key === "Enter" && mode === "confirm") {
        e.preventDefault();
        e.stopPropagation();
        confirmOk();
      }
    };

    okBtn.onclick = confirmOk;
    cancelBtn.onclick = cancelOut;
    closeBtn.onclick = cancelOut;
    inputEl.onkeydown = (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        confirmOk();
      }
    };
    window.addEventListener("keydown", onEsc, true);

    setTimeout(() => {
      if (mode === "prompt") {
        inputEl.focus();
        inputEl.select();
      } else {
        okBtn.focus();
      }
    }, 20);
  });
}

function uiPrompt(message, defaultValue = "", title = "请输入", placeholder = "") {
  return _openUiDialog({ title, message, mode: "prompt", defaultValue, placeholder });
}

function uiConfirm(message, title = "确认操作", danger = false) {
  return _openUiDialog({ title, message, mode: "confirm", danger });
}

function playAudioUrl(url) {
  const aud = $("global-audio");
  aud.src = url;
  aud.play().catch((e) => toast(`播放失败: ${e.message}`, "err"));
}

// =========================================================================
// Boot & Initialization
// =========================================================================

async function applyTheme(themeName, persist = false) {
  const valid = THEME_ORDER.includes(themeName) ? themeName : "light";
  state.uiTheme = valid;
  document.documentElement.setAttribute("data-theme", valid);
  localStorage.setItem("trpg_ui_theme", valid);
  const pill = $("status-theme-pill");
  if (pill) pill.textContent = THEME_LABELS[valid] || valid;
  document.querySelectorAll(".tp-item[data-set-theme]").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.setTheme === valid);
  });
  const pop = $("theme-popover");
  if (pop) pop.classList.add("hidden");
  if (persist) {
    try {
      await api("/api/preferences", { method: "POST", body: { values: { ui_theme: valid } } });
    } catch (_) {}
  }
}

async function boot() {
  applyTheme(state.uiTheme, false);
  initRglEditor();
  bindMenus();
  bindGlobalShortcuts();
  bindLayoutToggles();
  bindSidebarEvents();
  bindScriptEvents();
  bindMediaEvents();
  bindCharEvents();
  bindSettingsEvents();
  bindManualEvents();
  bindVoiceDesignModal();
  bindModelManagerModal();
  bindNewProjectModal();
  bindExportBundleModal();
  bindTemplatesModal();
  bindCopilotEvents();

  try {
    const [schemaRes, prefRes, voicesRes, projRes, agentRes, manualRes, engRes] = await Promise.all([
      api("/api/schema"),
      api("/api/preferences"),
      api("/api/voices"),
      api("/api/projects"),
      api("/api/agent/config"),
      api("/api/manual"),
      api("/api/engine/info").catch(() => ({ engine: "Python", version: "fallback", rust_available: false })),
    ]);
    state.schema = schemaRes;
    state.preferences = prefRes.values || {};
    state.engineInfo = engRes || state.engineInfo;
    if (prefRes.ui_theme || state.preferences.ui_theme) {
      applyTheme(prefRes.ui_theme || state.preferences.ui_theme, false);
    }
    if ($("status-rust-pill")) {
      $("status-rust-pill").textContent = `${state.engineInfo.engine || "Python"} ${state.engineInfo.version || "0.1.0"}`;
    }
    state.voices = voicesRes.voices || [];
    state.projects = projRes.projects || [];
    state.agentConfig = agentRes.config || {};
    state.manual = manualRes;

    renderProjectSelector();
    renderVoiceSidebar();
    renderManualSidebar();
    updateAgentHint();
    checkTtsStatus();
    startConsolePolling();
    startProjectWatcher();

    if (state.projects.length > 0) {
      await loadProject(state.projects[0].path);
    }
    checkModelsOnStartup();
  } catch (e) {
    toast(`初始化失败: ${e.message}`, "err", 5000);
  }
}

// =========================================================================
// Project Loading & Explorer 3-Trees
// =========================================================================

function renderProjectSelector() {
  const sel = $("project-select");
  sel.innerHTML = "";
  if (!state.projects.length) {
    sel.innerHTML = `<option value="">（无工程，请点击文件 → 新建/打开）</option>`;
    return;
  }
  for (const p of state.projects) {
    const opt = document.createElement("option");
    opt.value = p.path;
    opt.textContent = `${p.name} — ${p.filename}`;
    if (p.path === state.projectPath) opt.selected = true;
    sel.appendChild(opt);
  }
}

async function refreshProjectList() {
  const res = await api("/api/projects");
  state.projects = res.projects || [];
  renderProjectSelector();
}

async function loadProject(path, keepTabs = false) {
  if (!path) return;
  const activeBefore = getActiveTab();
  const prevScroll = (keepTabs && activeBefore && activeBefore.kind === "script" && state.rglEditor)
    ? (state.rglEditor.ta.scrollTop || 0)
    : 0;

  const res = await api(`/api/project?path=${encodeURIComponent(path)}&_t=${Date.now()}`, { cache: "no-store" });
  state.projectPath = res.project_path;
  state.project = res;
  state.projectMtime = Number(res.project_mtime || 0);
  if (!keepTabs) {
    state.tabs = [];
    state.activeTabId = null;
    state.selectedLines.clear();
  } else {
    const scripts = res.scripts || {};
    const charNames = new Set(
      Object.entries(res.chartab || {}).map(([k, v]) => (v && v.Name) || k.split(".")[0])
    );
    state.tabs = state.tabs.filter((t) => {
      if (t.kind === "script") return Object.prototype.hasOwnProperty.call(scripts, t.key);
      if (t.kind === "char") return charNames.has(t.key);
      return true;
    });
    if (state.activeTabId && !state.tabs.some((t) => t.id === state.activeTabId)) {
      state.activeTabId = state.tabs.length ? state.tabs[0].id : null;
    }
    const curTab = getActiveTab();
    if (curTab && curTab.kind === "script" && scripts[curTab.key]) {
      const maxRows = (scripts[curTab.key].rows || []).length;
      for (const ln of Array.from(state.selectedLines)) {
        if (ln >= maxRows) state.selectedLines.delete(ln);
      }
    } else {
      state.selectedLines.clear();
    }
  }
  renderProjectSelector();
  renderExplorerTrees();
  updateStatusBar();

  // Open first script automatically on fresh project load
  if (!keepTabs) {
    const scriptNames = Object.keys(res.scripts || {});
    if (scriptNames.length > 0) {
      openTab({ id: `script:${scriptNames[0]}`, kind: "script", title: `剧本-${scriptNames[0]}`, key: scriptNames[0] });
    } else {
      renderTabs();
      renderActiveView();
    }
  } else {
    renderTabs();
    renderActiveView();
    const activeAfter = getActiveTab();
    if (activeAfter && activeAfter.kind === "script" && state.rglEditor && prevScroll > 0) {
      state.rglEditor.ta.scrollTop = prevScroll;
      state.rglEditor.renderViewport(false);
    }
  }
}

function getCategoryForMediaType(mtype) {
  const cats = (state.schema && state.schema.categories) || {};
  for (const [catKey, info] of Object.entries(cats)) {
    if ((info.types || []).includes(mtype)) return catKey;
  }
  return "Animation";
}

function renderExplorerTrees() {
  if (!state.project || !state.schema) return;
  const mediadef = state.project.mediadef || {};
  const chartab = state.project.chartab || {};
  const scripts = state.project.scripts || {};
  const cfg = state.project.config || {};

  if ($("explorer-proj-name")) {
    $("explorer-proj-name").textContent = cfg.Name || "当前工程";
  }
  if ($("explorer-proj-sub")) {
    const fname = (state.projectPath || "").split(/[/\\]/).pop() || "未保存";
    $("explorer-proj-sub").textContent = `${fname} · ${cfg.Width || 1920}×${cfg.Height || 1080}`;
  }

  // 1) MediaDef 6 categories
  const mList = $("tree-mediadef-list");
  mList.innerHTML = "";
  const cats = state.schema.categories || {};
  let totalMedia = 0;
  for (const [catKey, info] of Object.entries(cats)) {
    const items = Object.entries(mediadef).filter(([, v]) => (info.types || []).includes(v.type));
    totalMedia += items.length;
    const row = document.createElement("div");
    const tabId = `media:${catKey}`;
    row.className = `tree-row ${state.activeTabId === tabId ? "active" : ""}`;
    row.innerHTML = `
      <div class="tree-row-left">
        <span class="dot-cat" style="background:${CAT_COLORS[catKey] || "#888"}"></span>
        <span class="tree-row-name">${esc(info.label)}</span>
      </div>
      <span class="tree-badge">${items.length}</span>
    `;
    row.onclick = () => openTab({ id: tabId, kind: "media", title: `媒体-${info.label.split(" ")[0]}`, key: catKey });
    mList.appendChild(row);
  }
  $("count-mediadef").textContent = totalMedia;

  // 2) CharTable grouped by character Name (with search filter)
  const cList = $("tree-chartab-list");
  cList.innerHTML = "";
  const charGroups = {};
  for (const [k, v] of Object.entries(chartab)) {
    const cname = v.Name || k.split(".")[0];
    if (!charGroups[cname]) charGroups[cname] = [];
    charGroups[cname].push(v.Subtype || k.split(".")[1] || "default");
  }
  const allCharNames = Object.keys(charGroups);
  const cq = (state.charSearchQuery || "").trim().toLowerCase();
  const charNames = cq ? allCharNames.filter((n) => n.toLowerCase().includes(cq)) : allCharNames;
  $("count-chartab").textContent = allCharNames.length;
  for (const cname of charNames) {
    const row = document.createElement("div");
    const tabId = `char:${cname}`;
    row.className = `tree-row ${state.activeTabId === tabId ? "active" : ""}`;
    row.innerHTML = `
      <div class="tree-row-left">
        <span class="dot-cat" style="background:#10b981"></span>
        <span class="tree-row-name">${esc(cname)}</span>
      </div>
      <span class="tree-badge">${charGroups[cname].length}</span>
    `;
    row.onclick = () => openTab({ id: tabId, kind: "char", title: `角色-${cname}`, key: cname });
    cList.appendChild(row);
  }

  // 3) Scripts (RplGenLog)
  const sList = $("tree-logfile-list");
  sList.innerHTML = "";
  const sNames = Object.keys(scripts);
  $("count-logfile").textContent = sNames.length;
  for (const sname of sNames) {
    const row = document.createElement("div");
    const tabId = `script:${sname}`;
    const lineCount = (scripts[sname].analysis && scripts[sname].analysis.line_count) || (scripts[sname].rows || []).length;
    row.className = `tree-row ${state.activeTabId === tabId ? "active" : ""}`;
    row.innerHTML = `
      <div class="tree-row-left">
        <span class="dot-cat" style="background:#3b82f6"></span>
        <span class="tree-row-name">${esc(sname)}</span>
      </div>
      <span class="tree-badge">${lineCount}</span>
    `;
    row.onclick = () => openTab({ id: tabId, kind: "script", title: `剧本-${sname}`, key: sname });
    sList.appendChild(row);
  }
}

function updateStatusBar() {
  if (!state.project) return;
  const cfg = state.project.config || {};
  $("status-project-path").textContent = state.projectPath || "未打开工程";
  $("status-resolution").textContent = `${cfg.Width || 1920}×${cfg.Height || 1080} @ ${cfg.frame_rate || 30}fps`;
  const active = getActiveTab();
  if (active && active.kind === "script" && state.project.scripts[active.key]) {
    const rows = state.project.scripts[active.key].rows || [];
    $("status-lines").textContent = `${rows.length} 行`;
  } else {
    $("status-lines").textContent = `${Object.keys(state.project.mediadef || {}).length} 媒体`;
  }
}

// =========================================================================
// Multi-Tab Workbench Management
// =========================================================================

function getActiveTab() {
  return state.tabs.find((t) => t.id === state.activeTabId) || null;
}

function openTab(tab) {
  const existing = state.tabs.find((t) => t.id === tab.id);
  if (!existing) {
    state.tabs.push(tab);
  }
  state.activeTabId = tab.id;
  if (tab.kind === "media") state.mediaSelectedKey = null;
  if (tab.kind === "char") state.charSelectedSub = null;
  renderTabs();
  renderExplorerTrees();
  renderActiveView();
  updateStatusBar();
}

function closeTab(tabId) {
  const idx = state.tabs.findIndex((t) => t.id === tabId);
  if (idx < 0) return;
  state.tabs.splice(idx, 1);
  if (state.activeTabId === tabId) {
    state.activeTabId = state.tabs.length ? state.tabs[Math.max(0, idx - 1)].id : null;
  }
  renderTabs();
  renderExplorerTrees();
  renderActiveView();
  updateStatusBar();
}

function renderTabs() {
  const bar = $("editor-tabs");
  bar.innerHTML = "";
  for (const t of state.tabs) {
    const el = document.createElement("div");
    el.className = `etab ${t.id === state.activeTabId ? "active" : ""}`;
    el.innerHTML = `<span>${esc(t.title)}</span><button class="etab-close" title="关闭">×</button>`;
    el.onclick = (e) => {
      if (e.target.classList.contains("etab-close")) {
        e.stopPropagation();
        closeTab(t.id);
      } else {
        state.activeTabId = t.id;
        renderTabs();
        renderExplorerTrees();
        renderActiveView();
        updateStatusBar();
      }
    };
    bar.appendChild(el);
  }
}

function fmtDurationMMSS(sec) {
  const s = Math.max(0, Number(sec) || 0);
  const mins = Math.floor(s / 60);
  const rem = (s - mins * 60).toFixed(1).padStart(4, "0");
  return `${String(mins).padStart(2, "0")}:${rem}`;
}

function updateCompileTelemetry(analysis) {
  state.lastAnalysis = analysis || null;
  const pill = $("compile-pill");
  const txt = $("compile-time-txt");
  const badge = $("compile-diag-badge");
  const rustPill = $("status-rust-pill");
  const statsEl = $("status-stats");
  const mediaCnt = Object.keys((state.project && state.project.mediadef) || {}).length;

  if (!analysis) {
    if (txt) txt.textContent = "编译 --";
    if (badge) badge.classList.add("hidden");
    if (pill) pill.className = "compile-pill ok";
    return;
  }

  if (txt) txt.textContent = `编译 ${analysis.compile_ms ?? 0}ms`;
  const errs = analysis.error_count || 0;
  const warns = analysis.warning_count || 0;
  if (pill) {
    pill.className = `compile-pill ${errs > 0 ? "has-err" : warns > 0 ? "has-warn" : "ok"}`;
  }
  if (badge) {
    const total = errs + warns;
    if (total > 0) {
      badge.textContent = String(total);
      badge.classList.remove("hidden");
    } else {
      badge.classList.add("hidden");
    }
  }
  if (rustPill) {
    rustPill.textContent = `${analysis.engine || "Rust"} ${analysis.version || "0.1.0"} · ${analysis.compile_ms ?? 0}ms`;
  }
  if (statsEl) {
    const sp = statsEl.querySelector("span:last-child");
    if (sp) {
      sp.textContent = `就绪 · ${analysis.line_count || 0} 行 · ${analysis.dialog_count || 0} 句 · ${fmtDurationMMSS(analysis.estimated_duration_sec)} · ${mediaCnt} 资产`;
    }
  }
  if (state.rglEditor) {
    state.rglEditor.setDiagnostics(analysis.diagnostics || []);
  }
  const metaEl = $("script-meta-label");
  if (metaEl) {
    const sname = getCurrentScriptName();
    metaEl.textContent = `${sname || ""} · ${analysis.line_count || 0} 行 · ${analysis.dialog_count || 0} 对话 · ${analysis.pending_tts_count || 0} 待合成 · 预计 ${fmtDurationMMSS(analysis.estimated_duration_sec)}`;
  }
}

let _analyzeTimer = null;
function scheduleLiveAnalyze(rglText) {
  clearTimeout(_analyzeTimer);
  _analyzeTimer = setTimeout(async () => {
    try {
      const res = await api("/api/rgl/analyze", {
        method: "POST",
        body: { rgl_text: rglText, project_path: state.projectPath },
      });
      updateCompileTelemetry(res);
    } catch (_) {}
  }, 180);
}

function initRglEditor() {
  const mount = $("rgl-editor-mount");
  if (!mount || !window.RglVirtualEditor) return;
  state.rglEditor = new window.RglVirtualEditor(mount, {
    onChange: (val) => {
      scheduleLiveAnalyze(val);
    },
    onSearch: async (query, isRegex, caseSensitive) => {
      return await api("/api/rgl/search", {
        method: "POST",
        body: {
          rgl_text: state.rglEditor ? state.rglEditor.getValue() : "",
          query,
          is_regex: isRegex,
          case_sensitive: caseSensitive,
          limit: 500,
        },
      });
    },
  });
}

function syncTopModeButtons(activeMode) {
  document.querySelectorAll(".top-mode-btn[data-top-mode]").forEach((b) => {
    b.classList.toggle("active", b.dataset.topMode === activeMode);
  });
}

function renderActiveView() {
  document.querySelectorAll(".ed-view").forEach((v) => v.classList.remove("active"));
  const tab = getActiveTab();
  if (!tab) {
    $("view-welcome").classList.add("active");
    return;
  }
  if (tab.kind === "script") {
    $("view-script").classList.add("active");
    syncTopModeButtons(state.scriptMode);
    renderScriptView(tab.key);
  } else if (tab.kind === "media") {
    $("view-media").classList.add("active");
    renderMediaView(tab.key);
  } else if (tab.kind === "char") {
    $("view-char").classList.add("active");
    renderCharView(tab.key);
  } else if (tab.kind === "settings") {
    $("view-settings").classList.add("active");
    renderSettingsView();
  } else if (tab.kind === "manual") {
    $("view-manual").classList.add("active");
    syncTopModeButtons("manual");
    renderManualView();
  }
}

// =========================================================================
// View 1: Script Editor (Storyboard + RGL Code + 1080p Frame Preview)
// =========================================================================

function getCurrentScriptName() {
  const tab = getActiveTab();
  if (tab && tab.kind === "script") return tab.key;
  const names = Object.keys((state.project && state.project.scripts) || {});
  return names[0] || null;
}

function renderStoryboardRows(scriptName, rows, totalFiltered) {
  const list = $("storyboard-list");
  list.innerHTML = "";
  const frag = document.createDocumentFragment();

  for (const r of rows) {
    const div = document.createElement("div");
    const isSel = state.selectedLines.has(r.index);
    let rowCls = "sb-row";
    if (isSel) rowCls += " selected";
    if (r.type === "comment" || r.type === "blank") rowCls += " comment";
    else if (r.type !== "dialog") rowCls += " cmd";
    if (r.has_error) rowCls += " has-err";
    div.className = rowCls;

    let spk = "";
    let emo = "";
    let txt = "";
    let audHtml = "";
    let actHtml = `<button class="vsc-btn sm act-frame" title="渲染该行 1080p 画面">帧</button>`;

    if (r.type === "dialog") {
      spk = r.subtype && r.subtype !== "default" ? `${r.speaker}.${r.subtype}` : r.speaker;
      emo = r.emotion && r.emotion !== "neutral" ? `#${r.emotion}` : "";
      txt = r.content || "";
      if (r.audio_ref) {
        const dur = r.duration ? `${Number(r.duration).toFixed(1)}s` : "WAV";
        audHtml = `<button class="vsc-btn sm act-play" title="播放语音">▶</button><span class="pill-ok">${dur}</span>`;
      } else if (r.pending_tts) {
        audHtml = `<span class="pill-pending">{*} 待合成</span>`;
      }
      actHtml = `<button class="vsc-btn sm act-reroll" title="重抽该行语音">重抽</button>` + actHtml;
    } else if (r.type === "comment") {
      spk = "# 注释";
      txt = r.content || "";
    } else if (r.type === "background") {
      spk = "<background>";
      txt = r.target || "";
    } else if (r.type === "music") {
      spk = "<BGM>";
      txt = r.target || "";
    } else if (r.type === "dice") {
      spk = "<dice>";
      txt = JSON.stringify(r.dice_set || {});
    } else if (r.type === "wait") {
      spk = "<wait>";
      txt = `${r.time || 0} 帧`;
    } else {
      spk = `<${r.type}>`;
      txt = r.target ? `${r.target}${r.content ? ": " + r.content : ""}` : (r.content || "");
    }

    div.innerHTML = `
      <span class="c-chk"><input type="checkbox" class="sb-chk" ${isSel ? "checked" : ""} /></span>
      <span class="c-ln">${r.index}</span>
      <span class="c-spk" title="${esc(spk)}">${esc(spk)}</span>
      <span class="c-emo">${esc(emo)}</span>
      <span class="c-txt" title="${esc(r.error_msg || txt)}">${esc(txt)}</span>
      <span class="c-aud">${audHtml}</span>
      <span class="c-act">${actHtml}</span>
    `;

    const chk = div.querySelector(".sb-chk");
    chk.onclick = (e) => {
      e.stopPropagation();
      if (chk.checked) state.selectedLines.add(r.index);
      else state.selectedLines.delete(r.index);
      div.classList.toggle("selected", chk.checked);
      updateChatContextBar();
    };

    const btnPlay = div.querySelector(".act-play");
    if (btnPlay) {
      btnPlay.onclick = (e) => {
        e.stopPropagation();
        playAudioUrl(`/api/media?project_path=${encodeURIComponent(state.projectPath)}&ref=${encodeURIComponent(r.audio_ref)}&_t=${Date.now()}`);
      };
    }

    const btnReroll = div.querySelector(".act-reroll");
    if (btnReroll) {
      btnReroll.onclick = async (e) => {
        e.stopPropagation();
        await resynthLine(scriptName, r.index);
      };
    }

    const btnFrame = div.querySelector(".act-frame");
    btnFrame.onclick = (e) => {
      e.stopPropagation();
      renderPreviewFrame(scriptName, r.index);
    };

    div.onclick = () => renderPreviewFrame(scriptName, r.index);
    frag.appendChild(div);
  }
  list.appendChild(frag);

  const pageCount = Math.max(1, Math.ceil((totalFiltered || rows.length) / state.sbLimit));
  const curPage = Math.floor(state.sbOffset / state.sbLimit) + 1;
  if ($("sb-page-info")) {
    $("sb-page-info").textContent = `${curPage}/${pageCount} (${totalFiltered || rows.length})`;
  }
  updateChatContextBar();
}

async function fetchAndRenderStoryboardSlice(scriptName) {
  if (!state.project || !state.project.scripts[scriptName]) return;
  const s = state.project.scripts[scriptName];
  const rglText = state.rglEditor ? state.rglEditor.getValue() : (s.rgl_text || "");
  const fps = (state.project.config && state.project.config.frame_rate) || 30;
  try {
    const res = await api("/api/rgl/storyboard_slice", {
      method: "POST",
      body: {
        rgl_text: rglText,
        offset: state.sbOffset,
        limit: state.sbLimit,
        query: state.sbQuery,
        filter_mode: state.sbFilter,
        fps,
      },
    });
    state.sbTotalFiltered = res.filtered_count || 0;
    renderStoryboardRows(scriptName, res.rows || [], state.sbTotalFiltered);
  } catch (e) {
    renderStoryboardRows(scriptName, s.rows || [], (s.rows || []).length);
  }
}

function renderScriptView(scriptName) {
  if (!state.project || !state.project.scripts[scriptName]) return;
  const s = state.project.scripts[scriptName];
  const rows = s.rows || [];

  // Sync virtual-scroll RGL editor
  if (state.rglEditor) {
    const chartab = state.project.chartab || {};
    const mediadef = state.project.mediadef || {};
    const knownChars = Array.from(new Set(Object.keys(chartab).map((k) => k.split(".")[0])));
    const knownMedias = Object.keys(mediadef);
    const charSubtypes = {};
    for (const [ck, cv] of Object.entries(chartab)) {
      const cname = (cv && cv.Name) || ck.split(".")[0];
      const sub = (cv && cv.Subtype) || ck.split(".")[1] || "default";
      if (!charSubtypes[cname]) charSubtypes[cname] = [];
      if (!charSubtypes[cname].includes(sub)) charSubtypes[cname].push(sub);
    }
    const mediaDetails = Object.entries(mediadef)
      .filter(([, mv]) => mv && mv.type && mv.type !== "comment" && mv.type !== "blank")
      .map(([name, mv]) => ({ name, type: mv.type }));
    state.rglEditor.setCompletions(knownChars, knownMedias, {
      charSubtypes,
      mediaDetails,
      emotions: state.emotions || [],
      customColumns: state.project.custom_columns || [],
    });
    if (state.rglEditor.getValue() !== (s.rgl_text || "")) {
      state.rglEditor.setValue(s.rgl_text || "", true);
    }
  }

  if (s.analysis) {
    updateCompileTelemetry(s.analysis);
  } else {
    scheduleLiveAnalyze(s.rgl_text || "");
  }

  // Use Rust paginated storyboard slice when filtered, searched, or large script
  if (s.rows_truncated || state.sbFilter !== "all" || state.sbQuery.trim() || rows.length > state.sbLimit) {
    fetchAndRenderStoryboardSlice(scriptName);
  } else {
    state.sbOffset = 0;
    state.sbTotalFiltered = rows.length;
    renderStoryboardRows(scriptName, rows, rows.length);
  }
}

async function saveCurrentScript() {
  const tab = getActiveTab();
  if (!tab || tab.kind !== "script") return;
  try {
    const rglText = state.rglEditor ? state.rglEditor.getValue() : "";
    const res = await api("/api/project/script", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: tab.key, rgl_text: rglText },
    });
    state.project.scripts[tab.key] = {
      rgl_text: rglText,
      rows: res.rows || [],
      rows_truncated: !!res.rows_truncated,
      analysis: res.analysis || null,
    };
    if (res.project_mtime) state.projectMtime = Number(res.project_mtime);
    renderScriptView(tab.key);
    renderExplorerTrees();
    toast(`已保存剧本「${tab.key}」`, "ok");
  } catch (e) {
    toast(`保存失败: ${e.message}`, "err");
  }
}

async function renderPreviewFrame(scriptName, lineIndex) {
  if (!state.projectPath || !scriptName) return;
  state.lastPreviewLine = lineIndex;
  switchBottomTab("preview", true);
  $("preview-meta").textContent = `正在渲染 ${scriptName} 第 ${lineIndex} 行...`;
  try {
    const res = await api("/api/preview/frame", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: scriptName, line_index: lineIndex },
    });
    if (!res.ok) throw new Error(res.error || "渲染失败");
    const img = $("preview-img");
    img.src = `/api/file?path=${encodeURIComponent(res.image_path)}&t=${Date.now()}`;
    img.style.display = "block";
    $("preview-placeholder").style.display = "none";
    $("preview-meta").textContent = `${scriptName} · 第 ${lineIndex} 行 · Frame #${res.frame_index ?? "?"}`;
  } catch (e) {
    $("preview-meta").textContent = `渲染失败: ${e.message}`;
    toast(`预览失败: ${e.message}`, "err");
  }
}

async function resynthLine(scriptName, lineIndex) {
  toast(`正在重抽第 ${lineIndex} 行语音...`);
  try {
    const seed = Math.floor(Math.random() * 99999);
    const res = await api("/api/tts/resynthesize_line", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: scriptName, line_index: lineIndex, seed },
    });
    if (!res.ok) throw new Error(res.error || "重抽失败");
    await loadProject(state.projectPath, true);
    toast(`第 ${lineIndex} 行重抽完成 (${res.duration}s, seed=${seed})`, "ok");
  } catch (e) {
    toast(`重抽失败: ${e.message}`, "err");
  }
}

async function runAsteriskMarks(action = "add", onlyVoiced = true) {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");

  if (action === "remove_all") {
    const ok = await uiConfirm(
      `确定清除剧本「${sname}」中所有待合成 {*} 与已合成的语音星标吗？`,
      "清除全部语音星标",
      true
    );
    if (!ok) return;
  }

  const activeTab = getActiveTab();
  const rglText = (activeTab && activeTab.kind === "script" && activeTab.key === sname && state.rglEditor)
    ? state.rglEditor.getValue()
    : null;

  try {
    const res = await api("/api/project/script/asterisk_marks", {
      method: "POST",
      body: {
        project_path: state.projectPath,
        script_name: sname,
        action,
        only_voiced: onlyVoiced,
        rgl_text: rglText,
      },
    });
    state.project.scripts[sname] = {
      rgl_text: res.rgl_text || "",
      rows: res.rows || [],
      rows_truncated: !!res.rows_truncated,
      analysis: res.analysis || null,
    };
    if (res.project_mtime) state.projectMtime = Number(res.project_mtime);
    renderScriptView(sname);
    renderExplorerTrees();

    if (action === "add") {
      const addCnt = Number(res.add_count || 0);
      const skipNoVoice = Number(res.skipped_no_voice_count || 0);
      const missCnt = (res.missing_lines || []).length;
      if (addCnt === 0 && onlyVoiced && (skipNoVoice > 0 || missCnt > 0)) {
        const forceAll = await uiConfirm(
          `没有新增 {*} 标记（跳过未配置音色 ${skipNoVoice} 句，未定义角色 ${missCnt} 行，已有标记 ${res.already_marked_count || 0} 句）。\n\n是否忽略音色配置限制，强行为全部未标记对话行添加 {*}？`,
          "一键添加 {*} 标记",
          false
        );
        if (forceAll) {
          await runAsteriskMarks("add", false);
          return;
        }
      }
      if (addCnt > 0) {
        const extras = [];
        if (skipNoVoice > 0) extras.push(`跳过无音色 ${skipNoVoice} 句`);
        if (missCnt > 0) extras.push(`未定义角色 ${missCnt} 行`);
        toast(
          `已添加 ${addCnt} 个 {*} 语音合成标记` + (extras.length ? `（${extras.join("，")}）` : ""),
          missCnt > 0 ? "info" : "ok",
          4500
        );
      } else {
        toast(`未新增 {*} 标记（已有标记 ${res.already_marked_count || 0} 句）`, "info", 3500);
      }
    } else {
      const rp = Number(res.removed_pending || 0);
      const rv = Number(res.removed_voice || 0);
      if (rp + rv === 0) {
        toast("当前剧本中没有可移除的语音星标", "info");
      } else {
        toast(`已移除待合成 {*} ${rp} 个` + (rv > 0 ? `，已合成语音星标 ${rv} 个` : ""), "ok", 4000);
      }
    }
  } catch (e) {
    toast(`批量标记失败: ${e.message}`, "err", 5000);
  }
}

async function synthesizeCurrentScript() {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");
  switchBottomTab("console", true);
  toast(`正在批量合成「${sname}」配音，请稍候...`, "info", 5000);
  try {
    const res = await api("/api/tts/synthesize_script", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: sname },
    });
    await pollConsoleLogs();
    if (!res.ok) throw new Error(res.error || "合成失败");
    await loadProject(state.projectPath, true);
    toast(`合成完成：${res.synthesized_lines ?? res.synthesized_count ?? 0} 句`, "ok", 5000);
  } catch (e) {
    await pollConsoleLogs();
    toast(`合成失败: ${e.message}`, "err", 5000);
  }
}

async function auditCurrentScript() {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");
  switchBottomTab("console", true);
  toast(`正在对「${sname}」执行音频质检...`);
  try {
    const res = await api("/api/tts/audit", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: sname, auto_reroll: false },
    });
    await pollConsoleLogs();
    if (!res.ok) throw new Error(res.error || "质检失败");
    const issues = res.issues || [];
    if (!issues.length) {
      toast(`质检通过：共检查 ${res.checked || 0} 句，全部正常！`, "ok", 4500);
    } else {
      toast(`发现 ${issues.length} 处异常（详情见下方日志或让 Agent 一键修复）`, "err", 5000);
    }
  } catch (e) {
    await pollConsoleLogs();
    toast(`质检失败: ${e.message}`, "err");
  }
}

async function playCurrentScriptPreview() {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");
  // Save unsaved RGL edits first when currently editing code
  const activeTab = getActiveTab();
  if (activeTab && activeTab.kind === "script" && state.scriptMode === "code") {
    await saveCurrentScript();
  }
  switchBottomTab("console", true);
  toast(`正在启动「${sname}」原版实时播放预览窗口...`, "info", 3500);
  try {
    const res = await api("/api/preview/play", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: sname },
    });
    await pollConsoleLogs();
    if (!res.ok) throw new Error(res.error || "播放预览启动失败");
    toast(res.message || "已启动播放预览窗口", "ok", 5000);
  } catch (e) {
    await pollConsoleLogs();
    toast(e.message || "播放预览失败", "err", 6500);
  }
}

async function exportCurrentMp4() {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");
  switchBottomTab("console", true);
  toast(`正在导出「${sname}」1080p MP4 视频...`, "info", 6000);
  try {
    const res = await api("/api/export/mp4", {
      method: "POST",
      body: { project_path: state.projectPath, script_name: sname },
    });
    await pollConsoleLogs();
    if (!res.ok) throw new Error(res.error || "导出失败");
    toast(`MP4 导出成功: ${res.mp4_path || res.output_path}`, "ok", 6000);
  } catch (e) {
    await pollConsoleLogs();
    toast(`导出失败: ${e.message}`, "err", 6000);
  }
}

async function exportCurrentPrXml() {
  const sname = getCurrentScriptName();
  if (!state.projectPath || !sname) return toast("请先打开一个剧本", "err");
  let outDir = null;
  if (hasNativeDialog()) {
    outDir = await window.pywebview.api.pick_folder(state.projectPath);
    if (!outDir) return; // User cancelled folder picker
  }
  switchBottomTab("console", true);
  toast(`正在导出「${sname}」Premiere Pro 工程 (.prproj.xml)...`, "info", 5000);
  try {
    const res = await api("/api/export/pr_xml", {
      method: "POST",
      body: {
        project_path: state.projectPath,
        script_name: sname,
        output_dir: outDir,
      },
    });
    await pollConsoleLogs();
    if (!res.ok) throw new Error(res.error || "导出 PR 工程失败");
    const extra = res.main_srt_path ? "（已同步生成 SRT 字幕）" : "";
    toast(`PR 工程导出成功: ${res.xml_path} ${extra}`, "ok", 7000);
  } catch (e) {
    await pollConsoleLogs();
    toast(`导出 PR 工程失败: ${e.message}`, "err", 6000);
  }
}

// =========================================================================
// View 2: MediaDef Visual Editor (Full Original GUI Parity)
// =========================================================================

let _hoverTipEl = null;
function ensureHoverTip() {
  if (!_hoverTipEl) {
    _hoverTipEl = document.createElement("div");
    _hoverTipEl.className = "vsc-hover-tip";
    document.body.appendChild(_hoverTipEl);
  }
  return _hoverTipEl;
}

function showHoverTip(anchorEl, title, sub, desc, hint) {
  const tip = ensureHoverTip();
  tip.innerHTML = `
    <div class="tip-title"><span>${esc(title)}</span>${sub ? `<span class="tip-sub">${esc(sub)}</span>` : ""}</div>
    <div class="tip-desc">${esc(desc || "")}</div>
    ${hint ? `<div class="tip-hint">${esc(hint)}</div>` : ""}
  `;
  tip.style.display = "block";
  const r = anchorEl.getBoundingClientRect();
  const tw = tip.offsetWidth || 260;
  const th = tip.offsetHeight || 80;
  let left = r.right + 10;
  let top = r.top;
  if (left + tw > window.innerWidth - 12) {
    left = Math.max(12, r.left - tw - 10);
  }
  if (top + th > window.innerHeight - 12) {
    top = Math.max(12, window.innerHeight - th - 12);
  }
  tip.style.left = `${left}px`;
  tip.style.top = `${top}px`;
}

function hideHoverTip() {
  if (_hoverTipEl) _hoverTipEl.style.display = "none";
}

function getUniqueMediaName(baseName) {
  const mediadef = (state.project && state.project.mediadef) || {};
  if (!mediadef[baseName]) return baseName;
  let i = 2;
  while (mediadef[`${baseName}_${i}`]) i++;
  return `${baseName}_${i}`;
}

async function createMediaOfType(catKey, mtype, zhLabel) {
  const defaultName = getUniqueMediaName(`新建${zhLabel || mtype}`);
  const mname = await uiPrompt(`请输入新建「${zhLabel || mtype}」的名称：`, defaultName, "新增媒体对象");
  if (!mname || !mname.trim()) return;
  const trimmed = mname.trim();
  const mediadef = (state.project && state.project.mediadef) || {};
  if (mediadef[trimmed]) {
    return toast(`媒体名「${trimmed}」已存在，请换一个名称`, "err");
  }
  const catInfo = state.schema.categories[catKey];
  const defData = JSON.parse(JSON.stringify((catInfo.defaults && catInfo.defaults[mtype]) || { type: mtype }));
  try {
    await api("/api/project/media/upsert", {
      method: "POST",
      body: { project_path: state.projectPath, media_name: trimmed, data: defData },
    });
    state.project.mediadef[trimmed] = defData;
    state.mediaSelectedKey = trimmed;
    renderExplorerTrees();
    renderMediaView(catKey);
    toast(`已新增${zhLabel || mtype}「${trimmed}」`, "ok");
  } catch (e) {
    toast(`新增失败: ${e.message}`, "err");
  }
}

function renderMediaView(catKey) {
  if (!state.project || !state.schema) return;
  const catInfo = (state.schema.categories || {})[catKey];
  if (!catInfo) return;
  const typeLabels = state.schema.type_labels || {};
  $("media-cat-title").textContent = catInfo.label;

  // Render original-style Chinese New-Element buttons with hover tooltips
  const newGrid = $("media-new-grid");
  newGrid.innerHTML = "";
  const newItems = (state.schema.new_elements || {})[catKey] || (catInfo.types || []).map((t) => ({ type: t, label: typeLabels[t] || t, tooltip: "" }));
  const kindMap = { Text: "font", Bubble: "image", Animation: "image", Background: "image", Audio: "audio" };

  if (newItems.length === 1) {
    newGrid.style.gridTemplateColumns = "1fr";
  } else {
    newGrid.style.gridTemplateColumns = "1fr 1fr";
  }

  for (const item of newItems) {
    const btn = document.createElement("button");
    btn.className = "media-new-btn";
    btn.innerHTML = `<span class="mnb-plus">+</span><span class="mnb-label">${esc(item.label)}</span>`;
    const hint = catKey === "Pos"
      ? "左键点击：新建空白对象"
      : "左键点击：新建空白对象 · 右键：从本地文件批量导入";
    btn.addEventListener("mouseenter", () => showHoverTip(btn, item.label, item.type, item.tooltip, hint));
    btn.addEventListener("mouseleave", hideHoverTip);
    btn.onclick = () => {
      hideHoverTip();
      createMediaOfType(catKey, item.type, item.label);
    };
    btn.oncontextmenu = (e) => {
      e.preventDefault();
      hideHoverTip();
      if (catKey === "Pos") {
        createMediaOfType(catKey, item.type, item.label);
      } else {
        actionImportFiles(kindMap[catKey] || "media", item.type);
      }
    };
    newGrid.appendChild(btn);
  }

  // Show or hide batch file import row (Pos does not use files)
  const importRow = $("media-import-row");
  if (importRow) {
    importRow.style.display = catKey === "Pos" ? "none" : "block";
  }

  const mediadef = state.project.mediadef || {};
  const items = Object.entries(mediadef).filter(([, v]) => (catInfo.types || []).includes(v.type));
  const cntEl = $("media-cat-count");
  if (cntEl) cntEl.textContent = String(items.length);

  const listEl = $("media-item-list");
  listEl.innerHTML = "";
  if (items.length && (!state.mediaSelectedKey || !mediadef[state.mediaSelectedKey] || !(catInfo.types || []).includes(mediadef[state.mediaSelectedKey].type))) {
    state.mediaSelectedKey = items[0][0];
  } else if (!items.length) {
    state.mediaSelectedKey = null;
  }

  for (const [mkey, mval] of items) {
    const zhType = typeLabels[mval.type] || mval.type;
    const div = document.createElement("div");
    div.className = `s3-item ${mkey === state.mediaSelectedKey ? "active" : ""}`;
    div.innerHTML = `<span>${esc(mkey)}</span><span class="s3-item-type" title="${esc(mval.type)}">${esc(zhType)}</span>`;
    div.onclick = () => {
      state.mediaSelectedKey = mkey;
      renderMediaView(catKey);
    };
    listEl.appendChild(div);
  }

  if (state.mediaSelectedKey) {
    renderMediaForm(state.mediaSelectedKey, mediadef[state.mediaSelectedKey]);
    refreshMediaPreview(state.mediaSelectedKey, mediadef[state.mediaSelectedKey]);
  } else {
    $("media-form-body").innerHTML = `<div class="canvas-placeholder">当前分类下暂无媒体对象，点击左下角「新增子项」创建。</div>`;
    $("media-canvas-wrap").innerHTML = `<div class="canvas-placeholder">无选中对象</div>`;
    $("media-preview-info").textContent = "";
  }
}

function getAvailableMediaNames(filterTypes) {
  const mediadef = (state.project && state.project.mediadef) || {};
  return Object.entries(mediadef)
    .filter(([, v]) => filterTypes.includes(v.type))
    .map(([k]) => k);
}

function rgbaToHex(val) {
  if (Array.isArray(val) && val.length >= 3) {
    const [r, g, b] = val.map((n) => Math.max(0, Math.min(255, Number(n) || 0)));
    return "#" + [r, g, b].map((x) => x.toString(16).padStart(2, "0")).join("");
  }
  if (typeof val === "string" && /^#[0-9a-fA-F]{6}/.test(val.trim())) {
    return val.trim().slice(0, 7);
  }
  return "#ffffff";
}

function hexToRgba(hex, origVal) {
  const h = hex.replace("#", "");
  if (h.length !== 6) return [255, 255, 255, 255];
  const r = parseInt(h.slice(0, 2), 16);
  const g = parseInt(h.slice(2, 4), 16);
  const b = parseInt(h.slice(4, 6), 16);
  const a = Array.isArray(origVal) && origVal.length >= 4 ? Number(origVal[3]) : 255;
  return [r, g, b, Number.isNaN(a) ? 255 : a];
}

function cleanDefaultVal(raw) {
  if (typeof raw === "string" && raw.length >= 2 && raw[0] === "'" && raw[raw.length - 1] === "'") {
    return raw.slice(1, -1);
  }
  return raw;
}

function buildMediaFieldRow(f, curVal, mtype, extraDataset = {}) {
  const enums = state.schema.enums || {};
  const widget = f.widget || { kind: "text" };
  const vkey = f.valuekey;
  const row = document.createElement("div");
  row.className = "form-row";
  row.dataset.vkey = vkey;
  row.dataset.vtype = f.vtype || "str";
  row.dataset.wkind = widget.kind || "text";
  if (widget.is_bool) row.dataset.isBool = "1";
  for (const [dk, dv] of Object.entries(extraDataset)) {
    row.dataset[dk] = String(dv);
  }

  const lbl = document.createElement("label");
  lbl.innerHTML = `<span>${esc(f.label)}</span><span class="muted small">${esc(vkey)}</span>`;
  if (f.tooltip) lbl.title = f.tooltip;
  row.appendChild(lbl);

  const val = curVal !== undefined ? curVal : cleanDefaultVal(f.default);

  if (widget.kind === "select") {
    const sel = document.createElement("select");
    sel.className = "mf-input";
    let opts = [...(enums[widget.enum] || [])];
    if (widget.include_custom_cols && state.project && Array.isArray(state.project.custom_columns)) {
      for (const cc of state.project.custom_columns) {
        opts.push({ label: `${cc}（自定义）`, value: cc });
      }
    }
    const valStr = widget.is_bool
      ? String(val === true || val === "True" || val === "true")
      : String(val === null || val === undefined ? "" : val).replace(/^'|'$/g, "");
    let matched = false;
    for (const o of opts) {
      const opt = document.createElement("option");
      opt.value = String(o.value);
      opt.textContent = o.label;
      if (String(o.value) === valStr) {
        opt.selected = true;
        matched = true;
      }
      sel.appendChild(opt);
    }
    if (!matched && valStr) {
      const opt = document.createElement("option");
      opt.value = valStr;
      opt.textContent = valStr;
      opt.selected = true;
      sel.appendChild(opt);
    }
    row.appendChild(sel);
  } else if (widget.kind === "media_ref") {
    const sel = document.createElement("select");
    sel.className = "mf-input";
    let refList = [];
    if (widget.ref_type === "text") {
      refList = getAvailableMediaNames(["Text", "StrokeText", "RichText", "HPLabel"]);
    } else if (widget.ref_type === "subbubble") {
      refList = getAvailableMediaNames(["Bubble", "Balloon", "DynamicBubble"]);
    } else if (widget.ref_type === "anime") {
      refList = getAvailableMediaNames(["Animation", "Sprite", "GroupedAnimation", "BuiltInAnimation"]);
    }
    const opts = [];
    for (const p of widget.presets || []) {
      if (p === "None") opts.push({ label: "无 (None)", value: "None" });
      else if (p === "Text()") opts.push({ label: "默认字体 Text()", value: "$Text()" });
      else if (p === "Bubble()") opts.push({ label: "默认气泡 Bubble()", value: "$Bubble()" });
      else opts.push({ label: p, value: p });
    }
    for (const name of refList) {
      opts.push({ label: name, value: `$${name}` });
    }
    const normCur = (val === null || val === undefined || val === "" || val === "None")
      ? "None"
      : (String(val).startsWith("$") ? String(val) : `$${val}`);
    let matched = false;
    for (const o of opts) {
      const opt = document.createElement("option");
      opt.value = o.value;
      opt.textContent = o.label;
      if (o.value === normCur) {
        opt.selected = true;
        matched = true;
      }
      sel.appendChild(opt);
    }
    if (!matched && normCur !== "None") {
      const opt = document.createElement("option");
      opt.value = normCur;
      opt.textContent = normCur.replace(/^\$/, "");
      opt.selected = true;
      sel.appendChild(opt);
    }
    row.appendChild(sel);
  } else if (widget.kind === "pos_combo") {
    const posTypes = widget.allow_bezier ? ["Pos", "FreePos", "PosGrid", "BezierCurve"] : ["Pos", "FreePos", "PosGrid"];
    const posNames = getAvailableMediaNames(posTypes);
    const wrap = document.createElement("div");
    wrap.className = "pos-combo-row";
    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "mf-input";
    inp.value = Array.isArray(val) ? JSON.stringify(val) : (val === null || val === undefined ? "[0, 0]" : String(val));
    inp.placeholder = "[x, y] 或 $位置名";
    const sel = document.createElement("select");
    sel.title = "从项目已定义的定位对象中快速选择";
    const manualOpt = document.createElement("option");
    manualOpt.value = "";
    manualOpt.textContent = posNames.length ? "选定位..." : "无定位对象";
    sel.appendChild(manualOpt);
    const curStr = String(val || "");
    for (const pn of posNames) {
      const opt = document.createElement("option");
      opt.value = `$${pn}`;
      opt.textContent = pn;
      if (curStr === `$${pn}` || curStr === pn) opt.selected = true;
      sel.appendChild(opt);
    }
    sel.onchange = () => {
      if (sel.value) inp.value = sel.value;
    };
    inp.oninput = () => {
      const v = inp.value.trim();
      sel.value = posNames.includes(v.replace(/^\$/, "")) ? `$${v.replace(/^\$/, "")}` : "";
    };
    wrap.appendChild(inp);
    wrap.appendChild(sel);
    row.appendChild(wrap);
  } else if (widget.kind === "color") {
    const wrap = document.createElement("div");
    wrap.className = "color-picker-row";
    const picker = document.createElement("input");
    picker.type = "color";
    picker.value = rgbaToHex(val);
    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "mf-input";
    inp.value = Array.isArray(val) ? JSON.stringify(val) : (val ? String(val) : "[255, 255, 255, 255]");
    picker.oninput = () => {
      let curArr = val;
      try { curArr = JSON.parse(inp.value); } catch (_) {}
      inp.value = JSON.stringify(hexToRgba(picker.value, curArr));
    };
    inp.oninput = () => {
      try {
        const parsed = JSON.parse(inp.value);
        picker.value = rgbaToHex(parsed);
      } catch (_) {
        if (/^#[0-9a-fA-F]{6}/.test(inp.value.trim())) picker.value = inp.value.trim().slice(0, 7);
      }
    };
    wrap.appendChild(picker);
    wrap.appendChild(inp);
    row.appendChild(wrap);
  } else if (widget.kind === "file") {
    const box = document.createElement("div");
    box.className = "input-with-btn";
    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "mf-input";
    inp.value = val === null || val === undefined ? "" : String(val);
    const btn = document.createElement("button");
    btn.className = "vsc-btn sm";
    btn.textContent = "浏览...";
    btn.onclick = async () => {
      const picked = await pickLocalFiles(widget.file_kind || "image", false);
      if (picked && picked.length) {
        inp.value = toProjectRelativeRef(picked[0]);
      }
    };
    box.appendChild(inp);
    box.appendChild(btn);
    row.appendChild(box);
  } else if (widget.kind === "number") {
    const inp = document.createElement("input");
    inp.type = "number";
    inp.className = "mf-input";
    if (widget.min !== undefined) inp.min = String(widget.min);
    if (widget.max !== undefined) inp.max = String(widget.max);
    if (widget.step !== undefined) inp.step = String(widget.step);
    inp.value = val === null || val === undefined ? "" : String(val);
    row.appendChild(inp);
  } else {
    const inp = document.createElement("input");
    inp.type = "text";
    inp.className = "mf-input";
    if (Array.isArray(val)) {
      inp.value = JSON.stringify(val);
    } else if (val === null || val === undefined) {
      inp.value = "";
    } else {
      inp.value = String(val);
    }
    row.appendChild(inp);
  }

  if (f.tooltip) {
    const tip = document.createElement("div");
    tip.className = "field-tip";
    tip.textContent = f.tooltip.split("\n")[0];
    row.appendChild(tip);
  }
  return row;
}

function renderMediaForm(mediaKey, sec) {
  const body = $("media-form-body");
  body.innerHTML = "";
  const mtype = sec.type || "Animation";
  const schemaSections = (state.schema.media_schemas || {})[mtype];

  if (!schemaSections) {
    body.innerHTML = `
      <div class="form-section">
        <div class="form-section-title">${esc(mtype)} 参数 (JSON)</div>
        <textarea id="media-raw-json" rows="16" style="font-family:var(--font-mono)">${esc(JSON.stringify(sec, null, 2))}</textarea>
      </div>`;
    return;
  }

  for (const sep of schemaSections) {
    if (sep.command && sep.command.type === "add_sep") {
      // Repeatable sub-sections (Balloon HeadSep, ChatWindow SubSep, BezierCurve AnchorSep, RichText IconifySep)
      const fields = sep.fields || [];
      let count = 1;
      for (const f of fields) {
        if (Array.isArray(sec[f.valuekey]) && sec[f.valuekey].length > count) {
          count = sec[f.valuekey].length;
        }
      }
      for (let idx = 0; idx < count; idx++) {
        const secDiv = document.createElement("div");
        secDiv.className = "form-section";
        secDiv.dataset.repeatSep = sep.id;
        secDiv.dataset.repeatIdx = String(idx);

        const hdr = document.createElement("div");
        hdr.className = "form-section-hdr";
        const titleStr = String(sep.title || sep.id).replace("%d", String(idx + 1));
        hdr.innerHTML = `<div class="form-section-title">${esc(titleStr)}</div>`;
        if (idx === count - 1) {
          const btns = document.createElement("div");
          btns.className = "form-section-btns";
          const addBtn = document.createElement("button");
          addBtn.className = "vsc-btn sm";
          addBtn.textContent = "添加 +";
          addBtn.onclick = () => {
            const draft = collectMediaFormData(sec);
            for (const f of fields) {
              const arr = Array.isArray(draft[f.valuekey]) ? [...draft[f.valuekey]] : [];
              const defV = cleanDefaultVal(f.default);
              const nextV = typeof defV === "string" && defV.includes("%d")
                ? defV.replace("%d", String(count + 1))
                : (arr.length ? JSON.parse(JSON.stringify(arr[arr.length - 1])) : defV);
              arr.push(nextV);
              draft[f.valuekey] = arr;
            }
            state.project.mediadef[mediaKey] = draft;
            renderMediaForm(mediaKey, draft);
          };
          btns.appendChild(addBtn);
          if (count > 1) {
            const delBtn = document.createElement("button");
            delBtn.className = "vsc-btn sm danger";
            delBtn.textContent = "删除 -";
            delBtn.onclick = () => {
              const draft = collectMediaFormData(sec);
              for (const f of fields) {
                if (Array.isArray(draft[f.valuekey]) && draft[f.valuekey].length > 1) {
                  draft[f.valuekey] = draft[f.valuekey].slice(0, -1);
                }
              }
              state.project.mediadef[mediaKey] = draft;
              renderMediaForm(mediaKey, draft);
            };
            btns.appendChild(delBtn);
          }
          hdr.appendChild(btns);
        }
        secDiv.appendChild(hdr);

        for (const f of fields) {
          const arr = sec[f.valuekey];
          const itemVal = Array.isArray(arr) ? arr[idx] : undefined;
          secDiv.appendChild(buildMediaFieldRow(f, itemVal, mtype, { repeatIdx: idx }));
        }
        body.appendChild(secDiv);
      }
      continue;
    }

    const secDiv = document.createElement("div");
    secDiv.className = "form-section";
    secDiv.innerHTML = `<div class="form-section-title">${esc(sep.title)}</div>`;
    let hasVisibleField = false;

    for (const f of sep.fields || []) {
      if (f.valuekey === "$key" || f.valuekey === "type") continue;
      hasVisibleField = true;
      secDiv.appendChild(buildMediaFieldRow(f, sec[f.valuekey], mtype));
    }
    if (hasVisibleField) body.appendChild(secDiv);
  }
}

function parseFieldRowValue(row) {
  const vkey = row.dataset.vkey;
  const vtype = row.dataset.vtype;
  const wkind = row.dataset.wkind;
  const isBool = row.dataset.isBool === "1";
  const inp = row.querySelector(".mf-input");
  if (!inp) return undefined;
  if (inp.type === "checkbox") return inp.checked;

  const raw = inp.value.trim();
  if (isBool) return raw === "true" || raw === "True";
  if (wkind === "media_ref") {
    if (raw === "" || raw === "None") return null;
    return raw;
  }
  if (raw === "" || raw === "None") {
    if (["filepath", "eyepath", "mouthpath", "Header_Text", "sub_Anime", "sub_icon"].includes(vkey)) return null;
    return raw === "None" ? null : "";
  }
  if (raw.startsWith("[") && raw.endsWith("]")) {
    try { return JSON.parse(raw); } catch (_) { return raw; }
  }
  if (raw.startsWith("(") && raw.endsWith(")")) {
    const parts = raw.slice(1, -1).split(",").map((x) => Number(x.trim()));
    if (parts.every((n) => !Number.isNaN(n))) return parts;
    return raw;
  }
  if (vtype === "int") {
    const n = parseInt(raw, 10);
    return Number.isNaN(n) ? raw : n;
  }
  if (vtype === "float") {
    const n = parseFloat(raw);
    return Number.isNaN(n) ? raw : n;
  }
  return raw;
}

function collectMediaFormData(orig) {
  const nextData = JSON.parse(JSON.stringify(orig));
  const repeatBuckets = {};
  document.querySelectorAll("#media-form-body .form-row").forEach((row) => {
    const vkey = row.dataset.vkey;
    const val = parseFieldRowValue(row);
    if (row.dataset.repeatIdx !== undefined) {
      if (!repeatBuckets[vkey]) repeatBuckets[vkey] = [];
      repeatBuckets[vkey].push(val);
    } else {
      nextData[vkey] = val;
    }
  });
  for (const [k, arr] of Object.entries(repeatBuckets)) {
    nextData[k] = arr;
  }
  return nextData;
}

function toProjectRelativeRef(absPath) {
  if (!state.projectPath || !absPath) return absPath;
  const projDir = state.projectPath.replace(/[\\/][^\\/]+$/, "");
  const normProj = projDir.replace(/\\/g, "/").toLowerCase();
  const normFile = absPath.replace(/\\/g, "/");
  if (normFile.toLowerCase().startsWith(normProj + "/")) {
    return "@/" + normFile.slice(normProj.length + 1);
  }
  return absPath;
}

async function saveCurrentMedia() {
  const tab = getActiveTab();
  if (!tab || tab.kind !== "media" || !state.mediaSelectedKey) return;
  const orig = state.project.mediadef[state.mediaSelectedKey];
  if (!orig) return;

  const rawJsonEl = $("media-raw-json");
  let nextData;
  if (rawJsonEl) {
    try {
      nextData = JSON.parse(rawJsonEl.value);
    } catch (e) {
      return toast(`JSON 格式错误: ${e.message}`, "err");
    }
  } else {
    nextData = collectMediaFormData(orig);
  }

  try {
    const res = await api("/api/project/media/upsert", {
      method: "POST",
      body: { project_path: state.projectPath, media_name: state.mediaSelectedKey, data: nextData },
    });
    if (res && res.project_mtime) state.projectMtime = Number(res.project_mtime);
    state.project.mediadef[state.mediaSelectedKey] = nextData;
    toast(`已保存媒体「${state.mediaSelectedKey}」`, "ok");
    refreshMediaPreview(state.mediaSelectedKey, nextData);
  } catch (e) {
    toast(`保存失败: ${e.message}`, "err");
  }
}

async function refreshMediaPreview(mediaKey, sec) {
  $("media-preview-label").textContent = `预览: ${mediaKey} (${sec.type})`;
  const wrap = $("media-canvas-wrap");
  if (sec.type === "Audio" || sec.type === "BGM") {
    const fp = sec.filepath || "";
    wrap.innerHTML = fp
      ? `<div style="text-align:center"><p class="muted" style="margin-bottom:10px">${esc(fp)}</p><audio controls src="/api/media?project_path=${encodeURIComponent(state.projectPath)}&ref=${encodeURIComponent(fp)}"></audio></div>`
      : `<div class="canvas-placeholder">请先在右侧设置音频文件路径</div>`;
    $("media-preview-info").textContent = `音量: ${sec.volume ?? 100}`;
    return;
  }
  wrap.innerHTML = `<div class="canvas-placeholder">正在渲染 1080p 预览...</div>`;
  try {
    const res = await api("/api/preview/object", {
      method: "POST",
      body: { project_path: state.projectPath, kind: "media", key: mediaKey },
    });
    wrap.innerHTML = `<img src="/api/file?path=${encodeURIComponent(res.image_path)}&t=${res.ts}" alt="${esc(mediaKey)}" />`;
    $("media-preview-info").textContent = res.info || `${mediaKey} (${sec.type})`;
  } catch (e) {
    wrap.innerHTML = `<div class="canvas-placeholder">预览失败: ${esc(e.message)}</div>`;
  }
}

// =========================================================================
// View 3: Character Visual Editor (Original CTBPage Parity + Local TTS)
// =========================================================================

function parseVoiceStr(v) {
  if (!v || v === "NA") return { engine: "indextts2", voice_id: "", emotion: "neutral" };
  let raw = String(v).trim();
  if (raw.toLowerCase().startsWith("local::")) {
    raw = raw.slice(7).trim();
    const parts = raw.split(":").map((s) => s.trim()).filter(Boolean);
    if (parts.length >= 3) {
      return { engine: parts[0].toLowerCase(), voice_id: parts[1], emotion: parts[2] };
    }
    if (parts.length === 2) {
      if (["indextts2", "qwen3"].includes(parts[0].toLowerCase())) {
        return { engine: parts[0].toLowerCase(), voice_id: parts[1], emotion: "neutral" };
      }
      return { engine: "indextts2", voice_id: parts[0], emotion: parts[1] };
    }
    if (parts.length === 1) {
      return { engine: "indextts2", voice_id: parts[0], emotion: "neutral" };
    }
  }
  return { engine: "indextts2", voice_id: raw, emotion: "neutral" };
}

function renderCharView(charName) {
  if (!state.project) return;
  $("char-ed-title").textContent = `角色: ${charName}`;
  const chartab = state.project.chartab || {};
  const entries = Object.entries(chartab).filter(([k, v]) => (v.Name || k.split(".")[0]) === charName);

  const listEl = $("char-subtype-list");
  listEl.innerHTML = "";
  if (entries.length && (!state.charSelectedSub || !chartab[`${charName}.${state.charSelectedSub}`])) {
    state.charSelectedSub = entries[0][1].Subtype || entries[0][0].split(".")[1] || "default";
  } else if (!entries.length) {
    state.charSelectedSub = null;
  }

  for (const [, v] of entries) {
    const sub = v.Subtype || "default";
    const div = document.createElement("div");
    div.className = `s3-item ${sub === state.charSelectedSub ? "active" : ""}`;
    div.dataset.sub = sub;
    div.innerHTML = `<span>${esc(sub)}</span><span class="s3-item-type">${esc(v.Animation || "NA")}</span>`;
    div.onclick = () => {
      state.charSelectedSub = sub;
      renderCharView(charName);
    };
    listEl.appendChild(div);
  }

  if ($("char-save-status")) $("char-save-status").textContent = "修改自动保存";
  if (state.charSelectedSub) {
    const fullKey = `${charName}.${state.charSelectedSub}`;
    const sec = chartab[fullKey];
    renderCharForm(charName, state.charSelectedSub, sec);
    refreshCharPreview(fullKey);
  }
}

function renderCharForm(charName, sub, sec) {
  const body = $("char-form-body");
  const animes = ["NA", ...getAvailableMediaNames(["Animation", "Sprite", "GroupedAnimation", "BuiltInAnimation"])];
  const bubbles = ["NA", ...getAvailableMediaNames(["Bubble", "Balloon", "DynamicBubble", "ChatWindow"])];
  const vParsed = parseVoiceStr(sec.Voice);
  const speed = (1.0 + (Number(sec.SpeechRate || 0) / 500)).toFixed(2);

  const animeOpts = animes.map((a) => `<option value="${esc(a)}" ${a === sec.Animation ? "selected" : ""}>${esc(a)}</option>`).join("");
  const bubbleOpts = bubbles.map((b) => `<option value="${esc(b)}" ${b === sec.Bubble ? "selected" : ""}>${esc(b)}</option>`).join("");
  const knownVoiceIds = new Set();
  const voiceOptsList = [`<option value="NA">（无配音 NA）</option>`];
  for (const v of state.voices) {
    const vid = v.id || v.voice_id || "";
    if (!vid) continue;
    knownVoiceIds.add(vid);
    voiceOptsList.push(
      `<option value="${esc(vid)}" ${vid === vParsed.voice_id ? "selected" : ""}>${esc(v.name || vid)} (${esc(vid)})</option>`
    );
  }
  if (vParsed.voice_id && vParsed.voice_id !== "NA" && !knownVoiceIds.has(vParsed.voice_id)) {
    voiceOptsList.push(`<option value="${esc(vParsed.voice_id)}" selected>${esc(vParsed.voice_id)} (自定义)</option>`);
  }
  const voiceOpts = voiceOptsList.join("");

  const emoList = [...state.emotions];
  if (vParsed.emotion && !emoList.includes(vParsed.emotion)) emoList.push(vParsed.emotion);
  const emoOpts = emoList.map((e) => `<option value="${esc(e)}" ${e === vParsed.emotion ? "selected" : ""}>${esc(e)}</option>`).join("");

  body.innerHTML = `
    <div class="form-section">
      <div class="form-section-title">基本信息</div>
      <div class="form-row"><label>角色名</label><input id="cf-name" value="${esc(charName)}" disabled /></div>
      <div class="form-row"><label>差分名 (Subtype)</label><input id="cf-sub" value="${esc(sub)}" ${sub === "default" ? "disabled" : ""} /></div>
    </div>
    <div class="form-section">
      <div class="form-section-title">视觉媒体绑定</div>
      <div class="form-row"><label>立绘 (Animation)</label><select id="cf-anim">${animeOpts}</select></div>
      <div class="form-row"><label>气泡 (Bubble)</label><select id="cf-bubble">${bubbleOpts}</select></div>
    </div>
    <div class="form-section">
      <div class="form-section-title">本地离线语音 (Local TTS)</div>
      <div class="form-row">
        <label>合成引擎</label>
        <select id="cf-engine">
          <option value="indextts2" ${vParsed.engine === "indextts2" ? "selected" : ""}>IndexTTS2 (情绪表现力强)</option>
          <option value="qwen3" ${vParsed.engine === "qwen3" ? "selected" : ""}>Qwen3-TTS (快速高自然度)</option>
        </select>
      </div>
      <div class="form-row">
        <label>本地音色库</label>
        <div class="input-with-btn">
          <select id="cf-voice">${voiceOpts}</select>
          <button id="btn-cf-play-ref" class="vsc-btn sm" title="试听参考音">▶</button>
        </div>
      </div>
      <div class="form-row"><label>默认情绪</label><select id="cf-emo">${emoOpts}</select></div>
      <div class="form-row">
        <label><span>语速倍率</span><span id="cf-speed-val">${speed}x</span></label>
        <input id="cf-speed" type="range" min="0.5" max="2.0" step="0.05" value="${speed}" />
      </div>
    </div>
  `;

  $("cf-anim").onchange = () => saveCurrentChar({ refreshPreview: true });
  $("cf-bubble").onchange = () => saveCurrentChar({ refreshPreview: true });
  $("cf-engine").onchange = () => saveCurrentChar({ refreshPreview: false });
  $("cf-voice").onchange = () => saveCurrentChar({ refreshPreview: false });
  $("cf-emo").onchange = () => saveCurrentChar({ refreshPreview: false });
  $("cf-sub").onchange = () => saveCurrentChar({ refreshPreview: true });
  $("cf-speed").oninput = (e) => { $("cf-speed-val").textContent = `${Number(e.target.value).toFixed(2)}x`; };
  $("cf-speed").onchange = () => saveCurrentChar({ refreshPreview: false });
  $("btn-cf-play-ref").onclick = () => {
    const vid = $("cf-voice").value;
    if (!vid || vid === "NA") return toast("请先选择一个本地音色", "err");
    playAudioUrl(`/api/voices/${encodeURIComponent(vid)}/ref`);
  };
}

async function saveCurrentChar(opts = {}) {
  const tab = getActiveTab();
  if (!tab || tab.kind !== "char" || !state.charSelectedSub || !$("cf-anim")) return;
  const charName = tab.key;
  const oldSub = state.charSelectedSub;
  const newSub = $("cf-sub").value.trim() || oldSub;
  const stEl = $("char-save-status");
  if (stEl) stEl.textContent = "保存中...";

  try {
    if (newSub !== oldSub) {
      await api("/api/project/character/rename", {
        method: "POST",
        body: { project_path: state.projectPath, old_name: charName, new_name: charName, old_subtype: oldSub, new_subtype: newSub },
      });
      const oldFull = `${charName}.${oldSub}`;
      const newFull = `${charName}.${newSub}`;
      if (state.project && state.project.chartab && state.project.chartab[oldFull]) {
        state.project.chartab[newFull] = { ...state.project.chartab[oldFull], Subtype: newSub };
        delete state.project.chartab[oldFull];
      }
      state.charSelectedSub = newSub;
    }
    const res = await api("/api/project/character", {
      method: "POST",
      body: {
        project_path: state.projectPath,
        name: charName,
        subtype: state.charSelectedSub,
        animation: $("cf-anim").value,
        bubble: $("cf-bubble").value,
        engine: $("cf-engine").value,
        voice_id: $("cf-voice").value,
        emotion: $("cf-emo").value,
        speed: parseFloat($("cf-speed").value),
      },
    });
    if (res && res.project_mtime) state.projectMtime = Number(res.project_mtime);
    if (state.project && state.project.chartab && res.key && res.entry) {
      state.project.chartab[res.key] = res.entry;
    }
    if (newSub !== oldSub) {
      renderExplorerTrees();
      renderCharView(charName);
    } else {
      const subItem = Array.from($("char-subtype-list").children).find((el) => el.dataset.sub === state.charSelectedSub);
      if (subItem) {
        const typeEl = subItem.querySelector(".s3-item-type");
        if (typeEl) typeEl.textContent = res.entry.Animation || "NA";
      }
      if (opts.refreshPreview) {
        refreshCharPreview(res.key);
      }
    }
    if (stEl) stEl.textContent = "已自动保存 ✓";
  } catch (e) {
    if (stEl) stEl.textContent = "保存失败";
    toast(`自动保存失败: ${e.message}`, "err");
  }
}

async function refreshCharPreview(fullKey) {
  $("char-preview-label").textContent = `预览: ${fullKey}`;
  const wrap = $("char-canvas-wrap");
  wrap.innerHTML = `<div class="canvas-placeholder">正在渲染立绘与气泡组合...</div>`;
  try {
    const res = await api("/api/preview/object", {
      method: "POST",
      body: { project_path: state.projectPath, kind: "character", key: fullKey },
    });
    wrap.innerHTML = `<img src="/api/file?path=${encodeURIComponent(res.image_path)}&t=${res.ts}" alt="${esc(fullKey)}" />`;
    $("char-preview-info").textContent = res.info || fullKey;
  } catch (e) {
    wrap.innerHTML = `<div class="canvas-placeholder">预览失败: ${esc(e.message)}</div>`;
  }
}

// =========================================================================
// View 4: Full Multi-Category Settings (Project / TTS / BIA / Edit / Export / AI)
// =========================================================================

function openSettingsTab(cat = "project") {
  state.settingsCat = cat;
  openTab({ id: "settings:all", kind: "settings", title: "设置 (Settings)", key: "all" });
}

function renderSettingsView() {
  document.querySelectorAll(".snav-item").forEach((b) => {
    b.classList.toggle("active", b.dataset.scat === state.settingsCat);
  });
  const titles = {
    project: "项目设置 (Project Config)",
    tts: "本地语音合成 (Local TTS)",
    bia: "内置动画与骰子 (Built-in Animation)",
    edit: "编辑器与导入行为 (Edit & System)",
    export: "预览与视频导出 (Preview & Export)",
    ai: "Agent 配置 (OpenAI Compatible LLM)",
  };
  $("settings-cat-title").textContent = titles[state.settingsCat] || "设置";
  const body = $("settings-body");
  const p = state.preferences || {};

  if (state.settingsCat === "project") {
    const cfg = (state.project && state.project.config) || {};
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">项目名称 (Name)</label><div class="s-desc">显示在工程标题栏与最近项目列表</div><input id="sp-name" value="${esc(cfg.Name || "")}" /></div>
      <div class="setting-item"><label class="s-title">封面图路径 (Cover)</label><div class="s-desc">工程封面图片路径</div><input id="sp-cover" value="${esc(cfg.Cover || "./assets/cover.jpg")}" /></div>
      <div class="setting-item"><label class="s-title">画面分辨率 (Width × Height)</label><div class="s-desc">默认 1920 × 1080</div>
        <div class="form-grid-2"><input id="sp-width" type="number" value="${cfg.Width || 1920}" /><input id="sp-height" type="number" value="${cfg.Height || 1080}" /></div>
      </div>
      <div class="setting-item"><label class="s-title">视频帧率 (frame_rate)</label><div class="s-desc">标准帧率为 30 fps</div><input id="sp-fps" type="number" value="${cfg.frame_rate || 30}" /></div>
      <div class="setting-item"><label class="s-title">渲染图层顺序 (Zorder)</label><div class="s-desc">从底到顶的图层排列（逗号分隔）</div><input id="sp-zorder" value="${esc((cfg.Zorder || []).join(","))}" /></div>
    `;
  } else if (state.settingsCat === "tts") {
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">本地 TTS 服务地址 (LocalTTS.server_url)</label><div class="s-desc">双引擎本地语音合成服务地址，默认 http://127.0.0.1:9880</div><input id="sp-tts-url" value="${esc(p["LocalTTS.server_url"] || "http://127.0.0.1:9880")}" /></div>
      <div class="setting-item"><label class="s-title">默认语音引擎 (LocalTTS.default_engine)</label><div class="s-desc">未指定引擎时的默认本地模型</div>
        <select id="sp-tts-eng">
          <option value="indextts2" ${p["LocalTTS.default_engine"] === "indextts2" ? "selected" : ""}>IndexTTS2</option>
          <option value="qwen3" ${p["LocalTTS.default_engine"] === "qwen3" ? "selected" : ""}>Qwen3-TTS</option>
        </select>
      </div>
      <div class="setting-item"><label class="s-title">语音合成屏蔽符号 (Edit.masked_symbol)</label><div class="s-desc">合成语音前自动过滤掉的字符（例如 *~#）</div><input id="sp-masked" value="${esc(p["Edit.masked_symbol"] || "")}" /></div>
      <div class="setting-item"><label class="s-title">本地 TTS 模型与服务托管</label><div class="s-desc">检测与下载离线模型权重（Qwen3-TTS / IndexTTS2），或手动重载本地 TTS 服务</div>
        <div class="row-actions" style="margin-top:6px">
          <button type="button" id="btn-settings-models" class="vsc-btn primary">管理 / 下载本地 TTS 模型...</button>
          <button type="button" id="btn-settings-tts-start" class="vsc-btn">启动 / 重载 TTS 服务</button>
        </div>
      </div>
    `;
    $("btn-settings-models").onclick = () => openModelManagerModal(false);
    $("btn-settings-tts-start").onclick = async () => {
      try {
        await api("/api/tts/start", { method: "POST", body: { restart: true, warmup: true } });
        toast("正在启动/重载本地 TTS 服务...", "ok");
        checkTtsStatus();
      } catch (e) {
        toast(`启动失败: ${e.message}`, "err");
      }
    };
  } else if (state.settingsCat === "bia") {
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">骰子规则模式 (BIA.dice_mode)</label><div class="s-desc">决定 &lt;dice&gt;: 动画中大成功/大失败的判定规则</div>
        <select id="sp-dice-mode">
          <option value="COC" ${p["BIA.dice_mode"] === "COC" ? "selected" : ""}>COC (低出目成功)</option>
          <option value="DND" ${p["BIA.dice_mode"] === "DND" ? "selected" : ""}>DND (高出目成功)</option>
          <option value="RULELESS" ${p["BIA.dice_mode"] === "RULELESS" ? "selected" : ""}>无规则 (RULELESS)</option>
        </select>
      </div>
      <div class="setting-item"><label class="s-title">大成功/大失败阈值 (BIA.dice_threshold)</label><div class="s-desc">例如 0.05 表示 5%（D100 中 1-5 / 96-100）</div><input id="sp-dice-th" type="number" step="0.01" value="${p["BIA.dice_threshold"] ?? 0.05}" /></div>
      <div class="setting-item"><label class="s-title">内置动画字体 (BIA.font)</label><div class="s-desc">骰子与血条动画使用的字体路径</div><input id="sp-bia-font" value="${esc(p["BIA.font"] || "./assets/SourceHanSerifSC-Heavy.otf")}" /></div>
      <div class="setting-item"><label class="s-title">内置动画字号比例 (BIA.font_size)</label><div class="s-desc">相对画布高度的比例，默认 0.0521</div><input id="sp-bia-fsize" type="number" step="0.001" value="${p["BIA.font_size"] ?? 0.0521}" /></div>
      <div class="setting-item"><label class="s-title">血条心形图标 (BIA.heart_pic / BIA.heart_shape)</label><div class="s-desc">满血图标与空心轮廓路径</div>
        <div class="form-grid-2"><input id="sp-heart-pic" value="${esc(p["BIA.heart_pic"] || "./assets/heart.png")}" /><input id="sp-heart-shape" value="${esc(p["BIA.heart_shape"] || "./assets/heart_shape.png")}" /></div>
      </div>
      <div class="setting-item"><label class="s-title">血条图标间距 (BIA.heart_distance)</label><div class="s-desc">相对画布宽度的比例，默认 0.026</div><input id="sp-heart-dist" type="number" step="0.001" value="${p["BIA.heart_distance"] ?? 0.026}" /></div>
    `;
  } else if (state.settingsCat === "edit") {
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">工作台配色方案 (UI Theme)</label><div class="s-desc">支持参考图清爽亮色、本机 VS Code 高对比度纯黑 (Default High Contrast) 与经典深灰</div>
        <select id="sp-ui-theme">
          <option value="light" ${state.uiTheme === "light" ? "selected" : ""}>亮色工坊 (Light)</option>
          <option value="dark-hc" ${state.uiTheme === "dark-hc" ? "selected" : ""}>VS Code 高对比度 (Default High Contrast 纯黑)</option>
          <option value="dark-modern" ${state.uiTheme === "dark-modern" ? "selected" : ""}>VS Code Dark Modern (深灰)</option>
        </select>
      </div>
      <div class="setting-item"><label class="s-title">界面语言 (System.lang)</label>
        <select id="sp-lang"><option value="zh" ${p["System.lang"] !== "en" ? "selected" : ""}>简体中文 (zh)</option><option value="en" ${p["System.lang"] === "en" ? "selected" : ""}>English (en)</option></select>
      </div>
      <div class="setting-item"><label class="s-title">编辑器字号 (System.editer_fontsize)</label><input id="sp-ed-fs" type="number" value="${p["System.editer_fontsize"] ?? 12}" /></div>
      <div class="setting-item"><label class="s-title">导入重名处理策略 (Edit.import_mode)</label>
        <select id="sp-imp-mode"><option value="add" ${p["Edit.import_mode"] !== "replace" ? "selected" : ""}>追加重命名 (_new)</option><option value="replace" ${p["Edit.import_mode"] === "replace" ? "selected" : ""}>覆盖同名对象 (replace)</option></select>
      </div>
      <div class="setting-item"><label class="check-row"><input id="sp-auto-periods" type="checkbox" ${p["Edit.auto_periods"] ? "checked" : ""} /> 对话末尾自动补全句号 (Edit.auto_periods)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-ast-imp" type="checkbox" ${p["Edit.asterisk_import"] ? "checked" : ""} /> 导入剧本时保留星标标记 (Edit.asterisk_import)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-perf" type="checkbox" ${p["System.performance_mode"] ? "checked" : ""} /> 性能模式 (System.performance_mode)</label></div>
    `;
  } else if (state.settingsCat === "export") {
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">导出视频质量 CRF (Export.crf)</label><div class="s-desc">数值越小画质越高体积越大，推荐 18 ~ 24</div><input id="sp-crf" type="number" min="14" max="35" value="${p["Export.crf"] ?? 24}" /></div>
      <div class="setting-item"><label class="check-row"><input id="sp-hwaccels" type="checkbox" ${p["Export.hwaccels"] ? "checked" : ""} /> 启用硬件加速编码 (Export.hwaccels)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-srt" type="checkbox" ${p["Export.export_srt"] ? "checked" : ""} /> 导出视频时同步生成 SRT 字幕 (Export.export_srt)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-split" type="checkbox" ${p["Export.force_split_clip"] ? "checked" : ""} /> 强制分段导出 (Export.force_split_clip)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-alpha" type="checkbox" ${p["Export.alpha_export"] ? "checked" : ""} /> 透明通道视频导出 (Export.alpha_export)</label></div>
      <div class="setting-item"><label class="check-row"><input id="sp-fps-cnt" type="checkbox" ${p["Preview.framerate_counter"] ? "checked" : ""} /> 预览时显示帧率计数器 (Preview.framerate_counter)</label></div>
    `;
  } else if (state.settingsCat === "ai") {
    const a = state.agentConfig || {};
    body.innerHTML = `
      <div class="setting-item"><label class="s-title">OpenAI 兼容 API Base URL</label><div class="s-desc">支持 DeepSeek / SiliconFlow / OpenRouter / 本地 Ollama 等</div><input id="sp-ai-url" value="${esc(a.base_url || "https://api.openai.com/v1")}" /></div>
      <div class="setting-item"><label class="s-title">API Key</label><div class="s-desc">留空表示保持已保存的密钥不变（仅存储在本地，不会提交到 Git）</div><input id="sp-ai-key" type="password" placeholder="${a.has_api_key ? `已保存 (${a.api_key_masked})` : "sk-..."}" /></div>
      <div class="setting-item"><label class="s-title">模型名称 (Model)</label><div class="s-desc">例如 deepseek-chat、gpt-4o-mini、qwen2.5-72b-instruct</div><input id="sp-ai-model" value="${esc(a.model || "deepseek-chat")}" /></div>
      <div class="setting-item"><label class="s-title">Temperature</label><input id="sp-ai-temp" type="number" step="0.1" min="0" max="2" value="${a.temperature ?? 0.3}" /></div>
    `;
  }
}

async function saveCurrentSettings() {
  try {
    if (state.settingsCat === "project") {
      if (!state.projectPath) return toast("当前未打开工程", "err");
      const cfg = {
        Name: $("sp-name").value.trim(),
        Cover: $("sp-cover").value.trim(),
        Width: parseInt($("sp-width").value, 10) || 1920,
        Height: parseInt($("sp-height").value, 10) || 1080,
        frame_rate: parseInt($("sp-fps").value, 10) || 30,
        Zorder: $("sp-zorder").value.split(",").map((x) => x.trim()).filter(Boolean),
      };
      const res = await api("/api/project/config", { method: "POST", body: { project_path: state.projectPath, config: cfg } });
      if (res && res.project_mtime) state.projectMtime = Number(res.project_mtime);
      state.project.config = res.config;
      updateStatusBar();
      await refreshProjectList();
      toast("项目设置已保存", "ok");
    } else if (state.settingsCat === "ai") {
      const res = await api("/api/agent/config", {
        method: "POST",
        body: {
          base_url: $("sp-ai-url").value.trim(),
          api_key: $("sp-ai-key").value.trim(),
          model: $("sp-ai-model").value.trim(),
          temperature: parseFloat($("sp-ai-temp").value),
        },
      });
      state.agentConfig = res.config || {};
      updateAgentHint();
      toast("AI 助手配置已保存", "ok");
    } else {
      const vals = {};
      if (state.settingsCat === "tts") {
        vals["LocalTTS.server_url"] = $("sp-tts-url").value.trim();
        vals["LocalTTS.default_engine"] = $("sp-tts-eng").value;
        vals["Edit.masked_symbol"] = $("sp-masked").value;
      } else if (state.settingsCat === "bia") {
        vals["BIA.dice_mode"] = $("sp-dice-mode").value;
        vals["BIA.dice_threshold"] = parseFloat($("sp-dice-th").value);
        vals["BIA.font"] = $("sp-bia-font").value.trim();
        vals["BIA.font_size"] = parseFloat($("sp-bia-fsize").value);
        vals["BIA.heart_pic"] = $("sp-heart-pic").value.trim();
        vals["BIA.heart_shape"] = $("sp-heart-shape").value.trim();
        vals["BIA.heart_distance"] = parseFloat($("sp-heart-dist").value);
      } else if (state.settingsCat === "edit") {
        const chosenTheme = $("sp-ui-theme") ? $("sp-ui-theme").value : state.uiTheme;
        applyTheme(chosenTheme, false);
        vals["ui_theme"] = chosenTheme;
        vals["System.lang"] = $("sp-lang").value;
        vals["System.editer_fontsize"] = parseInt($("sp-ed-fs").value, 10);
        vals["Edit.import_mode"] = $("sp-imp-mode").value;
        vals["Edit.auto_periods"] = $("sp-auto-periods").checked;
        vals["Edit.asterisk_import"] = $("sp-ast-imp").checked;
        vals["System.performance_mode"] = $("sp-perf").checked;
      } else if (state.settingsCat === "export") {
        vals["Export.crf"] = parseInt($("sp-crf").value, 10);
        vals["Export.hwaccels"] = $("sp-hwaccels").checked;
        vals["Export.export_srt"] = $("sp-srt").checked;
        vals["Export.force_split_clip"] = $("sp-split").checked;
        vals["Export.alpha_export"] = $("sp-alpha").checked;
        vals["Preview.framerate_counter"] = $("sp-fps-cnt").checked;
      }
      const res = await api("/api/preferences", { method: "POST", body: { values: vals } });
      state.preferences = res.values || {};
      toast("全局设置已保存到 ~/.rplgen/preference.json", "ok");
    }
  } catch (e) {
    toast(`保存设置失败: ${e.message}`, "err");
  }
}

// =========================================================================
// Native Dialog Helpers & Menu Actions
// =========================================================================

async function pickLocalFiles(kind = "all", allowMultiple = true) {
  if (hasNativeDialog()) {
    return await window.pywebview.api.pick_files(kind, allowMultiple, state.projectPath || null);
  }
  const p = await uiPrompt("请输入本地文件绝对路径（在桌面端中将弹出系统文件选择器）：", "", "选择本地文件");
  return p && p.trim() ? [p.trim()] : [];
}

async function actionOpenProject() {
  let path = null;
  if (hasNativeDialog()) {
    path = await window.pywebview.api.open_project(state.projectPath || null);
  } else {
    path = await uiPrompt("请输入 .rgpj 工程文件完整路径：", state.projectPath || "", "打开工程");
  }
  if (path) {
    await loadProject(path);
    await refreshProjectList();
    toast("已打开工程", "ok");
  }
}

async function actionSaveAs() {
  if (!state.projectPath) return toast("当前未打开工程", "err");
  let target = null;
  if (hasNativeDialog()) {
    const defName = ((state.project && state.project.config && state.project.config.Name) || "project") + ".rgpj";
    target = await window.pywebview.api.save_project_as(defName, state.projectPath);
  } else {
    target = await uiPrompt("另存为 .rgpj 路径：", state.projectPath, "工程另存为");
  }
  if (!target) return;
  try {
    const res = await api("/api/project/save_as", { method: "POST", body: { project_path: state.projectPath, target_path: target } });
    await loadProject(res.project_path);
    await refreshProjectList();
    toast(`工程已另存为: ${res.project_path}`, "ok");
  } catch (e) {
    toast(`另存为失败: ${e.message}`, "err");
  }
}

async function actionImportFiles(kind, targetType = null) {
  if (!state.projectPath) return toast("请先打开一个工程", "err");
  const files = await pickLocalFiles(kind, true);
  if (!files || !files.length) return;
  try {
    const res = await api("/api/project/import_files", {
      method: "POST",
      body: {
        project_path: state.projectPath,
        file_paths: files,
        import_mode: state.preferences["Edit.import_mode"] || "add",
        target_type: targetType,
      },
    });
    await loadProject(state.projectPath, true);
    toast((res.summary || []).join("；") || "导入完成", "ok", 5000);
  } catch (e) {
    toast(`导入失败: ${e.message}`, "err");
  }
}

async function actionExportFiles() {
  if (!state.projectPath) return toast("请先打开一个工程", "err");
  let folder = null;
  if (hasNativeDialog()) {
    folder = await window.pywebview.api.pick_folder(state.projectPath);
  } else {
    folder = await uiPrompt("请输入导出目标文件夹路径：", "", "导出工程文件");
  }
  if (!folder) return;
  try {
    const res = await api("/api/project/export_files", {
      method: "POST",
      body: { project_path: state.projectPath, target_dir: folder },
    });
    toast(`已导出 ${(res.files || []).length} 个工程文件到 ${res.target_dir}`, "ok", 5000);
  } catch (e) {
    toast(`导出工程文件失败: ${e.message}`, "err");
  }
}

async function actionSaveCurrent() {
  const tab = getActiveTab();
  if (!tab) return;
  if (tab.kind === "script") await saveCurrentScript();
  else if (tab.kind === "media") await saveCurrentMedia();
  else if (tab.kind === "char") await saveCurrentChar();
  else if (tab.kind === "settings") await saveCurrentSettings();
}

function dispatchAction(act) {
  closeAllMenus();
  switch (act) {
    case "new-project": $("modal-new-project").classList.remove("hidden"); break;
    case "open-project": actionOpenProject(); break;
    case "save-current": actionSaveCurrent(); break;
    case "save-as": actionSaveAs(); break;
    case "import-template": openTemplatesModal(); break;
    case "import-media": actionImportFiles("media"); break;
    case "import-scripts": actionImportFiles("scripts"); break;
    case "export-bundle": openExportBundleModal(); break;
    case "export-scripts": actionExportFiles(); break;
    case "open-project-settings": openSettingsTab("project"); break;
    case "open-settings": openSettingsTab("project"); break;
    case "open-manual-guides": openManualTab("guides"); break;
    case "open-manual-commands": openManualTab("commands"); break;
    case "open-manual-sidebar": switchSidebar("manual"); break;
    case "open-log-parser": switchSidebar("logparser"); break;
    case "add-asterisk-marks": runAsteriskMarks("add", true); break;
    case "remove-pending-asterisk": runAsteriskMarks("remove_pending", true); break;
    case "remove-all-asterisk": runAsteriskMarks("remove_all", true); break;
    case "synth-all": synthesizeCurrentScript(); break;
    case "audit-audio": auditCurrentScript(); break;
    case "play-preview": playCurrentScriptPreview(); break;
    case "export-pr-xml": exportCurrentPrXml(); break;
    case "export-mp4": exportCurrentMp4(); break;
    case "toggle-sidebar": toggleSidebar(); break;
    case "toggle-bottom": toggleBottomPanel(); break;
    case "open-console": switchBottomTab("console", true); break;
    case "toggle-copilot": toggleCopilot(); break;
    case "theme-light": applyTheme("light", true); break;
    case "theme-dark-hc": applyTheme("dark-hc", true); break;
    case "theme-dark-modern": applyTheme("dark-modern", true); break;
  }
}

function closeAllMenus() {
  document.querySelectorAll(".menu-item.open").forEach((m) => m.classList.remove("open"));
  const pop = $("theme-popover");
  if (pop) pop.classList.add("hidden");
}

function bindMenus() {
  document.querySelectorAll(".menu-item").forEach((item) => {
    item.querySelector(".menu-trigger").onclick = (e) => {
      e.stopPropagation();
      const wasOpen = item.classList.contains("open");
      closeAllMenus();
      if (!wasOpen) item.classList.add("open");
    };
  });
  document.addEventListener("click", closeAllMenus);
  document.querySelectorAll("[data-action]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      dispatchAction(btn.dataset.action);
    };
  });

  $("project-select").onchange = (e) => loadProject(e.target.value);
  $("btn-tb-save").onclick = () => actionSaveCurrent();
  $("btn-tb-template").onclick = () => openTemplatesModal();
  $("btn-tb-synth").onclick = () => synthesizeCurrentScript();
  $("btn-tb-play").onclick = () => playCurrentScriptPreview();
  if ($("btn-tb-agent")) $("btn-tb-agent").onclick = () => toggleCopilot();
  if ($("btn-tb-mcp")) {
    $("btn-tb-mcp").onclick = () => {
      openManualTab("guides");
      toast("已内置 17 个回声工坊 MCP 工具（支持剧本标注、TTS 合成、质检、预览与导出）", "info", 4000);
    };
  }
  if ($("compile-pill")) {
    $("compile-pill").onclick = () => {
      const a = state.lastAnalysis;
      if (a && a.diagnostics && a.diagnostics.length) {
        const first = a.diagnostics[0];
        state.scriptMode = "code";
        const sname = getCurrentScriptName();
        if (sname) openTab({ id: `script:${sname}`, kind: "script", title: `剧本-${sname}`, key: sname });
        if (state.rglEditor) state.rglEditor.scrollToLine(first.line || 1);
        toast(`第 ${first.line} 行: ${first.message}`, first.severity === "error" ? "err" : "info", 4500);
      } else {
        switchBottomTab("console", true);
      }
    };
  }
  document.querySelectorAll(".top-mode-btn[data-top-mode]").forEach((btn) => {
    btn.onclick = () => {
      const m = btn.dataset.topMode;
      if (m === "manual") {
        openManualTab("commands");
      } else {
        state.scriptMode = m;
        const sname = getCurrentScriptName();
        if (sname) openTab({ id: `script:${sname}`, kind: "script", title: `剧本-${sname}`, key: sname });
        document.querySelectorAll(".seg-btn[data-script-mode]").forEach((b) => b.classList.toggle("active", b.dataset.scriptMode === m));
        $("pane-storyboard").classList.toggle("active", m === "storyboard");
        $("pane-code").classList.toggle("active", m === "code");
        if (m === "code" && state.rglEditor) state.rglEditor.renderViewport(true);
        syncTopModeButtons(m);
      }
    };
  });
}

function bindGlobalShortcuts() {
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      actionSaveCurrent();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b") {
      e.preventDefault();
      toggleSidebar();
    } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "j") {
      e.preventDefault();
      toggleBottomPanel();
    } else if ((e.ctrlKey || e.metaKey) && e.key === ",") {
      e.preventDefault();
      openSettingsTab("project");
    } else if (e.key === "F1") {
      e.preventDefault();
      openManualTab("commands");
    } else if (e.key === "F5") {
      e.preventDefault();
      playCurrentScriptPreview();
    }
  });
}

// =========================================================================
// Layout, Sidebar, Voices, Log Parser, Modals, Copilot
// =========================================================================

function toggleSidebar() {
  const sb = $("left-sidebar");
  sb.classList.toggle("collapsed");
  $("btn-toggle-sidebar").classList.toggle("active", !sb.classList.contains("collapsed"));
}

function toggleBottomPanel() {
  const bp = $("bottom-panel");
  bp.classList.toggle("collapsed");
  $("btn-toggle-bottom").classList.toggle("active", !bp.classList.contains("collapsed"));
}

function toggleCopilot() {
  const cp = $("copilot-pane");
  cp.classList.toggle("collapsed");
  $("btn-toggle-copilot").classList.toggle("active", !cp.classList.contains("collapsed"));
}

function switchSidebar(sideName) {
  $("left-sidebar").classList.remove("collapsed");
  $("btn-toggle-sidebar").classList.add("active");
  document.querySelectorAll(".ab-btn[data-side]").forEach((b) => b.classList.toggle("active", b.dataset.side === sideName));
  document.querySelectorAll(".side-view").forEach((v) => v.classList.toggle("active", v.id === `side-${sideName}`));
}

function switchBottomTab(tabName, expand = false) {
  state.bottomTab = tabName === "console" ? "console" : "preview";
  if (expand) {
    $("bottom-panel").classList.remove("collapsed");
    $("btn-toggle-bottom").classList.add("active");
  }
  document.querySelectorAll(".ptab[data-btab]").forEach((b) => {
    b.classList.toggle("active", b.dataset.btab === state.bottomTab);
  });
  ["preview", "console"].forEach((k) => {
    const ctrl = $(`bp-ctrl-${k}`);
    const pane = $(`bp-pane-${k}`);
    if (ctrl) ctrl.classList.toggle("active", k === state.bottomTab);
    if (pane) pane.classList.toggle("active", k === state.bottomTab);
  });
  if (state.bottomTab === "console") {
    state.unreadErrors = 0;
    updateConsoleErrBadge();
    const out = $("console-output");
    if (out && $("console-autoscroll") && $("console-autoscroll").checked) {
      out.scrollTop = out.scrollHeight;
    }
  }
}

function updateConsoleErrBadge() {
  const badge = $("console-err-badge");
  if (!badge) return;
  if (state.unreadErrors > 0) {
    badge.textContent = String(state.unreadErrors);
    badge.classList.remove("hidden");
  } else {
    badge.textContent = "0";
    badge.classList.add("hidden");
  }
}

function passesLogFilter(entry) {
  const f = state.logFilter || "ALL";
  if (f === "ERROR") return entry.level === "ERROR";
  if (f === "WARN") return entry.level === "ERROR" || entry.level === "WARN";
  return true;
}

function makeLogLineNode(entry) {
  const div = document.createElement("div");
  div.className = `log-line log-lvl-${entry.level || "INFO"}`;
  div.innerHTML = `<span class="log-ts">${esc(entry.ts)}</span><span class="log-lvl">${esc(entry.level)}</span><span class="log-src">[${esc(entry.source || "System")}]</span><span class="log-msg">${esc(entry.message)}</span>`;
  return div;
}

function renderAllConsoleLogs() {
  const out = $("console-output");
  if (!out) return;
  out.innerHTML = "";
  const frag = document.createDocumentFragment();
  for (const entry of state.logEntries) {
    if (passesLogFilter(entry)) frag.appendChild(makeLogLineNode(entry));
  }
  out.appendChild(frag);
  if ($("console-autoscroll") && $("console-autoscroll").checked) {
    out.scrollTop = out.scrollHeight;
  }
}

let _pollingLogs = false;
async function pollConsoleLogs() {
  if (_pollingLogs) return;
  _pollingLogs = true;
  try {
    const res = await api(`/api/logs?since=${state.logSeq}&limit=400`);
    const entries = (res && res.entries) || [];
    if (res && typeof res.latest_seq === "number" && res.latest_seq > state.logSeq) {
      state.logSeq = res.latest_seq;
    }
    if (entries.length) {
      const out = $("console-output");
      const frag = document.createDocumentFragment();
      let newErrs = 0;
      for (const e of entries) {
        state.logEntries.push(e);
        if (e.level === "ERROR") newErrs++;
        if (passesLogFilter(e)) frag.appendChild(makeLogLineNode(e));
      }
      if (state.logEntries.length > 2000) {
        state.logEntries = state.logEntries.slice(-2000);
      }
      if (out) {
        out.appendChild(frag);
        while (out.childElementCount > 2000) out.removeChild(out.firstElementChild);
        if ($("console-autoscroll") && $("console-autoscroll").checked) {
          out.scrollTop = out.scrollHeight;
        }
      }
      if (newErrs > 0 && state.bottomTab !== "console") {
        state.unreadErrors += newErrs;
        updateConsoleErrBadge();
      }
    }
  } catch (_) {
    // Ignore transient polling errors
  } finally {
    _pollingLogs = false;
  }
}

function startConsolePolling() {
  pollConsoleLogs();
  setInterval(pollConsoleLogs, 1200);
}

let _checkingDiskMtime = false;
async function checkProjectDiskChanged() {
  if (
    _checkingDiskMtime ||
    document.hidden ||
    !state.projectPath ||
    state.agentBusy
  ) {
    return;
  }
  const activeTab = getActiveTab();
  if (activeTab && activeTab.kind === "script" && state.rglEditor && state.project && state.project.scripts) {
    const savedText = (state.project.scripts[activeTab.key] || {}).rgl_text || "";
    if (state.rglEditor.getValue() !== savedText) {
      return;
    }
  }
  _checkingDiskMtime = true;
  try {
    const res = await api(`/api/project/mtime?path=${encodeURIComponent(state.projectPath)}&_t=${Date.now()}`, { cache: "no-store" });
    const nextMtime = Number((res && res.mtime_ns) || 0);
    if (nextMtime && state.projectMtime && nextMtime !== state.projectMtime) {
      await loadProject(state.projectPath, true);
      toast("检测到工程文件在外部已更新，工作区已自动刷新", "info", 3000);
    }
  } catch (_) {
    // Ignore transient disk polling failures
  } finally {
    _checkingDiskMtime = false;
  }
}

function startProjectWatcher() {
  window.addEventListener("focus", () => checkProjectDiskChanged());
  setInterval(checkProjectDiskChanged, 3500);
}

function bindLayoutToggles() {
  $("btn-toggle-sidebar").onclick = toggleSidebar;
  $("btn-toggle-bottom").onclick = toggleBottomPanel;
  $("btn-close-bottom").onclick = toggleBottomPanel;
  $("btn-toggle-copilot").onclick = toggleCopilot;
  $("btn-ab-settings").onclick = () => openSettingsTab("project");
  $("btn-side-proj-cfg").onclick = () => openSettingsTab("project");
  $("btn-side-refresh").onclick = () => loadProject(state.projectPath, true);
  $("btn-rerender-frame").onclick = () => {
    const sname = getCurrentScriptName();
    if (sname && state.lastPreviewLine !== null) renderPreviewFrame(sname, state.lastPreviewLine);
  };

  document.querySelectorAll(".ptab[data-btab]").forEach((tabBtn) => {
    tabBtn.onclick = () => switchBottomTab(tabBtn.dataset.btab, true);
  });
  if ($("console-filter")) {
    $("console-filter").onchange = (e) => {
      state.logFilter = e.target.value;
      renderAllConsoleLogs();
    };
  }
  if ($("btn-console-clear")) {
    $("btn-console-clear").onclick = async () => {
      await api("/api/logs/clear", { method: "POST" });
      state.logEntries = [];
      state.unreadErrors = 0;
      updateConsoleErrBadge();
      renderAllConsoleLogs();
    };
  }
  if ($("btn-console-copy")) {
    $("btn-console-copy").onclick = () => {
      const txt = state.logEntries
        .filter(passesLogFilter)
        .map((e) => `${e.ts} [${e.level}] [${e.source}] ${e.message}`)
        .join("\n");
      copyTextToClipboard(txt || "(暂无日志)", "已复制控制台日志");
    };
  }

  document.querySelectorAll(".ab-btn[data-side]").forEach((btn) => {
    btn.onclick = () => {
      const target = btn.dataset.side;
      const isAlready = btn.classList.contains("active") && !$("left-sidebar").classList.contains("collapsed");
      if (isAlready) toggleSidebar();
      else switchSidebar(target);
    };
  });

  if ($("btn-theme-toggle")) {
    $("btn-theme-toggle").onclick = (e) => {
      e.stopPropagation();
      $("theme-popover").classList.toggle("hidden");
    };
  }
  document.querySelectorAll(".tp-item[data-set-theme]").forEach((btn) => {
    btn.onclick = (e) => {
      e.stopPropagation();
      applyTheme(btn.dataset.setTheme, true);
    };
  });
  if ($("status-theme-pill")) {
    $("status-theme-pill").onclick = () => {
      const idx = THEME_ORDER.indexOf(state.uiTheme);
      const next = THEME_ORDER[(idx + 1) % THEME_ORDER.length];
      applyTheme(next, true);
    };
  }
  if ($("char-search-input")) {
    $("char-search-input").oninput = (e) => {
      state.charSearchQuery = e.target.value;
      renderExplorerTrees();
    };
  }
}

function bindSidebarEvents() {
  // Collapsible 3 trees
  document.querySelectorAll(".tree-header[data-toggle]").forEach((hdr) => {
    hdr.onclick = (e) => {
      if (e.target.closest("button")) return;
      $(hdr.dataset.toggle).classList.toggle("open");
    };
  });

  // Import preset template from MediaDef tree header
  $("btn-tree-import-tpl").onclick = (e) => {
    e.stopPropagation();
    openTemplatesModal();
  };

  // Add Character
  $("btn-add-char").onclick = async (e) => {
    e.stopPropagation();
    if (!state.projectPath) return toast("请先打开工程", "err");
    const name = await uiPrompt("请输入新角色名称：", "", "新增角色");
    if (!name || !name.trim()) return;
    try {
      await api("/api/project/character", {
        method: "POST",
        body: { project_path: state.projectPath, name: name.trim(), subtype: "default" },
      });
      await loadProject(state.projectPath, true);
      openTab({ id: `char:${name.trim()}`, kind: "char", title: `角色-${name.trim()}`, key: name.trim() });
      toast(`已新增角色「${name.trim()}」`, "ok");
    } catch (err) {
      toast(`新增角色失败: ${err.message}`, "err");
    }
  };

  // Add Script
  $("btn-add-script").onclick = async (e) => {
    e.stopPropagation();
    if (!state.projectPath) return toast("请先打开工程", "err");
    const sname = await uiPrompt("请输入新剧本名称：", "", "新建剧本");
    if (!sname || !sname.trim()) return;
    try {
      await api("/api/project/script/new", {
        method: "POST",
        body: { project_path: state.projectPath, script_name: sname.trim() },
      });
      await loadProject(state.projectPath, true);
      openTab({ id: `script:${sname.trim()}`, kind: "script", title: `剧本-${sname.trim()}`, key: sname.trim() });
      toast(`已新建剧本「${sname.trim()}」`, "ok");
    } catch (err) {
      toast(`新建剧本失败: ${err.message}`, "err");
    }
  };

  // Voices sidebar
  $("btn-refresh-voices").onclick = async () => {
    const res = await api("/api/voices");
    state.voices = res.voices || [];
    renderVoiceSidebar();
    toast("已刷新本地音色库", "ok");
  };
  $("btn-open-voice-design").onclick = () => {
    $("vd-id").value = getUniqueVoiceId("custom_voice");
    $("modal-voice-design").classList.remove("hidden");
  };

  // Log Parser sidebar
  $("btn-pick-log-file").onclick = async () => {
    const files = await pickLocalFiles("log", false);
    if (!files || !files.length) return;
    try {
      const res = await api("/api/log/read_file", { method: "POST", body: { file_path: files[0] } });
      $("side-log-input").value = res.text || "";
      toast(`已载入文件 ${res.filename}`, "ok");
    } catch (e) {
      toast(`读取失败: ${e.message}`, "err");
    }
  };

  const runLogParse = async (asNewScript) => {
    if (!state.projectPath) return toast("请先打开一个工程", "err");
    const raw = $("side-log-input").value.trim();
    if (!raw) return toast("请先粘贴或选择跑团记录", "err");
    try {
      const parsed = await api("/api/log/parse", {
        method: "POST",
        body: {
          raw_text: raw,
          add_tts_marker: $("side-log-tts").checked,
          split_long_lines: $("side-log-split").checked,
        },
      });
      if (!parsed.ok) throw new Error(parsed.error || "解析失败");
      const rgl = parsed.rgl_text || "";
      if (asNewScript) {
        const sname = await uiPrompt("请输入新剧本名称：", `导入剧本_${new Date().toTimeString().slice(0, 5).replace(":", "")}`, "新建导入剧本");
        if (!sname || !sname.trim()) return;
        await api("/api/project/script/new", { method: "POST", body: { project_path: state.projectPath, script_name: sname.trim(), rgl_text: rgl } });
        await loadProject(state.projectPath, true);
        openTab({ id: `script:${sname.trim()}`, kind: "script", title: `剧本-${sname.trim()}`, key: sname.trim() });
      } else {
        const sname = getCurrentScriptName();
        if (!sname) return toast("当前没有打开的剧本", "err");
        await api("/api/project/script", { method: "POST", body: { project_path: state.projectPath, script_name: sname, rgl_text: rgl } });
        await loadProject(state.projectPath, true);
      }
      const st = parsed.counts || parsed.stats || {};
      $("side-log-summary").textContent = `解析完成 (${parsed.engine || "Rust"} ${parsed.elapsed_ms || 0}ms)：对话 ${st.dialogue_lines ?? st.dialogs ?? 0} 句，骰子动画 ${st.dice_animations || 0} 个，场外注释 ${st.ooc_commented ?? st.ooc_comments ?? 0} 条`;
      toast("跑团记录已解析并写入剧本", "ok");
    } catch (e) {
      toast(`解析失败: ${e.message}`, "err");
    }
  };
  $("btn-side-parse-new").onclick = () => runLogParse(true);
  $("btn-side-parse-replace").onclick = () => runLogParse(false);
}

function getUniqueVoiceId(baseId = "custom_voice") {
  const clean = (baseId || "custom_voice").replace(/[^A-Za-z0-9_-]/g, "_").slice(0, 40) || "custom_voice";
  const used = new Set((state.voices || []).map((v) => v.id || v.voice_id).filter(Boolean));
  if (!used.has(clean)) return clean;
  let i = 2;
  while (used.has(`${clean}_${i}`)) i++;
  return `${clean}_${i}`;
}

function renderVoiceSidebar() {
  const el = $("voice-list");
  el.innerHTML = "";
  for (const v of state.voices) {
    const vid = v.id || v.voice_id || "";
    const div = document.createElement("div");
    div.className = "voice-item";
    div.innerHTML = `
      <div class="voice-meta">
        <div class="voice-name">${esc(v.name || vid)}</div>
        <div class="voice-sub">${esc(vid)} · ${esc(v.default_engine || "qwen3")}</div>
      </div>
      <button class="vsc-btn sm">▶</button>
    `;
    div.querySelector("button").onclick = () => playAudioUrl(`/api/voices/${encodeURIComponent(vid)}/ref`);
    el.appendChild(div);
  }
}

function bindScriptEvents() {
  document.querySelectorAll(".seg-btn[data-script-mode]").forEach((btn) => {
    btn.onclick = () => {
      state.scriptMode = btn.dataset.scriptMode;
      document.querySelectorAll(".seg-btn[data-script-mode]").forEach((b) => b.classList.toggle("active", b === btn));
      $("pane-storyboard").classList.toggle("active", state.scriptMode === "storyboard");
      $("pane-code").classList.toggle("active", state.scriptMode === "code");
      syncTopModeButtons(state.scriptMode);
      if (state.scriptMode === "code" && state.rglEditor) {
        state.rglEditor.renderViewport(true);
      }
    };
  });

  // Right-edge quick editor micro-tools
  if ($("btn-ed-wrap")) {
    $("btn-ed-wrap").onclick = () => {
      if (!state.rglEditor) return;
      const on = state.rglEditor.toggleWrap();
      $("btn-ed-wrap").classList.toggle("active", on);
    };
  }
  if ($("btn-ed-undo")) $("btn-ed-undo").onclick = () => state.rglEditor && state.rglEditor.undo();
  if ($("btn-ed-redo")) $("btn-ed-redo").onclick = () => state.rglEditor && state.rglEditor.redo();
  if ($("btn-ed-find")) $("btn-ed-find").onclick = () => state.rglEditor && state.rglEditor.openFind();
  if ($("btn-ed-ac")) $("btn-ed-ac").onclick = () => state.rglEditor && state.rglEditor.triggerAutocomplete(true);

  // Storyboard filter & search & pager
  document.querySelectorAll(".sb-fpill[data-sb-filter]").forEach((pill) => {
    pill.onclick = () => {
      state.sbFilter = pill.dataset.sbFilter;
      state.sbOffset = 0;
      document.querySelectorAll(".sb-fpill[data-sb-filter]").forEach((p) => p.classList.toggle("active", p === pill));
      const sname = getCurrentScriptName();
      if (sname) renderScriptView(sname);
    };
  });
  let sbSearchTimer = null;
  if ($("sb-search-input")) {
    $("sb-search-input").oninput = (e) => {
      clearTimeout(sbSearchTimer);
      sbSearchTimer = setTimeout(() => {
        state.sbQuery = e.target.value;
        state.sbOffset = 0;
        const sname = getCurrentScriptName();
        if (sname) renderScriptView(sname);
      }, 150);
    };
  }
  if ($("btn-sb-prev")) {
    $("btn-sb-prev").onclick = () => {
      if (state.sbOffset <= 0) return;
      state.sbOffset = Math.max(0, state.sbOffset - state.sbLimit);
      const sname = getCurrentScriptName();
      if (sname) fetchAndRenderStoryboardSlice(sname);
    };
  }
  if ($("btn-sb-next")) {
    $("btn-sb-next").onclick = () => {
      if (state.sbOffset + state.sbLimit >= (state.sbTotalFiltered || 0)) return;
      state.sbOffset += state.sbLimit;
      const sname = getCurrentScriptName();
      if (sname) fetchAndRenderStoryboardSlice(sname);
    };
  }

  $("btn-script-play").onclick = playCurrentScriptPreview;
  if ($("btn-script-add-asterisk")) {
    $("btn-script-add-asterisk").onclick = () => runAsteriskMarks("add", true);
  }
  $("btn-script-save").onclick = saveCurrentScript;
  $("btn-script-synth").onclick = synthesizeCurrentScript;
  $("btn-script-audit").onclick = auditCurrentScript;
  $("sb-check-all").onchange = (e) => {
    const sname = getCurrentScriptName();
    if (!sname || !state.project) return;
    state.selectedLines.clear();
    if (e.target.checked) {
      for (const r of state.project.scripts[sname].rows || []) state.selectedLines.add(r.index);
    }
    renderScriptView(sname);
  };
}

function bindMediaEvents() {
  $("btn-media-save").onclick = saveCurrentMedia;
  $("btn-media-refresh-preview").onclick = () => {
    if (state.mediaSelectedKey && state.project) {
      refreshMediaPreview(state.mediaSelectedKey, state.project.mediadef[state.mediaSelectedKey]);
    }
  };
  $("btn-media-rename").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "media" || !state.mediaSelectedKey) return;
    const newName = await uiPrompt("重命名媒体对象：", state.mediaSelectedKey, "重命名媒体");
    if (!newName || !newName.trim() || newName.trim() === state.mediaSelectedKey) return;
    try {
      await api("/api/project/media/rename", {
        method: "POST",
        body: { project_path: state.projectPath, old_name: state.mediaSelectedKey, new_name: newName.trim() },
      });
      state.mediaSelectedKey = newName.trim();
      await loadProject(state.projectPath, true);
      toast(`已重命名为「${newName.trim()}」`, "ok");
    } catch (e) {
      toast(`重命名失败: ${e.message}`, "err");
    }
  };
  $("btn-media-import-file").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "media") return;
    if (tab.key === "Pos") {
      return toast("位置类对象无需外部文件，请直接点击左下角新增按钮", "info");
    }
    const kindMap = { Text: "font", Bubble: "image", Animation: "image", Background: "image", Audio: "audio" };
    const defaultTypeMap = { Text: "Text", Bubble: "Bubble", Animation: "Animation", Background: "Background", Audio: "Audio" };
    await actionImportFiles(kindMap[tab.key] || "media", defaultTypeMap[tab.key] || null);
  };
  $("btn-media-delete").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "media" || !state.mediaSelectedKey) return;
    if (!(await uiConfirm(`确定删除媒体「${state.mediaSelectedKey}」？`, "确认删除", true))) return;
    try {
      await api("/api/project/media/delete", {
        method: "POST",
        body: { project_path: state.projectPath, media_name: state.mediaSelectedKey },
      });
      state.mediaSelectedKey = null;
      await loadProject(state.projectPath, true);
      toast("已删除媒体", "ok");
    } catch (e) {
      toast(`删除失败: ${e.message}`, "err");
    }
  };
}

function bindCharEvents() {
  $("btn-char-refresh-preview").onclick = () => {
    const tab = getActiveTab();
    if (tab && tab.kind === "char" && state.charSelectedSub) {
      refreshCharPreview(`${tab.key}.${state.charSelectedSub}`);
    }
  };
  $("btn-char-add-sub").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "char") return;
    const sub = await uiPrompt("请输入新差分名称（如：惊恐 / 开心 / 严肃）：", "", "新增角色差分");
    if (!sub || !sub.trim()) return;
    const defSec = state.project.chartab[`${tab.key}.default`] || {};
    try {
      await api("/api/project/character", {
        method: "POST",
        body: {
          project_path: state.projectPath,
          name: tab.key,
          subtype: sub.trim(),
          animation: defSec.Animation || "NA",
          bubble: defSec.Bubble || "NA",
          voice_raw: defSec.Voice || "NA",
          speech_rate: defSec.SpeechRate || 0,
        },
      });
      state.charSelectedSub = sub.trim();
      await loadProject(state.projectPath, true);
      toast(`已新增差分「${tab.key}.${sub.trim()}」`, "ok");
    } catch (e) {
      toast(`新增差分失败: ${e.message}`, "err");
    }
  };
  $("btn-char-del-sub").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "char" || !state.charSelectedSub) return;
    if (state.charSelectedSub === "default") return toast("不能删除 default 默认差分", "err");
    if (!(await uiConfirm(`确定删除差分「${tab.key}.${state.charSelectedSub}」？`, "确认删除差分", true))) return;
    await api("/api/project/character/delete", {
      method: "POST",
      body: { project_path: state.projectPath, name: tab.key, subtype: state.charSelectedSub },
    });
    state.charSelectedSub = "default";
    await loadProject(state.projectPath, true);
    toast("已删除差分", "ok");
  };
  $("btn-char-rename-all").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "char") return;
    const newName = await uiPrompt("重命名角色：", tab.key, "重命名角色");
    if (!newName || !newName.trim() || newName.trim() === tab.key) return;
    await api("/api/project/character/rename", {
      method: "POST",
      body: { project_path: state.projectPath, old_name: tab.key, new_name: newName.trim() },
    });
    closeTab(tab.id);
    await loadProject(state.projectPath, true);
    openTab({ id: `char:${newName.trim()}`, kind: "char", title: `角色-${newName.trim()}`, key: newName.trim() });
    toast(`角色已重命名为「${newName.trim()}」`, "ok");
  };
  $("btn-char-delete-all").onclick = async () => {
    const tab = getActiveTab();
    if (!tab || tab.kind !== "char") return;
    if (!(await uiConfirm(`确定删除整个角色「${tab.key}」及其所有差分？`, "确认删除角色", true))) return;
    await api("/api/project/character/delete", {
      method: "POST",
      body: { project_path: state.projectPath, name: tab.key },
    });
    closeTab(tab.id);
    await loadProject(state.projectPath, true);
    toast(`已删除角色「${tab.key}」`, "ok");
  };
}

function bindSettingsEvents() {
  document.querySelectorAll(".snav-item").forEach((btn) => {
    btn.onclick = () => {
      state.settingsCat = btn.dataset.scat;
      renderSettingsView();
    };
  });
  $("btn-settings-save").onclick = saveCurrentSettings;
}

// =========================================================================
// View 5: Built-in Operation Manual & RGL Command Reference
// =========================================================================

function openManualTab(mode = "commands") {
  state.manualMode = mode;
  openTab({ id: "manual:all", kind: "manual", title: "操作手册与 RGL 指令集", key: "all" });
}

function copyTextToClipboard(text, okMsg = "已复制到剪贴板") {
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).then(() => toast(okMsg, "ok")).catch(() => {
      fallbackCopy(text, okMsg);
    });
  } else {
    fallbackCopy(text, okMsg);
  }
}

function fallbackCopy(text, okMsg) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try {
    document.execCommand("copy");
    toast(okMsg, "ok");
  } catch (e) {
    toast("复制失败", "err");
  }
  ta.remove();
}

function insertSnippetIntoScript(snippet) {
  // Find active or most recently opened script tab
  let scriptTab = getActiveTab();
  if (!scriptTab || scriptTab.kind !== "script") {
    scriptTab = [...state.tabs].reverse().find((t) => t.kind === "script") || null;
  }
  if (!scriptTab && state.project && state.project.scripts) {
    const names = Object.keys(state.project.scripts);
    if (names.length) {
      openTab({ id: `script:${names[0]}`, kind: "script", title: `剧本-${names[0]}`, key: names[0] });
      scriptTab = getActiveTab();
    }
  }
  if (!scriptTab) {
    copyTextToClipboard(snippet, "当前未打开剧本，已自动复制指令片段");
    return;
  }
  state.activeTabId = scriptTab.id;
  state.scriptMode = "code";
  renderTabs();
  renderActiveView();

  if (!state.rglEditor) return;
  state.rglEditor.insertAtCursor(snippet + "\n");
  toast(`已插入到剧本「${scriptTab.key}」（按 Ctrl+S 保存）`, "ok");
}

function filterManualCommands(query, cat = "all") {
  const cmds = (state.manual && state.manual.commands) || [];
  const q = (query || "").trim().toLowerCase();
  return cmds.filter((c) => {
    if (cat !== "all" && c.category !== cat) return false;
    if (!q) return true;
    const hay = [
      c.name,
      c.syntax,
      c.summary,
      c.description,
      c.example,
      ...(c.params || []).map((p) => `${p.name} ${p.desc}`),
    ].join(" ").toLowerCase();
    return hay.includes(q);
  });
}

function renderManualSidebar() {
  const listEl = $("side-cmd-list");
  if (!listEl || !state.manual) return;
  const q = ($("side-manual-search") && $("side-manual-search").value) || "";
  const cmds = filterManualCommands(q, "all");
  listEl.innerHTML = "";
  if (!cmds.length) {
    listEl.innerHTML = `<div class="muted small" style="padding:10px 4px">没有匹配的 RGL 指令</div>`;
    return;
  }
  for (const c of cmds) {
    const div = document.createElement("div");
    div.className = "side-cmd-item";
    div.innerHTML = `
      <div class="side-cmd-top">
        <span class="side-cmd-name">${esc(c.name)}</span>
      </div>
      <div class="side-cmd-syn">${esc(c.syntax)}</div>
      <div class="side-cmd-ex">例: ${esc(c.example.split("\n")[0])}</div>
      <div class="side-cmd-btns">
        <button class="vsc-btn sm btn-sc-insert">插入剧本</button>
        <button class="vsc-btn sm btn-sc-copy">复制示例</button>
        <button class="vsc-btn sm btn-sc-detail">详情</button>
      </div>
    `;
    div.querySelector(".btn-sc-insert").onclick = () => insertSnippetIntoScript(c.insert_snippet || c.example);
    div.querySelector(".btn-sc-copy").onclick = () => copyTextToClipboard(c.example, `已复制「${c.name}」示例`);
    div.querySelector(".btn-sc-detail").onclick = () => {
      state.manualQuery = c.name;
      state.manualCat = "all";
      openManualTab("commands");
      if ($("manual-search")) $("manual-search").value = c.name;
    };
    listEl.appendChild(div);
  }
}

function renderManualView() {
  if (!state.manual) return;
  document.querySelectorAll("[data-manual-mode]").forEach((b) => {
    b.classList.toggle("active", b.dataset.manualMode === state.manualMode);
  });
  if ($("manual-official-link") && state.manual.official_url) {
    $("manual-official-link").href = state.manual.official_url;
  }
  if ($("manual-search") && $("manual-search").value !== state.manualQuery) {
    $("manual-search").value = state.manualQuery;
  }

  const catsBar = $("manual-cats");
  const body = $("manual-body");
  body.innerHTML = "";

  if (state.manualMode === "guides") {
    catsBar.style.display = "none";
    const guides = state.manual.guides || [];
    const q = (state.manualQuery || "").trim().toLowerCase();
    const matched = guides.filter((g) => {
      if (!q) return true;
      const hay = [
        g.title, g.tag, g.summary, g.tip || "",
        ...(g.sections || []).flatMap((s) => [s.heading, ...(s.bullets || [])]),
      ].join(" ").toLowerCase();
      return hay.includes(q);
    });
    $("manual-count-label").textContent = `${matched.length} 篇指南`;
    if (!matched.length) {
      body.innerHTML = `<div class="canvas-placeholder">没有匹配的操作指南，请清空搜索关键词重试。</div>`;
      return;
    }

    const fmtBold = (txt) => esc(txt).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    const layout = document.createElement("div");
    layout.className = "guide-layout";

    const toc = document.createElement("nav");
    toc.className = "guide-toc";
    toc.innerHTML = `<div class="guide-toc-hdr">章节目录 (${matched.length})</div>`;

    const articles = document.createElement("div");
    articles.className = "guide-articles";

    matched.forEach((g, idx) => {
      const tocBtn = document.createElement("button");
      tocBtn.className = `guide-toc-item ${idx === 0 ? "active" : ""}`;
      tocBtn.textContent = g.title;
      tocBtn.onclick = () => {
        toc.querySelectorAll(".guide-toc-item").forEach((x) => x.classList.remove("active"));
        tocBtn.classList.add("active");
        const target = articles.querySelector(`[data-guide-id="${g.id}"]`);
        if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
      };
      toc.appendChild(tocBtn);

      const card = document.createElement("div");
      card.className = "guide-card";
      card.dataset.guideId = g.id;
      const secsHtml = (g.sections || []).map((s) => `
        <div class="guide-sec">
          <h4>${esc(s.heading)}</h4>
          <ul>${(s.bullets || []).map((b) => `<li>${fmtBold(b)}</li>`).join("")}</ul>
        </div>
      `).join("");
      const tipHtml = g.tip ? `<div class="guide-tip"><strong>提示：</strong>${fmtBold(g.tip)}</div>` : "";
      card.innerHTML = `
        <h3><span>${esc(g.title)}</span><span class="cmd-cat-badge">${esc(g.tag || "")}</span></h3>
        <div class="cmd-summary">${fmtBold(g.summary)}</div>
        ${secsHtml}
        ${tipHtml}
      `;
      articles.appendChild(card);
    });

    layout.appendChild(toc);
    layout.appendChild(articles);
    body.appendChild(layout);
    return;
  }

  // Commands Reference mode
  catsBar.style.display = "flex";
  catsBar.innerHTML = "";
  const catLabelMap = {};
  for (const cat of state.manual.categories || []) {
    catLabelMap[cat.id] = cat.label;
    const pill = document.createElement("button");
    pill.className = `manual-cat-pill ${cat.id === state.manualCat ? "active" : ""}`;
    pill.textContent = cat.label;
    pill.onclick = () => {
      state.manualCat = cat.id;
      renderManualView();
    };
    catsBar.appendChild(pill);
  }

  const cmds = filterManualCommands(state.manualQuery, state.manualCat);
  $("manual-count-label").textContent = `${cmds.length} 条指令`;
  if (!cmds.length) {
    body.innerHTML = `<div class="canvas-placeholder">没有匹配的 RGL 指令，请切换分类或清空搜索词。</div>`;
    return;
  }

  for (const c of cmds) {
    const card = document.createElement("div");
    card.className = "cmd-card";
    const paramsHtml = (c.params && c.params.length)
      ? `<table class="cmd-params">${c.params.map((p) => `<tr><td>${esc(p.name)}</td><td>${esc(p.desc)}</td></tr>`).join("")}</table>`
      : "";
    card.innerHTML = `
      <div class="cmd-card-hdr">
        <div class="cmd-card-title">
          <span>${esc(c.name)}</span>
          <span class="cmd-cat-badge">${esc(catLabelMap[c.category] || c.category)}</span>
        </div>
        <div class="cmd-card-actions">
          <button class="vsc-btn sm btn-cmd-copy">复制示例</button>
          <button class="vsc-btn sm primary btn-cmd-insert">插入当前剧本</button>
        </div>
      </div>
      <div class="cmd-summary">${esc(c.summary)}</div>
      <div class="cmd-code-lbl">语法格式</div>
      <div class="cmd-code-block">${esc(c.syntax)}</div>
      <div class="cmd-desc">${esc(c.description)}</div>
      ${paramsHtml}
      <div class="cmd-code-lbl">使用示例</div>
      <div class="cmd-code-block example">${esc(c.example)}</div>
    `;
    card.querySelector(".btn-cmd-copy").onclick = () => copyTextToClipboard(c.example, `已复制「${c.name}」示例`);
    card.querySelector(".btn-cmd-insert").onclick = () => insertSnippetIntoScript(c.insert_snippet || c.example);
    body.appendChild(card);
  }
}

function bindManualEvents() {
  document.querySelectorAll("[data-manual-mode]").forEach((btn) => {
    btn.onclick = () => {
      state.manualMode = btn.dataset.manualMode;
      renderManualView();
    };
  });
  if ($("manual-search")) {
    $("manual-search").oninput = (e) => {
      state.manualQuery = e.target.value;
      renderManualView();
    };
  }
  if ($("side-manual-search")) {
    $("side-manual-search").oninput = () => renderManualSidebar();
  }
  if ($("btn-side-open-manual")) {
    $("btn-side-open-manual").onclick = () => openManualTab("commands");
  }
}

function bindVoiceDesignModal() {
  document.querySelectorAll(".modal-close").forEach((b) => {
    b.onclick = () => b.closest(".modal-backdrop").classList.add("hidden");
  });

  // Switch tabs inside Voice Studio modal
  document.querySelectorAll("[data-vd-tab]").forEach((btn) => {
    btn.onclick = () => {
      const target = btn.dataset.vdTab;
      document.querySelectorAll("[data-vd-tab]").forEach((x) => x.classList.toggle("active", x === btn));
      $("vd-pane-design").classList.toggle("hidden", target !== "design");
      $("vd-pane-import").classList.toggle("hidden", target !== "import");
    };
  });

  const VD_PRESETS = {
    kp_mystery: ["female", "青年", "温润柔和", "偏慢沉稳", "悬疑低语", "KP, 悬疑, 女声", "kp_mystery", "悬疑女KP"],
    detective_rough: ["male", "中年", "沙哑粗犷", "适中自然", "严肃冷峻", "侦探, 大叔, 男声", "detective_rough", "硬汉大叔侦探"],
    investigator_genki: ["female", "少年少女", "清亮通透", "偏快活泼", "热情开朗", "调查员, 元气, 少女", "investigator_genki", "元气调查员"],
    scholar_calm: ["male", "青年", "冷静干练", "适中自然", "严肃冷峻", "调查员, 理性, 青年", "scholar_calm", "冷静学霸"],
    villain_gentleman: ["male", "中年", "低沉磁性", "偏慢沉稳", "戏谑吐槽", "反派, 绅士, 压迫感", "villain_gentleman", "优雅反派绅士"],
    child_eerie: ["neutral", "儿童", "诡秘阴郁", "偏慢沉稳", "悬疑低语", "NPC, 恐怖, 孩童", "child_eerie", "阴森孩童"],
    dice_ai: ["female", "青年", "机械电子感", "适中自然", "平静自然", "骰娘, 系统, AI", "dice_ai", "机械AI骰娘"],
  };

  const rebuildVdDesc = () => {
    const gMap = { female: "女性", male: "男性", neutral: "中性" };
    const gTxt = gMap[$("vd-gender").value] || "中性";
    const age = $("vd-age").value;
    const timbre = $("vd-timbre").value;
    const pace = $("vd-pace").value;
    const mood = $("vd-mood").value;
    $("vd-desc").value = `${age}${gTxt}声音，音色${timbre}，语速${pace}，带着${mood}的语气底色，吐字清晰自然。`;
  };

  if (!$("vd-desc").value.trim()) rebuildVdDesc();

  $("vd-preset").onchange = () => {
    const p = VD_PRESETS[$("vd-preset").value];
    if (!p) return;
    const [gender, age, timbre, pace, mood, tags, defId, defName] = p;
    $("vd-gender").value = gender;
    $("vd-age").value = age;
    $("vd-timbre").value = timbre;
    $("vd-pace").value = pace;
    $("vd-mood").value = mood;
    $("vd-tags").value = tags;
    const nextId = getUniqueVoiceId(defId);
    $("vd-id").value = nextId;
    $("vd-name").value = nextId === defId ? defName : `${defName}_${nextId.split("_").pop()}`;
    rebuildVdDesc();
  };

  for (const id of ["vd-gender", "vd-age", "vd-timbre", "vd-pace", "vd-mood"]) {
    $(id).onchange = rebuildVdDesc;
  }
  $("btn-vd-rebuild").onclick = rebuildVdDesc;
  $("btn-vd-rand").onclick = () => { $("vd-seed").value = Math.floor(Math.random() * 999999); };

  const syncSlider = (inputId, labelId) => {
    const el = $(inputId);
    const lbl = $(labelId);
    const upd = () => { lbl.textContent = Number(el.value).toFixed(2); };
    el.oninput = upd;
    upd();
  };
  syncSlider("vd-temp", "vd-temp-val");
  syncSlider("vd-topp", "vd-topp-val");
  syncSlider("vd-rep", "vd-rep-val");

  const runDesign = async (saveToLib) => {
    const vid = $("vd-id").value.trim() || "preview_voice";
    if (saveToLib && !/^[A-Za-z0-9_-]{2,48}$/.test(vid)) {
      return toast("音色 ID 只能包含英文字母、数字、下划线或连字符（2~48位）", "err");
    }
    const tags = $("vd-tags").value.split(/[,，、\s]+/).map((s) => s.trim()).filter(Boolean);
    const payload = {
      voice_id: vid,
      name: $("vd-name").value.trim() || vid,
      description: $("vd-desc").value.trim(),
      sample_text: $("vd-text").value.trim(),
      language: $("vd-lang").value || "Chinese",
      default_engine: $("vd-engine").value || "qwen3",
      gender: $("vd-gender").value || "neutral",
      tags: tags.length ? tags : ["designed"],
      seed: parseInt($("vd-seed").value, 10) || 42,
      temperature: parseFloat($("vd-temp").value) || 0.9,
      top_p: parseFloat($("vd-topp").value) || 1.0,
      repetition_penalty: parseFloat($("vd-rep").value) || 1.05,
      save_to_library: saveToLib,
    };
    if (!payload.description || !payload.sample_text) return toast("请填写声音描述和参考台词", "err");
    $("vd-status-line").textContent = saveToLib
      ? "正在生成参考样本并保存到音色库（首次加载 VoiceDesign 约需 10-20 秒）..."
      : "正在试听抽卡，请稍候...";
    toast(saveToLib ? "正在生成并保存到音色库..." : "正在试听抽卡...");
    try {
      const res = await fetch("/api/voices/design", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) throw new Error(await res.text());
      if (saveToLib) {
        const j = await res.json();
        const savedId = j.voice_id || (j.voice && j.voice.id) || vid;
        $("vd-status-line").textContent = `已保存新音色「${payload.name}」(${savedId})，默认引擎: ${payload.default_engine}`;
        toast(`已保存新音色: ${savedId}`, "ok");
        const vres = await api("/api/voices");
        state.voices = vres.voices || [];
        renderVoiceSidebar();
        // Refresh character editor voice dropdown if a character tab is active
        const activeTab = getActiveTab();
        if (activeTab && activeTab.kind === "char" && state.charSelectedSub) {
          const fullKey = `${activeTab.key}.${state.charSelectedSub}`;
          const curSec = state.project && state.project.chartab && state.project.chartab[fullKey];
          if (curSec) renderCharForm(activeTab.key, state.charSelectedSub, curSec);
        }
        $("vd-id").value = getUniqueVoiceId($("vd-preset").value === "custom" ? "custom_voice" : $("vd-preset").value);
        checkTtsStatus();
      } else {
        const blob = await res.blob();
        $("vd-audio").src = URL.createObjectURL(blob);
        $("vd-audio-box").classList.remove("hidden");
        $("vd-audio").play();
        $("vd-status-line").textContent = "试听抽卡完成！不满意可点「随机」换种子或调整维度参数后再试。";
      }
    } catch (e) {
      $("vd-status-line").textContent = `失败: ${e.message}`;
      toast(`捏音色失败: ${e.message}`, "err", 5000);
    }
  };
  $("btn-vd-preview").onclick = () => runDesign(false);
  $("btn-vd-save").onclick = () => runDesign(true);

  // Tab 2: Import local .wav / audio
  $("btn-vi-pick").onclick = async () => {
    const files = await pickLocalFiles("audio", false);
    if (!files || !files.length) return;
    $("vi-path").value = files[0];
    if (!$("vi-id").value.trim()) {
      const base = files[0].split(/[\\/]/).pop().replace(/\.[^.]+$/, "");
      const safeId = base.replace(/[^A-Za-z0-9_-]/g, "_").replace(/^_+|_+$/g, "");
      if (safeId.length >= 2) $("vi-id").value = safeId.slice(0, 40);
      if (!$("vi-name").value.trim()) $("vi-name").value = base;
    }
  };
  $("btn-vi-save").onclick = async () => {
    const wavPath = $("vi-path").value.trim();
    const vid = $("vi-id").value.trim();
    if (!wavPath) return toast("请选择本地参考音频文件", "err");
    if (!/^[A-Za-z0-9_-]{2,48}$/.test(vid)) {
      return toast("音色 ID 只能包含英文字母、数字、下划线或连字符（2~48位）", "err");
    }
    const tags = $("vi-tags").value.split(/[,，、\s]+/).map((s) => s.trim()).filter(Boolean);
    try {
      const res = await api("/api/voices/import", {
        method: "POST",
        body: {
          voice_id: vid,
          name: $("vi-name").value.trim() || vid,
          wav_path: wavPath,
          default_engine: $("vi-engine").value || "qwen3",
          gender: $("vi-gender").value || "neutral",
          tags: tags.length ? tags : ["imported"],
          description: $("vi-desc").value.trim(),
          ref_text: $("vi-reftext").value.trim(),
        },
      });
      toast(`已导入本地音色: ${res.voice_id}`, "ok");
      const vres = await api("/api/voices");
      state.voices = vres.voices || [];
      renderVoiceSidebar();
    } catch (e) {
      toast(`导入音色失败: ${e.message}`, "err", 5000);
    }
  };
}

function bindNewProjectModal() {
  $("btn-np-browse").onclick = async () => {
    if (hasNativeDialog()) {
      const name = ($("np-name").value.trim() || "new_project") + ".rgpj";
      const p = await window.pywebview.api.save_project_as(name, state.projectPath || null);
      if (p) $("np-path").value = p;
    } else {
      toast("请在输入框中直接填写保存路径", "info");
    }
  };
  $("btn-np-create").onclick = async () => {
    const p = $("np-path").value.trim();
    if (!p) return toast("请选择或输入工程保存路径", "err");
    try {
      const res = await api("/api/project/new", {
        method: "POST",
        body: {
          project_path: p,
          name: $("np-name").value.trim() || "新跑团工程",
          width: parseInt($("np-width").value, 10) || 1920,
          height: parseInt($("np-height").value, 10) || 1080,
          frame_rate: parseInt($("np-fps").value, 10) || 30,
          use_template: $("np-template").checked,
        },
      });
      $("modal-new-project").classList.add("hidden");
      await loadProject(res.project_path);
      await refreshProjectList();
      toast(`已创建工程「${res.name}」`, "ok");
    } catch (e) {
      toast(`创建工程失败: ${e.message}`, "err");
    }
  };
}

function openExportBundleModal() {
  if (!state.projectPath) return toast("请先打开一个工程", "err");
  const projName = ((state.project && state.project.config && state.project.config.Name) || "project")
    .replace(/[\\/:*?"<>|]/g, "_");
  $("eb-format").value = "zip";
  $("eb-path-lbl").textContent = "保存路径 (.zip)";
  $("eb-path").placeholder = `例如 F:\\Exports\\${projName}_完整工程.zip`;
  $("eb-path").value = "";
  $("eb-status").textContent = "";
  $("modal-export-bundle").classList.remove("hidden");
}

function bindExportBundleModal() {
  const fmtSel = $("eb-format");
  const pathInp = $("eb-path");
  const pathLbl = $("eb-path-lbl");
  const statusEl = $("eb-status");
  if (!fmtSel) return;

  fmtSel.onchange = () => {
    const isZip = fmtSel.value === "zip";
    pathLbl.textContent = isZip ? "保存路径 (.zip)" : "导出到目标文件夹";
    pathInp.placeholder = isZip ? "选择完整工程 .zip 保存路径..." : "选择导出文件夹位置...";
    pathInp.value = "";
    statusEl.textContent = "";
  };

  $("btn-eb-browse").onclick = async () => {
    if (!state.projectPath) return;
    const isZip = fmtSel.value === "zip";
    const projName = ((state.project && state.project.config && state.project.config.Name) || "project")
      .replace(/[\\/:*?"<>|]/g, "_");
    if (hasNativeDialog()) {
      const picked = isZip
        ? await window.pywebview.api.save_zip_as(`${projName}_完整工程.zip`, state.projectPath)
        : await window.pywebview.api.pick_folder(state.projectPath);
      if (picked) pathInp.value = picked;
    } else {
      toast("请在输入框中直接填写目标路径", "info");
    }
  };

  $("btn-eb-confirm").onclick = async () => {
    if (!state.projectPath) return toast("请先打开一个工程", "err");
    const targetPath = pathInp.value.trim();
    if (!targetPath) return toast("请先选择或填写导出路径", "err");

    // Flush unsaved RGL script edits before bundling
    const activeTab = getActiveTab();
    if (activeTab && activeTab.kind === "script" && state.rglEditor && state.project && state.project.scripts) {
      const savedText = (state.project.scripts[activeTab.key] || {}).rgl_text || "";
      if (state.rglEditor.getValue() !== savedText) {
        await saveCurrentScript();
      }
    }

    const btn = $("btn-eb-confirm");
    const prevTxt = btn.textContent;
    btn.disabled = true;
    btn.textContent = "打包中...";
    statusEl.textContent = "正在扫描引用素材、复制文件并重链接工程路径...";
    switchBottomTab("console", true);
    try {
      const res = await api("/api/project/export_bundle", {
        method: "POST",
        body: {
          project_path: state.projectPath,
          target_path: targetPath,
          export_format: fmtSel.value,
          include_builtin_assets: $("eb-include-builtin").checked,
          include_text_scripts: $("eb-include-text").checked,
        },
      });
      await pollConsoleLogs();
      const sizeTxt = _fmtBytes(res.total_bytes || 0);
      const miss = Number(res.missing_count || 0);
      statusEl.textContent = miss
        ? `导出完成：已复制 ${res.copied_count} 个素材 (${sizeTxt})，有 ${miss} 个缺失素材未打包（详情见输出日志）。`
        : `导出成功：已复制全部 ${res.copied_count} 个素材 (${sizeTxt}) → ${res.output_path}`;
      toast(
        miss
          ? `完整工程已导出（${res.copied_count} 素材，${miss} 缺失）`
          : `完整工程导出成功（${res.copied_count} 个素材，${sizeTxt}）`,
        miss ? "info" : "ok",
        6000
      );
      if (!miss) {
        $("modal-export-bundle").classList.add("hidden");
      }
    } catch (e) {
      await pollConsoleLogs();
      statusEl.textContent = `导出失败: ${e.message}`;
      toast(`导出失败: ${e.message}`, "err", 6000);
    } finally {
      btn.disabled = false;
      btn.textContent = prevTxt;
    }
  };
}

function bindTemplatesModal() {
  $("btn-tpl-import-confirm").onclick = async () => {
    if (!state.projectPath) return toast("请先打开一个工程", "err");
    if (!state.selectedTemplateId) return toast("请先在左侧选择一个模板", "err");
    toast("正在复制模板素材并重链接路径...");
    try {
      const res = await api("/api/project/import_template", {
        method: "POST",
        body: {
          project_path: state.projectPath,
          template_id: state.selectedTemplateId,
          import_mode: state.preferences["Edit.import_mode"] || "add",
        },
      });
      $("modal-templates").classList.add("hidden");
      await loadProject(state.projectPath, true);
      toast(res.message || "模板导入成功", "ok", 5000);
    } catch (e) {
      toast(`模板导入失败: ${e.message}`, "err", 5000);
    }
  };
}

async function openTemplatesModal() {
  if (!state.projectPath) return toast("请先打开或新建一个工程再导入模板", "err");
  $("modal-templates").classList.remove("hidden");
  $("tpl-list").innerHTML = `<div class="canvas-placeholder">正在扫描本地模板库...</div>`;
  try {
    const res = await api("/api/templates");
    state.templates = res.templates || [];
    if (!state.templates.length) {
      $("tpl-list").innerHTML = `<div class="canvas-placeholder">未找到本地模板（请将 .rgint 模板放入 templates/ 目录）</div>`;
      return;
    }
    state.selectedTemplateId = state.templates[0].id;
    renderTemplatesModal();
  } catch (e) {
    $("tpl-list").innerHTML = `<div class="canvas-placeholder">加载失败: ${esc(e.message)}</div>`;
  }
}

function renderTemplatesModal() {
  const listEl = $("tpl-list");
  listEl.innerHTML = "";
  for (const t of state.templates) {
    const div = document.createElement("div");
    div.className = `tpl-item ${t.id === state.selectedTemplateId ? "active" : ""}`;
    div.innerHTML = `
      <div class="tpl-item-name">${esc(t.name)}</div>
      <div class="tpl-item-sub">${t.source === "builtin" ? "内置" : "预设"} · ${t.media_count} 个媒体</div>
    `;
    div.onclick = () => {
      state.selectedTemplateId = t.id;
      renderTemplatesModal();
    };
    listEl.appendChild(div);
  }
  const cur = state.templates.find((x) => x.id === state.selectedTemplateId);
  const det = $("tpl-detail");
  if (!cur) {
    det.innerHTML = `<div class="canvas-placeholder">请选择一个模板</div>`;
    return;
  }
  const tagsHtml = Object.entries(cur.type_counts || {})
    .map(([k, v]) => `<span class="tpl-tag">${esc(k)}: ${v}</span>`)
    .join("");
  det.innerHTML = `
    ${cur.cover_url ? `<img class="tpl-cover" src="${cur.cover_url}" alt="${esc(cur.name)}" />` : ""}
    <div class="tpl-meta-grid">
      <div class="tpl-meta-k">模板名</div><div><strong>${esc(cur.name)}</strong></div>
      <div class="tpl-meta-k">简介</div><div>${esc(cur.describe || "无")}</div>
      <div class="tpl-meta-k">作者</div><div>${esc(cur.author || "未知")}</div>
      <div class="tpl-meta-k">授权</div><div>${esc(cur.licence || "无")}</div>
    </div>
    <div class="tpl-tags">${tagsHtml}</div>
  `;
}

// =========================================================================
// TTS Status Bar, Model Manager Wizard & AI Copilot
// =========================================================================

let _mmPollTimer = null;
let _ttsBootPollCount = 0;

async function checkTtsStatus() {
  try {
    const res = await api("/api/tts/status");
    const online = !!(res && (res.online || res.server_online));
    const m = res.managed || {};
    $("tts-dot").className = `sb-dot ${online ? "online" : "offline"}`;
    if (online) {
      const eng = res.loaded_engine || (m.state === "loading_model" ? "载入模型中..." : "就绪 (按需动态加载)");
      const vram = (res.vram_allocated_gb !== null && res.vram_allocated_gb !== undefined) ? ` ${res.vram_allocated_gb}GB` : "";
      const readyList = (res.installed_engines || []).join(" / ") || "无可用推理包";
      $("tts-status-text").textContent = `TTS: ${eng}${vram}`;
      $("status-tts-btn").title = `本地 TTS 服务在线 | 可用引擎: ${readyList} | 点击打开模型管理`;
      if (m.state === "loading_model" && _ttsBootPollCount < 40) {
        _ttsBootPollCount++;
        setTimeout(checkTtsStatus, 1500);
      }
    } else if (m.state === "starting" && _ttsBootPollCount < 25) {
      _ttsBootPollCount++;
      $("tts-status-text").textContent = "TTS: 启动中...";
      setTimeout(checkTtsStatus, 1200);
    } else if (m.state === "missing_venv") {
      $("tts-status-text").textContent = "TTS: 缺运行环境";
      $("status-tts-btn").title = m.last_error || "请运行 setup_env.bat 安装 .venv_tts";
    } else {
      $("tts-status-text").textContent = "TTS: 离线 (点击管理)";
    }
  } catch (_) {
    $("tts-dot").className = "sb-dot offline";
    $("tts-status-text").textContent = "TTS: 离线";
  }
}

$("status-tts-btn").onclick = () => {
  checkTtsStatus();
  openModelManagerModal(false);
};
async function loadTtsModelIntoVram(engine = null, triggerBtn = null) {
  const prevTxt = triggerBtn ? triggerBtn.textContent : "";
  if (triggerBtn) {
    triggerBtn.disabled = true;
    triggerBtn.textContent = "载入中...";
  }
  $("tts-status-text").textContent = "TTS: 正在载入模型...";
  toast(`正在载入本地 TTS 模型${engine ? ` (${engine})` : ""} 到显存，请稍候...`, "info", 4500);
  try {
    const res = await api("/api/tts/warmup", {
      method: "POST",
      body: engine ? { engine } : {},
    });
    toast(`已载入本地 TTS 引擎: ${res.active_engine || engine || "就绪"}`, "ok", 3500);
    await checkTtsStatus();
    if (!$("modal-model-manager").classList.contains("hidden")) {
      await refreshModelManagerStatus();
    }
  } catch (e) {
    toast(`载入模型失败: ${e.message}`, "err", 6000);
    await checkTtsStatus();
  } finally {
    if (triggerBtn) {
      triggerBtn.disabled = false;
      triggerBtn.textContent = prevTxt;
    }
  }
}

$("btn-load-vram").onclick = () => loadTtsModelIntoVram(null, $("btn-load-vram"));
$("btn-unload-vram").onclick = async () => {
  try {
    await api("/api/tts/unload", { method: "POST" });
    toast("已卸载本地 TTS 模型显存", "ok");
    await checkTtsStatus();
    if (!$("modal-model-manager").classList.contains("hidden")) {
      await refreshModelManagerStatus();
    }
  } catch (e) {
    toast(`卸载失败: ${e.message}`, "err");
  }
};

function _fmtBytes(bytes) {
  const b = Number(bytes) || 0;
  if (b < 1024) return `${b} B`;
  if (b < 1024 * 1024) return `${(b / 1024).toFixed(1)} KB`;
  if (b < 1024 * 1024 * 1024) return `${(b / (1024 * 1024)).toFixed(1)} MB`;
  return `${(b / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

function renderModelManagerState(data) {
  if (!data) return;
  const models = data.models || [];
  const dl = data.download || {};
  const managed = data.tts_managed || {};
  const activeEng = (data.active_engine || "").toLowerCase();
  const modelToEngine = {
    qwen3_base: "qwen3",
    qwen3_design: "qwen3_design",
    indextts2: "indextts2",
  };

  $("mm-models-dir").value = data.models_dir || "";

  const warnBox = $("mm-venv-warn");
  const hasMissingRuntime = models.some((m) => m.status === "missing_runtime");
  if (managed.tts_python_found === false) {
    warnBox.classList.remove("hidden");
    warnBox.textContent = "提示：未检测到 `.venv_tts` 语音合成虚拟环境。你可以先在此下载模型权重，之后运行根目录 `setup_env.bat` 补齐推理环境即可使用本地 TTS。";
  } else if (hasMissingRuntime) {
    warnBox.classList.remove("hidden");
    warnBox.textContent = "警告：检测到部分模型权重已下载，但 `.venv_tts` 缺少对应的 Python 推理依赖（例如 `indextts` / `whisper` / `wetext`），请重新运行根目录 `setup_env.bat` 补全依赖！";
  } else {
    warnBox.classList.add("hidden");
  }

  // Only rebuild checklist if not currently actively downloading (keeps user checkboxes intact)
  const listEl = $("mm-list");
  if (!dl.active || !listEl.children.length) {
    const prevChecked = new Set(
      Array.from(listEl.querySelectorAll("input[type='checkbox']:checked")).map((c) => c.dataset.modelId)
    );
    listEl.innerHTML = "";
    for (const m of models) {
      const status = m.status || (m.installed ? "ready" : "missing_weights");
      const checked = prevChecked.size
        ? prevChecked.has(m.id)
        : (status === "missing_weights" && !!m.default_selected);
      const badgeCls = status === "ready" ? "ok" : "miss";
      const badgeTxt = status === "ready"
        ? "已就绪"
        : (status === "missing_runtime" ? "缺推理依赖（请重新运行 setup_env.bat）" : "未下载");
      const cardEng = modelToEngine[m.id] || "";
      const isLoadedInVram = Boolean(cardEng && activeEng === cardEng);
      const actionBtnHtml = status === "ready" && cardEng
        ? (isLoadedInVram
            ? `<button type="button" class="vsc-btn sm mm-act-unload" data-engine="${esc(cardEng)}">✓ 已载入显存 (卸载)</button>`
            : `<button type="button" class="vsc-btn sm primary mm-act-load" data-engine="${esc(cardEng)}">载入到显存</button>`)
        : "";
      const card = document.createElement("div");
      card.className = `mm-card ${status === "ready" ? "installed" : ""}`;
      card.innerHTML = `
        <input type="checkbox" data-model-id="${esc(m.id)}" ${checked ? "checked" : ""} ${dl.active ? "disabled" : ""} />
        <div class="mm-card-body">
          <div class="mm-card-top">
            <span class="mm-card-name">${esc(m.name)}</span>
            <div class="mm-card-meta">
              <span>${esc(m.size_hint || "")}</span>
              <span class="mm-badge ${badgeCls}">${badgeTxt}</span>
              ${actionBtnHtml}
            </div>
          </div>
          <div class="mm-card-desc">${esc(m.subtitle || "")}</div>
          ${(m.weights_installed || m.installed) ? `<div class="mm-card-path">位置: ${esc(m.location || m.target_dir)}</div>` : ""}
        </div>
      `;
      const loadBtn = card.querySelector(".mm-act-load");
      if (loadBtn) {
        loadBtn.onclick = () => loadTtsModelIntoVram(loadBtn.dataset.engine, loadBtn);
      }
      const unloadBtn = card.querySelector(".mm-act-unload");
      if (unloadBtn) {
        unloadBtn.onclick = async () => {
          await api("/api/tts/unload", { method: "POST" });
          toast("已卸载显存", "ok");
          await checkTtsStatus();
          await refreshModelManagerStatus();
        };
      }
      listEl.appendChild(card);
    }
  }

  const progBox = $("mm-progress-box");
  const showProg = !!(dl.active || dl.phase === "done" || dl.phase === "error" || dl.phase === "cancelled");
  progBox.classList.toggle("hidden", !showProg);
  if (showProg) {
    const pct = Math.max(0, Math.min(100, Number(dl.percent) || 0));
    $("mm-bar-fill").style.width = `${pct}%`;
    $("mm-percent").textContent = `${pct.toFixed(1)}%`;
    $("mm-msg").textContent = dl.message || dl.phase || "";
    $("mm-file").textContent = dl.current_file ? `${dl.current_file} (${dl.file_idx || 0}/${dl.file_total || 0})` : "-";
    $("mm-bytes").textContent = `${_fmtBytes(dl.downloaded_bytes)} / ${_fmtBytes(dl.total_bytes)}`;
    $("mm-speed").textContent = dl.speed_bps ? `${_fmtBytes(dl.speed_bps)}/s` : "--";
  }

  $("btn-mm-start").disabled = !!dl.active;
  $("mm-source").disabled = !!dl.active;
  $("btn-mm-cancel").classList.toggle("hidden", !dl.active);
  $("btn-mm-skip").textContent = dl.active ? "后台继续下载" : (data.any_installed ? "关闭" : "稍后再说（仅离线编辑）");
}

async function refreshModelManagerStatus() {
  try {
    const res = await api("/api/models/status");
    renderModelManagerState(res);
    if (res.download && res.download.active) {
      if (!_mmPollTimer) {
        _mmPollTimer = setInterval(refreshModelManagerStatus, 800);
      }
    } else if (_mmPollTimer) {
      clearInterval(_mmPollTimer);
      _mmPollTimer = null;
      if (res.download && res.download.phase === "done") {
        toast("本地 TTS 模型已下载完成，正在自动载入引擎...", "ok", 5000);
        checkTtsStatus();
        api("/api/voices").then((vr) => {
          state.voices = vr.voices || [];
          renderVoiceSidebar();
        }).catch(() => {});
      }
    }
    return res;
  } catch (e) {
    return null;
  }
}

async function openModelManagerModal(isFirstRun = false) {
  $("mm-intro-banner").innerHTML = isFirstRun
    ? `<strong>欢迎使用 TRPG-Replay Studio！</strong> 首次启动检测到本地尚未安装 TTS 模型权重。建议立即下载 <code>Qwen3-TTS Base + VoiceDesign</code>，完成后软件将<strong>自动启动并载入 TTS 模型</strong>，无需单独启动任何后台窗口。`
    : `检测本地 <code>models/</code> 目录的离线语音合成权重。支持断点续传；下载完成后，软件将<strong>自动启动并载入本地 TTS 服务</strong>。`;
  $("modal-model-manager").classList.remove("hidden");
  await refreshModelManagerStatus();
}

async function checkModelsOnStartup() {
  try {
    const res = await api("/api/models/status");
    if (res && !res.any_installed && !sessionStorage.getItem("trpg_skip_model_wizard")) {
      openModelManagerModal(true);
    } else if (res && res.download && res.download.active) {
      openModelManagerModal(false);
    }
  } catch (_) {}
}

function bindModelManagerModal() {
  $("btn-mm-skip").onclick = () => {
    sessionStorage.setItem("trpg_skip_model_wizard", "1");
    $("modal-model-manager").classList.add("hidden");
  };
  $("btn-mm-start").onclick = async () => {
    const selected = Array.from(
      $("mm-list").querySelectorAll("input[type='checkbox']:checked")
    ).map((c) => c.dataset.modelId);
    if (!selected.length) return toast("请至少勾选一个需要下载的模型", "err");
    try {
      const res = await api("/api/models/download", {
        method: "POST",
        body: { models: selected, source: $("mm-source").value || "modelscope" },
      });
      if (!res.ok) throw new Error(res.error || "启动下载失败");
      toast("已开始后台下载，请查看进度条", "ok");
      await refreshModelManagerStatus();
    } catch (e) {
      toast(`下载启动失败: ${e.message}`, "err");
    }
  };
  $("btn-mm-cancel").onclick = async () => {
    try {
      await api("/api/models/cancel", { method: "POST" });
      await refreshModelManagerStatus();
      toast("已取消下载", "info");
    } catch (e) {
      toast(`取消失败: ${e.message}`, "err");
    }
  };
}

function updateAgentHint() {
  const a = state.agentConfig || {};
  $("chat-model-hint").textContent = a.has_api_key ? `${a.model || "model"}` : "未配置 API Key (点击设置)";
}

function updateChatContextBar() {
  const sname = getCurrentScriptName();
  const sel = Array.from(state.selectedLines).sort((a, b) => a - b);
  $("chat-context-bar").textContent = sel.length
    ? `上下文: ${sname || ""} · 已选 ${sel.length} 行 (#${sel.slice(0, 6).join(",")}${sel.length > 6 ? "..." : ""})`
    : `上下文: ${sname || "当前工程"}`;
}

function _formatTraceArgs(rawArgs) {
  if (!rawArgs || typeof rawArgs !== "object") return "{}";
  const slim = {};
  for (const [k, v] of Object.entries(rawArgs)) {
    if (k === "project_path") continue;
    if (typeof v === "string" && v.length > 80) {
      slim[k] = `<${v.length} chars>`;
    } else {
      slim[k] = v;
    }
  }
  return JSON.stringify(slim);
}

function appendChatMessage(role, text, traces = []) {
  const box = $("chat-messages");
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  let traceHtml = "";
  for (const t of traces || []) {
    const tArgs = t.args !== undefined ? t.args : (t.arguments || {});
    const statusMark = t.ok === false ? "✗ " : "";
    traceHtml += `<div class="tool-trace">↳ ${statusMark}${esc(t.tool)}(${esc(_formatTraceArgs(tArgs))})</div>`;
  }
  div.innerHTML = `<div class="msg-role">${role === "user" ? "YOU" : "AGENT"}</div><div class="msg-body">${esc(text)}</div>${traceHtml}`;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

function bindCopilotEvents() {
  $("btn-copilot-settings").onclick = () => openSettingsTab("ai");
  $("btn-clear-chat").onclick = () => {
    state.chatMessages = [];
    $("chat-messages").innerHTML = "";
  };
  const send = async () => {
    if (state.agentBusy) return;
    const text = $("chat-input").value.trim();
    if (!text) return;
    $("chat-input").value = "";
    state.chatMessages.push({ role: "user", content: text });
    appendChatMessage("user", text);

    state.agentBusy = true;
    const sendBtn = $("btn-send-chat");
    const prevBtnTxt = sendBtn ? sendBtn.textContent : "发送";
    if (sendBtn) {
      sendBtn.disabled = true;
      sendBtn.textContent = "执行中...";
    }

    try {
      // Auto-flush unsaved RGL editor changes before Agent reads/edits the .rgpj on disk
      const activeTab = getActiveTab();
      if (activeTab && activeTab.kind === "script" && state.rglEditor && state.project && state.project.scripts) {
        const savedText = (state.project.scripts[activeTab.key] || {}).rgl_text || "";
        if (state.rglEditor.getValue() !== savedText) {
          await saveCurrentScript();
        }
      }

      const res = await api("/api/agent/chat", {
        method: "POST",
        body: {
          messages: state.chatMessages,
          project_path: state.projectPath,
          script_name: getCurrentScriptName(),
          selected_lines: Array.from(state.selectedLines),
        },
      });
      const traces = res.tool_trace || res.tool_calls || [];

      // Even if a later round failed, reload project if an earlier tool call already modified disk state
      if ((res.project_mutated || traces.length > 0) && state.projectPath) {
        await loadProject(state.projectPath, true);
        if (res.voices_mutated) {
          try {
            const vr = await api("/api/voices");
            state.voices = vr.voices || [];
            renderVoiceSidebar();
          } catch (_) {}
        }
      }
      if (res.latest_preview_png) {
        switchBottomTab("preview", true);
        const img = $("preview-img");
        if (img) {
          img.src = `/api/file?path=${encodeURIComponent(res.latest_preview_png)}&t=${Date.now()}`;
          img.style.display = "block";
        }
        if ($("preview-placeholder")) $("preview-placeholder").style.display = "none";
        if ($("preview-meta")) $("preview-meta").textContent = "Agent 最新渲染帧";
      }
      await pollConsoleLogs();

      if (!res.ok) {
        if (traces.length) {
          appendChatMessage("assistant", `错误: ${res.error || "调用失败"}`, traces);
        }
        throw new Error(res.error || "调用失败");
      }

      const reply = res.reply || "";
      state.chatMessages.push({ role: "assistant", content: reply });
      appendChatMessage("assistant", reply, traces);

      if (res.project_mutated) {
        const ms = (res.mutated_scripts || []).join("、");
        toast(ms ? `Agent 已更新「${ms}」，工作区已自动刷新` : "Agent 已更新工程，工作区已自动刷新", "ok", 3500);
      }
    } catch (e) {
      if (!String(e.message || "").includes("调用失败")) {
        appendChatMessage("assistant", `错误: ${e.message}`);
      }
    } finally {
      state.agentBusy = false;
      if (sendBtn) {
        sendBtn.disabled = false;
        sendBtn.textContent = prevBtnTxt;
      }
    }
  };
  $("btn-send-chat").onclick = send;
  $("chat-input").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  };
}

boot();
