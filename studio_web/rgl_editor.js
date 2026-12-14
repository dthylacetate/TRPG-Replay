/* TRPG-Replay Studio — Virtual-Scrolling RGL Code Editor
 * Zero-CDN offline editor with viewport-virtualized syntax highlighting & line gutter,
 * native Chinese IME support, undo/redo, Rust-backed find bar, diagnostics & autocomplete.
 */

class RglVirtualEditor {
  constructor(mountEl, opts = {}) {
    this.mountEl = mountEl;
    this.opts = opts;
    this.LINE_HEIGHT = 22;
    this.OVERSCAN = 16;

    this.value = "";
    this.lines = [""];
    this.wrap = false;
    this.diagnosticsMap = new Map(); // 1-based line -> diagnostic[]
    this.activeLine = 1;
    this.undoStack = [];
    this.redoStack = [];
    this._lastUndoPush = 0;
    this._rafScroll = null;

    this.knownChars = [];
    this.knownMedias = [];
    this.charSubtypes = {};
    this.mediaDetails = [];
    this.knownEmotions = [
      "neutral", "happy", "angry", "sad", "panic", "fear",
      "whisper", "sarcastic", "serious", "surprised", "disgusted",
    ];
    this.customColumns = [];
    this.acItems = [];
    this.acSelectedIdx = 0;
    this.acReplaceStart = 0;
    this.acReplaceEnd = 0;
    this._composing = false;
    this.findMatches = [];
    this.findIdx = -1;

    this._buildDom();
    this._bindEvents();
    this.renderViewport(true);
  }

  _buildDom() {
    this.mountEl.innerHTML = `
      <div class="rgl-ed-shell">
        <div class="rgl-ed-main">
          <div class="rgl-gutter" id="rgl-vgutter">
            <div class="rgl-gutter-window" id="rgl-vgutter-win"></div>
          </div>
          <div class="rgl-stage" id="rgl-stage">
            <div class="rgl-backdrop" id="rgl-backdrop">
              <pre class="rgl-hl-window" id="rgl-hl-win" aria-hidden="true"></pre>
            </div>
            <textarea class="rgl-textarea" id="rgl-vtextarea" spellcheck="false" wrap="off" autocomplete="off" autocorrect="off" autocapitalize="off"></textarea>
          </div>
        </div>
        <div class="rgl-find-bar hidden" id="rgl-find-bar">
          <input id="rgl-find-input" type="text" placeholder="在剧本中查找 (Enter 下一个)..." />
          <label class="rgl-find-opt" title="区分大小写"><input type="checkbox" id="rgl-find-case" /> Aa</label>
          <label class="rgl-find-opt" title="正则表达式"><input type="checkbox" id="rgl-find-regex" /> .*</label>
          <span class="rgl-find-count" id="rgl-find-count">0/0</span>
          <button class="vsc-btn sm" id="rgl-find-prev" title="上一个">↑</button>
          <button class="vsc-btn sm" id="rgl-find-next" title="下一个">↓</button>
          <button class="icon-btn sm" id="rgl-find-close" title="关闭 (Esc)">×</button>
        </div>
        <div class="rgl-ac-popup hidden" id="rgl-ac-popup"></div>
      </div>
    `;

    this.shell = this.mountEl.querySelector(".rgl-ed-shell");
    this.gutterEl = this.mountEl.querySelector("#rgl-vgutter");
    this.gutterWinEl = this.mountEl.querySelector("#rgl-vgutter-win");
    this.stageEl = this.mountEl.querySelector("#rgl-stage");
    this.backdropEl = this.mountEl.querySelector("#rgl-backdrop");
    this.hlWinEl = this.mountEl.querySelector("#rgl-hl-win");
    this.ta = this.mountEl.querySelector("#rgl-vtextarea");

    this.findBar = this.mountEl.querySelector("#rgl-find-bar");
    this.findInput = this.mountEl.querySelector("#rgl-find-input");
    this.findCase = this.mountEl.querySelector("#rgl-find-case");
    this.findRegex = this.mountEl.querySelector("#rgl-find-regex");
    this.findCountEl = this.mountEl.querySelector("#rgl-find-count");
    this.acPopup = this.mountEl.querySelector("#rgl-ac-popup");
  }

  _bindEvents() {
    this.ta.addEventListener("compositionstart", () => {
      this._composing = true;
    });
    this.ta.addEventListener("compositionend", () => {
      this._composing = false;
      this.value = this.ta.value;
      this.lines = this.value.split("\n");
      this._updateActiveLine();
      this.renderViewport(true);
      this._maybeTriggerAutocomplete();
      if (this.opts.onChange) this.opts.onChange(this.value);
    });

    this.ta.addEventListener("input", () => {
      this._pushUndoSnapshot(this.value);
      this.value = this.ta.value;
      this.lines = this.value.split("\n");
      this._updateActiveLine();
      this.renderViewport(true);
      if (!this._composing) {
        this._maybeTriggerAutocomplete();
      }
      if (this.opts.onChange) this.opts.onChange(this.value);
    });

    this.ta.addEventListener("scroll", () => {
      if (!this._rafScroll) {
        this._rafScroll = requestAnimationFrame(() => {
          this._rafScroll = null;
          this.renderViewport(false);
        });
      }
      if (this._isAcOpen()) {
        this._positionAcPopup();
      }
    });

    const syncCursor = () => {
      this._updateActiveLine();
      this.renderViewport(false);
    };
    this.ta.addEventListener("click", () => {
      syncCursor();
      this.hideAutocomplete();
    });
    this.ta.addEventListener("blur", () => {
      this.hideAutocomplete();
    });
    this.ta.addEventListener("keyup", (e) => {
      if (this._isAcOpen() && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
        return;
      }
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) {
        syncCursor();
        if (["ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) {
          this.hideAutocomplete();
        }
      }
    });

    this.ta.addEventListener("keydown", (e) => {
      const acOpen = this._isAcOpen();
      const isIme = this._composing || e.isComposing || e.keyCode === 229;

      if (acOpen && !isIme) {
        if (e.key === "ArrowDown") {
          e.preventDefault();
          this._moveAcSelection(1);
          return;
        }
        if (e.key === "ArrowUp") {
          e.preventDefault();
          this._moveAcSelection(-1);
          return;
        }
        if (e.key === "Enter" || e.key === "Tab") {
          e.preventDefault();
          this._acceptAcSelection();
          return;
        }
        if (e.key === "Escape") {
          e.preventDefault();
          this.hideAutocomplete();
          return;
        }
      }

      if (!acOpen && !isIme && e.key === "Tab" && !e.ctrlKey && !e.altKey && !e.shiftKey) {
        e.preventDefault();
        this.triggerAutocomplete(true);
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "f") {
        e.preventDefault();
        this.openFind();
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "z" && !e.shiftKey) {
        if (this.undoStack.length) {
          e.preventDefault();
          this.undo();
        }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === "y" || (e.shiftKey && e.key.toLowerCase() === "z"))) {
        if (this.redoStack.length) {
          e.preventDefault();
          this.redo();
        }
        return;
      }
      if (e.key === " " && e.ctrlKey) {
        e.preventDefault();
        this.triggerAutocomplete(true);
        return;
      }
    });

    // Find bar events
    let findTimer = null;
    const doSearch = () => {
      clearTimeout(findTimer);
      findTimer = setTimeout(() => this._runSearch(), 120);
    };
    this.findInput.addEventListener("input", doSearch);
    this.findCase.addEventListener("change", () => this._runSearch());
    this.findRegex.addEventListener("change", () => this._runSearch());
    this.findInput.addEventListener("keydown", (e) => {
      if (e.key === "Enter") {
        e.preventDefault();
        this.stepFind(e.shiftKey ? -1 : 1);
      } else if (e.key === "Escape") {
        this.closeFind();
      }
    });
    this.mountEl.querySelector("#rgl-find-prev").onclick = () => this.stepFind(-1);
    this.mountEl.querySelector("#rgl-find-next").onclick = () => this.stepFind(1);
    this.mountEl.querySelector("#rgl-find-close").onclick = () => this.closeFind();

    // ResizeObserver for smooth viewport re-windowing
    if (window.ResizeObserver) {
      this._ro = new ResizeObserver(() => this.renderViewport(false));
      this._ro.observe(this.stageEl);
    }
  }

  _pushUndoSnapshot(prevVal) {
    const now = Date.now();
    if (now - this._lastUndoPush > 600 || !this.undoStack.length) {
      if (this.undoStack[this.undoStack.length - 1] !== prevVal) {
        this.undoStack.push(prevVal);
        if (this.undoStack.length > 60) this.undoStack.shift();
      }
    }
    this._lastUndoPush = now;
    this.redoStack = [];
  }

  getValue() {
    return this.ta.value;
  }

  setValue(text, resetHistory = true) {
    const val = String(text ?? "");
    this.value = val;
    this.ta.value = val;
    this.lines = val.split("\n");
    if (resetHistory) {
      this.undoStack = [];
      this.redoStack = [];
    }
    this.activeLine = 1;
    this.renderViewport(true);
  }

  setCompletions(chars = [], medias = [], extra = {}) {
    this.knownChars = Array.isArray(chars) ? chars : [];
    this.knownMedias = Array.isArray(medias) ? medias : [];
    this.charSubtypes = (extra && extra.charSubtypes && typeof extra.charSubtypes === "object") ? extra.charSubtypes : {};
    this.mediaDetails = Array.isArray(extra && extra.mediaDetails) ? extra.mediaDetails : [];
    if (Array.isArray(extra && extra.emotions) && extra.emotions.length) {
      this.knownEmotions = extra.emotions;
    }
    this.customColumns = Array.isArray(extra && extra.customColumns) ? extra.customColumns : [];
  }

  setDiagnostics(diags = []) {
    this.diagnosticsMap.clear();
    for (const d of diags || []) {
      const ln = Number(d.line || 0);
      if (!ln) continue;
      if (!this.diagnosticsMap.has(ln)) this.diagnosticsMap.set(ln, []);
      this.diagnosticsMap.get(ln).push(d);
    }
    this.renderViewport(true);
  }

  replaceRange(start, end, snippet, cursorOffset = null) {
    this._pushUndoSnapshot(this.ta.value);
    const v = this.ta.value;
    const s = Math.max(0, Math.min(v.length, Number(start) || 0));
    const e = Math.max(s, Math.min(v.length, Number(end) || s));
    const ins = String(snippet ?? "");
    this.ta.value = v.slice(0, s) + ins + v.slice(e);
    this.value = this.ta.value;
    this.lines = this.value.split("\n");
    const pos = cursorOffset !== null && cursorOffset !== undefined
      ? s + Math.max(0, Math.min(ins.length, Number(cursorOffset)))
      : s + ins.length;
    this.ta.focus();
    this.ta.setSelectionRange(pos, pos);
    this._updateActiveLine();
    this.renderViewport(true);
    if (this.opts.onChange) this.opts.onChange(this.value);
  }

  insertAtCursor(snippet) {
    this._pushUndoSnapshot(this.ta.value);
    const start = this.ta.selectionStart ?? this.ta.value.length;
    const end = this.ta.selectionEnd ?? start;
    const v = this.ta.value;
    const before = v.slice(0, start);
    const prefix = before && !before.endsWith("\n") && snippet.includes("\n") ? "\n" : "";
    const ins = prefix + snippet;
    this.ta.value = v.slice(0, start) + ins + v.slice(end);
    this.value = this.ta.value;
    this.lines = this.value.split("\n");
    const pos = start + ins.length;
    this.ta.focus();
    this.ta.setSelectionRange(pos, pos);
    this._updateActiveLine();
    this.renderViewport(true);
    if (this.opts.onChange) this.opts.onChange(this.value);
  }

  scrollToLine(line1Based) {
    const ln = Math.max(1, Math.min(this.lines.length, Number(line1Based) || 1));
    let offset = 0;
    for (let i = 0; i < ln - 1; i++) offset += this.lines[i].length + 1;
    this.ta.focus();
    this.ta.setSelectionRange(offset, offset + this.lines[ln - 1].length);
    const targetTop = Math.max(0, (ln - 4) * this.LINE_HEIGHT);
    this.ta.scrollTop = targetTop;
    this.activeLine = ln;
    this.renderViewport(true);
  }

  undo() {
    if (!this.undoStack.length) return false;
    this.redoStack.push(this.ta.value);
    const prev = this.undoStack.pop();
    this.ta.value = prev;
    this.value = prev;
    this.lines = prev.split("\n");
    this.renderViewport(true);
    if (this.opts.onChange) this.opts.onChange(this.value);
    return true;
  }

  redo() {
    if (!this.redoStack.length) return false;
    this.undoStack.push(this.ta.value);
    const next = this.redoStack.pop();
    this.ta.value = next;
    this.value = next;
    this.lines = next.split("\n");
    this.renderViewport(true);
    if (this.opts.onChange) this.opts.onChange(this.value);
    return true;
  }

  toggleWrap() {
    this.wrap = !this.wrap;
    this.ta.setAttribute("wrap", this.wrap ? "soft" : "off");
    this.shell.classList.toggle("is-wrap", this.wrap);
    // In soft-wrap mode, textarea renders text directly to keep wrapped caret exact
    this.renderViewport(true);
    return this.wrap;
  }

  openFind() {
    this.findBar.classList.remove("hidden");
    const sel = this.ta.value.slice(this.ta.selectionStart, this.ta.selectionEnd);
    if (sel && !sel.includes("\n") && sel.length < 80) this.findInput.value = sel;
    this.findInput.focus();
    this.findInput.select();
    if (this.findInput.value) this._runSearch();
  }

  closeFind() {
    this.findBar.classList.add("hidden");
    this.ta.focus();
  }

  async _runSearch() {
    const q = this.findInput.value;
    if (!q) {
      this.findMatches = [];
      this.findIdx = -1;
      this.findCountEl.textContent = "0/0";
      return;
    }
    try {
      if (this.opts.onSearch) {
        const res = await this.opts.onSearch(q, this.findRegex.checked, this.findCase.checked);
        this.findMatches = res.matches || [];
        const total = res.total_matches ?? this.findMatches.length;
        this.findIdx = this.findMatches.length ? 0 : -1;
        this.findCountEl.textContent = this.findMatches.length ? `1/${total}` : "0/0";
        if (this.findIdx >= 0) this._jumpToMatch(this.findMatches[0]);
      }
    } catch (e) {
      this.findCountEl.textContent = "正则有误";
    }
  }

  stepFind(delta) {
    if (!this.findMatches.length) return;
    this.findIdx = (this.findIdx + delta + this.findMatches.length) % this.findMatches.length;
    const m = this.findMatches[this.findIdx];
    this.findCountEl.textContent = `${this.findIdx + 1}/${this.findMatches.length}`;
    this._jumpToMatch(m);
  }

  _jumpToMatch(m) {
    const ln = Math.max(1, m.line || 1);
    let offset = 0;
    for (let i = 0; i < ln - 1 && i < this.lines.length; i++) offset += this.lines[i].length + 1;
    const start = offset + Math.max(0, (m.col || 1) - 1);
    const end = offset + Math.max(start - offset + 1, (m.end_col || m.col || 1) - 1);
    this.ta.focus();
    this.ta.setSelectionRange(start, end);
    this.ta.scrollTop = Math.max(0, (ln - 5) * this.LINE_HEIGHT);
    this.activeLine = ln;
    this.renderViewport(true);
  }

  _updateActiveLine() {
    const pos = this.ta.selectionStart || 0;
    const head = this.ta.value.slice(0, pos);
    let ln = 1;
    for (let i = 0; i < head.length; i++) if (head.charCodeAt(i) === 10) ln++;
    this.activeLine = ln;
  }

  _isAcOpen() {
    return this.acPopup && !this.acPopup.classList.contains("hidden") && this.acItems.length > 0;
  }

  hideAutocomplete() {
    if (this.acPopup) this.acPopup.classList.add("hidden");
    this.acItems = [];
    this.acSelectedIdx = 0;
  }

  _moveAcSelection(delta) {
    if (!this.acItems.length) return;
    const len = this.acItems.length;
    this.acSelectedIdx = (this.acSelectedIdx + delta + len) % len;
    const listEl = this.acPopup.querySelector(".rgl-ac-list");
    if (!listEl) return;
    const btns = listEl.querySelectorAll(".rgl-ac-item");
    btns.forEach((b, i) => {
      const act = i === this.acSelectedIdx;
      b.classList.toggle("active", act);
      if (act) b.scrollIntoView({ block: "nearest" });
    });
  }

  _acceptAcSelection(idx = null) {
    if (!this.acItems.length) {
      this.hideAutocomplete();
      return;
    }
    const chosenIdx = idx !== null && idx !== undefined ? idx : this.acSelectedIdx;
    const item = this.acItems[chosenIdx] || this.acItems[0];
    const rStart = this.acReplaceStart;
    const rEnd = this.acReplaceEnd;
    this.hideAutocomplete();
    if (!item) return;
    this.replaceRange(rStart, rEnd, item.insert || "", item.cursorOffset ?? null);
    if (item.retrigger) {
      this.triggerAutocomplete(false);
    }
  }

  _estimatePrefixWidthPx(text) {
    let px = 0;
    for (let i = 0; i < text.length; i++) {
      px += text.charCodeAt(i) > 127 ? 14 : 7.8;
    }
    return px;
  }

  _positionAcPopup(prefixText = null) {
    if (!this.acPopup || this.acPopup.classList.contains("hidden")) return;
    const shellRect = this.shell.getBoundingClientRect();
    const pos = this.ta.selectionStart || 0;
    const lineStart = this.ta.value.lastIndexOf("\n", pos - 1) + 1;
    const prefix = prefixText !== null ? prefixText : this.ta.value.slice(lineStart, pos);

    const scrollTop = this.ta.scrollTop || 0;
    const scrollLeft = this.ta.scrollLeft || 0;
    const lineTop = (this.activeLine - 1) * this.LINE_HEIGHT - scrollTop + 10;

    const popW = Math.min(380, Math.max(220, (shellRect.width || 600) - 80));
    const popH = this.acPopup.offsetHeight || 220;

    let left = 54 + 12 + this._estimatePrefixWidthPx(prefix) - scrollLeft;
    left = Math.max(58, Math.min(left, (shellRect.width || 600) - popW - 14));

    let top = lineTop + this.LINE_HEIGHT + 4;
    if (top + popH > (shellRect.height || 500) - 8 && lineTop - popH - 4 > 8) {
      top = lineTop - popH - 4;
    } else {
      top = Math.max(8, Math.min(top, Math.max(8, (shellRect.height || 500) - popH - 8)));
    }

    this.acPopup.style.left = `${Math.round(left)}px`;
    this.acPopup.style.top = `${Math.round(top)}px`;
  }

  _maybeTriggerAutocomplete() {
    const pos = this.ta.selectionStart || 0;
    const lineStart = this.ta.value.lastIndexOf("\n", pos - 1) + 1;
    const prefix = this.ta.value.slice(lineStart, pos);
    const shouldAuto =
      (prefix.startsWith("[") && !prefix.includes("]")) ||
      prefix.startsWith("<") ||
      prefix.includes("{") ||
      /\[[^\]]+\][^:\n]*<$/.test(prefix);
    if (shouldAuto) {
      this.triggerAutocomplete(false);
    } else {
      this.hideAutocomplete();
    }
  }

  triggerAutocomplete(force = false) {
    const pos = this.ta.selectionStart || 0;
    const lineStart = this.ta.value.lastIndexOf("\n", pos - 1) + 1;
    const prefix = this.ta.value.slice(lineStart, pos);
    const afterCursor = this.ta.value.slice(pos, pos + 16);

    const EMOTION_LABELS = {
      neutral: "默认/平静",
      happy: "开心/欣喜",
      angry: "愤怒/激动",
      sad: "悲伤/低落",
      panic: "惊恐/慌张",
      fear: "恐惧/害怕",
      whisper: "耳语/压低声音",
      sarcastic: "讽刺/调侃",
      serious: "严肃/冷峻",
      surprised: "惊讶/愕然",
      disgusted: "厌恶/反感",
    };

    const SET_DEFS = [
      ["am_method_default", "默认立绘切换效果"],
      ["bb_method_default", "默认气泡切换效果"],
      ["bg_method_default", "默认背景切换效果"],
      ["tx_method_default", "默认文字效果"],
      ["speech_speed", "无语音句播放速度"],
      ["asterisk_pause", "对话末尾停顿帧数"],
      ["inline_method_apply", "行内特效作用对象"],
      ["method_protocol", "停用默认切换条件"],
      ["secondary_alpha", "非发言角色透明度"],
      ["secondary_brightness", "非发言角色亮度"],
      ["am_dur_default", "立绘切换时长(帧)"],
      ["bb_dur_default", "气泡切换时长(帧)"],
      ["bg_dur_default", "背景切换时长(帧)"],
      ["tx_dur_default", "文字效果速率"],
      ["formula", "默认动画缓动曲线"],
    ];

    const SET_VALUES = {
      inline_method_apply: [
        ["animation", "仅作用于立绘 (推荐)"],
        ["bubble", "仅作用于气泡"],
        ["both", "立绘与气泡同时生效"],
        ["none", "禁用行内效果"],
      ],
      method_protocol: [
        ["charactor", "同一角色连续发言不重复切换"],
        ["identical", "角色与差分完全一致才跳过"],
        ["subtype", "同一差分名跳过"],
        ["none", "每次对话均触发切换"],
      ],
      formula: [
        ["linear", "线性匀速"],
        ["quadratic", "二次缓入"],
        ["quadraticR", "二次缓出"],
        ["sigmoid", "正 S 形平滑"],
        ["right", "右 S 形"],
        ["left", "左 S 形"],
        ["sincurve", "正弦曲线"],
      ],
      tx_method_default: [
        ["<w2w=2>", "逐字显现 (推荐)"],
        ["<all=0>", "一次性全部显示"],
        ["<l2l=10>", "逐行显现"],
        ["<run=10>", "滚动显现"],
      ],
      bg_method_default: [
        ["<black=30>", "黑场淡入淡出 (30帧)"],
        ["<cross=30>", "交叉溶解 (30帧)"],
        ["<replace=0>", "直接替换"],
        ["<white=30>", "白场过渡"],
        ["<push=30>", "推入"],
        ["<cover=30>", "覆盖"],
      ],
      am_method_default: [
        ["<cross=15>", "交叉溶解 (15帧)"],
        ["<black=15>", "淡入淡出 (15帧)"],
        ["<replace=0>", "直接替换"],
        ["<black_pass_left_minor=15>", "左进右出"],
        ["<black_leap_down_minor=15>", "上进上出"],
        ["<shake_in_minor=45>", "震动强调"],
      ],
      bb_method_default: [
        ["<cross=15>", "交叉溶解 (15帧)"],
        ["<black=15>", "淡入淡出 (15帧)"],
        ["<replace=0>", "直接替换"],
      ],
      speech_speed: [["600", "600 字/分 (常用)"], ["450", "450 字/分"], ["300", "300 字/分"], ["900", "900 字/分"]],
      asterisk_pause: [["30", "停顿 1 秒 (30fps)"], ["15", "停顿 0.5 秒"], ["45", "停顿 1.5 秒"], ["0", "无额外停顿"]],
      secondary_alpha: [["100", "保持不透明 (100)"], ["60", "半透明 (60)"], ["0", "完全隐藏 (0)"]],
      secondary_brightness: [["30", "暗化 30% (推荐)"], ["50", "暗化 50%"], ["100", "保持原亮度 (100)"]],
      am_dur_default: [["10", "10 帧"], ["15", "15 帧"], ["20", "20 帧"], ["30", "30 帧"]],
      bb_dur_default: [["10", "10 帧"], ["15", "15 帧"], ["20", "20 帧"], ["30", "30 帧"]],
      bg_dur_default: [["30", "30 帧"], ["15", "15 帧"], ["60", "60 帧"]],
      tx_dur_default: [["2", "每 2 帧一字"], ["1", "每 1 帧一字"], ["3", "每 3 帧一字"]],
    };

    let items = [];
    let replaceStart = pos;
    let replaceEnd = pos;
    const details = this.mediaDetails.length
      ? this.mediaDetails
      : this.knownMedias.map((m) => ({ name: m, type: "媒体对象" }));

    // 1. Inside speaker header `[...` before `]`
    if (prefix.startsWith("[") && !prefix.includes("]")) {
      const inner = prefix.slice(1);
      const lastComma = inner.lastIndexOf(",");
      const seg = lastComma >= 0 ? inner.slice(lastComma + 1) : inner;
      const segOffset = lineStart + 1 + (lastComma >= 0 ? lastComma + 1 : 0);
      const hasClosingBracket = afterCursor.startsWith("]");
      const hashIdx = seg.indexOf("#");
      const dotIdx = seg.indexOf(".");

      if (hashIdx >= 0) {
        // 1a. Emotion completion after `#`
        const q = seg.slice(hashIdx + 1).toLowerCase();
        replaceStart = segOffset + hashIdx + 1;
        for (const em of this.knownEmotions) {
          const desc = EMOTION_LABELS[em] || "情绪标注";
          if (!q || em.toLowerCase().includes(q) || desc.includes(q)) {
            items.push({
              label: `#${em}`,
              desc,
              insert: em,
            });
          }
        }
      } else if (dotIdx >= 0) {
        // 1b. Subtype completion after `Char.`
        const cname = seg.slice(0, dotIdx).trim();
        const q = seg.slice(dotIdx + 1).toLowerCase();
        replaceStart = segOffset + dotIdx + 1;
        const subs = this.charSubtypes[cname] || ["default"];
        const delimAfter = /^[,\]]/.test(afterCursor);
        for (const sub of subs) {
          if (!q || sub.toLowerCase().includes(q)) {
            const ins = hasClosingBracket || delimAfter ? sub : `${sub}]:{*}`;
            items.push({
              label: `${cname}.${sub}`,
              desc: "角色差分",
              insert: ins,
              cursorOffset: hasClosingBracket || delimAfter ? ins.length : sub.length + 2,
            });
          }
        }
      } else {
        // 1c. Character name completion
        const q = seg.trim().toLowerCase();
        replaceStart = segOffset;
        for (const ch of this.knownChars) {
          const subs = this.charSubtypes[ch] || [];
          const subHint = subs.length > 1 ? `角色 (${subs.length}差分)` : "角色台词";
          if (!q || ch.toLowerCase().includes(q)) {
            const ins = hasClosingBracket ? ch : `${ch}]:{*}`;
            items.push({
              label: `[${ch}]:`,
              desc: subHint,
              insert: ins,
              cursorOffset: hasClosingBracket ? ins.length : ch.length + 2,
            });
          }
          if (q && subs.length > 1) {
            for (const sub of subs) {
              const full = `${ch}.${sub}`;
              if (full.toLowerCase().includes(q) && sub !== "default") {
                const ins = hasClosingBracket ? full : `${full}]:{*}`;
                items.push({
                  label: `[${full}]:`,
                  desc: "带差分",
                  insert: ins,
                  cursorOffset: hasClosingBracket ? ins.length : full.length + 2,
                });
              }
            }
          }
        }
        if (lastComma >= 0 && (!q || "seed=".includes(q))) {
          items.push({ label: "seed=42", desc: "固定合成抽卡种子", insert: "seed=42" });
        }
      }
    }
    // 2. Command line starting with `<`
    else if (prefix.startsWith("<")) {
      const gtIdx = prefix.indexOf(">");
      if (gtIdx < 0) {
        // Still inside `<...` command tag
        if (prefix.startsWith("<set:")) {
          const q = prefix.slice(5).toLowerCase();
          replaceStart = lineStart + 5;
          for (const [k, d] of SET_DEFS) {
            if (!q || k.toLowerCase().includes(q) || d.includes(q)) {
              const presetVal = (SET_VALUES[k] && SET_VALUES[k][0] && SET_VALUES[k][0][0]) || "";
              items.push({
                label: `<set:${k}>:`,
                desc: d,
                insert: `${k}>:`,
                retrigger: !!SET_VALUES[k] || !presetVal,
              });
            }
          }
        } else if (prefix.startsWith("<move:")) {
          const q = prefix.slice(6).toLowerCase();
          replaceStart = lineStart + 6;
          for (const m of details) {
            if (m.type === "FreePos" && (!q || m.name.toLowerCase().includes(q))) {
              items.push({ label: `<move:${m.name}>:`, desc: "移动自由点", insert: `${m.name}>:` });
            }
          }
        } else if (prefix.startsWith("<table:")) {
          const q = prefix.slice(7).toLowerCase();
          replaceStart = lineStart + 7;
          const cols = ["Animation", "Bubble", "Voice", "Name", ...this.customColumns];
          for (const ch of this.knownChars) {
            for (const col of cols) {
              const target = `${ch}.${col}`;
              if (!q || target.toLowerCase().includes(q)) {
                items.push({ label: `<table:${target}>:`, desc: "修改角色属性", insert: `${target}>:` });
              }
            }
          }
        } else {
          replaceStart = lineStart;
          const cmds = [
            { label: "<background>:", desc: "切换背景", insert: "<background>:", retrigger: true },
            { label: "<animation>:", desc: "设置常驻立绘 (AmS)", insert: "<animation>:", retrigger: true },
            { label: "<bubble>:", desc: "设置常驻气泡 (BbS)", insert: "<bubble>:", retrigger: true },
            { label: "<BGM>:", desc: "切换或停止背景音乐", insert: "<BGM>:", retrigger: true },
            { label: "<dice>:(侦查,100,60,27)", desc: "掷骰动画", insert: "<dice>:(侦查,100,60,27)" },
            { label: "<hitpoint>:(角色 HP,12,12,9)", desc: "血量/理智变动", insert: "<hitpoint>:(角色 HP,12,12,9)" },
            { label: "<wait>:30", desc: "画面停顿帧数", insert: "<wait>:30" },
            { label: "<move:>", desc: "移动 FreePos", insert: "<move:", retrigger: true },
            { label: "<table:>", desc: "动态修改角色属性", insert: "<table:", retrigger: true },
            { label: "<clear>:", desc: "清空 ChatWindow", insert: "<clear>:", retrigger: true },
            { label: "<set:>", desc: "设置全局参数", insert: "<set:", retrigger: true },
          ];
          const q = prefix.toLowerCase();
          for (const c of cmds) {
            if (c.label.toLowerCase().includes(q) || c.desc.includes(q)) {
              items.push(c);
            }
          }
        }
      } else {
        // After `>...`
        const colonIdx = prefix.indexOf(":", gtIdx);
        const lastOpenTag = prefix.lastIndexOf("<");
        if (lastOpenTag > gtIdx && !prefix.slice(lastOpenTag).includes(">")) {
          // Inline transition/effect tag on command line: e.g. <background><black=30>
          const q = prefix.slice(lastOpenTag + 1).toLowerCase();
          replaceStart = lineStart + lastOpenTag;
          const fx = [
            ["<black=30>", "黑场淡入淡出"],
            ["<cross=30>", "交叉溶解"],
            ["<white=30>", "白场过渡"],
            ["<replace=0>", "直接替换"],
            ["<push=30>", "推入切换"],
            ["<cover=30>", "覆盖切换"],
          ];
          for (const [tag, d] of fx) {
            if (!q || tag.toLowerCase().includes(q)) items.push({ label: tag, desc: d, insert: tag });
          }
        } else if (colonIdx >= 0) {
          const headCmd = prefix.slice(0, gtIdx + 1);
          const rhs = prefix.slice(colonIdx + 1);
          const rhsStart = lineStart + colonIdx + 1;

          const setM = headCmd.match(/^<set:([^>]+)>$/);
          if (setM) {
            const setKey = setM[1].trim();
            const q = rhs.trim().toLowerCase();
            replaceStart = rhsStart;
            for (const [val, desc] of SET_VALUES[setKey] || []) {
              if (!q || val.toLowerCase().includes(q) || desc.includes(q)) {
                items.push({ label: val, desc, insert: val });
              }
            }
          } else {
            // Tokenize after `:`, `(`, or `,`
            const sepMatch = rhs.match(/[(),][^(),]*$/);
            const tokOffset = sepMatch ? sepMatch.index + 1 : 0;
            const tok = rhs.slice(tokOffset).trimStart();
            const wsLead = rhs.slice(tokOffset).length - tok.length;
            replaceStart = rhsStart + tokOffset + wsLead;
            const q = tok.toLowerCase();

            let wantedTypes = null;
            let extraOpts = [];
            if (headCmd === "<background>") {
              wantedTypes = new Set(["Background"]);
              extraOpts = [
                { label: "black", desc: "纯黑背景", insert: "black" },
                { label: "white", desc: "纯白背景", insert: "white" },
              ];
            } else if (headCmd === "<BGM>" || headCmd === "<bgm>") {
              wantedTypes = new Set(["BGM", "Audio"]);
              extraOpts = [{ label: "stop", desc: "停止当前 BGM", insert: "stop" }];
            } else if (headCmd === "<animation>") {
              wantedTypes = new Set(["Animation", "Sprite", "GroupedAnimation", "BuiltInAnimation"]);
              extraOpts = [{ label: "NA", desc: "清除当前常驻立绘", insert: "NA" }];
            } else if (headCmd === "<bubble>") {
              wantedTypes = new Set(["Bubble", "Balloon", "DynamicBubble", "ChatWindow"]);
              extraOpts = [{ label: "NA", desc: "清除当前常驻气泡", insert: "NA" }];
            } else if (headCmd === "<clear>") {
              wantedTypes = new Set(["ChatWindow"]);
            }

            const preferred = [];
            const others = [];
            for (const eo of extraOpts) {
              if (!q || eo.label.toLowerCase().includes(q)) preferred.push(eo);
            }
            for (const m of details) {
              if (!q || m.name.toLowerCase().includes(q) || (m.type || "").toLowerCase().includes(q)) {
                const it = { label: m.name, desc: m.type || "媒体对象", insert: m.name };
                if (!wantedTypes || wantedTypes.has(m.type)) preferred.push(it);
                else if (force) others.push(it);
              }
            }
            items = [...preferred, ...others];
          }
        }
      }
    }
    // 3. Dialogue line or inline `{...}` / `<...>` tags
    else {
      const lastBrace = prefix.lastIndexOf("{");
      const closeBrace = prefix.lastIndexOf("}");
      const lastLt = prefix.lastIndexOf("<");
      const lastGt = prefix.lastIndexOf(">");

      if (lastBrace >= 0 && lastBrace > closeBrace) {
        // Inside `{...` audio / voice marker
        const q = prefix.slice(lastBrace + 1).toLowerCase();
        replaceStart = lineStart + lastBrace;
        const audioCands = [{ label: "{*}", desc: "待本地 TTS 合成标记", insert: "{*}" }];
        for (const m of details) {
          if (m.type === "Audio") {
            audioCands.push({ label: `{${m.name}}`, desc: "插入音效 (SE)", insert: `{${m.name}}` });
          }
        }
        for (const it of audioCands) {
          if (!q || it.label.toLowerCase().includes(q) || it.desc.includes(q)) items.push(it);
        }
      } else if (lastLt >= 0 && lastLt > lastGt) {
        // Inline `<...` transition or text effect on dialogue line
        const q = prefix.slice(lastLt + 1).toLowerCase();
        replaceStart = lineStart + lastLt;
        const inlineFx = [
          ["<w2w=2>", "逐字打字效果"],
          ["<all=0>", "立即显示全部文字"],
          ["<l2l=10>", "逐行显现"],
          ["<black=15>", "立绘淡入淡出"],
          ["<cross=15>", "交叉溶解切换"],
          ["<black_pass_left_minor=15>", "左进右出切换"],
          ["<black_leap_down_minor=15>", "上进上出切换"],
          ["<shake_in_minor=45>", "震动强调效果"],
        ];
        for (const [tag, d] of inlineFx) {
          if (!q || tag.toLowerCase().includes(q)) items.push({ label: tag, desc: d, insert: tag });
        }
      } else if (force) {
        replaceStart = pos;
        for (const ch of this.knownChars) {
          items.push({ label: `[${ch}]:{*}`, desc: "插入角色台词行", insert: `[${ch}]:{*}`, cursorOffset: ch.length + 3 });
        }
        items.push(
          { label: "<background>:", desc: "切换背景", insert: "<background>:", retrigger: true },
          { label: "<animation>:", desc: "常驻立绘 (AmS)", insert: "<animation>:", retrigger: true },
          { label: "<bubble>:", desc: "常驻气泡 (BbS)", insert: "<bubble>:", retrigger: true },
          { label: "<BGM>:", desc: "背景音乐", insert: "<BGM>:", retrigger: true },
          { label: "<dice>:(侦查,100,60,27)", desc: "掷骰动画", insert: "<dice>:(侦查,100,60,27)" },
          { label: "<hitpoint>:(角色 HP,12,12,9)", desc: "血量/理智动画", insert: "<hitpoint>:(角色 HP,12,12,9)" },
          { label: "<wait>:30", desc: "停顿帧数", insert: "<wait>:30" },
          { label: "<set:>", desc: "全局演出参数", insert: "<set:", retrigger: true },
          { label: "{*}", desc: "待合成配音标记", insert: "{*}" }
        );
      }
    }

    if (!items.length) {
      this.hideAutocomplete();
      return;
    }

    this.acItems = items.slice(0, 16);
    this.acSelectedIdx = 0;
    this.acReplaceStart = replaceStart;
    this.acReplaceEnd = replaceEnd;

    const listHtml = this.acItems.map((it, idx) =>
      `<button type="button" class="rgl-ac-item${idx === 0 ? " active" : ""}" data-idx="${idx}">
        <code>${this._esc(it.label)}</code><span>${this._esc(it.desc)}</span>
      </button>`
    ).join("");
    this.acPopup.innerHTML = `<div class="rgl-ac-list">${listHtml}</div><div class="rgl-ac-hint"><span>↑↓ 移动选择 · Enter / Tab 确认</span><span>Esc 关闭</span></div>`;

    this.acPopup.querySelectorAll(".rgl-ac-item").forEach((btn) => {
      const idx = Number(btn.dataset.idx);
      btn.addEventListener("mousedown", (e) => {
        e.preventDefault();
        this._acceptAcSelection(idx);
      });
      btn.addEventListener("mouseenter", () => {
        this.acSelectedIdx = idx;
        this.acPopup.querySelectorAll(".rgl-ac-item").forEach((b, i) => b.classList.toggle("active", i === idx));
      });
    });

    this.acPopup.classList.remove("hidden");
    this._positionAcPopup(prefix);
  }

  renderViewport(force) {
    const total = this.lines.length;
    const h = this.stageEl.clientHeight || 400;
    const scrollTop = this.ta.scrollTop || 0;
    const scrollLeft = this.ta.scrollLeft || 0;

    const firstVisible = Math.max(0, Math.floor(scrollTop / this.LINE_HEIGHT) - this.OVERSCAN);
    const visCount = Math.ceil(h / this.LINE_HEIGHT) + this.OVERSCAN * 2;
    const lastVisible = Math.min(total, firstVisible + visCount);

    // Move gutter window and backdrop window to exact scroll position
    const topOffset = firstVisible * this.LINE_HEIGHT;
    this.gutterWinEl.style.transform = `translateY(${topOffset - scrollTop}px)`;
    this.hlWinEl.style.transform = `translate(${-scrollLeft}px, ${topOffset - scrollTop}px)`;

    // Render gutter slice
    let gHtml = "";
    let codeHtml = "";
    for (let i = firstVisible; i < lastVisible; i++) {
      const lnNo = i + 1;
      const diags = this.diagnosticsMap.get(lnNo);
      const isErr = diags && diags.some((d) => d.severity === "error");
      const isWarn = diags && !isErr;
      const cls = [
        "rgl-gln",
        lnNo === this.activeLine ? "active" : "",
        isErr ? "has-err" : isWarn ? "has-warn" : "",
      ].filter(Boolean).join(" ");
      const tip = diags ? this._esc(diags.map((d) => d.message).join("；")) : "";
      gHtml += `<div class="${cls}" title="${tip}">${lnNo}</div>`;

      if (!this.wrap) {
        const lineCls = lnNo === this.activeLine ? "rgl-hl-line active" : "rgl-hl-line";
        codeHtml += `<div class="${lineCls}">${this.highlightLine(this.lines[i])}</div>`;
      }
    }
    this.gutterWinEl.innerHTML = gHtml;
    if (!this.wrap) {
      this.hlWinEl.innerHTML = codeHtml;
    } else {
      this.hlWinEl.innerHTML = "";
    }
  }

  _esc(s) {
    return String(s ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  highlightLine(line) {
    if (!line) return " ";
    if (line.startsWith("#")) {
      return `<span class="tok-comment">${this._esc(line)}</span>`;
    }
    if (line.startsWith("<")) {
      const m = line.match(/^(<(?:set|move|table):[^>]+>|<(?:background|animation|bubble|BGM|bgm|clear|dice|hitpoint|wait)>)(.*)$/);
      if (m) {
        const head = m[1];
        const rest = m[2];
        const isSet = head.startsWith("<set:");
        return `<span class="${isSet ? "tok-set" : "tok-cmd"}">${this._esc(head)}</span>${this._hlRest(rest)}`;
      }
      return `<span class="tok-cmd">${this._esc(line)}</span>`;
    }
    if (line.startsWith("[")) {
      const closeBr = line.indexOf("]");
      if (closeBr > 0) {
        const inner = line.slice(1, closeBr);
        const afterBr = line.slice(closeBr + 1);
        const spkHtml = inner.split(",").map((part) => {
          const t = part;
          if (t.trim().startsWith("seed=")) return `<span class="tok-number">${this._esc(t)}</span>`;
          let s = t;
          let emo = "";
          const hIdx = s.indexOf("#");
          if (hIdx >= 0) {
            emo = `<span class="tok-emotion">${this._esc(s.slice(hIdx))}</span>`;
            s = s.slice(0, hIdx);
          }
          let sub = "";
          const dIdx = s.indexOf(".");
          if (dIdx >= 0) {
            sub = `<span class="tok-subtype">${this._esc(s.slice(dIdx))}</span>`;
            s = s.slice(0, dIdx);
          }
          return `<span class="tok-speaker">${this._esc(s)}</span>${sub}${emo}`;
        }).join(`<span class="tok-brace">,</span>`);
        return `<span class="tok-brace">[</span>${spkHtml}<span class="tok-brace">]</span>${this._hlDialogTail(afterBr)}`;
      }
    }
    return this._esc(line);
  }

  _hlRest(rest) {
    // Highlight <effect>, "strings", numbers, parens
    let out = "";
    let i = 0;
    while (i < rest.length) {
      const ch = rest[i];
      if (ch === "<") {
        const cl = rest.indexOf(">", i);
        if (cl > i) {
          out += `<span class="tok-effect">${this._esc(rest.slice(i, cl + 1))}</span>`;
          i = cl + 1;
          continue;
        }
      }
      if (ch === '"') {
        const cl = rest.indexOf('"', i + 1);
        if (cl > i) {
          out += `<span class="tok-string">${this._esc(rest.slice(i, cl + 1))}</span>`;
          i = cl + 1;
          continue;
        }
      }
      if (ch === ":" || ch === "(" || ch === ")" || ch === ",") {
        out += `<span class="tok-brace">${this._esc(ch)}</span>`;
        i++;
        continue;
      }
      if (ch >= "0" && ch <= "9") {
        let j = i;
        while (j < rest.length && ((rest[j] >= "0" && rest[j] <= "9") || rest[j] === ".")) j++;
        out += `<span class="tok-number">${this._esc(rest.slice(i, j))}</span>`;
        i = j;
        continue;
      }
      out += this._esc(ch);
      i++;
    }
    return out;
  }

  _hlDialogTail(tail) {
    const colon = tail.indexOf(":");
    if (colon < 0) return this._hlRest(tail);
    const prefix = tail.slice(0, colon);
    let body = tail.slice(colon + 1);

    // Split trailing {...} blocks
    let suffixHtml = "";
    while (true) {
      const tr = body.trimEnd();
      if (!tr.endsWith("}")) break;
      const op = tr.lastIndexOf("{");
      if (op < 0) break;
      const blk = tr.slice(op);
      const isPending = blk.startsWith("{*");
      suffixHtml = `<span class="${isPending ? "tok-pending" : "tok-audio"}">${this._esc(blk)}</span>` + suffixHtml;
      body = tr.slice(0, op);
    }

    // Optional trailing <tx_method>
    let txHtml = "";
    const trb = body.trimEnd();
    if (trb.endsWith(">")) {
      const op = trb.lastIndexOf("<");
      if (op >= 0) {
        txHtml = `<span class="tok-effect">${this._esc(trb.slice(op))}</span>`;
        body = trb.slice(0, op);
      }
    }

    return `${this._hlRest(prefix)}<span class="tok-brace">:</span><span class="tok-dialog">${this._esc(body)}</span>${txHtml}${suffixHtml}`;
  }
}

window.RglVirtualEditor = RglVirtualEditor;
