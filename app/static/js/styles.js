/* ResolveKit Studio — Caption Style Studio: gallery, live preview, fine-tune, export */
(function (RK) {
  'use strict';

  const LS_KEY = 'rk_studio_styles_v1';
  const OPT_KEYS = ['scale', 'position', 'upper', 'highlight', 'base', 'font'];
  const HI_SWATCHES = [
    ['#FFD400', 'Yellow'], ['#FFE14A', 'Lemon'], ['#FF7A45', 'Orange'], ['#FFC83D', 'Gold'],
    ['#22D3EE', 'Cyan'], ['#2EE6FF', 'Electric'], ['#1ED760', 'Green'], ['#FF4F9A', 'Pink'],
    ['#FF3344', 'Red'], ['#FFFFFF', 'White']
  ];
  const BASE_SWATCHES = [
    ['#FFFFFF', 'White'], ['#FFF7EA', 'Warm white'], ['#FFE14A', 'Yellow'], ['#FFD400', 'Gold'],
    ['#F5EFE3', 'Cream'], ['#F4D58D', 'Champagne']
  ];
  const DURATIONS = [4, 6, 9];

  const S = RK.studio = {
    styleId: '', video: '', text: '', duration: 6, source: '', ratio: '16:9',
    opts: {}, category: 'All', query: '',
    preview: null, previewKey: '', previewing: false, previewBusyKey: '',
    previewSeq: 0, previewError: '',
    exporting: false, exportInfo: null,
    render: null, renderTimer: null, _saved: false
  };
  let optTimer = null, previewTimer = null, thumbTimer = null;

  function meta() { return RK.state.meta || {}; }
  function styles() { return meta().styles || []; }
  function styleById(id) {
    const list = styles();
    for (let i = 0; i < list.length; i++) if (list[i].id === id) return list[i];
    return null;
  }
  function current() { return styleById(S.styleId) || styles()[0] || null; }
  function latest() { return meta().latest_captions || { available: false }; }
  function byId(id) { return document.getElementById(id); }
  function esc(v) { return RK.esc(v); }
  function attr(v) { return RK.attr(v); }

  /* ---------- state helpers ---------- */
  function loadState() {
    try {
      const raw = localStorage.getItem(LS_KEY);
      if (!raw) return;
      const d = JSON.parse(raw) || {};
      if (typeof d.styleId === 'string') S.styleId = d.styleId;
      if (typeof d.video === 'string') S.video = d.video;
      if (typeof d.text === 'string') S.text = d.text;
      if (typeof d.source === 'string') S.source = d.source;
      if (d.ratio === '9:16' || d.ratio === '16:9') S.ratio = d.ratio;
      if (isFinite(Number(d.duration)) && Number(d.duration) >= 1) S.duration = Number(d.duration);
      if (d.opts && typeof d.opts === 'object') {
        OPT_KEYS.forEach(function (k) {
          if (d.opts[k] !== undefined && d.opts[k] !== null && d.opts[k] !== '') S.opts[k] = d.opts[k];
        });
      }
    } catch (e) { /* ignore corrupt prefs */ }
  }
  function save() {
    try {
      localStorage.setItem(LS_KEY, JSON.stringify({
        styleId: S.styleId, video: S.video, text: S.text, source: S.source,
        duration: S.duration, ratio: S.ratio, opts: S.opts || {}
      }));
    } catch (e) { /* ignore quota errors */ }
  }
  function syncMeta() {
    const m = meta();
    const list = styles();
    if (!list.length) { ensureDefaults(); return; }
    if (!styleById(S.styleId)) S.styleId = m.default_style || list[0].id;
    if (!S.video) S.video = m.sample_video || '';
    if (!S.duration) S.duration = 6;
    if (DURATIONS.indexOf(Number(S.duration)) === -1) S.duration = 6;
    if (S.ratio !== '9:16') S.ratio = '16:9';
    if (S.source !== 'demo' && S.source !== 'transcript') S.source = latest().available ? 'transcript' : 'demo';
    if (S.source === 'transcript' && !latest().available) S.source = 'demo';
    if (S.category !== 'All' && S.category && (m.style_categories || []).indexOf(S.category) === -1) S.category = 'All';
    if (!S.category) S.category = 'All';
    S.opts = S.opts || {};
    S._saved = true;
    save();
  }
  function ensureDefaults() {
    const m = meta();
    if (!S.styleId) S.styleId = m.default_style || '';
    if (!S.video) S.video = m.sample_video || '';
    if (!S.duration) S.duration = 6;
    if (S.ratio !== '9:16') S.ratio = '16:9';
    if (!S.source) S.source = 'demo';
    if (!S.opts) S.opts = {};
    if (!S.category) S.category = 'All';
  }
  loadState();

  function optsClean() {
    const o = {};
    let any = false;
    OPT_KEYS.forEach(function (k) {
      const v = S.opts ? S.opts[k] : undefined;
      if (v === undefined || v === null || v === '') return;
      if (k === 'scale') {
        const n = Number(v);
        if (!isFinite(n) || Math.abs(n - 1) < 0.001) return;
        o.scale = String(Math.round(n * 100) / 100);
      } else if (k === 'upper') {
        if (v !== 'true' && v !== 'false') return;
        o.upper = v;
      } else {
        o[k] = String(v);
      }
      any = true;
    });
    return any ? o : null;
  }
  function optsKey() { return JSON.stringify(optsClean() || {}); }
  function thumbUrl(st, opts, text, ratio) {
    const p = [];
    if (opts) OPT_KEYS.forEach(function (k) { if (opts[k] !== undefined && opts[k] !== '') p.push(k + '=' + encodeURIComponent(opts[k])); });
    if (text) p.push('text=' + encodeURIComponent(String(text).slice(0, 64)));
    if ((ratio || S.ratio) === '9:16') p.push('ratio=9%3A16');
    return '/api/style/thumb/' + encodeURIComponent(st.id) + (p.length ? '?' + p.join('&') : '');
  }
  function previewKey() {
    return JSON.stringify([
      S.styleId, S.video, Number(S.duration), S.source, S.ratio, optsKey(),
      S.source === 'demo' ? String(S.text || '').trim() : (latest().label || '')
    ]);
  }
  function previewPayload() {
    const st = current();
    const body = { style: st.id, video: S.video, opts: optsClean(), duration: Number(S.duration) || 6, start: 0, ratio: S.ratio };
    if (S.source === 'transcript' && latest().available) {
      if (latest().words) body.words = latest().words;
      if (latest().srt) body.srt = latest().srt;
    } else if (String(S.text || '').trim()) {
      body.text = String(S.text).trim();
    }
    return body;
  }

  /* ---------- rendering (full page) ---------- */
  function segBtns(attrName, options, curVal) {
    return options.map(function (o) {
      const on = String(o.value) === String(curVal);
      return '<button type="button" class="seg-btn' + (on ? ' is-active' : '') + '" data-studio="' + attrName + '" data-value="' + attr(o.value) + '" role="tab" aria-selected="' + (on ? 'true' : 'false') + '">' + esc(o.label) + '</button>';
    }).join('');
  }
  function swatchHTML(opt, list, cur, style) {
    let h = '<button type="button" class="st-swatch st-swatch-def" data-studio="swatch" data-opt="' + opt + '" data-value="" title="Preset colour" aria-label="Preset colour">A</button>';
    list.forEach(function (s) {
      h += '<button type="button" class="st-swatch" style="--sw:' + attr(s[0]) + '" data-studio="swatch" data-opt="' + opt + '" data-value="' + attr(s[0]) + '" title="' + attr(s[1] + ' ' + s[0]) + '" aria-label="' + attr(s[1]) + '"></button>';
    });
    const id = opt === 'highlight' ? 'stColorHi' : 'stColorBase';
    const curHex = cur || (opt === 'highlight' ? style.highlight : style.base) || '#FFFFFF';
    h += '<label class="st-swatch st-swatch-custom" title="Custom colour"><input type="color" id="' + id + '" data-studio="color" data-opt="' + opt + '" value="' + attr(curHex) + '" aria-label="Custom ' + opt + ' colour"><span>' + RK.icon('palette', 12) + '</span></label>';
    return h;
  }
  function fontOptions(sel) {
    const fonts = meta().style_fonts || { bundled: [], windows: [] };
    let h = '<option value="" id="stFontDefaultOpt">Preset font</option>';
    if ((fonts.bundled || []).length) {
      h += '<optgroup label="Bundled (open-licence)">';
      fonts.bundled.forEach(function (f) { h += '<option value="' + attr(f.family) + '"' + (sel === f.family ? ' selected' : '') + '>' + esc(f.label) + '</option>'; });
      h += '</optgroup>';
    }
    if ((fonts.windows || []).length) {
      h += '<optgroup label="Installed on this PC">';
      fonts.windows.forEach(function (f) { h += '<option value="' + attr(f.family) + '"' + (sel === f.family ? ' selected' : '') + '>' + esc(f.label) + '</option>'; });
      h += '</optgroup>';
    }
    return h;
  }
  function catsHTML() {
    const list = styles();
    const cats = meta().style_categories || [];
    let h = '<button type="button" class="st-cat' + (S.category === 'All' ? ' is-active' : '') + '" data-studio="cat" data-value="All" role="tab" aria-selected="' + (S.category === 'All') + '">All <em>' + list.length + '</em></button>';
    cats.forEach(function (c) {
      const n = list.filter(function (s) { return s.category === c; }).length;
      const on = S.category === c;
      h += '<button type="button" class="st-cat' + (on ? ' is-active' : '') + '" data-studio="cat" data-value="' + attr(c) + '" role="tab" aria-selected="' + on + '">' + esc(c) + ' <em>' + n + '</em></button>';
    });
    return h;
  }
  function filteredStyles() {
    const q = String(S.query || '').trim().toLowerCase();
    const tokens = q ? q.split(/\s+/).filter(Boolean) : [];
    return styles().filter(function (st) {
      if (S.category !== 'All' && st.category !== S.category) return false;
      if (!tokens.length) return true;
      const hay = [st.name, st.id, st.category, st.tag, st.font, st.blurb, st.layout, st.motion || ''].join(' ').toLowerCase();
      return tokens.every(function (t) { return hay.indexOf(t) !== -1; });
    });
  }
  function cardHTML(st) {
    const sel = st.id === S.styleId;
    const o = sel ? optsClean() : null;
    const txt = sel && S.source === 'demo' && String(S.text || '').trim() ? String(S.text).trim() : null;
    const src = thumbUrl(st, o, txt);
    return '<button type="button" class="st-card' + (sel ? ' is-selected' : '') + '" data-studio="pick" data-id="' + attr(st.id) + '" aria-pressed="' + sel + '" title="Preview ' + attr(st.name) + '">' +
      '<span class="st-thumb">' +
        '<img src="' + attr(src) + '" alt="' + attr(st.name) + ' caption style sample" loading="lazy" decoding="async">' +
        '<span class="st-check">' + RK.icon('check', 11) + '</span>' +
        (st.rank <= 9 ? '<span class="st-rank">#' + st.rank + '</span>' : '') +
      '</span>' +
      '<span class="st-card-body">' +
        '<span class="st-card-top"><strong>' + esc(st.name) + '</strong></span>' +
        '<span class="st-card-meta"><span class="st-card-cat">' + esc(st.category) + ' · ' + esc(st.font) + '</span>' +
          (st.animated && st.motion ? '<span class="st-motion">' + esc(st.motion) + '</span>' :
            (st.tag ? '<span class="st-card-tag">' + esc(st.tag) + '</span>' : '')) + '</span>' +
      '</span></button>';
  }
  function galleryHTML() {
    const list = filteredStyles();
    if (!list.length) {
      return '<div class="st-empty">' + RK.icon('search', 22) + '<strong>No styles match that search</strong><span>Try “glow”, “karaoke”, “serif”, “Impact” or clear the filters.</span></div>';
    }
    return list.map(cardHTML).join('');
  }
  function ratioText() { return S.ratio === '9:16' ? '9:16' : '16:9'; }

  RK.renderStyles = function () {
    if (!styles().length) return '<div class="page"><div class="empty-state">' + RK.icon('palette', 22) + '<strong>Style library unavailable</strong>Reload the Studio to pull the caption presets.</div></div>';
    syncMeta();
    const st = current();
    const lt = latest();
    const m = meta();
    const cats = m.style_categories || [];
    const hasPreview = !!(S.preview && S.preview.url);
    const txtTrim = String(S.text || '').trim();
    const poster = thumbUrl(st, optsClean(), S.source === 'demo' && txtTrim ? txtTrim : null);
    const opts = optsClean() || {};
    const scaleVal = Number(opts.scale || S.opts.scale || 1);
    const animCount = styles().filter(function (s) { return s.animated; }).length;

    const hero =
      '<section class="page-hero st-hero">' +
        '<div class="hero-icon">' + RK.icon('palette', 27) + '</div>' +
        '<div class="hero-copy"><div class="eyebrow">Create · Caption Style Studio</div>' +
        '<h1>Captions that stop the scroll.</h1>' +
        '<p>' + styles().length + ' ready-made caption looks — viral glow words, yellow pop caps, editorial stacks, karaoke fills, typewriter and a motion-first Animated collection built on kinetic typography: colour-block cards, mixed serif/display/script stacks, keyword boxes that pop as each word lands, a tilted sticker plate, one huge word at a time swapping in place and a hand-drawn ring that snaps around the word. Preview any style on your own clip — animation plays live — fine-tune it, then export a styled ASS or burn it in. Every preview is rendered locally with ffmpeg.</p>' +
        '<div class="hero-tags"><span class="badge badge-accent">' + styles().length + ' styles · ' + cats.length + ' collections</span><span class="badge badge-cyan">' + animCount + ' with motion</span><span class="badge badge-cyan">Live preview on your clip</span><span class="badge badge-studio">Styled export = rendered file</span><span class="badge badge-ok">Editable path: SRT → Resolve ST1</span></div></div>' +
      '</section>';

    const stage =
      '<section class="panel st-stage' + (S.ratio === '9:16' ? ' is-reels' : '') + '">' +
        '<div class="st-viewport' + (S.ratio === '9:16' ? ' is-reels' : '') + '" id="stViewport">' +
          '<video id="stVideo" class="st-video" playsinline muted loop autoplay preload="metadata" poster="' + attr(poster) + '"' + (hasPreview ? ' src="' + attr(S.preview.url) + '"' : '') + '></video>' +
          '<div class="st-vp-top"><span class="st-kind">' + RK.icon('eye', 12) + ' Rendered preview</span><span class="st-vp-file" id="stVpFile">' + esc(RK.basename(S.video) || 'no clip') + ' · ' + esc(String(S.duration)) + 's · ' + ratioText() + '</span></div>' +
          '<div class="st-vp-hint" id="stEmptyHint"' + (hasPreview ? ' hidden' : '') + '>' + RK.icon('play', 13) + ' Press <strong>Live preview</strong> to burn this style onto the clip — the source file is never touched.</div>' +
          '<div class="st-busy" id="stBusy"' + (S.previewing ? '' : ' hidden') + '><span class="st-spin"></span><span>Rendering preview…</span></div>' +
        '</div>' +
        '<div class="st-stage-body">' +
          '<div class="st-now">' +
            '<div class="st-now-main">' +
              '<div class="eyebrow" id="stNowCat">' + esc(st.category) + ' · #' + st.rank + '</div>' +
              '<h2 id="stNowName">' + esc(st.name) + '</h2>' +
              '<p id="stNowBlurb">' + esc(st.blurb) + '</p>' +
            '</div>' +
            '<div class="st-now-side"><span class="st-now-motion" id="stNowMotion"' + (st.animated && st.motion ? '' : ' hidden') + '>' + RK.icon('play', 10) + '<span id="stNowMotionText">' + esc(st.motion || '') + '</span></span><span class="st-now-tag" id="stNowTag"' + (st.tag ? '' : ' hidden') + '>' + esc(st.tag || '') + '</span><span class="st-now-font" id="stNowFont">' + esc(st.font) + '</span></div>' +
          '</div>' +
          '<div class="st-preview-row">' +
            '<button type="button" class="btn btn-primary st-preview-btn" id="stPreviewBtn" data-studio="preview">' + RK.icon('play', 15) + '<span>' + (S.previewing ? 'Rendering…' : 'Live preview') + '</span></button>' +
            '<div class="seg st-seg" role="tablist" aria-label="Preview length">' + DURATIONS.map(function (d) {
              const on = Number(S.duration) === d;
              return '<button type="button" class="seg-btn' + (on ? ' is-active' : '') + '" data-studio="dur" data-value="' + d + '" role="tab" aria-selected="' + on + '">' + d + 's</button>';
            }).join('') + '</div>' +
            '<div class="seg st-seg st-ratio-seg" role="tablist" aria-label="Canvas ratio">' +
              '<button type="button" class="seg-btn' + (S.ratio === '16:9' ? ' is-active' : '') + '" data-studio="ratio" data-value="16:9" role="tab" aria-selected="' + (S.ratio === '16:9') + '" title="Long-form landscape 16:9">' + RK.icon('frame', 12) + '16:9</button>' +
              '<button type="button" class="seg-btn' + (S.ratio === '9:16' ? ' is-active' : '') + '" data-studio="ratio" data-value="9:16" role="tab" aria-selected="' + (S.ratio === '9:16') + '" title="Reels / Shorts vertical 9:16">' + RK.icon('phone', 12) + '9:16</button>' +
            '</div>' +
            '<span class="st-status" id="stStatus"></span>' +
          '</div>' +
          '<div class="st-source-grid">' +
            '<div class="st-src-label">' + RK.labelHTML('stVideoPath', 'Preview clip') + '</div>' +
            '<div class="path-box st-video-box">' +
              '<span class="path-ico">' + RK.icon('file', 15) + '</span>' +
              '<input id="stVideoPath" class="path-input" type="text" data-studio="video" value="' + attr(S.video) + '" placeholder="C:\\Videos\\clip.mp4" spellcheck="false" autocomplete="off">' +
              '<button type="button" class="btn-browse" data-studio="browse-video">' + RK.icon('folder', 13) + 'Browse</button>' +
            '</div>' +
            '<div class="st-src-row2">' +
              '<div class="seg st-seg" role="tablist" aria-label="Caption source">' +
                '<button type="button" class="seg-btn' + (S.source === 'transcript' ? ' is-active' : '') + '" data-studio="source" data-value="transcript" role="tab" aria-selected="' + (S.source === 'transcript') + '"' + (lt.available ? '' : ' disabled title="Run Captions first to preview real speech"') + '>' + RK.icon('captions', 13) + 'Latest transcript' + (lt.available ? '' : ' (none yet)') + '</button>' +
                '<button type="button" class="seg-btn' + (S.source === 'demo' ? ' is-active' : '') + '" data-studio="source" data-value="demo" role="tab" aria-selected="' + (S.source === 'demo') + '">' + RK.icon('wand', 13) + 'Demo text</button>' +
              '</div>' +
              '<input id="stDemoText" class="input st-demo-input" type="text" data-studio="text" value="' + attr(S.text) + '" placeholder="Demo line — e.g. This is how we make every cut hit harder" spellcheck="false" autocomplete="off"' + (S.source === 'transcript' ? ' disabled' : '') + '>' +
            '</div>' +
            '<div class="field-hint st-src-hint">Latest transcript: ' + (lt.available ? '<button type="button" class="st-link" data-open="captions">' + esc(lt.label || 'captions') + '</button> · ' + (lt.cue_count || '?') + ' cues' : 'none yet — run Captions, or preview with demo text.') + '</div>' +
          '</div>' +
        '</div>' +
      '</section>';

    const tune =
      '<section class="panel st-tune">' +
        '<div class="st-panel-head"><div><div class="eyebrow">Fine-tune</div><h2>Make it yours</h2></div>' +
          '<span class="st-mod-note" id="stOptNote" hidden>Customised</span>' +
          '<button type="button" class="link-btn st-reset" id="stResetOpts" data-studio="opt-reset" title="Back to the preset look">' + RK.icon('refresh', 13) + ' Reset</button>' +
        '</div>' +
        '<div class="st-tune-body">' +
          '<div class="st-tune-row"><span class="st-tune-label">Size</span><div class="st-range-wrap">' +
            '<input type="range" class="st-range" id="stScale" data-studio="scale" min="0.6" max="1.6" step="0.05" value="' + attr(scaleVal) + '" aria-label="Caption size">' +
            '<span class="st-range-val" id="stScaleVal">' + scaleVal.toFixed(2) + '×</span></div></div>' +
          '<div class="st-tune-row"><span class="st-tune-label">Position</span><div class="seg st-seg" role="tablist" aria-label="Caption position">' +
            segBtns('pos', [{ value: '', label: 'Preset' }, { value: 'lower', label: 'Lower' }, { value: 'center', label: 'Center' }, { value: 'upper', label: 'Upper' }], opts.position || '') + '</div></div>' +
          '<div class="st-tune-row"><span class="st-tune-label">Case</span><div class="seg st-seg" role="tablist" aria-label="Letter case">' +
            segBtns('case', [{ value: '', label: 'Preset' }, { value: 'true', label: 'UPPER' }, { value: 'false', label: 'As typed' }], opts.upper || '') + '</div></div>' +
          '<div class="st-tune-row"><span class="st-tune-label">Highlight</span><div class="st-swatches" id="stSwHi">' + swatchHTML('highlight', HI_SWATCHES, opts.highlight || '', st) + '</div></div>' +
          '<div class="st-tune-row"><span class="st-tune-label">Base text</span><div class="st-swatches" id="stSwBase">' + swatchHTML('base', BASE_SWATCHES, opts.base || '', st) + '</div></div>' +
          '<div class="st-tune-row"><span class="st-tune-label">Font</span><select class="input st-font-sel" id="stFontSel" data-studio="font" aria-label="Caption font">' + fontOptions(opts.font || '') + '</select></div>' +
        '</div>' +
      '</section>';

    const actions =
      '<section class="panel st-actions">' +
        '<div class="st-actions-head"><div><div class="eyebrow">Take it to the edit</div><h3>Export &amp; burn</h3></div></div>' +
        '<div class="st-action-btns">' +
          '<button type="button" class="btn btn-soft btn-sm" data-studio="render-full" id="stRenderBtn" title="Burn this style into the whole clip (or the demo length)">' + RK.icon('render', 14) + '<span>Render full video</span></button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-studio="export" id="stExportBtn" title="Write a styled .ass for the latest transcript">' + RK.icon('download', 14) + '<span>Export styled ASS</span></button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-studio="apply-captions" id="stApplyBtn" title="Select this style on the Captions page">' + RK.icon('captions', 14) + '<span>Use in Captions</span></button>' +
        '</div>' +
        '<div class="st-export-box" id="stExportBox" hidden></div>' +
        '<div class="st-render-box" id="stRenderBox" hidden></div>' +
        '<p class="st-fineprint">' + RK.icon('info', 13) + '<span>Styled ASS and burned MP4 are <strong>Rendered files</strong> - the look is baked in. To keep captions editable in Resolve, run Captions and place the plain SRT on subtitle track 1 with <code>kit_06</code>, or run <code>kit_12</code> (Resolve Scripts page) to place this look as native, editable <strong>Text+</strong> titles above V1.</span></p>' +
      '</section>';

    const gallery =
      '<section class="panel st-gallery">' +
        '<div class="st-gallery-head">' +
          '<div class="st-search-box"><span class="st-search-ico">' + RK.icon('search', 15) + '</span>' +
            '<input id="stSearch" class="st-search" type="search" data-studio="query" value="' + attr(S.query) + '" placeholder="Search styles — glow, karaoke, serif, Impact, podcast…" autocomplete="off" spellcheck="false" aria-label="Search caption styles">' +
            '<span class="st-count" id="stCount"></span></div>' +
          '<div class="st-cats" id="stCats" role="tablist" aria-label="Style collections">' + catsHTML() + '</div>' +
        '</div>' +
        '<div class="st-grid' + (S.ratio === '9:16' ? ' is-reels' : '') + '" id="stGrid">' + galleryHTML() + '</div>' +
      '</section>';

    return '<div class="page st-page">' + hero +
      '<div class="st-workspace">' +
        '<div class="st-stage-col">' + stage + actions + tune + '</div>' +
        gallery +
      '</div></div>';
  };

  /* ---------- targeted DOM updates ---------- */
  function setStatus(html, tone) {
    const el = byId('stStatus');
    if (!el) return;
    el.className = 'st-status' + (tone ? ' is-' + tone : '');
    el.innerHTML = html || '';
  }
  function setBusyUI(on) {
    const busy = byId('stBusy');
    if (busy) busy.hidden = !on;
    const btn = byId('stPreviewBtn');
    if (btn) {
      btn.disabled = !!on;
      btn.innerHTML = RK.icon(on ? 'refresh' : 'play', 15, on ? 'spin' : '') + '<span>' + (on ? 'Rendering…' : 'Live preview') + '</span>';
    }
    const vp = byId('stViewport');
    if (vp) vp.classList.toggle('is-busy', !!on);
  }
  function updateNow() {
    const st = current();
    if (!st) return;
    const set = function (id, text) { const el = byId(id); if (el) el.textContent = text; };
    const cat = byId('stNowCat'); if (cat) cat.textContent = st.category + ' · #' + st.rank;
    set('stNowName', st.name);
    set('stNowBlurb', st.blurb || '');
    set('stNowFont', st.font + (st.upper ? ' · CAPS' : ' · sentence'));
    const motion = byId('stNowMotion');
    if (motion) { motion.hidden = !(st.animated && st.motion); }
    set('stNowMotionText', st.motion || '');
    const tag = byId('stNowTag');
    if (tag) { tag.hidden = !st.tag; tag.textContent = st.tag || ''; }
    updateOptsUI();
  }
  function updateOptsUI() {
    const st = current(); if (!st) return;
    const opts = optsClean() || {};
    const scaleEl = byId('stScale');
    const sc = Number((S.opts && S.opts.scale) || 1);
    if (scaleEl && document.activeElement !== scaleEl) scaleEl.value = String(Math.abs(sc - 1) < 0.001 ? 1 : sc);
    const scv = byId('stScaleVal'); if (scv) scv.textContent = (Math.abs(sc - 1) < 0.001 ? 1 : sc).toFixed(2) + '×';
    document.querySelectorAll('[data-studio="pos"]').forEach(function (b) {
      const on = String(b.dataset.value || '') === String(opts.position || '');
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    document.querySelectorAll('[data-studio="case"]').forEach(function (b) {
      const on = String(b.dataset.value || '') === String(opts.upper || '');
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    document.querySelectorAll('[data-studio="swatch"]').forEach(function (b) {
      const opt = b.dataset.opt;
      const on = String(opts[opt] || '').toUpperCase() === String(b.dataset.value || '').toUpperCase();
      b.classList.toggle('is-active', on);
    });
    const chi = byId('stColorHi'), cba = byId('stColorBase');
    if (chi) chi.value = (opts.highlight || st.highlight || '#FFD400');
    if (cba) cba.value = (opts.base || st.base || '#FFFFFF');
    const fsel = byId('stFontSel');
    if (fsel) fsel.value = opts.font || '';
    const fdef = byId('stFontDefaultOpt');
    if (fdef) fdef.textContent = 'Preset font · ' + (st.font || 'default');
    const note = byId('stOptNote'); if (note) note.hidden = !optsClean();
    const reset = byId('stResetOpts'); if (reset) reset.disabled = !optsClean();
  }
  function updateSourceUI() {
    const lt = latest();
    document.querySelectorAll('[data-studio="source"]').forEach(function (b) {
      const on = b.dataset.value === S.source;
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
      if (b.dataset.value === 'transcript' && !lt.available) b.disabled = true;
    });
    const inp = byId('stDemoText');
    if (inp) {
      inp.disabled = S.source !== 'demo';
      inp.placeholder = S.source === 'transcript'
        ? 'Using the latest transcript — switch to Demo text to type your own line'
        : 'Demo line — e.g. This is how we make every cut hit harder';
    }
    const vf = byId('stVpFile');
    if (vf) vf.textContent = (RK.basename(S.video) || 'no clip') + ' · ' + S.duration + 's · ' + ratioText();
  }
  function updateDurUI() {
    document.querySelectorAll('[data-studio="dur"]').forEach(function (b) {
      const on = Number(b.dataset.value) === Number(S.duration);
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const vf = byId('stVpFile');
    if (vf) vf.textContent = (RK.basename(S.video) || 'no clip') + ' · ' + S.duration + 's · ' + ratioText();
  }
  function updateRatioUI() {
    const reels = S.ratio === '9:16';
    document.querySelectorAll('[data-studio="ratio"]').forEach(function (b) {
      const on = b.dataset.value === S.ratio;
      b.classList.toggle('is-active', on); b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const vp = byId('stViewport');
    if (vp) vp.classList.toggle('is-reels', reels);
    const stage = vp && vp.closest ? vp.closest('.st-stage') : null;
    if (stage) stage.classList.toggle('is-reels', reels);
    const grid = byId('stGrid');
    if (grid) {
      grid.classList.toggle('is-reels', reels);
      grid.innerHTML = galleryHTML();
      grid.scrollTop = 0;
    }
    const vf = byId('stVpFile');
    if (vf) vf.textContent = (RK.basename(S.video) || 'no clip') + ' · ' + S.duration + 's · ' + ratioText();
  }
  function updateCatsUI() {
    const box = byId('stCats');
    if (box) box.innerHTML = catsHTML();
    const grid = byId('stGrid');
    if (grid) grid.innerHTML = galleryHTML();
    const count = byId('stCount');
    if (count) {
      const n = filteredStyles().length;
      count.textContent = n + ' of ' + styles().length + ' styles';
    }
  }
  function updatePoster() {
    const st = current(); if (!st) return;
    const v = byId('stVideo');
    if (!v) return;
    const txt = S.source === 'demo' && String(S.text || '').trim() ? String(S.text).trim() : null;
    v.poster = thumbUrl(st, optsClean(), txt);
  }
  function showPreviewState() {
    const has = !!(S.preview && S.preview.url);
    const hint = byId('stEmptyHint');
    if (hint) hint.hidden = has;
    if (has) {
      const v = byId('stVideo');
      if (v && v.getAttribute('src') !== S.preview.url) {
        v.muted = true;
        v.src = S.preview.url;
        try { const p = v.play(); if (p && p.catch) p.catch(function () {}); } catch (e) { /* ignore */ }
      }
    }
  }
  function previewSummary(res, elapsed) {
    const lt = latest();
    const srcTxt = res.source === 'transcript' ? ('Latest transcript' + (lt.label ? ' · ' + lt.label : '')) : 'Demo text';
    return '<strong>' + esc(res.style_name) + '</strong> · ' + esc(String(res.duration)) + 's · ' + esc(res.ratio || S.ratio) + ' · ' + esc(srcTxt) + ' · ' + res.cues + ' cue' + (res.cues === 1 ? '' : 's') + ' · rendered in ' + elapsed.toFixed(1) + 's' + (res.cached ? ' (cached)' : '');
  }
  function restorePreviewStatus() {
    if (S.previewing) { setStatus('Rendering preview…'); return; }
    if (S.preview && S.previewKey === previewKey()) {
      setStatus(RK.icon('check', 13) + ' ' + previewSummary(S.preview, Number(S.preview._elapsed || 0)), 'ok');
    } else if (S.preview) {
      setStatus('Settings changed — refreshing preview…');
    } else {
      setStatus('Ready · ' + esc((current() || {}).name || 'style'));
    }
  }

  /* ---------- live preview ---------- */
  async function runPreview(force) {
    if (!styles().length) return;
    if (!S.video) {
      setStatus('Choose a preview clip first.', 'warn');
      return;
    }
    const key = previewKey();
    if (!force && S.preview && S.previewKey === key) { showPreviewState(); restorePreviewStatus(); return; }
    if (S.previewing && S.previewBusyKey === key) return;
    const seq = ++S.previewSeq;
    S.previewing = true; S.previewBusyKey = key;
    setBusyUI(true);
    setStatus('Rendering <strong>' + esc((current() || {}).name || '') + '</strong> in ffmpeg…');
    const t0 = (window.performance && performance.now) ? performance.now() : Date.now();
    let payload;
    try { payload = previewPayload(); } catch (e) { payload = {}; }
    try {
      const res = await RK.postJSON('/api/style/preview', payload);
      if (seq !== S.previewSeq) return;
      const t1 = (window.performance && performance.now) ? performance.now() : Date.now();
      res._elapsed = Math.max(0, (t1 - t0) / 1000);
      S.preview = res; S.previewKey = key; S.previewError = '';
      S.previewing = false;
      setBusyUI(false);
      showPreviewState();
      if (res.source) { const hint = byId('stEmptyHint'); if (hint) hint.hidden = true; }
      setStatus(RK.icon('check', 13) + ' ' + previewSummary(res, res._elapsed), 'ok');
    } catch (e) {
      if (seq !== S.previewSeq) return;
      S.previewing = false;
      S.previewError = e.message || String(e);
      setBusyUI(false);
      setStatus(RK.icon('alert', 13) + ' ' + esc(S.previewError), 'err');
    }
  }
  function schedulePreview(delay) {
    clearTimeout(previewTimer);
    previewTimer = setTimeout(function () { runPreview(false); }, delay === undefined ? 750 : delay);
  }
  function refreshSelectedThumb(delay) {
    clearTimeout(thumbTimer);
    thumbTimer = setTimeout(function () {
      const st = current(); if (!st) return;
      const o = optsClean();
      const txt = S.source === 'demo' && String(S.text || '').trim() ? String(S.text).trim() : null;
      const url = thumbUrl(st, o, txt);
      const img = document.querySelector('#stGrid .st-card.is-selected img');
      if (img) img.src = url;
      const v = byId('stVideo');
      if (v && !(S.preview && S.preview.url && S.previewKey === previewKey())) v.poster = url;
    }, delay === undefined ? 380 : delay);
  }
  function afterOptChange(applyNow) {
    save();
    updateOptsUI();
    updatePoster();
    refreshSelectedThumb(420);
    const p = previewKey();
    if (S.preview && S.previewKey !== p) setStatus('Settings changed — refreshing preview…');
    if (applyNow) { runPreview(false); } else { schedulePreview(650); }
  }

  /* ---------- interactions ---------- */
  function selectStyle(id) {
    if (!styleById(id)) return;
    if (S.styleId === id) { runPreview(true); return; }
    S.styleId = id; save();
    document.querySelectorAll('#stGrid .st-card').forEach(function (c) {
      const on = c.dataset.id === id;
      c.classList.toggle('is-selected', on);
      c.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    updateNow();
    updatePoster();
    refreshSelectedThumb(0);
    const img = document.querySelector('#stGrid .st-card.is-selected img');
    if (img) img.src = thumbUrl(current(), optsClean(), S.source === 'demo' && String(S.text || '').trim() ? String(S.text).trim() : null);
    runPreview(false);
  }
  function pickCategory(cat) {
    S.category = cat || 'All';
    updateCatsUI();
    const grid = byId('stGrid');
    if (grid) grid.scrollTop = 0;
  }
  function setDuration(d) {
    d = Number(d) || 6;
    if (S.duration === d) return;
    S.duration = d; save();
    updateDurUI();
    runPreview(false);
  }
  function setRatio(r) {
    r = r === '9:16' ? '9:16' : '16:9';
    if (S.ratio === r) return;
    S.ratio = r; save();
    updateRatioUI();
    updatePoster();
    if (S.preview && S.previewKey !== previewKey()) setStatus('Canvas changed to ' + ratioText() + ' — refreshing preview…');
    runPreview(false);
  }
  function setSource(src) {
    if (src !== 'demo' && src !== 'transcript') return;
    if (src === 'transcript' && !latest().available) return;
    if (S.source === src) return;
    S.source = src; save();
    updateSourceUI();
    updatePoster();
    refreshSelectedThumb(0);
    runPreview(false);
  }
  function setOpt(k, v) {
    if (v === undefined || v === null || v === '') delete S.opts[k];
    else S.opts[k] = (k === 'highlight' || k === 'base') ? String(v).toUpperCase() : String(v);
    afterOptChange(false);
  }
  function resetOpts() {
    if (!optsClean() && !Object.keys(S.opts || {}).length) return;
    S.opts = {};
    afterOptChange(true);
    RK.toast('info', 'Style reset', (current() || {}).name + ' is back to its preset look.');
  }
  function applyToCaptions() {
    const st = current(); if (!st) return;
    RK.formOf('captions').style = st.id;
    RK.formOf('captions').noAss = '';
    RK.saveForms();
    RK.toast('ok', 'Style sent to Captions', st.name + ' will add a styled ASS next time you run Captions.');
    location.hash = 'captions';
  }
  function scheduleOptsApply() {
    clearTimeout(optTimer);
    optTimer = setTimeout(function () { afterOptChange(true); }, 420);
  }
  async function browseVideo(btn) {
    const old = btn.innerHTML;
    btn.disabled = true; btn.innerHTML = RK.icon('refresh', 13, 'spin');
    try {
      const r = await RK.postJSON('/api/browse', { kind: 'file', title: 'Choose a video to preview on', start: S.video, filter_kind: 'video' });
      if (r.path) {
        S.video = r.path; save();
        const inp = byId('stVideoPath'); if (inp) inp.value = r.path;
        updateSourceUI();
        runPreview(true);
      }
    } catch (e) {
      RK.toast('err', 'Could not open the dialog', e.message || String(e));
    } finally {
      if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
    }
  }

  /* ---------- export / render ---------- */
  function renderExportBox() {
    const box = byId('stExportBox');
    if (!box) return;
    const info = S.exportInfo;
    if (!info) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    box.innerHTML = '<span class="st-export-ico">' + RK.icon('check', 13) + '</span>' +
      '<div class="st-export-copy"><strong>' + esc(info.name) + '</strong><span>' + esc(info.style_name) + ' · ' + info.cues + ' cues · <em>Rendered file</em></span></div>' +
      '<button type="button" class="link-btn" data-open="captions">' + RK.icon('folder', 13) + '<span>Captions folder</span></button>';
  }
  async function exportAss(btn) {
    if (S.exporting) return;
    S.exporting = true;
    const old = btn.innerHTML;
    btn.disabled = true; btn.innerHTML = RK.icon('refresh', 14, 'spin') + '<span>Exporting…</span>';
    try {
      const res = await RK.postJSON('/api/style/export', { style: S.styleId, opts: optsClean(), ratio: S.ratio });
      S.exportInfo = res;
      renderExportBox();
      RK.toast('ok', 'Styled ASS exported', res.name + ' · ' + res.cues + ' cues — burn it with Render full video.');
    } catch (e) {
      RK.toast('err', 'Export failed', e.message || String(e));
    } finally {
      S.exporting = false;
      if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
    }
  }
  function renderRenderBox() {
    const box = byId('stRenderBox');
    if (!box) return;
    const r = S.render;
    if (!r) { box.hidden = true; box.innerHTML = ''; return; }
    box.hidden = false;
    const running = r.status === 'running';
    const chip = running ? '<span class="status-chip s-running">Running</span>' :
      r.status === 'done' ? '<span class="status-chip s-done">Done</span>' :
      r.status === 'failed' ? '<span class="status-chip s-failed">Failed</span>' : '<span class="status-chip s-cancelled">Cancelled</span>';
    const lines = (r.lines || []).slice(-6);
    box.innerHTML = '<div class="st-render-head"><span class="st-render-title">' + RK.icon('render', 14) + ' Render full video</span>' + chip +
        (running ? '<button type="button" class="btn btn-stop btn-sm st-render-stop" data-studio="stop-render">' + RK.icon('stop', 12) + ' Stop</button>' : '') + '</div>' +
      (lines.length ? '<pre class="st-render-log">' + lines.map(function (l) { return esc(l); }).join('\n') + '</pre>' : (running ? '<div class="st-render-wait">Starting ffmpeg…</div>' : '')) +
      (r.status === 'done' ? '<div class="st-render-foot"><button type="button" class="link-btn" data-open="renders">' + RK.icon('folder', 13) + '<span>Open renders folder</span></button><span class="st-render-note">Rendered file — captions are burned in.</span></div>' : '');
  }
  function stopRenderPoll() {
    if (S.renderTimer) { clearInterval(S.renderTimer); S.renderTimer = null; }
  }
  async function pollRender() {
    const r = S.render;
    if (!r || !r.id) { stopRenderPoll(); return; }
    try {
      const d = await RK.getJSON('/api/job?id=' + encodeURIComponent(r.id) + '&since=' + (r.next || 0));
      if (S.render !== r) return;
      if (d.lines && d.lines.length) r.lines = (r.lines || []).concat(d.lines).slice(-120);
      if (d.next != null) r.next = d.next;
      r.status = d.status; r.duration = d.duration; r.returncode = d.returncode;
      if (d.status !== 'running') {
        stopRenderPoll();
        if (d.status === 'done') RK.toast('ok', 'Render finished', 'Captions burned into ' + RK.basename(S.video) + ' · ' + RK.fmtDuration(d.duration));
        else if (d.status === 'failed') RK.toast('err', 'Render failed', 'Exit ' + (d.returncode != null ? d.returncode : '?') + ' — see the output in Style Studio.');
        else RK.toast('info', 'Render cancelled', '');
      }
      renderRenderBox();
    } catch (e) { /* keep polling */ }
  }
  async function renderFull(btn) {
    const st = current(); if (!st) return;
    if (!S.video) { RK.toast('err', 'No clip selected', 'Choose the video you want to burn captions into.'); return; }
    const args = ['--input', S.video, '--style', st.id, '--ratio', S.ratio];
    const o = optsClean();
    if (o) {
      if (o.scale) args.push('--style-scale', o.scale);
      if (o.position) args.push('--style-position', o.position);
      if (o.highlight) args.push('--style-highlight', o.highlight);
      if (o.base) args.push('--style-base', o.base);
      if (o.font) args.push('--style-font', o.font);
    }
    const lt = latest();
    const useTranscript = S.source === 'transcript' && lt.available;
    if (!useTranscript) {
      args.push('--text', String(S.text || '').trim() || 'This is how we make every cut hit harder');
      args.push('--duration', String(Number(S.duration) || 6));
      args.push('--start', '0');
    }
    const old = btn.innerHTML;
    btn.disabled = true; btn.innerHTML = RK.icon('refresh', 14, 'spin') + '<span>Starting…</span>';
    try {
      const res = await RK.postJSON('/api/run', {
        tool: 'render', args: args,
        label: 'Style burn · ' + st.name + ' · ' + (RK.basename(S.video) || 'clip')
      });
      const job = res.job || {};
      S.render = { id: job.id, status: 'running', lines: [], next: 0 };
      renderRenderBox();
      stopRenderPoll();
      S.renderTimer = setInterval(pollRender, 650);
      pollRender();
      RK.toast('info', 'Render started', st.name + ' · burning into ' + (RK.basename(S.video) || 'clip'));
    } catch (e) {
      RK.toast('err', 'Could not start the render', e.message || String(e));
    } finally {
      if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
    }
  }
  async function stopRender() {
    const r = S.render;
    if (!r || r.status !== 'running') return;
    try { await RK.postJSON('/api/cancel', { id: r.id }); } catch (e) { /* ignore */ }
  }

  RK.afterRenderStyles = function () {
    syncMeta();
    updateNow();
    updateSourceUI();
    updateDurUI();
    updateRatioUI();
    updatePoster();
    const count = byId('stCount');
    if (count) count.textContent = filteredStyles().length + ' of ' + styles().length + ' styles';
    renderExportBox();
    const rbox = byId('stRenderBox');
    if (S.render) renderRenderBox(); else if (rbox) { rbox.hidden = true; rbox.innerHTML = ''; }
    if (S.render && S.render.status === 'running' && !S.renderTimer) S.renderTimer = setInterval(pollRender, 650);
    showPreviewState();
    restorePreviewStatus();
    const key = previewKey();
    if (S.video && S.previewKey !== key) setTimeout(function () { if (RK.state.view === 'styles') runPreview(false); }, 140);
  };

  /* ---------- delegated events (only for Style Studio controls) ---------- */
  document.addEventListener('click', function (ev) {
    const t = ev.target && ev.target.closest ? ev.target.closest('[data-studio]') : null;
    if (!t) {
      if (ev.target && ev.target.id === 'stVideo') {
        const v = ev.target;
        try { if (v.paused) { const p = v.play(); if (p && p.catch) p.catch(function () {}); } else v.pause(); } catch (e) { /* ignore */ }
      }
      return;
    }
    const act = t.dataset.studio;
    if (act === 'pick') { ev.preventDefault(); selectStyle(t.dataset.id); return; }
    if (act === 'preview') { ev.preventDefault(); runPreview(true); return; }
    if (act === 'dur') { ev.preventDefault(); setDuration(t.dataset.value); return; }
    if (act === 'ratio') { ev.preventDefault(); setRatio(t.dataset.value); return; }
    if (act === 'cat') { ev.preventDefault(); pickCategory(t.dataset.value); return; }
    if (act === 'source') { ev.preventDefault(); setSource(t.dataset.value); return; }
    if (act === 'pos') { ev.preventDefault(); setOpt('position', t.dataset.value); return; }
    if (act === 'case') { ev.preventDefault(); setOpt('upper', t.dataset.value); return; }
    if (act === 'swatch') { ev.preventDefault(); setOpt(t.dataset.opt, t.dataset.value); return; }
    if (act === 'opt-reset') { ev.preventDefault(); resetOpts(); return; }
    if (act === 'browse-video') { ev.preventDefault(); browseVideo(t); return; }
    if (act === 'export') { ev.preventDefault(); exportAss(t); return; }
    if (act === 'apply-captions') { ev.preventDefault(); applyToCaptions(); return; }
    if (act === 'render-full') { ev.preventDefault(); renderFull(t); return; }
    if (act === 'stop-render') { ev.preventDefault(); stopRender(); return; }
  });

  document.addEventListener('input', function (ev) {
    const t = ev.target;
    if (!t || !t.dataset) return;
    const f = t.dataset.studio;
    if (!f) return;
    if (f === 'query') {
      S.query = t.value;
      const grid = byId('stGrid'); if (grid) grid.innerHTML = galleryHTML();
      const count = byId('stCount'); if (count) count.textContent = filteredStyles().length + ' of ' + styles().length + ' styles';
    } else if (f === 'scale') {
      S.opts.scale = Number(t.value);
      const scv = byId('stScaleVal'); if (scv) scv.textContent = Number(t.value).toFixed(2) + '×';
      const note = byId('stOptNote'); if (note) note.hidden = !optsClean();
      const reset = byId('stResetOpts'); if (reset) reset.disabled = !optsClean();
      scheduleOptsApply();
    } else if (f === 'video') {
      S.video = t.value.trim(); save();
    } else if (f === 'text') {
      S.text = t.value; save();
      const note = byId('stOptNote'); if (note) note.hidden = !optsClean();
      refreshSelectedThumb(450);
      if (S.source === 'demo') schedulePreview(950);
    } else if (f === 'color') {
      const opt = t.dataset.opt; if (!opt) return;
      S.opts[opt] = String(t.value || '').toUpperCase();
      updateOptsUI();
      scheduleOptsApply();
    }
  });

  document.addEventListener('change', function (ev) {
    const t = ev.target;
    if (!t || !t.dataset) return;
    const f = t.dataset.studio;
    if (!f) return;
    if (f === 'video') {
      S.video = t.value.trim(); save();
      updateSourceUI();
      runPreview(true);
    } else if (f === 'font') {
      setOpt('font', t.value);
    } else if (f === 'color') {
      const opt = t.dataset.opt; if (!opt) return;
      S.opts[opt] = String(t.value || '').toUpperCase();
      afterOptChange(true);
    }
  });
})(window.RK);
