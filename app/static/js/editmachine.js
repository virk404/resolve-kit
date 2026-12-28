/* ResolveKit Studio — Edit Machine: speed-ramp studio (offline ffmpeg bake + Resolve plan) */
(function (RK) {
  'use strict';

  const STORE_KEY = 'rk_editmachine_v1';
  const GW = 640, GH = 240;
  const GX0 = 44, GX1 = 622, GY0 = 16, GY1 = 210;
  const LV_MIN = -3, LV_MAX = 3; // log2(0.125) .. log2(8)

  const E = RK.em = {
    meta: null,
    loading: null,
    st: { preset: 'smooth-bell', kf: 3, video: '', duration: 0, fps: 0, smooth: false, ease: 'smooth', keys: null, title: '', ratio: '16:9', audio: true },
    info: null,
    local: null,
    anchors: null,
    anchorsKey: '',
    anchorsSeq: 0,
    anchorsLoading: false,
    snapping: false,
    previewMode: 'auto',
    playT: 0,
    jobId: null,
    jobStatus: 'idle',
    dragging: -1,
    dragKeys: null,
    analyzeSeq: 0,
    analyzeTimer: null,
    status: null,
    busy: false,
    boundOnce: false,
    raf: 0
  };

  /* ======================================================================
     Small helpers
     ====================================================================== */
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function fmtSec(s) {
    s = Math.max(0, Number(s) || 0);
    const m = Math.floor(s / 60);
    const r = s - m * 60;
    return m + ':' + (r < 10 ? '0' : '') + r.toFixed(1);
  }
  function fmtSpeed(v) { return String(Math.round((Number(v) || 0) * 100) / 100) + '×'; }
  function fmtBytes(n) {
    n = Number(n) || 0;
    if (n < 1024) return Math.round(n) + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
    return (n / 1073741824).toFixed(2) + ' GB';
  }
  function normKf(v) { const n = parseInt(v, 10); return n === 4 || n === 5 ? n : 3; }
  function normRatio(v) { return v === '9:16' ? '9:16' : '16:9'; }
  function baseName(p) { return String(p || '').replace(/\\/g, '/').split('/').pop() || ''; }
  function quoteArg(a) {
    a = String(a == null ? '' : a);
    if (a === '') return '""';
    if (/[\s"&|<>^()]/.test(a)) return '"' + a.replace(/"/g, '\\"') + '"';
    return a;
  }
  function icon(name, size) { return RK.icon(name, size || 15); }

  /* ======================================================================
     Persisted state
     ====================================================================== */
  function loadState() {
    try {
      const raw = localStorage.getItem(STORE_KEY);
      const d = raw ? JSON.parse(raw) : {};
      if (!d || typeof d !== 'object') return;
      const st = E.st;
      if (typeof d.preset === 'string' && d.preset) st.preset = d.preset;
      if (d.kf) st.kf = normKf(d.kf);
      if (typeof d.video === 'string') st.video = d.video;
      st.duration = Math.max(0, Number(d.duration) || 0);
      st.fps = Math.max(0, Number(d.fps) || 0);
      st.smooth = !!d.smooth;
      st.ease = d.ease === 'linear' ? 'linear' : 'smooth';
      if (Array.isArray(d.keys) && d.keys.length >= 2) {
        st.keys = d.keys.map(function (k) { return { t: Number(k.t) || 0, v: Number(k.v) || 1 }; });
      } else st.keys = null;
      if (typeof d.title === 'string') st.title = d.title;
      st.ratio = d.ratio === '9:16' ? '9:16' : '16:9';
      st.audio = d.audio !== false;
    } catch (e) { /* ignore */ }
  }
  function saveState() {
    try { localStorage.setItem(STORE_KEY, JSON.stringify(E.st)); } catch (e) { /* ignore */ }
  }

  function applyArgs(args) {
    if (!Array.isArray(args) || !args.length) return false;
    const next = {
      video: E.st.video, preset: E.st.preset, kf: E.st.kf,
      duration: E.st.duration, fps: E.st.fps, smooth: false, ease: 'smooth', keys: null, title: '',
      ratio: '16:9', audio: true
    };
    for (let i = 0; i < args.length; i++) {
      const a = args[i];
      if (a === '--video') next.video = args[++i] || next.video;
      else if (a === '--preset') next.preset = args[++i] || next.preset;
      else if (a === '--kf') next.kf = normKf(args[++i]);
      else if (a === '--duration') next.duration = Math.max(0, parseFloat(args[++i]) || 0);
      else if (a === '--fps') next.fps = Math.max(0, parseFloat(args[++i]) || 0);
      else if (a === '--smooth') next.smooth = true;
      else if (a === '--no-audio') next.audio = false;
      else if (a === '--ease') next.ease = args[++i] === 'linear' ? 'linear' : 'smooth';
      else if (a === '--ratio') next.ratio = normRatio(args[++i]);
      else if (a === '--keys') {
        try {
          const k = JSON.parse(args[++i]);
          if (Array.isArray(k) && k.length >= 2) {
            next.keys = k.map(function (p) { return { t: Number(p.t) || 0, v: Number(p.v) || 1 }; });
          }
        } catch (err) { /* ignore malformed keys */ }
      } else if (a === '--title') next.title = args[++i] || '';
    }
    E.st = next;
    saveState();
    return true;
  }

  /* ======================================================================
     Ramp math (mirror of lib/ramps.py for instant graph feedback)
     ====================================================================== */
  function easeVal(u, ease) { u = clamp(u, 0, 1); return ease === 'linear' ? u : u * u * (3 - 2 * u); }
  function speedAt(keys, t, ease) {
    t = clamp(t, 0, 1);
    if (!keys || !keys.length) return 1;
    if (t <= keys[0].t) return keys[0].v;
    const last = keys[keys.length - 1];
    if (t >= last.t) return last.v;
    for (let i = 0; i < keys.length - 1; i++) {
      const a = keys[i], b = keys[i + 1];
      if (t >= a.t && t <= b.t) {
        const span = b.t - a.t;
        if (span <= 1e-9) return b.v;
        return a.v + (b.v - a.v) * easeVal((t - a.t) / span, ease);
      }
    }
    return last.v;
  }
  function srcFractionAt(keys, t, ease) {
    const N = 160;
    let total = 0, part = 0, prev = speedAt(keys, 0, ease);
    for (let i = 1; i <= N; i++) {
      const u = i / N;
      const v = speedAt(keys, u, ease);
      const seg = 0.5 * (v + prev) / N;
      total += seg;
      const u0 = (i - 1) / N;
      if (u <= t) part += seg;
      else if (u0 < t) part += seg * ((t - u0) / (1 / N));
      prev = v;
    }
    return total > 1e-9 ? part / total : t;
  }
  function computeLocal(keys, duration, ease, fps) {
    duration = Math.max(0.05, Number(duration) || 10);
    fps = Number(fps) || 30;
    const n = Math.max(48, (keys.length - 1) * 24);
    let total = 0, prev = speedAt(keys, 0, ease);
    for (let i = 1; i <= n; i++) {
      const v = speedAt(keys, i / n, ease);
      total += 0.5 * (v + prev) / n;
      prev = v;
    }
    if (total <= 1e-9) total = 1;
    const outDur = duration / total;
    const curve = [];
    for (let i = 0; i <= 96; i++) curve.push({ t: i / 96, v: speedAt(keys, i / 96, ease) });
    const kfs = keys.map(function (k, idx) {
      const frac = srcFractionAt(keys, k.t, ease);
      return {
        index: idx, t: k.t, speed: k.v,
        out_sec: k.t * outDur, src_sec: frac * duration,
        frame: Math.round(k.t * outDur * fps)
      };
    });
    return {
      keys: keys, curve: curve, avg: total, outDuration: outDur,
      min: Math.min.apply(null, keys.map(function (k) { return k.v; })),
      max: Math.max.apply(null, keys.map(function (k) { return k.v; })),
      keyframes: kfs, duration: duration, fps: fps
    };
  }
  /* Normalized output time (0..1) at which the ramp plays source fraction q.
     Mirror of ramps.output_fraction_for_source — maps source-time anchors
     (beats/cuts) onto the output timeline for the anchor lane. */
  function outFracForSrc(keys, q, ease) {
    q = clamp(Number(q) || 0, 0, 1);
    if (q <= 0) return 0;
    if (q >= 1) return 1;
    if (!keys || keys.length < 2) return q;
    const N = 160;
    let total = 0, prev = speedAt(keys, 0, ease);
    const cum = [0];
    for (let i = 1; i <= N; i++) {
      const v = speedAt(keys, i / N, ease);
      total += 0.5 * (v + prev) / N;
      cum.push(total);
      prev = v;
    }
    if (total <= 1e-9) return q;
    const target = q * total;
    for (let i = 1; i <= N; i++) {
      if (cum[i] >= target) {
        const span = cum[i] - cum[i - 1];
        const f = span > 1e-12 ? (target - cum[i - 1]) / span : 0;
        return ((i - 1) + f) / N;
      }
    }
    return 1;
  }

  /* ======================================================================
     State accessors
     ====================================================================== */
  function presets() { return (E.meta && E.meta.presets) || []; }
  function currentPreset() {
    const list = presets();
    for (let i = 0; i < list.length; i++) if (list[i].id === E.st.preset) return list[i];
    return list[0] || null;
  }
  function currentKeys() {
    if (E.st.keys && E.st.keys.length >= 2) {
      return E.st.keys.map(function (k) { return { t: Number(k.t), v: Number(k.v) }; });
    }
    const p = currentPreset();
    const arr = p && p.keys ? (p.keys[String(E.st.kf)] || p.keys['3'] || []) : [];
    return arr.map(function (k) { return { t: Number(k.t), v: Number(k.v) }; });
  }
  function curEase() { return E.st.ease === 'linear' ? 'linear' : 'smooth'; }
  function curRatio() { return normRatio(E.st.ratio); }
  function outDims() {
    const info = E.info;
    if (info && info.ratio === curRatio() && info.out_width && info.out_height) {
      return { w: Number(info.out_width), h: Number(info.out_height) };
    }
    const s = (info && info.source) || {};
    const w = Number(s.width) || 0, h = Number(s.height) || 0;
    if (curRatio() === '9:16') return (h && h > 720) ? { w: 1080, h: 1920 } : { w: 720, h: 1280 };
    return { w: w || 1280, h: h || 720 };
  }
  function sourceDuration() {
    if (E.info && E.info.source && Number(E.info.source.duration) > 0) return Number(E.info.source.duration);
    return 10;
  }
  function effDuration() {
    const full = sourceDuration();
    const d = Number(E.st.duration) || 0;
    return d > 0 ? Math.min(d, full) : full;
  }
  function effFps() {
    if (Number(E.st.fps) > 0) return Number(E.st.fps);
    if (E.info && E.info.source && Number(E.info.source.fps) > 0) return Number(E.info.source.fps);
    return 30;
  }
  function isCustom() { return !!(E.st.keys && E.st.keys.length >= 2); }
  function hasBaked() { return !!(E.info && E.info.output && E.info.output.exists); }
  function outDuration() {
    if (E.local) return E.local.outDuration;
    return effDuration();
  }
  function updateLocal() {
    E.local = computeLocal(currentKeys(), effDuration(), curEase(), effFps());
    return E.local;
  }

  /* ======================================================================
     Backend calls
     ====================================================================== */
  function ensureMeta(force) {
    if (E.meta && !force) return Promise.resolve(E.meta);
    if (E.loading) return E.loading;
    E.loading = RK.getJSON('/api/ramps').then(function (d) {
      E.meta = d;
      E.loading = null;
      if (!E.st.video) {
        const latestSrc = d.latest && d.latest.source && d.latest.source.path;
        E.st.video = latestSrc || d.sample_video || '';
      }
      const ok = (d.presets || []).some(function (p) { return p.id === E.st.preset; });
      if (!ok) E.st.preset = d.default || 'smooth-bell';
      if (d.kf_counts && d.kf_counts.indexOf(Number(E.st.kf)) === -1) E.st.kf = 3;
      return d;
    }).catch(function (err) { E.loading = null; throw err; });
    return E.loading;
  }
  function payload() {
    const st = E.st;
    const out = {
      video: st.video, preset: st.preset, kf: st.kf,
      duration: Number(st.duration) || 0, fps: Number(st.fps) || 0,
      smooth: !!st.smooth, ease: curEase(), ratio: curRatio(),
      audio: st.audio !== false
    };
    if (isCustom()) out.keys = st.keys.map(function (k) { return { t: k.t, v: k.v }; });
    return out;
  }
  function anchorPayload() {
    const st = E.st;
    const out = {
      video: st.video, preset: st.preset, kf: st.kf,
      duration: Number(st.duration) || 0, fps: Number(st.fps) || 0,
      ease: curEase(), mode: 'all'
    };
    if (isCustom()) out.keys = st.keys.map(function (k) { return { t: k.t, v: k.v }; });
    return out;
  }
  function cliArgs(extra) {
    const st = E.st;
    const args = ['--video', st.video, '--preset', st.preset, '--kf', String(st.kf)];
    if (Number(st.duration) > 0) args.push('--duration', String(st.duration));
    if (Number(st.fps) > 0) args.push('--fps', String(st.fps));
    if (st.smooth) args.push('--smooth');
    if (st.audio === false) args.push('--no-audio');
    if (curEase() === 'linear') args.push('--ease', 'linear');
    if (curRatio() === '9:16') args.push('--ratio', '9:16');
    if (isCustom()) args.push('--keys', JSON.stringify(st.keys));
    if (st.title) args.push('--title', st.title);
    return args.concat(extra || []);
  }

  /* ======================================================================
     Actions
     ====================================================================== */
  function setStatus(kind, msg) {
    E.status = { kind: kind || 'info', msg: msg || '' };
    paintStatus();
  }
  function setBusy(on, msg) {
    E.busy = !!on;
    if (on && msg) setStatus('info', msg);
    paintButtons();
  }
  function scheduleAnalyze(delay) {
    clearTimeout(E.analyzeTimer);
    E.analyzeTimer = setTimeout(function () { E.analyzeTimer = null; analyze(false); }, delay || 300);
  }
  async function analyze(showBusy) {
    clearTimeout(E.analyzeTimer); E.analyzeTimer = null;
    if (!E.st.video) { setStatus('warn', 'Choose a source clip to analyze.'); paintButtons(); return; }
    const seq = ++E.analyzeSeq;
    if (showBusy) setBusy(true, 'Analyzing ramp…');
    try {
      const info = await RK.postJSON('/api/ramps/analyze', payload());
      if (seq !== E.analyzeSeq) return;
      E.info = info;
      setBusy(false);
      updateLocal();
      paintAll();
      loadAnchors(false);
      if (hasBaked()) setStatus('ok', 'Baked clip ready — previewing the rendered file.');
      else setStatus('ok', 'Curve analyzed. Press Bake to render the ramped clip.');
    } catch (err) {
      if (seq !== E.analyzeSeq) return;
      setBusy(false);
      setStatus('err', err.message || String(err));
    }
  }
  function selectPreset(id) {
    if (!id || E.st.preset === id && !isCustom()) return;
    E.st.preset = id;
    E.st.keys = null;
    saveState();
    updateLocal();
    paintAll();
    analyze(false);
  }
  function selectKf(n) {
    n = normKf(n);
    if (E.st.kf === n && !isCustom()) return;
    E.st.kf = n;
    E.st.keys = null;
    saveState();
    updateLocal();
    paintAll();
    analyze(false);
  }
  function resetKeys() {
    if (!isCustom()) return;
    E.st.keys = null;
    saveState();
    updateLocal();
    paintAll();
    analyze(false);
  }
  function selectRatio(r) {
    r = normRatio(r);
    if (curRatio() === r) return;
    E.st.ratio = r;
    E.previewMode = 'auto';
    saveState();
    updateLocal();
    paintAll();
    analyze(true);
  }
  /* ---- Beat / cut anchors (lane + snap) ---- */
  function anchorClipKey() {
    return String(E.st.video || '') + '|' + (Math.round(effDuration() * 100) / 100);
  }
  function clearAnchors() {
    E.anchors = null; E.anchorsKey = ''; E.anchorsLoading = false; E.anchorsSeq++;
  }
  async function loadAnchors(force) {
    if (!E.st.video) { clearAnchors(); paintTimeline(); return; }
    const key = anchorClipKey();
    if (!force && E.anchors && E.anchorsKey === key) return;
    if (!force && E.anchorsKey === key && E.anchorsLoading) return;
    const seq = ++E.anchorsSeq;
    E.anchorsKey = key;
    E.anchorsLoading = true;
    paintTimeline();
    try {
      const res = await RK.postJSON('/api/ramps/anchors', anchorPayload());
      if (seq !== E.anchorsSeq) return;
      E.anchors = res;
      E.anchorsLoading = false;
      paintTimeline();
    } catch (err) {
      if (seq !== E.anchorsSeq) return;
      E.anchors = { beats: [], cuts: [], anchors: [], notes: [(err && err.message) || String(err)], error: true };
      E.anchorsLoading = false;
      paintTimeline();
    }
  }
  async function snapToAnchors() {
    if (!E.st.video) { setStatus('warn', 'Choose a source clip first.'); return; }
    if (E.snapping || E.busy) return;
    if (E.jobStatus === 'running') return;
    E.snapping = true;
    paintButtons();
    setStatus('info', 'Detecting anchors and snapping interior keyframes…');
    try {
      const res = await RK.postJSON('/api/ramps/anchors', anchorPayload());
      E.anchors = res;
      E.anchorsKey = anchorClipKey();
      E.anchorsLoading = false;
      E.anchorsSeq++;
      const snap = res && res.snap;
      const count = (res && res.anchors) ? res.anchors.length : 0;
      if (!count) {
        const note = (res && res.notes && res.notes[0]) || 'No beat or cut anchors found for this clip.';
        setStatus('warn', note);
      } else if (!snap || !snap.keys || !snap.snapped) {
        setStatus('info', 'Keyframes already sit on the nearest anchors (within ' + (res.tol || 0.18) + 's output) — nothing moved.');
      } else {
        E.st.keys = snap.keys.map(function (k) { return { t: Number(k.t), v: Number(k.v) }; });
        saveState();
        updateLocal();
        paintAll();
        const snapMsg = snap.snapped + ' keyframe' + (snap.snapped === 1 ? '' : 's') + ' snapped to nearby ' +
          (res.mode === 'beats' ? 'beats' : res.mode === 'cuts' ? 'cuts' : 'beats/cuts') + '.';
        setStatus('ok', snapMsg);
        analyze(false).then(function () {
          if (RK.state.view === 'editmachine' && E.status && E.status.kind === 'ok') setStatus('ok', snapMsg);
        });
      }
      paintTimeline();
    } catch (err) {
      setStatus('err', (err && err.message) || String(err));
    } finally {
      E.snapping = false;
      paintButtons();
      if (RK.state.view === 'editmachine') paintTimeline();
    }
  }
  async function browse() {
    try {
      const start = E.st.video ? E.st.video.replace(/[\\/][^\\/]*$/, '') : '';
      const res = await RK.postJSON('/api/browse', { kind: 'file', title: 'Choose a source clip', start: start, filter_kind: 'video' });
      if (res && res.path) {
        E.st.video = res.path;
        E.info = null;
        E.previewMode = 'auto';
        clearAnchors();
        saveState();
        updateLocal();
        paintAll();
        analyze(true);
      }
    } catch (err) { setStatus('err', err.message || String(err)); }
  }
  function useSample() {
    const sample = (E.meta && E.meta.sample_video) || '';
    if (!sample) { setStatus('warn', 'No test clip found under tests\\media.'); return; }
    E.st.video = sample;
    E.info = null;
    E.previewMode = 'auto';
    clearAnchors();
    saveState();
    updateLocal();
    paintAll();
    analyze(true);
  }
  function onField(ev, el) {
    const key = el.dataset.emField;
    if (!key) return;
    if (key === 'video') {
      E.st.video = el.value.trim();
      saveState();
      if (ev.type === 'change') { E.info = null; E.previewMode = 'auto'; clearAnchors(); analyze(true); }
    } else if (key === 'audio') {
      E.st.audio = !!el.checked;
      saveState();
      analyze(false);
    } else if (key === 'duration') {
      E.st.duration = Math.max(0, parseFloat(el.value) || 0);
      saveState(); updateLocal(); paintStats(); paintGraph(); paintKeyframes(); paintTimeline(); scheduleAnalyze(350);
    } else if (key === 'fps') {
      E.st.fps = Math.max(0, parseFloat(el.value) || 0);
      saveState(); updateLocal(); paintStats(); paintGraph(); paintKeyframes(); scheduleAnalyze(200);
    } else if (key === 'ease') {
      E.st.ease = el.value === 'linear' ? 'linear' : 'smooth';
      saveState(); updateLocal(); paintAll(); analyze(false);
    } else if (key === 'smooth') {
      E.st.smooth = !!el.checked;
      saveState(); analyze(false);
    } else if (key === 'title') {
      E.st.title = el.value;
      saveState();
    }
  }
  async function bake() {
    if (E.jobStatus === 'running') return;
    if (!E.st.video) { setStatus('warn', 'Choose a source clip first.'); return; }
    clearTimeout(E.analyzeTimer); E.analyzeTimer = null;
    const p = currentPreset();
    const label = 'Edit Machine · ' + (p ? p.name : E.st.preset) + ' · ' + E.st.kf + ' KF' + (curRatio() === '9:16' ? ' · 9:16' : '') + (E.st.audio === false ? ' · muted' : '');
    try {
      const res = await RK.postJSON('/api/run', { tool: 'ramp', args: cliArgs(), label: label });
      const job = res.job || {};
      const e = RK.ensureEntry(job, 'editmachine');
      e.args = cliArgs(); e.outputs = null; e.lines = []; e.next = 0; e.page = 'editmachine'; e.cancelling = false;
      RK.state.pageJob.editmachine = job.id;
      E.jobId = job.id; E.jobStatus = 'running'; E.previewMode = 'auto';
      paintJob(); paintButtons();
      if (RK.ensurePolling) RK.ensurePolling();
      setStatus('info', 'Baking ' + (p ? p.name : 'ramp') + ' — ffmpeg is rendering the ramped clip…');
      if (RK.toast) RK.toast('info', 'Bake started', label);
    } catch (err) {
      setStatus('err', err.message || String(err));
      if (RK.toast) RK.toast('err', 'Could not start the bake', err.message || String(err));
    }
  }
  async function stopBake() {
    const id = E.jobId;
    const e = id && RK.state.jobEntries[id];
    if (!e || e.status !== 'running') return;
    e.cancelling = true;
    paintJob();
    try { await RK.postJSON('/api/cancel', { id: id }); if (RK.ensurePolling) RK.ensurePolling(); }
    catch (err) { e.cancelling = false; setStatus('err', err.message || String(err)); }
  }
  async function savePlan() {
    if (E.busy || E.jobStatus === 'running') return;
    if (!E.st.video) { setStatus('warn', 'Choose a source clip first.'); return; }
    clearTimeout(E.analyzeTimer); E.analyzeTimer = null;
    setBusy(true, 'Writing plan + EDL…');
    try {
      const body = payload();
      if (E.st.title) body.title = E.st.title;
      const res = await RK.postJSON('/api/ramps/save-plan', body);
      setBusy(false);
      await refreshLatest();
      paintAll();
      setStatus('ok', 'Plan + EDL written. Run kit_13 Speed ramp inside Resolve.');
      if (RK.toast) RK.toast('ok', 'Plan saved for Resolve', 'state\\ramps\\latest.json updated — run kit_13 in Workspace › Scripts.');
    } catch (err) {
      setBusy(false);
      setStatus('err', err.message || String(err));
      if (RK.toast) RK.toast('err', 'Could not save the plan', err.message || String(err));
    }
  }
  async function refreshLatest() {
    try {
      const d = await RK.getJSON('/api/ramps');
      if (E.meta) E.meta.latest = d.latest || null;
    } catch (e) { /* ignore */ }
  }
  function copyCmd() {
    const info = E.info;
    if (!info || !info.command) { setStatus('warn', 'Nothing to copy yet — analyze a clip first.'); return; }
    RK.copyText(info.command.map(quoteArg).join(' ')).then(function () {
      if (RK.toast) RK.toast('ok', 'Copied', 'Full ffmpeg command copied to clipboard.');
    }).catch(function (err) { setStatus('err', err.message || String(err)); });
  }
  function copyText(text, title) {
    if (!text) return;
    RK.copyText(text).then(function () {
      if (RK.toast) RK.toast('ok', 'Copied', title || 'Copied to clipboard.');
    }).catch(function (err) { setStatus('err', err.message || String(err)); });
  }
  function togglePlay() {
    const v = document.getElementById('emVideo');
    if (!v || !v.src) return;
    if (v.paused) { const pr = v.play(); if (pr && pr.catch) pr.catch(function () { /* ignore */ }); }
    else v.pause();
  }
  function restartVideo() {
    const v = document.getElementById('emVideo');
    if (!v) return;
    try { v.currentTime = 0; } catch (e) { /* ignore */ }
    E.playT = 0; setPlayhead(0);
  }
  function seekToT(t) {
    const v = document.getElementById('emVideo');
    const dur = (v && isFinite(v.duration) && v.duration > 0) ? v.duration : outDuration();
    if (v) { try { v.currentTime = clamp(t, 0, 1) * dur; } catch (e) { /* ignore */ } }
    E.playT = clamp(t, 0, 1);
    setPlayhead(E.playT);
  }
  function seekBy(sec) {
    const v = document.getElementById('emVideo');
    if (v && v.src && isFinite(v.duration) && v.duration > 0) {
      try { v.currentTime = clamp(v.currentTime + sec, 0, v.duration); } catch (e) { /* ignore */ }
      syncFromVideo();
      return;
    }
    const d = outDuration();
    seekToT(clamp(E.playT + (d > 0 ? sec / d : 0), 0, 1));
  }
  function toggleAudioShortcut() {
    E.st.audio = !(E.st.audio !== false);
    const cb = document.querySelector('[data-em-field="audio"]');
    if (cb) cb.checked = E.st.audio;
    saveState();
    analyze(false);
    if (RK.toast) RK.toast('info', E.st.audio ? 'Audio kept' : 'Muted',
      E.st.audio ? 'Bake retimes source audio with the ramp.' : 'Bake will be video-only.');
  }

  RK.emAction = function (action, el) {
    switch (action) {
      case 'em-preset': selectPreset(el.dataset.preset); break;
      case 'em-kf': selectKf(Number(el.dataset.kf)); break;
      case 'em-ratio': selectRatio(el.dataset.ratio); break;
      case 'em-reset-keys': resetKeys(); break;
      case 'em-analyze': analyze(true); break;
      case 'em-browse': browse(); break;
      case 'em-sample': useSample(); break;
      case 'em-bake': bake(); break;
      case 'em-stop': stopBake(); break;
      case 'em-save-plan': savePlan(); break;
      case 'em-snap': snapToAnchors(); break;
      case 'em-copy-cmd': copyCmd(); break;
      case 'em-play': togglePlay(); break;
      case 'em-restart': restartVideo(); break;
      case 'em-preview': E.previewMode = el.dataset.mode === 'source' ? 'source' : 'auto'; paintPreview(); break;
      case 'em-copy-mp4': {
        const o = E.info && E.info.output;
        if (o) copyText(((E.meta && E.meta.ramps_dir) || '') + '\\' + o.mp4, 'Rendered MP4 path copied.');
        break;
      }
      case 'em-copy-json': {
        const o = E.info && E.info.output;
        if (o) copyText(((E.meta && E.meta.ramps_dir) || '') + '\\' + o.json, 'Plan JSON path copied.');
        break;
      }
    }
  };

  /* ======================================================================
     Page skeleton
     ====================================================================== */
  RK.renderEditMachine = function () {
    const st = E.st;
    const loaded = !!E.meta;
    const kfBtns = [3, 4, 5].map(function (n) {
      return '<button type="button" class="seg-btn" data-action="em-kf" data-kf="' + n + '" role="tab">' + n + ' KF</button>';
    }).join('');
    const fpsOpts = [['0', 'Source fps'], ['24', '24 fps'], ['30', '30 fps'], ['60', '60 fps']].map(function (o) {
      const sel = String(st.fps || 0) === o[0] ? ' selected' : '';
      return '<option value="' + o[0] + '"' + sel + '>' + o[1] + '</option>';
    }).join('');

    return '<div class="page em-page" id="emPage">' +
      '<section class="em-head">' +
        '<div class="em-head-copy">' +
          '<div class="eyebrow">Create · Speed ramps</div>' +
          '<h1>Edit Machine</h1>' +
          '<p>Draw a speed curve with keyframes, bake the ramped clip with its audio kept in step, then finish in Resolve with the baked clip, EDL and <code>kit_13</code>.</p>' +
        '</div>' +
        '<div class="em-head-stats">' +
          '<div class="em-stat"><span>Source</span><strong id="emStatSrc">—</strong></div>' +
          '<div class="em-stat"><span>Ramped</span><strong id="emStatOut">—</strong></div>' +
          '<div class="em-stat"><span>Avg speed</span><strong id="emStatAvg">—</strong></div>' +
          '<div class="em-stat em-stat-accent"><span>Peak</span><strong id="emStatPeak">—</strong></div>' +
        '</div>' +
      '</section>' +

      '<div class="em-workspace">' +

        /* ---- LEFT: editor panel ---- */
        '<aside class="em-col em-col-editor">' +
          '<section class="panel em-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Curve presets</div><h2>Ramp style</h2></div><span class="em-count" id="emPresetCount">' + (loaded ? presets().length : '…') + '</span></div>' +
            '<div class="em-presets" id="emPresets"></div>' +
          '</section>' +
          '<section class="panel em-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Source</div><h2>Clip</h2></div><span class="em-clip-meta" id="emClipMeta">—</span></div>' +
            '<div class="em-source">' +
              '<div class="path-box"><span class="path-ico">' + icon('broll', 15) + '</span>' +
                '<input id="emVideoPath" class="path-input" type="text" data-em-field="video" value="' + RK.attr(st.video) + '" placeholder="Path to a video clip" spellcheck="false" autocomplete="off" aria-label="Source clip path">' +
                '<button type="button" class="btn-browse" data-action="em-browse">' + icon('folder', 13) + 'Browse</button></div>' +
              '<div class="em-source-actions">' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="em-sample">' + icon('broll', 14) + 'Use test clip</button>' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="em-analyze">' + icon('target', 14) + 'Analyze</button>' +
              '</div>' +
              '<div class="em-mini-grid">' +
                '<label class="em-mini-field"><span>Use seconds</span><input class="input" type="number" min="0" step="0.5" placeholder="Full clip" data-em-field="duration" value="' + (st.duration > 0 ? RK.attr(st.duration) : '') + '"></label>' +
                '<label class="em-mini-field"><span>Output fps</span><select class="input" data-em-field="fps">' + fpsOpts + '</select></label>' +
              '</div>' +
              '<div class="em-mini-grid">' +
                '<label class="em-mini-field"><span>Interpolation</span><select class="input" data-em-field="ease">' +
                  '<option value="smooth"' + (st.ease !== 'linear' ? ' selected' : '') + '>Smooth ease</option>' +
                  '<option value="linear"' + (st.ease === 'linear' ? ' selected' : '') + '>Linear</option>' +
                '</select></label>' +
                '<label class="em-check"><input type="checkbox" data-em-field="smooth"' + (st.smooth ? ' checked' : '') + '><span class="em-check-ui">' + icon('check', 11) + '</span><span class="em-check-copy"><strong>Optical flow</strong><em>minterpolate</em></span></label>' +
              '</div>' +
              '<div class="em-mini-grid">' +
                '<label class="em-check" title="Keeps source audio and retimes it to match the ramp (atempo, pitch preserved). Uncheck for a video-only bake."><input type="checkbox" data-em-field="audio"' + (st.audio !== false ? ' checked' : '') + '><span class="em-check-ui">' + icon('check', 11) + '</span><span class="em-check-copy"><strong>Keep audio</strong><em>retimed to the ramp</em></span></label>' +
                '<span class="em-audio-state" id="emAudioState">—</span>' +
              '</div>' +
              '<div class="em-hint">Optical flow smooths slow-motion frames — slower to bake, sharper motion. <strong>Keep audio</strong> retimes the source soundtrack with the ramp; uncheck it for a video-only bake.</div>' +
            '</div>' +
          '</section>' +
          '<section class="panel em-card em-actions-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Output</div><h2>Save the ramp</h2></div></div>' +
            '<div class="em-actions">' +
              '<div class="em-bake-row">' +
                '<button type="button" class="btn btn-primary btn-lg" id="emBakeBtn" data-action="em-bake">' + icon('play', 16) + '<span>Bake ramped clip</span></button>' +
                '<button type="button" class="icon-btn em-stop-btn" id="emStopBtn" data-action="em-stop" title="Stop baking" aria-label="Stop baking" hidden>' + icon('stop', 15) + '</button>' +
              '</div>' +
              '<div class="em-actions-row">' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="em-save-plan">' + icon('file', 14) + 'Save plan for Resolve</button>' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="em-copy-cmd">' + icon('copy', 14) + 'Copy ffmpeg</button>' +
              '</div>' +
              '<div class="em-status" id="emStatus" role="status"></div>' +
              '<div class="em-cmd" id="emCmd" aria-label="ffmpeg command preview"></div>' +
              '<div class="em-hint"><strong>Bake</strong> makes a real MP4 — the sound is sped up or slowed with the ramp when the source has audio (uncheck <em>Keep audio</em> for a silent video). <strong>Save plan for Resolve</strong> writes the plan + EDL for <code>kit_13</code> inside Resolve without rendering.</div>' +
            '</div>' +
          '</section>' +
        '</aside>' +

        /* ---- CENTER: preview + graph ---- */
        '<div class="em-col em-col-center">' +
          '<section class="panel em-card em-preview-card">' +
            '<div class="em-card-head">' +
              '<div><div class="eyebrow">Preview</div><h2 id="emPreviewTitle">Source clip</h2></div>' +
              '<div class="em-preview-tags">' +
                '<div class="seg em-ratio-seg" id="emRatioSeg" role="tablist" aria-label="Output ratio">' +
                  '<button type="button" class="seg-btn" data-action="em-ratio" data-ratio="16:9" role="tab" title="Long-form landscape 16:9">' + icon('frame', 12) + '16:9</button>' +
                  '<button type="button" class="seg-btn" data-action="em-ratio" data-ratio="9:16" role="tab" title="Reels / Shorts vertical 9:16 — centre-cropped 720×1280">' + icon('phone', 12) + '9:16</button>' +
                '</div>' +
                '<div class="seg em-src-seg" id="emSrcSeg" role="tablist" aria-label="Preview source" hidden>' +
                  '<button type="button" class="seg-btn" data-action="em-preview" data-mode="baked" role="tab">Baked</button>' +
                  '<button type="button" class="seg-btn" data-action="em-preview" data-mode="source" role="tab">Source</button>' +
                '</div>' +
                '<span class="em-tag" id="emPreviewKind">—</span><span class="em-tag em-tag-mono" id="emPreviewFile">—</span>' +
              '</div>' +
            '</div>' +
            '<div class="em-monitor" id="emMonitor">' +
              '<video id="emVideo" class="em-video" playsinline preload="metadata" controls></video>' +
              '<div class="em-monitor-empty" id="emMonitorEmpty"><span>' + icon('broll', 26) + '</span><strong>No clip loaded</strong><em>Pick a source clip on the left and press Analyze.</em></div>' +
            '</div>' +
            '<div class="em-transport">' +
              '<button type="button" class="icon-btn" id="emPlayBtn" data-action="em-play" title="Play / pause" aria-label="Play or pause">' + icon('play', 15) + '</button>' +
              '<button type="button" class="icon-btn" data-action="em-restart" title="Back to start" aria-label="Back to start">' + icon('refresh', 15) + '</button>' +
              '<span class="em-time"><span id="emCurTime">0:00.0</span> / <span id="emOutDur">0:00.0</span></span>' +
              '<span class="em-live-speed" id="emLiveSpeed">1×</span>' +
              '<span class="em-transport-note" id="emTransportNote">—</span>' +
              '<span class="em-kbd-hint" title="Space: play / pause · ←/→: step 0.25s · Home/End: start / end · B: bake · S: save plan · A: toggle audio · T: snap to anchors · R: restart">Space · ←/→ · B · S · A · T</span>' +
            '</div>' +
          '</section>' +

          '<section class="panel em-card em-graph-card">' +
            '<div class="em-card-head">' +
              '<div><div class="eyebrow">Speed curve</div><h2 id="emGraphTitle">Smooth Bell</h2></div>' +
              '<div class="em-graph-tools">' +
                '<div class="seg em-kf-seg" role="tablist" aria-label="Keyframes">' + kfBtns + '</div>' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="em-reset-keys" id="emResetKeys">' + icon('refresh', 13) + 'Reset</button>' +
              '</div>' +
            '</div>' +
            '<div class="em-graph-wrap"><svg id="emGraph" class="em-graph" viewBox="0 0 ' + GW + ' ' + GH + '" role="application" aria-label="Speed curve — drag the keyframe nodes to edit"></svg></div>' +
            '<div class="em-graph-foot"><span class="em-legend"><i></i>Drag nodes to edit · click the graph to seek</span><span class="em-keyhint" id="emKeyHint">—</span></div>' +
          '</section>' +
        '</div>' +

        /* ---- RIGHT: timeline + keyframes + handoff + console ---- */
        '<aside class="em-col em-col-side">' +
          '<section class="panel em-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Timeline</div><h2>Ramp strip</h2></div><span class="em-count" id="emMarkerCount">—</span></div>' +
            '<div class="em-strip" id="emStrip"></div>' +
            '<div class="em-anchors" id="emAnchors" hidden aria-label="Beat and cut anchors mapped onto the output timeline"></div>' +
            '<div class="em-anchor-row">' +
              '<span class="em-anchor-summary" id="emAnchorSummary">—</span>' +
              '<button type="button" class="btn btn-ghost btn-sm" id="emSnapBtn" data-action="em-snap" title="Snap interior keyframes to nearby beat / cut anchors (T)">' + icon('target', 13) + '<span>Snap to anchors</span></button>' +
            '</div>' +
          '</section>' +
          '<section class="panel em-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Keyframes</div><h2>Markers</h2></div><span class="em-count" id="emKfCount">—</span></div>' +
            '<div class="em-kf-list" id="emKfList"></div>' +
            '<div class="em-hint">Orange <code>RAMP</code> markers at these times are added by <code>kit_13</code>.</div>' +
          '</section>' +
          '<section class="panel em-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Finish</div><h2>Resolve handoff</h2></div></div>' +
            '<div class="em-handoff">' +
              '<ol class="em-steps">' +
                '<li><span>1</span><div><strong>Bake or save plan</strong><em>Writes the MP4, plan JSON and EDL to <code>state\\ramps</code>.</em></div></li>' +
                '<li><span>2</span><div><strong>Resolve › Workspace › Scripts › kit_13 Speed ramp</strong><em>Drops Orange markers at each keyframe and retimes the selected clip when the build allows it.</em></div></li>' +
                '<li><span>3</span><div><strong>Or import the baked MP4 / EDL</strong><em>Plays the exact ramp — audio is retimed to match when the source has sound; uncheck Keep audio for a silent file.</em></div></li>' +
              '</ol>' +
            '</div>' +
            '<div class="em-result" id="emResult"></div>' +
          '</section>' +
          '<section class="panel em-card em-log-card">' +
            '<div class="em-card-head"><div><div class="eyebrow">Console</div><h2>Bake output</h2></div><span class="job-pill" id="emJobPill"><span class="job-dot"></span><span id="emJobPillText">Idle</span></span></div>' +
            '<pre class="em-log" id="emLog" tabindex="0"></pre>' +
          '</section>' +
        '</aside>' +
      '</div>' +
    '</div>';
  };

  /* ======================================================================
     Painting
     ====================================================================== */
  function setHTML(id, html) { const el = document.getElementById(id); if (el) el.innerHTML = html; }
  function setText(id, text) { const el = document.getElementById(id); if (el) el.textContent = text; }

  function sparkPath(keys, ease) {
    let d = '';
    for (let i = 0; i <= 24; i++) {
      const t = i / 24;
      const v = speedAt(keys, t, ease);
      const x = 3 + t * 58;
      const y = 21 - ((Math.log2(clamp(v, 0.125, 8)) - LV_MIN) / (LV_MAX - LV_MIN)) * 18;
      d += (i ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1);
    }
    return d;
  }
  function paintPresets() {
    const box = document.getElementById('emPresets');
    if (!box) return;
    const list = presets();
    if (!list.length) { box.innerHTML = '<div class="em-presets-empty">Loading presets…</div>'; return; }
    const ease = curEase();
    let html = '';
    list.forEach(function (p) {
      const arr = (p.keys && (p.keys[String(E.st.kf)] || p.keys['3'])) || [];
      const keys = arr.map(function (k) { return { t: k.t, v: k.v }; });
      const on = p.id === E.st.preset;
      html += '<button type="button" class="em-preset' + (on ? ' is-active' : '') + '" data-action="em-preset" data-preset="' + RK.attr(p.id) + '" title="' + RK.attr(p.desc || p.name) + '" aria-pressed="' + (on ? 'true' : 'false') + '">' +
        '<svg class="em-preset-spark" viewBox="0 0 64 24" aria-hidden="true"><line x1="3" y1="12" x2="61" y2="12"/><path d="' + sparkPath(keys, ease) + '"/></svg>' +
        '<span class="em-preset-name">' + RK.esc(p.name) + '</span>' +
      '</button>';
    });
    box.innerHTML = html;
    setText('emPresetCount', String(list.length));
  }

  function paintControls() {
    const st = E.st;
    const active = document.activeElement;
    const v = document.getElementById('emVideoPath');
    if (v && active !== v && v.value !== st.video) v.value = st.video;
    const d = document.querySelector('[data-em-field="duration"]');
    if (d && active !== d) d.value = st.duration > 0 ? String(st.duration) : '';
    const f = document.querySelector('[data-em-field="fps"]');
    if (f && active !== f) f.value = String(st.fps || 0);
    const ez = document.querySelector('[data-em-field="ease"]');
    if (ez && active !== ez) ez.value = curEase();
    const sm = document.querySelector('[data-em-field="smooth"]');
    if (sm) sm.checked = !!st.smooth;
    const au = document.querySelector('[data-em-field="audio"]');
    if (au) au.checked = st.audio !== false;
    const auState = document.getElementById('emAudioState');
    if (auState) {
      const src = E.info && (E.info.source || E.info);
      if (st.audio === false) {
        auState.textContent = 'Muted · video-only bake';
        auState.className = 'em-audio-state is-muted';
      } else if (src && src.has_audio === false) {
        auState.textContent = 'Source has no audio · video-only bake';
        auState.className = 'em-audio-state is-muted';
      } else if (src && src.has_audio) {
        const kept = E.info && E.info.audio_kept !== false;
        auState.textContent = kept ? 'Audio kept · retimed with the ramp' : 'Audio retime unavailable · video-only';
        auState.className = 'em-audio-state' + (kept ? ' is-on' : ' is-muted');
      } else {
        auState.textContent = '—';
        auState.className = 'em-audio-state';
      }
    }
    document.querySelectorAll('.em-kf-seg .seg-btn').forEach(function (b) {
      const on = Number(b.dataset.kf) === Number(st.kf);
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const reels = curRatio() === '9:16';
    document.querySelectorAll('#emRatioSeg .seg-btn').forEach(function (b) {
      const on = b.dataset.ratio === curRatio();
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const reset = document.getElementById('emResetKeys');
    if (reset) reset.disabled = !isCustom();
    const meta = document.getElementById('emClipMeta');
    if (meta) {
      const s = E.info && E.info.source;
      if (s) {
        const od = outDims();
        const dims = reels ? (s.width + '×' + s.height + ' → ' + od.w + '×' + od.h) : (s.width + '×' + s.height);
        meta.textContent = dims + ' · ' + fmtSpeed(s.fps).replace('×', '') + ' fps · ' + fmtSec(s.duration);
        meta.title = reels ? '9:16 reels canvas — centre-cropped from the source' : '16:9 long-form — source canvas';
      } else meta.textContent = '—';
    }
  }

  function paintStats() {
    const L = E.local;
    if (!L) return;
    setText('emStatSrc', fmtSec(effDuration()) + ' · ' + fmtSpeed(effFps()).replace('×', '') + ' fps');
    setText('emStatOut', fmtSec(L.outDuration));
    setText('emStatAvg', fmtSpeed(L.avg));
    setText('emStatPeak', fmtSpeed(L.min) + ' – ' + fmtSpeed(L.max));
    setText('emOutDur', fmtSec(L.outDuration));
  }

  function paintButtons() {
    const btn = document.getElementById('emBakeBtn');
    const stop = document.getElementById('emStopBtn');
    const running = E.jobStatus === 'running';
    if (btn) {
      btn.disabled = running || E.busy;
      btn.innerHTML = running ? icon('refresh', 16) + '<span>Baking…</span>' : icon('play', 16) + '<span>Bake ramped clip</span>';
      if (running) { const ic = btn.querySelector('svg'); if (ic) ic.classList.add('spin'); }
    }
    if (stop) stop.hidden = !running;
    document.querySelectorAll('.em-actions-row .btn, [data-action="em-browse"], [data-action="em-sample"], [data-action="em-analyze"]').forEach(function (b) {
      if (b.id === 'emBakeBtn') return;
      b.disabled = running || E.busy;
    });
    const snap = document.getElementById('emSnapBtn');
    if (snap) {
      snap.disabled = running || E.busy || E.snapping || !E.st.video;
      const sp = snap.querySelector('span');
      if (sp) sp.textContent = E.snapping ? 'Snapping…' : 'Snap to anchors';
      snap.classList.toggle('is-active', !!(E.anchors && E.anchors.snap && E.anchors.snap.snapped));
    }
  }

  function paintStatus() {
    const el = document.getElementById('emStatus');
    if (!el) return;
    const s = E.status;
    if (!s || !s.msg) { el.className = 'em-status'; el.innerHTML = ''; return; }
    const ico = s.kind === 'err' ? 'alert' : s.kind === 'warn' ? 'alert' : s.kind === 'ok' ? 'check' : 'info';
    el.className = 'em-status is-' + s.kind;
    el.innerHTML = icon(ico, 14) + '<span>' + RK.esc(s.msg) + '</span>';
  }

  function gx(t) { return GX0 + clamp(t, 0, 1) * (GX1 - GX0); }
  function gy(v) { return GY1 - ((Math.log2(clamp(v, 0.125, 8)) - LV_MIN) / (LV_MAX - LV_MIN)) * (GY1 - GY0); }

  function graphSvg() {
    const L = E.local || updateLocal();
    const keys = L.keys, curve = L.curve, outDur = L.outDuration;
    const ease = curEase();
    let h = '';
    // horizontal grid (log speed)
    [0.25, 0.5, 1, 2, 4].forEach(function (v) {
      const y = gy(v).toFixed(1);
      h += '<line class="em-grid' + (v === 1 ? ' is-one' : '') + '" x1="' + GX0 + '" y1="' + y + '" x2="' + GX1 + '" y2="' + y + '"/>';
      h += '<text class="em-axis" x="' + (GX0 - 8) + '" y="' + (Number(y) + 3.5).toFixed(1) + '" text-anchor="end">' + fmtSpeed(v) + '</text>';
    });
    // vertical grid (time)
    [0, 0.25, 0.5, 0.75, 1].forEach(function (t) {
      const x = gx(t).toFixed(1);
      h += '<line class="em-grid" x1="' + x + '" y1="' + GY0 + '" x2="' + x + '" y2="' + GY1 + '"/>';
      h += '<text class="em-axis" x="' + x + '" y="' + (GY1 + 17) + '" text-anchor="' + (t === 0 ? 'start' : t === 1 ? 'end' : 'middle') + '">' + fmtSec(t * outDur) + '</text>';
    });
    // curve + area
    let d = '';
    curve.forEach(function (p, i) {
      d += (i ? 'L' : 'M') + gx(p.t).toFixed(1) + ' ' + gy(p.v).toFixed(1);
    });
    h += '<path class="em-area" d="' + d + 'L' + GX1 + ' ' + GY1 + 'L' + GX0 + ' ' + GY1 + 'Z"/>';
    h += '<path class="em-curve" d="' + d + '"/>';
    // playhead
    const px = gx(E.playT).toFixed(1);
    h += '<line id="emGraphPlay" class="em-playline" x1="' + px + '" y1="' + (GY0 - 4) + '" x2="' + px + '" y2="' + (GY1 + 2) + '"/>';
    h += '<path id="emGraphPlayHead" class="em-playhead-mark" d="M' + px + ' ' + (GY0 - 4) + 'l-5 -7h10z"/>';
    // nodes
    keys.forEach(function (k, i) {
      const x = gx(k.t), y = gy(k.v);
      const anchor = i === 0 ? 'start' : i === keys.length - 1 ? 'end' : 'middle';
      const lx = i === 0 ? x + 4 : i === keys.length - 1 ? x - 4 : x;
      const ly = clamp(y - 14, GY0 + 10, GY1 - 6);
      h += '<g class="em-node-g' + (E.dragging === i ? ' is-drag' : '') + '" data-kf="' + i + '">' +
        '<circle class="em-node-hit" data-kf="' + i + '" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="17"/>' +
        '<circle class="em-node" data-kf="' + i + '" cx="' + x.toFixed(1) + '" cy="' + y.toFixed(1) + '" r="' + (E.dragging === i ? 8.5 : 7) + '"/>' +
        '<text class="em-node-label" x="' + lx.toFixed(1) + '" y="' + ly.toFixed(1) + '" text-anchor="' + anchor + '">' + fmtSpeed(k.v) + '</text>' +
      '</g>';
    });
    return h;
  }
  function paintGraph() {
    const svg = document.getElementById('emGraph');
    if (!svg) return;
    svg.innerHTML = graphSvg();
    const p = currentPreset();
    const name = p ? p.name : E.st.preset;
    setText('emGraphTitle', name + (isCustom() ? ' · edited' : ''));
    const keys = (E.local && E.local.keys) || [];
    setText('emKeyHint', keys.length ? (keys.length + ' keyframes · ' + curEase() + ' · ' + fmtSec(outDuration()) + ' out') : '—');
  }

  function paintKeyframes() {
    const box = document.getElementById('emKfList');
    if (!box) return;
    const L = E.local;
    if (!L) { box.innerHTML = ''; return; }
    let html = '';
    L.keyframes.forEach(function (k, i) {
      const pct = Math.round(clamp((Math.log2(clamp(k.speed, 0.125, 8)) - LV_MIN) / (LV_MAX - LV_MIN), 0.04, 1) * 100);
      html += '<div class="em-kf-row">' +
        '<span class="em-kf-idx">' + String(i + 1).padStart(2, '0') + '</span>' +
        '<div class="em-kf-main"><strong>RAMP ' + fmtSpeed(k.speed) + '</strong><span>' + k.out_sec.toFixed(2) + 's out · ' + k.src_sec.toFixed(2) + 's source</span></div>' +
        '<span class="em-kf-bar" aria-hidden="true"><i style="width:' + pct + '%"></i></span>' +
      '</div>';
    });
    box.innerHTML = html;
    setText('emKfCount', String(L.keyframes.length));
  }

  function waveBars(seed, n) {
    let out = '';
    let s = 0;
    for (let i = 0; i < String(seed).length; i++) s = (s * 31 + String(seed).charCodeAt(i)) >>> 0;
    for (let i = 0; i < n; i++) {
      const v = Math.abs(Math.sin(i * 0.83 + s * 0.0007) * Math.cos(i * 0.31 + 0.4));
      const h = 0.16 + 0.8 * v;
      out += '<i style="height:' + Math.round(h * 100) + '%"></i>';
    }
    return out;
  }
  function paintAnchors() {
    const lane = document.getElementById('emAnchors');
    const summary = document.getElementById('emAnchorSummary');
    if (!lane) return;
    const L = E.local;
    if (!E.st.video || !L) {
      lane.hidden = true; lane.innerHTML = '';
      if (summary) { summary.textContent = '—'; summary.title = ''; }
      return;
    }
    const A = E.anchors;
    if (!A) {
      lane.hidden = !E.anchorsLoading;
      lane.innerHTML = E.anchorsLoading ? '<span class="em-anchor-empty">Detecting beats and cuts…</span>' : '';
      if (summary) summary.textContent = E.anchorsLoading ? 'Detecting anchors…' : 'No anchors loaded yet';
      return;
    }
    if (A.error) {
      lane.hidden = true; lane.innerHTML = '';
      if (summary) {
        summary.textContent = 'Anchors unavailable';
        summary.title = (A.notes && A.notes[0]) || '';
      }
      return;
    }
    const dur = Math.max(0.01, Number(A.duration || effDuration()) || 0.01);
    const beats = A.beats || [], cuts = A.cuts || [];
    const keys = L.keys, ease = curEase();
    const tolFrac = (Number(A.tol) || 0.18) / Math.max(0.01, L.outDuration || 1);
    const interior = keys.slice(1, -1);
    let html = '';
    function mark(t, cls, title) {
      const q = clamp(t / dur, 0, 1);
      const f = outFracForSrc(keys, q, ease);
      let near = false;
      interior.forEach(function (k) { if (Math.abs(k.t - f) <= tolFrac + 1e-6) near = true; });
      html += '<span class="em-anchor ' + cls + (near ? ' is-near' : '') + '" style="left:' + (f * 100).toFixed(2) + '%" title="' + RK.attr(title) + '"></span>';
    }
    beats.forEach(function (t) { mark(t, 'is-beat', 'Beat · ' + Number(t).toFixed(2) + 's source'); });
    cuts.forEach(function (t) { mark(t, 'is-cut', 'Cut · ' + Number(t).toFixed(2) + 's source'); });
    lane.hidden = false;
    lane.innerHTML = html || '<span class="em-anchor-empty">No beat or cut anchors in this range.</span>';
    if (summary) {
      const empty = !beats.length && !cuts.length;
      const note = (empty && A.notes && A.notes.length) ? (' · ' + A.notes[0]) : '';
      summary.textContent = beats.length + ' beat' + (beats.length === 1 ? '' : 's') + ' · ' +
        cuts.length + ' cut' + (cuts.length === 1 ? '' : 's') + note;
      summary.title = (A.notes && A.notes.length) ? A.notes.join(' ')
        : 'Anchors mapped onto the output timeline for the current curve.';
    }
  }

  function paintTimeline() {
    const box = document.getElementById('emStrip');
    if (!box) return;
    const L = E.local;
    if (!L) { box.innerHTML = ''; paintAnchors(); return; }
    const keys = L.keys, outDur = L.outDuration, ease = curEase();
    const N = 16;
    let bands = '';
    for (let i = 0; i < N; i++) {
      const v = speedAt(keys, (i + 0.5) / N, ease);
      const nv = clamp((Math.log2(clamp(v, 0.125, 8)) - LV_MIN) / (LV_MAX - LV_MIN), 0, 1);
      bands += '<i style="opacity:' + (0.14 + nv * 0.8).toFixed(2) + '"></i>';
    }
    let fx = '';
    for (let i = 0; i <= 32; i++) {
      const t = i / 32;
      const v = speedAt(keys, t, ease);
      const x = (t * 300).toFixed(1);
      const y = (31 - ((Math.log2(clamp(v, 0.125, 8)) - LV_MIN) / (LV_MAX - LV_MIN)) * 26).toFixed(1);
      fx += (i ? 'L' : 'M') + x + ' ' + y;
    }
    let ticks = '';
    let marks = '';
    L.keyframes.forEach(function (k, i) {
      const pct = (k.t * 100).toFixed(2);
      ticks += '<line x1="' + pct + '%" y1="0" x2="' + pct + '%" y2="100%"/>';
      const align = i === 0 ? 'left:0' : i === L.keyframes.length - 1 ? 'right:0' : 'left:' + pct + '%;transform:translateX(-50%)';
      marks += '<span class="em-tl-mark" style="' + align + '">' + fmtSpeed(k.speed) + '</span>';
    });
    const srcName = (E.info && E.info.source && E.info.source.name) || baseName(E.st.video) || 'clip';
    const rulerTicks = [0, 0.25, 0.5, 0.75, 1].map(function (t) {
      return '<span style="left:' + (t * 100) + '%">' + fmtSec(t * outDur) + '</span>';
    }).join('');
    box.innerHTML =
      '<div class="em-tl-row"><span></span><div class="em-tl-ruler">' + rulerTicks + '</div></div>' +
      '<div class="em-tl-body">' +
        '<div class="em-tl-tags"><span>V1</span><span>FX</span><span>A1</span><span></span></div>' +
        '<div class="em-tl-scope">' +
          '<div class="em-tl-track em-tl-clip" title="' + RK.attr(srcName) + '">' + bands + '<b>' + RK.esc(srcName) + '</b></div>' +
          '<div class="em-tl-track em-tl-fx"><svg viewBox="0 0 300 34" preserveAspectRatio="none" aria-hidden="true"><path d="' + fx + '"/></svg></div>' +
          '<div class="em-tl-track em-tl-wave" aria-hidden="true">' + waveBars(srcName, 56) + '</div>' +
          '<div class="em-tl-marks"><div class="em-tl-ticks">' + ticks + '</div>' + marks + '</div>' +
          '<div class="em-tl-playhead" id="emTlPlay" style="left:' + (E.playT * 100).toFixed(2) + '%"></div>' +
        '</div>' +
      '</div>';
    setText('emMarkerCount', L.keyframes.length + ' marks');
    paintAnchors();
  }

  function previewUrl() {
    const info = E.info;
    if (!info) return '';
    const baked = info.output && info.output.exists ? info.output.url : '';
    const src = info.source && info.source.url ? info.source.url : '';
    if (E.previewMode === 'source') return src;
    return baked || src;
  }
  function paintPreview() {
    const info = E.info;
    const video = document.getElementById('emVideo');
    const empty = document.getElementById('emMonitorEmpty');
    const monitor = document.getElementById('emMonitor');
    const reels = curRatio() === '9:16';
    if (monitor) monitor.classList.toggle('is-reels', reels);
    const url = previewUrl();
    const baked = hasBaked() && previewUrl() === (info && info.output ? info.output.url : '');
    if (video) {
      if (url) {
        if (video.dataset.emSrc !== url) {
          video.dataset.emSrc = url;
          video.src = url;
          try { video.load(); } catch (e) { /* ignore */ }
        }
        video.hidden = false;
      } else {
        video.hidden = true;
        video.removeAttribute('src');
        delete video.dataset.emSrc;
      }
    }
    if (empty) empty.hidden = !!url;
    setText('emPreviewTitle', baked ? 'Rendered ramp' : (url ? 'Source clip' : 'No preview'));
    const kind = document.getElementById('emPreviewKind');
    if (kind) {
      kind.textContent = baked ? 'Rendered file' : (url ? 'Source · unramped' : '—');
      kind.classList.toggle('is-accent', baked);
    }
    let fileText = '—';
    if (info) fileText = baked ? info.output.mp4 : ((info.source && info.source.name) || '—');
    setText('emPreviewFile', fileText);
    const seg = document.getElementById('emSrcSeg');
    if (seg) {
      seg.hidden = !hasBaked();
      seg.querySelectorAll('.seg-btn').forEach(function (b) {
        const on = (b.dataset.mode === 'source') === (E.previewMode === 'source');
        b.classList.toggle('is-active', on);
        b.setAttribute('aria-selected', on ? 'true' : 'false');
      });
    }
    const note = document.getElementById('emTransportNote');
    if (note) {
      const audioTag = info && info.audio_kept ? 'audio kept' : (info && info.has_audio === false ? 'no audio' : 'video only');
      note.textContent = baked ? ('Playing the baked MP4 · ' + audioTag + (reels ? ' · 9:16' : ''))
        : (url ? (reels ? 'Source preview — centre-cropped to 9:16' : 'Bake to preview the actual ramp') : 'No clip loaded');
    }
    const title = document.getElementById('emPreviewFile');
    if (title) title.title = fileText;
  }

  function paintCommand() {
    const el = document.getElementById('emCmd');
    if (!el) return;
    const info = E.info;
    if (!info || !info.command) { el.innerHTML = '<span class="em-cmd-dim">Command preview appears after Analyze.</span>'; return; }
    const c = info.command.map(function (a) { return typeof a === 'string' ? RK.shortPath(a) : a; });
    const fps = Math.round((Number(info.fps) || 30) * 1000) / 1000;
    const vf = String(info.vf || '');
    const k = vf.indexOf("setpts='");
    const pre = k > 0 ? vf.slice(0, k) : '';
    const shortVf = pre + "setpts='<piecewise ramp>'," + (info.smooth ? 'minterpolate=fps=' + fps + ':mi_mode=mci' : 'fps=' + fps);
    const i = c.indexOf('-vf');
    if (i !== -1 && c[i + 1]) c[i + 1] = shortVf;
    const fc = c.indexOf('-filter_complex');
    if (fc !== -1 && c[fc + 1]) {
      c[fc + 1] = '[0:v]' + shortVf + '[vout];' +
        (info.audio_kept ? '[0:a]<piecewise atempo segments · pitch preserved>[aout]' : '<video-only>');
    }
    el.innerHTML = '<span class="em-cmd-prompt">›</span><code>' + RK.esc(c.map(quoteArg).join(' ')) + '</code>';
  }

  function paintResult() {
    const box = document.getElementById('emResult');
    if (!box) return;
    const info = E.info;
    const latest = E.meta && E.meta.latest;
    if (!info) { box.innerHTML = ''; return; }
    const out = info.output || {};
    const sameAsLatest = latest && latest.files && latest.files.mp4 === out.mp4;
    let html = '';
    if (out.exists) {
      const res = sameAsLatest && latest.result ? latest.result : null;
      const aKept = res && typeof res.has_audio === 'boolean' ? res.has_audio : !!info.audio_kept;
      const aTag = aKept ? ' · audio kept' : ' · video only';
      const fallback = (info.out_width && info.out_height) ? (info.out_width + '×' + info.out_height + ' · ' + (info.ratio || '16:9') + ' · baked MP4') : 'baked MP4';
      html += '<div class="em-result-card is-baked">' +
        '<div class="em-result-head"><span class="em-tag is-accent">Rendered file</span><span class="em-result-meta">' + (res ? (res.width + '×' + res.height + ' · ' + fmtSec(res.duration) + ' · ' + fmtSpeed(res.fps).replace('×', '') + ' fps') : fallback) + aTag + '</span></div>' +
        '<code class="em-result-path" title="' + RK.attr(out.mp4) + '">state\\ramps\\' + RK.esc(out.mp4) + '</code>' +
        '<div class="em-result-actions">' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="em-copy-mp4">' + icon('copy', 13) + 'Copy MP4 path</button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-open="ramps">' + icon('folder', 13) + 'Open ramps folder</button>' +
        '</div>' +
      '</div>';
    } else if (sameAsLatest && !latest.baked) {
      html += '<div class="em-result-card">' +
        '<div class="em-result-head"><span class="em-tag">Plan for Resolve</span><span class="em-result-meta">JSON + EDL written' + (info.ratio === '9:16' ? ' · 9:16' : '') + '</span></div>' +
        '<code class="em-result-path">state\\ramps\\' + RK.esc(out.json) + '</code>' +
        '<div class="em-result-actions">' +
          '<button type="button" class="btn btn-ghost btn-sm" data-open="ramps">' + icon('folder', 13) + 'Open ramps folder</button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="em-copy-json">' + icon('copy', 13) + 'Copy plan path</button>' +
        '</div>' +
      '</div>';
    } else {
      html += '<div class="em-result-card is-empty">' +
        '<div class="em-result-head"><span class="em-tag">Not rendered yet</span><span class="em-result-meta">' + RK.esc(out.mp4 || '') + '</span></div>' +
        '<div class="em-result-actions"><button type="button" class="btn btn-ghost btn-sm" data-open="ramps">' + icon('folder', 13) + 'Open ramps folder</button></div>' +
      '</div>';
    }
    box.innerHTML = html;
  }

  function paintJob() {
    const e = E.jobId && RK.state.jobEntries[E.jobId];
    const pill = document.getElementById('emJobPill');
    const text = document.getElementById('emJobPillText');
    const log = document.getElementById('emLog');
    const status = (e && e.status) || E.jobStatus || 'idle';
    if (pill) {
      pill.className = 'job-pill' + (status === 'running' ? ' is-running' : status === 'done' ? ' is-done' : status === 'failed' ? ' is-failed' : status === 'cancelled' ? ' is-cancelled' : '');
    }
    if (text) text.textContent = status === 'running' ? (e && e.cancelling ? 'Stopping…' : 'Baking') : status === 'done' ? 'Done' : status === 'failed' ? 'Failed' : status === 'cancelled' ? 'Cancelled' : 'Idle';
    if (log) {
      const lines = (e && e.lines) || [];
      if (!lines.length) {
        log.innerHTML = '<span class="em-log-empty">Press “Bake ramped clip” — ffmpeg output streams here.</span>';
      } else {
        log.innerHTML = lines.map(function (ln) {
          const cls = /fail|error|traceback/i.test(ln) ? ' is-err' : /^\[kit\]/.test(ln) ? ' is-kit' : '';
          return '<span class="em-log-ln' + cls + '">' + RK.esc(ln) + '</span>';
        }).join('');
        log.scrollTop = log.scrollHeight;
      }
    }
    paintButtons();
  }

  function paintAll() {
    paintPresets();
    paintControls();
    paintStats();
    paintStatus();
    paintButtons();
    paintGraph();
    paintKeyframes();
    paintTimeline();
    paintPreview();
    paintCommand();
    paintResult();
    paintJob();
  }

  /* ======================================================================
     Playhead / video sync
     ====================================================================== */
  function setPlayhead(frac) {
    frac = clamp(Number(frac) || 0, 0, 1);
    E.playT = frac;
    const x = gx(frac).toFixed(1);
    const line = document.getElementById('emGraphPlay');
    const head = document.getElementById('emGraphPlayHead');
    if (line) { line.setAttribute('x1', x); line.setAttribute('x2', x); }
    if (head) head.setAttribute('d', 'M' + x + ' ' + (GY0 - 4) + 'l-5 -7h10z');
    const tl = document.getElementById('emTlPlay');
    if (tl) tl.style.left = (frac * 100).toFixed(2) + '%';
    const outDur = outDuration();
    setText('emCurTime', fmtSec(frac * outDur));
    const L = E.local;
    if (L) setText('emLiveSpeed', fmtSpeed(speedAt(L.keys, frac, curEase())));
  }
  function syncFromVideo() {
    const v = document.getElementById('emVideo');
    if (!v) return;
    const d = (isFinite(v.duration) && v.duration > 0) ? v.duration : outDuration();
    const frac = d > 0 ? clamp(v.currentTime / d, 0, 1) : 0;
    setPlayhead(frac);
  }
  function startRaf() {
    stopRaf();
    const step = function () {
      syncFromVideo();
      const v = document.getElementById('emVideo');
      if (v && !v.paused && !v.ended) E.raf = requestAnimationFrame(step);
      else E.raf = 0;
    };
    E.raf = requestAnimationFrame(step);
  }
  function stopRaf() { if (E.raf) { cancelAnimationFrame(E.raf); E.raf = 0; } }

  /* ======================================================================
     Binding
     ====================================================================== */
  function bindPage() {
    const video = document.getElementById('emVideo');
    if (video && !video.dataset.emBound) {
      video.dataset.emBound = '1';
      video.addEventListener('timeupdate', syncFromVideo);
      video.addEventListener('seeked', syncFromVideo);
      video.addEventListener('loadedmetadata', syncFromVideo);
      video.addEventListener('play', startRaf);
      video.addEventListener('pause', function () { stopRaf(); syncFromVideo(); });
      video.addEventListener('ended', function () { stopRaf(); syncFromVideo(); });
      video.addEventListener('error', function () {
        if (!video.getAttribute('src')) return;
        const note = document.getElementById('emTransportNote');
        if (note) note.textContent = 'This format cannot preview in the browser — the bake still works; open the MP4 in a player.';
      });
    }
    const svg = document.getElementById('emGraph');
    if (svg && !svg.dataset.emBound) {
      svg.dataset.emBound = '1';
      svg.addEventListener('pointerdown', onGraphDown);
      svg.addEventListener('pointermove', onGraphMove);
      svg.addEventListener('pointerup', onGraphUp);
      svg.addEventListener('pointercancel', onGraphUp);
    }
  }

  function svgPoint(ev) {
    const svg = document.getElementById('emGraph');
    const r = svg.getBoundingClientRect();
    if (!r.width || !r.height) return { x: 0, y: 0 };
    return { x: (ev.clientX - r.left) / r.width * GW, y: (ev.clientY - r.top) / r.height * GH };
  }
  function onGraphDown(ev) {
    const svg = document.getElementById('emGraph');
    if (!svg || !E.local) return;
    const hit = ev.target && ev.target.closest ? ev.target.closest('[data-kf]') : null;
    if (!hit) {
      const p = svgPoint(ev);
      if (p.x >= GX0 - 6 && p.x <= GX1 + 6) seekToT((p.x - GX0) / (GX1 - GX0));
      return;
    }
    ev.preventDefault();
    const idx = Number(hit.dataset.kf);
    const keys = currentKeys();
    if (!keys.length || idx < 0 || idx >= keys.length) return;
    E.dragging = idx;
    E.dragKeys = keys;
    try { svg.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    paintGraph();
  }
  function onGraphMove(ev) {
    if (E.dragging < 0 || !E.dragKeys) return;
    ev.preventDefault();
    const svg = document.getElementById('emGraph');
    const p = svgPoint(ev);
    const keys = E.dragKeys, i = E.dragging, k = keys[i];
    const t = clamp((p.x - GX0) / (GX1 - GX0), 0, 1);
    const lv = LV_MAX - clamp((p.y - GY0) / (GY1 - GY0), 0, 1) * (LV_MAX - LV_MIN);
    const v = clamp(Math.round(Math.pow(2, lv) * 20) / 20, 0.1, 8);
    if (i === 0) k.t = 0;
    else if (i === keys.length - 1) k.t = 1;
    else k.t = clamp(t, keys[i - 1].t + 0.02, keys[i + 1].t - 0.02);
    k.v = v;
    E.st.keys = keys.map(function (x) { return { t: Math.round(x.t * 1000) / 1000, v: Math.round(x.v * 100) / 100 }; });
    updateLocal();
    paintGraph();
    paintStats();
    paintKeyframes();
    paintTimeline();
    scheduleAnalyze(260);
  }
  function onGraphUp(ev) {
    if (E.dragging < 0) return;
    const svg = document.getElementById('emGraph');
    try { if (svg) svg.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    E.dragging = -1;
    E.dragKeys = null;
    saveState();
    updateLocal();
    paintAll();
    analyze(false);
  }

  function bindOnce() {
    if (E.boundOnce) return;
    E.boundOnce = true;
    loadState();
    const handler = function (ev) {
      const t = ev.target;
      if (!t || !t.matches) return;
      const el = t.closest('[data-em-field]');
      if (!el) return;
      if (ev.type === 'input' && (el.matches('select') || el.matches('input[type="checkbox"]'))) return;
      if (ev.type === 'change' && el.matches('input[type="number"], input[type="text"]')) return;
      onField(ev, el);
    };
    document.addEventListener('input', handler);
    document.addEventListener('change', handler);
    document.addEventListener('keydown', function (ev) {
      if (RK.state.view !== 'editmachine') return;
      if (ev.defaultPrevented || ev.ctrlKey || ev.metaKey || ev.altKey) return;
      const mroot = document.getElementById('modalRoot');
      if (mroot && !mroot.hidden) return;
      const t = ev.target;
      const tag = t && t.tagName ? t.tagName.toLowerCase() : '';
      if (tag === 'input' || tag === 'textarea' || tag === 'select' || (t && t.isContentEditable)) return;
      if (!E.meta) return;
      const key = ev.key;
      if (key === ' ' || key === 'Spacebar') { ev.preventDefault(); togglePlay(); }
      else if (key === 'ArrowLeft') { ev.preventDefault(); seekBy(-0.25); }
      else if (key === 'ArrowRight') { ev.preventDefault(); seekBy(0.25); }
      else if (key === 'Home') { ev.preventDefault(); seekToT(0); }
      else if (key === 'End') { ev.preventDefault(); seekToT(1); }
      else if (key === 'r' || key === 'R') { ev.preventDefault(); restartVideo(); }
      else if (key === 'b' || key === 'B') { ev.preventDefault(); if (!E.busy && E.jobStatus !== 'running') bake(); }
      else if (key === 's' || key === 'S') { ev.preventDefault(); savePlan(); }
      else if (key === 'a' || key === 'A') { ev.preventDefault(); toggleAudioShortcut(); }
      else if (key === 't' || key === 'T') { ev.preventDefault(); if (!E.snapping) snapToAnchors(); }
      else if (key === '3' || key === '4' || key === '5') { ev.preventDefault(); selectKf(Number(key)); }
    });
  }

  /* ======================================================================
     Runtime hooks
     ====================================================================== */
  RK.afterRenderEditMachine = function () {
    bindOnce();
    if (!E.meta) {
      ensureMeta().then(function () {
        if (RK.state.view !== 'editmachine') return;
        RK.renderCurrent(true);
      }).catch(function (err) {
        const st = document.getElementById('emStatus');
        if (st) { st.className = 'em-status is-err'; st.textContent = 'Could not load the Edit Machine: ' + (err.message || err); }
      });
      return;
    }
    bindPage();
    updateLocal();
    paintAll();
    const id = RK.state.pageJob.editmachine;
    const e = id && RK.state.jobEntries[id];
    if (e) {
      E.jobId = id; E.jobStatus = e.status;
      paintJob();
      if (e.status === 'running' && RK.ensurePolling) RK.ensurePolling();
    }
    analyze(!E.info);
  };

  RK.emOnJobTick = function (e) {
    if (!e || e.tool !== 'ramp') return;
    if (E.jobId !== e.id) { E.jobId = e.id; }
    E.jobStatus = e.status;
    if (RK.state.view === 'editmachine') paintJob();
  };

  RK.emOnJobLoaded = function (e) {
    if (!e || e.tool !== 'ramp') return;
    if (!applyArgs(e.args)) return;
    E.jobId = e.id; E.jobStatus = e.status; E.previewMode = 'auto';
    if (RK.state.view === 'editmachine') {
      updateLocal(); paintAll();
      analyze(!E.info);
    }
  };

  RK.emOnJobFinished = function (e) {
    if (!e || e.tool !== 'ramp') return;
    E.jobId = e.id;
    E.jobStatus = e.status;
    if (e.status === 'done') {
      E.previewMode = 'auto';
      refreshLatest().then(function () {
        if (RK.state.view !== 'editmachine') return;
        analyze(false);
      });
      setStatus('ok', 'Rendered file ready — previewing the baked MP4.');
    } else if (e.status === 'failed') {
      setStatus('err', 'Bake failed — check the console output.');
    } else if (e.status === 'cancelled') {
      setStatus('warn', 'Bake cancelled.');
    }
    if (RK.state.view === 'editmachine') paintAll();
  };

})(window.RK);
