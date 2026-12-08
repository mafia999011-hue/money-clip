import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import vm from 'node:vm';

const REPO = '/data/data/com.termux/files/home/autoclip';
const html = fs.readFileSync(path.join(REPO, 'templates', 'studio.html'), 'utf8');
const jsCode = fs.readFileSync(path.join(REPO, 'static', 'js', 'studio.js'), 'utf8');

// Extract all element IDs referenced in studio.html so mock DOM contains every real ID
const idMatches = [...html.matchAll(/id="([^"]+)"/g)].map((m) => m[1]);
const allIds = [...new Set(idMatches)];

function makeElement(id = '', tag = 'div') {
  const listeners = {};
  const classSet = new Set();
  const el = {
    id,
    tagName: tag.toUpperCase(),
    value: '',
    checked: false,
    disabled: false,
    textContent: '',
    innerHTML: '',
    src: '',
    currentTime: 0,
    duration: 20,
    readyState: 4,
    paused: true,
    muted: false,
    volume: 1,
    playbackRate: 1,
    dataset: {},
    style: {},
    children: [],
    classList: {
      add: (...c) => c.forEach((x) => classSet.add(x)),
      remove: (...c) => c.forEach((x) => classSet.delete(x)),
      toggle: (x, force) => {
        if (force === undefined) {
          if (classSet.has(x)) classSet.delete(x); else classSet.add(x);
        } else if (force) classSet.add(x); else classSet.delete(x);
      },
      contains: (x) => classSet.has(x),
    },
    set className(v) {
      classSet.clear();
      String(v || '').split(/\s+/).filter(Boolean).forEach((c) => classSet.add(c));
    },
    get className() {
      return [...classSet].join(' ');
    },
    appendChild(ch) { this.children.push(ch); return ch; },
    remove() {},
    closest() { return null; },
    focus() {},
    setPointerCapture() {},
    releasePointerCapture() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 800, height: 48 }; },
    addEventListener(ev, fn) { (listeners[ev] ||= []).push(fn); },
    removeEventListener(ev, fn) {
      if (!listeners[ev]) return;
      listeners[ev] = listeners[ev].filter((f) => f !== fn);
    },
    dispatchEvent(evObj) {
      const list = listeners[evObj.type] || [];
      for (const fn of list) fn(evObj);
    },
    querySelector() { return makeElement(); },
    querySelectorAll() { return []; },
    play() {
      this.paused = false;
      this.dispatchEvent({ type: 'play' });
      return Promise.resolve();
    },
    pause() {
      this.paused = true;
      this.dispatchEvent({ type: 'pause' });
    },
    requestFullscreen: async () => {},
  };
  return el;
}

const elements = new Map();
for (const id of allIds) {
  elements.set(id, makeElement(id, id.toLowerCase().includes('video') ? 'video' : 'div'));
}
// Set realistic defaults for UI inputs used by studio.js
elements.get('playbackSpeedSelect').value = '1';
elements.get('previewVolSlider').value = '100';
elements.get('chkLoopTrim').checked = false;

let sampleProject = {
  project_id: 'proj_js_test_1',
  project_name: 'JS NLE Test',
  version: 1,
  source_media: { type: 'upload', filename: 'sample.mp4', duration: 10.0 },
  tracks: {
    video_clips: [
      { id: 'vc1', label: 'Main Clip', source_file: 'sample.mp4', source_type: 'upload', start: 1.0, end: 6.0, volume: 1.0, muted: false, visible: true },
    ],
    overlay_clips: [],
    audio: { mode: 'original', original_volume: 1.0, original_muted: false, fade_in: 0.05, fade_out: 0.15, audio_trim_start: 0.0, audio_trim_end: 5.0, bgm_file: 'chill_lofi.wav', bgm_volume: 0.3, replacement_file: '', sync_offset: 0.0 },
    text_overlays: [
      { id: 'tx1', kind: 'title', text: 'HELLO WORLD', x: 50, y: 20, size: 42, color: '#FFFFFF', bg_color: '#000000', bg_opacity: 0.6, opacity: 1.0, start: 0.5, end: 3.0, animation: 'fade' },
    ],
    track_states: {
      video: { visible: true, locked: false },
      overlay: { visible: true, locked: false },
      subtitles: { visible: true, locked: false },
      audio: { visible: true, locked: false },
      graphics: { visible: true, locked: false },
    },
  },
  subtitles: [
    { word: 'Money', start: 0.2, end: 1.2, emoji: '💰' },
    { word: 'Clip Studio', start: 1.5, end: 3.5, emoji: '🔥' },
  ],
  subtitle_style: { preset: 'bold_viral', font: 'Arial', font_size: 76, color: '#FFFFFF', highlight_color: '#FFE600', outline_color: '#000000', outline_width: 8, shadow: 4, bg_opacity: 0.0, position: 'bottom', alignment: 'center', animation: 'karaoke_pop', hook_headline: '', show_hook_header: false, enable_emojis: true },
  aspect_ratio: { preset: '9:16', custom_w: 1080, custom_h: 1920, reframe_mode: 'smart_ai' },
  effects: { dynamic_zoom: true, progress_bar: true, color_pop: true, audio_boost: true, hook_sfx: true, seamless_loop: true },
  export_settings: { resolution: '1080p', fps: 30, format: 'mp4', quality: 'high', custom_crf: 20 },
};

const fetchCalls = [];
async function mockFetch(url, opts = {}) {
  fetchCalls.push({ url, method: opts.method || 'GET', body: opts.body });
  if (url === '/api/studio/list') {
    return { ok: true, json: async () => ({ clips: [], uploads: ['sample.mp4'], audio_assets: [], image_assets: [], projects: [sampleProject], builtin_music: [{ id: 'chill_lofi.wav', label: 'LoFi' }], custom_presets: {} }) };
  }
  if (url === '/api/studio/project/open') {
    return { ok: true, json: async () => ({ project: structuredClone(sampleProject), media_url: '/upload/sample.mp4' }) };
  }
  if (url === '/api/studio/project/save') {
    const parsed = JSON.parse(opts.body);
    sampleProject = structuredClone(parsed.project);
    sampleProject.version += 1;
    return { ok: true, json: async () => ({ status: 'saved', project: structuredClone(sampleProject) }) };
  }
  if (url.startsWith('/api/studio/thumbnails/')) {
    return { ok: true, json: async () => ({ thumbnails: ['/stream/thumbs/t0.jpg', '/stream/thumbs/t1.jpg'], duration: 10.0 }) };
  }
  return { ok: true, json: async () => ({}) };
}

const documentListeners = {};
const localStorageMap = new Map();
const context = {
  console,
  Math,
  Date,
  JSON,
  Number,
  String,
  Boolean,
  Array,
  Object,
  Promise,
  setTimeout: () => 1,
  clearTimeout: () => {},
  setInterval: () => 1,
  clearInterval: () => {},
  encodeURIComponent,
  confirm: () => true,
  URLSearchParams: class { get() { return null; } },
  localStorage: {
    getItem: (k) => localStorageMap.get(k) ?? null,
    setItem: (k, v) => localStorageMap.set(k, String(v)),
    removeItem: (k) => localStorageMap.delete(k),
  },
  document: {
    activeElement: null,
    getElementById: (id) => {
      if (!elements.has(id)) elements.set(id, makeElement(id));
      return elements.get(id);
    },
    createElement: (tag) => makeElement('', tag),
    querySelectorAll: () => [],
    querySelector: () => null,
    fullscreenElement: null,
    exitFullscreen: async () => {},
    addEventListener: (ev, fn) => { (documentListeners[ev] ||= []).push(fn); },
  },
  window: {
    location: { search: '' },
    addEventListener: () => {},
  },
  fetch: mockFetch,
};
context.globalThis = context;

vm.createContext(context);
vm.runInContext(jsCode, context);
const getState = () => vm.runInContext('StudioState', context);

async function runTests() {
  // 1. Video Loading
  await context.openProjectSource({ upload_file: 'sample.mp4' });
  const vid = elements.get('studioVideo');
  assert.equal(vid.src, '/upload/sample.mp4');
  assert.equal(elements.get('renderPreviewBtn').disabled, false);
  assert.equal(elements.get('exportClipBtn').disabled, false);
  assert.equal(context.getTimelineDuration(), 5.0);
  // Trigger video metadata callback and flush lazy thumbnail microtasks
  vid.onloadedmetadata();
  await new Promise((r) => setTimeout(r, 10));
  assert.equal(vid.currentTime, 1.0, 'Initial video currentTime should seek to first clip start (1.0s)');
  assert.equal(getState().thumbnails.length, 2, 'Thumbnails should lazy load on project open');

  // 2. Preview Playback & Speed & Audio Mute/Volume Sync
  elements.get('playbackSpeedSelect').value = '1.5';
  elements.get('previewVolSlider').value = '50';
  context.playPlayback();
  assert.equal(getState().isPlaying, true);
  assert.equal(vid.playbackRate, 1.5);
  assert.ok(Math.abs(vid.volume - 0.425) < 0.01);
  assert.equal(vid.muted, false);
  context.pausePlayback();
  assert.equal(getState().isPlaying, false);

  // 3. Timeline Seeking & Clip Selection
  context.seekTimeline(2.5);
  assert.equal(getState().playheadTime, 2.5);
  assert.equal(vid.currentTime, 3.5, 'Timeline 2.5s maps to clip start 1.0 + 2.5 = 3.5s');
  // Out-of-bounds seek clamps cleanly
  context.seekTimeline(-4);
  assert.equal(getState().playheadTime, 0);
  context.seekTimeline(999);
  assert.equal(getState().playheadTime, 5.0);

  // Select subtitle track cue #1
  getState().selected = { track: 'subtitles', index: 1 };
  context.renderPropertiesInspector();
  assert.ok(elements.get('propertiesInspectorBody').innerHTML.includes('Subtitle Cue #2'));

  // 4. Splitting & Multi-Segment Playback/Seeking + Reordering + Duplicating + Deleting
  getState().selected = { track: 'video', index: 0 };
  context.seekTimeline(2.0); // maps to srcTime 3.0 in [1.0, 6.0]
  context.splitClipAtPlayhead();
  assert.equal(getState().project.tracks.video_clips.length, 2, 'Clip should split into 2 segments');
  assert.equal(getState().project.tracks.video_clips[0].end, 3.0);
  assert.equal(getState().project.tracks.video_clips[1].start, 3.0);
  assert.equal(getState().project.tracks.video_clips[1].end, 6.0);

  // Seek across split segments after reordering segment #2 before #1
  getState().selected = { track: 'video', index: 1 };
  context.reorderSelectedClip(-1); // Now [3.0-6.0] (3s) then [1.0-3.0] (2s)
  assert.equal(getState().project.tracks.video_clips[0].start, 3.0);
  context.seekTimeline(3.5); // 0.5s into second segment => srcTime 1.5
  assert.equal(vid.currentTime, 1.5, 'Seeking into reordered 2nd segment must resolve to srcTime 1.5s');

  // Test timeupdate automatic cross-segment jump during playback
  getState().playheadTime = 2.98;
  vid.paused = false;
  vid.currentTime = 5.99; // end of segment 0 (3.0 -> 6.0)
  vid.dispatchEvent({ type: 'timeupdate' });
  assert.equal(getState().playheadTime, 3.0, 'Playhead should advance to 2nd segment tlStart');
  assert.equal(vid.currentTime, 1.0, 'Video element should jump to 2nd segment source start');
  vid.pause();

  // Duplicate & delete
  getState().selected = { track: 'video', index: 0 };
  context.duplicateSelectedItem();
  assert.equal(getState().project.tracks.video_clips.length, 3);
  context.deleteSelectedItem();
  assert.equal(getState().project.tracks.video_clips.length, 2);

  // 5. Trimming via Inspector Start/End + Snap Controls (with invalid range clamping)
  getState().selected = { track: 'video', index: 0 };
  context.renderPropertiesInspector();
  elements.get('propVcStart').onchange({ target: { value: '3.5' } });
  elements.get('propVcEnd').onchange({ target: { value: '5.5' } });
  assert.equal(getState().project.tracks.video_clips[0].start, 3.5);
  assert.equal(getState().project.tracks.video_clips[0].end, 5.5);
  // Attempt invalid negative start & oversized end
  elements.get('propVcStart').onchange({ target: { value: '-10' } });
  elements.get('propVcEnd').onchange({ target: { value: '999' } });
  assert.equal(getState().project.tracks.video_clips[0].start, 0);
  assert.equal(getState().project.tracks.video_clips[0].end, 10.0);

  // 6. Subtitle Editing & Synchronization
  getState().selected = { track: 'subtitles', index: 0 };
  context.renderPropertiesInspector();
  elements.get('propSubWord').oninput({ target: { value: 'Viral Clip Now' } });
  elements.get('propSubSplit').onclick();
  assert.equal(getState().project.subtitles.length, 3, 'Split cue should add a subtitle cue');
  elements.get('propSubMerge').onclick();
  assert.equal(getState().project.subtitles.length, 2, 'Merge next should recombine subtitle cues');

  // Sync check: playhead at 0.5s should show first subtitle in liveCaptionBox and graphic in liveGfxContainer
  context.seekTimeline(0.5);
  assert.ok(elements.get('liveCaptionBox').innerHTML.includes('VIRAL'), 'Live preview overlay must synchronize subtitle text at playhead');
  assert.ok(elements.get('liveGfxContainer').innerHTML.includes('HELLO WORLD'), 'Live preview overlay must synchronize graphics text at playhead');

  // 7. Undo and Redo verification
  const clipsLenAfterAllEdits = getState().project.tracks.video_clips.length;
  const subWordBeforeUndo = getState().project.subtitles[0].word;
  assert.equal(elements.get('btnUndo').disabled, false);
  context.undo(); // Undo merge
  assert.equal(getState().project.subtitles.length, 3, 'Undo should restore pre-merge 3 cues');
  assert.equal(elements.get('btnRedo').disabled, false);
  context.redo(); // Redo merge
  assert.equal(getState().project.subtitles.length, 2, 'Redo should restore merged 2 cues');
  assert.equal(getState().project.subtitles[0].word, subWordBeforeUndo);

  // Undo multiple steps back to original 1-segment clip
  while (getState().undoStack.length > 0) context.undo();
  assert.equal(getState().project.tracks.video_clips.length, 1, 'Full undo should restore original single clip segment');
  assert.equal(elements.get('btnUndo').disabled, true);
  assert.equal(clipsLenAfterAllEdits, 2);

  // Redo all the way forward
  while (getState().redoStack.length > 0) context.redo();
  assert.equal(getState().project.tracks.video_clips.length, 2, 'Full redo should restore split state');

  // 8. Save project to server check
  await context.saveProjectToServer(true);
  assert.ok(elements.get('autosaveStatus').textContent.startsWith('Saved v'));

  console.log(JSON.stringify({
    FRONTEND_TESTS_PASSED: true,
    tests_run: [
      'video_loading',
      'preview_playback_and_audio_rate',
      'timeline_seeking_and_cross_segment_mapping',
      'clip_selection_and_inspector',
      'clip_splitting_reordering_duplicating_deleting',
      'trimming_and_clamping',
      'subtitle_edit_split_merge_and_live_sync',
      'undo_and_redo_full_history',
      'project_save',
    ],
  }, null, 2));
}

runTests().catch((err) => {
  console.error(err);
  process.exit(1);
});
