/* ResolveKit Studio — Phase 3 previews: Color split, Reframe crop strips,
   AutoCut storyboard, B-roll lower-third gallery. */
(function (RK) {
  'use strict';

  const P = {
    looks: null,
    looksPromise: null,
    color: { look: 'clean_contrast', pos: 0.35, split: 50, token: 0, sig: '', data: null, dataSig: '' },
    ref: { token: 0, sig: '', data: null, dataSig: '' },
    cut: { token: 0, sig: '', data: null, dataSig: '' },
    broll: { token: 0 }
  };
  const timers = {};

  function debounce(name, fn, ms) {
    clearTimeout(timers[name]);
    timers[name] = setTimeout(fn, ms);
  }
  function byId(id) { return document.getElementById(id); }
  function fmtClock(sec) {
    sec = Math.max(0, Number(sec) || 0);
    const m = Math.floor(sec / 60);
    const s = sec - m * 60;
    return m + ':' + (s < 10 ? '0' : '') + s.toFixed(1);
  }
  function fmtSec(sec) {
    sec = Math.max(0, Number(sec) || 0);
    return sec < 10 ? sec.toFixed(1) + 's' : (sec < 60 ? sec.toFixed(1) + 's' : fmtClock(sec));
  }
  function normPath(p) { return String(p || '').trim().replace(/\//g, '\\').toLowerCase(); }
  function isColorView() { return RK.state && RK.state.view === 'color' && byId('colorPreview'); }
  function isRefView() { return RK.state && RK.state.view === 'reframe' && byId('reframePreview'); }
  function isCutView() { return RK.state && RK.state.view === 'autocut' && byId('autocutPreview'); }
  function isBrollView() { return RK.state && RK.state.view === 'broll' && byId('brollGallery'); }

  /* ======================================================================
     COLOR — built-in Looks gallery + before/after split preview
     ====================================================================== */
  function loadLooks() {
    if (P.looks) return Promise.resolve(P.looks);
    if (P.looksPromise) return P.looksPromise;
    P.looksPromise = RK.getJSON('/api/color/looks').then(function (d) {
      P.looks = (d && d.looks) || [];
      if (P.looks.length) {
        const has = P.looks.some(function (l) { return l.id === P.color.look; });
        if (!has) P.color.look = P.looks[0].id;
      }
      return P.looks;
    }).catch(function (e) {
      P.looksPromise = null;
      throw e;
    });
    return P.looksPromise;
  }
  function lookById(id) {
    return (P.looks || []).filter(function (l) { return l.id === id; })[0] || null;
  }
  function lookByPath(path) {
    const n = normPath(path);
    if (!n) return null;
    return (P.looks || []).filter(function (l) { return normPath(l.path) === n; })[0] || null;
  }
  function colorSelection() {
    const raw = String(RK.fv('color', 'clu-lut') || '').trim();
    if (!raw) {
      const id = P.color.look || ((P.looks && P.looks[0]) ? P.looks[0].id : 'clean_contrast');
      return { mode: 'sample', look: lookById(id), lookId: id, lut: '', label: (lookById(id) || {}).name || id };
    }
    const look = lookByPath(raw);
    if (look) return { mode: 'look', look: look, lookId: look.id, lut: look.path, label: look.name };
    return { mode: 'custom', look: null, lookId: '', lut: raw, label: RK.basename(raw) };
  }
  function syncColorActive() {
    const host = byId('colorPreview');
    if (!host) return;
    const sel = colorSelection();
    host.querySelectorAll('.p3-look').forEach(function (b) {
      const isActive = sel.mode === 'look' && sel.lookId === b.dataset.look;
      const isPreview = sel.mode === 'sample' && sel.lookId === b.dataset.look;
      b.classList.toggle('is-active', isActive);
      b.classList.toggle('is-preview', isPreview);
      b.setAttribute('aria-pressed', isActive ? 'true' : 'false');
      const st = b.querySelector('.p3-look-state');
      if (st) {
        st.textContent = isActive ? 'In use' : (isPreview ? 'Previewing' : '');
        st.hidden = !(isActive || isPreview);
      }
    });
    const note = byId('p3ColorSel');
    if (note) {
      if (sel.mode === 'custom') note.innerHTML = 'Custom LUT: <strong>' + RK.esc(sel.label) + '</strong>';
      else if (sel.mode === 'look') note.innerHTML = 'Using built-in look: <strong>' + RK.esc(sel.label) + '</strong> — the LUT path below is filled in.';
      else note.innerHTML = 'Previewing sample look <strong>' + RK.esc(sel.label) + '</strong> — click a look to apply it to the run.';
    }
  }

  function colorShellHTML() {
    const looks = P.looks || [];
    let lookBtns = '';
    looks.forEach(function (l) {
      lookBtns += '<button type="button" class="p3-look" data-action="p3-look" data-look="' + RK.attr(l.id) + '" aria-pressed="false">' +
        '<span class="p3-look-top"><strong>' + RK.esc(l.name) + '</strong><span class="p3-look-tag">' + RK.esc(l.tag) + '</span></span>' +
        '<span class="p3-look-desc">' + RK.esc(l.desc) + '</span>' +
        '<span class="p3-look-state" hidden></span></button>';
    });
    return '<div class="p3-block">' +
      '<div class="p3-block-head"><div><div class="eyebrow">Before / after preview</div><h3>See the look before you bake it</h3></div>' +
        '<span class="badge badge-studio">Preview only</span></div>' +
      '<div class="p3-sub-head"><span>Built-in Looks</span><span class="p3-sub-note">Bundled .cube files in <code>luts\\</code> — nothing downloaded</span></div>' +
      '<div class="p3-looks" role="group" aria-label="Built-in looks">' + lookBtns + '</div>' +
      '<div class="p3-color-sel" id="p3ColorSel"></div>' +
      '<div class="p3-viewer is-loading" id="p3ColorViewer">' +
        '<div class="p3-placeholder" id="p3ColorMsg">Pick a source clip to see the before / after split.</div>' +
        '<div class="p3-split" id="p3ColorSplit" hidden style="--split:' + P.color.split + '%">' +
          '<img class="p3-img p3-before" id="p3ColorBefore" alt="Source frame before the LUT" draggable="false">' +
          '<img class="p3-img p3-after" id="p3ColorAfter" alt="Frame after the LUT" draggable="false">' +
          '<span class="p3-tag p3-tag-l">Before</span>' +
          '<span class="p3-tag p3-tag-r" id="p3ColorAfterTag">After</span>' +
          '<span class="p3-divider" aria-hidden="true"></span>' +
        '</div>' +
        '<div class="p3-controls" id="p3ColorControls" hidden>' +
          '<label class="p3-ctl"><span class="p3-ctl-name">Split</span>' +
            '<input type="range" id="p3ColorSplitRange" min="0" max="100" value="' + P.color.split + '" aria-label="Before and after split position">' +
            '<output id="p3ColorSplitOut" class="p3-ctl-val">' + P.color.split + '%</output></label>' +
          '<label class="p3-ctl"><span class="p3-ctl-name">Frame</span>' +
            '<input type="range" id="p3ColorPosRange" min="0" max="100" value="' + Math.round(P.color.pos * 100) + '" aria-label="Frame position in the clip">' +
            '<output id="p3ColorTime" class="p3-ctl-val">—</output></label>' +
        '</div>' +
      '</div>' +
    '</div>';
  }

  function mountColor() {
    const host = byId('colorPreview');
    if (!host) return;
    loadLooks().then(function () {
      if (!isColorView()) return;
      const h2 = byId('colorPreview');
      if (!h2) return;
      h2.innerHTML = colorShellHTML();
      const setSplit = function (v) {
        P.color.split = Math.max(0, Math.min(100, Number(v) || 0));
        const sp = byId('p3ColorSplit');
        if (sp) sp.style.setProperty('--split', P.color.split + '%');
        const out = byId('p3ColorSplitOut');
        if (out) out.textContent = Math.round(P.color.split) + '%';
        const range = byId('p3ColorSplitRange');
        if (range) range.value = String(Math.round(P.color.split));
      };
      const splitRange = byId('p3ColorSplitRange');
      if (splitRange) {
        splitRange.addEventListener('input', function () { setSplit(splitRange.value); });
      }
      const spEl = byId('p3ColorSplit');
      if (spEl) {
        // Drag anywhere on the still to move the before/after wipe.
        let dragging = false;
        const fromEvent = function (ev) {
          const r = spEl.getBoundingClientRect();
          if (!r.width) return;
          setSplit(((ev.clientX - r.left) / r.width) * 100);
        };
        spEl.addEventListener('pointerdown', function (ev) {
          if (ev.button != null && ev.button !== 0) return;
          dragging = true;
          try { spEl.setPointerCapture(ev.pointerId); } catch (e) { /* ignore */ }
          fromEvent(ev);
          ev.preventDefault();
        });
        spEl.addEventListener('pointermove', function (ev) { if (dragging) fromEvent(ev); });
        const endDrag = function () { dragging = false; };
        spEl.addEventListener('pointerup', endDrag);
        spEl.addEventListener('pointercancel', endDrag);
      }
      const posRange = byId('p3ColorPosRange');
      if (posRange) {
        posRange.addEventListener('input', function () {
          P.color.pos = Math.max(0, Math.min(1, (Number(posRange.value) || 0) / 100));
          const out = byId('p3ColorTime');
          if (out && P.color.data && P.color.data.duration) out.textContent = fmtClock(P.color.pos * P.color.data.duration);
          debounce('color', function () { refreshColor(); }, 220);
        });
      }
      syncColorActive();
      refreshColor();
    }).catch(function (e) {
      if (!isColorView()) return;
      const h2 = byId('colorPreview');
      if (h2) h2.innerHTML = '<div class="p3-block"><div class="p3-placeholder">Could not load the built-in Looks: ' + RK.esc(e.message || String(e)) + '</div></div>';
    });
  }

  function showColorMsg(msg) {
    const msgEl = byId('p3ColorMsg');
    const viewer = byId('p3ColorViewer');
    const ctrls = byId('p3ColorControls');
    const sp = byId('p3ColorSplit');
    if (msgEl) { msgEl.textContent = msg; msgEl.hidden = false; }
    if (sp) sp.hidden = true;
    if (ctrls) ctrls.hidden = true;
    if (viewer) viewer.classList.remove('is-loading');
  }

  function applyColorData(data) {
    const viewer = byId('p3ColorViewer');
    const msgEl = byId('p3ColorMsg');
    const sp = byId('p3ColorSplit');
    const ctrls = byId('p3ColorControls');
    const beforeImg = byId('p3ColorBefore');
    const afterImg = byId('p3ColorAfter');
    if (!viewer || !beforeImg || !afterImg || !sp) return;
    if (msgEl) msgEl.hidden = true;
    sp.hidden = false;
    if (ctrls) ctrls.hidden = false;
    sp.style.setProperty('--split', P.color.split + '%');
    let label = 'No look';
    if (data.lut) {
      const look = lookByPath(data.lut);
      label = look ? look.name : (data.label || RK.basename(data.lut));
    }
    const tag = byId('p3ColorAfterTag');
    if (tag) tag.textContent = 'After · ' + label;
    const timeOut = byId('p3ColorTime');
    if (timeOut) timeOut.textContent = fmtClock(data.t) + ' / ' + fmtClock(data.duration);
    const posRange = byId('p3ColorPosRange');
    if (posRange) posRange.value = String(Math.round((data.pos != null ? data.pos : P.color.pos) * 100));
    const splitOut = byId('p3ColorSplitOut');
    if (splitOut) splitOut.textContent = Math.round(P.color.split) + '%';
    const splitRange = byId('p3ColorSplitRange');
    if (splitRange) splitRange.value = String(P.color.split);
    const done = function () { viewer.classList.remove('is-loading'); };
    afterImg.onload = done;
    afterImg.onerror = done;
    beforeImg.src = data.before_url;
    afterImg.src = data.after_url;
    if (afterImg.complete && afterImg.naturalWidth) done();
  }

  function refreshColor() {
    if (!isColorView()) return;
    const host = byId('colorPreview');
    const input = String(RK.fv('color', 'clu-input') || '').trim();
    syncColorActive();
    if (!input) {
      P.color.sig = '';
      showColorMsg('Pick a source clip to see the before / after split.');
      return;
    }
    const sel = colorSelection();
    const body = { video: input, pos: P.color.pos, width: 960 };
    if (sel.mode === 'custom') body.lut = sel.lut; else body.look = sel.lookId;
    const sig = JSON.stringify([input, sel.mode, sel.mode === 'custom' ? normPath(sel.lut) : sel.lookId, Math.round(P.color.pos * 1000)]);
    P.color.sig = sig;
    if (P.color.dataSig === sig && P.color.data) {
      applyColorData(P.color.data);
      return;
    }
    const token = ++P.color.token;
    const viewer = byId('p3ColorViewer');
    if (viewer) viewer.classList.add('is-loading');
    const msgEl = byId('p3ColorMsg');
    if (msgEl && !msgEl.hidden) msgEl.textContent = 'Rendering preview…';
    RK.postJSON('/api/color/preview', body).then(function (d) {
      if (token !== P.color.token || !isColorView() || !host) return;
      P.color.data = d;
      P.color.dataSig = sig;
      applyColorData(d);
    }).catch(function (e) {
      if (token !== P.color.token || !isColorView()) return;
      P.color.dataSig = '';
      P.color.data = null;
      showColorMsg(e.message || String(e));
    });
  }

  function applyLook(id) {
    const look = lookById(id);
    if (!look) return;
    const f = RK.formOf('color');
    f['clu-lut'] = look.path;
    P.color.look = id;
    RK.saveForms();
    const input = byId(RK.fieldId('clu-lut'));
    if (input) { input.value = look.path; input.classList.remove('is-invalid'); }
    RK.updateRunPanel();
    syncColorActive();
    refreshColor();
  }

  /* ======================================================================
     REFRAME — 9:16 / 1:1 / PiP crop-preview strips
     ====================================================================== */
  function reframeShellHTML() {
    return '<div class="p3-block">' +
      '<div class="p3-block-head"><div><div class="eyebrow">Crop preview</div><h3>What the reframe will crop</h3></div>' +
        '<span class="badge badge-studio">Preview strips</span></div>' +
      '<div class="p3-ref-status" id="p3RefStatus"></div>' +
      '<div class="p3-placeholder" id="p3RefMsg">Add a video clip to see the 9:16, 1:1 and PiP crops.</div>' +
      '<div class="p3-strips" id="p3RefStrips" hidden></div>' +
    '</div>';
  }
  function mountReframe() {
    const host = byId('reframePreview');
    if (!host) return;
    host.innerHTML = reframeShellHTML();
    refreshReframe();
  }
  function selectedRefStripId() {
    const mode = RK.fv('reframe', 'mode', 'standard');
    if (mode === 'pip') return 'pip';
    if (mode === 'standard') return RK.fv('reframe', 'aspect', '9:16');
    return '';
  }
  function applyRefHighlight() {
    const cur = selectedRefStripId();
    const box = byId('p3RefStrips');
    if (!box) return;
    box.querySelectorAll('.p3-strip').forEach(function (c) {
      c.classList.toggle('is-current', !!cur && c.dataset.strip === cur);
    });
  }
  function showRefMsg(msg) {
    const msgEl = byId('p3RefMsg');
    const strips = byId('p3RefStrips');
    const st = byId('p3RefStatus');
    if (msgEl) { msgEl.textContent = msg; msgEl.hidden = false; }
    if (strips) strips.hidden = true;
    if (st) st.textContent = '';
    const host = byId('reframePreview');
    if (host) host.classList.remove('is-loading');
  }
  function renderReframe(data) {
    const msgEl = byId('p3RefMsg');
    const strips = byId('p3RefStrips');
    const st = byId('p3RefStatus');
    if (!strips || !st) return;
    if (msgEl) msgEl.hidden = true;
    strips.hidden = false;
    const mode = RK.fv('reframe', 'mode', 'standard');
    const bits = [];
    if (!data.detect) bits.push('Center crop — face tracking is off.');
    else if (data.face_found) bits.push('Face-tracked crop · ' + data.samples + ' samples over ' + fmtSec(data.tracked_sec) + (data.limited ? ' (first 90 s)' : '') + '.');
    else bits.push('No face found — center crop fallback.');
    if (mode === 'pip') bits.push(data.pip ? 'PiP: facecam over gameplay.' : 'PiP: choose a facecam clip to fill the cam slot.');
    st.textContent = bits.join(' ');
    const cur = selectedRefStripId();
    strips.innerHTML = (data.strips || []).map(function (s) {
      return '<figure class="p3-strip' + (s.id === cur ? ' is-current' : '') + '" data-strip="' + RK.attr(s.id) + '">' +
        '<figcaption class="p3-strip-head"><span class="p3-strip-label">' + RK.esc(s.label) + '</span>' +
          '<span class="p3-strip-sub">' + RK.esc(s.sublabel || '') + '</span>' +
          (s.id === 'pip' && !s.with_cam ? '<span class="badge">Cam slot empty</span>' : '') +
          (s.id === cur ? '<span class="badge badge-accent">Current</span>' : '') +
        '</figcaption>' +
        '<img class="p3-strip-img" src="' + RK.attr(s.url) + '" alt="' + RK.attr(s.label + ' crop preview strip') + '" loading="lazy">' +
      '</figure>';
    }).join('');
  }
  function refreshReframe() {
    if (!isRefView()) return;
    const input = String(RK.fv('reframe', 'input') || '').trim();
    if (!input) {
      P.ref.sig = '';
      showRefMsg('Add a video clip to see the 9:16, 1:1 and PiP crops.');
      return;
    }
    const mode = RK.fv('reframe', 'mode', 'standard');
    const pip = mode === 'pip' ? String(RK.fv('reframe', 'pipcam') || '').trim() : '';
    const detect = !RK.fc('reframe', 'noDetect');
    const sig = JSON.stringify([input, pip, detect]);
    P.ref.sig = sig;
    const host = byId('reframePreview');
    if (P.ref.dataSig === sig && P.ref.data) {
      if (host) host.classList.remove('is-loading');
      renderReframe(P.ref.data);
      return;
    }
    const token = ++P.ref.token;
    if (host) host.classList.add('is-loading');
    const st = byId('p3RefStatus');
    if (st) st.textContent = 'Tracking faces and rendering crop strips…';
    const msgEl = byId('p3RefMsg');
    if (msgEl && !msgEl.hidden) msgEl.textContent = 'Rendering crop strips…';
    RK.postJSON('/api/reframe/preview', { input: input, pip: pip, detect: detect }).then(function (d) {
      if (token !== P.ref.token || !isRefView()) return;
      P.ref.data = d;
      P.ref.dataSig = sig;
      if (host) host.classList.remove('is-loading');
      renderReframe(d);
    }).catch(function (e) {
      if (token !== P.ref.token || !isRefView()) return;
      P.ref.data = null;
      P.ref.dataSig = '';
      showRefMsg(e.message || String(e));
    });
  }

  /* ======================================================================
     AUTOCUT — kept vs removed storyboard
     ====================================================================== */
  function cutShellHTML() {
    return '<div class="p3-block">' +
      '<div class="p3-block-head"><div><div class="eyebrow">Cut preview</div><h3>Kept vs removed</h3></div>' +
        '<span class="badge badge-studio">Preview only — no EDL written</span></div>' +
      '<div class="p3-placeholder" id="p3CutMsg">Pick a clip to see which segments AutoCut keeps and which dead air it removes.</div>' +
      '<div class="p3-cut-body" id="p3CutBody" hidden></div>' +
    '</div>';
  }
  function mountAutoCut() {
    const host = byId('autocutPreview');
    if (!host) return;
    host.innerHTML = cutShellHTML();
    refreshAutoCut();
  }
  function showCutMsg(msg, loading) {
    const msgEl = byId('p3CutMsg');
    const body = byId('p3CutBody');
    const host = byId('autocutPreview');
    if (msgEl) { msgEl.textContent = msg; msgEl.hidden = false; }
    if (body) body.hidden = true;
    if (host) host.classList.toggle('is-loading', !!loading && loading !== 'idle');
  }
  function cutTileHTML(it, kind) {
    const thumb = it.thumb
      ? '<img src="' + RK.attr(it.thumb) + '" alt="Frame at ' + RK.attr(fmtClock(it.t)) + '" loading="lazy">'
      : '<span class="p3-thumb-empty">' + RK.icon('audiofx', 18) + '<span>audio</span></span>';
    return '<div class="p3-tile ' + (kind === 'cut' ? 'is-cut' : 'is-keep') + '">' +
      '<div class="p3-thumb">' + thumb + '<span class="p3-dur">' + RK.esc(fmtSec(it.dur)) + '</span></div>' +
      '<div class="p3-tile-meta"><span class="p3-range">' + RK.esc(fmtClock(it.start)) + ' – ' + RK.esc(fmtClock(it.end)) + '</span>' +
        '<span class="p3-idx">#' + RK.esc(it.index) + '</span></div></div>';
  }
  function cutLaneHTML(title, badgeCls, badgeText, totalDur, items, totalCount, kind, emptyText) {
    let h = '<div class="p3-lane">' +
      '<div class="p3-lane-head"><span class="p3-dot ' + (kind === 'cut' ? 'is-cut' : 'is-keep') + '"></span><strong>' + RK.esc(title) + '</strong>' +
        '<span class="badge ' + badgeCls + '">' + RK.esc(badgeText) + '</span>' +
        '<span class="p3-lane-sum">' + RK.esc(fmtSec(totalDur)) + '</span></div>';
    if (!items || !items.length) {
      h += '<div class="p3-inline-note">' + RK.esc(emptyText) + '</div></div>';
      return h;
    }
    h += '<div class="p3-tiles">' + items.map(function (it) { return cutTileHTML(it, kind); }).join('') + '</div>';
    if (totalCount > items.length) {
      h += '<div class="p3-more">Showing ' + items.length + ' of ' + totalCount + ' ' + (kind === 'cut' ? 'removed' : 'kept') + ' segments — run AutoCut for the full list.</div>';
    }
    return h + '</div>';
  }
  function renderCut(data) {
    const msgEl = byId('p3CutMsg');
    const body = byId('p3CutBody');
    const host = byId('autocutPreview');
    if (!body) return;
    if (msgEl) msgEl.hidden = true;
    body.hidden = false;
    body.classList.remove('is-stale');
    if (host) host.classList.remove('is-loading');
    const keepN = data.keep_count || 0;
    const cutN = data.cut_count || 0;
    let h = '<div class="p3-stats">' +
      '<div class="p3-stat"><span>Total clip</span><strong>' + RK.esc(fmtSec(data.total_dur)) + '</strong></div>' +
      '<div class="p3-stat"><span>Kept</span><strong>' + RK.esc(fmtSec(data.kept_dur)) + '</strong><small>' + keepN + ' segment' + (keepN === 1 ? '' : 's') + '</small></div>' +
      '<div class="p3-stat"><span>Removed</span><strong>' + RK.esc(fmtSec(data.removed_dur)) + '</strong><small>' + cutN + ' cut' + (cutN === 1 ? '' : 's') + ' · ' + (data.silence_count || 0) + ' silent gap' + ((data.silence_count || 0) === 1 ? '' : 's') + '</small></div>' +
    '</div>';
    h += cutLaneHTML('Kept', 'badge-ok', keepN + (keepN === 1 ? ' segment' : ' segments'), data.kept_dur, data.keeps, data.keeps_total, 'keep', 'No kept segments at these thresholds.');
    h += cutLaneHTML('Removed', 'badge-danger', cutN + (cutN === 1 ? ' cut' : ' cuts'), data.removed_dur, data.removed, data.removed_total, 'cut', 'No dead air removed at these thresholds — everything stays.');
    body.innerHTML = h;
  }
  function isBadNum(v) {
    const s = String(v == null ? '' : v).trim();
    return s !== '' && !isFinite(Number(s));
  }
  function refreshAutoCut() {
    if (!isCutView()) return;
    const host = byId('autocutPreview');
    const input = String(RK.fv('autocut', 'input') || '').trim();
    if (!input) {
      P.cut.sig = '';
      showCutMsg('Pick a clip to see which segments AutoCut keeps and which dead air it removes.');
      return;
    }
    const fields = ['noiseDb', 'minSilence', 'pad', 'minKeep'];
    if (fields.some(function (k) { return isBadNum(RK.fv('autocut', k)); })) {
      showCutMsg('Fix the threshold numbers to preview the cut.');
      return;
    }
    const body = { input: input };
    fields.forEach(function (k) {
      const v = String(RK.fv('autocut', k) || '').trim();
      if (v !== '') body[k] = Number(v);
    });
    const sig = JSON.stringify(body);
    P.cut.sig = sig;
    if (P.cut.dataSig === sig && P.cut.data) {
      if (host) host.classList.remove('is-loading');
      renderCut(P.cut.data);
      return;
    }
    const token = ++P.cut.token;
    if (host) host.classList.add('is-loading');
    const msgEl = byId('p3CutMsg');
    const bodyEl = byId('p3CutBody');
    if (P.cut.data && bodyEl && !bodyEl.hidden) {
      bodyEl.classList.add('is-stale');
    } else if (msgEl) {
      msgEl.textContent = 'Detecting silence and grabbing frames…';
      msgEl.hidden = false;
    }
    RK.postJSON('/api/autocut/preview', body).then(function (d) {
      if (token !== P.cut.token || !isCutView()) return;
      P.cut.data = d;
      P.cut.dataSig = sig;
      renderCut(d);
    }).catch(function (e) {
      if (token !== P.cut.token || !isCutView()) return;
      P.cut.data = null;
      P.cut.dataSig = '';
      showCutMsg(e.message || String(e));
      if (host) host.classList.remove('is-loading');
    });
  }

  /* ======================================================================
     B-ROLL — generated lower-third PNG gallery + lightbox
     ====================================================================== */
  function brollLoadingHTML() {
    return '<div class="p3-block"><div class="p3-placeholder">Loading generated lower-thirds…</div></div>';
  }
  function brollShellHTML() {
    return '<div class="p3-block">' +
      '<div class="p3-block-head"><div><div class="eyebrow">Generated lower-thirds</div><h3>Title card gallery</h3></div>' +
        '<div class="p3-head-actions"><button type="button" class="btn btn-ghost btn-sm" data-action="p3-broll-refresh">' + RK.icon('refresh', 14) + ' Refresh</button></div></div>' +
      '<div id="p3BrollBody"><div class="p3-placeholder">Loading generated lower-thirds…</div></div>' +
    '</div>';
  }
  function mountBroll() {
    const host = byId('brollGallery');
    if (!host) return;
    host.innerHTML = brollShellHTML();
    loadBrollGallery();
  }
  function renderBrollGallery(g) {
    const body = byId('p3BrollBody');
    const host = byId('brollGallery');
    if (!body || !host) return;
    const titles = g.titles || [];
    const burned = g.burned || [];
    const headActions = host.querySelector('.p3-head-actions');
    if (headActions) {
      headActions.innerHTML = '<span class="badge">' + ((g.title_count || 0) + ' PNG' + ((g.title_count || 0) === 1 ? '' : 's')) + '</span>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="p3-broll-refresh">' + RK.icon('refresh', 14) + ' Refresh</button>';
    }
    let h = '';
    if (titles.length) {
      h += '<div class="p3-gallery">' + titles.map(function (t) {
        const dims = (t.width && t.height) ? (t.width + ' × ' + t.height + ' · ') : '';
        return '<button type="button" class="p3-shot" data-action="p3-lightbox" data-kind="image" data-src="' + RK.attr(t.url) + '" data-title="' + RK.attr(t.name) + '">' +
          '<span class="p3-shot-frame"><img src="' + RK.attr(t.url) + '" alt="' + RK.attr('Lower third: ' + t.name) + '" loading="lazy"></span>' +
          '<span class="p3-shot-meta"><strong>' + RK.esc(t.name) + '</strong><span>' + RK.esc(dims + t.size_human) + '</span></span></button>';
      }).join('') + '</div>';
    } else {
      h += '<div class="p3-placeholder">No lower-thirds yet — fill in a title above and run Lower third. Generated PNGs appear here.</div>';
    }
    if (burned.length) {
      h += '<div class="p3-sub-head"><span>Burned clips</span><span class="p3-sub-note">' + burned.length + ' file' + (burned.length === 1 ? '' : 's') + '</span></div>' +
        '<div class="p3-burned">' + burned.map(function (b) {
          return '<button type="button" class="p3-burn-item" data-action="p3-lightbox" data-kind="video" data-src="' + RK.attr(b.url) + '" data-title="' + RK.attr(b.name) + '">' +
            RK.icon('play', 13) + '<span class="p3-burn-name">' + RK.esc(b.name) + '</span><span class="p3-burn-size">' + RK.esc(b.size_human) + '</span></button>';
        }).join('') + '</div>';
    }
    h += '<div class="p3-foot-note">Saved in <code>state\\broll</code> — click a card to view it larger.</div>';
    body.innerHTML = h;
  }
  function loadBrollGallery() {
    if (!isBrollView()) return;
    const token = ++P.broll.token;
    const host = byId('brollGallery');
    if (!host) return;
    const oldBody = byId('p3BrollBody');
    const btn = host.querySelector('[data-action="p3-broll-refresh"]');
    if (oldBody) oldBody.innerHTML = '<div class="p3-placeholder">Loading generated lower-thirds…</div>';
    if (btn) btn.disabled = true;
    RK.getJSON('/api/broll/gallery').then(function (g) {
      if (token !== P.broll.token || !isBrollView()) return;
      renderBrollGallery(g);
    }).catch(function (e) {
      if (token !== P.broll.token || !isBrollView()) return;
      const body = byId('p3BrollBody');
      if (body) body.innerHTML = '<div class="p3-placeholder">Could not read the gallery: ' + RK.esc(e.message || String(e)) + '</div>';
      const b2 = host && host.querySelector('[data-action="p3-broll-refresh"]');
      if (b2) b2.disabled = false;
    });
  }
  function openLightbox(el) {
    const src = el.dataset.src || '';
    const kind = el.dataset.kind || 'image';
    const title = el.dataset.title || '';
    if (!src || !RK.openModal) return;
    const media = kind === 'video'
      ? '<video class="p3-lightbox-media" controls autoplay playsinline src="' + RK.attr(src) + '"></video>'
      : '<img class="p3-lightbox-media" src="' + RK.attr(src) + '" alt="' + RK.attr(title) + '">';
    const html = '<div class="p3-lightbox">' +
      '<div class="p3-lightbox-top"><strong>' + RK.esc(title) + '</strong>' +
        '<div class="p3-lightbox-btns"><a class="btn btn-ghost btn-sm" href="' + RK.attr(src) + '" target="_blank" rel="noopener">Open original</a>' +
        '<button type="button" class="icon-btn" data-action="close-modal" aria-label="Close preview">' + RK.icon('close', 15) + '</button></div></div>' +
      '<div class="p3-lightbox-stage">' + media + '</div></div>';
    RK.openModal(html);
  }

  /* ======================================================================
     Captions: latest transcript card (Copy transcript)
     ====================================================================== */
  function renderLatestCaptions(d) {
    const host = byId('latestCaptions');
    if (!host) return;
    if (!d || (!d.available && !d.transcript)) { host.hidden = true; host.innerHTML = ''; return; }
    const bits = [];
    if (d.word_count) bits.push(d.word_count + ' words');
    if (d.cue_count) bits.push(d.cue_count + ' cues');
    if (d.mode) bits.push(String(d.mode));
    if (d.style) bits.push('style ' + d.style);
    const text = String(d.transcript || '');
    let preview = text;
    if (preview.length > 460) preview = preview.slice(0, 460).replace(/\s+\S*$/, '') + '…';
    let h = '<div class="latest-caps-head"><div class="latest-caps-title">' +
      '<div class="eyebrow">Latest transcript</div>' +
      '<strong>' + RK.esc(d.label || 'captions') + '</strong>' +
      (bits.length ? '<span class="latest-caps-meta">' + RK.esc(bits.join(' · ')) + '</span>' : '') +
      '</div><div class="latest-caps-btns">' +
      '<button type="button" class="btn btn-primary btn-sm" data-action="copy-transcript"' + (text ? '' : ' disabled') + '>' +
        RK.icon('copy', 14) + '<span>Copy transcript</span></button>' +
      '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="captions">' +
        RK.icon('folder', 14) + '<span>Captions folder</span></button>' +
      '</div></div>';
    if (text) h += '<pre class="latest-caps-text" tabindex="0">' + RK.esc(preview) + '</pre>';
    else h += '<div class="field-hint">The words JSON for this run is missing — re-run Captions to refresh it.</div>';
    host.innerHTML = h;
    host.hidden = false;
  }
  function mountLatestCaptions() {
    const host = byId('latestCaptions');
    if (!host) return;
    RK.getJSON('/api/captions/latest').then(function (d) {
      if (byId('latestCaptions')) renderLatestCaptions(d);
    }).catch(function () { /* card stays hidden */ });
  }

  /* ======================================================================
     Hooks + actions registered for app.js / runtime.js
     ====================================================================== */
  RK.onPageReady = function (view) {
    if (view === 'color') { if (byId('colorPreview')) mountColor(); }
    else if (view === 'reframe') { if (byId('reframePreview')) mountReframe(); }
    else if (view === 'autocut') { if (byId('autocutPreview')) mountAutoCut(); }
    else if (view === 'broll') { if (byId('brollGallery')) mountBroll(); }
    else if (view === 'captions') { if (byId('latestCaptions')) mountLatestCaptions(); }
  };

  RK.onFieldChange = function (view, id) {
    if (view === 'color') {
      if (id === 'clu-input') debounce('color', refreshColor, 480);
      else if (id === 'clu-lut') { syncColorActive(); debounce('color', refreshColor, 240); }
    } else if (view === 'reframe') {
      if (id === 'aspect') applyRefHighlight();
      else if (id === 'input' || id === 'pipcam' || id === 'noDetect' || id === 'mode') debounce('ref', refreshReframe, 460);
    } else if (view === 'autocut') {
      if (id === 'input' || id === 'noiseDb' || id === 'minSilence' || id === 'pad' || id === 'minKeep') debounce('cut', refreshAutoCut, 560);
    }
  };

  RK.onJobFinished = function (entry) {
    if (!entry) return;
    if (entry.tool === 'broll' && isBrollView()) loadBrollGallery();
    if (entry.tool === 'captions' && entry.status === 'done') {
      RK.getJSON('/api/meta').then(function (m) {
        if (m && RK.state) RK.state.meta = m;
      }).catch(function () {});
      if (byId('latestCaptions')) mountLatestCaptions();
    }
  };

  RK.previewAction = function (action, el) {
    if (action === 'p3-look') applyLook(el.dataset.look);
    else if (action === 'p3-broll-refresh') loadBrollGallery();
    else if (action === 'p3-lightbox') openLightbox(el);
  };

  RK.previews = { P: P, refreshColor: refreshColor, refreshReframe: refreshReframe, refreshAutoCut: refreshAutoCut, loadBrollGallery: loadBrollGallery, mountLatestCaptions: mountLatestCaptions };
})(window.RK);
