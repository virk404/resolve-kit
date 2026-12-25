/* ResolveKit Studio — Rotoscope: SAM 2.1 subject tracking, prompts, alpha + matte export */
(function (RK) {
  'use strict';

  const STORE_KEY = 'rk_roto_v1';
  const PAGE = 'rotoscope';
  const RED = '#e2565f';
  const DEFAULT_BG = '#121417';
  const OBJ_COLORS = ['#FFB454', '#6FA8DC', '#7FC08A', '#D98BB5', '#C9A86A'];
  const MAX_OBJECTS = 16;
  const BRUSH_MIN = 0.008, BRUSH_MAX = 0.2, BRUSH_DEFAULT = 0.04;

  const R = RK.rt = {
    meta: null,
    metaLoading: null,
    probe: null,
    jobId: null,
    jobStatus: 'idle',
    status: null,
    boundOnce: false,
    frameTimer: 0,
    drag: null,
    history: [],
    resultUrl: '',
    pendingPrompts: null,
    st: {
      video: '', name: '', start: 0, end: 0,
      model: '', refine: true, alpha_mov: true, matte: true, preview: true, png_seq: false,
      preview_bg: DEFAULT_BG, crf: 18,
      objects: [{ id: 0, name: 'Subject 1', color: OBJ_COLORS[0] }],
      obj: 0,                // active object id (0-based)
      brush: BRUSH_DEFAULT,  // brush diameter as a fraction of frame width
      groups: [],            // [{t: source seconds, obj: object id, points: [{x, y, label}], box: [x0,y0,x1,y1]|null, strokes: [{label, size, points: [[x,y]...]}]}]
      tool: 'pos',           // 'pos' | 'neg' | 'box' | 'brush' | 'erase'
      frame: 0,              // current frame index inside the tracked range
      mode: 'prompts',       // 'prompts' | 'result'
      projectId: '',
      resultTab: 'preview',  // 'preview' | 'matte' | 'source'
      project: null
    }
  };

  /* ======================================================================
     Small helpers
     ====================================================================== */
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function r5(x) { return Math.round(clamp(Number(x) || 0, 0, 1) * 100000) / 100000; }
  function $(id) { return document.getElementById(id); }
  function setHTML(id, html) { const el = $(id); if (el) el.innerHTML = html; }
  function setText(id, text) { const el = $(id); if (el) el.textContent = text; }
  function icon(name, size) { return RK.icon(name, size); }

  function fmtSec(s) {
    const n = Math.max(0, Number(s) || 0);
    if (n < 60) return n.toFixed(n < 10 ? 2 : 1) + 's';
    const m = Math.floor(n / 60), sec = Math.floor(n % 60);
    return m + ':' + String(sec).padStart(2, '0');
  }
  function fmtFps(f) { const n = Number(f) || 0; return (Math.abs(n - Math.round(n)) < 0.01 ? String(Math.round(n)) : n.toFixed(2).replace(/0+$/, '')); }
  function fmtBytes(n) {
    const b = Number(n) || 0;
    if (b < 1024) return b + ' B';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
    if (b < 1073741824) return (b / 1048576).toFixed(1) + ' MB';
    return (b / 1073741824).toFixed(2) + ' GB';
  }
  function fmtWhen(iso) {
    if (!iso) return '';
    const d = new Date(String(iso).replace(' ', 'T'));
    if (isNaN(d.getTime())) return String(iso);
    const now = new Date();
    const same = d.toDateString() === now.toDateString();
    const hm = String(d.getHours()).padStart(2, '0') + ':' + String(d.getMinutes()).padStart(2, '0');
    return same ? ('today ' + hm) : ((d.getMonth() + 1) + '/' + d.getDate() + ' ' + hm);
  }
  function models() { return (R.meta && R.meta.models) || []; }
  function modelInfo(id) {
    const list = models();
    for (let i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return { id: id || 'large', name: 'Best', label: 'SAM 2.1 Large', vram: '~5 GB', note: '', downloaded: false };
  }
  function curModelId() {
    const id = R.st.model || (R.meta && R.meta.default_model) || 'large';
    const list = models();
    const info = modelInfo(id);
    if (list.length && !info.downloaded) {
      const def = modelInfo((R.meta && R.meta.default_model) || 'large');
      if (def.downloaded) return def.id;
      const first = list.filter(function (m) { return m.downloaded; })[0];
      if (first) return first.id;
    }
    return info.id;
  }
  function quoteArg(a) { a = String(a); return /[\s"]/.test(a) ? '"' + a.replace(/"/g, '\\"') + '"' : a; }

  /* ======================================================================
     State persistence
     ====================================================================== */
  function saveState() {
    try {
      const st = R.st;
      const out = {
        video: st.video, name: st.name, start: st.start, end: st.end, model: st.model,
        refine: st.refine, alpha_mov: st.alpha_mov, matte: st.matte, preview: st.preview, png_seq: st.png_seq,
        preview_bg: st.preview_bg, crf: st.crf, groups: st.groups, tool: st.tool, frame: st.frame,
        objects: st.objects, obj: st.obj, brush: st.brush,
        mode: st.mode, projectId: st.projectId, resultTab: st.resultTab
      };
      localStorage.setItem(STORE_KEY, JSON.stringify(out));
    } catch (e) { /* ignore */ }
  }
  function cleanStrokes(raw) {
    return (Array.isArray(raw) ? raw : []).map(function (s) {
      if (!s || typeof s !== 'object') return null;
      const pts = (Array.isArray(s.points) ? s.points : []).map(function (p) {
        const x = Array.isArray(p) ? p[0] : (p && p.x), y = Array.isArray(p) ? p[1] : (p && p.y);
        return [r5(x), r5(y)];
      }).filter(function (p) { return isFinite(p[0]) && isFinite(p[1]); });
      if (!pts.length) return null;
      const size = clamp(Number(s.size) || BRUSH_DEFAULT, BRUSH_MIN, BRUSH_MAX);
      return { label: s.label ? 1 : 0, size: Math.round(size * 10000) / 10000, points: pts };
    }).filter(function (s) { return !!s; });
  }
  function loadState() {
    let data = null;
    try { data = JSON.parse(localStorage.getItem(STORE_KEY) || 'null'); } catch (e) { data = null; }
    if (!data || typeof data !== 'object') return;
    const st = R.st;
    ['video', 'name', 'model', 'preview_bg', 'tool', 'mode', 'projectId', 'resultTab'].forEach(function (k) {
      if (typeof data[k] === 'string') st[k] = data[k];
    });
    ['start', 'end', 'crf', 'frame'].forEach(function (k) { if (typeof data[k] === 'number' && isFinite(data[k])) st[k] = data[k]; });
    ['refine', 'alpha_mov', 'matte', 'preview', 'png_seq'].forEach(function (k) { if (typeof data[k] === 'boolean') st[k] = data[k]; });
    if (Array.isArray(data.objects) && data.objects.length) {
      const seen = {};
      st.objects = [];
      data.objects.forEach(function (o, i) {
        if (!o || typeof o !== 'object') return;
        const id = clamp(Math.round(Number(o.id == null ? i : o.id)) || 0, 0, MAX_OBJECTS - 1);
        if (seen[id]) return;
        seen[id] = true;
        const rawName = String(o.name || '').replace(/\s+/g, ' ').trim().slice(0, 40);
        const col = /^#[0-9a-fA-F]{6}$/.test(String(o.color || '')) ? String(o.color) : OBJ_COLORS[id % OBJ_COLORS.length];
        st.objects.push({ id: id, name: rawName || ('Subject ' + (id + 1)), color: col.toUpperCase() });
      });
      if (!st.objects.length) st.objects = [{ id: 0, name: 'Subject 1', color: OBJ_COLORS[0] }];
    }
    if (typeof data.obj === 'number' && isFinite(data.obj)) st.obj = Math.round(data.obj);
    if (typeof data.brush === 'number' && isFinite(data.brush)) st.brush = clamp(data.brush, BRUSH_MIN, BRUSH_MAX);
    if (Array.isArray(data.groups)) {
      st.groups = data.groups.filter(function (g) { return g && typeof g === 'object'; }).map(function (g) {
        return {
          t: Math.max(0, Number(g.t) || 0),
          obj: clamp(Math.round(Number(g.obj) || 0), 0, MAX_OBJECTS - 1),
          points: (Array.isArray(g.points) ? g.points : []).map(function (p) {
            return { x: r5(p.x), y: r5(p.y), label: p.label ? 1 : 0 };
          }),
          box: (Array.isArray(g.box) && g.box.length === 4) ? g.box.map(r5) : null,
          strokes: cleanStrokes(g.strokes)
        };
      }).filter(function (g) { return g.points.length || g.box || g.strokes.length; });
    }
    if (['pos', 'neg', 'box', 'brush', 'erase'].indexOf(st.tool) < 0) st.tool = 'pos';
    if (['prompts', 'result'].indexOf(st.mode) < 0) st.mode = 'prompts';
    if (['preview', 'matte', 'source'].indexOf(st.resultTab) < 0 && !/^obj\d+$/.test(st.resultTab || '')) st.resultTab = 'preview';
    if (!/^#?[0-9a-fA-F]{6}$/.test(st.preview_bg || '')) st.preview_bg = DEFAULT_BG;
    syncObjects();
  }
  function syncObjects() {
    const st = R.st;
    if (!Array.isArray(st.objects) || !st.objects.length) st.objects = [{ id: 0, name: 'Subject 1', color: OBJ_COLORS[0] }];
    if (!st.objects.some(function (o) { return Number(o.id) === Number(st.obj); })) st.obj = Number(st.objects[0].id) || 0;
  }

  /* ======================================================================
     Range math (prompts are stored in absolute source seconds so changing
     the tracked range never breaks them)
     ====================================================================== */
  function srcDur() { return (R.probe && Number(R.probe.duration)) || 0; }
  function fps() { return (R.probe && Number(R.probe.fps)) || 30; }
  function rangeStart() { const d = srcDur(); return d > 0 ? clamp(Number(R.st.start) || 0, 0, Math.max(0, d - 0.02)) : 0; }
  function rangeEnd() {
    const d = srcDur();
    if (d <= 0) return 0;
    const e = Number(R.st.end) > 0 ? Number(R.st.end) : d;
    return clamp(e, Math.min(d, rangeStart() + 0.02), d);
  }
  function frameCount() {
    const n = Math.round((rangeEnd() - rangeStart()) * fps());
    return Math.max(1, n);
  }
  function curFrame() { return clamp(Math.round(Number(R.st.frame) || 0), 0, frameCount() - 1); }
  function frameOfT(t) { return clamp(Math.round((Number(t) - rangeStart()) * fps()), 0, frameCount() - 1); }
  function tOfFrame(f) { return rangeStart() + clamp(Math.round(Number(f) || 0), 0, frameCount() - 1) / fps(); }
  function inRange(t) { return t >= rangeStart() - 1e-4 && t <= rangeEnd() + 1e-4; }
  function objList() {
    const st = R.st;
    if (!Array.isArray(st.objects) || !st.objects.length) st.objects = [{ id: 0, name: 'Subject 1', color: OBJ_COLORS[0] }];
    return st.objects;
  }
  function objInfo(id) {
    const oid = Number(id) || 0;
    const list = objList();
    for (let i = 0; i < list.length; i++) if (Number(list[i].id) === oid) return list[i];
    return { id: oid, name: 'Subject ' + (oid + 1), color: OBJ_COLORS[oid % OBJ_COLORS.length] };
  }
  function objColor(id) {
    const o = objInfo(id);
    return /^#[0-9a-fA-F]{6}$/.test(String(o.color || '')) ? o.color : OBJ_COLORS[(Number(id) || 0) % OBJ_COLORS.length];
  }
  function activeObj() { syncObjects(); return objInfo(R.st.obj); }
  function nextObjId() {
    const used = {};
    objList().forEach(function (o) { used[Number(o.id) || 0] = true; });
    for (let i = 0; i < MAX_OBJECTS; i++) if (!used[i]) return i;
    return -1;
  }
  function hasGroupContent(g) {
    return !!(g && ((g.points && g.points.length) || g.box || (g.strokes && g.strokes.length)));
  }
  function activeGroups() {
    return R.st.groups.filter(function (g) { return inRange(g.t) && hasGroupContent(g); });
  }
  function frameGroups(f) {
    const ff = (f == null) ? curFrame() : f;
    return activeGroups().filter(function (g) { return frameOfT(g.t) === ff; });
  }
  function curGroup(obj) {
    const oid = obj == null ? (Number(R.st.obj) || 0) : (Number(obj) || 0);
    const f = curFrame(), list = activeGroups();
    for (let i = 0; i < list.length; i++) if (frameOfT(list[i].t) === f && (Number(list[i].obj) || 0) === oid) return list[i];
    return null;
  }
  function groupAt(t, obj, create) {
    const oid = obj == null ? (Number(R.st.obj) || 0) : (Number(obj) || 0);
    const list = R.st.groups;
    for (let i = 0; i < list.length; i++) {
      if (Math.abs(list[i].t - t) < 1e-4 && (Number(list[i].obj) || 0) === oid) return list[i];
    }
    if (!create) return null;
    const g = { t: t, obj: oid, points: [], box: null, strokes: [] };
    list.push(g);
    list.sort(function (a, b) { return a.t - b.t || (Number(a.obj) || 0) - (Number(b.obj) || 0); });
    return g;
  }
  function promptsPayload() {
    const byKey = {}, out = [];
    activeGroups().forEach(function (g) {
      const f = frameOfT(g.t);
      const oid = Number(g.obj) || 0;
      const key = f + ':' + oid;
      let slot = byKey[key];
      if (!slot) { slot = byKey[key] = { frame: f, obj: oid, points: [], box: null, strokes: [] }; out.push(slot); }
      g.points.forEach(function (p) { slot.points.push([r5(p.x), r5(p.y), p.label ? 1 : 0]); });
      if (g.box && !slot.box) slot.box = g.box.map(r5);
      (g.strokes || []).forEach(function (s) {
        slot.strokes.push({
          label: s.label ? 1 : 0, size: s.size || R.st.brush || BRUSH_DEFAULT,
          points: (s.points || []).map(function (pt) { return [r5(pt[0]), r5(pt[1])]; })
        });
      });
    });
    out.sort(function (a, b) { return a.frame - b.frame || a.obj - b.obj; });
    return {
      groups: out,
      objects: objList().map(function (o) { return { id: Number(o.id) || 0, name: String(o.name || ''), color: o.color || '' }; })
    };
  }
  function promptStats() {
    let pos = 0, neg = 0, box = 0, strokes = 0;
    const objs = {};
    const list = activeGroups();
    list.forEach(function (g) {
      const oid = Number(g.obj) || 0;
      let any = false;
      (g.points || []).forEach(function (p) { if (p.label) { pos++; } else { neg++; } any = true; });
      if (g.box) { box++; any = true; }
      (g.strokes || []).forEach(function () { strokes++; any = true; });
      if (any) objs[oid] = true;
    });
    return {
      pos: pos, neg: neg, box: box, strokes: strokes, objects: Object.keys(objs).length,
      groups: list.length, frames: promptsPayload().groups.length
    };
  }
  function promptStatsText(s) {
    const parts = [];
    if (s.pos) parts.push(s.pos + ' subject');
    if (s.neg) parts.push(s.neg + ' exclude');
    if (s.box) parts.push(s.box + ' box' + (s.box === 1 ? '' : 'es'));
    if (s.strokes) parts.push(s.strokes + ' stroke' + (s.strokes === 1 ? '' : 's'));
    if (s.objects > 1) parts.push(s.objects + ' objects');
    return parts.join(' · ');
  }

  /* ======================================================================
     Prompt mutations
     ====================================================================== */
  function pushHistory() {
    R.history.push(JSON.stringify(R.st.groups));
    if (R.history.length > 40) R.history.shift();
  }
  function undo() {
    if (!R.history.length) return;
    try { R.st.groups = JSON.parse(R.history.pop()); } catch (e) { /* ignore */ }
    pruneEmpty();
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
  }
  function pruneEmpty() {
    R.st.groups = R.st.groups.filter(hasGroupContent);
  }
  function clearPrompts() {
    if (!R.st.groups.length) return;
    pushHistory();
    R.st.groups = [];
    R.drag = null;
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
    setStatus('info', 'Prompts cleared.');
  }
  function addPoint(x, y, label) {
    pushHistory();
    const g = groupAt(tOfFrame(curFrame()), R.st.obj, true);
    g.points.push({ x: r5(x), y: r5(y), label: label ? 1 : 0 });
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
    if (R.status && R.status.kind === 'warn') setStatus('', '');
  }
  function addStroke(label, points) {
    if (!points || !points.length) return;
    pushHistory();
    const g = groupAt(tOfFrame(curFrame()), R.st.obj, true);
    if (!Array.isArray(g.strokes)) g.strokes = [];
    g.strokes.push({
      label: label ? 1 : 0, size: Math.round((Number(R.st.brush) || BRUSH_DEFAULT) * 10000) / 10000,
      points: points.map(function (pt) { return [r5(pt[0]), r5(pt[1])]; })
    });
    pruneEmpty();
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
    if (R.status && R.status.kind === 'warn') setStatus('', '');
  }
  function nearestPoint(p, px, py) {
    const groups = frameGroups();
    let best = null, bestD = 14;
    groups.forEach(function (g) {
      (g.points || []).forEach(function (pt, i) {
        const d = Math.hypot(pt.x * p.w - px, pt.y * p.h - py);
        if (d < bestD) { bestD = d; best = { g: g, i: i }; }
      });
    });
    return best;
  }
  function removePoint(hit) {
    if (!hit || !hit.g || hit.i < 0 || hit.i >= ((hit.g.points || []).length)) return;
    pushHistory();
    hit.g.points.splice(hit.i, 1);
    pruneEmpty();
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
  }
  function setBox(box) {
    pushHistory();
    const g = groupAt(tOfFrame(curFrame()), R.st.obj, true);
    g.box = box;
    pruneEmpty();
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
  }
  function removeGroup(t, obj) {
    const oid = (obj == null) ? null : (Number(obj) || 0);
    const idx = R.st.groups.findIndex(function (g) {
      return Math.abs(g.t - t) < 1e-4 && (oid === null || (Number(g.obj) || 0) === oid);
    });
    if (idx < 0) return;
    pushHistory();
    R.st.groups.splice(idx, 1);
    saveState(); paintPrompts(); paintFrameUI(); drawOverlay(); paintButtons(); paintHeader();
  }
  function addObject() {
    const id = nextObjId();
    if (id < 0) { setStatus('warn', 'Up to ' + MAX_OBJECTS + ' objects per project.'); return; }
    const n = objList().length + 1;
    R.st.objects.push({ id: id, name: 'Subject ' + n, color: OBJ_COLORS[id % OBJ_COLORS.length] });
    R.st.obj = id;
    saveState(); paintObjects(); paintFrameUI(); paintPrompts(); drawOverlay(); paintButtons(); paintHeader();
    setStatus('info', 'Editing ' + R.st.objects[R.st.objects.length - 1].name + ' — click, box or paint it on the frame, then track.');
  }
  function selectObject(id) {
    const oid = Number(id) || 0;
    if (!objList().some(function (o) { return Number(o.id) === oid; })) return;
    if ((Number(R.st.obj) || 0) === oid) return;
    R.st.obj = oid;
    saveState(); paintObjects(); paintFrameUI(); paintPrompts(); drawOverlay(); paintHeader();
  }
  function renameObject(id) {
    const oid = Number(id) || 0;
    const raw = objList().filter(function (o) { return Number(o.id) === oid; })[0];
    if (!raw) return;
    let name = null;
    try { name = window.prompt('Rename object', raw.name || ('Subject ' + (oid + 1))); } catch (e) { name = null; }
    if (name == null) return;
    name = String(name).replace(/\s+/g, ' ').trim().slice(0, 40);
    if (!name) return;
    raw.name = name;
    saveState(); paintObjects(); paintPrompts(); drawOverlay(); paintHeader();
  }
  function removeObject(id) {
    const list = objList();
    if (list.length <= 1) { setStatus('warn', 'Keep at least one object.'); return; }
    const oid = Number(id) || 0;
    const target = list.filter(function (o) { return Number(o.id) === oid; })[0];
    if (!target) return;
    const removed = target.name || ('Subject ' + (oid + 1));
    const before = R.st.groups.length;
    R.st.groups = R.st.groups.filter(function (g) { return (Number(g.obj) || 0) !== oid; });
    R.st.objects = list.filter(function (o) { return Number(o.id) !== oid; });
    if ((Number(R.st.obj) || 0) === oid) R.st.obj = Number(R.st.objects[0].id) || 0;
    saveState(); paintObjects(); paintFrameUI(); paintPrompts(); drawOverlay(); paintButtons(); paintHeader();
    setStatus('info', 'Removed ' + removed + (before !== R.st.groups.length ? ' and its prompts.' : '.'));
  }
  function setBrushSize(v) {
    R.st.brush = clamp(Number(v) || BRUSH_DEFAULT, BRUSH_MIN, BRUSH_MAX);
    saveState();
    const bs = $('rtBrushSize');
    if (bs) bs.value = String(Math.round(R.st.brush * 1000) / 10);
    setText('rtBrushSizeVal', Math.round(R.st.brush * 100) + '%');
    paintFrameUI(); drawOverlay();
  }

  /* ======================================================================
     Status
     ====================================================================== */
  function setStatus(kind, msg) {
    R.status = kind && msg ? { kind: kind, msg: msg } : null;
    paintStatus();
  }
  function paintStatus() {
    const el = $('rtStatus');
    if (!el) return;
    const s = R.status;
    if (!s || !s.msg) { el.className = 'rt-status'; el.innerHTML = ''; return; }
    const ico = s.kind === 'err' || s.kind === 'warn' ? 'alert' : s.kind === 'ok' ? 'check' : 'info';
    el.className = 'rt-status is-' + s.kind;
    el.innerHTML = icon(ico, 14) + '<span>' + RK.esc(s.msg) + '</span>';
  }

  /* ======================================================================
     Meta / engine
     ====================================================================== */
  function loadMeta(force) {
    if (R.meta && !force) return Promise.resolve(R.meta);
    if (R.metaLoading && !force) return R.metaLoading;
    R.metaLoading = RK.getJSON('/api/roto').then(function (d) {
      R.meta = d;
      R.metaLoading = null;
      const st = R.st;
      if (!st.model) st.model = d.default_model || 'large';
      if (!/^#?[0-9a-fA-F]{6}$/.test(st.preview_bg || '')) st.preview_bg = d.default_preview_bg || DEFAULT_BG;
      if (d.latest) {
        st.project = d.latest;
        if (!st.projectId) st.projectId = d.latest.id;
      }
      return d;
    }, function (err) { R.metaLoading = null; throw err; });
    return R.metaLoading;
  }

  /* ======================================================================
     Source clip loading + frame picker
     ====================================================================== */
  function samplePath() { return (R.meta && R.meta.sample_video) || ''; }

  function applyProbe(probe, opts) {
    opts = opts || {};
    const st = R.st;
    R.probe = probe;
    const dur = Number(probe.duration) || 0;
    if (!opts.keepName && !st.name) st.name = String(probe.name || '').replace(/\.[^.]+$/, '');
    st.start = clamp(Number(st.start) || 0, 0, Math.max(0, dur - 0.05));
    st.end = (Number(st.end) > 0) ? clamp(Number(st.end), Math.min(dur, st.start + 0.05), dur) : 0;
    if (opts.promptsFromFrames) {
      const pf = opts.promptsFromFrames || {};
      const arr = pf.groups || [];
      if (Array.isArray(pf.objects) && pf.objects.length) {
        const seen = {}, objs = [];
        pf.objects.forEach(function (o, i) {
          if (!o || typeof o !== 'object') return;
          const id = clamp(Math.round(Number(o.id == null ? i : o.id)) || 0, 0, MAX_OBJECTS - 1);
          if (seen[id]) return;
          seen[id] = true;
          const nm = String(o.name || '').replace(/\s+/g, ' ').trim().slice(0, 40);
          const col = /^#[0-9a-fA-F]{6}$/.test(String(o.color || '')) ? String(o.color) : OBJ_COLORS[id % OBJ_COLORS.length];
          objs.push({ id: id, name: nm || ('Subject ' + (id + 1)), color: col.toUpperCase() });
        });
        if (objs.length) st.objects = objs;
      }
      st.groups = arr.map(function (g) {
        return {
          t: st.start + (Number(g.frame) || 0) / (Number(probe.fps) || 30),
          obj: clamp(Math.round(Number(g.obj) || 0), 0, MAX_OBJECTS - 1),
          points: (g.points || []).map(function (p) { return { x: r5(p.x), y: r5(p.y), label: p.label ? 1 : 0 }; }),
          box: (Array.isArray(g.box) && g.box.length === 4) ? g.box.map(r5) : null,
          strokes: cleanStrokes(g.strokes || [])
        };
      }).filter(hasGroupContent);
      syncObjects();
    } else if (!opts.keepPrompts) {
      st.groups = [];
    }
    st.frame = clamp(Number(st.frame) || 0, 0, Math.max(0, Math.round((((st.end > 0 ? st.end : dur) - st.start)) * (Number(probe.fps) || 30)) - 1));
    if (opts.mode) st.mode = opts.mode;
    else if (!opts.keepMode) st.mode = 'prompts';
    R.history = [];
    saveState();
  }

  async function loadSource(opts) {
    opts = opts || {};
    const path = String(R.st.video || '').trim();
    if (!path) { setStatus('warn', 'Choose a source clip first.'); return; }
    setStatus('info', 'Reading clip…');
    let probe;
    try { probe = await RK.postJSON('/api/roto/probe', { video: path }); }
    catch (err) {
      R.probe = null;
      setStatus('err', err.message || String(err));
      paintAll();
      return;
    }
    applyProbe(probe, opts);
    if (R.st.mode === 'result' && !R.st.project) R.st.mode = 'prompts';
    paintAll();
    showFrame(true);
    setStatus('ok', 'Clip loaded · ' + probe.width + '×' + probe.height + ' · ' + fmtFps(probe.fps) + ' fps · ' + fmtSec(probe.duration) + (probe.has_audio ? ' · audio' : ''));
  }

  function showFrame(immediate) {
    const img = $('rtFrame');
    if (!img || !R.probe) return;
    const t = tOfFrame(curFrame());
    const url = '/api/roto/frame?path=' + encodeURIComponent(R.probe.path) + '&t=' + t.toFixed(4) + '&w=1280';
    clearTimeout(R.frameTimer);
    const apply = function () {
      const cur = $('rtFrame');
      if (!cur) return;
      if (cur.getAttribute('data-src') !== url) { cur.setAttribute('data-src', url); cur.src = url; }
    };
    if (immediate) apply(); else R.frameTimer = setTimeout(apply, 70);
  }

  function seekToFrame(f, immediate) {
    R.st.frame = clamp(Math.round(Number(f) || 0), 0, frameCount() - 1);
    showFrame(!!immediate);
    paintFrameUI();
    drawOverlay();
  }
  function stepFrame(d) {
    seekToFrame(curFrame() + d, false);
  }

  /* ======================================================================
     Overlay canvas (points + box)
     ====================================================================== */
  function normBox(d) {
    return [Math.min(d.x0, d.x1), Math.min(d.y0, d.y1), Math.max(d.x0, d.x1), Math.max(d.y0, d.y1)];
  }
  function drawStrokePath(ctx, pts, w, h, color, alpha, size) {
    if (!pts || !pts.length) return;
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.fillStyle = color;
    ctx.strokeStyle = color;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    const lw = Math.max(1, (Number(size) || BRUSH_DEFAULT) * w);
    if (pts.length === 1) {
      ctx.beginPath(); ctx.arc(pts[0][0] * w, pts[0][1] * h, lw / 2, 0, Math.PI * 2); ctx.fill();
    } else {
      ctx.beginPath();
      ctx.moveTo(pts[0][0] * w, pts[0][1] * h);
      for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0] * w, pts[i][1] * h);
      ctx.lineWidth = lw;
      ctx.stroke();
      [pts[0], pts[pts.length - 1]].forEach(function (p) {
        ctx.beginPath(); ctx.arc(p[0] * w, p[1] * h, lw / 2, 0, Math.PI * 2); ctx.fill();
      });
    }
    ctx.restore();
  }
  function drawPointMark(ctx, p, w, h, color) {
    const rad = clamp(w * 0.012, 7, 11);
    const cx = p.x * w, cy = p.y * h;
    const pos = !!p.label;
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, rad + 2.2, 0, Math.PI * 2);
    ctx.fillStyle = 'rgba(0,0,0,.55)';
    ctx.fill();
    ctx.beginPath();
    ctx.arc(cx, cy, rad, 0, Math.PI * 2);
    ctx.fillStyle = pos ? color : RED;
    ctx.fill();
    ctx.lineWidth = 1.5;
    ctx.strokeStyle = 'rgba(255,255,255,.92)';
    ctx.stroke();
    const arm = rad * 0.48;
    ctx.beginPath();
    ctx.moveTo(cx - arm, cy); ctx.lineTo(cx + arm, cy);
    if (pos) { ctx.moveTo(cx, cy - arm); ctx.lineTo(cx, cy + arm); }
    ctx.lineWidth = Math.max(1.8, rad * 0.24);
    ctx.lineCap = 'round';
    ctx.strokeStyle = pos ? 'rgba(10,12,16,.9)' : '#ffffff';
    ctx.stroke();
    ctx.restore();
  }
  function drawBoxMark(ctx, box, w, h, color, name) {
    const x = box[0] * w, y = box[1] * h, bw = (box[2] - box[0]) * w, bh = (box[3] - box[1]) * h;
    ctx.save();
    ctx.fillStyle = 'rgba(0,0,0,.10)';
    ctx.fillRect(x, y, bw, bh);
    ctx.lineWidth = 2;
    ctx.strokeStyle = 'rgba(0,0,0,.65)';
    ctx.setLineDash([]);
    ctx.strokeRect(x - 1, y - 1, bw + 2, bh + 2);
    ctx.strokeStyle = color;
    ctx.setLineDash([7, 5]);
    ctx.strokeRect(x, y, bw, bh);
    ctx.setLineDash([]);
    ctx.fillStyle = color;
    [[x, y], [x + bw, y], [x, y + bh], [x + bw, y + bh]].forEach(function (c) {
      ctx.beginPath(); ctx.arc(c[0], c[1], 3.2, 0, Math.PI * 2); ctx.fill();
    });
    if (name) {
      const fs = Math.round(clamp(w * 0.013, 9, 12));
      ctx.font = '600 ' + fs + 'px system-ui, sans-serif';
      const tw = ctx.measureText(name).width;
      const ty = Math.max(0, y - fs - 6);
      ctx.fillStyle = color;
      ctx.fillRect(x, ty, tw + 10, fs + 5);
      ctx.fillStyle = '#101216';
      ctx.textBaseline = 'middle';
      ctx.fillText(name, x + 5, ty + (fs + 5) / 2 + 0.5);
    }
    ctx.restore();
  }
  function drawOverlay() {
    const cv = $('rtCanvas');
    if (!cv) return;
    const rect = cv.getBoundingClientRect();
    if (!rect.width || !rect.height) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    const W = Math.round(rect.width * dpr), H = Math.round(rect.height * dpr);
    if (cv.width !== W || cv.height !== H) { cv.width = W; cv.height = H; }
    const ctx = cv.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, rect.width, rect.height);
    if (R.st.mode !== 'prompts' || !R.probe) return;
    const w = rect.width, h = rect.height;
    const activeId = Number(R.st.obj) || 0;
    const multi = objList().length > 1;
    const gs = frameGroups().slice().sort(function (a, b) {
      const aa = (Number(a.obj) || 0) === activeId ? 1 : 0;
      const bb = (Number(b.obj) || 0) === activeId ? 1 : 0;
      return aa - bb;
    });
    gs.forEach(function (g) {
      const oid = Number(g.obj) || 0;
      const active = oid === activeId;
      const col = objColor(oid);
      if (g.box) drawBoxMark(ctx, g.box, w, h, col, multi ? (objInfo(oid).name || ('Subject ' + (oid + 1))) : '');
      (g.strokes || []).forEach(function (s) {
        drawStrokePath(ctx, s.points || [], w, h, s.label ? col : RED, active ? 0.55 : 0.3, s.size || BRUSH_DEFAULT);
      });
      (g.points || []).forEach(function (p) { drawPointMark(ctx, p, w, h, col); });
    });
    if (R.drag && R.drag.kind === 'box') {
      drawBoxMark(ctx, normBox(R.drag), w, h, objColor(activeId), '');
    }
    if (R.drag && R.drag.kind === 'brush') {
      drawStrokePath(ctx, R.drag.points, w, h, R.drag.label ? objColor(activeId) : RED, 0.6, R.st.brush || BRUSH_DEFAULT);
    }
  }

  function canvasPos(ev, cv) {
    const rect = cv.getBoundingClientRect();
    return {
      x: clamp((ev.clientX - rect.left) / Math.max(1, rect.width), 0, 1),
      y: clamp((ev.clientY - rect.top) / Math.max(1, rect.height), 0, 1),
      px: ev.clientX - rect.left, py: ev.clientY - rect.top,
      w: rect.width, h: rect.height
    };
  }
  function onCanvasDown(ev) {
    if (!R.probe || R.st.mode !== 'prompts') return;
    const cv = ev.currentTarget;
    const p = canvasPos(ev, cv);
    if (ev.button === 2) { ev.preventDefault(); removePoint(nearestPoint(p, p.px, p.py)); return; }
    if (ev.button !== 0) return;
    ev.preventDefault();
    try { cv.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    if (R.st.tool === 'box') {
      R.drag = { kind: 'box', x0: p.x, y0: p.y, x1: p.x, y1: p.y };
      drawOverlay();
      return;
    }
    if (R.st.tool === 'brush' || R.st.tool === 'erase') {
      R.drag = { kind: 'brush', label: R.st.tool === 'brush' ? 1 : 0, points: [[r5(p.x), r5(p.y)]] };
      drawOverlay();
      return;
    }
    const hit = nearestPoint(p, p.px, p.py);
    if (hit) { removePoint(hit); return; }
    addPoint(p.x, p.y, R.st.tool === 'neg' ? 0 : 1);
  }
  function onCanvasMove(ev) {
    if (!R.drag) return;
    const p = canvasPos(ev, ev.currentTarget);
    if (R.drag.kind === 'brush') {
      const pts = R.drag.points;
      const last = pts[pts.length - 1];
      if (!last || Math.hypot(p.x - last[0], p.y - last[1]) > 0.003) pts.push([r5(p.x), r5(p.y)]);
    } else {
      R.drag.x1 = p.x; R.drag.y1 = p.y;
    }
    drawOverlay();
  }
  function onCanvasUp(ev) {
    if (!R.drag) return;
    const cv = ev.currentTarget;
    try { cv.releasePointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
    const drag = R.drag;
    R.drag = null;
    if (drag.kind === 'brush') {
      addStroke(drag.label, drag.points);
      return;
    }
    const box = normBox(drag);
    if (box[2] - box[0] > 0.006 && box[3] - box[1] > 0.006) setBox(box.map(r5));
    else { drawOverlay(); setStatus('info', 'Box too small — drag a rectangle around the subject.'); }
  }

  /* ======================================================================
     Job: track / stop / hooks
     ====================================================================== */
  async function track() {
    if (R.jobStatus === 'running') return;
    if (!R.probe) { setStatus('warn', 'Load a source clip first.'); return; }
    const payload = promptsPayload();
    if (!payload.groups.length) {
      if (R.st.tool === 'brush' || R.st.tool === 'erase') setStatus('warn', 'Paint a stroke on the frame first — or click the subject / drag a box around it.');
      else setStatus('warn', 'Click the subject on a frame first (or drag a box around it).');
      return;
    }
    if (!R.meta || !R.meta.ready) {
      const miss = (R.meta && R.meta.missing) || [];
      setStatus('warn', 'Engine not ready' + (miss.length ? ' — missing ' + miss.join(', ') : '') + '. See the GPU & models card.');
      return;
    }
    const body = {
      video: String(R.st.video || '').trim(),
      prompts: payload,
      model: curModelId(),
      name: String(R.st.name || '').trim(),
      start: rangeStart(),
      end: Number(R.st.end) > 0 ? rangeEnd() : 0,
      refine: !!R.st.refine,
      alpha_mov: !!R.st.alpha_mov,
      matte: !!R.st.matte,
      preview: !!R.st.preview,
      png_seq: !!R.st.png_seq,
      preview_bg: R.st.preview_bg || '',
      crf: Number(R.st.crf) || 18
    };
    const m = modelInfo(body.model);
    const label = 'Rotoscope · ' + (body.name || 'clip') + ' · ' + m.label;
    try {
      const res = await RK.postJSON('/api/roto/run', body);
      const job = res.job || {};
      const e = RK.ensureEntry(job, PAGE);
      e.args = res.args || []; e.outputs = null; e.lines = []; e.next = 0; e.page = PAGE; e.cancelling = false;
      RK.state.pageJob[PAGE] = job.id;
      R.jobId = job.id; R.jobStatus = 'running';
      paintJob(); paintButtons();
      if (RK.ensurePolling) RK.ensurePolling();
      setStatus('info', 'Tracking with ' + m.label + ' — SAM 2.1 is following the subject…');
      if (RK.toast) RK.toast('info', 'Tracking started', label);
    } catch (err) {
      setStatus('err', err.message || String(err));
      if (RK.toast) RK.toast('err', 'Could not start tracking', err.message || String(err));
    }
  }
  async function stopTrack() {
    const id = R.jobId;
    const e = id && RK.state.jobEntries[id];
    if (!e || e.status !== 'running') return;
    e.cancelling = true;
    paintJob();
    try { await RK.postJSON('/api/cancel', { id: id }); if (RK.ensurePolling) RK.ensurePolling(); }
    catch (err) { e.cancelling = false; setStatus('err', err.message || String(err)); }
  }

  function applyArgs(args) {
    if (!Array.isArray(args)) return false;
    const a = {}; let prompts = null;
    for (let i = 0; i < args.length; i++) {
      const k = args[i];
      if (k === '--video') a.video = args[++i];
      else if (k === '--prompts') { try { prompts = JSON.parse(args[++i]); } catch (e) { prompts = null; } }
      else if (k === '--model') a.model = args[++i];
      else if (k === '--name') a.name = args[++i];
      else if (k === '--start') a.start = parseFloat(args[++i]) || 0;
      else if (k === '--end') a.end = parseFloat(args[++i]) || 0;
      else if (k === '--refine') a.refine = true;
      else if (k === '--no-refine') a.refine = false;
      else if (k === '--no-alpha-mov') a.alpha_mov = false;
      else if (k === '--no-matte') a.matte = false;
      else if (k === '--no-preview') a.preview = false;
      else if (k === '--png-seq') a.png_seq = true;
      else if (k === '--preview-bg') a.preview_bg = args[++i];
      else if (k === '--crf') a.crf = parseInt(args[++i], 10) || 18;
    }
    if (!a.video) return false;
    const st = R.st;
    st.video = a.video;
    st.name = a.name || '';
    st.start = a.start || 0;
    st.end = a.end || 0;
    if (a.model) st.model = a.model;
    ['refine', 'alpha_mov', 'matte', 'preview', 'png_seq'].forEach(function (k) { if (typeof a[k] === 'boolean') st[k] = a[k]; });
    if (a.preview_bg) st.preview_bg = a.preview_bg;
    if (a.crf) st.crf = a.crf;
    st.groups = [];
    st.frame = 0;
    R.pendingPrompts = prompts || null;
    saveState();
    if (RK.state.view === PAGE) {
      R.probe = null;
      const pf = R.pendingPrompts;
      R.pendingPrompts = null;
      loadSource({ promptsFromFrames: pf || undefined });
    }
    return true;
  }

  RK.rotoOnJobTick = function (e) {
    if (!e || e.tool !== 'roto') return;
    if (R.jobId !== e.id) R.jobId = e.id;
    R.jobStatus = e.status;
    if (RK.state.view === PAGE) { paintJob(); paintButtons(); }
  };
  RK.rotoOnJobLoaded = function (e) {
    if (!e || e.tool !== 'roto') return;
    if (!applyArgs(e.args)) return;
    R.jobId = e.id; R.jobStatus = e.status;
    if (RK.state.view === PAGE) paintJob();
    if (e.status === 'done') {
      loadMeta(true).then(function () {
        if (R.meta && R.meta.latest) {
          R.st.project = R.meta.latest;
          R.st.projectId = R.meta.latest.id;
          R.st.resultTab = 'preview';
          R.st.mode = 'result';
          saveState();
        }
        if (RK.state.view === PAGE) paintAll();
      }).catch(function () { /* ignore */ });
    }
  };
  RK.rotoOnJobFinished = function (e) {
    if (!e || e.tool !== 'roto') return;
    R.jobId = e.id; R.jobStatus = e.status;
    if (e.status === 'done') {
      setStatus('ok', 'Tracking finished — the rendered preview is ready.');
      loadMeta(true).then(function () {
        if (R.meta && R.meta.latest) {
          R.st.project = R.meta.latest;
          R.st.projectId = R.meta.latest.id;
          R.st.resultTab = 'preview';
          R.st.mode = 'result';
          saveState();
        }
        if (RK.state.view === PAGE) paintAll();
      }).catch(function () { if (RK.state.view === PAGE) paintAll(); });
      if (RK.toast) RK.toast('ok', 'Rotoscope ready', 'Cutout + matte saved — run kit_14 Rotoscope in Resolve.');
    } else if (e.status === 'failed') {
      setStatus('err', 'Tracking failed — check the console output below.');
    } else if (e.status === 'cancelled') {
      setStatus('warn', 'Tracking cancelled.');
    }
    if (RK.state.view === PAGE) { paintJob(); paintButtons(); }
  };

  /* ======================================================================
     Result project actions
     ====================================================================== */
  async function openProject(id) {
    if (!id) return;
    try {
      const p = await RK.getJSON('/api/roto/project?id=' + encodeURIComponent(id));
      const st = R.st;
      st.project = p; st.projectId = p.id; st.resultTab = 'preview'; st.mode = 'result';
      if (R.meta && R.meta.latest && R.meta.latest.id === p.id) R.meta.latest = p;
      const src = (p.source && p.source.path) || '';
      const rng = p.range || {};
      if (src) st.video = src;
      st.start = Number(rng.start) || 0;
      st.end = Number(rng.end) || 0;
      st.name = p.name || st.name;
      if (p.model) st.model = p.model;
      st.frame = 0;
      saveState();
      const same = !!src && !!R.probe && String(R.probe.path).toLowerCase() === String(src).toLowerCase();
      if (same) {
        applyProbe(R.probe, { keepName: true, promptsFromFrames: p.prompts, mode: 'result' });
        paintAll();
        showFrame(true);
        setStatus('ok', 'Loaded project "' + (p.name || p.id) + '" — prompts restored.');
        return;
      }
      if (src) {
        await loadSource({ keepMode: true, keepName: true, promptsFromFrames: p.prompts, mode: 'result' });
        setStatus('ok', 'Loaded project "' + (p.name || p.id) + '" — prompts restored.');
        return;
      }
      saveState();
      paintAll();
      setStatus('ok', 'Loaded project "' + (p.name || p.id) + '".');
    } catch (err) { setStatus('err', 'Could not load project: ' + (err.message || err)); }
  }

  async function deleteProject(id) {
    const proj = (R.meta && (R.meta.projects || []).filter(function (x) { return x.id === id; })[0]) || (R.st.project && R.st.project.id === id ? R.st.project : null);
    const name = (proj && proj.name) || id;
    if (!window.confirm('Delete Rotoscope project "' + name + '"?\n\nThis removes its frames, masks and rendered outputs from the Rotoscope folder.')) return;
    try {
      await RK.postJSON('/api/roto/delete', { id: id });
      await loadMeta(true);
      if (R.st.projectId === id) {
        R.st.project = (R.meta && R.meta.latest) || null;
        R.st.projectId = R.st.project ? R.st.project.id : '';
        if (!R.st.project) R.st.mode = 'prompts';
      }
      saveState();
      paintAll();
      setStatus('ok', 'Project "' + name + '" deleted.');
      if (RK.toast) RK.toast('ok', 'Project deleted', name);
    } catch (err) {
      setStatus('err', err.message || String(err));
      if (RK.toast) RK.toast('err', 'Could not delete project', err.message || String(err));
    }
  }

  function copyText(text, title) {
    if (!text) return;
    RK.copyText(String(text)).then(function () {
      if (RK.toast) RK.toast('ok', 'Copied', title || 'Copied to clipboard.');
    }).catch(function (err) { setStatus('err', err.message || String(err)); });
  }
  async function openTarget(target, id) {
    try {
      const res = await RK.postJSON('/api/roto/open', { target: target, id: id || '' });
      if (RK.toast && res && res.path) RK.toast('ok', 'Opened folder', res.path);
    } catch (err) {
      if (RK.toast) RK.toast('err', 'Could not open folder', err.message || String(err));
    }
  }

  /* ======================================================================
     Painting
     ====================================================================== */
  function gpuShort(name) {
    return String(name || '').replace(/^NVIDIA\s+/i, '').replace(/^GeForce\s+/i, '').trim();
  }

  function paintHeader() {
    const meta = R.meta || {};
    const gpu = meta.gpu || {};
    const ready = !!meta.ready;
    setText('rtStatGpu', gpu.name ? (gpuShort(gpu.name) + (gpu.vram_free_mb ? ' · ' + (gpu.vram_free_mb / 1024).toFixed(1) + ' GB free' : '')) : 'No NVIDIA GPU');
    const eng = $('rtStatEngine');
    if (eng) { eng.textContent = ready ? 'Ready' : 'Setup needed'; eng.classList.toggle('is-warn', !ready); }
    setText('rtStatModel', modelInfo(curModelId()).label.replace('SAM 2.1 ', ''));
    const proj = R.st.project;
    const s = promptStats();
    setText('rtStatOut', proj ? ((proj.range && proj.range.frame_count) || 0) + ' frames' : (R.probe ? frameCount() + ' frames' : '—'));
    setText('rtStatPrompts', s.groups ? (s.frames + (s.frames === 1 ? ' frame' : ' frames') + ' · ' + promptStatsText(s)) : 'none');
  }

  function paintSource() {
    const st = R.st;
    const active = document.activeElement;
    const v = $('rtVideoPath');
    if (v && active !== v) {
      const shown = RK.shortPath(st.video);
      if (v.value !== shown) v.value = shown;
    }
    const nm = $('rtName');
    if (nm && active !== nm && nm.value !== st.name) nm.value = st.name;
    const sIn = $('rtStart');
    if (sIn && active !== sIn) sIn.value = Number(st.start) > 0 ? String(Number(st.start)) : '';
    const eIn = $('rtEnd');
    if (eIn && active !== eIn) eIn.value = Number(st.end) > 0 ? String(Number(st.end)) : '';
    if (sIn) { sIn.max = srcDur() ? String(srcDur()) : ''; }
    if (eIn) { eIn.max = srcDur() ? String(srcDur()) : ''; eIn.placeholder = srcDur() ? ('End · ' + fmtSec(srcDur())) : 'End (full clip)'; }
    const p = R.probe;
    setText('rtClipMeta', p ? (p.width + '×' + p.height + ' · ' + fmtFps(p.fps) + ' fps · ' + fmtSec(p.duration)) : '—');
    const hint = $('rtRangeHint');
    if (hint) {
      if (p) {
        const a = rangeStart(), b = rangeEnd();
        hint.innerHTML = 'Tracking <strong>' + frameCount() + ' frames</strong> (' + fmtSec(a) + ' → ' + fmtSec(b) + ' of ' + fmtSec(p.duration) + ')' +
          ((b - a) * fps() > 900 ? ' · <em>long ranges take longer and use more disk</em>' : '');
      } else {
        hint.textContent = 'Load a clip to set the tracked range. Leave End empty to track to the end of the clip.';
      }
    }
    const endHint = $('rtEndHint');
    if (endHint) endHint.textContent = p ? ('full clip = ' + fmtSec(srcDur())) : '';
  }

  function paintModels() {
    const box = $('rtModels');
    if (!box) return;
    const list = models();
    if (!list.length) { box.innerHTML = '<div class="rt-empty-line">Loading models…</div>'; return; }
    const cur = curModelId();
    let html = '';
    list.forEach(function (m) {
      const on = m.id === cur;
      html += '<button type="button" class="rt-model' + (on ? ' is-active' : '') + (m.downloaded ? '' : ' is-missing') + '" data-action="rt-model" data-model="' + RK.attr(m.id) + '" aria-pressed="' + (on ? 'true' : 'false') + '" title="' + RK.attr(m.note || m.label) + '">' +
        '<span class="rt-model-radio" aria-hidden="true"></span>' +
        '<span class="rt-model-copy"><span class="rt-model-name">' + RK.esc(m.label) + '<em>' + RK.esc(m.name) + '</em></span>' +
        '<span class="rt-model-note">' + RK.esc(m.note || '') + '</span></span>' +
        '<span class="rt-model-side"><span class="rt-model-vram">' + RK.esc(m.vram || '') + '</span>' +
        '<span class="rt-model-state' + (m.downloaded ? ' is-ok' : '') + '">' + (m.downloaded ? (m.size_mb + ' MB') : 'Not downloaded') + '</span></span>' +
      '</button>';
    });
    box.innerHTML = html;
    setText('rtModelCount', list.filter(function (m) { return m.downloaded; }).length + ' / ' + list.length + ' ready');
  }

  function paintOptions() {
    const st = R.st;
    ['refine', 'alpha_mov', 'matte', 'preview', 'png_seq'].forEach(function (k) {
      const el = document.querySelector('[data-rt-check="' + k + '"]');
      if (el) el.checked = !!st[k];
    });
    const bg = $('rtBg');
    if (bg && document.activeElement !== bg && bg.value !== st.preview_bg) bg.value = st.preview_bg;
    const sw = $('rtBgSwatch');
    if (sw) sw.style.background = /^#?[0-9a-fA-F]{6}$/.test(st.preview_bg || '') ? ('#' + st.preview_bg.replace('#', '')) : DEFAULT_BG;
    const crf = $('rtCrf');
    if (crf && document.activeElement !== crf) crf.value = String(Number(st.crf) || 18);
  }

  function paintButtons() {
    const btn = $('rtTrackBtn');
    const stop = $('rtStopBtn');
    const running = R.jobStatus === 'running';
    if (btn) {
      btn.disabled = running || !R.probe || !R.meta || !R.meta.ready;
      btn.innerHTML = running ? icon('refresh', 16) + '<span>Tracking…</span>' : icon('play', 16) + '<span>Track subject</span>';
      if (running) { const ic = btn.querySelector('svg'); if (ic) ic.classList.add('spin'); }
      btn.title = !R.meta || !R.meta.ready ? 'Engine not installed yet' : (!R.probe ? 'Load a clip first' : '');
    }
    if (stop) stop.hidden = !running;
    document.querySelectorAll('[data-action="rt-browse"], [data-action="rt-sample"], [data-action="rt-load"], [data-action="rt-model"]').forEach(function (b) {
      b.disabled = running;
    });
    const undo = document.querySelector('[data-action="rt-undo"]');
    if (undo) undo.disabled = !R.history.length;
    const clear = document.querySelector('[data-action="rt-clear"]');
    if (clear) clear.disabled = !R.st.groups.length;
  }

  function paintMode() {
    const st = R.st;
    const hasProject = !!st.project;
    if (st.mode === 'result' && !hasProject) st.mode = 'prompts';
    document.querySelectorAll('#rtModeSeg .seg-btn').forEach(function (b) {
      const mode = b.dataset.mode;
      const on = mode === st.mode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      if (mode === 'result') b.disabled = !hasProject;
    });
    const pp = $('rtPromptPane'), rp = $('rtResultPane');
    if (pp) pp.hidden = st.mode !== 'prompts';
    if (rp) rp.hidden = st.mode !== 'result';
    setText('rtMonitorTitle', st.mode === 'result' ? 'Result preview' : 'Frame picker');
    const tag = $('rtMonitorTag');
    if (tag) {
      if (st.mode === 'result' && st.project) {
        tag.hidden = false;
        tag.textContent = modelInfo(st.project.model).label.replace('SAM 2.1 ', '') + ' · ' + (((st.project.range || {}).frame_count) || 0) + ' frames';
      } else {
        tag.hidden = !R.probe;
        tag.textContent = R.probe ? ('frame ' + (curFrame() + 1) + ' / ' + frameCount()) : '';
      }
    }
  }

  function fitStage() {
    const stage = $('rtStage'), monitor = $('rtMonitor'), empty = $('rtPromptEmpty');
    if (!stage) return;
    if (!R.probe) {
      stage.classList.add('is-empty');
      stage.style.width = ''; stage.style.height = '';
      if (empty) empty.hidden = false;
      return;
    }
    stage.classList.remove('is-empty');
    if (empty) empty.hidden = true;
    const ratio = (Number(R.probe.width) || 16) / (Number(R.probe.height) || 9);
    const availW = Math.max(160, (monitor ? monitor.clientWidth : stage.parentElement.clientWidth) - 24);
    const maxH = Math.max(180, Math.round((window.innerHeight || 900) * 0.56));
    const w = Math.max(120, Math.round(Math.min(availW, maxH * ratio)));
    const h = Math.max(80, Math.round(w / ratio));
    stage.style.width = w + 'px';
    stage.style.height = h + 'px';
  }

  function paintFrameUI() {
    const st = R.st;
    const f = curFrame(), n = frameCount();
    fitStage();
    const scrub = $('rtScrub');
    if (scrub) {
      scrub.max = String(Math.max(0, n - 1));
      scrub.value = String(f);
      scrub.disabled = !R.probe || n <= 1;
    }
    setText('rtFrameLabel', R.probe ? (String(f + 1).padStart(String(n).length, '0') + ' / ' + n + ' · ' + fmtSec(tOfFrame(f))) : '—');
    const prev = document.querySelector('[data-action="rt-prev"]'), next = document.querySelector('[data-action="rt-next"]');
    if (prev) prev.disabled = !R.probe || f <= 0;
    if (next) next.disabled = !R.probe || f >= n - 1;
    document.querySelectorAll('#rtToolSeg .seg-btn').forEach(function (b) {
      const on = b.dataset.tool === st.tool;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.disabled = !R.probe;
    });
    const cv = $('rtCanvas');
    if (cv) cv.style.cursor = (st.tool === 'brush' || st.tool === 'erase') ? 'crosshair' : '';
    const bs = $('rtBrushSize');
    if (bs && document.activeElement !== bs) bs.value = String(Math.round((Number(st.brush) || BRUSH_DEFAULT) * 1000) / 10);
    setText('rtBrushSizeVal', Math.round((Number(st.brush) || BRUSH_DEFAULT) * 100) + '%');
    const bw = $('rtBrushWrap');
    if (bw) bw.classList.toggle('is-dim', st.tool !== 'brush' && st.tool !== 'erase');
    const obj = activeObj();
    const oname = obj.name || 'the subject';
    const hint = $('rtToolHint');
    if (hint) {
      if (!R.probe) hint.textContent = 'Load a clip to start picking frames.';
      else if (st.tool === 'box') hint.textContent = 'Drag a rectangle around ' + oname + ' on this frame.';
      else if (st.tool === 'neg') hint.textContent = 'Click things to EXCLUDE from ' + oname + '’s mask (background, hands, props).';
      else if (st.tool === 'brush') hint.textContent = 'Paint over parts to ADD to ' + oname + ' — brush strokes refine the mask on this frame. Use [ and ] to resize the brush.';
      else if (st.tool === 'erase') hint.textContent = 'Paint over parts to ERASE from ' + oname + ' — brush strokes cut the mask on this frame. Use [ and ] to resize the brush.';
      else hint.textContent = 'Click ' + oname + ' to ADD it to the mask. Right-click a point to remove it. Brush (4) and Erase (5) refine edges.';
    }
    const stat = $('rtFramePrompts');
    if (stat) {
      const gs = frameGroups();
      if (gs.length) {
        let pos = 0, neg = 0, box = 0, strokes = 0;
        const names = {};
        gs.forEach(function (g) {
          const oid = Number(g.obj) || 0;
          let any = false;
          (g.points || []).forEach(function (x) { if (x.label) pos++; else neg++; any = true; });
          if (g.box) { box++; any = true; }
          (g.strokes || []).forEach(function () { strokes++; any = true; });
          if (any) names[oid] = true;
        });
        const parts = [];
        if (pos) parts.push(pos + ' subject');
        if (neg) parts.push(neg + ' exclude');
        if (box) parts.push('box');
        if (strokes) parts.push(strokes + ' stroke' + (strokes === 1 ? '' : 's'));
        if (Object.keys(names).length > 1) parts.push(Object.keys(names).length + ' objects');
        stat.textContent = 'Frame: ' + parts.join(' · ');
      } else stat.textContent = R.probe ? 'No prompts on this frame yet.' : '';
    }
  }

  function paintObjects() {
    const box = $('rtObjects');
    if (!box) return;
    const list = objList();
    const cur = activeObj();
    const counts = {};
    activeGroups().forEach(function (g) {
      const oid = Number(g.obj) || 0;
      if (hasGroupContent(g)) counts[oid] = (counts[oid] || 0) + 1;
    });
    let html = '';
    list.forEach(function (o) {
      const id = Number(o.id) || 0;
      const on = id === Number(cur.id);
      const nm = o.name || ('Subject ' + (id + 1));
      html += '<div class="rt-obj-chip' + (on ? ' is-active' : '') + '" style="--obj:' + RK.attr(objColor(id)) + '">' +
        '<button type="button" class="rt-obj-main" data-action="rt-obj" data-id="' + id + '" title="Edit ' + RK.attr(nm) + ' — double-click to rename" aria-pressed="' + (on ? 'true' : 'false') + '">' +
          '<i class="rt-obj-dot"></i><span class="rt-obj-name">' + RK.esc(nm) + '</span>' +
          (counts[id] ? '<em>' + counts[id] + '</em>' : '') +
        '</button>' +
        (list.length > 1 ? '<button type="button" class="rt-obj-x" data-action="rt-obj-del" data-id="' + id + '" title="Remove ' + RK.attr(nm) + ' and its prompts" aria-label="Remove ' + RK.attr(nm) + '">' + icon('close', 10) + '</button>' : '') +
      '</div>';
    });
    if (list.length < MAX_OBJECTS) {
      html += '<button type="button" class="rt-obj-add" data-action="rt-obj-add" title="Track another subject or object">' + icon('plus', 11) + 'Object</button>';
    }
    box.innerHTML = html;
  }

  function paintPrompts() {
    const box = $('rtPrompts');
    if (!box) return;
    paintObjects();
    const list = activeGroups().slice().sort(function (a, b) { return a.t - b.t || (Number(a.obj) || 0) - (Number(b.obj) || 0); });
    const s = promptStats();
    setText('rtPromptCount', String(s.frames));
    if (!list.length) {
      box.innerHTML = '<div class="rt-prompts-empty">' + icon('target', 18) + '<span>No prompts yet.<br>Click the subject on the frame in the middle — or add another Object to track more than one.</span></div>';
    } else {
      let html = '';
      list.forEach(function (g) {
        const f = frameOfT(g.t);
        const oid = Number(g.obj) || 0;
        const o = objInfo(oid);
        const p = g.points.filter(function (x) { return x.label; }).length, ng = g.points.length - p;
        const strokes = (g.strokes || []).length;
        const bits = [];
        if (p) bits.push(p + ' subject');
        if (ng) bits.push(ng + ' exclude');
        if (g.box) bits.push('box');
        if (strokes) bits.push(strokes + ' stroke' + (strokes === 1 ? '' : 's'));
        const cur = f === curFrame();
        const activeG = oid === (Number(R.st.obj) || 0);
        html += '<div class="rt-prompt-row' + (cur ? ' is-cur' : '') + (activeG ? '' : ' is-other') + '">' +
          '<button type="button" class="rt-prompt-main" data-action="rt-goto-frame" data-frame="' + f + '" data-obj="' + oid + '" title="Jump to frame ' + (f + 1) + ' and edit ' + RK.attr(o.name || '') + '">' +
            '<span class="rt-prompt-idx">' + String(f + 1).padStart(3, '0') + '</span>' +
            '<span class="rt-prompt-copy"><strong>' + bits.join(' · ') + '</strong>' +
              '<em><i class="rt-obj-dot" style="--obj:' + RK.attr(objColor(oid)) + '"></i>' + RK.esc(o.name || ('Subject ' + (oid + 1))) + ' · frame ' + (f + 1) + ' · ' + fmtSec(g.t) + '</em></span>' +
          '</button>' +
          '<button type="button" class="mini-open" data-action="rt-del-group" data-t="' + RK.attr(g.t) + '" data-obj="' + oid + '" title="Remove these prompts" aria-label="Remove these prompts">' + icon('trash', 13) + '</button>' +
        '</div>';
      });
      box.innerHTML = html;
    }
    const undo = document.querySelector('[data-action="rt-undo"]');
    if (undo) undo.disabled = !R.history.length;
    const clear = document.querySelector('[data-action="rt-clear"]');
    if (clear) clear.disabled = !R.st.groups.length;
  }

  function paintProjects() {
    const box = $('rtProjects');
    if (!box) return;
    const list = (R.meta && R.meta.projects) || [];
    if (!list.length) {
      box.innerHTML = '<div class="rt-empty-line">No projects yet — tracked clips are saved under <code>Rotoscope\\projects</code>.</div>';
      return;
    }
    let html = '';
    list.slice(0, 12).forEach(function (p) {
      const on = p.id === R.st.projectId;
      const tags = [];
      if (p.has_alpha_mov) tags.push('alpha');
      if (p.has_matte) tags.push('matte');
      if (p.has_preview) tags.push('preview');
      if (p.status === 'cancelled') tags.push('cancelled');
      else if (p.status === 'failed') tags.push('failed');
      else if (p.status === 'running') tags.push('running');
      const bits = [modelInfo(p.model).label.replace('SAM 2.1 ', '')];
      if ((p.object_count || 1) > 1) bits.push(p.object_count + ' objects');
      bits.push((p.frame_count || 0) + ' frames');
      bits.push(fmtWhen(p.updated));
      if (p.bytes_human) bits.push(p.bytes_human);
      if (tags.length) bits.push(tags.join('/'));
      html += '<div class="rt-project' + (on ? ' is-active' : '') + '" title="' + RK.attr((p.bytes_human ? p.bytes_human + ' on disk' : '') + ' · ' + (p.prompts || '')) + '">' +
        '<button type="button" class="rt-project-main" data-action="rt-open-project" data-id="' + RK.attr(p.id) + '" title="Open project">' +
          '<strong>' + RK.esc(p.name || p.id) + '</strong>' +
          '<span>' + RK.esc(bits.join(' · ')) + '</span>' +
        '</button>' +
        '<button type="button" class="mini-open" data-action="rt-open" data-target="project" data-id="' + RK.attr(p.id) + '" title="Open project folder" aria-label="Open project folder">' + icon('external', 13) + '</button>' +
        '<button type="button" class="mini-open rt-del" data-action="rt-delete-project" data-id="' + RK.attr(p.id) + '" title="Delete project" aria-label="Delete project">' + icon('trash', 13) + '</button>' +
      '</div>';
    });
    box.innerHTML = html;
  }

  function paintEngine() {
    const box = $('rtEngine');
    if (!box) return;
    const meta = R.meta || {};
    const gpu = meta.gpu || {};
    const tag = $('rtEngineTag');
    if (tag) { tag.textContent = meta.ready ? 'Ready' : 'Setup needed'; tag.className = 'rt-tag' + (meta.ready ? ' is-accent' : ' is-warn'); }
    const used = Number(gpu.vram_used_mb) || 0, total = Number(gpu.vram_total_mb) || 0;
    const pct = total > 0 ? clamp(Math.round(used / total * 100), 0, 100) : 0;
    const busy = (gpu.busy || []).filter(function (b) { return /resolve|davinci/i.test(b.name || ''); });
    let html = '';
    html += '<div class="rt-eng-row"><span class="rt-eng-k">GPU</span><span class="rt-eng-v">' + RK.esc(gpu.name || 'Not detected') + '</span></div>';
    if (total > 0) {
      html += '<div class="rt-vram" title="' + used + ' MB used of ' + total + ' MB"><i style="width:' + pct + '%"></i></div>' +
        '<div class="rt-eng-sub">' + (used / 1024).toFixed(1) + ' GB used · ' + (Number(gpu.vram_free_mb) / 1024).toFixed(1) + ' GB free of ' + (total / 1024).toFixed(1) + ' GB' +
        (busy.length ? ' · Resolve is holding ~' + Math.round(busy.reduce(function (a, b) { return a + (b.mb || 0); }, 0) / 1024 * 10) / 10 + ' GB' : '') + '</div>';
    }
    html += '<div class="rt-eng-row"><span class="rt-eng-k">PyTorch</span><span class="rt-eng-v ' + (meta.torch_installed ? 'is-ok' : 'is-bad') + '">' + (meta.torch_installed ? 'Installed' : 'Missing') + '</span></div>';
    html += '<div class="rt-eng-row"><span class="rt-eng-k">SAM 2.1</span><span class="rt-eng-v ' + (meta.sam2_installed ? 'is-ok' : 'is-bad') + '">' + (meta.sam2_installed ? 'Installed' : 'Missing') + '</span></div>';
    html += '<div class="rt-eng-row"><span class="rt-eng-k">Checkpoints</span><span class="rt-eng-v">' + models().filter(function (m) { return m.downloaded; }).length + ' of ' + models().length + ' in Rotoscope\\models</span></div>';
    if (!meta.ready) {
      html += '<div class="rt-notice">' + icon('alert', 14) + '<div><strong>Engine not ready.</strong> Missing: ' + RK.esc((meta.missing || []).join(', ') || 'unknown') + '. Install once from a terminal:<br><code>pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128</code><br><code>pip install git+https://github.com/facebookresearch/sam2.git</code></div></div>';
    } else if (busy.length && (Number(gpu.vram_free_mb) || 0) < 3000) {
      html += '<div class="rt-notice">' + icon('info', 14) + '<div><strong>Resolve is using VRAM.</strong> Large may run out — if it does, the tool retries with Base+ (then CPU). Close Resolve for the quickest run.</div></div>';
    }
    html += '<div class="rt-eng-row"><span class="rt-eng-k">Projects</span><span class="rt-eng-v">' + RK.esc(meta.projects_human || '0 B') + ' · ' + ((meta.projects || []).length) + ' saved</span></div>';
    html += '<div class="rt-eng-row"><span class="rt-eng-k">Frame cache</span><span class="rt-eng-v">' + RK.esc(meta.cache_human || '0 B') + '</span></div>';
    html += '<div class="rt-eng-row"><span class="rt-eng-k">Folder</span><code class="rt-eng-path" title="' + RK.attr(RK.shortPath(meta.dir || '')) + '">' + RK.esc(RK.shortPath(meta.dir) || '—') + '</code></div>';
    box.innerHTML = html;
  }

  function resultUrlFor(proj, tab) {
    if (!proj) return '';
    const urls = proj.urls || {};
    let u = '';
    if (tab === 'matte') u = urls.matte || '';
    else if (tab === 'source') u = proj.source_url || '';
    else if (/^obj\d+$/.test(tab || '')) u = urls[tab + '_preview'] || urls[tab + '_matte'] || '';
    else u = urls.preview || urls.matte || '';
    if (!u) return '';
    if (tab !== 'source') u += (u.indexOf('?') >= 0 ? '&' : '?') + 'v=' + encodeURIComponent(proj.updated || '1');
    return u;
  }

  function resultTabsHTML(proj) {
    const urls = (proj && proj.urls) || {};
    let html = '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="preview" role="tab">Preview</button>' +
      '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="matte" role="tab">Matte</button>' +
      '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="source" role="tab">Source</button>';
    const objs = (proj && proj.outputs && Array.isArray(proj.outputs.objects)) ? proj.outputs.objects : [];
    if (objs.length > 1) {
      objs.forEach(function (o) {
        const idx = Number(o.index) || 0;
        if (!urls['obj' + idx + '_preview'] && !urls['obj' + idx + '_matte']) return;
        html += '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="obj' + idx + '" role="tab" title="' + RK.attr(o.name || '') + '">' + RK.esc(o.name || ('Subject ' + (idx + 1))) + '</button>';
      });
    }
    return html;
  }

  function paintResultVideo() {
    const v = $('rtResultVideo');
    const empty = $('rtResultEmpty');
    const proj = R.st.project;
    const seg = $('rtTabSeg');
    if (seg) seg.innerHTML = resultTabsHTML(proj);
    const objTabs = {};
    ((proj && proj.outputs && proj.outputs.objects) || []).forEach(function (o) { objTabs['obj' + (Number(o.index) || 0)] = o; });
    if (/^obj\d+$/.test(R.st.resultTab || '') && !objTabs[R.st.resultTab]) R.st.resultTab = 'preview';
    const url = resultUrlFor(proj, R.st.resultTab);
    if (!v) return;
    document.querySelectorAll('#rtTabSeg .seg-btn').forEach(function (b) {
      const on = b.dataset.tab === R.st.resultTab;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      const tab = b.dataset.tab || '';
      const isObj = /^obj\d+$/.test(tab);
      b.disabled = !proj || (tab === 'matte' && !(proj.urls && proj.urls.matte)) || (tab === 'source' && !proj.source_url) ||
        (isObj && !(proj.urls && (proj.urls[tab + '_preview'] || proj.urls[tab + '_matte'])));
    });
    const rbox = document.querySelector('.rt-monitor-result');
    if (rbox && proj && proj.source && proj.source.width && proj.source.height) {
      rbox.style.aspectRatio = proj.source.width + ' / ' + proj.source.height;
    }
    if (!url) {
      if (v.getAttribute('data-src')) { v.removeAttribute('data-src'); v.removeAttribute('src'); try { v.load(); } catch (e) { /* ignore */ } }
      R.resultUrl = '';
      if (empty) {
        empty.hidden = false;
        empty.innerHTML = proj
          ? '<span>' + icon('eye', 26) + '</span><strong>Nothing to show here</strong><em>' + (R.st.resultTab === 'matte' ? 'No luma matte was rendered for this project.' : R.st.resultTab === 'source' ? 'Source preview is unavailable.' : /^obj\d+$/.test(R.st.resultTab || '') ? 'No per-object preview was rendered — enable Preview MP4 and track again.' : 'No preview MP4 was rendered — enable Preview MP4 and track again.') + '</em>'
          : '<span>' + icon('roto', 26) + '</span><strong>No result yet</strong><em>Click the subject on a frame, then press Track subject.</em>';
      }
      return;
    }
    if (empty) empty.hidden = true;
    if (R.resultUrl !== url) {
      R.resultUrl = url;
      v.setAttribute('data-src', url);
      v.src = url;
      try { v.load(); } catch (e) { /* ignore */ }
    }
    const tag = $('rtResultTag');
    if (tag) {
      const t = R.st.resultTab;
      let tagText = t === 'preview' ? 'Rendered preview' : t === 'matte' ? 'Rendered matte' : t === 'source' ? 'Source clip' : 'Object cutout';
      if (/^obj\d+$/.test(t || '')) {
        const oo = objTabs[t];
        if (oo) tagText = 'Rendered · ' + (oo.name || ('Subject ' + ((Number(oo.index) || 0) + 1)));
      }
      tag.textContent = tagText;
      tag.className = 'rt-tag' + (t === 'source' ? '' : ' is-accent');
    }
    const pm = $('rtResultMeta');
    if (pm && proj) {
      const src = proj.source || {};
      pm.textContent = (src.width || '?') + '×' + (src.height || '?') + ' · ' + fmtSec((proj.range || {}).end - (proj.range || {}).start) + ' · ' + fmtFps(src.fps) + ' fps';
    } else if (pm) pm.textContent = '—';
  }

  function projectPromptText(p) {
    const groups = (p && p.prompts && p.prompts.groups) || [];
    let pos = 0, neg = 0, box = 0, strokes = 0;
    const objs = {};
    groups.forEach(function (g) {
      let any = false;
      (g.points || []).forEach(function (pt) {
        const lab = Array.isArray(pt) ? pt[2] : (pt && pt.label != null ? pt.label : 0);
        if (Number(lab)) pos++; else neg++;
        any = true;
      });
      if (g.box) { box++; any = true; }
      (g.strokes || []).forEach(function () { strokes++; any = true; });
      if (any) objs[Number(g.obj) || 0] = true;
    });
    const parts = [];
    if (pos) parts.push(pos + ' subject');
    if (neg) parts.push(neg + ' exclude');
    if (box) parts.push(box + ' box' + (box === 1 ? '' : 'es'));
    if (strokes) parts.push(strokes + ' stroke' + (strokes === 1 ? '' : 's'));
    const nObj = Object.keys(objs).length;
    if (nObj > 1) parts.push(nObj + ' objects');
    return parts.join(' · ');
  }

  function paintResult() {
    const box = $('rtResult');
    if (!box) return;
    const p = R.st.project;
    if (!p) {
      box.innerHTML = '<div class="rt-result-card is-empty">' +
        '<div class="rt-result-head"><span class="rt-tag">Not tracked yet</span></div>' +
        '<div class="rt-hint">Tracked results are saved in <code>Rotoscope\\projects</code> and pointed to by <code>Rotoscope\\latest.json</code> for <code>kit_14</code>.</div>' +
      '</div>';
      return;
    }
    const outs = p.outputs || {};
    const stats = p.stats || {};
    const rng = p.range || {};
    const model = modelInfo(p.model);
    const rows = [];
    function addRowEnt(ent, label) {
      if (!ent || !ent.exists) return;
      rows.push('<div class="rt-out-row">' +
        '<span class="rt-out-kind">' + label + '</span>' +
        '<span class="rt-out-name" title="' + RK.attr(ent.path || '') + '">' + RK.esc(ent.file || '') + '</span>' +
        '<span class="rt-out-size">' + (ent.frames ? (ent.frames + ' PNG') : fmtBytes(ent.bytes)) + '</span>' +
        '<button type="button" class="mini-open" data-action="rt-copy" data-path="' + RK.attr(ent.path || '') + '" title="Copy path" aria-label="Copy path">' + icon('copy', 12) + '</button>' +
      '</div>');
    }
    function addRow(key, label) { addRowEnt(outs[key], label); }
    addRow('alpha_mov', 'Alpha cutout');
    addRow('matte', 'Luma matte');
    addRow('preview', 'Preview');
    addRow('png_seq', 'PNG seq');
    const multiObjs = Array.isArray(outs.objects) ? outs.objects : [];
    if (multiObjs.length > 1) {
      rows.push('<div class="rt-out-group">Per-object files <span>' + multiObjs.length + ' objects</span></div>');
      multiObjs.forEach(function (o) {
        const nm = RK.esc(String(o.name || ('Subject ' + ((Number(o.index) || 0) + 1))));
        addRowEnt(o.alpha_mov, 'Alpha · ' + nm);
        addRowEnt(o.matte, 'Matte · ' + nm);
        addRowEnt(o.preview, 'Preview · ' + nm);
      });
    }
    let meta = [];
    meta.push(model.label.replace('SAM 2.1 ', ''));
    if (multiObjs.length > 1) meta.push(multiObjs.length + ' objects');
    if (rng.frame_count) meta.push(rng.frame_count + ' frames');
    if (stats.seconds) meta.push(fmtSec(stats.seconds));
    if (stats.coverage_avg != null) meta.push(Math.round(stats.coverage_avg * 100) + '% cover');
    if (stats.device) meta.push(String(stats.device).toUpperCase());
    const when = fmtWhen(p.updated || p.created);
    box.innerHTML = '<div class="rt-result-card is-done">' +
      '<div class="rt-result-head"><span class="rt-tag is-accent">Rendered files</span><span class="rt-result-meta">' + RK.esc(meta.join(' · ')) + '</span></div>' +
      '<code class="rt-result-path" title="' + RK.attr((p.files || {}).project || '') + '">Rotoscope\\projects\\' + RK.esc(p.id || '') + '</code>' +
      '<div class="rt-outputs">' + (rows.join('') || '<div class="rt-empty-line">No output files found — track again.</div>') + '</div>' +
      '<div class="rt-result-foot"><span>' + RK.esc(projectPromptText(p) || 'no prompts') + (when ? ' · ' + RK.esc(when) : '') + '</span></div>' +
      '<div class="rt-result-actions">' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-open" data-target="project" data-id="' + RK.attr(p.id || '') + '">' + icon('folder', 13) + 'Open project folder</button>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-open" data-target="projects">' + icon('folder', 13) + 'All projects</button>' +
      '</div>' +
    '</div>';
  }

  function paintJob() {
    const e = R.jobId && RK.state.jobEntries[R.jobId];
    const pill = $('rtJobPill');
    const text = $('rtJobPillText');
    const log = $('rtLog');
    const status = (e && e.status) || R.jobStatus || 'idle';
    if (pill) {
      pill.className = 'job-pill' + (status === 'running' ? ' is-running' : status === 'done' ? ' is-done' : status === 'failed' ? ' is-failed' : status === 'cancelled' ? ' is-cancelled' : '');
    }
    if (text) text.textContent = status === 'running' ? (e && e.cancelling ? 'Stopping…' : 'Tracking') : status === 'done' ? 'Done' : status === 'failed' ? 'Failed' : status === 'cancelled' ? 'Cancelled' : 'Idle';
    if (log) {
      const lines = (e && e.lines) || [];
      if (!lines.length) {
        log.innerHTML = '<span class="rt-log-empty">Press “Track subject” — SAM 2.1 progress streams here.</span>';
      } else {
        log.innerHTML = lines.map(function (ln) {
          const cls = /fail|error|traceback/i.test(ln) ? ' is-err' : /^\[kit\]/.test(ln) ? ' is-kit' : '';
          return '<span class="rt-log-ln' + cls + '">' + RK.esc(ln) + '</span>';
        }).join('');
        log.scrollTop = log.scrollHeight;
      }
    }
  }

  function paintAll() {
    paintHeader();
    paintSource();
    paintModels();
    paintOptions();
    paintButtons();
    paintStatus();
    paintMode();
    paintFrameUI();
    paintPrompts();
    paintProjects();
    paintEngine();
    paintResult();
    paintResultVideo();
    paintJob();
    drawOverlay();
    showFrame(true);
  }

  /* ======================================================================
     Page skeleton
     ====================================================================== */
  RK.renderRotoscope = function () {
    const st = R.st;
    const crfOpts = [[23, 'Draft · CRF 23'], [18, 'Good · CRF 18'], [14, 'High · CRF 14']].map(function (o) {
      return '<option value="' + o[0] + '"' + (Number(st.crf) === o[0] ? ' selected' : '') + '>' + o[1] + '</option>';
    }).join('');
    function check(key, title, sub) {
      return '<label class="rt-check"><input type="checkbox" data-rt-check="' + key + '"><span class="rt-check-ui">' + icon('check', 11) + '</span>' +
        '<span class="rt-check-copy"><strong>' + title + '</strong><em>' + sub + '</em></span></label>';
    }

    return '<div class="page rt-page" id="rtPage">' +
      '<section class="rt-head">' +
        '<div class="rt-head-copy">' +
          '<div class="eyebrow">Create · Rotoscoping</div>' +
          '<h1>Rotoscope</h1>' +
          '<p>Click a subject once, let SAM 2.1 follow it through the clip, track several objects at once and brush-paint corrections where the mask slips. Export alpha cutouts, luma mattes and previews — then drop the cutout onto V2 in Resolve with <code>kit_14</code>.</p>' +
        '</div>' +
        '<div class="rt-head-stats">' +
          '<div class="rt-stat"><span>GPU</span><strong id="rtStatGpu">—</strong></div>' +
          '<div class="rt-stat"><span>Engine</span><strong id="rtStatEngine">—</strong></div>' +
          '<div class="rt-stat"><span>Model</span><strong id="rtStatModel">—</strong></div>' +
          '<div class="rt-stat rt-stat-accent"><span>Output</span><strong id="rtStatOut">—</strong></div>' +
        '</div>' +
      '</section>' +

      '<div class="rt-workspace">' +

        /* ---- LEFT: setup ---- */
        '<aside class="rt-col rt-col-left">' +
          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Source</div><h2>Clip &amp; range</h2></div><span class="rt-clip-meta" id="rtClipMeta">—</span></div>' +
            '<div class="rt-body">' +
              '<div class="path-box"><span class="path-ico">' + icon('broll', 15) + '</span>' +
                '<input id="rtVideoPath" class="path-input" type="text" data-rt-field="video" value="' + RK.attr(RK.shortPath(st.video)) + '" placeholder="Path to a video clip" spellcheck="false" autocomplete="off" aria-label="Source clip path">' +
                '<button type="button" class="btn-browse" data-action="rt-browse">' + icon('folder', 13) + 'Browse</button></div>' +
              '<div class="rt-row-2">' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-sample">' + icon('broll', 14) + 'Use test clip</button>' +
                '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-load">' + icon('refresh', 14) + 'Load clip</button>' +
              '</div>' +
              '<div class="rt-grid-2">' +
                '<label class="rt-field"><span>Start (s)</span><input class="input" id="rtStart" type="number" min="0" step="0.1" data-rt-field="start" value="' + (Number(st.start) > 0 ? RK.attr(st.start) : '') + '" placeholder="0"></label>' +
                '<label class="rt-field"><span>End (s) <em id="rtEndHint"></em></span><input class="input" id="rtEnd" type="number" min="0" step="0.1" data-rt-field="end" value="' + (Number(st.end) > 0 ? RK.attr(st.end) : '') + '" placeholder="End"></label>' +
              '</div>' +
              '<label class="rt-field"><span>Project name</span><input class="input" id="rtName" type="text" data-rt-field="name" value="' + RK.attr(st.name) + '" placeholder="Clip name" maxlength="60" spellcheck="false" autocomplete="off"></label>' +
              '<div class="rt-hint" id="rtRangeHint">Load a clip to set the tracked range.</div>' +
            '</div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">SAM 2.1</div><h2>Model</h2></div><span class="rt-count" id="rtModelCount">—</span></div>' +
            '<div class="rt-models" id="rtModels"><div class="rt-empty-line">Loading models…</div></div>' +
            '<div class="rt-hint rt-card-hint">Open checkpoints from Meta run locally on your GPU. If VRAM runs out (Resolve open), the tool retries with a smaller model automatically.</div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Output</div><h2>Deliverables</h2></div></div>' +
            '<div class="rt-body">' +
              check('refine', 'Edge refinement', 'guided filter · hair &amp; soft edges') +
              check('alpha_mov', 'Alpha cutout MOV', 'RGBA · QuickTime Animation · lossless') +
              check('matte', 'Luma matte MP4', 'white = subject · Fusion / Matte Control') +
              check('preview', 'Preview MP4', 'cutout over colour + source audio') +
              check('png_seq', 'PNG sequence', 'RGBA frames · optional') +
              '<div class="rt-grid-2">' +
                '<label class="rt-field"><span>Preview background</span><span class="rt-bg-wrap"><i class="rt-bg-swatch" id="rtBgSwatch"></i><input class="input" id="rtBg" type="text" data-rt-field="preview_bg" value="' + RK.attr(st.preview_bg) + '" maxlength="7" spellcheck="false" autocomplete="off" aria-label="Preview background hex colour"></span></label>' +
                '<label class="rt-field"><span>Preview quality</span><select class="input" id="rtCrf" data-rt-field="crf">' + crfOpts + '</select></label>' +
              '</div>' +
            '</div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Track</div><h2>Run SAM 2.1</h2></div></div>' +
            '<div class="rt-body">' +
              '<div class="rt-run-row">' +
                '<button type="button" class="btn btn-primary btn-lg" id="rtTrackBtn" data-action="rt-track">' + icon('play', 16) + '<span>Track subject</span></button>' +
                '<button type="button" class="icon-btn rt-stop-btn" id="rtStopBtn" data-action="rt-stop" title="Stop tracking" aria-label="Stop tracking" hidden>' + icon('stop', 15) + '</button>' +
              '</div>' +
              '<div class="rt-status" id="rtStatus" role="status"></div>' +
              '<div class="rt-hint"><strong>Local &amp; offline.</strong> Frames, masks and the rendered cutout are written to <code>Rotoscope\\projects</code>. Then run <code>kit_14 Rotoscope</code> in Resolve.</div>' +
            '</div>' +
          '</section>' +
        '</aside>' +

        /* ---- CENTER: monitor ---- */
        '<div class="rt-col rt-col-center">' +
          '<section class="panel rt-card rt-monitor-card">' +
            '<div class="rt-card-head">' +
              '<div><div class="eyebrow">Monitor</div><h2 id="rtMonitorTitle">Frame picker</h2></div>' +
              '<div class="rt-monitor-tools">' +
                '<div class="seg rt-mode-seg" id="rtModeSeg" role="tablist" aria-label="Monitor mode">' +
                  '<button type="button" class="seg-btn" data-action="rt-mode" data-mode="prompts" role="tab">' + icon('target', 12) + 'Prompts</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-mode" data-mode="result" role="tab">' + icon('eye', 12) + 'Result</button>' +
                '</div>' +
                '<span class="rt-tag" id="rtMonitorTag" hidden>—</span>' +
              '</div>' +
            '</div>' +

            '<div class="rt-pane" id="rtPromptPane">' +
              '<div class="rt-monitor" id="rtMonitor">' +
                '<div class="rt-stage" id="rtStage">' +
                  '<img id="rtFrame" class="rt-frame" alt="Source frame" draggable="false">' +
                  '<canvas id="rtCanvas" class="rt-canvas" aria-label="Prompt overlay: click to add points, drag to draw a box, or paint brush strokes"></canvas>' +
                '</div>' +
                '<div class="rt-monitor-empty" id="rtPromptEmpty"><span>' + icon('broll', 26) + '</span><strong>No clip loaded</strong><em>Pick a source clip on the left and press Load clip.</em></div>' +
              '</div>' +
              '<div class="rt-transport">' +
                '<button type="button" class="icon-btn" data-action="rt-prev" title="Previous frame (←)" aria-label="Previous frame">&#8249;</button>' +
                '<button type="button" class="icon-btn" data-action="rt-next" title="Next frame (→)" aria-label="Next frame">&#8250;</button>' +
                '<input type="range" id="rtScrub" class="rt-scrub" min="0" max="0" step="1" value="0" aria-label="Frame scrubber">' +
                '<span class="rt-time" id="rtFrameLabel">—</span>' +
              '</div>' +
              '<div class="rt-tools">' +
                '<div class="seg rt-tool-seg" id="rtToolSeg" role="tablist" aria-label="Prompt tool">' +
                  '<button type="button" class="seg-btn" data-action="rt-tool" data-tool="pos" role="tab" title="Add a click on the subject (1)">' + icon('target', 12) + 'Subject</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-tool" data-tool="neg" role="tab" title="Add a click on something to exclude (2)">' + icon('close', 12) + 'Exclude</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-tool" data-tool="box" role="tab" title="Drag a box around the subject (3)">' + icon('crop', 12) + 'Box</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-tool" data-tool="brush" role="tab" title="Paint strokes to add to the mask (4)">' + icon('brush', 12) + 'Brush</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-tool" data-tool="erase" role="tab" title="Paint strokes to erase from the mask (5)">' + icon('close', 12) + 'Erase</button>' +
                '</div>' +
                '<div class="rt-brush is-dim" id="rtBrushWrap" title="Brush size — use [ and ] to resize">' + icon('brush', 12) +
                  '<input type="range" id="rtBrushSize" min="0.8" max="20" step="0.5" value="' + (Number(st.brush) * 100 || 4) + '" data-rt-field="brush" aria-label="Brush size">' +
                  '<span id="rtBrushSizeVal">' + Math.round((Number(st.brush) || 0.04) * 100) + '%</span>' +
                '</div>' +
                '<span class="rt-frame-prompts" id="rtFramePrompts"></span>' +
                '<div class="rt-tool-actions">' +
                  '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-undo" title="Undo the last prompt change (Ctrl+Z)">' + icon('refresh', 13) + 'Undo</button>' +
                  '<button type="button" class="btn btn-ghost btn-sm" data-action="rt-clear" title="Remove every prompt">' + icon('trash', 13) + 'Clear</button>' +
                '</div>' +
              '</div>' +
              '<div class="rt-tool-hint" id="rtToolHint">Load a clip to start picking frames.</div>' +
            '</div>' +

            '<div class="rt-pane" id="rtResultPane" hidden>' +
              '<div class="rt-monitor rt-monitor-result">' +
                '<video id="rtResultVideo" class="rt-video" controls playsinline preload="metadata"></video>' +
                '<div class="rt-monitor-empty" id="rtResultEmpty"><span>' + icon('roto', 26) + '</span><strong>No result yet</strong><em>Click the subject on a frame, then press Track subject.</em></div>' +
              '</div>' +
              '<div class="rt-result-bar">' +
                '<div class="seg rt-tab-seg" id="rtTabSeg" role="tablist" aria-label="Result view">' +
                  '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="preview" role="tab">Preview</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="matte" role="tab">Matte</button>' +
                  '<button type="button" class="seg-btn" data-action="rt-result-tab" data-tab="source" role="tab">Source</button>' +
                '</div>' +
                '<span class="rt-tag is-accent" id="rtResultTag">Rendered preview</span>' +
                '<span class="rt-result-meta" id="rtResultMeta">—</span>' +
              '</div>' +
            '</div>' +
          '</section>' +

          '<section class="panel rt-card rt-tips-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Getting Magic-Mask-grade edges</div><h2>Tracking tips</h2></div></div>' +
            '<div class="rt-tips">' +
              '<div class="rt-tip"><span>1</span><div><strong>One click in the middle of the subject</strong><em>A single Subject click on a clear frame is enough — SAM 2.1 carries it forward and backward through the clip.</em></div></div>' +
              '<div class="rt-tip"><span>2</span><div><strong>Track several objects at once</strong><em>Press <code>+ Object</code> in the Prompts card, pick its colour chip, then click, box or paint it. Each object is tracked separately and gets its own alpha, matte and preview files.</em></div></div>' +
              '<div class="rt-tip"><span>3</span><div><strong>Box the subject when it moves fast</strong><em>Switch to Box (3) and drag a rectangle around the subject; add clicks inside it to tell SAM exactly what to keep.</em></div></div>' +
              '<div class="rt-tip"><span>4</span><div><strong>Exclude what looks similar</strong><em>Add Exclude clicks (2) on props, hands or background that match the subject colour, then track again.</em></div></div>' +
              '<div class="rt-tip"><span>5</span><div><strong>Brush-paint corrections</strong><em>Where the mask slips, switch to Brush (4) to paint bits in or Erase (5) to cut bits out. Resize the brush with [ and ]; strokes refine the matte on the frame you paint on.</em></div></div>' +
              '<div class="rt-tip"><span>6</span><div><strong>Drift? Add a prompt on a later frame</strong><em>Scrub to where it slips, add a click or stroke there and re-track — prompts on several frames are combined. Keep Edge refinement on for hair and soft edges.</em></div></div>' +
            '</div>' +
          '</section>' +
        '</div>' +

        /* ---- RIGHT: prompts, projects, engine, handoff, console ---- */
        '<aside class="rt-col rt-col-right">' +
          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Prompts</div><h2>Objects, clicks &amp; brush</h2></div><span class="rt-count" id="rtPromptCount">0</span></div>' +
            '<div class="rt-objects" id="rtObjects"></div>' +
            '<div class="rt-prompts" id="rtPrompts"></div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Saved in Rotoscope</div><h2>Projects</h2></div>' +
              '<button type="button" class="text-btn" data-action="rt-open" data-target="dir">Open folder ' + icon('arrowUpRight', 12) + '</button></div>' +
            '<div class="rt-projects" id="rtProjects"></div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Engine</div><h2>GPU &amp; models</h2></div><span class="rt-tag" id="rtEngineTag">—</span></div>' +
            '<div class="rt-engine" id="rtEngine"></div>' +
          '</section>' +

          '<section class="panel rt-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Finish</div><h2>Resolve handoff</h2></div></div>' +
            '<div class="rt-handoff">' +
              '<ol class="rt-steps">' +
                '<li><span>1</span><div><strong>Track the subject</strong><em>Click it on a frame, then press Track subject. Everything runs on this PC.</em></div></li>' +
                '<li><span>2</span><div><strong>Resolve › Workspace › Scripts › kit_14 Rotoscope</strong><em>Imports the RGBA cutout + luma matte and lays the cutout on V2 above your V1 clip, aligned to the tracked range.</em></div></li>' +
                '<li><span>3</span><div><strong>Swap the background</strong><em>Replace, grade or disable the V1 clip — the cutout composites over whatever sits beneath it.</em></div></li>' +
              '</ol>' +
            '</div>' +
            '<div class="rt-result" id="rtResult"></div>' +
          '</section>' +

          '<section class="panel rt-card rt-log-card">' +
            '<div class="rt-card-head"><div><div class="eyebrow">Console</div><h2>Tracking output</h2></div><span class="job-pill" id="rtJobPill"><span class="job-dot"></span><span id="rtJobPillText">Idle</span></span></div>' +
            '<pre class="rt-log" id="rtLog" tabindex="0"></pre>' +
          '</section>' +
        '</aside>' +
      '</div>' +
    '</div>';
  };

  /* ======================================================================
     Actions
     ====================================================================== */
  async function browse() {
    try {
      const res = await RK.postJSON('/api/browse', { kind: 'file', title: 'Choose a video clip to rotoscope', start: R.st.video || '', filter_kind: 'video' });
      if (res && res.path) {
        R.st.video = res.path;
        R.st.name = '';
        R.st.start = 0; R.st.end = 0; R.st.frame = 0;
        saveState();
        await loadSource({ keepName: false });
      }
    } catch (err) { setStatus('err', err.message || String(err)); }
  }
  async function useSample() {
    const s = samplePath();
    if (!s) { setStatus('warn', 'No test clip available — run tests\\make_sample.py first.'); return; }
    R.st.video = s;
    R.st.name = '';
    R.st.start = 0; R.st.end = 0; R.st.frame = 0;
    saveState();
    await loadSource({ keepName: false });
  }

  RK.rotoAction = function (action, el) {
    switch (action) {
      case 'rt-browse': browse(); break;
      case 'rt-sample': useSample(); break;
      case 'rt-load': loadSource({}); break;
      case 'rt-model': {
        const mid = el.dataset.model || R.st.model;
        const mi = modelInfo(mid);
        if (!mi.downloaded) {
          setStatus('warn', mi.label + ' is not downloaded — using ' + modelInfo(curModelId()).label + '.');
          break;
        }
        R.st.model = mid;
        saveState(); paintModels(); paintHeader();
        break;
      }
      case 'rt-mode':
        if (el.dataset.mode === 'result' && !R.st.project) break;
        R.st.mode = el.dataset.mode === 'result' ? 'result' : 'prompts';
        saveState(); paintMode(); drawOverlay(); showFrame(true);
        if (R.st.mode === 'result') paintResultVideo();
        break;
      case 'rt-result-tab':
        R.st.resultTab = el.dataset.tab || 'preview';
        saveState(); paintResultVideo();
        break;
      case 'rt-tool':
        R.st.tool = el.dataset.tool || 'pos';
        saveState(); paintFrameUI(); drawOverlay();
        break;
      case 'rt-prev': stepFrame(-1); break;
      case 'rt-next': stepFrame(1); break;
      case 'rt-undo': undo(); break;
      case 'rt-clear': clearPrompts(); break;
      case 'rt-goto-frame': {
        const gobj = el.dataset.obj;
        if (gobj != null && gobj !== '' && objList().some(function (o) { return Number(o.id) === Number(gobj); })) R.st.obj = Number(gobj);
        R.st.mode = 'prompts';
        saveState(); paintMode(); paintObjects();
        seekToFrame(Number(el.dataset.frame) || 0, false);
        break;
      }
      case 'rt-del-group': removeGroup(parseFloat(el.dataset.t), el.dataset.obj); break;
      case 'rt-obj': selectObject(el.dataset.id); break;
      case 'rt-obj-add': addObject(); break;
      case 'rt-obj-del': removeObject(el.dataset.id); break;
      case 'rt-track': track(); break;
      case 'rt-stop': stopTrack(); break;
      case 'rt-open': openTarget(el.dataset.target || 'dir', el.dataset.id || ''); break;
      case 'rt-open-project': openProject(el.dataset.id || ''); break;
      case 'rt-delete-project': deleteProject(el.dataset.id || ''); break;
      case 'rt-copy': copyText(el.dataset.path || '', 'Path copied to clipboard.'); break;
    }
  };

  /* ======================================================================
     Bindings
     ====================================================================== */
  function onField(ev, el) {
    const key = el.dataset.rtField;
    if (!key) return;
    const st = R.st;
    if (key === 'video') {
      st.video = el.value.trim();
      saveState();
      if (ev.type === 'change') { st.name = ''; st.start = 0; st.end = 0; st.frame = 0; st.groups = []; saveState(); loadSource({}); }
    } else if (key === 'start' || key === 'end') {
      const v = Math.max(0, parseFloat(el.value) || 0);
      st[key] = v;
      if (R.probe) {
        const d = srcDur();
        if (key === 'start') st.start = clamp(v, 0, Math.max(0, d - 0.05));
        if (key === 'end') st.end = v > 0 ? clamp(v, Math.min(d, st.start + 0.05), d) : 0;
        st.frame = clamp(st.frame, 0, frameCount() - 1);
      }
      saveState();
      paintSource(); paintHeader(); paintFrameUI(); paintPrompts(); paintButtons(); drawOverlay();
      if (ev.type === 'change') { paintSource(); showFrame(true); }
      else showFrame(false);
    } else if (key === 'name') {
      st.name = el.value;
      saveState();
    } else if (key === 'preview_bg') {
      st.preview_bg = el.value.trim();
      saveState();
      const sw = $('rtBgSwatch');
      if (sw) sw.style.background = /^#?[0-9a-fA-F]{6}$/.test(st.preview_bg || '') ? ('#' + st.preview_bg.replace('#', '')) : DEFAULT_BG;
    } else if (key === 'crf') {
      st.crf = parseInt(el.value, 10) || 18;
      saveState();
    } else if (key === 'brush') {
      setBrushSize((parseFloat(el.value) || 4) / 100);
    } else if (key.indexOf('check:') === 0) {
      st[key.slice(6)] = !!el.checked;
      saveState();
    }
  }

  function bindOnce() {
    if (R.boundOnce) return;
    R.boundOnce = true;
    loadState();
    const handler = function (ev) {
      const t = ev.target;
      if (!t || !t.matches) return;
      const el = t.closest('[data-rt-field], [data-rt-check]');
      if (!el) return;
      if (el.matches('[data-rt-check]')) {
        if (ev.type === 'change') { R.st[el.dataset.rtCheck] = !!el.checked; saveState(); }
        return;
      }
      if (ev.type === 'input' && (el.matches('select') || el.matches('input[type="checkbox"]'))) return;
      if (ev.type === 'change' && el.matches('input[type="text"]') && el.dataset.rtField !== 'video') return;
      onField(ev, el);
    };
    document.addEventListener('input', handler);
    document.addEventListener('change', handler);
    document.addEventListener('dblclick', function (ev) {
      if (RK.state.view !== PAGE) return;
      const t = ev.target;
      if (!t || !t.closest) return;
      const el = t.closest('#rtObjects .rt-obj-main');
      if (!el) return;
      ev.preventDefault();
      renameObject(el.dataset.id);
    });
  }

  function bindPage() {
    const cv = $('rtCanvas');
    if (cv) {
      cv.addEventListener('pointerdown', onCanvasDown);
      cv.addEventListener('pointermove', onCanvasMove);
      cv.addEventListener('pointerup', onCanvasUp);
      cv.addEventListener('pointercancel', onCanvasUp);
      cv.addEventListener('contextmenu', function (ev) { ev.preventDefault(); });
    }
    const scrub = $('rtScrub');
    if (scrub) {
      scrub.addEventListener('input', function () { seekToFrame(parseInt(scrub.value, 10) || 0, false); });
    }
    const rv = $('rtResultVideo');
    if (rv) {
      rv.addEventListener('error', function () {
        const empty = $('rtResultEmpty');
        if (empty && rv.getAttribute('data-src')) {
          empty.hidden = false;
          empty.innerHTML = '<span>' + icon('alert', 26) + '</span><strong>Can’t play this preview</strong><em>Use “Open project folder” and play the file in Resolve or VLC.</em>';
        }
      });
    }
    const img = $('rtFrame');
    if (img) {
      img.addEventListener('error', function () {
        if (img.getAttribute('data-src')) setStatus('err', 'Could not read a frame from this clip — check the file still exists.');
      });
    }
    const pathIn = $('rtVideoPath');
    if (pathIn) {
      pathIn.addEventListener('keydown', function (ev) {
        if (ev.key !== 'Enter') return;
        ev.preventDefault();
        R.st.video = pathIn.value.trim();
        R.st.name = ''; R.st.start = 0; R.st.end = 0; R.st.frame = 0; R.st.groups = [];
        saveState();
        loadSource({});
      });
    }
    const stage = $('rtStage');
    if (stage && window.ResizeObserver && !stage._rtRO) {
      stage._rtRO = new ResizeObserver(function () { drawOverlay(); });
      stage._rtRO.observe(stage);
    }
    const monitor = $('rtMonitor');
    if (monitor && window.ResizeObserver && !monitor._rtRO) {
      monitor._rtRO = new ResizeObserver(function () { fitStage(); drawOverlay(); });
      monitor._rtRO.observe(monitor);
    }
    if (!R.keyHandler) {
      R.keyHandler = function (ev) {
        if (RK.state.view !== PAGE || ev.defaultPrevented) return;
        const t = ev.target;
        const tag = t && t.tagName ? t.tagName.toLowerCase() : '';
        if (tag === 'input' || tag === 'textarea' || tag === 'select' || (t && t.isContentEditable)) {
          if (tag === 'input' && t.id === 'rtScrub') {
            if (ev.key === 'ArrowLeft') { ev.preventDefault(); stepFrame(-1); }
            else if (ev.key === 'ArrowRight') { ev.preventDefault(); stepFrame(1); }
          }
          return;
        }
        if (R.st.mode !== 'prompts' || !R.probe) return;
        if (ev.key === 'ArrowLeft') { ev.preventDefault(); stepFrame(-1); }
        else if (ev.key === 'ArrowRight') { ev.preventDefault(); stepFrame(1); }
        else if (ev.key === '1') RK.rotoAction('rt-tool', { dataset: { tool: 'pos' } });
        else if (ev.key === '2') RK.rotoAction('rt-tool', { dataset: { tool: 'neg' } });
        else if (ev.key === '3') RK.rotoAction('rt-tool', { dataset: { tool: 'box' } });
        else if (ev.key === '4') RK.rotoAction('rt-tool', { dataset: { tool: 'brush' } });
        else if (ev.key === '5') RK.rotoAction('rt-tool', { dataset: { tool: 'erase' } });
        else if (ev.key === '[') { ev.preventDefault(); setBrushSize((Number(R.st.brush) || BRUSH_DEFAULT) * 0.85); }
        else if (ev.key === ']') { ev.preventDefault(); setBrushSize((Number(R.st.brush) || BRUSH_DEFAULT) * 1.18); }
        else if ((ev.key === 'z' || ev.key === 'Z') && (ev.ctrlKey || ev.metaKey)) { ev.preventDefault(); undo(); }
      };
      document.addEventListener('keydown', R.keyHandler);
    }
  }

  /* ======================================================================
     Runtime hooks
     ====================================================================== */
  RK.afterRenderRotoscope = function () {
    bindOnce();
    if (!R.meta) {
      loadMeta(false).then(function () {
        if (RK.state.view !== PAGE) return;
        const p = R.st.project;
        if (!R.st.video && p && (p.source || {}).path) {
          R.st.video = p.source.path;
          R.st.start = Number((p.range || {}).start) || 0;
          R.st.end = Number((p.range || {}).end) || 0;
          if (!R.st.name) R.st.name = p.name || '';
          R.st.mode = 'result';
          saveState();
        }
        RK.renderCurrent(true);
      }).catch(function (err) {
        const st = $('rtStatus');
        if (st) { st.className = 'rt-status is-err'; st.textContent = 'Could not load Rotoscope: ' + (err.message || err); }
      });
      return;
    }
    bindPage();
    paintAll();
    const id = RK.state.pageJob[PAGE];
    const e = id && RK.state.jobEntries[id];
    if (e) {
      R.jobId = id; R.jobStatus = e.status;
      paintJob(); paintButtons();
      if (e.status === 'running' && RK.ensurePolling) RK.ensurePolling();
    }
    if (R.st.video) {
      if (!R.probe || String(R.probe.path).toLowerCase() !== String(R.st.video).toLowerCase()) {
        const pf = R.pendingPrompts || undefined;
        R.pendingPrompts = null;
        loadSource({ keepPrompts: true, keepMode: true, keepName: true, promptsFromFrames: pf });
      } else {
        R.pendingPrompts = null;
        showFrame(true);
      }
    }
  };

})(window.RK);
