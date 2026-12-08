/* Money Clip Studio — Interactive NLE Timeline Editor */

const PRESET_COLORS = {
  hormozi: '#FFE600',
  mrbeast: '#00FF66',
  cyberpunk: '#00FFFF',
  sunset: '#FF00FF',
  devin: '#FFD700',
  minimal_clean: '#00AAFF',
  ali_abdaal: '#FFF066',
  iman_gadzhi: '#E5C378',
  gaming_rgb: '#00FF00',
  vhs_retro: '#FF8C00',
  crimson_urgent: '#FF1E27',
};

const state = {
  clip: null,
  hasSource: false,
  sourceDuration: 30.0,
  trimStart: 0.0,
  trimEnd: 20.0,
  words: [], // [{word, start, end, emoji}] clip-relative (0 -> clipDur)
  selectedWordIdx: -1,
  previewMode: 'live', // 'live' | 'rendered'
  renderedPreviewUrl: '',
  isDraggingPlayhead: false,
};

// DOM Elements
const studioClipSelect = document.getElementById('studioClipSelect');
const renderPreviewBtn = document.getElementById('renderPreviewBtn');
const exportClipBtn = document.getElementById('exportClipBtn');
const studioDownloadLink = document.getElementById('studioDownloadLink');
const sourceModeBadge = document.getElementById('sourceModeBadge');

const studioStage = document.getElementById('studioStage');
const studioVideo = document.getElementById('studioVideo');
const renderedPreviewVideo = document.getElementById('renderedPreviewVideo');
const liveOverlayLayer = document.getElementById('liveOverlayLayer');
const liveHookEmoji = document.getElementById('liveHookEmoji');
const liveHookBanner = document.getElementById('liveHookBanner');
const liveCaptionEmoji = document.getElementById('liveCaptionEmoji');
const liveCaptionBox = document.getElementById('liveCaptionBox');
const liveProgressTrack = document.getElementById('liveProgressTrack');
const liveProgressFill = document.getElementById('liveProgressFill');

const modeLiveBtn = document.getElementById('modeLiveBtn');
const modeRenderedBtn = document.getElementById('modeRenderedBtn');

const btnPlayPause = document.getElementById('btnPlayPause');
const btnStepBack = document.getElementById('btnStepBack');
const btnStepFwd = document.getElementById('btnStepFwd');
const btnJumpIn = document.getElementById('btnJumpIn');
const btnJumpOut = document.getElementById('btnJumpOut');
const chkLoopTrim = document.getElementById('chkLoopTrim');
const timePlayhead = document.getElementById('timePlayhead');
const timeClipDur = document.getElementById('timeClipDur');

const inputTrimStart = document.getElementById('inputTrimStart');
const inputTrimEnd = document.getElementById('inputTrimEnd');
const trimDurationLabel = document.getElementById('trimDurationLabel');
const btnSetIn = document.getElementById('btnSetIn');
const btnSetOut = document.getElementById('btnSetOut');

const timelineContainer = document.getElementById('timelineContainer');
const timelinePlayhead = document.getElementById('timelinePlayhead');
const rulerLane = document.getElementById('rulerLane');
const videoTrimLane = document.getElementById('videoTrimLane');
const trimMaskLeft = document.getElementById('trimMaskLeft');
const trimMaskRight = document.getElementById('trimMaskRight');
const trimActiveRegion = document.getElementById('trimActiveRegion');
const trimHandleLeft = document.getElementById('trimHandleLeft');
const trimHandleRight = document.getElementById('trimHandleRight');
const trimRegionLabel = document.getElementById('trimRegionLabel');
const subtitleBlocksLane = document.getElementById('subtitleBlocksLane');
const hookTrackBlock = document.getElementById('hookTrackBlock');

const wordsEditorList = document.getElementById('wordsEditorList');
const btnAddWord = document.getElementById('btnAddWord');
const btnRetranscribe = document.getElementById('btnRetranscribe');

const studioProgressBarWrap = document.getElementById('studioProgressBarWrap');
const studioProgressMsg = document.getElementById('studioProgressMsg');
const studioProgressFill = document.getElementById('studioProgressFill');
const studioProgressPct = document.getElementById('studioProgressPct');

// Style & Hook Inputs
const editClipTitle = document.getElementById('editClipTitle');
const editHookHeadline = document.getElementById('editHookHeadline');
const editSubtitlePreset = document.getElementById('editSubtitlePreset');
const editReframeMode = document.getElementById('editReframeMode');
const editAspectRatio = document.getElementById('editAspectRatio');
const editVideoQuality = document.getElementById('editVideoQuality');
const editShowHookHeader = document.getElementById('editShowHookHeader');
const editEnableEmojis = document.getElementById('editEnableEmojis');
const editDynamicZoom = document.getElementById('editDynamicZoom');
const editProgressBar = document.getElementById('editProgressBar');
const editColorPop = document.getElementById('editColorPop');
const editAudioBoost = document.getElementById('editAudioBoost');
const editHookSfx = document.getElementById('editHookSfx');
const editSeamlessLoop = document.getElementById('editSeamlessLoop');

function showToast(msg, type = 'success') {
  const c = document.getElementById('toastContainer');
  if (!c) return;
  const t = document.createElement('div');
  t.className = `toast toast-${type}`;
  t.textContent = msg;
  c.appendChild(t);
  setTimeout(() => t.remove(), 3200);
}

function fmtSec(sec) {
  const s = Math.max(0, Number(sec || 0));
  const mins = Math.floor(s / 60);
  const rem = (s % 60).toFixed(2).padStart(5, '0');
  return `${String(mins).padStart(2, '0')}:${rem}`;
}

function escapeHtml(s) {
  return String(s ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function getClipDuration() {
  return Math.max(0.5, state.trimEnd - state.trimStart);
}

function extractFirstEmoji(text) {
  const m = String(text || '').match(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2300}-\u{23FF}]/u);
  return m ? m[0] : '';
}

function stripEmojis(text) {
  return String(text || '').replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}\u{2300}-\u{23FF}\u{FE0F}\u{200D}]/gu, '').trim();
}

// Inspector Tabs
document.querySelectorAll('.insp-tab').forEach(btn => {
  btn.addEventListener('click', () => {
    document.querySelectorAll('.insp-tab').forEach(b => b.classList.remove('active'));
    btn.classList.add('active');
    const tab = btn.dataset.tab;
    document.getElementById('tabSubtitles').style.display = tab === 'subtitles' ? 'flex' : 'none';
    document.getElementById('tabStyle').style.display = tab === 'style' ? 'block' : 'none';
  });
});

// Preview Mode Switcher
function setPreviewMode(mode) {
  state.previewMode = mode;
  modeLiveBtn.classList.toggle('active', mode === 'live');
  modeRenderedBtn.classList.toggle('active', mode === 'rendered');

  if (mode === 'live') {
    renderedPreviewVideo.pause();
    renderedPreviewVideo.style.display = 'none';
    studioVideo.style.display = 'block';
    liveOverlayLayer.style.display = 'flex';
  } else {
    studioVideo.pause();
    studioVideo.style.display = 'none';
    liveOverlayLayer.style.display = 'none';
    renderedPreviewVideo.style.display = 'block';
    if (state.renderedPreviewUrl && renderedPreviewVideo.src !== location.origin + state.renderedPreviewUrl) {
      renderedPreviewVideo.src = state.renderedPreviewUrl;
    }
    renderedPreviewVideo.play().catch(() => {});
  }
}

modeLiveBtn.addEventListener('click', () => setPreviewMode('live'));
modeRenderedBtn.addEventListener('click', () => {
  if (state.renderedPreviewUrl) setPreviewMode('rendered');
});

function updateStageAspect() {
  const ar = editAspectRatio.value || '9:16';
  studioStage.className = 'studio-stage ratio-' + ar.replace(':', '-');
}

// Load Clips List & Initial Clip
async function initStudio() {
  try {
    const res = await fetch('/api/studio/list');
    const data = await res.json();
    const clips = data.clips || [];

    studioClipSelect.innerHTML = '';
    if (!clips.length) {
      studioClipSelect.innerHTML = '<option value="">No clips in library yet — generate one first</option>';
      sourceModeBadge.textContent = 'No Clip Loaded';
      return;
    }

    clips.forEach(c => {
      const opt = document.createElement('option');
      opt.value = c.video_file;
      opt.textContent = `${c.title || c.video_file} (${c.duration || '?'}s)`;
      studioClipSelect.appendChild(opt);
    });

    const params = new URLSearchParams(window.location.search);
    const reqClip = params.get('clip');
    const targetClip = (reqClip && clips.some(c => c.video_file === reqClip))
      ? reqClip
      : clips[0].video_file;

    studioClipSelect.value = targetClip;
    await loadClipIntoStudio(targetClip);
  } catch (err) {
    console.error('Studio init error:', err);
    showToast('Failed to load studio clips', 'error');
  }
}

studioClipSelect.addEventListener('change', () => {
  if (studioClipSelect.value) {
    const url = new URL(window.location);
    url.searchParams.set('clip', studioClipSelect.value);
    window.history.replaceState({}, '', url);
    loadClipIntoStudio(studioClipSelect.value);
  }
});

async function loadClipIntoStudio(videoFile) {
  try {
    const res = await fetch(`/api/studio/clip/${encodeURIComponent(videoFile)}`);
    if (!res.ok) throw new Error('Clip not found');
    const clip = await res.json();
    state.clip = clip;
    state.hasSource = Boolean(clip.has_source && clip.source_url);
    state.renderedPreviewUrl = '';
    modeRenderedBtn.disabled = true;
    studioDownloadLink.style.display = 'none';
    setPreviewMode('live');

    const cfg = clip.settings || {};
    editClipTitle.value = clip.title || '';
    editHookHeadline.value = clip.hook_headline || '';
    editSubtitlePreset.value = cfg.subtitle_preset || 'hormozi';
    editReframeMode.value = cfg.reframe_mode || 'blurred_background';
    editAspectRatio.value = cfg.aspect_ratio || clip.aspect_ratio || '9:16';
    editVideoQuality.value = cfg.video_quality || clip.quality || '1080p';
    editShowHookHeader.checked = cfg.show_hook_header ?? true;
    editEnableEmojis.checked = cfg.enable_emojis ?? true;
    editDynamicZoom.checked = cfg.enable_dynamic_zoom ?? true;
    editProgressBar.checked = cfg.enable_progress_bar ?? true;
    editColorPop.checked = cfg.enable_color_pop ?? true;
    editAudioBoost.checked = cfg.enable_audio_boost ?? true;
    editHookSfx.checked = cfg.enable_hook_sfx ?? true;
    editSeamlessLoop.checked = cfg.enable_seamless_loop ?? true;
    updateStageAspect();

    // Clone words cleanly
    state.words = (clip.words || []).map(w => ({
      word: String(w.word || ''),
      start: Number(w.start || 0),
      end: Number(w.end || 0.3),
      emoji: String(w.emoji || ''),
    }));

    if (state.hasSource) {
      sourceModeBadge.textContent = '🎞️ Full Source Trim Mode';
      sourceModeBadge.className = 'source-mode-badge badge-source-ok';
      studioVideo.src = clip.source_url;
      state.sourceDuration = Math.max(
        Number(clip.original_duration || 30),
        Number(clip.end_time || 25)
      );
      state.trimStart = Math.max(0, Number(clip.start_time || 0));
      state.trimEnd = Math.min(state.sourceDuration, Math.max(state.trimStart + 2, Number(clip.end_time || state.trimStart + 20)));
    } else {
      sourceModeBadge.textContent = '✂️ Rendered Clip Mode';
      sourceModeBadge.className = 'source-mode-badge badge-clip-only';
      studioVideo.src = clip.preview_url;
      const d = Number(clip.duration || 20);
      state.sourceDuration = d;
      state.trimStart = 0.0;
      state.trimEnd = d;
    }

    studioVideo.onloadedmetadata = () => {
      if (studioVideo.duration && !isNaN(studioVideo.duration)) {
        state.sourceDuration = studioVideo.duration;
        state.trimEnd = Math.min(state.trimEnd, state.sourceDuration);
      }
      studioVideo.currentTime = state.trimStart;
      renderAllUI();
    };

    renderPreviewBtn.disabled = false;
    exportClipBtn.disabled = false;
    renderAllUI();
    showToast(`Loaded "${clip.title}" in Studio`);
  } catch (err) {
    console.error(err);
    showToast(`Error loading clip: ${err.message}`, 'error');
  }
}

function renderAllUI() {
  updateTrimUI();
  renderRuler();
  renderSubtitleBlocksOnTimeline();
  renderWordsInspector();
  updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
}

// Trim UI & Ruler
function updateTrimUI() {
  const total = Math.max(1, state.sourceDuration);
  const clipDur = getClipDuration();

  inputTrimStart.max = Math.max(0, state.trimEnd - 1).toFixed(2);
  inputTrimStart.value = state.trimStart.toFixed(2);
  inputTrimEnd.min = Math.min(total, state.trimStart + 1).toFixed(2);
  inputTrimEnd.max = total.toFixed(2);
  inputTrimEnd.value = state.trimEnd.toFixed(2);
  trimDurationLabel.textContent = `${clipDur.toFixed(1)}s`;
  timeClipDur.textContent = fmtSec(clipDur);

  const leftPct = (state.trimStart / total) * 100;
  const rightPct = (state.trimEnd / total) * 100;
  const widthPct = Math.max(1, rightPct - leftPct);

  trimMaskLeft.style.width = `${leftPct}%`;
  trimActiveRegion.style.left = `${leftPct}%`;
  trimActiveRegion.style.width = `${widthPct}%`;
  trimMaskRight.style.left = `${rightPct}%`;
  trimMaskRight.style.width = `${Math.max(0, 100 - rightPct)}%`;
  trimRegionLabel.textContent = `${state.trimStart.toFixed(1)}s → ${state.trimEnd.toFixed(1)}s (${clipDur.toFixed(1)}s)`;

  // Hook Track Bar (0 -> 4.5s inside trimmed window)
  const hookDur = Math.min(4.5, clipDur);
  hookTrackBlock.style.left = `${leftPct}%`;
  hookTrackBlock.style.width = `${(hookDur / total) * 100}%`;
  hookTrackBlock.style.display = editShowHookHeader.checked ? 'flex' : 'none';
}

function renderRuler() {
  const total = Math.max(1, state.sourceDuration);
  const step = total <= 30 ? 2 : total <= 120 ? 10 : total <= 300 ? 30 : 60;
  let html = '';
  for (let t = 0; t <= total; t += step) {
    const pct = (t / total) * 100;
    html += `<div class="ruler-tick" style="left:${pct}%"><span>${fmtSec(t).slice(0, 5)}</span></div>`;
  }
  rulerLane.innerHTML = html;
}

// Render Subtitle Blocks on Timeline Track 2
function renderSubtitleBlocksOnTimeline() {
  const total = Math.max(1, state.sourceDuration);
  subtitleBlocksLane.innerHTML = '';

  state.words.forEach((w, idx) => {
    const absStart = state.trimStart + w.start;
    const absEnd = state.trimStart + w.end;
    if (absEnd < state.trimStart || absStart > state.trimEnd) return;

    const leftPct = (Math.max(state.trimStart, absStart) / total) * 100;
    const widthPct = Math.max(0.5, ((Math.min(state.trimEnd, absEnd) - Math.max(state.trimStart, absStart)) / total) * 100);

    const block = document.createElement('div');
    block.className = 'sub-tl-block' + (idx === state.selectedWordIdx ? ' selected' : '');
    block.style.left = `${leftPct}%`;
    block.style.width = `${widthPct}%`;
    block.title = `${w.word} (${w.start.toFixed(2)}s - ${w.end.toFixed(2)}s) — Drag to adjust timing`;
    block.textContent = w.emoji ? `${w.emoji} ${w.word}` : w.word;
    block.dataset.idx = idx;

    // Click or drag block horizontally to adjust word timing
    block.addEventListener('pointerdown', (e) => {
      e.stopPropagation();
      block.setPointerCapture(e.pointerId);
      state.selectedWordIdx = idx;
      const startX = e.clientX;
      const origS = w.start;
      const origE = w.end;
      const dur = origE - origS;
      const laneRect = subtitleBlocksLane.getBoundingClientRect();
      let moved = false;

      const onMove = (ev) => {
        const dx = ev.clientX - startX;
        if (Math.abs(dx) > 3) moved = true;
        const deltaSec = (dx / Math.max(1, laneRect.width)) * state.sourceDuration;
        const clipDur = getClipDuration();
        const newS = Math.max(0, Math.min(clipDur - dur, origS + deltaSec));
        w.start = Number(newS.toFixed(2));
        w.end = Number((newS + dur).toFixed(2));
        block.style.left = `${((state.trimStart + w.start) / state.sourceDuration) * 100}%`;
        updateWordRowInputs(idx, w);
        updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
      };

      const onUp = () => {
        block.releasePointerCapture(e.pointerId);
        block.removeEventListener('pointermove', onMove);
        block.removeEventListener('pointerup', onUp);
        if (!moved) {
          seekToSourceTime(state.trimStart + w.start);
        }
        renderSubtitleBlocksOnTimeline();
        highlightWordRow(idx);
      };

      block.addEventListener('pointermove', onMove);
      block.addEventListener('pointerup', onUp);
    });

    subtitleBlocksLane.appendChild(block);
  });
}

function updateWordRowInputs(idx, w) {
  const row = wordsEditorList.querySelector(`.word-row[data-idx="${idx}"]`);
  if (!row) return;
  const sIn = row.querySelector('.w-start-in');
  const eIn = row.querySelector('.w-end-in');
  if (sIn) sIn.value = w.start.toFixed(2);
  if (eIn) eIn.value = w.end.toFixed(2);
}

function highlightWordRow(idx) {
  wordsEditorList.querySelectorAll('.word-row').forEach((r, i) => {
    r.classList.toggle('active-word-row', i === idx);
  });
}

// Words Inspector Editor
function renderWordsInspector() {
  if (!state.words.length) {
    wordsEditorList.innerHTML = '<div class="empty-row">No subtitle words yet. Click "+ Word" or "🤖 AI Re-Sync".</div>';
    return;
  }

  wordsEditorList.innerHTML = state.words.map((w, idx) => `
    <div class="word-row ${idx === state.selectedWordIdx ? 'active-word-row' : ''}" data-idx="${idx}">
      <button type="button" class="w-jump-btn" title="Jump to ${w.start.toFixed(2)}s">▶</button>
      <input type="text" class="w-text-in" value="${escapeHtml(w.word)}" placeholder="Word">
      <input type="text" class="w-emoji-in" value="${escapeHtml(w.emoji || '')}" placeholder="🔥" title="Optional emoji">
      <input type="number" step="0.05" min="0" class="w-start-in" value="${w.start.toFixed(2)}" title="Start (s)">
      <input type="number" step="0.05" min="0.05" class="w-end-in" value="${w.end.toFixed(2)}" title="End (s)">
      <button type="button" class="w-snap-s" title="Set Start = Playhead">I</button>
      <button type="button" class="w-snap-e" title="Set End = Playhead">O</button>
      <button type="button" class="w-del-btn" title="Delete word">✕</button>
    </div>
  `).join('');

  wordsEditorList.querySelectorAll('.word-row').forEach((row) => {
    const idx = parseInt(row.dataset.idx, 10);
    const w = state.words[idx];

    row.querySelector('.w-jump-btn').addEventListener('click', () => {
      state.selectedWordIdx = idx;
      seekToSourceTime(state.trimStart + w.start);
      highlightWordRow(idx);
    });

    row.querySelector('.w-text-in').addEventListener('input', (e) => {
      w.word = e.target.value;
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
    });

    row.querySelector('.w-emoji-in').addEventListener('input', (e) => {
      w.emoji = e.target.value;
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
    });

    row.querySelector('.w-start-in').addEventListener('change', (e) => {
      w.start = Math.max(0, parseFloat(e.target.value) || 0);
      if (w.end <= w.start) w.end = Number((w.start + 0.3).toFixed(2));
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
    });

    row.querySelector('.w-end-in').addEventListener('change', (e) => {
      w.end = Math.max(w.start + 0.05, parseFloat(e.target.value) || (w.start + 0.3));
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
    });

    row.querySelector('.w-snap-s').addEventListener('click', () => {
      const rel = Math.max(0, (studioVideo.currentTime || state.trimStart) - state.trimStart);
      w.start = Number(rel.toFixed(2));
      if (w.end <= w.start) w.end = Number((w.start + 0.3).toFixed(2));
      renderWordsInspector();
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime);
    });

    row.querySelector('.w-snap-e').addEventListener('click', () => {
      const rel = Math.max(w.start + 0.05, (studioVideo.currentTime || state.trimStart) - state.trimStart);
      w.end = Number(rel.toFixed(2));
      renderWordsInspector();
      renderSubtitleBlocksOnTimeline();
      updateLiveOverlayAtTime(studioVideo.currentTime);
    });

    row.querySelector('.w-del-btn').addEventListener('click', () => {
      state.words.splice(idx, 1);
      renderAllUI();
    });
  });
}

// Shift All Subtitles Timing
document.querySelectorAll('.nudge-btn').forEach(btn => {
  btn.addEventListener('click', () => {
    const delta = parseFloat(btn.dataset.shift || '0');
    const clipDur = getClipDuration();
    state.words.forEach(w => {
      const dur = Math.max(0.1, w.end - w.start);
      const ns = Math.max(0, Math.min(clipDur - 0.1, w.start + delta));
      w.start = Number(ns.toFixed(2));
      w.end = Number(Math.min(clipDur, ns + dur).toFixed(2));
    });
    renderAllUI();
    showToast(`Shifted all captions by ${delta > 0 ? '+' : ''}${delta}s`);
  });
});

btnAddWord.addEventListener('click', () => {
  const rel = Math.max(0, (studioVideo.currentTime || state.trimStart) - state.trimStart);
  const clipDur = getClipDuration();
  const s = Number(Math.min(clipDur - 0.3, rel).toFixed(2));
  const e = Number(Math.min(clipDur, s + 0.5).toFixed(2));
  state.words.push({ word: 'NEW', start: s, end: e, emoji: '' });
  state.words.sort((a, b) => a.start - b.start);
  renderAllUI();
});

// Live WYSIWYG Preview Overlay Sync
function updateLiveOverlayAtTime(sourceTime) {
  const rel = Math.max(0, sourceTime - state.trimStart);
  const clipDur = getClipDuration();

  // Playhead needle position aligned across 105px track label offset + lane width
  const total = Math.max(1, state.sourceDuration);
  const phRatio = Math.max(0, Math.min(1, sourceTime / total));
  timelinePlayhead.style.left = `calc(105px + (100% - 105px) * ${phRatio.toFixed(6)})`;
  timePlayhead.textContent = fmtSec(rel);

  // Retention Progress Bar
  liveProgressTrack.style.display = editProgressBar.checked ? 'block' : 'none';
  const accent = PRESET_COLORS[editSubtitlePreset.value] || '#FFE600';
  liveProgressFill.style.backgroundColor = accent;
  liveProgressFill.style.width = `${Math.min(100, (rel / clipDur) * 100)}%`;

  // Hook Banner (0 -> 4.5s)
  const hookRaw = editHookHeadline.value.trim();
  const showHook = editShowHookHeader.checked && hookRaw && rel <= Math.min(4.5, clipDur);
  liveHookBanner.style.display = showHook ? 'block' : 'none';
  liveHookBanner.style.color = accent;
  liveHookBanner.textContent = stripEmojis(hookRaw).toUpperCase() || hookRaw.toUpperCase();

  const hEmoji = extractFirstEmoji(hookRaw) || '🔥';
  liveHookEmoji.style.display = (showHook && editEnableEmojis.checked) ? 'block' : 'none';
  liveHookEmoji.textContent = hEmoji;

  // Active 2-word Karaoke Subtitle Chunk
  let activeIdx = state.words.findIndex(w => rel >= w.start && rel <= w.end);
  if (activeIdx === -1) {
    // Hold visible during natural small gaps inside a chunk
    const nextIdx = state.words.findIndex(w => w.start > rel);
    if (nextIdx > 0 && (state.words[nextIdx].start - state.words[nextIdx - 1].end) <= 0.45) {
      activeIdx = nextIdx - 1;
    }
  }

  if (activeIdx === -1) {
    liveCaptionBox.innerHTML = '';
    liveCaptionBox.style.display = 'none';
    liveCaptionEmoji.style.display = 'none';
    return;
  }

  const chunkStartIdx = Math.floor(activeIdx / 2) * 2;
  const chunk = state.words.slice(chunkStartIdx, chunkStartIdx + 2);
  liveCaptionBox.style.display = 'block';
  liveCaptionBox.innerHTML = chunk.map((item, idx) => {
    const isCurrent = (chunkStartIdx + idx) === activeIdx;
    const txt = escapeHtml(stripEmojis(item.word).toUpperCase());
    if (isCurrent) {
      return `<span class="live-word-active" style="color:${accent}">${txt}</span>`;
    }
    return `<span class="live-word-base">${txt}</span>`;
  }).join(' ');

  const activeWord = state.words[activeIdx];
  if (editEnableEmojis.checked && activeWord?.emoji) {
    liveCaptionEmoji.style.display = 'block';
    liveCaptionEmoji.textContent = activeWord.emoji;
  } else {
    liveCaptionEmoji.style.display = 'none';
  }

  highlightWordRow(activeIdx);
}

function seekToSourceTime(sec) {
  const clamped = Math.max(0, Math.min(state.sourceDuration, sec));
  if (studioVideo.readyState >= 1) {
    studioVideo.currentTime = clamped;
  }
  updateLiveOverlayAtTime(clamped);
}

// Playback Loop Sync
studioVideo.addEventListener('timeupdate', () => {
  if (state.previewMode !== 'live') return;
  const t = studioVideo.currentTime;
  if (!studioVideo.paused && t >= state.trimEnd) {
    if (chkLoopTrim.checked) {
      studioVideo.currentTime = state.trimStart;
    } else {
      studioVideo.pause();
      studioVideo.currentTime = state.trimEnd;
    }
  }
  updateLiveOverlayAtTime(studioVideo.currentTime);
});

studioVideo.addEventListener('play', () => { btnPlayPause.textContent = '⏸️'; });
studioVideo.addEventListener('pause', () => { btnPlayPause.textContent = '▶️'; });

btnPlayPause.addEventListener('click', () => {
  if (state.previewMode !== 'live') setPreviewMode('live');
  if (studioVideo.paused) {
    if (studioVideo.currentTime < state.trimStart || studioVideo.currentTime >= state.trimEnd) {
      studioVideo.currentTime = state.trimStart;
    }
    studioVideo.play().catch(() => {});
  } else {
    studioVideo.pause();
  }
});

btnStepBack.addEventListener('click', () => {
  studioVideo.pause();
  seekToSourceTime((studioVideo.currentTime || state.trimStart) - 0.1);
});

btnStepFwd.addEventListener('click', () => {
  studioVideo.pause();
  seekToSourceTime((studioVideo.currentTime || state.trimStart) + 0.1);
});

btnJumpIn.addEventListener('click', () => seekToSourceTime(state.trimStart));
btnJumpOut.addEventListener('click', () => seekToSourceTime(state.trimEnd));

// Set In / Out & Numeric Trim Inputs
btnSetIn.addEventListener('click', () => {
  const t = studioVideo.currentTime || 0;
  state.trimStart = Math.max(0, Math.min(state.trimEnd - 1.0, Number(t.toFixed(2))));
  renderAllUI();
});

btnSetOut.addEventListener('click', () => {
  const t = studioVideo.currentTime || state.sourceDuration;
  state.trimEnd = Math.min(state.sourceDuration, Math.max(state.trimStart + 1.0, Number(t.toFixed(2))));
  renderAllUI();
});

inputTrimStart.addEventListener('change', () => {
  const val = parseFloat(inputTrimStart.value) || 0;
  state.trimStart = Math.max(0, Math.min(state.trimEnd - 1.0, Number(val.toFixed(2))));
  seekToSourceTime(state.trimStart);
  renderAllUI();
});

inputTrimEnd.addEventListener('change', () => {
  const val = parseFloat(inputTrimEnd.value) || state.sourceDuration;
  state.trimEnd = Math.min(state.sourceDuration, Math.max(state.trimStart + 1.0, Number(val.toFixed(2))));
  renderAllUI();
});

// Ruler Scrubbing
rulerLane.addEventListener('pointerdown', (e) => {
  rulerLane.setPointerCapture(e.pointerId);
  const scrub = (ev) => {
    const rect = rulerLane.getBoundingClientRect();
    const ratio = Math.max(0, Math.min(1, (ev.clientX - rect.left) / Math.max(1, rect.width)));
    seekToSourceTime(ratio * state.sourceDuration);
  };
  scrub(e);
  const onMove = (ev) => scrub(ev);
  const onUp = () => {
    rulerLane.releasePointerCapture(e.pointerId);
    rulerLane.removeEventListener('pointermove', onMove);
    rulerLane.removeEventListener('pointerup', onUp);
  };
  rulerLane.addEventListener('pointermove', onMove);
  rulerLane.addEventListener('pointerup', onUp);
});

// Draggable Left & Right Trim Handles
function bindTrimHandle(handleEl, side) {
  handleEl.addEventListener('pointerdown', (e) => {
    e.stopPropagation();
    handleEl.setPointerCapture(e.pointerId);
    const laneRect = videoTrimLane.getBoundingClientRect();

    const onMove = (ev) => {
      const ratio = Math.max(0, Math.min(1, (ev.clientX - laneRect.left) / Math.max(1, laneRect.width)));
      const sec = Number((ratio * state.sourceDuration).toFixed(2));
      if (side === 'left') {
        state.trimStart = Math.max(0, Math.min(state.trimEnd - 1.0, sec));
        seekToSourceTime(state.trimStart);
      } else {
        state.trimEnd = Math.min(state.sourceDuration, Math.max(state.trimStart + 1.0, sec));
        seekToSourceTime(state.trimEnd);
      }
      updateTrimUI();
      renderSubtitleBlocksOnTimeline();
    };

    const onUp = () => {
      handleEl.releasePointerCapture(e.pointerId);
      handleEl.removeEventListener('pointermove', onMove);
      handleEl.removeEventListener('pointerup', onUp);
      renderAllUI();
    };

    handleEl.addEventListener('pointermove', onMove);
    handleEl.addEventListener('pointerup', onUp);
  });
}

bindTrimHandle(trimHandleLeft, 'left');
bindTrimHandle(trimHandleRight, 'right');

// Style Live Reactivity
[editHookHeadline, editSubtitlePreset, editShowHookHeader, editEnableEmojis, editProgressBar].forEach(el => {
  el.addEventListener('input', () => {
    updateTrimUI();
    updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
  });
  el.addEventListener('change', () => {
    updateTrimUI();
    updateLiveOverlayAtTime(studioVideo.currentTime || state.trimStart);
  });
});

editAspectRatio.addEventListener('change', updateStageAspect);

// AI Re-Sync Transcription for Current Trim
btnRetranscribe.addEventListener('click', async () => {
  if (!state.clip) return;
  btnRetranscribe.disabled = true;
  btnRetranscribe.textContent = '⏳ Syncing...';
  try {
    const res = await fetch('/api/studio/retranscribe', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_video: state.clip.source_video || '',
        video_file: state.clip.video_file,
        start_time: state.trimStart,
        end_time: state.trimEnd,
        orig_start: state.clip.start_time || 0,
      })
    });
    const data = await res.json();
    if (res.ok && Array.isArray(data.words) && data.words.length) {
      state.words = data.words;
      renderAllUI();
      showToast(`AI synced ${data.words.length} words to trimmed audio!`);
    } else {
      showToast(data.error || 'No speech detected in range', 'error');
    }
  } catch (err) {
    showToast(`Re-sync error: ${err.message}`, 'error');
  } finally {
    btnRetranscribe.disabled = false;
    btnRetranscribe.textContent = '🤖 AI Re-Sync';
  }
});

// Render Preview / Export Final Clip
async function triggerStudioRender(mode) {
  if (!state.clip) return;
  renderPreviewBtn.disabled = true;
  exportClipBtn.disabled = true;
  studioProgressBarWrap.style.display = 'block';
  studioProgressFill.style.width = '10%';
  studioProgressPct.textContent = '10%';
  studioProgressMsg.textContent = mode === 'preview' ? 'Starting draft preview render...' : 'Starting final export render...';

  const payload = {
    mode,
    video_file: state.clip.video_file,
    source_video: state.clip.source_video || '',
    start_time: state.trimStart,
    end_time: state.trimEnd,
    words: state.words,
    title: editClipTitle.value.trim() || state.clip.title,
    hook_headline: editHookHeadline.value.trim(),
    settings: {
      reframe_mode: editReframeMode.value,
      aspect_ratio: editAspectRatio.value,
      subtitle_preset: editSubtitlePreset.value,
      video_quality: editVideoQuality.value,
      show_hook_header: editShowHookHeader.checked,
      enable_emojis: editEnableEmojis.checked,
      enable_dynamic_zoom: editDynamicZoom.checked,
      enable_progress_bar: editProgressBar.checked,
      enable_color_pop: editColorPop.checked,
      enable_audio_boost: editAudioBoost.checked,
      enable_hook_sfx: editHookSfx.checked,
      enable_seamless_loop: editSeamlessLoop.checked,
    },
  };

  try {
    const res = await fetch('/api/studio/render', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!data.task_id) throw new Error(data.error || 'Failed to start render');

    const poll = setInterval(async () => {
      try {
        const sRes = await fetch(`/api/status/${data.task_id}`);
        const st = await sRes.json();
        studioProgressFill.style.width = `${st.progress || 15}%`;
        studioProgressPct.textContent = `${st.progress || 15}%`;
        studioProgressMsg.textContent = st.message || 'Rendering...';

        if (st.status === 'completed') {
          clearInterval(poll);
          studioProgressBarWrap.style.display = 'none';
          renderPreviewBtn.disabled = false;
          exportClipBtn.disabled = false;

          const r = st.result;
          state.renderedPreviewUrl = r.preview_url;
          modeRenderedBtn.disabled = false;
          renderedPreviewVideo.src = r.preview_url;
          setPreviewMode('rendered');

          if (mode === 'export') {
            studioDownloadLink.href = r.download_url;
            studioDownloadLink.setAttribute('download', r.video_file);
            studioDownloadLink.style.display = 'inline-flex';
            showToast('Final clip exported and saved to Library!');
          } else {
            showToast('Draft preview ready! Inspect it before exporting.');
          }
        } else if (st.status === 'failed') {
          clearInterval(poll);
          studioProgressBarWrap.style.display = 'none';
          renderPreviewBtn.disabled = false;
          exportClipBtn.disabled = false;
          showToast(`Render failed: ${st.error}`, 'error');
        }
      } catch (e) {
        clearInterval(poll);
        renderPreviewBtn.disabled = false;
        exportClipBtn.disabled = false;
      }
    }, 700);
  } catch (err) {
    studioProgressBarWrap.style.display = 'none';
    renderPreviewBtn.disabled = false;
    exportClipBtn.disabled = false;
    showToast(`Render error: ${err.message}`, 'error');
  }
}

renderPreviewBtn.addEventListener('click', () => triggerStudioRender('preview'));
exportClipBtn.addEventListener('click', () => triggerStudioRender('export'));

// Spacebar Play/Pause when not typing in inputs
document.addEventListener('keydown', (e) => {
  if (e.code === 'Space' && !['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) {
    e.preventDefault();
    btnPlayPause.click();
  }
});

initStudio();
