// TRPG-Replay Studio — VS Code Dark Modern Desktop IDE Frontend

const state = {
  projects: [],
  currentProjectPath: null,
  projectData: null,
  currentScriptName: null,
  voices: [],
  selectedLines: new Set(),
  chatHistory: [],
  activeSide: 'chars',
};

const EMOTION_OPTIONS = [
  ['neutral', '平静'],
  ['whisper', '低语'],
  ['panic', '惊恐'],
  ['serious', '严肃'],
  ['angry', '愤怒'],
  ['sad', '悲伤'],
  ['happy', '开心'],
  ['sarcastic', '吐槽'],
];

const SVG = {
  play: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M4.5 3.5l8 4.5-8 4.5v-9z"/></svg>',
  reroll: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M13.45 5.6A5.5 5.5 0 0 0 3.1 6.5H2a6.5 6.5 0 0 1 12.16-1.6l.84-.84V7.5h-3.44l1.89-1.9zM2.55 10.4a5.5 5.5 0 0 0 10.35-.9H14a6.5 6.5 0 0 1-12.16 1.6l-.84.84V8.5h3.44l-1.89 1.9z"/></svg>',
  eye: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M8 3.5C4.5 3.5 1.8 6 1 8c.8 2 3.5 4.5 7 4.5s6.2-2.5 7-4.5c-.8-2-3.5-4.5-7-4.5zm0 7.3A2.8 2.8 0 1 1 8 5.2a2.8 2.8 0 0 1 0 5.6zm0-4.4a1.6 1.6 0 1 0 0 3.2 1.6 1.6 0 0 0 0-3.2z"/></svg>',
  edit: '<svg viewBox="0 0 16 16" fill="currentColor"><path d="M13.23 1h-1.46L3.52 9.25l-.16.22L1 13.59 2.41 15l4.12-2.36.22-.16L15 4.23V2.77L13.23 1zM2.41 13.59l1.51-3 1.45 1.45-2.96 1.55zm3.83-2.06L4.47 9.76l8-8 1.77 1.77-8 8z"/></svg>',
};

const $ = (id) => document.getElementById(id);

function showToast(msg, ms = 2600) {
  const t = $('toast');
  t.textContent = msg;
  t.classList.add('show');
  clearTimeout(t._timer);
  t._timer = setTimeout(() => t.classList.remove('show'), ms);
}

function showBanner(type, text) {
  const b = $('validationBanner');
  b.className = `bc-status ${type || ''}`;
  b.textContent = text || '';
}

async function apiJson(url, opts = {}) {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  });
  const txt = await res.text();
  let data;
  try {
    data = JSON.parse(txt);
  } catch {
    throw new Error(`HTTP ${res.status}: ${txt.slice(0, 200)}`);
  }
  if (!res.ok) {
    throw new Error(data.detail || data.error || `HTTP ${res.status}`);
  }
  return data;
}

function playAudioUrl(url) {
  const au = $('globalAudio');
  au.src = url + (url.includes('?') ? '&' : '?') + '_t=' + Date.now();
  au.play().catch((e) => showToast('音频播放失败：' + e.message));
}

function openModal(id) { $(id).style.display = 'flex'; }
function closeModal(id) { $(id).style.display = 'none'; }

function syncCodeGutter() {
  const ta = $('rglTextarea');
  const lines = (ta.value || '').split('\n').length;
  let out = '';
  for (let i = 1; i <= lines; i++) out += i + '\n';
  $('codeGutter').textContent = out;
  $('codeGutter').scrollTop = ta.scrollTop;
}

// ---------------------------------------------------------------------------
// Init
// ---------------------------------------------------------------------------

async function init() {
  bindEvents();
  rebuildVdDesc();
  await Promise.all([
    refreshTtsStatus(),
    loadVoices(),
    loadAgentConfig(),
    loadProjectList(),
  ]);
}

async function refreshTtsStatus() {
  const pill = $('ttsBadge');
  const txt = $('ttsBadgeText');
  try {
    const res = await apiJson('/api/tts/status');
    if (res.online) {
      pill.className = 'sb-item clickable online';
      const h = res.health || {};
      const eng = h.active_engine || 'idle';
      const vram = h.vram_allocated_mb != null ? `${Math.round(h.vram_allocated_mb)}MB` : '';
      txt.textContent = `TTS: ${eng}${vram ? ' · ' + vram : ''}`;
    } else {
      pill.className = 'sb-item clickable offline';
      txt.textContent = 'TTS: offline';
    }
  } catch {
    pill.className = 'sb-item clickable offline';
    txt.textContent = 'TTS: offline';
  }
}

async function loadVoices() {
  try {
    const res = await apiJson('/api/voices');
    state.voices = res.voices || [];
    renderVoiceList();
  } catch (e) {
    console.error(e);
  }
}

async function loadProjectList() {
  const res = await apiJson('/api/projects');
  state.projects = res.projects || [];
  const sel = $('projectSelect');
  sel.innerHTML = '';
  for (const p of state.projects) {
    const opt = document.createElement('option');
    opt.value = p.path;
    opt.textContent = `${p.name} (${p.filename})`;
    sel.appendChild(opt);
  }
  if (state.projects.length > 0) {
    await loadProject(state.projects[0].path);
  }
}

async function loadProject(path, keepScript = null) {
  state.currentProjectPath = path;
  const data = await apiJson(`/api/project?path=${encodeURIComponent(path)}`);
  state.projectData = data;
  state.selectedLines.clear();
  updateSelectionUI();

  const scriptNames = Object.keys(data.scripts || {});
  const ssel = $('scriptSelect');
  ssel.innerHTML = '';
  for (const name of scriptNames) {
    const opt = document.createElement('option');
    opt.value = name;
    opt.textContent = name;
    ssel.appendChild(opt);
  }
  if (keepScript && scriptNames.includes(keepScript)) {
    state.currentScriptName = keepScript;
  } else {
    state.currentScriptName = scriptNames[0] || null;
  }
  if (state.currentScriptName) ssel.value = state.currentScriptName;

  $('bcProject').textContent = (data.config && data.config.Name) || path.split(/[\\/]/).pop();
  renderCharList();
  renderMediaGrid();
  renderCurrentScript();
}

// ---------------------------------------------------------------------------
// Left Sidebar Renderers (VS Code Explorer Style)
// ---------------------------------------------------------------------------

function resolveAnimFile(animName) {
  const md = (state.projectData && state.projectData.mediadef) || {};
  const obj = md[animName];
  return (obj && obj.filepath) ? obj.filepath : null;
}

function renderCharList() {
  const container = $('charList');
  const ct = (state.projectData && state.projectData.chartab) || {};
  const keys = Object.keys(ct);
  $('charCountLabel').textContent = String(keys.length);
  container.innerHTML = '';

  for (const key of keys) {
    const c = ct[key];
    const animRef = resolveAnimFile(c.Animation);
    const row = document.createElement('div');
    row.className = 'tree-row';
    const imgHtml = animRef
      ? `<img class="tree-avatar" src="/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(animRef)}" />`
      : `<div class="tree-avatar"></div>`;

    row.innerHTML = `
      ${imgHtml}
      <div class="tree-info">
        <div class="tree-title">${escapeHtml(c.Name)}${c.Subtype && c.Subtype !== 'default' ? `<span class="muted-xs">.${escapeHtml(c.Subtype)}</span>` : ''}</div>
        <div class="tree-sub">${escapeHtml(c.Voice || 'NA')}</div>
      </div>
      <div class="tree-row-actions">
        <button class="icon-btn-sm" data-edit="${escapeAttr(key)}" title="编辑角色音色">${SVG.edit}</button>
      </div>
    `;
    row.querySelector('[data-edit]').onclick = () => openCharModal(c);
    container.appendChild(row);
  }
}

function renderVoiceList() {
  const container = $('voiceList');
  const q = ($('voiceSearch').value || '').trim().toLowerCase();
  container.innerHTML = '';

  const filtered = state.voices.filter((v) => {
    if (!q) return true;
    const hay = `${v.id} ${v.name || ''} ${v.description || ''} ${(v.tags || []).join(' ')}`.toLowerCase();
    return hay.includes(q);
  });

  for (const v of filtered) {
    const row = document.createElement('div');
    row.className = 'tree-row';
    row.innerHTML = `
      <div class="tree-info">
        <div class="tree-title">${escapeHtml(v.name || v.id)} <span class="muted-xs">${escapeHtml(v.id)}</span></div>
        <div class="tree-sub" title="${escapeAttr(v.description || '')}">${escapeHtml(v.description || (v.tags || []).join(', '))}</div>
      </div>
      <div class="tree-row-actions">
        <button class="icon-btn-sm" title="试听原声">${SVG.play}</button>
      </div>
    `;
    row.querySelector('button').onclick = () => playAudioUrl(`/api/voices/${encodeURIComponent(v.id)}/ref`);
    container.appendChild(row);
  }
}

function renderMediaGrid() {
  const grid = $('mediaGrid');
  const md = (state.projectData && state.projectData.mediadef) || {};
  const entries = Object.entries(md).filter(([, v]) => v && v.filepath && /\.(png|jpg|jpeg|webp|gif)$/i.test(v.filepath));
  $('mediaCountLabel').textContent = String(entries.length);
  grid.innerHTML = '';

  for (const [name, obj] of entries) {
    const item = document.createElement('div');
    item.className = 'asset-item';
    const src = `/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(obj.filepath)}`;
    item.innerHTML = `
      <img class="asset-thumb" src="${src}" loading="lazy" />
      <div class="asset-name" title="${escapeAttr(name)}">${escapeHtml(name)}</div>
    `;
    grid.appendChild(item);
  }
}

// ---------------------------------------------------------------------------
// Center Editor: Dense Storyboard + Code Gutter
// ---------------------------------------------------------------------------

function renderCurrentScript() {
  const sname = state.currentScriptName;
  $('bcScript').textContent = sname || '-';
  const sdata = sname && state.projectData?.scripts?.[sname];
  if (!sdata) {
    $('boardRows').innerHTML = '<div class="muted-xs" style="padding:16px;">当前工程无剧本</div>';
    $('rglTextarea').value = '';
    syncCodeGutter();
    $('sbStats').textContent = '0 行';
    return;
  }

  $('rglTextarea').value = sdata.rgl_text || '';
  syncCodeGutter();

  const container = $('boardRows');
  container.innerHTML = '';
  let dialogCount = 0;

  for (const row of sdata.rows || []) {
    if (row.type === 'blank') continue;
    const el = document.createElement('div');
    const isSel = state.selectedLines.has(row.index);
    const tClass = row.type === 'dialog' ? 'dialog' : row.type === 'comment' ? 'comment' : row.type === 'dice' ? 'dice' : 'meta';
    el.className = `sb-row type-${tClass}${isSel ? ' selected' : ''}`;

    if (row.type === 'dialog') {
      dialogCount++;
      const emoOpts = EMOTION_OPTIONS.map(
        ([k, lbl]) => `<option value="${k}" ${row.emotion === k || row.emotion === lbl ? 'selected' : ''}>${lbl}</option>`
      ).join('');
      const hasAudio = Boolean(row.audio_ref);
      const tagHtml = row.pending_tts
        ? `<span class="tag-pill tag-pending">{*}</span>`
        : hasAudio
          ? `<span class="tag-pill tag-dur">${row.duration ?? '?'}s</span>`
          : `<span class="muted-xs">silent</span>`;

      el.innerHTML = `
        <input type="checkbox" class="row-chk" ${isSel ? 'checked' : ''} />
        <span class="row-idx">${row.index}</span>
        <span class="row-speaker" title="${escapeAttr(row.speaker + '.' + row.subtype)}">${escapeHtml(row.speaker)}${row.subtype && row.subtype !== 'default' ? '.' + escapeHtml(row.subtype) : ''}</span>
        <select class="row-emo">${emoOpts}</select>
        <div class="row-text">${escapeHtml(row.content)}</div>
        <div class="row-ops">
          ${tagHtml}
          ${hasAudio ? `<button class="icon-btn-sm btn-play" title="播放本句音频">${SVG.play}</button>` : ''}
          <button class="icon-btn-sm btn-reroll" title="按当前情绪换新 Seed 重抽">${SVG.reroll}</button>
          <button class="icon-btn-sm btn-preview" title="渲染此行 1080p 预览帧">${SVG.eye}</button>
        </div>
      `;

      el.querySelector('.row-chk').onchange = (e) => {
        if (e.target.checked) state.selectedLines.add(row.index);
        else state.selectedLines.delete(row.index);
        el.classList.toggle('selected', e.target.checked);
        updateSelectionUI();
      };

      const playBtn = el.querySelector('.btn-play');
      if (playBtn) {
        playBtn.onclick = () => {
          playAudioUrl(`/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(row.audio_ref)}`);
        };
      }
      el.querySelector('.btn-reroll').onclick = () => rerollSingleLine(row.index, el.querySelector('.row-emo').value);
      el.querySelector('.btn-preview').onclick = () => renderPreviewFrame(row.index);
    } else if (row.type === 'comment') {
      el.innerHTML = `<span class="row-idx">${row.index}</span><div class="row-text" style="color:var(--vsc-comment);"># ${escapeHtml(row.content || '')}</div>`;
    } else if (row.type === 'dice') {
      const ds = Object.values(row.dice_set || {})
        .map((d) => `${d.content}  D${d.dicemax}=${d.face}${d.check != null ? '/' + d.check : ''}`)
        .join('  |  ');
      el.innerHTML = `
        <span class="row-idx">${row.index}</span>
        <span class="tag-pill tag-dice">DICE</span>
        <div class="row-text" style="font-family:var(--font-mono);color:#dcdcaa;">${escapeHtml(ds)}</div>
        <div class="row-ops"><button class="icon-btn-sm btn-preview" title="预览骰子帧">${SVG.eye}</button></div>
      `;
      el.querySelector('.btn-preview').onclick = () => renderPreviewFrame(row.index);
    } else {
      const label = row.type === 'background' ? `<background>: ${row.target}` :
        row.type === 'music' ? `<BGM>: ${row.target}` :
        row.type === 'wait' ? `<wait>: ${row.time}` : `<${row.type}>`;
      el.innerHTML = `<span class="row-idx">${row.index}</span><div class="row-text" style="color:var(--vsc-keyword);">${escapeHtml(label)}</div>`;
    }
    container.appendChild(el);
  }
  $('sbStats').textContent = `${dialogCount} 句台词 · ${(sdata.rows || []).length} 小节`;
}

function updateSelectionUI() {
  const arr = Array.from(state.selectedLines).sort((a, b) => a - b);
  if (arr.length === 0) {
    $('selectionInfo').textContent = '';
    $('btnClearSelect').style.display = 'none';
    $('chatContextBar').textContent = `上下文：整集 (${state.currentScriptName || '-'})`;
  } else {
    $('selectionInfo').textContent = `已选 ${arr.length} 行 (#${arr.join(', #')})`;
    $('btnClearSelect').style.display = 'inline-flex';
    $('chatContextBar').textContent = `上下文：聚焦第 #${arr.join(', #')} 行`;
  }
}

// ---------------------------------------------------------------------------
// Core Operations
// ---------------------------------------------------------------------------

async function renderPreviewFrame(lineIndex = null) {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  $('bottomPanel').classList.remove('hidden');
  $('btnTogglePreview').classList.add('active');
  $('previewMeta').textContent = '渲染中...';
  try {
    const res = await apiJson('/api/preview/frame', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        line_index: lineIndex,
      }),
    });
    if (!res.ok) {
      $('previewMeta').textContent = res.error || '渲染失败';
      showToast(res.error || '预览渲染失败', 3200);
      return;
    }
    $('previewImg').src = `/api/file?path=${encodeURIComponent(res.output_png)}&_t=${Date.now()}`;
    $('previewImg').style.display = 'block';
    $('previewPlaceholder').style.display = 'none';
    $('previewMeta').textContent = `section #${res.section} · frame ${res.frame_index}/${res.total_frames} · ${res.width}x${res.height}`;
  } catch (e) {
    $('previewMeta').textContent = '渲染异常';
    showToast('渲染失败：' + e.message, 3200);
  }
}

async function saveCurrentRgl() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  showBanner('warn', '校验中...');
  try {
    const res = await apiJson('/api/project/script', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        rgl_text: $('rglTextarea').value,
      }),
    });
    if (res.ok) {
      const warn = (res.warnings || []).length ? ` (${res.warnings[0]})` : '';
      showBanner('ok', `校验通过 · ${res.section_count || ''} 小节${warn}`);
      showToast('剧本已保存并校验通过');
      await loadProject(state.currentProjectPath, state.currentScriptName);
    } else {
      showBanner('error', `校验失败: ${(res.errors || [res.error]).join(' | ')}`);
    }
  } catch (e) {
    showBanner('error', '保存失败: ' + e.message);
  }
}

async function rerollSingleLine(lineIndex, emotion) {
  const seed = Math.floor(Math.random() * 90000) + 100;
  showToast(`重抽 #${lineIndex} (${emotion}, seed=${seed})...`, 3500);
  try {
    const res = await apiJson('/api/tts/resynthesize_line', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        line_index: lineIndex,
        emotion,
        seed,
      }),
    });
    if (!res.ok) return showToast('重抽失败：' + (res.error || '未知错误'), 4000);
    showToast(`#${lineIndex} 重抽完成 (${res.duration_sec}s)`);
    await loadProject(state.currentProjectPath, state.currentScriptName);
    playAudioUrl(`/api/file?path=${encodeURIComponent(res.audio_path)}`);
    refreshTtsStatus();
  } catch (e) {
    showToast('重抽失败：' + e.message, 4000);
  }
}

async function synthAllScript() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  const btn = $('btnSynthAll');
  btn.disabled = true;
  showBanner('warn', '批量配音中（按引擎分组）...');
  try {
    const res = await apiJson('/api/tts/synthesize_script', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
      }),
    });
    if (res.ok) {
      showBanner('ok', `批量配音完成 · ${res.audio_dir}`);
      showToast('批量配音完成');
      await loadProject(state.currentProjectPath, state.currentScriptName);
    } else {
      showBanner('error', res.error || '配音失败');
    }
  } catch (e) {
    showBanner('error', '配音失败: ' + e.message);
  } finally {
    btn.disabled = false;
    refreshTtsStatus();
  }
}

async function auditScriptAudio() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  showBanner('warn', '音频质检扫描中...');
  try {
    const res = await apiJson('/api/tts/audit', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        auto_reroll: false,
      }),
    });
    if (!res.ok) return showBanner('error', res.error);
    if (res.flagged_count === 0) {
      showBanner('ok', `质检通过: ${res.checked_lines} 句, 0 异常`);
      showToast(`音频质检通过（${res.checked_lines} 句无异常）`);
    } else {
      const list = res.flagged.map((x) => `#${x.line_index}(${x.issues.join(',')})`).join(' ');
      showBanner('warn', `异常 ${res.flagged_count}/${res.checked_lines}: ${list}`);
      if (confirm(`检测到 ${res.flagged_count} 句音频异常，是否自动换 Seed 重抽修复？`)) {
        const fixRes = await apiJson('/api/tts/audit', {
          method: 'POST',
          body: JSON.stringify({
            project_path: state.currentProjectPath,
            script_name: state.currentScriptName,
            auto_reroll: true,
          }),
        });
        showBanner('ok', `自动重抽完成: ${(fixRes.rerolled || []).length} 句`);
        await loadProject(state.currentProjectPath, state.currentScriptName);
      }
    }
  } catch (e) {
    showBanner('error', '质检异常: ' + e.message);
  }
}

async function exportMp4() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  const btn = $('btnExportMp4');
  btn.disabled = true;
  showBanner('warn', '正在混音并导出 1080p MP4...');
  try {
    const res = await apiJson('/api/export/mp4', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
      }),
    });
    if (res.ok) {
      const mb = (res.size_bytes / 1048576).toFixed(1);
      showBanner('ok', `MP4 导出完成 · ${res.resolution} · ${res.duration_sec}s · ${mb}MB`);
      showToast(`已导出：${res.mp4_path}`, 4500);
    } else {
      showBanner('error', res.error || '导出失败');
    }
  } catch (e) {
    showBanner('error', '导出失败: ' + e.message);
  } finally {
    btn.disabled = false;
  }
}

// ---------------------------------------------------------------------------
// Modals & Copilot
// ---------------------------------------------------------------------------

function openCharModal(charObj) {
  $('mcTitle').textContent = `编辑角色：${charObj.Name}.${charObj.Subtype || 'default'}`;
  $('mcName').value = charObj.Name;
  $('mcSubtype').value = charObj.Subtype || 'default';
  const sel = $('mcVoice');
  sel.innerHTML = '';
  for (const v of state.voices) {
    const opt = document.createElement('option');
    opt.value = v.id;
    opt.textContent = `${v.name || v.id} (${v.id})`;
    sel.appendChild(opt);
  }
  const rawV = String(charObj.Voice || '');
  let eng = 'qwen3', vid = '', emo = 'neutral';
  if (rawV.startsWith('Local::')) {
    const parts = rawV.slice(7).split(':');
    if (parts.length >= 2) { eng = parts[0]; vid = parts[1]; emo = parts[2] || 'neutral'; }
  }
  if (vid) sel.value = vid;
  $('mcEngine').value = eng;
  $('mcEmotion').value = emo;
  const sr = Number(charObj.SpeechRate || 0);
  const spd = sr >= 0 ? 1 + (sr / 500) : 1 + (sr / 1000);
  $('mcSpeed').value = spd.toFixed(2);
  $('mcSpeedVal').textContent = spd.toFixed(2) + 'x';
  openModal('modalChar');
}

async function saveCharModal() {
  try {
    const res = await apiJson('/api/project/character', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        name: $('mcName').value,
        subtype: $('mcSubtype').value,
        voice_id: $('mcVoice').value,
        engine: $('mcEngine').value,
        emotion: $('mcEmotion').value,
        speed: parseFloat($('mcSpeed').value),
      }),
    });
    if (res.ok) {
      closeModal('modalChar');
      showToast('角色音色配置已保存');
      await loadProject(state.currentProjectPath, state.currentScriptName);
    } else {
      showToast('保存失败：' + res.error);
    }
  } catch (e) {
    showToast('保存失败：' + e.message);
  }
}

function rebuildVdDesc() {
  const gMap = { female: '女性', male: '男性', neutral: '中性' };
  $('vdDesc').value = `${$('vdAge').value}${gMap[$('vdGender').value] || '中性'}声音，音色${$('vdTimbre').value}，带着${$('vdMood').value}的语气底色，吐字清晰自然。`;
}

async function submitVoiceDesign(saveToLibrary) {
  const st = $('vdStatus');
  st.textContent = saveToLibrary ? '生成并入库中（约 10~20 秒）...' : '生成试听中...';
  $('btnVdPreview').disabled = true;
  $('btnVdSave').disabled = true;
  try {
    const payload = {
      voice_id: $('vdId').value.trim() || 'preview_tmp',
      name: $('vdName').value.trim() || $('vdId').value.trim(),
      description: $('vdDesc').value.trim(),
      sample_text: $('vdSample').value.trim(),
      language: $('vdLang').value,
      default_engine: $('vdEngine').value,
      gender: $('vdGender').value,
      tags: ['自定义', '捏脸台'],
      seed: parseInt($('vdSeed').value || '42', 10),
      temperature: parseFloat($('vdTemp').value || '0.9'),
      top_p: 1.0,
      repetition_penalty: 1.05,
      save_to_library: saveToLibrary,
    };
    const res = await fetch('/api/voices/design', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error((await res.text()).slice(0, 200));
    if (saveToLibrary) {
      st.textContent = '已保存到音色库';
      await loadVoices();
      playAudioUrl(`/api/voices/${encodeURIComponent(payload.voice_id)}/ref`);
      showToast(`新音色 ${payload.name} 已入库`);
      setTimeout(() => closeModal('modalDesign'), 500);
    } else {
      const blob = await res.blob();
      const au = $('globalAudio');
      au.src = URL.createObjectURL(blob);
      au.play();
      st.textContent = '试听播放中，不满意可换种子再抽';
    }
  } catch (e) {
    st.textContent = '失败：' + e.message;
  } finally {
    $('btnVdPreview').disabled = false;
    $('btnVdSave').disabled = false;
  }
}

async function runParseLog() {
  const raw = $('rawLogInput').value.trim();
  if (!raw) return showToast('请先粘贴原始跑团 Log');
  try {
    const res = await apiJson('/api/log/parse', {
      method: 'POST',
      body: JSON.stringify({
        raw_text: raw,
        add_tts_marker: $('chkLogTts').checked,
        split_long_lines: $('chkLogSplit').checked,
      }),
    });
    $('parsedLogOutput').value = res.rgl_text || '';
    const c = res.counts || {};
    $('parsedLogMeta').textContent = `台词 ${c.dialogue_lines} | 骰子动画 ${c.dice_animations} | 注释OOC ${c.ooc_commented} | 注释骰娘 ${c.dice_text_commented} | 角色: ${Object.keys(res.speakers || {}).join(', ')}`;
  } catch (e) {
    showToast('解析失败：' + e.message);
  }
}

async function loadAgentConfig() {
  try {
    const res = await apiJson('/api/agent/config');
    const c = res.config || {};
    $('agBaseUrl').value = c.base_url || '';
    $('agModel').value = c.model || '';
    $('agApiKey').value = '';
    $('agKeyHint').textContent = c.has_api_key ? `已保存 API Key：${c.api_key_masked}` : '未配置 API Key（本地 Ollama 无需 Key）';
    $('agentModelBadge').textContent = c.model || '未配置';
  } catch {}
}

async function saveAgentConfigModal() {
  try {
    await apiJson('/api/agent/config', {
      method: 'POST',
      body: JSON.stringify({
        base_url: $('agBaseUrl').value.trim(),
        model: $('agModel').value.trim(),
        api_key: $('agApiKey').value.trim(),
      }),
    });
    await loadAgentConfig();
    closeModal('modalAgent');
    showToast('AI 模型配置已保存');
  } catch (e) {
    showToast('保存失败：' + e.message);
  }
}

function appendChatMessage(role, text, toolTrace = []) {
  const box = $('chatMessages');
  const div = document.createElement('div');
  div.className = `chat-entry ${role}`;
  let traceHtml = '';
  if (toolTrace && toolTrace.length > 0) {
    traceHtml = `<div class="tool-trace">${toolTrace
      .map((t) => `<div class="tool-pill ${t.ok ? 'ok' : 'err'}">${escapeHtml(t.tool)}(${escapeHtml(JSON.stringify(t.args)).slice(0, 60)})</div>`)
      .join('')}</div>`;
  }
  div.innerHTML = `
    <div class="chat-head">${role === 'user' ? '你' : 'AI 导演'}</div>
    <div class="chat-content">${escapeHtml(text)}</div>
    ${traceHtml}
  `;
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
}

async function sendChatMessage(overrideText = null) {
  const input = $('chatInput');
  const text = (overrideText !== null ? overrideText : input.value).trim();
  if (!text) return;
  if (overrideText === null) input.value = '';

  state.chatHistory.push({ role: 'user', content: text });
  appendChatMessage('user', text);

  const btn = $('btnSendChat');
  btn.disabled = true;
  btn.textContent = '思考中...';

  try {
    const res = await apiJson('/api/agent/chat', {
      method: 'POST',
      body: JSON.stringify({
        messages: state.chatHistory,
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        selected_lines: Array.from(state.selectedLines).sort((a, b) => a - b),
      }),
    });
    if (!res.ok) {
      appendChatMessage('assistant', res.error || '调用失败', res.tool_trace || []);
      return;
    }
    state.chatHistory.push({ role: 'assistant', content: res.reply || '' });
    appendChatMessage('assistant', res.reply || '已完成', res.tool_trace || []);

    if (res.project_mutated && state.currentProjectPath) {
      await loadProject(state.currentProjectPath, state.currentScriptName);
      showToast('AI 导演已更新工程');
    }
    if (res.latest_preview_png) {
      $('bottomPanel').classList.remove('hidden');
      $('previewImg').src = `/api/file?path=${encodeURIComponent(res.latest_preview_png)}&_t=${Date.now()}`;
      $('previewImg').style.display = 'block';
      $('previewPlaceholder').style.display = 'none';
    }
  } catch (e) {
    appendChatMessage('assistant', '请求失败：' + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '发送';
  }
}

// ---------------------------------------------------------------------------
// Events & Shortcuts
// ---------------------------------------------------------------------------

function bindEvents() {
  $('projectSelect').onchange = (e) => loadProject(e.target.value);
  $('scriptSelect').onchange = (e) => {
    state.currentScriptName = e.target.value;
    state.selectedLines.clear();
    updateSelectionUI();
    renderCurrentScript();
  };
  $('ttsBadge').onclick = refreshTtsStatus;
  $('btnRefreshProject').onclick = () => loadProject(state.currentProjectPath, state.currentScriptName);
  $('voiceSearch').oninput = renderVoiceList;

  // Activity bar (click active tab again to collapse sidebar, just like VS Code!)
  document.querySelectorAll('.ab-btn[data-side]').forEach((btn) => {
    btn.onclick = () => {
      const target = btn.dataset.side;
      const sb = $('sidebar');
      if (state.activeSide === target && !sb.classList.contains('hidden')) {
        sb.classList.add('hidden');
        btn.classList.remove('active');
        return;
      }
      sb.classList.remove('hidden');
      state.activeSide = target;
      document.querySelectorAll('.ab-btn[data-side]').forEach((b) => b.classList.toggle('active', b.dataset.side === target));
      document.querySelectorAll('.side-panel').forEach((p) => p.classList.toggle('active', p.id === 'side-' + target));
    };
  });

  // Panel toggles
  $('btnTogglePreview').onclick = () => {
    const hidden = $('bottomPanel').classList.toggle('hidden');
    $('btnTogglePreview').classList.toggle('active', !hidden);
  };
  $('btnClosePreview').onclick = () => {
    $('bottomPanel').classList.add('hidden');
    $('btnTogglePreview').classList.remove('active');
  };
  $('btnToggleCopilot').onclick = () => {
    const hidden = $('copilotPane').classList.toggle('hidden');
    $('btnToggleCopilot').classList.toggle('active', !hidden);
  };

  // Editor tabs
  $('btnViewBoard').onclick = () => {
    $('btnViewBoard').classList.add('active');
    $('btnViewCode').classList.remove('active');
    $('boardView').style.display = 'block';
    $('codeView').style.display = 'none';
  };
  $('btnViewCode').onclick = () => {
    $('btnViewCode').classList.add('active');
    $('btnViewBoard').classList.remove('active');
    $('boardView').style.display = 'none';
    $('codeView').style.display = 'flex';
    syncCodeGutter();
  };

  $('rglTextarea').oninput = syncCodeGutter;
  $('rglTextarea').onscroll = () => ($('codeGutter').scrollTop = $('rglTextarea').scrollTop);

  // Ctrl+S shortcut to save script
  window.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') {
      e.preventDefault();
      saveCurrentRgl();
    }
  });

  $('btnClearSelect').onclick = () => {
    state.selectedLines.clear();
    updateSelectionUI();
    renderCurrentScript();
  };
  $('btnRenderCurrent').onclick = () => {
    const first = Array.from(state.selectedLines).sort((a, b) => a - b)[0] ?? null;
    renderPreviewFrame(first);
  };

  $('btnSaveRgl').onclick = saveCurrentRgl;
  $('btnSynthAll').onclick = synthAllScript;
  $('btnAuditAudio').onclick = auditScriptAudio;
  $('btnExportMp4').onclick = exportMp4;

  // Modals
  document.querySelectorAll('[data-close]').forEach((el) => {
    el.onclick = () => closeModal(el.dataset.close);
  });
  $('btnImportLog').onclick = () => openModal('modalLog');
  $('btnRunParseLog').onclick = runParseLog;
  $('btnApplyParsedLog').onclick = () => {
    const txt = $('parsedLogOutput').value.trim();
    if (!txt) return showToast('请先点击「解析为 RGL」');
    $('rglTextarea').value = txt;
    syncCodeGutter();
    closeModal('modalLog');
    $('btnViewCode').click();
    showToast('已写入源码编辑器，按 Ctrl+S 保存并校验');
  };

  $('btnOpenDesign').onclick = () => openModal('modalDesign');
  ['vdGender', 'vdAge', 'vdTimbre', 'vdMood'].forEach((id) => ($(id).onchange = rebuildVdDesc));
  $('vdTemp').oninput = (e) => ($('vdTempVal').textContent = parseFloat(e.target.value).toFixed(2));
  $('btnVdRandSeed').onclick = () => ($('vdSeed').value = Math.floor(Math.random() * 99999) + 1);
  $('btnVdPreview').onclick = () => submitVoiceDesign(false);
  $('btnVdSave').onclick = () => submitVoiceDesign(true);

  $('mcSpeed').oninput = (e) => ($('mcSpeedVal').textContent = parseFloat(e.target.value).toFixed(2) + 'x');
  $('btnMcSave').onclick = saveCharModal;

  const openAgentModal = () => { loadAgentConfig(); openModal('modalAgent'); };
  $('btnAgentSettings').onclick = openAgentModal;
  $('btnAgentSettingsAb').onclick = openAgentModal;
  $('btnAgSave').onclick = saveAgentConfigModal;
  $('btnSendChat').onclick = () => sendChatMessage();
  $('btnClearChat').onclick = () => {
    state.chatHistory = [];
    $('chatMessages').innerHTML = '';
  };
  $('chatInput').onkeydown = (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') sendChatMessage();
  };
  document.querySelectorAll('.chip').forEach((ch) => {
    ch.onclick = () => sendChatMessage(ch.dataset.prompt);
  });
}

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}
function escapeAttr(s) { return escapeHtml(s).replace(/'/g, '&#39;'); }

window.addEventListener('DOMContentLoaded', init);
