// TRPG-Replay Studio Web IDE Frontend Logic (Zero-build pure ES JS)

const state = {
  projects: [],
  currentProjectPath: null,
  projectData: null,
  currentScriptName: null,
  voices: [],
  selectedLines: new Set(),
  chatHistory: [],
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
  if (!text) {
    b.style.display = 'none';
    return;
  }
  b.className = `banner ${type}`;
  b.textContent = text;
  b.style.display = 'block';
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
  au.play().catch((e) => showToast('播放音频失败：' + e.message));
}

function openModal(id) { $(id).style.display = 'flex'; }
function closeModal(id) { $(id).style.display = 'none'; }

// ---------------------------------------------------------------------------
// Init & Polling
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
      pill.className = 'status-pill online';
      const h = res.health || {};
      const eng = h.active_engine || '待机';
      const vram = h.vram_allocated_mb != null ? `${Math.round(h.vram_allocated_mb)}MB` : '';
      txt.textContent = `TTS 在线 · ${eng}${vram ? ' · ' + vram : ''}`;
    } else {
      pill.className = 'status-pill offline';
      txt.textContent = 'TTS 离线（点击重试）';
    }
  } catch {
    pill.className = 'status-pill offline';
    txt.textContent = 'TTS 离线';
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

  renderCharList();
  renderMediaGrid();
  renderCurrentScript();
}

// ---------------------------------------------------------------------------
// Left Pane Renderers
// ---------------------------------------------------------------------------

function resolveAnimFile(animName) {
  const md = (state.projectData && state.projectData.mediadef) || {};
  const obj = md[animName];
  if (obj && obj.filepath) return obj.filepath;
  return null;
}

function renderCharList() {
  const container = $('charList');
  const ct = (state.projectData && state.projectData.chartab) || {};
  const keys = Object.keys(ct);
  $('charCountLabel').textContent = `${keys.length} 个角色/差分`;
  container.innerHTML = '';

  for (const key of keys) {
    const c = ct[key];
    const animRef = resolveAnimFile(c.Animation);
    const card = document.createElement('div');
    card.className = 'item-card';

    const imgHtml = animRef
      ? `<img class="char-avatar" src="/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(animRef)}" />`
      : `<div class="char-avatar" style="display:flex;align-items:center;justify-content:center;color:#7b88a1;font-size:11px;">无图</div>`;

    card.innerHTML = `
      ${imgHtml}
      <div class="item-info">
        <div class="item-title">${escapeHtml(c.Name)}${c.Subtype && c.Subtype !== 'default' ? ` <span class="muted">.${escapeHtml(c.Subtype)}</span>` : ''}</div>
        <div class="item-sub">${escapeHtml(c.Voice || 'NA')}</div>
      </div>
      <button class="btn-mini" data-edit-char="${escapeAttr(key)}">配置</button>
    `;
    card.querySelector('[data-edit-char]').onclick = () => openCharModal(c);
    container.appendChild(card);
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
    const card = document.createElement('div');
    card.className = 'item-card';
    card.style.alignItems = 'flex-start';
    card.innerHTML = `
      <div class="item-info">
        <div class="item-title">${escapeHtml(v.name || v.id)} <span class="muted" style="font-weight:400;">(${escapeHtml(v.id)})</span></div>
        <div class="item-desc">${escapeHtml(v.description || '')}</div>
        <div class="item-sub">${(v.tags || []).map((t) => '#' + escapeHtml(t)).join(' ')}</div>
      </div>
      <button class="btn-mini" title="试听原声">▶</button>
    `;
    card.querySelector('button').onclick = () => playAudioUrl(`/api/voices/${encodeURIComponent(v.id)}/ref`);
    container.appendChild(card);
  }
}

function renderMediaGrid() {
  const grid = $('mediaGrid');
  const md = (state.projectData && state.projectData.mediadef) || {};
  const entries = Object.entries(md).filter(([, v]) => v && v.filepath && /\.(png|jpg|jpeg|webp|gif)$/i.test(v.filepath));
  $('mediaCountLabel').textContent = `${entries.length} 个图像素材`;
  grid.innerHTML = '';

  for (const [name, obj] of entries) {
    const card = document.createElement('div');
    card.className = 'media-card';
    const src = `/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(obj.filepath)}`;
    card.innerHTML = `
      <img class="media-thumb" src="${src}" loading="lazy" />
      <div class="media-name" title="${escapeAttr(name)}">${escapeHtml(name)}</div>
    `;
    grid.appendChild(card);
  }
}

// ---------------------------------------------------------------------------
// Center Pane: Storyboard & RGL Code
// ---------------------------------------------------------------------------

function renderCurrentScript() {
  const sname = state.currentScriptName;
  const sdata = sname && state.projectData?.scripts?.[sname];
  if (!sdata) {
    $('boardRows').innerHTML = '<div class="muted" style="padding:16px;">当前工程没有剧本。</div>';
    $('rglTextarea').value = '';
    return;
  }

  $('rglTextarea').value = sdata.rgl_text || '';
  const container = $('boardRows');
  container.innerHTML = '';

  for (const row of sdata.rows || []) {
    if (row.type === 'blank') continue;
    const card = document.createElement('div');
    const isSel = state.selectedLines.has(row.index);
    card.className = `row-card type-${row.type === 'dialog' ? 'dialog' : row.type === 'comment' ? 'comment' : row.type === 'dice' ? 'dice' : 'meta'}${isSel ? ' selected' : ''}`;

    if (row.type === 'dialog') {
      const emoOpts = EMOTION_OPTIONS.map(
        ([k, lbl]) => `<option value="${k}" ${row.emotion === k || row.emotion === lbl ? 'selected' : ''}>${lbl}</option>`
      ).join('');
      const hasAudio = Boolean(row.audio_ref);
      const badgeHtml = row.pending_tts
        ? `<span class="badge-pending">待合成</span>`
        : hasAudio
          ? `<span class="badge-dur">${row.duration ?? '?'}s</span>`
          : `<span class="muted" style="font-size:10px;">无配音</span>`;

      card.innerHTML = `
        <input type="checkbox" class="row-chk" ${isSel ? 'checked' : ''} />
        <span class="row-idx">#${row.index}</span>
        <span class="row-speaker" title="${escapeAttr(row.speaker + '.' + row.subtype)}">${escapeHtml(row.speaker)}${row.subtype && row.subtype !== 'default' ? '.' + escapeHtml(row.subtype) : ''}</span>
        <select class="row-emo">${emoOpts}</select>
        <div class="row-text">${escapeHtml(row.content)}</div>
        <div class="row-ops">
          ${badgeHtml}
          ${hasAudio ? `<button class="btn-mini btn-play" title="播放本句语音">▶</button>` : ''}
          <button class="btn-mini btn-reroll" title="按当前情绪换新 Seed 单句重抽">🎲</button>
          <button class="btn-mini btn-preview" title="渲染此行 1080p 预览帧">👁️</button>
        </div>
      `;

      card.querySelector('.row-chk').onchange = (e) => {
        if (e.target.checked) state.selectedLines.add(row.index);
        else state.selectedLines.delete(row.index);
        card.classList.toggle('selected', e.target.checked);
        updateSelectionUI();
      };

      const playBtn = card.querySelector('.btn-play');
      if (playBtn) {
        playBtn.onclick = () => {
          const url = `/api/media?project_path=${encodeURIComponent(state.currentProjectPath)}&ref=${encodeURIComponent(row.audio_ref)}`;
          playAudioUrl(url);
        };
      }

      card.querySelector('.btn-reroll').onclick = async () => {
        const newEmo = card.querySelector('.row-emo').value;
        await rerollSingleLine(row.index, newEmo);
      };

      card.querySelector('.btn-preview').onclick = () => renderPreviewFrame(row.index);
    } else if (row.type === 'comment') {
      card.innerHTML = `
        <span class="row-idx">#${row.index}</span>
        <div class="row-text"># ${escapeHtml(row.content || '')}</div>
      `;
    } else if (row.type === 'dice') {
      const ds = Object.values(row.dice_set || {})
        .map((d) => `${d.content}: D${d.dicemax}=${d.face}${d.check != null ? '/' + d.check : ''}`)
        .join(' | ');
      card.innerHTML = `
        <span class="row-idx">#${row.index}</span>
        <span class="row-speaker" style="color:#fcd34d;">🎲 骰子动画</span>
        <div class="row-text">${escapeHtml(ds)}</div>
        <button class="btn-mini btn-preview">👁️</button>
      `;
      card.querySelector('.btn-preview').onclick = () => renderPreviewFrame(row.index);
    } else {
      const label = row.type === 'background' ? `🖼️ 切换背景：${row.target}` :
        row.type === 'music' ? `🎵 BGM：${row.target}` :
        row.type === 'wait' ? `⏱️ 停顿 ${row.time} 帧` : `${row.type}`;
      card.innerHTML = `
        <span class="row-idx">#${row.index}</span>
        <div class="row-text" style="color:#67e8f9;">${escapeHtml(label)}</div>
      `;
    }
    container.appendChild(card);
  }
}

function updateSelectionUI() {
  const arr = Array.from(state.selectedLines).sort((a, b) => a - b);
  if (arr.length === 0) {
    $('selectionInfo').textContent = '未选中台词';
    $('btnClearSelect').style.display = 'none';
    $('chatContextBar').textContent = `当前上下文：整集剧本 (${state.currentScriptName || '-'})`;
  } else {
    $('selectionInfo').textContent = `已选中 ${arr.length} 行：#${arr.join(', #')}`;
    $('btnClearSelect').style.display = 'inline-block';
    $('chatContextBar').textContent = `当前上下文：已聚焦第 #${arr.join(', #')} 行（发指令给 AI 将优先处理这些行）`;
  }
}

// ---------------------------------------------------------------------------
// Actions: Preview, Save, Synth, Reroll, Audit, Export
// ---------------------------------------------------------------------------

async function renderPreviewFrame(lineIndex = null) {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  $('previewMeta').textContent = '正在渲染 1080p 预览帧...';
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
      $('previewMeta').textContent = '渲染提示：' + (res.error || '失败');
      showToast(res.error || '预览渲染失败', 3500);
      return;
    }
    const imgUrl = `/api/file?path=${encodeURIComponent(res.output_png)}&_t=${Date.now()}`;
    $('previewImg').src = imgUrl;
    $('previewImg').style.display = 'block';
    $('previewPlaceholder').style.display = 'none';
    $('previewMeta').textContent = `小节 #${res.section} · 第 ${res.frame_index}/${res.total_frames} 帧 · ${res.width}x${res.height}`;
  } catch (e) {
    $('previewMeta').textContent = '渲染异常';
    showToast('渲染失败：' + e.message, 3500);
  }
}

async function saveCurrentRgl() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  const rglText = $('rglTextarea').value;
  showBanner('warn', '正在保存并校验 RGL 剧本...');
  try {
    const res = await apiJson('/api/project/script', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        rgl_text: rglText,
      }),
    });
    if (res.ok) {
      const warnText = (res.warnings || []).length ? `（提示：${res.warnings[0]}）` : '';
      showBanner('ok', `✅ 保存并校验通过！共 ${res.section_count || ''} 个小节 ${warnText}`);
      await loadProject(state.currentProjectPath, state.currentScriptName);
    } else {
      showBanner('error', `❌ 校验失败：${(res.errors || [res.error]).join(' | ')}`);
    }
  } catch (e) {
    showBanner('error', '保存失败：' + e.message);
  }
}

async function rerollSingleLine(lineIndex, emotion) {
  const seed = Math.floor(Math.random() * 90000) + 100;
  showToast(`正在重抽第 #${lineIndex} 行（情绪=${emotion}, seed=${seed}）...`, 4000);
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
    if (!res.ok) {
      showToast('重抽失败：' + (res.error || '未知错误'), 4000);
      return;
    }
    showToast(`✅ 第 #${lineIndex} 行重抽完成（${res.duration_sec}s）`);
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
  btn.textContent = '⏳ 正在批量配音...';
  showBanner('warn', '正在调用本地双引擎 TTS 批量合成（按引擎分组，请稍候）...');
  try {
    const res = await apiJson('/api/tts/synthesize_script', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
      }),
    });
    if (res.ok) {
      showBanner('ok', `✅ 批量配音完成！音频目录：${res.audio_dir}`);
      await loadProject(state.currentProjectPath, state.currentScriptName);
    } else {
      showBanner('error', '❌ 批量配音失败：' + (res.error || '请检查本地 TTS 服务'));
    }
  } catch (e) {
    showBanner('error', '❌ 批量配音失败：' + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '🎙️ 批量配音';
    refreshTtsStatus();
  }
}

async function auditScriptAudio() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  showBanner('warn', '正在扫描所有已合成音频的语速、静音与峰值...');
  try {
    const res = await apiJson('/api/tts/audit', {
      method: 'POST',
      body: JSON.stringify({
        project_path: state.currentProjectPath,
        script_name: state.currentScriptName,
        auto_reroll: false,
      }),
    });
    if (!res.ok) {
      showBanner('error', '质检失败：' + res.error);
      return;
    }
    if (res.flagged_count === 0) {
      showBanner('ok', `✅ 音频质检通过！共检查 ${res.checked_lines} 句台词，0 异常。`);
    } else {
      const idxList = res.flagged.map((x) => `#${x.line_index}(${x.issues.join(',')})`).join('；');
      showBanner('warn', `⚠️ 发现 ${res.flagged_count}/${res.checked_lines} 句异常：${idxList}`);
      if (confirm(`发现 ${res.flagged_count} 句音频存在异常，是否立刻自动换 Seed 重抽修复？`)) {
        const fixRes = await apiJson('/api/tts/audit', {
          method: 'POST',
          body: JSON.stringify({
            project_path: state.currentProjectPath,
            script_name: state.currentScriptName,
            auto_reroll: true,
          }),
        });
        showBanner('ok', `✅ 自动重抽执行完毕：共处理 ${(fixRes.rerolled || []).length} 句。`);
        await loadProject(state.currentProjectPath, state.currentScriptName);
      }
    }
  } catch (e) {
    showBanner('error', '质检异常：' + e.message);
  }
}

async function exportMp4() {
  if (!state.currentProjectPath || !state.currentScriptName) return;
  const btn = $('btnExportMp4');
  btn.disabled = true;
  btn.textContent = '⏳ 导出 MP4 中...';
  showBanner('warn', '正在混音并渲染 1080p MP4 视频（约 15~40 秒）...');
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
      showBanner('ok', `🎬 MP4 导出成功！${res.resolution} · ${res.duration_sec}s · ${mb}MB · 文件：${res.mp4_path}`);
    } else {
      showBanner('error', '❌ 导出失败：' + (res.error || '未知错误'));
    }
  } catch (e) {
    showBanner('error', '❌ 导出失败：' + e.message);
  } finally {
    btn.disabled = false;
    btn.textContent = '🎬 导出 MP4';
  }
}

// ---------------------------------------------------------------------------
// Modals: Character Edit, Voice Design, Log Parser, Agent Config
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
  // Parse Local::engine:voice:emotion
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
      showToast('✅ 角色音色配置已保存');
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
  const g = gMap[$('vdGender').value] || '中性';
  const age = $('vdAge').value;
  const timbre = $('vdTimbre').value;
  const mood = $('vdMood').value;
  $('vdDesc').value = `${age}${g}声音，音色${timbre}，带着${mood}的语气底色，吐字清晰自然。`;
}

async function submitVoiceDesign(saveToLibrary) {
  const st = $('vdStatus');
  st.textContent = saveToLibrary ? '正在生成并保存到音色库，请稍候（约 10~20 秒）...' : '正在抽卡试听，请稍候...';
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
    if (!res.ok) {
      const errTxt = await res.text();
      throw new Error(errTxt.slice(0, 200));
    }
    if (saveToLibrary) {
      st.textContent = '✅ 已保存到音色库！';
      await loadVoices();
      playAudioUrl(`/api/voices/${encodeURIComponent(payload.voice_id)}/ref`);
      showToast(`✅ 新音色 ${payload.name} 已入库`);
      setTimeout(() => closeModal('modalDesign'), 600);
    } else {
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const au = $('globalAudio');
      au.src = url;
      au.play();
      st.textContent = '▶ 试听播放中！不满意可点 🎲 换种子再抽。';
    }
  } catch (e) {
    st.textContent = '❌ 失败：' + e.message;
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
    $('parsedLogMeta').textContent = `解析完成：台词 ${c.dialogue_lines} 句 | 骰子动画 ${c.dice_animations} 个 | 注释场外 ${c.ooc_commented} 条 | 注释骰娘原话 ${c.dice_text_commented} 条 | 角色：${Object.keys(res.speakers || {}).join('、')}`;
  } catch (e) {
    showToast('解析失败：' + e.message);
  }
}

// ---------------------------------------------------------------------------
// Right Pane: AI Director Copilot
// ---------------------------------------------------------------------------

async function loadAgentConfig() {
  try {
    const res = await apiJson('/api/agent/config');
    const c = res.config || {};
    $('agBaseUrl').value = c.base_url || '';
    $('agModel').value = c.model || '';
    $('agApiKey').value = '';
    $('agKeyHint').textContent = c.has_api_key ? `当前已保存 API Key：${c.api_key_masked}` : '尚未配置 API Key（本地 Ollama 无需 Key）';
    $('agentModelBadge').textContent = c.model ? `${c.model}${c.has_api_key ? ' · 已就绪' : ''}` : '未配置模型 API';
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
    showToast('✅ AI 导演模型配置已保存');
  } catch (e) {
    showToast('保存失败：' + e.message);
  }
}

function appendChatMessage(role, text, toolTrace = []) {
  const box = $('chatMessages');
  const div = document.createElement('div');
  div.className = `chat-msg ${role}`;
  let traceHtml = '';
  if (toolTrace && toolTrace.length > 0) {
    traceHtml = `<div class="tool-trace">${toolTrace
      .map((t) => `<div class="tool-pill ${t.ok ? 'ok' : 'err'}">⚡ ${escapeHtml(t.tool)}(${escapeHtml(JSON.stringify(t.args)).slice(0, 70)})</div>`)
      .join('')}</div>`;
  }
  div.innerHTML = `
    <div class="msg-role">${role === 'user' ? '你' : 'AI 导演'}</div>
    <div class="msg-body">${escapeHtml(text)}</div>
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
      appendChatMessage('assistant', `⚠️ ${res.error || '调用失败'}`, res.tool_trace || []);
      return;
    }
    state.chatHistory.push({ role: 'assistant', content: res.reply || '' });
    appendChatMessage('assistant', res.reply || '（已完成）', res.tool_trace || []);

    if (res.project_mutated && state.currentProjectPath) {
      await loadProject(state.currentProjectPath, state.currentScriptName);
      showToast('✨ AI 导演已更新工程，视图已自动刷新');
    }
    if (res.latest_preview_png) {
      $('previewImg').src = `/api/file?path=${encodeURIComponent(res.latest_preview_png)}&_t=${Date.now()}`;
      $('previewImg').style.display = 'block';
      $('previewPlaceholder').style.display = 'none';
    }
  } catch (e) {
    appendChatMessage('assistant', `⚠️ 请求失败：${e.message}`);
  } finally {
    btn.disabled = false;
    btn.textContent = '发送指令 ↵';
  }
}

// ---------------------------------------------------------------------------
// Events & Utilities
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

  // Left tabs
  document.querySelectorAll('.tab-btn').forEach((btn) => {
    btn.onclick = () => {
      document.querySelectorAll('.tab-btn').forEach((b) => b.classList.remove('active'));
      document.querySelectorAll('.tab-panel').forEach((p) => p.classList.remove('active'));
      btn.classList.add('active');
      $('tab-' + btn.dataset.tab).classList.add('active');
    };
  });

  // View switch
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
  };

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
    if (!txt) return showToast('请先点击「⚡ 解析为 RGL」');
    $('rglTextarea').value = txt;
    closeModal('modalLog');
    $('btnViewCode').click();
    showToast('已填入 RGL 编辑器，点击「💾 保存并校验剧本」即可生效');
  };

  $('btnOpenDesign').onclick = () => openModal('modalDesign');
  ['vdGender', 'vdAge', 'vdTimbre', 'vdMood'].forEach((id) => {
    $(id).onchange = rebuildVdDesc;
  });
  $('vdTemp').oninput = (e) => ($('vdTempVal').textContent = parseFloat(e.target.value).toFixed(2));
  $('btnVdRandSeed').onclick = () => ($('vdSeed').value = Math.floor(Math.random() * 99999) + 1);
  $('btnVdPreview').onclick = () => submitVoiceDesign(false);
  $('btnVdSave').onclick = () => submitVoiceDesign(true);

  $('mcSpeed').oninput = (e) => ($('mcSpeedVal').textContent = parseFloat(e.target.value).toFixed(2) + 'x');
  $('btnMcSave').onclick = saveCharModal;

  $('btnAgentSettings').onclick = () => { loadAgentConfig(); openModal('modalAgent'); };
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
