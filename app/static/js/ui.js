/* ResolveKit Studio — icons, escaping and HTML field builders */
window.RK = window.RK || {};
(function (RK) {
  'use strict';

  const ICONS = {
    overview: '<rect x="3.5" y="3.5" width="7" height="7" rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/>',
    captions: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 11.5h4M13.5 11.5h3.5M7 15h7"/>',
    textcut: '<path d="M4 7V5h16v2M9 19h6M12 5v14"/>',
    reframe: '<path d="M4 8V4h4M20 8V4h-4M4 16v4h4M20 16v4h-4"/><rect x="8.5" y="7" width="7" height="10" rx="1.8"/>',
    autocut: '<circle cx="6" cy="6.5" r="2.6"/><circle cx="6" cy="17.5" r="2.6"/><path d="M8.2 8.2 20 18M8.2 15.8 20 6"/>',
    scenes: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><path d="M7.5 4v16M16.5 4v16M3 9h4.5M3 15h4.5M16.5 9H21M16.5 15H21"/>',
    audiofx: '<path d="M4 10v4M8 7v10M12 4v16M16 8v8M20 10v4"/>',
    color: '<path d="M12 3.5s6.5 6.3 6.5 11a6.5 6.5 0 0 1-13 0c0-4.7 6.5-11 6.5-11z"/><path d="M9 14.5a3 3 0 0 0 3 3"/>',
    broll: '<rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9" r="1.6"/><path d="m4 17 5-5 4 4 2.5-2.5L20 17"/>',
    qc: '<path d="M12 3.5 5 6.2v5.3c0 4.2 2.8 7.4 7 9 4.2-1.6 7-4.8 7-9V6.2z"/><path d="m9 12 2.2 2.2L15.2 10"/>',
    render: '<rect x="3" y="4.5" width="18" height="12.5" rx="2.5"/><path d="m10 8.2 4.6 2.3L10 12.8zM8 20.5h8M12 17v3.5"/>',
    wizard: '<path d="M11 4l1.9 5.1L18 11l-5.1 1.9L11 18l-1.9-5.1L4 11l5.1-1.9z"/><path d="M19 3v4M17 5h4M18 16v3M16.5 17.5h3"/>',
    cleaner: '<path d="M4 14.5 6.2 6.8A2 2 0 0 1 8.1 5.3h7.8a2 2 0 0 1 1.9 1.5L20 14.5v3.2a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2z"/><path d="M4 14.5h16"/><circle cx="8" cy="17" r=".7"/><circle cx="11" cy="17" r=".7"/>',
    scripts: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="m7 9.5 3 2.5-3 2.5M12.5 15H17"/>',
    setup: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    play: '<path d="M8 5.3 19 12 8 18.7z" fill="currentColor"/>',
    stop: '<rect x="6.5" y="6.5" width="11" height="11" rx="2" fill="currentColor"/>',
    copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2.2"/><path d="M15.5 8.5V6.7a2.2 2.2 0 0 0-2.2-2.2H6.7a2.2 2.2 0 0 0-2.2 2.2v6.6a2.2 2.2 0 0 0 2.2 2.2h1.8"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7"/>',
    folder: '<path d="M3.5 7.2A2.2 2.2 0 0 1 5.7 5h3.6l2 2.2h6.9a2.2 2.2 0 0 1 2.2 2.2v7.4a2.2 2.2 0 0 1-2.2 2.2H5.7a2.2 2.2 0 0 1-2.2-2.2z"/>',
    file: '<path d="M7 3.5h6.5L18.5 8.5v10a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2v-13a2 2 0 0 1 2-2z"/><path d="M13.5 3.5v5h5"/>',
    search: '<circle cx="10.8" cy="10.8" r="6.6"/><path d="m16 16 4.4 4.4"/>',
    close: '<path d="m6 6 12 12M18 6 6 18"/>',
    chevronDown: '<path d="m6 9.5 6 6 6-6"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    arrowUpRight: '<path d="M7 17 17 7M9 7h8v8"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.6-4.3L4 8.5M4 4.5v4h4M4 13a8 8 0 0 0 14.6 4.3L20 15.5M20 19.5v-4h-4"/>',
    external: '<path d="M14 4h6v6M20 4l-9 9M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.6v.2"/>',
    alert: '<path d="M10.3 4.2 2.9 17a2 2 0 0 0 1.7 3h14.8a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z"/><path d="M12 9v5M12 17.2v.2"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5V12l3.2 2"/>',
    wand: '<path d="m4 20 11-11M13.5 5.5 18.5 10.5M15 4l.8 2.2L18 7l-2.2.8L15 10l-.8-2.2L12 7l2.2-.8zM19.5 13l.6 1.6 1.6.6-1.6.6-.6 1.6-.6-1.6-1.6-.6 1.6-.6z"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0M12 18v3M9 21h6"/>',
    crop: '<path d="M6.5 2.5v13a2 2 0 0 0 2 2h13M2.5 6.5h13a2 2 0 0 1 2 2v13"/>',
    sliders: '<path d="M4 7h9M17 7h3M4 17h3M11 17h9"/><circle cx="15" cy="7" r="2"/><circle cx="9" cy="17" r="2"/>',
    download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5M5 19.5h14"/>',
    code: '<path d="m8 8-4 4 4 4M16 8l4 4-4 4M13.5 5l-3 14"/>',
    layers: '<path d="m12 3.5 8.5 4.5-8.5 4.5L3.5 8z"/><path d="m3.5 12 8.5 4.5 8.5-4.5M3.5 16l8.5 4.5 8.5-4.5"/>',
    sparkles: '<path d="M10 3.5 12 9l5.5 2-5.5 2-2 5.5L8 13l-5.5-2L8 9z"/><path d="M19 3v4M17 5h4M19 15v4M17 17h4"/>',
    bolt: '<path d="M13 2.5 5 13.5h6l-1 8 8-11h-6z"/>',
    cpu: '<rect x="6.5" y="6.5" width="11" height="11" rx="2.2"/><rect x="9.8" y="9.8" width="4.4" height="4.4" rx="1"/><path d="M9.5 3v3.5M14.5 3v3.5M9.5 17.5V21M14.5 17.5V21M3 9.5h3.5M3 14.5h3.5M17.5 9.5H21M17.5 14.5H21"/>',
    history: '<path d="M8 6.5h12M8 12h12M8 17.5h12M4 6.5h.01M4 12h.01M4 17.5h.01"/>',
    trash: '<path d="M4 7h16M9.5 7V4.8h5V7M6.5 7l.9 12.2a2 2 0 0 0 2 1.8h5.2a2 2 0 0 0 2-1.8L17.5 7M10 11v6M14 11v6"/>',
    eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="2.8"/>',
    music: '<path d="M9 18V5.5l10-2V16"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    command: '<path d="M9 6V5.5A2.5 2.5 0 1 0 6.5 8H17.5A2.5 2.5 0 1 0 15 5.5V18.5A2.5 2.5 0 1 0 17.5 16H6.5A2.5 2.5 0 1 0 9 18.5z"/>',
    palette: '<path d="M12 3.5a8.5 8.5 0 1 0 0 17c1.5 0 2.4-.8 2.4-2 0-.6-.3-1-.3-1.6 0-.9.7-1.5 1.7-1.5h1.6a3.2 3.2 0 0 0 3.1-3.3c0-4.8-3.8-8.6-8.5-8.6z"/><circle cx="7.8" cy="11" r=".9"/><circle cx="10.8" cy="7.6" r=".9"/><circle cx="15" cy="8.2" r=".9"/>',
    captionsOn: '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M7 11.5h4M13.5 11.5h3.5M7 15h7"/>',
    frame: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M7.5 9.5h3M13.5 14.5h3"/>',
    phone: '<rect x="7" y="2.5" width="10" height="19" rx="2.6"/><path d="M10.5 18.5h3"/>',
    ramp: '<path d="M3 18.5c3.6 0 4.2-12 9-12s5.4 12 9 12"/><circle cx="3" cy="18.5" r="1.3" fill="currentColor" stroke="none"/><circle cx="12" cy="6.5" r="1.3" fill="currentColor" stroke="none"/><circle cx="21" cy="18.5" r="1.3" fill="currentColor" stroke="none"/>',
    target: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4.2"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/>',
    brush: '<path d="M18.8 3.4 20.6 5.2 11.6 14.2 9.8 12.4z"/><path d="M8.6 13.2c-1.8.3-2.9 1.6-3 3.4-.1 1-.6 1.8-1.7 2.4 2.9.8 6.3.1 7.1-2.4.4-1.3-.1-2.5-1-3.3z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    roto: '<circle cx="12" cy="8" r="3.3"/><path d="M5.2 20c.5-3.7 3.2-5.8 6.8-5.8s6.3 2.1 6.8 5.8"/><path d="M3.5 5.5h2M4.5 4.5v2" stroke-width="1.6"/>',
    help: '<circle cx="12" cy="12" r="9"/><path d="M9.4 9.2a2.7 2.7 0 1 1 4.2 2.2c-.9.7-1.6 1.2-1.6 2.4M12 17v.2"/>',
    heart: '<path d="M12 20.2S3.8 15.4 3.8 9.6A4.6 4.6 0 0 1 12 6.8a4.6 4.6 0 0 1 8.2 2.8c0 5.8-8.2 10.6-8.2 10.6z"/>',
    wand2: '<path d="m4 20 11-11M13.5 5.5 18.5 10.5M15 4l.8 2.2L18 7l-2.2.8L15 10l-.8-2.2L12 7l2.2-.8z"/>',
    monitor: '<rect x="3" y="4.5" width="18" height="12.5" rx="2.5"/><path d="M8 20.5h8M12 17v3.5"/>',
    scissors: '<circle cx="6" cy="6.5" r="2.6"/><circle cx="6" cy="17.5" r="2.6"/><path d="M8.2 8.2 20 18M8.2 15.8 20 6"/>',
    book: '<path d="M4 5.5A2.5 2.5 0 0 1 6.5 3H20v15.5H6.5A2.5 2.5 0 0 0 4 21z"/><path d="M4 18.5A2.5 2.5 0 0 1 6.5 16H20"/>',
    reel: '<circle cx="12" cy="12" r="8.6"/><circle cx="12" cy="12" r="2.2"/><path d="M12 3.4v16.2M3.4 12h17.2M5.9 5.9l12.2 12.2M18.1 5.9 5.9 18.1" stroke-width="1.2" opacity=".75"/><circle cx="12" cy="12" r="3.8" fill="none"/>',
  };

  RK.ICONS = ICONS;
  RK.icon = function (name, size, cls) {
    const body = ICONS[name] || ICONS.info;
    const s = size || 18;
    return '<svg class="' + (cls || '') + '" viewBox="0 0 24 24" width="' + s + '" height="' + s +
      '" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + '</svg>';
  };

  RK.esc = function (v) {
    return String(v == null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  };
  RK.attr = function (v) {
    return RK.esc(v).replace(/"/g, '&quot;').replace(/'/g, '&#39;');
  };
  /* Hide the user name in paths shown in the UI (privacy for screenshots and streams). */
  RK.maskHome = function (v) {
    if (v == null) return v;
    return String(v)
      .replace(/^([A-Za-z]:\\Users\\)[^\\]+/i, '$1<user>')
      .replace(/^\/(?:Users|home)\/[^/]+/i, '/<user>');
  };
  /* Shorten paths inside the suite folder to a relative path, mask the user name otherwise. */
  RK.shortPath = function (v) {
    if (v == null) return v;
    const s = String(v);
    const root = ((RK.state && RK.state.meta && RK.state.meta.suite_root) || '').replace(/[\\/]+$/, '');
    if (root) {
      const re = new RegExp(root.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?=[\\\\/]|$)[\\\\/]?', 'gi');
      if (s.search(re) !== -1) return s.replace(re, '') || '.';
      const parent = root.replace(/[\\/][^\\/]+$/, '');
      if (parent && parent !== root) {
        const up = new RegExp(parent.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '(?=[\\\\/]|$)[\\\\/]?', 'gi');
        if (s.search(up) !== -1) return '..\\' + s.replace(up, '');
      }
    }
    return RK.maskHome(s);
  };
  RK.esc = (function (orig) {
    return function (v) { return orig(v); };
  })(RK.esc);

  /* ---------- Form state accessors (view = current page id) ---------- */
  RK.fv = function (view, id, fallback) {
    const f = (RK.state && RK.state.forms && RK.state.forms[view]) || {};
    const v = f[id];
    return v === undefined || v === null ? (fallback === undefined ? '' : fallback) : String(v);
  };
  RK.fc = function (view, id) {
    const v = RK.fv(view, id);
    return v === '1' || v === 'true' || v === 'on';
  };
  RK.formOf = function (view) {
    RK.state.forms[view] = RK.state.forms[view] || {};
    return RK.state.forms[view];
  };

  let uid = 0;
  RK.fieldId = function (id) { return 'f-' + String(id).replace(/[^a-zA-Z0-9_-]/g, '_'); };

  /* ---------- Simple / Advanced mode ---------- */
  RK.MODE_KEY = 'rk_mode_v1';
  RK.getMode = function () {
    try { return localStorage.getItem(RK.MODE_KEY) === 'advanced' ? 'advanced' : 'simple'; }
    catch (e) { return 'simple'; }
  };
  RK.isAdvanced = function () {
    return (document.documentElement.dataset.mode || 'simple') === 'advanced';
  };
  RK.applyMode = function (mode) {
    mode = mode === 'advanced' ? 'advanced' : 'simple';
    document.documentElement.dataset.mode = mode;
    try { localStorage.setItem(RK.MODE_KEY, mode); } catch (e) { /* ignore */ }
    document.querySelectorAll('[data-action="set-mode"]').forEach(function (b) {
      const on = b.dataset.mode === mode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
    return mode;
  };
  /* Class string for a form field; adds rk-adv when the field is for Advanced mode only. */
  RK.advCls = function (o, base) {
    return (base || 'field') + ((o && o.span) ? ' span-2' : '') + ((o && o.adv) ? ' rk-adv' : '');
  };
  /* Small "What's this?" hint bubble. */
  RK.help = function (text) {
    return '<span class="rk-help" tabindex="0" role="note" aria-label="' + RK.attr(text) + '" title="' + RK.attr(text) + '">?</span>';
  };

  /* ---------- Field builders ---------- */
  RK.labelHTML = function (id, label, required) {
    return '<label class="field-label" for="' + RK.attr(RK.fieldId(id)) + '">' + label +
      (required ? '<span class="req">*</span>' : '') + '</label>';
  };

  RK.pathField = function (view, o) {
    const id = o.id;
    const kind = o.kind || 'file';
    const filter = o.filter || 'any';
    const value = RK.fv(view, id, o.value || '');
    const badge = o.badge ? '<span class="badge badge-studio">' + o.badge + '</span>' : '';
    const chips = o.chips ? RK.chipsHTML(o.chips, id) : '';
    return '<div class="' + RK.advCls(o) + '">' +
      '<div class="field-head">' + RK.labelHTML(id, o.label, o.required) + badge + '</div>' +
      '<div class="path-box">' +
        '<span class="path-ico">' + RK.icon(kind === 'folder' ? 'folder' : 'file', 15) + '</span>' +
        '<input id="' + RK.fieldId(id) + '" class="path-input" type="text" data-field="' + RK.attr(id) + '" value="' + RK.attr(value) +
          '" placeholder="' + RK.attr(o.placeholder || '') + '" spellcheck="false" autocomplete="off"' +
          (o.required ? ' data-required="1"' : '') + '>' +
        '<button type="button" class="btn-browse" data-action="browse" data-target="' + RK.attr(id) + '" data-browse-kind="' + kind +
          '" data-filter="' + RK.attr(filter) + '" data-title="' + RK.attr(o.browseTitle || ('Choose ' + o.label.toLowerCase())) + '">' +
          RK.icon('folder', 13) + (kind === 'folder' ? 'Folder' : 'Browse') + '</button>' +
      '</div>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
      chips +
    '</div>';
  };

  RK.textField = function (view, o) {
    const id = o.id;
    const value = RK.fv(view, id, o.value || '');
    return '<div class="' + RK.advCls(o) + '">' +
      '<div class="field-head">' + RK.labelHTML(id, o.label, o.required) + (o.badge ? '<span class="badge badge-studio">' + o.badge + '</span>' : '') + '</div>' +
      '<input id="' + RK.fieldId(id) + '" class="input ' + (o.mono ? 'mono' : '') + '" type="text" data-field="' + RK.attr(id) + '" value="' + RK.attr(value) +
        '" placeholder="' + RK.attr(o.placeholder || '') + '" spellcheck="false" autocomplete="off"' + (o.required ? ' data-required="1"' : '') +
        (o.maxlength ? ' maxlength="' + o.maxlength + '"' : '') + '>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
      (o.chips ? RK.chipsHTML(o.chips, id) : '') +
    '</div>';
  };

  RK.numField = function (view, o) {
    const id = o.id;
    const value = RK.fv(view, id, o.value || '');
    return '<div class="' + RK.advCls(o) + '">' +
      '<div class="field-head">' + RK.labelHTML(id, o.label) + (o.badge ? '<span class="badge badge-studio">' + o.badge + '</span>' : '') + '</div>' +
      '<input id="' + RK.fieldId(id) + '" class="input" type="number" inputmode="decimal" data-field="' + RK.attr(id) + '" value="' + RK.attr(value) +
        '" placeholder="' + RK.attr(o.placeholder || '') + '"' + (o.step ? ' step="' + o.step + '"' : '') + (o.min !== undefined ? ' min="' + o.min + '"' : '') +
        (o.max !== undefined ? ' max="' + o.max + '"' : '') + '>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
    '</div>';
  };

  RK.selectField = function (view, o) {
    const id = o.id;
    const cur = RK.fv(view, id, o.value || '');
    let opts = '';
    (o.options || []).forEach(function (op) {
      opts += '<option value="' + RK.attr(op.value) + '"' + (String(op.value) === String(cur) ? ' selected' : '') + '>' + RK.esc(op.label) + '</option>';
    });
    return '<div class="' + RK.advCls(o) + '">' +
      '<div class="field-head">' + RK.labelHTML(id, o.label) + (o.badge ? '<span class="badge badge-studio">' + o.badge + '</span>' : '') + '</div>' +
      '<select id="' + RK.fieldId(id) + '" class="input" data-field="' + RK.attr(id) + '">' + opts + '</select>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
    '</div>';
  };

  RK.segField = function (view, o) {
    const id = o.id;
    const cur = RK.fv(view, id, o.value || (o.options && o.options[0] ? o.options[0].value : ''));
    let btns = '';
    (o.options || []).forEach(function (op) {
      const active = String(op.value) === String(cur);
      btns += '<button type="button" class="seg-btn' + (active ? ' is-active' : '') + '" data-action="set-value" data-target="' + RK.attr(id) +
        '" data-value="' + RK.attr(op.value) + '" role="tab" aria-selected="' + (active ? 'true' : 'false') + '">' +
        (op.icon ? RK.icon(op.icon, 14) : '') + (op.label || op.value) + '</button>';
    });
    return '<div class="' + RK.advCls(o) + '">' +
      '<div class="field-head">' + RK.labelHTML(id, o.label) + (o.badge ? '<span class="badge badge-studio">' + o.badge + '</span>' : '') + '</div>' +
      '<div class="seg ' + (o.wide ? 'seg-wide' : '') + '" role="tablist" aria-label="' + RK.attr(o.label) + '">' + btns + '</div>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
    '</div>';
  };

  RK.choiceField = function (view, o) {
    const id = o.id;
    const cur = RK.fv(view, id, o.value || (o.options && o.options[0] ? o.options[0].value : ''));
    let btns = '';
    (o.options || []).forEach(function (op) {
      const active = String(op.value) === String(cur);
      btns += '<button type="button" class="choice-btn' + (active ? ' is-active' : '') + '" data-action="set-value" data-target="' + RK.attr(id) +
        '" data-value="' + RK.attr(op.value) + '" aria-pressed="' + (active ? 'true' : 'false') + '">' +
        '<span class="choice-check">' + RK.icon('check', 10) + '</span>' +
        '<span class="choice-ico">' + RK.icon(op.icon || 'bolt', 18) + '</span>' +
        '<span class="choice-title">' + op.title + '</span>' +
        '<span class="choice-sub">' + (op.sub || '') + '</span>' +
      '</button>';
    });
    return '<div class="' + RK.advCls(o) + '">' +
      (o.label ? '<div class="field-head">' + RK.labelHTML(id, o.label) + '</div>' : '') +
      '<div class="choice-grid cols-' + (o.cols || 4) + '">' + btns + '</div>' +
      (o.hint ? '<div class="field-hint">' + o.hint + '</div>' : '') +
    '</div>';
  };

  RK.toggleRow = function (view, o) {
    const id = o.id;
    const on = RK.fc(view, id);
    return '<label class="toggle-row' + (o.adv ? ' rk-adv' : '') + '">' +
      '<span class="toggle-copy"><span class="toggle-title">' + o.title +
        (o.badge ? '<span class="badge ' + (o.badgeCls || 'badge-studio') + '">' + o.badge + '</span>' : '') + '</span>' +
        '<span class="toggle-hint">' + (o.hint || '') + '</span></span>' +
      '<input class="toggle-input" type="checkbox" data-field="' + RK.attr(id) + '" data-checkbox="1"' + (on ? ' checked' : '') + '>' +
      '<span class="switch" aria-hidden="true"></span>' +
    '</label>';
  };

  RK.stageGrid = function (view, items) {
    let html = '<div class="stage-grid">';
    items.forEach(function (it) {
      const on = RK.fc(view, 'stage-' + it.key);
      html += '<label class="stage-card">' +
        '<input class="stage-input" type="checkbox" data-field="stage-' + RK.attr(it.key) + '" data-checkbox="1"' + (on ? ' checked' : '') + '>' +
        '<span class="stage-check">' + RK.icon('check', 11) + '</span>' +
        '<span class="stage-ico">' + RK.icon(it.icon, 15) + '</span>' +
        '<span class="stage-name">' + it.name + '</span>' +
        '<span class="stage-sub">' + it.sub + '</span>' +
      '</label>';
    });
    return html + '</div>';
  };

  RK.details = function (title, inner, open, adv) {
    return '<details class="advanced' + (adv ? ' rk-adv' : '') + '"' + (open ? ' open' : '') + '>' +
      '<summary>' + RK.icon('sliders', 15) + title + '<span class="adv-chev">' + RK.icon('chevronDown', 15) + '</span></summary>' +
      '<div class="advanced-body">' + inner + '</div>' +
    '</details>';
  };

  RK.tabsBar = function (page, tabs, active) {
    let btns = '';
    tabs.forEach(function (t) {
      const on = t.key === active;
      btns += '<button type="button" class="seg-btn' + (on ? ' is-active' : '') + '" data-action="set-tab" data-page="' + RK.attr(page) +
        '" data-tab="' + RK.attr(t.key) + '" role="tab" aria-selected="' + (on ? 'true' : 'false') + '">' +
        (t.icon ? RK.icon(t.icon, 14) : '') + t.label + '</button>';
    });
    return '<div class="seg seg-wide" role="tablist" aria-label="Mode">' + btns + '</div>';
  };

  RK.note = function (type, html, iconName) {
    const cls = type ? ' ' + type : '';
    const ico = iconName || (type === 'warn' || type === 'danger' ? 'alert' : 'info');
    return '<div class="note-banner' + cls + '">' + RK.icon(ico, 16) + '<div>' + html + '</div></div>';
  };

  RK.chipsHTML = function (kind, targetId) {
    return '<div class="chips" data-chips="' + RK.attr(kind) + '" data-chips-target="' + RK.attr(targetId) + '">' +
      '<span class="chips-label">Finding files…</span></div>';
  };

  RK.modelCached = function (name) {
    const list = (RK.state.meta && RK.state.meta.models_cached) || [];
    return list.some(function (m) { return String(m).toLowerCase().indexOf(String(name).toLowerCase()) !== -1; });
  };

  RK.modelSelect = function (view, o) {
    const meta = RK.state.meta || {};
    const defModel = (meta.config && meta.config.whisper_model) || 'large-v3';
    const cur = RK.fv(view, o.id, '');
    let options;
    if (RK.isAdvanced()) {
      options = [{ value: '', label: 'Config default (' + defModel + ')' }];
      ['tiny', 'base', 'small', 'medium', 'large-v3'].forEach(function (m) {
        options.push({ value: m, label: m + (RK.modelCached(m) ? ' · cached' : '') });
      });
    } else {
      /* Plain-language accuracy choice: Best = config model (large-v3), Quick = small (~0.5 GB). */
      options = [
        { value: '', label: 'Best — most accurate (~3 GB, one-time)' + (RK.modelCached(defModel) ? ' · downloaded' : '') },
        { value: 'small', label: 'Quick — faster, lighter (~0.5 GB)' + (RK.modelCached('small') ? ' · downloaded' : '') }
      ];
      if (cur && cur !== 'small' && cur !== defModel) options.push({ value: cur, label: 'Custom — ' + cur });
    }
    const hint = RK.isAdvanced()
      ? (o.hint || 'Bigger = more accurate, slower. Cached models run fully offline.')
      : 'Best gives the cleanest subtitles. Quick is faster and uses far less disk.';
    return RK.selectField(view, Object.assign({}, o, { options: options, hint: hint }));
  };

  RK.sectionLabel = function (text) {
    return '<div class="form-section-label">' + text + '</div>';
  };

  /* formatting helpers */
  RK.fmtDuration = function (sec) {
    sec = Math.max(0, Math.round(Number(sec) || 0));
    if (sec < 60) return sec + 's';
    const m = Math.floor(sec / 60), s = sec % 60;
    if (m < 60) return m + 'm ' + (s < 10 ? '0' : '') + s + 's';
    const h = Math.floor(m / 60);
    return h + 'h ' + (m % 60) + 'm';
  };
  RK.basename = function (p) {
    p = String(p || '').replace(/[\\/]+$/, '');
    const parts = p.split(/[\\/]/);
    return parts[parts.length - 1] || p;
  };
  RK.fmtTime = function (epoch) {
    try {
      const d = new Date(epoch * 1000);
      return d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    } catch (e) { return ''; }
  };
})(window.RK);
