/* Money Clip Studio — Full NLE Frontend Architecture
 * Separation of concerns:
 * 1. EditorState & Undo/Redo + Auto-Save
 * 2. Video Preview Engine (multi-segment HTML5 playback + WYSIWYG overlay)
 * 3. Multitrack Timeline Engine (V1, V2, S1, A1, T1, Zoom, Scrub, Drag Trim)
 * 4. Subtitle & Preset Manager
 * 5. Audio, Graphics & Export Controller
 */

const SUBTITLE_PRESETS = {
  bold_viral: { font: 'Arial', font_size: 78, color: '#FFFFFF', highlight_color: '#FFE600', outline_color: '#000000', outline_width: 9, shadow: 4, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
  modern: { font: 'DejaVu Sans', font_size: 70, color: '#FFFFFF', highlight_color: '#38BDF8', outline_color: '#1E293B', outline_width: 6, shadow: 3, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
  minimal: { font: 'DejaVu Sans', font_size: 60, color: '#E2E8F0', highlight_color: '#FFFFFF', outline_color: '#000000', outline_width: 4, shadow: 2, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'fade' },
  cinematic: { font: 'DejaVu Serif', font_size: 64, color: '#F8FAFC', highlight_color: '#E5C378', outline_color: '#000000', outline_width: 5, shadow: 4, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'fade' },
  karaoke: { font: 'Arial', font_size: 74, color: '#FFFFFF', highlight_color: '#00FF66', outline_color: '#000000', outline_width: 8, shadow: 4, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
  podcast: { font: 'DejaVu Sans', font_size: 68, color: '#FFFFFF', highlight_color: '#FFD700', outline_color: '#111827', outline_width: 6, shadow: 3, bg_color: '#0F172A', bg_opacity: 0.65, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
  professional: { font: 'DejaVu Sans', font_size: 64, color: '#FFFFFF', highlight_color: '#00AAFF', outline_color: '#0F172A', outline_width: 5, shadow: 2, bg_color: '#020617', bg_opacity: 0.55, position: 'bottom', alignment: 'center', animation: 'slide' },
  mrbeast: { font: 'Arial', font_size: 78, color: '#FFFFFF', highlight_color: '#00FF00', outline_color: '#000000', outline_width: 9, shadow: 4, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
  cyberpunk: { font: 'Arial', font_size: 74, color: '#FFFFFF', highlight_color: '#00FFFF', outline_color: '#4A0080', outline_width: 8, shadow: 4, bg_opacity: 0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop' },
};

const StudioState = {
  project: null,
  mediaUrl: '',
  thumbnails: [],
  customPresets: {},
  catalog: { clips: [], uploads: [], audio_assets: [], image_assets: [], projects: [], builtin_music: [] },
  undoStack: [],
  redoStack: [],
  playheadTime: 0.0, // timeline seconds (0 -> totalTimelineDuration)
  isPlaying: false,
  previewMode: 'live', // 'live' | 'rendered'
  renderedPreviewUrl: '',
  selected: { track: 'video', index: 0 },
  zoom: 1.0,
  activeRenderTaskId: null,
  autoSaveTimer: null,
};

const $ = (id) => document.getElementById(id);

function showToast(msg, type = 'success') {
  const c = $('toastContainer');
  if (!c) return;
  const t = document.createElement('div');
  t.className = `toast toast-${type}`;
  t.textContent = msg;
  c.appendChild(t);
  setTimeout(() => t.remove(), 3400);
}

function fmtSec(sec) {
  const s = Math.max(0, Number(sec || 0));
  const m = Math.floor(s / 60);
  const rem = (s % 60).toFixed(2).padStart(5, '0');
  return `${String(m).padStart(2, '0')}:${rem}`;
}

function esc(s) {
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
}

function stripEmojis(text) {
  return String(text || '').replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2300}-\u{23FF}\u{FE0F}\u{200D}]/gu, '').trim();
}

function firstEmoji(text) {
  const m = String(text || '').match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2300}-\u{23FF}]/u);
  return m ? m[0] : '';
}

function getTimelineDuration() {
  const clips = StudioState.project?.tracks?.video_clips || [];
  let sum = 0;
  clips.forEach((c) => {
    if (c.visible !== false) sum += Math.max(0.2, Number(c.end) - Number(c.start));
  });
  return Math.max(0.5, sum);
}

function getClipOffsets() {
  const clips = StudioState.project?.tracks?.video_clips || [];
  const list = [];
  let acc = 0;
  clips.forEach((c, idx) => {
    const dur = Math.max(0.2, Number(c.end) - Number(c.start));
    list.push({ idx, clip: c, tlStart: acc, tlEnd: acc + dur, dur });
    acc += dur;
  });
  return list;
}

function timelineToSourceLocation(tlTime) {
  const list = getClipOffsets();
  if (!list.length) return { idx: 0, srcTime: 0 };
  for (const item of list) {
    if (tlTime <= item.tlEnd || item === list[list.length - 1]) {
      const local = Math.max(0, Math.min(item.dur, tlTime - item.tlStart));
      return { idx: item.idx, srcTime: Number(item.clip.start) + local, tlOffset: item.tlStart };
    }
  }
  return { idx: 0, srcTime: Number(list[0].clip.start), tlOffset: 0 };
}

/* ==================== 1. UNDO / REDO & AUTO-SAVE ==================== */
function pushUndoSnapshot() {
  if (!StudioState.project) return;
  StudioState.undoStack.push(JSON.stringify(StudioState.project));
  if (StudioState.undoStack.length > 40) StudioState.undoStack.shift();
  StudioState.redoStack = [];
  updateUndoRedoButtons();
}

function undo() {
  if (!StudioState.undoStack.length) return;
  StudioState.redoStack.push(JSON.stringify(StudioState.project));
  StudioState.project = JSON.parse(StudioState.undoStack.pop());
  syncUIFromProject();
  scheduleAutoSave();
  showToast('Undid last edit');
}

function redo() {
  if (!StudioState.redoStack.length) return;
  StudioState.undoStack.push(JSON.stringify(StudioState.project));
  StudioState.project = JSON.parse(StudioState.redoStack.pop());
  syncUIFromProject();
  scheduleAutoSave();
  showToast('Redid edit');
}

function updateUndoRedoButtons() {
  $('btnUndo').disabled = StudioState.undoStack.length === 0;
  $('btnRedo').disabled = StudioState.redoStack.length === 0;
}

function scheduleAutoSave() {
  if (!StudioState.project) return;
  $('autosaveStatus').textContent = 'Unsaved...';
  try {
    localStorage.setItem('moneyclip_last_project', JSON.stringify({
      project_id: StudioState.project.project_id,
      project: StudioState.project,
      ts: Date.now(),
    }));
  } catch (_) {}
  if (StudioState.autoSaveTimer) clearTimeout(StudioState.autoSaveTimer);
  StudioState.autoSaveTimer = setTimeout(() => saveProjectToServer(false), 1200);
}

async function saveProjectToServer(createVersion = false) {
  if (!StudioState.project) return;
  $('autosaveStatus').textContent = 'Saving...';
  try {
    const res = await fetch('/api/studio/project/save', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project: StudioState.project, create_version: createVersion }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Save failed');
    StudioState.project.version = data.project.version;
    $('autosaveStatus').textContent = `Saved v${data.project.version}`;
    if (createVersion) {
      showToast(`Saved version snapshot v${data.project.version}`);
      refreshCatalogPickers();
    }
  } catch (err) {
    $('autosaveStatus').textContent = 'Save Error';
    if (createVersion) showToast(`Save error: ${err.message}`, 'error');
  }
}

/* ==================== 2. CATALOG & PROJECT OPENING ==================== */
async function refreshCatalogPickers() {
  try {
    const res = await fetch('/api/studio/list');
    const data = await res.json();
    StudioState.catalog = data;
    StudioState.customPresets = data.custom_presets || {};

    const pSel = $('projectPickerSelect');
    pSel.innerHTML = '<option value="">-- Open Saved Project --</option>';
    (data.projects || []).forEach((p) => {
      const o = document.createElement('option');
      o.value = p.project_id;
      o.textContent = `${p.project_name} (v${p.version})`;
      pSel.appendChild(o);
    });

    const cSel = $('clipPickerSelect');
    cSel.innerHTML = '<option value="">-- Open AI-Generated Clip --</option>';
    (data.clips || []).forEach((c) => {
      const o = document.createElement('option');
      o.value = c.video_file;
      o.textContent = `${c.title || c.video_file} (${c.duration || '?'}s)`;
      cSel.appendChild(o);
    });

    const uSel = $('uploadPickerSelect');
    uSel.innerHTML = '<option value="">-- Open Uploaded Video --</option>';
    (data.uploads || []).forEach((u) => {
      const o = document.createElement('option');
      o.value = u;
      o.textContent = u;
      uSel.appendChild(o);
    });

    // Populate BGM, replacement audio, overlay & logo selectors
    const bgmSel = $('bgmSelect');
    const curBgm = bgmSel.value;
    bgmSel.innerHTML = '<option value="">None</option>';
    (data.builtin_music || []).forEach((m) => {
      const o = document.createElement('option');
      o.value = m.file;
      o.textContent = m.label;
      bgmSel.appendChild(o);
    });
    (data.audio_assets || []).forEach((a) => {
      const o = document.createElement('option');
      o.value = a;
      o.textContent = `🎵 ${a}`;
      bgmSel.appendChild(o);
    });
    if (curBgm) bgmSel.value = curBgm;

    const repSel = $('replaceAudioSelect');
    repSel.innerHTML = '<option value="">Select uploaded audio...</option>';
    (data.audio_assets || []).concat((data.builtin_music || []).map((m) => m.file)).forEach((a) => {
      const o = document.createElement('option');
      o.value = a;
      o.textContent = a;
      repSel.appendChild(o);
    });

    const ovSel = $('overlayAssetSelect');
    ovSel.innerHTML = '<option value="">Select video or image...</option>';
    (data.uploads || []).concat(data.image_assets || []).forEach((x) => {
      const o = document.createElement('option');
      o.value = x;
      o.textContent = x;
      ovSel.appendChild(o);
    });

    const lgSel = $('logoAssetSelect');
    lgSel.innerHTML = '<option value="">Select uploaded PNG/JPG...</option>';
    (data.image_assets || []).forEach((x) => {
      const o = document.createElement('option');
      o.value = x;
      o.textContent = x;
      lgSel.appendChild(o);
    });

    // Add custom presets to preset dropdown
    const spSel = $('subPresetSelect');
    spSel.querySelectorAll('option[data-custom="1"]').forEach((o) => o.remove());
    Object.entries(StudioState.customPresets).forEach(([k, v]) => {
      const o = document.createElement('option');
      o.value = `custom:${k}`;
      o.dataset.custom = '1';
      o.textContent = `⭐ ${v.name}`;
      spSel.appendChild(o);
    });
  } catch (err) {
    console.error('Catalog refresh failed', err);
  }
}

async function openProjectSource(payload) {
  try {
    const res = await fetch('/api/studio/project/open', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || 'Failed to open project');
    StudioState.project = data.project;
    StudioState.mediaUrl = data.media_url;
    StudioState.undoStack = [];
    StudioState.redoStack = [];
    StudioState.playheadTime = 0;
    StudioState.selected = { track: 'video', index: 0 };
    StudioState.renderedPreviewUrl = '';
    $('modeRenderedBtn').disabled = true;
    $('studioDownloadLink').style.display = 'none';
    setPreviewMode('live');

    const vid = $('studioVideo');
    vid.src = data.media_url;
    vid.onloadedmetadata = () => {
      const loc = timelineToSourceLocation(0);
      vid.currentTime = loc.srcTime;
      updatePreviewDisplay();
    };

    const sm = data.project.source_media || {};
    $('sourceModeBadge').textContent = sm.type === 'upload' ? '🎞️ Full Source Project' : '✂️ Clip Project';
    $('renderPreviewBtn').disabled = false;
    $('exportClipBtn').disabled = false;

    syncUIFromProject();
    fetchLazyThumbnails(sm.type, sm.filename);
    showToast(`Opened "${data.project.project_name}"`);
  } catch (err) {
    showToast(`Open error: ${err.message}`, 'error');
  }
}

async function fetchLazyThumbnails(srcType, filename) {
  if (!filename) return;
  try {
    const res = await fetch(`/api/studio/thumbnails/${encodeURIComponent(srcType)}/${encodeURIComponent(filename)}`);
    const data = await res.json();
    StudioState.thumbnails = data.thumbnails || [];
    renderTimeline();
  } catch (_) {}
}

/* ==================== 3. SYNC UI <-> PROJECT STATE ==================== */
function syncUIFromProject() {
  const p = StudioState.project;
  if (!p) return;

  $('projectNameInput').value = p.project_name || 'Untitled Edit';
  updateUndoRedoButtons();

  // Subtitles & styling
  const ss = p.subtitle_style || {};
  $('subPresetSelect').value = ss.preset || 'bold_viral';
  $('subAnimSelect').value = ss.animation || 'karaoke_pop';
  $('subFontSelect').value = ss.font || 'Arial';
  $('subFontSize').value = ss.font_size || 76;
  $('subColor').value = ss.color || '#FFFFFF';
  $('subHighlightColor').value = ss.highlight_color || '#FFE600';
  $('subOutlineColor').value = ss.outline_color || '#000000';
  $('subOutlineW').value = ss.outline_width ?? 8;
  $('subShadow').value = ss.shadow ?? 4;
  $('subBgOpacity').value = Math.round((ss.bg_opacity || 0) * 100);
  $('subPosition').value = ss.position || 'bottom';
  $('subAlign').value = ss.alignment || 'center';
  $('editHookHeadline').value = ss.hook_headline || '';
  $('editShowHookHeader').checked = ss.show_hook_header ?? true;
  $('editEnableEmojis').checked = ss.enable_emojis ?? true;

  // Audio
  const aud = p.tracks?.audio || {};
  $('audioModeSelect').value = aud.mode || 'original';
  $('origAudioVol').value = Math.round((aud.original_volume ?? 1.0) * 100);
  $('origVolLabel').textContent = `${$('origAudioVol').value}%`;
  $('origAudioMute').checked = Boolean(aud.original_muted);
  $('audioFadeIn').value = aud.fade_in ?? 0.05;
  $('audioFadeOut').value = aud.fade_out ?? 0.15;
  $('audioTrimStart').value = aud.audio_trim_start ?? 0;
  $('audioTrimEnd').value = aud.audio_trim_end ?? getTimelineDuration();
  $('bgmSelect').value = aud.bgm_file || '';
  $('bgmVol').value = Math.round((aud.bgm_volume ?? 0.25) * 100);
  $('bgmVolLabel').textContent = `${$('bgmVol').value}%`;
  $('replaceAudioSelect').value = aud.replacement_file || '';
  $('audioSyncOffset').value = aud.sync_offset ?? 0;
  $('syncOffLabel').textContent = `${aud.sync_offset ?? 0}s`;

  // Aspect ratio & Effects
  const ar = p.aspect_ratio || {};
  $('editAspectRatio').value = ar.preset || '9:16';
  $('customDimsRow').style.display = ar.preset === 'custom' ? 'grid' : 'none';
  $('customArW').value = ar.custom_w || 1080;
  $('customArH').value = ar.custom_h || 1920;
  $('editReframeMode').value = ar.reframe_mode || 'smart_ai';
  updateStageAspect();

  const ef = p.effects || {};
  $('editDynamicZoom').checked = ef.dynamic_zoom ?? true;
  $('editProgressBar').checked = ef.progress_bar ?? true;
  $('editColorPop').checked = ef.color_pop ?? true;
  $('editAudioBoost').checked = ef.audio_boost ?? true;
  $('editHookSfx').checked = ef.hook_sfx ?? true;
  $('editSeamlessLoop').checked = ef.seamless_loop ?? true;

  // Export
  const ex = p.export_settings || {};
  $('expResolution').value = ex.resolution || '1080p';
  $('expFps').value = String(ex.fps || 30);
  $('expFormat').value = ex.format || 'mp4';
  $('expQuality').value = ex.quality || 'high';
  $('customCrfRow').style.display = ex.quality === 'custom' ? 'block' : 'none';
  $('expCustomCrf').value = ex.custom_crf || 20;
  $('crfLabel').textContent = $('expCustomCrf').value;

  renderWordsEditor();
  renderTextOverlaysList();
  renderTimeline();
  renderPropertiesInspector();
  updatePreviewDisplay();
}

function updateStageAspect() {
  const ar = StudioState.project?.aspect_ratio || { preset: '9:16' };
  const stage = $('studioStage');
  stage.className = 'studio-stage';
  stage.style.aspectRatio = '';
  if (ar.preset === 'custom') {
    stage.style.aspectRatio = `${ar.custom_w || 1080} / ${ar.custom_h || 1920}`;
    stage.style.height = '390px';
  } else {
    stage.style.height = '';
    stage.classList.add('ratio-' + (ar.preset || '9:16').replace(':', '-'));
  }
}

/* ==================== 4. LIVE VIDEO PREVIEW ENGINE ==================== */
function setPreviewMode(mode) {
  StudioState.previewMode = mode;
  $('modeLiveBtn').classList.toggle('active', mode === 'live');
  $('modeRenderedBtn').classList.toggle('active', mode === 'rendered');
  if (mode === 'live') {
    $('renderedPreviewVideo').pause();
    $('renderedPreviewVideo').style.display = 'none';
    $('studioVideo').style.display = 'block';
    $('liveOverlayLayer').style.display = 'flex';
  } else {
    pausePlayback();
    $('studioVideo').style.display = 'none';
    $('liveOverlayLayer').style.display = 'none';
    $('renderedPreviewVideo').style.display = 'block';
    if (StudioState.renderedPreviewUrl) {
      $('renderedPreviewVideo').src = StudioState.renderedPreviewUrl;
      $('renderedPreviewVideo').play().catch(() => {});
    }
  }
}

function seekTimeline(tlSec) {
  const total = getTimelineDuration();
  StudioState.playheadTime = Math.max(0, Math.min(total, Number(tlSec || 0)));
  const vid = $('studioVideo');
  const loc = timelineToSourceLocation(StudioState.playheadTime);
  if (vid.readyState >= 1 && Math.abs(vid.currentTime - loc.srcTime) > 0.04) {
    vid.currentTime = loc.srcTime;
  }
  updatePreviewDisplay();
}

function playPlayback() {
  if (!StudioState.project) return;
  if (StudioState.previewMode !== 'live') setPreviewMode('live');
  const vid = $('studioVideo');
  const loc = timelineToSourceLocation(StudioState.playheadTime);
  if (Math.abs(vid.currentTime - loc.srcTime) > 0.2) vid.currentTime = loc.srcTime;
  applyPreviewAudioSettings();
  vid.playbackRate = parseFloat($('playbackSpeedSelect').value || '1');
  vid.play().catch(() => {});
  const bgm = $('bgmPreviewAudio');
  if (StudioState.project.tracks?.audio?.mode === 'mix_bgm' && StudioState.project.tracks?.audio?.bgm_file) {
    const targetSrc = `/music/${encodeURIComponent(StudioState.project.tracks.audio.bgm_file)}`;
    if (!bgm.src.endsWith(targetSrc)) bgm.src = targetSrc;
    bgm.volume = Math.min(1, StudioState.project.tracks.audio.bgm_volume ?? 0.25);
    bgm.play().catch(() => {});
  }
}

function pausePlayback() {
  $('studioVideo').pause();
  $('bgmPreviewAudio').pause();
}

function applyPreviewAudioSettings() {
  const vid = $('studioVideo');
  const aud = StudioState.project?.tracks?.audio || {};
  const trkVis = StudioState.project?.tracks?.track_states?.audio?.visible ?? true;
  const masterVol = parseFloat($('previewVolSlider').value || '100') / 100.0;
  const isMuted = Boolean(aud.original_muted) || !trkVis || masterVol === 0 || aud.mode === 'replace';
  vid.muted = isMuted;
  vid.volume = Math.min(1.0, (aud.original_volume ?? 1.0) * masterVol * 0.85);
}

$('studioVideo').addEventListener('play', () => {
  StudioState.isPlaying = true;
  $('btnPlayPause').textContent = '⏸️';
});
$('studioVideo').addEventListener('pause', () => {
  StudioState.isPlaying = false;
  $('btnPlayPause').textContent = '▶️';
  $('bgmPreviewAudio').pause();
});

$('studioVideo').addEventListener('timeupdate', () => {
  if (StudioState.previewMode !== 'live' || !StudioState.project) return;
  const vid = $('studioVideo');
  const offsets = getClipOffsets();
  if (!offsets.length) return;

  // Map current source time back to active segment on timeline
  const curLoc = timelineToSourceLocation(StudioState.playheadTime);
  const seg = offsets[curLoc.idx] || offsets[0];
  const relInSeg = vid.currentTime - Number(seg.clip.start);

  if (!vid.paused && relInSeg >= seg.dur - 0.03) {
    if (curLoc.idx + 1 < offsets.length) {
      const nextSeg = offsets[curLoc.idx + 1];
      StudioState.playheadTime = nextSeg.tlStart;
      vid.currentTime = Number(nextSeg.clip.start);
    } else if ($('chkLoopTrim').checked) {
      StudioState.playheadTime = 0;
      vid.currentTime = Number(offsets[0].clip.start);
    } else {
      pausePlayback();
      StudioState.playheadTime = getTimelineDuration();
    }
  } else if (!vid.paused) {
    StudioState.playheadTime = Math.max(0, Math.min(getTimelineDuration(), seg.tlStart + relInSeg));
  }
  updatePreviewDisplay();
});

function updatePreviewDisplay() {
  const p = StudioState.project;
  if (!p) return;
  const total = getTimelineDuration();
  const rel = Math.max(0, Math.min(total, StudioState.playheadTime));

  $('timePlayhead').textContent = fmtSec(rel);
  $('timeClipDur').textContent = fmtSec(total);
  $('trimDurationLabel').textContent = `${total.toFixed(1)}s`;

  const ratio = Math.max(0, Math.min(1, rel / total));
  $('timelinePlayhead').style.left = `calc(110px + (100% - 110px) * ${ratio.toFixed(6)})`;

  // Progress bar
  const pb = $('liveProgressTrack');
  const ss = p.subtitle_style || {};
  pb.style.display = p.effects?.progress_bar ? 'block' : 'none';
  $('liveProgressFill').style.backgroundColor = ss.highlight_color || '#FFE600';
  $('liveProgressFill').style.width = `${ratio * 100}%`;

  // Hook banner
  const subVis = p.tracks?.track_states?.subtitles?.visible ?? true;
  const showHook = subVis && ss.show_hook_header && ss.hook_headline && rel <= Math.min(4.5, total);
  $('liveHookBanner').style.display = showHook ? 'block' : 'none';
  $('liveHookBanner').style.color = ss.highlight_color || '#FFE600';
  $('liveHookBanner').textContent = stripEmojis(ss.hook_headline).toUpperCase();
  $('liveHookEmoji').style.display = (showHook && ss.enable_emojis) ? 'block' : 'none';
  $('liveHookEmoji').textContent = firstEmoji(ss.hook_headline) || '🔥';

  // Live Subtitles
  const words = p.subtitles || [];
  const capBox = $('liveCaptionBox');
  const capEmoji = $('liveCaptionEmoji');
  let activeIdx = words.findIndex((w) => rel >= w.start && rel <= w.end);
  if (activeIdx === -1) {
    const nIdx = words.findIndex((w) => w.start > rel);
    if (nIdx > 0 && (words[nIdx].start - words[nIdx - 1].end) <= 0.45) activeIdx = nIdx - 1;
  }

  if (!subVis || activeIdx === -1) {
    capBox.style.display = 'none';
    capEmoji.style.display = 'none';
  } else {
    const chunkStart = Math.floor(activeIdx / 2) * 2;
    const chunk = words.slice(chunkStart, chunkStart + 2);
    capBox.style.display = 'block';
    capBox.style.fontFamily = ss.font || 'Arial';
    capBox.style.fontSize = `${Math.max(12, Math.round((ss.font_size || 76) * 0.24))}px`;
    capBox.style.textAlign = ss.alignment || 'center';
    capBox.style.bottom = ss.position === 'bottom' ? '16%' : (ss.position === 'middle' ? '44%' : '');
    capBox.style.top = ss.position === 'top' ? '22%' : '';
    capBox.style.background = (ss.bg_opacity || 0) > 0.05 ? `rgba(0,0,0,${ss.bg_opacity})` : 'transparent';
    capBox.style.padding = (ss.bg_opacity || 0) > 0.05 ? '4px 10px' : '0';
    capBox.style.borderRadius = '6px';

    capBox.innerHTML = chunk.map((it, i) => {
      const isAct = (chunkStart + i) === activeIdx;
      const col = isAct ? (ss.highlight_color || '#FFE600') : (ss.color || '#FFFFFF');
      const cls = (isAct && ss.animation === 'karaoke_pop') ? 'live-word-active' : 'live-word-base';
      return `<span class="${cls}" style="color:${col}">${esc(stripEmojis(it.word).toUpperCase())}</span>`;
    }).join(' ');

    const aw = words[activeIdx];
    if (ss.enable_emojis && aw?.emoji) {
      capEmoji.style.display = 'block';
      capEmoji.textContent = aw.emoji;
    } else {
      capEmoji.style.display = 'none';
    }
  }

  // Live Text, Shapes & Logo Graphics
  const gfxCont = $('liveGfxContainer');
  const gfxVis = p.tracks?.track_states?.graphics?.visible ?? true;
  if (!gfxVis) {
    gfxCont.innerHTML = '';
  } else {
    const activeGfx = (p.tracks?.text_overlays || []).filter((g) => rel >= g.start && rel <= g.end);
    gfxCont.innerHTML = activeGfx.map((g) => {
      if ((g.kind === 'logo' || g.kind === 'watermark') && g.image_file) {
        return `<img src="/upload/${encodeURIComponent(g.image_file)}" class="live-gfx-logo" style="left:${g.x}%; top:${g.y}%; width:${g.size}%; opacity:${g.opacity};">`;
      }
      const bg = g.bg_opacity > 0.05 ? `background:rgba(0,0,0,${g.bg_opacity}); padding:4px 10px; border-radius:6px;` : '';
      const l3 = g.kind === 'lower_third' ? `border-left:4px solid ${g.color};` : '';
      return `<div class="live-gfx-item" style="left:${g.x}%; top:${g.y}%; color:${g.color}; opacity:${g.opacity}; font-size:${Math.max(10, Math.round(g.size * 0.3))}px; ${bg} ${l3}">${esc(g.text)}</div>`;
    }).join('');
  }
}

/* ==================== 5. MULTITRACK TIMELINE ENGINE ==================== */
function renderTimeline() {
  const p = StudioState.project;
  if (!p) return;
  const total = getTimelineDuration();
  const canvas = $('timelineCanvas');
  canvas.style.width = `${Math.max(100, StudioState.zoom * 100)}%`;

  // Ruler ticks
  const step = total <= 15 ? 1 : total <= 45 ? 5 : total <= 180 ? 15 : 30;
  let rHtml = '';
  for (let t = 0; t <= total; t += step) {
    rHtml += `<div class="ruler-tick" style="left:${(t / total) * 100}%"><span>${fmtSec(t).slice(0, 5)}</span></div>`;
  }
  $('rulerLane').innerHTML = rHtml;

  // Update Track Eye & Lock Buttons
  const states = p.tracks?.track_states || {};
  document.querySelectorAll('.trk-eye').forEach((b) => {
    const trk = b.dataset.track;
    const vis = states[trk]?.visible ?? true;
    b.textContent = vis ? '👁️' : '🚫';
    b.style.opacity = vis ? '1' : '0.45';
  });
  document.querySelectorAll('.trk-lock').forEach((b) => {
    const trk = b.dataset.track;
    const lck = states[trk]?.locked ?? false;
    b.textContent = lck ? '🔒' : '🔓';
  });

  // Track 1: V1 Video Clips with Thumbnails + Trim Handles
  const vLane = $('videoClipsLane');
  vLane.innerHTML = '';
  const offsets = getClipOffsets();
  offsets.forEach((item) => {
    const blk = document.createElement('div');
    const isSel = StudioState.selected.track === 'video' && StudioState.selected.index === item.idx;
    blk.className = 'tl-video-block' + (isSel ? ' selected' : '');
    blk.style.left = `${(item.tlStart / total) * 100}%`;
    blk.style.width = `${Math.max(2, (item.dur / total) * 100)}%`;

    let thumbsHtml = '';
    if (StudioState.thumbnails.length) {
      thumbsHtml = `<div class="tl-thumb-strip">${StudioState.thumbnails.slice(0, 6).map((u) => `<img src="${u}" loading="lazy">`).join('')}</div>`;
    }
    blk.innerHTML = `
      <div class="trim-handle trim-handle-left" title="Drag to trim clip start"></div>
      ${thumbsHtml}
      <span class="tl-blk-label">${esc(item.clip.label)} (${item.dur.toFixed(1)}s)</span>
      <div class="trim-handle trim-handle-right" title="Drag to trim clip end"></div>
    `;

    blk.addEventListener('click', (e) => {
      e.stopPropagation();
      StudioState.selected = { track: 'video', index: item.idx };
      renderTimeline();
      renderPropertiesInspector();
    });

    blk.addEventListener('contextmenu', (e) => openContextMenu(e, 'video', item.idx));

    // Draggable Left & Right Trim Handles
    const lHandle = blk.querySelector('.trim-handle-left');
    const rHandle = blk.querySelector('.trim-handle-right');
    const bindTrim = (el, side) => {
      el.addEventListener('pointerdown', (e) => {
        if (states.video?.locked) return showToast('V1 track is locked', 'info');
        e.stopPropagation();
        el.setPointerCapture(e.pointerId);
        pushUndoSnapshot();
        const startX = e.clientX;
        const laneW = Math.max(10, vLane.getBoundingClientRect().width);
        const origS = Number(item.clip.start);
        const origE = Number(item.clip.end);
        const maxSrc = Number(p.source_media?.duration || 60);

        const onMove = (ev) => {
          const dt = ((ev.clientX - startX) / laneW) * total;
          if (side === 'left') {
            item.clip.start = Number(Math.max(0, Math.min(origE - 0.5, origS + dt)).toFixed(2));
          } else {
            item.clip.end = Number(Math.min(maxSrc, Math.max(origS + 0.5, origE + dt)).toFixed(2));
          }
          renderTimeline();
          renderPropertiesInspector();
        };
        const onUp = () => {
          el.releasePointerCapture(e.pointerId);
          el.removeEventListener('pointermove', onMove);
          el.removeEventListener('pointerup', onUp);
          scheduleAutoSave();
        };
        el.addEventListener('pointermove', onMove);
        el.addEventListener('pointerup', onUp);
      });
    };
    bindTrim(lHandle, 'left');
    bindTrim(rHandle, 'right');
    vLane.appendChild(blk);
  });

  // Track 2: V2 Overlay Clips
  const ovLane = $('overlayClipsLane');
  ovLane.innerHTML = '';
  (p.tracks?.overlay_clips || []).forEach((ov, idx) => {
    const blk = document.createElement('div');
    const isSel = StudioState.selected.track === 'overlay' && StudioState.selected.index === idx;
    blk.className = 'tl-overlay-block' + (isSel ? ' selected' : '');
    blk.style.left = `${(ov.start / total) * 100}%`;
    blk.style.width = `${Math.max(2, ((ov.end - ov.start) / total) * 100)}%`;
    blk.textContent = `🖼️ ${ov.label}`;
    blk.addEventListener('click', (e) => {
      e.stopPropagation();
      StudioState.selected = { track: 'overlay', index: idx };
      renderTimeline();
      renderPropertiesInspector();
    });
    ovLane.appendChild(blk);
  });

  // Track 3: S1 Subtitles (clickable + draggable horizontal timing shift)
  const sLane = $('subtitleBlocksLane');
  sLane.innerHTML = '';
  (p.subtitles || []).forEach((w, idx) => {
    if (w.start > total) return;
    const blk = document.createElement('div');
    const isSel = StudioState.selected.track === 'subtitles' && StudioState.selected.index === idx;
    blk.className = 'sub-tl-block' + (isSel ? ' selected' : '');
    blk.style.left = `${(w.start / total) * 100}%`;
    blk.style.width = `${Math.max(0.8, ((Math.min(total, w.end) - w.start) / total) * 100)}%`;
    blk.textContent = w.emoji ? `${w.emoji} ${w.word}` : w.word;
    blk.addEventListener('pointerdown', (e) => {
      if (states.subtitles?.locked) return showToast('Subtitles track is locked', 'info');
      e.stopPropagation();
      blk.setPointerCapture(e.pointerId);
      StudioState.selected = { track: 'subtitles', index: idx };
      const startX = e.clientX;
      const origS = w.start;
      const dur = w.end - w.start;
      const laneW = Math.max(10, sLane.getBoundingClientRect().width);
      let moved = false;

      const onMove = (ev) => {
        const dx = ev.clientX - startX;
        if (Math.abs(dx) > 3) {
          if (!moved) pushUndoSnapshot();
          moved = true;
        }
        if (moved) {
          const dt = (dx / laneW) * total;
          w.start = Number(Math.max(0, Math.min(total - dur, origS + dt)).toFixed(2));
          w.end = Number((w.start + dur).toFixed(2));
          blk.style.left = `${(w.start / total) * 100}%`;
          updatePreviewDisplay();
        }
      };
      const onUp = () => {
        blk.releasePointerCapture(e.pointerId);
        blk.removeEventListener('pointermove', onMove);
        blk.removeEventListener('pointerup', onUp);
        if (!moved) seekTimeline(w.start);
        else scheduleAutoSave();
        renderTimeline();
        renderWordsEditor();
        renderPropertiesInspector();
      };
      blk.addEventListener('pointermove', onMove);
      blk.addEventListener('pointerup', onUp);
    });
    blk.addEventListener('contextmenu', (e) => openContextMenu(e, 'subtitles', idx));
    sLane.appendChild(blk);
  });

  // Track 4: A1 Audio & BGM
  const aLane = $('audioTrackLane');
  const aud = p.tracks?.audio || {};
  const aS = Math.max(0, Number(aud.audio_trim_start || 0));
  const aE = Math.min(total, Math.max(aS + 0.2, Number(aud.audio_trim_end || total)));
  aLane.innerHTML = `
    <div class="tl-audio-block ${aud.original_muted ? 'muted-blk' : ''}" style="left:${(aS / total) * 100}%; width:${((aE - aS) / total) * 100}%;">
      <span>${aud.original_muted ? '🔇 Muted' : `🔊 ${aud.mode === 'replace' ? `Replaced: ${aud.replacement_file || '-'}` : `Audio ${Math.round((aud.original_volume ?? 1) * 100)}%`}`} ${aud.mode === 'mix_bgm' && aud.bgm_file ? `+ 🎵 ${aud.bgm_file}` : ''}</span>
    </div>
  `;
  aLane.onclick = () => {
    StudioState.selected = { track: 'audio', index: 0 };
    renderPropertiesInspector();
  };

  // Track 5: T1 Text & Graphics
  const gLane = $('graphicsTrackLane');
  gLane.innerHTML = '';
  (p.tracks?.text_overlays || []).forEach((g, idx) => {
    const blk = document.createElement('div');
    const isSel = StudioState.selected.track === 'graphics' && StudioState.selected.index === idx;
    blk.className = 'tl-gfx-block' + (isSel ? ' selected' : '');
    blk.style.left = `${(g.start / total) * 100}%`;
    blk.style.width = `${Math.max(2, ((Math.min(total, g.end) - g.start) / total) * 100)}%`;
    blk.textContent = `${g.kind}: ${g.text || g.image_file || 'Graphic'}`;
    blk.addEventListener('click', (e) => {
      e.stopPropagation();
      StudioState.selected = { track: 'graphics', index: idx };
      renderTimeline();
      renderPropertiesInspector();
    });
    blk.addEventListener('contextmenu', (e) => openContextMenu(e, 'graphics', idx));
    gLane.appendChild(blk);
  });
}

// Ruler Click / Drag Seek
$('rulerLane').addEventListener('pointerdown', (e) => {
  const lane = $('rulerLane');
  lane.setPointerCapture(e.pointerId);
  const scrub = (ev) => {
    const rect = lane.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
    seekTimeline(ratio * getTimelineDuration());
  };
  scrub(e);
  const onMove = (ev) => scrub(ev);
  const onUp = () => {
    lane.releasePointerCapture(e.pointerId);
    lane.removeEventListener('pointermove', onMove);
    lane.removeEventListener('pointerup', onUp);
  };
  lane.addEventListener('pointermove', onMove);
  lane.addEventListener('pointerup', onUp);
});

/* ==================== 6. TIMELINE CLIP ACTIONS (TRIM, SPLIT, DUPLICATE, REORDER, DELETE) ==================== */
function splitClipAtPlayhead() {
  const p = StudioState.project;
  if (!p) return;
  if (p.tracks?.track_states?.video?.locked) return showToast('V1 track is locked', 'info');
  const loc = timelineToSourceLocation(StudioState.playheadTime);
  const vc = p.tracks.video_clips[loc.idx];
  if (!vc) return;
  const splitSrc = Number(loc.srcTime.toFixed(2));
  if (splitSrc <= Number(vc.start) + 0.3 || splitSrc >= Number(vc.end) - 0.3) {
    return showToast('Move playhead inside clip (at least 0.3s from edges) to split', 'info');
  }
  pushUndoSnapshot();
  const second = { ...vc, id: `vc_${Date.now().toString(36)}`, label: `${vc.label} B`, start: splitSrc };
  vc.end = splitSrc;
  p.tracks.video_clips.splice(loc.idx + 1, 0, second);
  StudioState.selected = { track: 'video', index: loc.idx + 1 };
  renderTimeline();
  renderPropertiesInspector();
  scheduleAutoSave();
  showToast('Split video clip at playhead');
}

function duplicateSelectedItem() {
  const p = StudioState.project;
  if (!p) return;
  const { track, index } = StudioState.selected;
  if (track === 'video' && p.tracks.video_clips[index]) {
    pushUndoSnapshot();
    const orig = p.tracks.video_clips[index];
    p.tracks.video_clips.splice(index + 1, 0, { ...orig, id: `vc_${Date.now().toString(36)}`, label: `${orig.label} Copy` });
    StudioState.selected.index = index + 1;
    renderTimeline();
    scheduleAutoSave();
    showToast('Duplicated clip segment');
  } else if (track === 'graphics' && p.tracks.text_overlays[index]) {
    pushUndoSnapshot();
    const orig = p.tracks.text_overlays[index];
    p.tracks.text_overlays.push({ ...orig, id: `tx_${Date.now().toString(36)}`, y: Math.min(90, orig.y + 8) });
    renderTimeline();
    renderTextOverlaysList();
    scheduleAutoSave();
  }
}

function reorderSelectedClip(dir) {
  const p = StudioState.project;
  if (!p || StudioState.selected.track !== 'video') return showToast('Select a video clip on V1 to reorder', 'info');
  const arr = p.tracks.video_clips;
  const idx = StudioState.selected.index;
  const newIdx = idx + dir;
  if (newIdx < 0 || newIdx >= arr.length) return;
  pushUndoSnapshot();
  [arr[idx], arr[newIdx]] = [arr[newIdx], arr[idx]];
  StudioState.selected.index = newIdx;
  renderTimeline();
  scheduleAutoSave();
}

function deleteSelectedItem() {
  const p = StudioState.project;
  if (!p) return;
  const { track, index } = StudioState.selected;
  if (track === 'video') {
    if (p.tracks.video_clips.length <= 1) return showToast('Cannot delete the only video segment', 'error');
    if (!confirm('Delete selected video segment?')) return;
    pushUndoSnapshot();
    p.tracks.video_clips.splice(index, 1);
    StudioState.selected.index = Math.max(0, index - 1);
  } else if (track === 'subtitles' && p.subtitles[index]) {
    pushUndoSnapshot();
    p.subtitles.splice(index, 1);
    StudioState.selected.index = Math.max(0, index - 1);
    renderWordsEditor();
  } else if (track === 'graphics' && p.tracks.text_overlays[index]) {
    pushUndoSnapshot();
    p.tracks.text_overlays.splice(index, 1);
    StudioState.selected.index = Math.max(0, index - 1);
    renderTextOverlaysList();
  } else if (track === 'overlay' && p.tracks.overlay_clips[index]) {
    pushUndoSnapshot();
    p.tracks.overlay_clips.splice(index, 1);
    StudioState.selected.index = Math.max(0, index - 1);
  }
  renderTimeline();
  renderPropertiesInspector();
  updatePreviewDisplay();
  scheduleAutoSave();
}

/* ==================== 7. RIGHT PROPERTIES INSPECTOR ==================== */
function renderPropertiesInspector() {
  const body = $('propertiesInspectorBody');
  const p = StudioState.project;
  if (!p) return;
  const { track, index } = StudioState.selected;

  if (track === 'video' && p.tracks.video_clips[index]) {
    const vc = p.tracks.video_clips[index];
    body.innerHTML = `
      <div class="prop-card">
        <h4>🎞️ Video Clip Segment #${index + 1}</h4>
        <label class="field-lbl">Label</label>
        <input type="text" id="propVcLabel" class="studio-input" value="${esc(vc.label)}">
        <div class="form-row-2">
          <div><label class="field-lbl">Start (s)</label><input type="number" step="0.1" id="propVcStart" class="studio-input" value="${Number(vc.start).toFixed(2)}"></div>
          <div><label class="field-lbl">End (s)</label><input type="number" step="0.1" id="propVcEnd" class="studio-input" value="${Number(vc.end).toFixed(2)}"></div>
        </div>
        <label class="field-lbl">Segment Volume: <strong>${Math.round((vc.volume ?? 1) * 100)}%</strong></label>
        <input type="range" id="propVcVol" min="0" max="200" value="${Math.round((vc.volume ?? 1) * 100)}">
        <label class="checkbox-label"><input type="checkbox" id="propVcMute" ${vc.muted ? 'checked' : ''}> <span>Mute Segment</span></label>
        <div class="prop-btn-row">
          <button type="button" class="btn-mini" id="propSnapStart">Set Start = Playhead</button>
          <button type="button" class="btn-mini" id="propSnapEnd">Set End = Playhead</button>
        </div>
      </div>`;
    $('propVcLabel').oninput = (e) => { vc.label = e.target.value; renderTimeline(); scheduleAutoSave(); };
    $('propVcStart').onchange = (e) => {
      pushUndoSnapshot();
      vc.start = Number(Math.max(0, Math.min(vc.end - 0.3, parseFloat(e.target.value) || 0)).toFixed(2));
      renderTimeline(); scheduleAutoSave();
    };
    $('propVcEnd').onchange = (e) => {
      pushUndoSnapshot();
      vc.end = Number(Math.min(p.source_media.duration, Math.max(vc.start + 0.3, parseFloat(e.target.value) || vc.start + 1)).toFixed(2));
      renderTimeline(); scheduleAutoSave();
    };
    $('propVcVol').oninput = (e) => { vc.volume = parseFloat(e.target.value) / 100; scheduleAutoSave(); };
    $('propVcMute').onchange = (e) => { pushUndoSnapshot(); vc.muted = e.target.checked; scheduleAutoSave(); };
    $('propSnapStart').onclick = () => {
      pushUndoSnapshot();
      const loc = timelineToSourceLocation(StudioState.playheadTime);
      vc.start = Number(Math.max(0, Math.min(vc.end - 0.3, loc.srcTime)).toFixed(2));
      renderTimeline(); renderPropertiesInspector(); scheduleAutoSave();
    };
    $('propSnapEnd').onclick = () => {
      pushUndoSnapshot();
      const loc = timelineToSourceLocation(StudioState.playheadTime);
      vc.end = Number(Math.min(p.source_media.duration, Math.max(vc.start + 0.3, loc.srcTime)).toFixed(2));
      renderTimeline(); renderPropertiesInspector(); scheduleAutoSave();
    };
    return;
  }

  if (track === 'subtitles' && p.subtitles[index]) {
    const w = p.subtitles[index];
    body.innerHTML = `
      <div class="prop-card">
        <h4>💬 Subtitle Cue #${index + 1}</h4>
        <label class="field-lbl">Word / Text</label>
        <input type="text" id="propSubWord" class="studio-input" value="${esc(w.word)}">
        <label class="field-lbl">Emoji</label>
        <input type="text" id="propSubEmoji" class="studio-input" value="${esc(w.emoji || '')}" placeholder="🔥">
        <div class="form-row-2">
          <div><label class="field-lbl">Start (s)</label><input type="number" step="0.05" id="propSubStart" class="studio-input" value="${w.start.toFixed(2)}"></div>
          <div><label class="field-lbl">End (s)</label><input type="number" step="0.05" id="propSubEnd" class="studio-input" value="${w.end.toFixed(2)}"></div>
        </div>
        <div class="prop-btn-row">
          <button type="button" class="btn-mini" id="propSubSplit">✂️ Split Cue</button>
          <button type="button" class="btn-mini" id="propSubMerge">🔗 Merge Next</button>
        </div>
      </div>`;
    $('propSubWord').oninput = (e) => { w.word = e.target.value; renderTimeline(); renderWordsEditor(); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propSubEmoji').oninput = (e) => { w.emoji = e.target.value; renderTimeline(); renderWordsEditor(); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propSubStart').onchange = (e) => { pushUndoSnapshot(); w.start = Math.max(0, parseFloat(e.target.value) || 0); renderTimeline(); renderWordsEditor(); scheduleAutoSave(); };
    $('propSubEnd').onchange = (e) => { pushUndoSnapshot(); w.end = Math.max(w.start + 0.05, parseFloat(e.target.value) || w.start + 0.3); renderTimeline(); renderWordsEditor(); scheduleAutoSave(); };
    $('propSubSplit').onclick = () => {
      pushUndoSnapshot();
      const parts = w.word.trim().split(/\s+/);
      const midT = Number(((w.start + w.end) / 2).toFixed(2));
      const w1 = parts.length > 1 ? parts.slice(0, Math.ceil(parts.length / 2)).join(' ') : w.word;
      const w2 = parts.length > 1 ? parts.slice(Math.ceil(parts.length / 2)).join(' ') : w.word;
      const origEnd = w.end;
      w.word = w1;
      w.end = midT;
      p.subtitles.splice(index + 1, 0, { word: w2, start: midT, end: origEnd, emoji: '' });
      renderTimeline(); renderWordsEditor(); renderPropertiesInspector(); scheduleAutoSave();
    };
    $('propSubMerge').onclick = () => {
      if (index + 1 >= p.subtitles.length) return showToast('No next cue to merge with', 'info');
      pushUndoSnapshot();
      const nxt = p.subtitles[index + 1];
      w.word = `${w.word} ${nxt.word}`.trim();
      w.end = Math.max(w.end, nxt.end);
      p.subtitles.splice(index + 1, 1);
      renderTimeline(); renderWordsEditor(); renderPropertiesInspector(); scheduleAutoSave();
    };
    return;
  }

  if (track === 'graphics' && p.tracks.text_overlays[index]) {
    const g = p.tracks.text_overlays[index];
    body.innerHTML = `
      <div class="prop-card">
        <h4>✏️ Graphic Overlay (${esc(g.kind)})</h4>
        <label class="field-lbl">Text</label>
        <input type="text" id="propGfxText" class="studio-input" value="${esc(g.text)}">
        <div class="form-row-2">
          <div><label class="field-lbl">X (%)</label><input type="number" id="propGfxX" min="0" max="100" class="studio-input" value="${g.x}"></div>
          <div><label class="field-lbl">Y (%)</label><input type="number" id="propGfxY" min="0" max="100" class="studio-input" value="${g.y}"></div>
        </div>
        <div class="form-row-2">
          <div><label class="field-lbl">Size</label><input type="number" id="propGfxSize" min="12" max="140" class="studio-input" value="${g.size}"></div>
          <div><label class="field-lbl">Opacity</label><input type="number" step="0.1" id="propGfxOp" min="0.1" max="1" class="studio-input" value="${g.opacity}"></div>
        </div>
        <div class="form-row-2">
          <div><label class="field-lbl">Start (s)</label><input type="number" step="0.1" id="propGfxS" class="studio-input" value="${g.start}"></div>
          <div><label class="field-lbl">End (s)</label><input type="number" step="0.1" id="propGfxE" class="studio-input" value="${g.end}"></div>
        </div>
        <div class="form-row-2">
          <div><label class="field-lbl">Text Color</label><input type="color" id="propGfxCol" class="color-in" value="${g.color || '#FFFFFF'}"></div>
          <div><label class="field-lbl">BG Opacity</label><input type="number" step="0.1" min="0" max="1" id="propGfxBgOp" class="studio-input" value="${g.bg_opacity ?? 0.6}"></div>
        </div>
      </div>`;
    $('propGfxText').oninput = (e) => { g.text = e.target.value; renderTimeline(); renderTextOverlaysList(); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxX').oninput = (e) => { g.x = Number(e.target.value) || 50; updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxY').oninput = (e) => { g.y = Number(e.target.value) || 20; updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxSize').oninput = (e) => { g.size = Number(e.target.value) || 40; updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxOp').oninput = (e) => { g.opacity = Math.max(0.1, Math.min(1, parseFloat(e.target.value) || 1)); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxS').onchange = (e) => { pushUndoSnapshot(); g.start = Math.max(0, parseFloat(e.target.value) || 0); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxE').onchange = (e) => { pushUndoSnapshot(); g.end = Math.max(g.start + 0.2, parseFloat(e.target.value) || g.start + 2); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxCol').oninput = (e) => { g.color = e.target.value; updatePreviewDisplay(); scheduleAutoSave(); };
    $('propGfxBgOp').oninput = (e) => { g.bg_opacity = Math.max(0, Math.min(1, parseFloat(e.target.value) || 0)); updatePreviewDisplay(); scheduleAutoSave(); };
    return;
  }

  body.innerHTML = '<div class="prop-empty-card"><p>Select any clip segment, subtitle cue, or graphic block on the timeline to inspect &amp; edit its properties.</p></div>';
}

/* ==================== 8. SUBTITLE & OVERLAY LISTS ==================== */
function renderWordsEditor() {
  const listEl = $('wordsEditorList');
  const words = StudioState.project?.subtitles || [];
  if (!words.length) {
    listEl.innerHTML = '<div class="empty-row">No subtitles yet. Click + Cue or 🤖 Re-Sync.</div>';
    return;
  }
  listEl.innerHTML = words.map((w, idx) => `
    <div class="word-row ${StudioState.selected.track === 'subtitles' && StudioState.selected.index === idx ? 'active-word-row' : ''}" data-idx="${idx}">
      <button type="button" class="w-jump-btn">▶</button>
      <input type="text" class="w-text-in" value="${esc(w.word)}">
      <input type="text" class="w-emoji-in" value="${esc(w.emoji || '')}" placeholder="🔥">
      <input type="number" step="0.05" class="w-start-in" value="${Number(w.start).toFixed(2)}">
      <input type="number" step="0.05" class="w-end-in" value="${Number(w.end).toFixed(2)}">
      <button type="button" class="w-del-btn">✕</button>
    </div>
  `).join('');

  listEl.querySelectorAll('.word-row').forEach((row) => {
    const idx = parseInt(row.dataset.idx, 10);
    const w = words[idx];
    row.querySelector('.w-jump-btn').onclick = () => {
      StudioState.selected = { track: 'subtitles', index: idx };
      seekTimeline(w.start);
      renderPropertiesInspector();
      renderTimeline();
    };
    row.querySelector('.w-text-in').oninput = (e) => { w.word = e.target.value; renderTimeline(); updatePreviewDisplay(); scheduleAutoSave(); };
    row.querySelector('.w-emoji-in').oninput = (e) => { w.emoji = e.target.value; renderTimeline(); updatePreviewDisplay(); scheduleAutoSave(); };
    row.querySelector('.w-start-in').onchange = (e) => { pushUndoSnapshot(); w.start = Math.max(0, parseFloat(e.target.value) || 0); renderTimeline(); scheduleAutoSave(); };
    row.querySelector('.w-end-in').onchange = (e) => { pushUndoSnapshot(); w.end = Math.max(w.start + 0.05, parseFloat(e.target.value) || w.start + 0.3); renderTimeline(); scheduleAutoSave(); };
    row.querySelector('.w-del-btn').onclick = () => { pushUndoSnapshot(); words.splice(idx, 1); renderWordsEditor(); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave(); };
  });
}

function renderTextOverlaysList() {
  const el = $('textOverlaysList');
  const arr = StudioState.project?.tracks?.text_overlays || [];
  if (!arr.length) {
    el.innerHTML = '<div class="empty-row">No text or graphic overlays added yet.</div>';
    return;
  }
  el.innerHTML = arr.map((g, idx) => `
    <div class="gfx-list-row" data-idx="${idx}">
      <span><strong>${esc(g.kind)}</strong>: ${esc(g.text || g.image_file)} (${g.start}s-${g.end}s)</span>
      <button type="button" class="btn-mini gfx-del-btn">✕</button>
    </div>
  `).join('');
  el.querySelectorAll('.gfx-list-row').forEach((r) => {
    const idx = parseInt(r.dataset.idx, 10);
    r.onclick = () => { StudioState.selected = { track: 'graphics', index: idx }; renderTimeline(); renderPropertiesInspector(); };
    r.querySelector('.gfx-del-btn').onclick = (e) => {
      e.stopPropagation();
      pushUndoSnapshot();
      arr.splice(idx, 1);
      renderTextOverlaysList(); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave();
    };
  });
}

/* ==================== 9. RENDER PREVIEW & EXPORT ==================== */
async function triggerProjectRender(mode) {
  if (!StudioState.project) return;
  $('renderPreviewBtn').disabled = true;
  $('exportClipBtn').disabled = true;
  $('btnPanelExport').disabled = true;
  $('studioProgressBarWrap').style.display = 'block';
  $('studioProgressFill').style.width = '8%';
  $('studioProgressPct').textContent = '8%';
  $('studioProgressMsg').textContent = mode === 'preview' ? 'Rendering preview...' : 'Starting final export...';
  $('studioProgressEta').textContent = '';

  try {
    const res = await fetch('/api/studio/render_project', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ mode, project: StudioState.project }),
    });
    const data = await res.json();
    if (!res.ok || !data.task_id) throw new Error(data.error || 'Failed to start render');
    StudioState.activeRenderTaskId = data.task_id;

    const poll = setInterval(async () => {
      try {
        const sRes = await fetch(`/api/status/${data.task_id}`);
        const st = await sRes.json();
        $('studioProgressFill').style.width = `${st.progress || 10}%`;
        $('studioProgressPct').textContent = `${st.progress || 10}%`;
        $('studioProgressMsg').textContent = st.message || 'Processing...';
        $('studioProgressEta').textContent = st.eta_seconds != null ? `ETA ~${Math.ceil(st.eta_seconds)}s` : '';

        if (st.status === 'completed') {
          clearInterval(poll);
          StudioState.activeRenderTaskId = null;
          $('studioProgressBarWrap').style.display = 'none';
          $('renderPreviewBtn').disabled = false;
          $('exportClipBtn').disabled = false;
          $('btnPanelExport').disabled = false;

          const r = st.result;
          StudioState.renderedPreviewUrl = r.preview_url;
          $('modeRenderedBtn').disabled = false;
          setPreviewMode('rendered');

          if (mode === 'export') {
            $('studioDownloadLink').href = r.download_url;
            $('studioDownloadLink').setAttribute('download', r.video_file);
            $('studioDownloadLink').style.display = 'inline-flex';
            showToast(`Exported ${r.quality} ${r.format.toUpperCase()} successfully!`);
          } else {
            showToast('Draft preview ready!');
          }
        } else if (st.status === 'failed' || st.status === 'cancelled') {
          clearInterval(poll);
          StudioState.activeRenderTaskId = null;
          $('studioProgressBarWrap').style.display = 'none';
          $('renderPreviewBtn').disabled = false;
          $('exportClipBtn').disabled = false;
          $('btnPanelExport').disabled = false;
          showToast(st.status === 'cancelled' ? 'Render cancelled' : `Render error: ${st.error}`, 'error');
        }
      } catch (_) {
        clearInterval(poll);
      }
    }, 600);
  } catch (err) {
    $('studioProgressBarWrap').style.display = 'none';
    $('renderPreviewBtn').disabled = false;
    $('exportClipBtn').disabled = false;
    $('btnPanelExport').disabled = false;
    showToast(`Error: ${err.message}`, 'error');
  }
}

/* ==================== 10. EVENT BINDINGS ==================== */
document.querySelectorAll('#leftToolRail .rail-btn').forEach((btn) => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('#leftToolRail .rail-btn').forEach((b) => b.classList.remove('active'));
    document.querySelectorAll('.tool-panel').forEach((p) => (p.style.display = 'none'));
    btn.classList.add('active');
    $(`panel-${btn.dataset.panel}`).style.display = 'block';
  });
});

$('projectPickerSelect').onchange = (e) => { if (e.target.value) openProjectSource({ project_id: e.target.value }); };
$('clipPickerSelect').onchange = (e) => { if (e.target.value) openProjectSource({ clip_file: e.target.value }); };
$('uploadPickerSelect').onchange = (e) => { if (e.target.value) openProjectSource({ upload_file: e.target.value }); };

$('studioAssetUpload').onchange = async (e) => {
  const file = e.target.files?.[0];
  if (!file) return;
  $('assetUploadStatus').textContent = `Uploading ${file.name}...`;
  const fd = new FormData();
  fd.append('file', file);
  try {
    const res = await fetch('/api/studio/upload_asset', { method: 'POST', body: fd });
    const d = await res.json();
    if (!res.ok) throw new Error(d.error || 'Upload failed');
    $('assetUploadStatus').textContent = `Uploaded: ${d.filename}`;
    await refreshCatalogPickers();
    if (d.kind === 'video') openProjectSource({ upload_file: d.filename });
    showToast(`Uploaded ${d.kind}: ${file.name}`);
  } catch (err) {
    $('assetUploadStatus').textContent = `Error: ${err.message}`;
    showToast(err.message, 'error');
  }
};

$('btnAddOverlayClip').onclick = () => {
  if (!StudioState.project) return;
  const f = $('overlayAssetSelect').value;
  if (!f) return showToast('Select an overlay video or image first', 'info');
  pushUndoSnapshot();
  const dur = getTimelineDuration();
  StudioState.project.tracks.overlay_clips.push({
    id: `ov_${Date.now().toString(36)}`, label: f.slice(0, 18), file: f,
    start: 0, end: Math.min(dur, 5.0), x: 65, y: 12, scale: 30, opacity: 1.0, visible: true,
  });
  StudioState.selected = { track: 'overlay', index: StudioState.project.tracks.overlay_clips.length - 1 };
  renderTimeline(); scheduleAutoSave();
};

// Subtitle Styling & Presets
$('subPresetSelect').onchange = (e) => {
  if (!StudioState.project) return;
  pushUndoSnapshot();
  const val = e.target.value;
  const ss = StudioState.project.subtitle_style;
  if (val.startsWith('custom:')) {
    const k = val.slice(7);
    const cp = StudioState.customPresets[k]?.style;
    if (cp) Object.assign(ss, cp, { preset: val });
  } else if (SUBTITLE_PRESETS[val]) {
    Object.assign(ss, SUBTITLE_PRESETS[val], { preset: val });
  } else {
    ss.preset = val;
  }
  syncUIFromProject(); scheduleAutoSave();
};

$('btnSaveCustomPreset').onclick = async () => {
  if (!StudioState.project) return;
  const name = $('customPresetName').value.trim();
  if (!name) return showToast('Enter a preset name first', 'info');
  const res = await fetch('/api/studio/presets', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, style: StudioState.project.subtitle_style }),
  });
  if (res.ok) {
    $('customPresetName').value = '';
    await refreshCatalogPickers();
    showToast(`Saved custom preset "${name}"!`);
  }
};

const bindSubStyle = (elId, key, parseFn = (v) => v) => {
  $(elId).addEventListener('input', (e) => {
    if (!StudioState.project) return;
    StudioState.project.subtitle_style[key] = parseFn(e.target.value);
    updatePreviewDisplay(); scheduleAutoSave();
  });
};
bindSubStyle('subAnimSelect', 'animation');
bindSubStyle('subFontSelect', 'font');
bindSubStyle('subFontSize', 'font_size', (v) => parseInt(v, 10) || 70);
bindSubStyle('subColor', 'color');
bindSubStyle('subHighlightColor', 'highlight_color');
bindSubStyle('subOutlineColor', 'outline_color');
bindSubStyle('subOutlineW', 'outline_width', (v) => parseInt(v, 10) || 0);
bindSubStyle('subShadow', 'shadow', (v) => parseInt(v, 10) || 0);
bindSubStyle('subBgOpacity', 'bg_opacity', (v) => Math.max(0, Math.min(1, (parseFloat(v) || 0) / 100)));
bindSubStyle('subPosition', 'position');
bindSubStyle('subAlign', 'alignment');
bindSubStyle('editHookHeadline', 'hook_headline');

$('editShowHookHeader').onchange = (e) => { if (!StudioState.project) return; StudioState.project.subtitle_style.show_hook_header = e.target.checked; updatePreviewDisplay(); scheduleAutoSave(); };
$('editEnableEmojis').onchange = (e) => { if (!StudioState.project) return; StudioState.project.subtitle_style.enable_emojis = e.target.checked; updatePreviewDisplay(); scheduleAutoSave(); };

document.querySelectorAll('.nudge-btn').forEach((b) => {
  b.onclick = () => {
    if (!StudioState.project) return;
    pushUndoSnapshot();
    const d = parseFloat(b.dataset.shift || '0');
    const tot = getTimelineDuration();
    StudioState.project.subtitles.forEach((w) => {
      const len = Math.max(0.1, w.end - w.start);
      w.start = Number(Math.max(0, Math.min(tot - len, w.start + d)).toFixed(2));
      w.end = Number((w.start + len).toFixed(2));
    });
    renderWordsEditor(); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave();
  };
});

$('btnAddWord').onclick = () => {
  if (!StudioState.project) return;
  pushUndoSnapshot();
  const s = Number(StudioState.playheadTime.toFixed(2));
  StudioState.project.subtitles.push({ word: 'TEXT', start: s, end: Number((s + 0.6).toFixed(2)), emoji: '' });
  StudioState.project.subtitles.sort((a, b) => a.start - b.start);
  renderWordsEditor(); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave();
};

$('btnRetranscribe').onclick = async () => {
  if (!StudioState.project) return;
  const sm = StudioState.project.source_media;
  const vc = StudioState.project.tracks.video_clips[0];
  if (!vc) return;
  $('btnRetranscribe').disabled = true;
  $('btnRetranscribe').textContent = '⏳...';
  try {
    const res = await fetch('/api/studio/retranscribe', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_video: sm.type === 'upload' ? sm.filename : '',
        video_file: sm.type === 'clip' ? sm.filename : '',
        start_time: vc.start, end_time: vc.end,
      }),
    });
    const data = await res.json();
    if (res.ok && data.words?.length) {
      pushUndoSnapshot();
      StudioState.project.subtitles = data.words;
      renderWordsEditor(); renderTimeline(); updatePreviewDisplay(); scheduleAutoSave();
      showToast(`Re-synced ${data.words.length} words!`);
    } else showToast(data.error || 'No speech detected', 'error');
  } finally {
    $('btnRetranscribe').disabled = false;
    $('btnRetranscribe').textContent = '🤖 Re-Sync';
  }
};

// Audio Panel Controls
$('audioModeSelect').onchange = (e) => { if (!StudioState.project) return; pushUndoSnapshot(); StudioState.project.tracks.audio.mode = e.target.value; applyPreviewAudioSettings(); renderTimeline(); scheduleAutoSave(); };
$('origAudioVol').oninput = (e) => { if (!StudioState.project) return; const v = parseFloat(e.target.value) / 100; StudioState.project.tracks.audio.original_volume = v; $('origVolLabel').textContent = `${e.target.value}%`; applyPreviewAudioSettings(); renderTimeline(); scheduleAutoSave(); };
$('origAudioMute').onchange = (e) => { if (!StudioState.project) return; pushUndoSnapshot(); StudioState.project.tracks.audio.original_muted = e.target.checked; applyPreviewAudioSettings(); renderTimeline(); scheduleAutoSave(); };
$('audioFadeIn').onchange = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.fade_in = parseFloat(e.target.value) || 0; scheduleAutoSave(); };
$('audioFadeOut').onchange = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.fade_out = parseFloat(e.target.value) || 0; scheduleAutoSave(); };
$('audioTrimStart').onchange = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.audio_trim_start = Math.max(0, parseFloat(e.target.value) || 0); renderTimeline(); scheduleAutoSave(); };
$('audioTrimEnd').onchange = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.audio_trim_end = Math.max(0.2, parseFloat(e.target.value) || 1); renderTimeline(); scheduleAutoSave(); };
$('bgmSelect').onchange = (e) => { if (!StudioState.project) return; pushUndoSnapshot(); StudioState.project.tracks.audio.bgm_file = e.target.value; renderTimeline(); scheduleAutoSave(); };
$('bgmVol').oninput = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.bgm_volume = parseFloat(e.target.value) / 100; $('bgmVolLabel').textContent = `${e.target.value}%`; $('bgmPreviewAudio').volume = Math.min(1, StudioState.project.tracks.audio.bgm_volume); scheduleAutoSave(); };
$('replaceAudioSelect').onchange = (e) => { if (!StudioState.project) return; pushUndoSnapshot(); StudioState.project.tracks.audio.replacement_file = e.target.value; renderTimeline(); scheduleAutoSave(); };
$('audioSyncOffset').oninput = (e) => { if (!StudioState.project) return; StudioState.project.tracks.audio.sync_offset = parseFloat(e.target.value) || 0; $('syncOffLabel').textContent = `${e.target.value}s`; scheduleAutoSave(); };

// Text & Graphics Buttons
document.querySelectorAll('.gfx-add-btn').forEach((btn) => {
  btn.onclick = () => {
    if (!StudioState.project) return;
    pushUndoSnapshot();
    const kind = btn.dataset.kind;
    const defaults = {
      title: { text: 'MAIN VIRAL TITLE', x: 50, y: 18, size: 54, color: '#FFFFFF', bg_opacity: 0 },
      heading: { text: 'KEY INSIGHT', x: 50, y: 24, size: 44, color: '#FFE600', bg_opacity: 0.7 },
      lower_third: { text: 'Host Name • Creator', x: 35, y: 78, size: 34, color: '#38BDF8', bg_opacity: 0.8 },
      callout: { text: '⚡ WATCH THIS!', x: 70, y: 35, size: 36, color: '#FFFFFF', bg_opacity: 0.75 },
      shape: { text: 'SUBSCRIBE', x: 50, y: 85, size: 34, color: '#EF4444', bg_opacity: 0.85 },
      watermark: { text: '@MoneyClip', x: 82, y: 92, size: 28, color: '#FFFFFF', bg_opacity: 0, opacity: 0.65 },
    }[kind] || { text: 'TEXT', x: 50, y: 50, size: 42, color: '#FFFFFF', bg_opacity: 0.5 };

    const s = Number(StudioState.playheadTime.toFixed(2));
    const e = Number(Math.min(getTimelineDuration(), s + 4.0).toFixed(2));
    StudioState.project.tracks.text_overlays.push({
      id: `tx_${Date.now().toString(36)}`, kind, image_file: '', font: 'DejaVuSans-Bold', bg_color: '#000000',
      opacity: defaults.opacity ?? 1.0, start: s, end: e, animation: 'fade', ...defaults,
    });
    StudioState.selected = { track: 'graphics', index: StudioState.project.tracks.text_overlays.length - 1 };
    renderTextOverlaysList(); renderTimeline(); renderPropertiesInspector(); updatePreviewDisplay(); scheduleAutoSave();
  };
});

$('btnAddLogoOverlay').onclick = () => {
  if (!StudioState.project) return;
  const img = $('logoAssetSelect').value;
  if (!img) return showToast('Select an uploaded PNG/JPG logo first', 'info');
  pushUndoSnapshot();
  StudioState.project.tracks.text_overlays.push({
    id: `lg_${Date.now().toString(36)}`, kind: 'logo', text: '', image_file: img,
    x: 84, y: 12, size: 18, color: '#FFFFFF', bg_opacity: 0, opacity: 0.9,
    start: 0, end: getTimelineDuration(), animation: 'none',
  });
  StudioState.selected = { track: 'graphics', index: StudioState.project.tracks.text_overlays.length - 1 };
  renderTextOverlaysList(); renderTimeline(); renderPropertiesInspector(); updatePreviewDisplay(); scheduleAutoSave();
};

// Aspect Ratio, Reframe, Effects & Export Settings
$('editAspectRatio').onchange = (e) => {
  if (!StudioState.project) return;
  pushUndoSnapshot();
  StudioState.project.aspect_ratio.preset = e.target.value;
  $('customDimsRow').style.display = e.target.value === 'custom' ? 'grid' : 'none';
  updateStageAspect(); scheduleAutoSave();
};
$('customArW').onchange = (e) => { if (!StudioState.project) return; StudioState.project.aspect_ratio.custom_w = parseInt(e.target.value, 10) || 1080; updateStageAspect(); scheduleAutoSave(); };
$('customArH').onchange = (e) => { if (!StudioState.project) return; StudioState.project.aspect_ratio.custom_h = parseInt(e.target.value, 10) || 1920; updateStageAspect(); scheduleAutoSave(); };
$('editReframeMode').onchange = (e) => { if (!StudioState.project) return; StudioState.project.aspect_ratio.reframe_mode = e.target.value; scheduleAutoSave(); };

[['editDynamicZoom', 'dynamic_zoom'], ['editProgressBar', 'progress_bar'], ['editColorPop', 'color_pop'], ['editAudioBoost', 'audio_boost'], ['editHookSfx', 'hook_sfx'], ['editSeamlessLoop', 'seamless_loop']].forEach(([elId, k]) => {
  $(elId).onchange = (e) => { if (!StudioState.project) return; StudioState.project.effects[k] = e.target.checked; updatePreviewDisplay(); scheduleAutoSave(); };
});

$('expResolution').onchange = (e) => { if (StudioState.project) { StudioState.project.export_settings.resolution = e.target.value; scheduleAutoSave(); } };
$('expFps').onchange = (e) => { if (StudioState.project) { StudioState.project.export_settings.fps = parseInt(e.target.value, 10) || 30; scheduleAutoSave(); } };
$('expFormat').onchange = (e) => { if (StudioState.project) { StudioState.project.export_settings.format = e.target.value; scheduleAutoSave(); } };
$('expQuality').onchange = (e) => {
  if (!StudioState.project) return;
  StudioState.project.export_settings.quality = e.target.value;
  $('customCrfRow').style.display = e.target.value === 'custom' ? 'block' : 'none';
  scheduleAutoSave();
};
$('expCustomCrf').oninput = (e) => {
  $('crfLabel').textContent = e.target.value;
  if (StudioState.project) { StudioState.project.export_settings.custom_crf = parseInt(e.target.value, 10) || 20; scheduleAutoSave(); }
};

// Track Visibility & Lock toggles
document.querySelectorAll('.trk-eye').forEach((b) => {
  b.onclick = () => {
    if (!StudioState.project) return;
    const t = b.dataset.track;
    const st = StudioState.project.tracks.track_states[t];
    st.visible = !st.visible;
    applyPreviewAudioSettings();
    renderTimeline(); updatePreviewDisplay(); scheduleAutoSave();
  };
});
document.querySelectorAll('.trk-lock').forEach((b) => {
  b.onclick = () => {
    if (!StudioState.project) return;
    const t = b.dataset.track;
    const st = StudioState.project.tracks.track_states[t];
    st.locked = !st.locked;
    renderTimeline(); scheduleAutoSave();
  };
});

// Transport & Timeline Controls
$('modeLiveBtn').onclick = () => setPreviewMode('live');
$('modeRenderedBtn').onclick = () => { if (StudioState.renderedPreviewUrl) setPreviewMode('rendered'); };
$('btnPlayPause').onclick = () => { StudioState.isPlaying ? pausePlayback() : playPlayback(); };
$('btnStepBack').onclick = () => { pausePlayback(); seekTimeline(StudioState.playheadTime - 0.5); };
$('btnStepFwd').onclick = () => { pausePlayback(); seekTimeline(StudioState.playheadTime + 0.5); };
$('btnFrameBack').onclick = () => { pausePlayback(); seekTimeline(StudioState.playheadTime - 0.1); };
$('btnFrameFwd').onclick = () => { pausePlayback(); seekTimeline(StudioState.playheadTime + 0.1); };
$('playbackSpeedSelect').onchange = (e) => { $('studioVideo').playbackRate = parseFloat(e.target.value || '1'); };
$('btnPreviewMute').onclick = () => {
  if (!StudioState.project) return;
  StudioState.project.tracks.audio.original_muted = !StudioState.project.tracks.audio.original_muted;
  $('origAudioMute').checked = StudioState.project.tracks.audio.original_muted;
  $('btnPreviewMute').textContent = StudioState.project.tracks.audio.original_muted ? '🔇' : '🔊';
  applyPreviewAudioSettings(); renderTimeline();
};
$('previewVolSlider').oninput = applyPreviewAudioSettings;
$('btnFullscreen').onclick = () => {
  const el = $('studioStage');
  if (!document.fullscreenElement) el.requestFullscreen?.().catch(() => {});
  else document.exitFullscreen?.();
};

$('btnSplitAtPlayhead').onclick = splitClipAtPlayhead;
$('btnDupSelected').onclick = duplicateSelectedItem;
$('btnMoveLeft').onclick = () => reorderSelectedClip(-1);
$('btnMoveRight').onclick = () => reorderSelectedClip(1);
$('btnDeleteSelected').onclick = deleteSelectedItem;

$('timelineZoomSlider').oninput = (e) => { StudioState.zoom = parseFloat(e.target.value) || 1; renderTimeline(); };
$('btnZoomOut').onclick = () => { StudioState.zoom = Math.max(1, StudioState.zoom - 0.5); $('timelineZoomSlider').value = StudioState.zoom; renderTimeline(); };
$('btnZoomIn').onclick = () => { StudioState.zoom = Math.min(6, StudioState.zoom + 0.5); $('timelineZoomSlider').value = StudioState.zoom; renderTimeline(); };

$('projectNameInput').oninput = (e) => { if (StudioState.project) { StudioState.project.project_name = e.target.value; scheduleAutoSave(); } };
$('btnUndo').onclick = undo;
$('btnRedo').onclick = redo;
$('btnSaveProject').onclick = () => saveProjectToServer(true);
$('btnDuplicateProject').onclick = async () => {
  if (!StudioState.project) return;
  const res = await fetch(`/api/studio/project/${encodeURIComponent(StudioState.project.project_id)}/duplicate`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({}),
  });
  const d = await res.json();
  if (res.ok && d.project) {
    await refreshCatalogPickers();
    openProjectSource({ project_id: d.project.project_id });
    showToast(`Duplicated as "${d.project.project_name}"`);
  }
};

// Versions Modal
$('btnVersionsModal').onclick = async () => {
  if (!StudioState.project) return;
  const res = await fetch(`/api/studio/project/${encodeURIComponent(StudioState.project.project_id)}/versions`);
  const d = await res.json();
  const body = $('versionsListBody');
  const vers = d.versions || [];
  body.innerHTML = vers.length ? vers.map((v) => `
    <div class="ver-row">
      <span><strong>v${v.version}</strong> — ${esc(v.project_name)} <small>(${esc(v.updated_at)})</small></span>
      <button type="button" class="btn-mini ver-restore-btn" data-ver="${v.version}">Restore</button>
    </div>
  `).join('') : '<div class="empty-row">No saved versions yet. Click 💾 Save to create a snapshot.</div>';
  body.querySelectorAll('.ver-restore-btn').forEach((b) => {
    b.onclick = async () => {
      const r2 = await fetch(`/api/studio/project/${encodeURIComponent(StudioState.project.project_id)}/restore`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ version: parseInt(b.dataset.ver, 10) }),
      });
      const d2 = await r2.json();
      if (r2.ok && d2.project) {
        StudioState.project = d2.project;
        $('versionsModal').style.display = 'none';
        syncUIFromProject();
        showToast(`Restored version v${d2.project.version}`);
      }
    };
  });
  $('versionsModal').style.display = 'flex';
};
$('closeVersionsModal').onclick = () => { $('versionsModal').style.display = 'none'; };

$('btnHelpGuide').onclick = () => { $('helpGuideModal').style.display = 'flex'; };
$('closeHelpModal').onclick = () => { $('helpGuideModal').style.display = 'none'; };

// Context Menu
function openContextMenu(e, track, index) {
  e.preventDefault();
  StudioState.selected = { track, index };
  renderTimeline();
  const m = $('timelineContextMenu');
  m.style.left = `${Math.min(window.innerWidth - 170, e.clientX)}px`;
  m.style.top = `${Math.min(window.innerHeight - 130, e.clientY)}px`;
  m.style.display = 'flex';
}
document.addEventListener('click', () => { $('timelineContextMenu').style.display = 'none'; });
$('timelineContextMenu').querySelectorAll('button').forEach((b) => {
  b.onclick = () => {
    const act = b.dataset.act;
    if (act === 'split') splitClipAtPlayhead();
    else if (act === 'duplicate') duplicateSelectedItem();
    else if (act === 'delete') deleteSelectedItem();
  };
});

// Preview & Export Triggers + Cancel
$('renderPreviewBtn').onclick = () => triggerProjectRender('preview');
$('exportClipBtn').onclick = () => triggerProjectRender('export');
$('btnPanelExport').onclick = () => triggerProjectRender('export');
$('btnCancelRender').onclick = async () => {
  if (!StudioState.activeRenderTaskId) return;
  await fetch(`/api/studio/cancel/${encodeURIComponent(StudioState.activeRenderTaskId)}`, { method: 'POST' });
  showToast('Cancelling render...', 'info');
};

// Keyboard Shortcuts
document.addEventListener('keydown', (e) => {
  const activeTag = document.activeElement?.tagName;
  const typing = ['INPUT', 'SELECT', 'TEXTAREA'].includes(activeTag);
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') { e.preventDefault(); undo(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') { e.preventDefault(); redo(); return; }
  if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 's') { e.preventDefault(); saveProjectToServer(true); return; }
  if (typing) return;
  if (e.code === 'Space') { e.preventDefault(); $('btnPlayPause').click(); }
  else if (e.key.toLowerCase() === 's') { splitClipAtPlayhead(); }
  else if (e.key === 'ArrowLeft') { e.preventDefault(); $('btnStepBack').click(); }
  else if (e.key === 'ArrowRight') { e.preventDefault(); $('btnStepFwd').click(); }
  else if (e.key === 'Delete') { deleteSelectedItem(); }
});

// Boot Studio
(async function init() {
  await refreshCatalogPickers();
  const params = new URLSearchParams(window.location.search);
  const clipParam = params.get('clip');
  const projParam = params.get('project');
  if (projParam) {
    await openProjectSource({ project_id: projParam });
  } else if (clipParam) {
    await openProjectSource({ clip_file: clipParam });
  } else if (StudioState.catalog.projects?.length) {
    await openProjectSource({ project_id: StudioState.catalog.projects[0].project_id });
  } else if (StudioState.catalog.clips?.length) {
    await openProjectSource({ clip_file: StudioState.catalog.clips[0].video_file });
  } else if (StudioState.catalog.uploads?.length) {
    await openProjectSource({ upload_file: StudioState.catalog.uploads[0] });
  }
})();
