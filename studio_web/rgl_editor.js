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
    this.ta.addEventListener("input", () => {
      this._pushUndoSnapshot(this.value);
      this.value = this.ta.value;
      this.lines = this.value.split("\n");
      this._updateActiveLine();
      this.renderViewport(true);
      this._maybeTriggerAutocomplete();
      if (this.opts.onChange) this.opts.onChange(this.value);
    });

    this.ta.addEventListener("scroll", () => {
      if (!this._rafScroll) {
        this._rafScroll = requestAnimationFrame(() => {
          this._rafScroll = null;
          this.renderViewport(false);
        });
      }
    });

    const syncCursor = () => {
      this._updateActiveLine();
      this.renderViewport(false);
    };
    this.ta.addEventListener("click", syncCursor);
    this.ta.addEventListener("keyup", (e) => {
      if (["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "Home", "End", "PageUp", "PageDown"].includes(e.key)) {
        syncCursor();
      }
    });

    this.ta.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && !this.acPopup.classList.contains("hidden")) {
        this.acPopup.classList.add("hidden");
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
      if (e.key === "Tab" && !this.acPopup.classList.contains("hidden")) {
        e.preventDefault();
        const first = this.acPopup.querySelector(".rgl-ac-item");
        if (first) first.click();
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

  setCompletions(chars = [], medias = []) {
    this.knownChars = Array.isArray(chars) ? chars : [];
    this.knownMedias = Array.isArray(medias) ? medias : [];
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

  _maybeTriggerAutocomplete() {
    const pos = this.ta.selectionStart || 0;
    const lineStart = this.ta.value.lastIndexOf("\n", pos - 1) + 1;
    const prefix = this.ta.value.slice(lineStart, pos);
    if (prefix === "<" || prefix === "[" || prefix.endsWith(":")) {
      this.triggerAutocomplete(false);
    } else {
      this.acPopup.classList.add("hidden");
    }
  }

  triggerAutocomplete(force = false) {
    const pos = this.ta.selectionStart || 0;
    const lineStart = this.ta.value.lastIndexOf("\n", pos - 1) + 1;
    const prefix = this.ta.value.slice(lineStart, pos);

    const items = [];
    if (prefix.startsWith("[") && !prefix.includes("]")) {
      const q = prefix.slice(1).toLowerCase();
      for (const ch of this.knownChars) {
        if (!q || ch.toLowerCase().includes(q)) {
          items.push({ label: `[${ch}]:`, desc: "角色台词", insert: `${ch}]:{*}` });
        }
      }
    } else if (prefix.startsWith("<") && !prefix.includes(">")) {
      const cmds = [
        ["<background>:", "切换背景"],
        ["<animation>:", "设置常驻立绘 (AmS)"],
        ["<bubble>:", "设置常驻气泡 (BbS)"],
        ["<BGM>:", "切换或停止背景音乐"],
        ["<dice>:(侦查,100,60,27)", "掷骰动画"],
        ["<hitpoint>:(角色 HP,12,12,9)", "血量/理智变动"],
        ["<wait>:30", "画面停顿帧数"],
        ["<move:自由点>:位置", "移动 FreePos"],
        ["<table:角色.列>:新值", "动态修改角色属性"],
        ["<clear>:聊天窗", "清空 ChatWindow"],
        ["<set:speech_speed>:600", "设置全局参数"],
      ];
      const q = prefix.toLowerCase();
      for (const [c, d] of cmds) {
        if (c.toLowerCase().includes(q)) items.push({ label: c, desc: d, insert: c.slice(prefix.length) });
      }
    } else if (prefix.includes(":") || force) {
      for (const m of this.knownMedias.slice(0, 14)) {
        items.push({ label: m, desc: "媒体对象", insert: m });
      }
      if (force) {
        items.unshift(
          { label: "<background>:", desc: "切换背景", insert: "<background>:" },
          { label: "<dice>:(侦查,100,60,27)", desc: "掷骰动画", insert: "<dice>:(侦查,100,60,27)" },
          { label: "{*}", desc: "待合成配音标记", insert: "{*}" }
        );
      }
    }

    if (!items.length) {
      this.acPopup.classList.add("hidden");
      return;
    }

    this.acPopup.innerHTML = items.slice(0, 10).map((it, idx) =>
      `<button class="rgl-ac-item${idx === 0 ? " active" : ""}" data-ins="${this._esc(it.insert)}">
        <code>${this._esc(it.label)}</code><span>${this._esc(it.desc)}</span>
      </button>`
    ).join("");
    this.acPopup.querySelectorAll(".rgl-ac-item").forEach((btn) => {
      btn.onclick = () => {
        this.acPopup.classList.add("hidden");
        this.insertAtCursor(btn.dataset.ins || "");
      };
    });
    this.acPopup.classList.remove("hidden");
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
