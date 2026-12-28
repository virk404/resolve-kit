/* ResolveKit Studio — core state, rendering and run-panel logic */
(function (RK) {
  'use strict';

  const FORMS_KEY = 'rk_studio_forms_v1';

  RK.state = {
    view: 'overview',
    meta: null,
    disk: null,
    jobs: [],
    forms: {},
    savedForms: {},
    suggest: {},
    jobEntries: {},
    pageJob: {},
    drawerOpen: false,
    paletteOpen: false,
    palette: { all: [], items: [], index: 0 },
    redeploying: false,
    showDetails: false,
    tickBusy: false,
    pollTimer: null
  };

  /* ---------- tiny utils ---------- */
  RK.getJSON = async function (url) {
    const res = await fetch(url, { cache: 'no-store' });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
    return data;
  };
  RK.postJSON = async function (url, body) {
    const res = await fetch(url, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
    let data = {};
    try { data = await res.json(); } catch (e) { data = {}; }
    if (!res.ok) throw new Error(data.error || ('HTTP ' + res.status));
    return data;
  };
  RK.copyText = function (text) {
    function legacyCopy() {
      return new Promise(function (resolve, reject) {
        try {
          const ta = document.createElement('textarea');
          ta.value = text; ta.setAttribute('readonly', '');
          ta.style.position = 'fixed'; ta.style.top = '-1000px'; ta.style.left = '0'; ta.style.opacity = '0';
          document.body.appendChild(ta); ta.select();
          const ok = document.execCommand('copy');
          ta.remove();
          if (ok) resolve(); else reject(new Error('Clipboard is blocked by the browser.'));
        } catch (e) { reject(e); }
      });
    }
    // Clipboard API needs a focused page; if the browser refuses, fall back to execCommand.
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).catch(legacyCopy);
    return legacyCopy();
  };

  /* ---------- page registry ---------- */
  function pageDefs() {
    const out = {};
    Object.keys(RK.customDefs || {}).forEach(function (k) { out[k] = RK.customDefs[k]; });
    Object.keys(RK.toolDefs || {}).forEach(function (k) { out[k] = RK.toolDefs[k]; });
    return out;
  }
  RK.pageDefs = pageDefs;
  RK.pageDef = function (id) { return pageDefs()[id] || null; };
  RK.pageForTool = function (tool) {
    if (!tool) return 'overview';
    if (tool === 'clean') return 'cleaner';
    if (tool === 'ramp') return 'editmachine';
    if (tool === 'roto') return 'rotoscope';
    if (tool === 'download_model') return 'setup';
    const defs = RK.toolDefs || {};
    const keys = Object.keys(defs);
    for (let i = 0; i < keys.length; i++) if (defs[keys[i]].tool === tool) return keys[i];
    return 'overview';
  };
  RK.pageForJob = function (job) { return RK.pageForTool(job && job.tool); };

  /* ---------- persisted form state ---------- */
  RK.saveForms = function () {
    try { localStorage.setItem(FORMS_KEY, JSON.stringify(RK.state.forms)); } catch (e) { /* ignore */ }
  };
  RK.loadSavedForms = function () {
    try {
      const raw = localStorage.getItem(FORMS_KEY);
      const data = raw ? JSON.parse(raw) : {};
      RK.state.savedForms = data && typeof data === 'object' ? data : {};
    } catch (e) { RK.state.savedForms = {}; }
  };
  RK.applyFormDefaults = function () {
    const defs = pageDefs();
    const forms = {};
    Object.keys(defs).forEach(function (id) {
      const def = defs[id];
      let d = {};
      try { d = typeof def.defaults === 'function' ? def.defaults(RK.state.meta) : (def.defaults || {}); } catch (e) { d = {}; }
      const base = JSON.parse(JSON.stringify(d || {}));
      const saved = RK.state.savedForms[id] || {};
      Object.keys(saved).forEach(function (k) {
        if (saved[k] !== undefined && saved[k] !== null) base[k] = saved[k];
      });
      forms[id] = base;
    });
    RK.state.forms = forms;
  };

  /* ---------- command building ---------- */
  function quoteArg(a) {
    a = String(a == null ? '' : a);
    if (a === '') return '""';
    if (/[\s"&|<>^()]/.test(a)) return '"' + a.replace(/"/g, '\\"') + '"';
    return a;
  }
  RK.cmdFor = function (tool, args) {
    args = args || [];
    return 'python cli\\' + tool + '.py' + (args.length ? ' ' + args.map(quoteArg).join(' ') : '');
  };
  RK.cleanOutputsFromArgs = function (args) {
    args = args || [];
    const out = [];
    const model = args.indexOf('--models') !== -1;
    const tests = args.indexOf('--tests') !== -1;
    const hasState = args.some(function (a) {
      return a.indexOf('--') === 0 && ['--models', '--older-than', '--dry-run', '--yes', '--tests', '--all', '--state'].indexOf(a) === -1;
    }) || args.indexOf('--state') !== -1;
    if (hasState) out.push({ label: 'State folder', target: 'state', icon: 'folder' });
    if (tests) out.push({ label: 'Test media', target: 'tests', icon: 'clip' in RK.ICONS ? 'clip' : 'folder' });
    if (model) out.push({ label: 'Whisper models', target: 'models', icon: 'cpu' });
    return out;
  };
  RK.cleanerSpec = function () {
    const disk = RK.state.disk;
    const clean = RK.clean;
    const mode = clean.mode || 'report';
    const args = [];
    let valid = true, msg = '', field = null;
    if (mode !== 'report') {
      const selectedCats = [];
      Object.keys(clean.sel || {}).forEach(function (k) {
        if (!clean.sel[k]) return;
        const c = disk && disk.categories.filter(function (x) { return x.key === k; })[0];
        if (disk && (!c || !c.bytes)) return;
        selectedCats.push(k);
      });
      selectedCats.forEach(function (k) { args.push('--' + k); });
      const models = Object.keys(clean.models || {}).filter(function (n) {
        if (!clean.models[n]) return false;
        if (!disk) return true;
        return !!disk.models.filter(function (m) { return m.name === n; })[0];
      });
      if (models.length) args.push('--models');
      const older = String(clean.older || '').trim();
      if (older) {
        if (!isFinite(Number(older)) || Number(older) <= 0) {
          valid = false; msg = '“Older than” must be a positive number of days.'; field = 'cleanOlder';
        } else {
          args.push('--older-than', older);
        }
      }
      if (!selectedCats.length && !models.length && valid) {
        valid = false; msg = mode === 'preview' ? 'Select at least one category or model to preview.' : 'Select at least one category or model to delete.';
      }
      if (mode === 'preview') args.push('--dry-run');
      if (mode === 'delete') args.push('--yes');
      if (valid && args.indexOf('--dry-run') === -1 && args.indexOf('--yes') === -1) valid = false;
    }
    const runLabel = mode === 'report' ? 'Scan footprint' : mode === 'preview' ? 'Preview deletion' : 'Delete selected';
    const label = mode === 'report' ? 'Free up space · footprint report' : mode === 'preview' ? 'Free up space · preview deletion' : 'Free up space · delete selected';
    return {
      tool: 'clean', args: args, valid: valid, msg: msg, field: field, label: label, runLabel: runLabel,
      danger: mode === 'delete', readyHint: 'Report only — nothing is deleted.'
    };
  };
  RK.buildSpec = function (view) {
    if (view === 'clean' || view === 'cleaner') return RK.cleanerSpec();
    const def = RK.pageDef(view);
    if (!def || !def.tool) return null;
    let args = [], valid = true, msg = '', field = null;
    try { args = def.args(view) || []; } catch (e) { args = []; }
    try {
      const v = def.validate(view) || { ok: true };
      valid = v.ok !== false; msg = v.msg || ''; field = v.field || null;
    } catch (e) { valid = false; msg = 'Could not validate the form.'; }
    let label = def.title;
    try { label = def.label(view) || def.title; } catch (e2) { /* ignore */ }
    return {
      tool: def.tool, args: args, valid: valid, msg: msg, field: field, label: label,
      runLabel: def.runLabel || ('Run ' + def.title), danger: false,
      readyHint: def.readyHint || 'Press Run to start.'
    };
  };

  /* ---------- hero + run card ---------- */
  function toolHero(view, def) {
    return '<section class="page-hero">' +
      '<div class="hero-icon">' + RK.icon(def.icon, 27) + '</div>' +
      '<div class="hero-copy"><div class="eyebrow">' + RK.esc(def.eyebrow || def.group || '') + '</div>' +
      '<h1>' + RK.esc(def.heading || def.title) + '</h1><p>' + (def.blurb || '') + '</p>' +
      '<div class="hero-tags">' + (def.tags || []).map(function (t) { return '<span class="badge">' + RK.esc(t) + '</span>'; }).join('') + '</div></div>' +
    '</section>';
  }
  RK.toolHero = toolHero;

  RK.runCardHTML = function (view, def, extra) {
    return '<aside class="panel run-card" id="runCard" data-run-page="' + RK.attr(view) + '">' +
      '<div class="run-head">' +
        '<div><div class="eyebrow">Ready when you are</div><h2 class="run-title">' + RK.esc(def.runLabel || ('Run ' + def.title)) + '</h2></div>' +
        '<button type="button" class="icon-btn" data-action="reset-form" title="Reset this form" aria-label="Reset form">' + RK.icon('refresh', 15) + '</button>' +
      '</div>' +
      (extra || '') +
      '<div class="cmd-preview" aria-label="Command preview"><span class="cmd-prompt">›</span><code id="cmdPreview"></code></div>' +
      '<div class="run-actions">' +
        '<button type="button" class="btn btn-primary btn-lg" id="runBtn" data-action="run">' + RK.icon('play', 16) + '<span>Run</span></button>' +
        '<button type="button" class="btn btn-stop btn-lg" id="stopBtn" data-action="stop" hidden>' + RK.icon('stop', 15) + '<span>Stop</span></button>' +
        '<button type="button" class="icon-btn" data-action="copy-cmd" title="Copy command" aria-label="Copy command">' + RK.icon('copy', 16) + '</button>' +
      '</div>' +
      '<div class="run-meta" id="runMeta"></div>' +
      '<div class="friendly-error" id="friendlyError" hidden></div>' +
      '<div class="console-shell" id="consoleShell">' +
        '<div class="console-bar"><span class="console-dots"><i></i><i></i><i></i></span><span class="console-title">Live output</span>' +
        '<span class="job-pill" id="jobPill"><span class="job-dot"></span><span id="jobPillText">Idle</span></span>' +
        '<button type="button" class="console-copy" data-action="copy-console" title="Copy console output" aria-label="Copy console output">' + RK.icon('copy', 13) + '</button></div>' +
        '<pre class="console" id="console" tabindex="0"><span class="console-empty">Press Run to start. Output from the tool appears here live.</span></pre>' +
      '</div>' +
      '<div class="console-reveal"><button type="button" class="text-btn" id="toggleDetailsBtn" data-action="toggle-console" hidden>' + RK.icon('code', 13) + '<span>Show details</span></button></div>' +
      '<div class="result-links" id="resultLinks"></div>' +
    '</aside>';
  };

  function hasAdvFields(html) { return /class="[^"]*\brk-adv\b/.test(String(html || '')); }
  RK.advMoreBtn = function (html) {
    if (!hasAdvFields(html) || RK.isAdvanced()) return '';
    return '<div class="adv-more"><button type="button" class="btn btn-ghost btn-sm adv-more-btn" data-action="toggle-adv">' +
      RK.icon('sliders', 14) + '<span>More options (advanced)</span></button></div>';
  };

  RK.renderToolPage = function (view, def) {
    const formHtml = def.form(view);
    return '<div class="page">' + toolHero(view, def) +
      '<div class="tool-layout">' +
        '<div class="tool-form-col"><section class="panel form-card">' +
          '<div class="panel-head"><div><div class="eyebrow">Configure</div><h2>' + RK.esc(def.formTitle || def.title) + '</h2><p>' + (def.formDesc || '') + '</p></div></div>' +
          '<div class="form-body">' + formHtml + RK.advMoreBtn(formHtml) + '</div>' +
        '</section></div>' +
        RK.runCardHTML(view, def) +
      '</div>' +
    '</div>';
  };

  /* ---------- job entries ---------- */
  RK.ensureEntry = function (job, page) {
    const state = RK.state;
    let e = state.jobEntries[job.id];
    if (!e) {
      e = state.jobEntries[job.id] = {
        id: job.id, tool: job.tool, label: job.label || job.tool, status: job.status || 'running',
        returncode: job.returncode === undefined ? null : job.returncode,
        started: job.started || (Date.now() / 1000), ended: job.ended || null, duration: job.duration || 0,
        args: job.args || null, lines: [], next: job.next || 0, outputs: null,
        page: page || RK.pageForTool(job.tool), cancelling: false
      };
    } else {
      e.status = job.status || e.status;
      if (job.duration != null) e.duration = job.duration;
      if (job.started != null) e.started = job.started;
      if (job.ended != null) e.ended = job.ended;
      if (job.args) e.args = job.args;
      if (e.cancelling && e.status !== 'running') e.cancelling = false;
    }
    return e;
  };
  RK.ensureOutputs = function (entry) {
    if (!entry || entry.outputs) return entry && entry.outputs;
    let outs = [];
    if (entry.tool === 'clean') outs = RK.cleanOutputsFromArgs(entry.args || []);
    else {
      const def = RK.pageDef(entry.page || RK.pageForTool(entry.tool));
      if (def && def.outputs) { try { outs = def.outputs(entry.args || []) || []; } catch (e) { outs = []; } }
    }
    entry.outputs = outs;
    return outs;
  };

  /* ---------- run panel ---------- */
  function statusName(s) {
    return { running: 'Running', done: 'Done', failed: 'Failed', cancelled: 'Cancelled' }[s] || 'Idle';
  }
  RK.elapsedText = function (started) {
    return RK.fmtDuration(Math.max(0, Date.now() / 1000 - Number(started || 0)));
  };
  function lineClass(t) {
    const s = String(t || '');
    if (/^=+$/.test(s.trim())) return 'ln-dim';
    if (/(traceback|error|exception|failed|not found|no such file|cannot|can't|could not)/i.test(s)) return 'ln-err';
    if (/\b(warn|warning|skipped|skip|unavailable|not reachable|no timeline)\b/i.test(s)) return 'ln-warn';
    if (/^\[[a-z]+\]/i.test(s.trim()) || s.indexOf('resolve-kit') !== -1) return 'ln-kit';
    if (/^(ok|done|saved|wrote|rendered|added|imported|placed)\b/i.test(s.trim())) return 'ln-ok';
    if (/^(->|\u2192|output|result|report|edl|srt|path)\b/i.test(s.trim())) return 'ln-ok';
    return '';
  }
  RK.lineClass = lineClass;

  function renderConsole(entry, view) {
    const el = document.getElementById('console');
    if (!el) return;
    const key = !entry ? 'empty' : (entry.id + ':' + entry.lines.length + ':' + entry.status);
    if (el.dataset.renderKey === key && el.dataset.page === view) return;
    const first = !el.dataset.renderKey || el.dataset.page !== view;
    const nearBottom = first || (el.scrollHeight - el.scrollTop - el.clientHeight < 90);
    const prevScroll = el.scrollTop;
    let html = '';
    if (!entry) {
      html = '<span class="console-empty">Press Run to start. Output from the tool appears here live.</span>';
    } else if (!entry.lines.length) {
      html = entry.status === 'running'
        ? '<span class="console-empty">Starting… waiting for output.</span>'
        : '<span class="console-empty">No output was produced.</span>';
    } else {
      const all = entry.lines;
      const lines = all.length > 1600 ? all.slice(-1600) : all;
      if (all.length > 1600) html += '<span class="ln ln-dim">… ' + (all.length - 1600) + ' earlier lines trimmed …</span>';
      lines.forEach(function (t) {
        const cls = lineClass(t);
        html += '<span class="ln' + (cls ? ' ' + cls : '') + '">' + (RK.esc(t) || ' ') + '</span>';
      });
    }
    el.dataset.renderKey = key;
    el.dataset.page = view;
    el.innerHTML = html;
    el.scrollTop = nearBottom ? el.scrollHeight : prevScroll;
  }

  function renderResultLinks(entry) {
    const box = document.getElementById('resultLinks');
    if (!box) return;
    if (!entry || entry.status !== 'done') { box.innerHTML = ''; return; }
    const outs = RK.ensureOutputs(entry) || [];
    if (!outs.length) { box.innerHTML = ''; return; }
    box.innerHTML = outs.map(function (o) {
      return '<button type="button" class="link-btn" data-action="open" data-open="' + RK.attr(o.target) + '">' +
        RK.icon(o.icon || 'folder', 13) + '<span>' + RK.esc(o.label) + '</span>' + RK.icon('arrowUpRight', 11, 'link-arrow') + '</button>';
    }).join('');
  }

  /* Plain-language explanations for the most common failures. */
  const FRIENDLY_ERRORS = [
    { re: /(ffmpeg|ffprobe).{0,40}(not found|not recognized|no such file)|'ffmpeg' is not recognized|FileNotFoundError.{0,40}ffmpeg/i,
      title: 'The video engine (ffmpeg) is missing',
      body: 'ResolveKit needs ffmpeg to read and write video. Open Setup & Help, then run Setup.cmd again so it can install ffmpeg for you.' },
    { re: /no module named ['"]?(faster_whisper|ctranslate2|librosa|cv2)|faster[-_]whisper.{0,30}(missing|not installed)/i,
      title: 'A required package is not installed',
      body: 'Run Setup.cmd from the ResolveKit folder again — it installs the missing pieces. Cached models and your settings stay as they are.' },
    { re: /LocalEntryNotFound|huggingface\.co|snapshot_download|model.{0,40}(not downloaded|isn't downloaded|not cached|not found)|Unable to open.{0,30}model/i,
      title: 'The speech model is not downloaded yet',
      body: 'Open Setup & Help and press “Download speech model now” (about 3 GB, one time). After that, captions run fully offline.' },
    { re: /no timeline open|no (active )?timeline|timeline.{0,20}not open/i,
      title: 'No Resolve timeline is open',
      body: 'Open your project and timeline in DaVinci Resolve and try again. On Resolve free, use Batch → Resolve menu scripts inside Resolve.' },
    { re: /resolve.{0,40}(not running|is closed|not reachable|not connected)|could not connect.{0,30}resolve|Studio only/i,
      title: 'DaVinci Resolve is not open (or this step is Studio-only)',
      body: 'Open DaVinci Resolve and try again. On Resolve free, use the menu scripts inside Resolve (Batch → Resolve menu scripts).' },
    { re: /no speech|no (voice|audio).{0,20}(found|detected)|empty transcript|0 segments|nothing to transcribe|no segments/i,
      title: 'No speech was found in that clip',
      body: 'Check the clip actually has people talking in it (not just music), then try again.' },
    { re: /permissionerror|access is denied|winerror 5|being used by another process/i,
      title: 'Windows blocked access to a file',
      body: 'Close the file if it is open in another app (or Resolve), or pick a different output folder, then run again.' },
    { re: /FileNotFoundError|No such file|cannot find the (file|path)|does not exist|not found:/i,
      title: 'A file could not be found',
      body: 'Check the file path in the form — the file may have been moved or renamed. Use Browse to pick it again.' }
  ];
  RK.friendlyError = function (entry) {
    if (!entry || entry.status !== 'failed') return null;
    const text = (entry.lines || []).join('\n');
    for (let i = 0; i < FRIENDLY_ERRORS.length; i++) {
      const f = FRIENDLY_ERRORS[i];
      if (f.re.test(text)) return { title: f.title, body: f.body };
    }
    return {
      title: 'That run did not finish',
      body: 'Something went wrong along the way. Press “Show details” below to see the raw output, or run it again.'
    };
  };

  RK.updateRunPanel = function () {
    const state = RK.state;
    const view = state.view;
    const def = RK.pageDef(view);
    if (!def || !def.tool) return;
    const card = document.getElementById('runCard');
    if (!card) return;
    const spec = RK.buildSpec(view);
    if (!spec) return;
    const code = document.getElementById('cmdPreview');
    if (code) code.textContent = RK.shortPath(RK.cmdFor(spec.tool, spec.args));
    const jobId = state.pageJob[view];
    const entry = jobId ? state.jobEntries[jobId] : null;
    const running = !!(entry && entry.status === 'running');
    const runBtn = document.getElementById('runBtn');
    const stopBtn = document.getElementById('stopBtn');
    const metaEl = document.getElementById('runMeta');
    const pill = document.getElementById('jobPill');
    const pillText = document.getElementById('jobPillText');

    if (runBtn) {
      runBtn.hidden = running;
      runBtn.disabled = !spec.valid;
      runBtn.title = spec.valid ? '' : (spec.msg || 'Complete the form to run.');
      runBtn.className = 'btn btn-lg ' + (spec.danger ? 'btn-danger' : 'btn-primary');
      runBtn.innerHTML = RK.icon(spec.danger ? 'trash' : 'play', 16) + '<span>' + RK.esc(spec.runLabel) + '</span>';
    }
    if (stopBtn) {
      stopBtn.hidden = !running;
      stopBtn.disabled = !!(entry && entry.cancelling);
      stopBtn.innerHTML = RK.icon('stop', 15) + '<span>' + (entry && entry.cancelling ? 'Stopping…' : 'Stop') + '</span>';
    }
    if (metaEl) {
      let m;
      if (entry && running) {
        m = 'Running · ' + RK.esc(entry.label) + ' · <span data-elapsed="' + entry.started + '">' + RK.elapsedText(entry.started) + '</span>';
      } else if (entry && entry.status === 'done') {
        m = 'Finished in ' + RK.fmtDuration(entry.duration) + ' · ' + RK.esc(entry.label || def.title);
      } else if (entry && entry.status === 'failed') {
        const fe = RK.friendlyError(entry);
        m = fe ? RK.esc(fe.title) : ('Failed' + (entry.returncode != null ? ' (exit ' + entry.returncode + ')' : ''));
      } else if (entry && entry.status === 'cancelled') {
        m = 'Cancelled · ' + RK.esc(entry.label || def.title);
      } else if (!spec.valid) {
        m = RK.esc(spec.msg || 'Complete the form to run.');
      } else {
        m = 'Ready · ' + (def.readyHint || 'press Run to start.');
      }
      metaEl.innerHTML = m;
    }
    if (pill && pillText) {
      pill.className = 'job-pill' + (entry ? ' is-' + entry.status : '');
      pillText.textContent = entry ? statusName(entry.status) : 'Idle';
    }
    /* Plain-language failure message + optional raw output behind "Show details". */
    const failed = !!(entry && entry.status === 'failed');
    const feBox = document.getElementById('friendlyError');
    if (feBox) {
      const fe = failed ? RK.friendlyError(entry) : null;
      if (fe) {
        feBox.hidden = false;
        feBox.innerHTML = '<span class="fe-ico">' + RK.icon('alert', 16) + '</span><div><strong>' + RK.esc(fe.title) + '</strong><span>' + RK.esc(fe.body) + '</span></div>';
      } else {
        feBox.hidden = true;
        feBox.innerHTML = '';
      }
    }
    const shell = document.getElementById('consoleShell');
    const detailsBtn = document.getElementById('toggleDetailsBtn');
    const collapsed = failed && !state.showDetails;
    if (shell) shell.classList.toggle('is-collapsed', collapsed);
    if (detailsBtn) {
      detailsBtn.hidden = !failed;
      const span = detailsBtn.querySelector('span');
      if (span) span.textContent = state.showDetails ? 'Hide details' : 'Show details';
    }
    renderConsole(entry, view);
    renderResultLinks(entry);
  };

  RK.focusField = function (id) {
    if (!id) return;
    const root = document.getElementById('viewRoot');
    if (!root) return;
    let el = root.querySelector('[data-field="' + id + '"]') || root.querySelector('[data-clean-cat="' + id + '"]');
    if (!el && id === 'cleanOlder') el = root.querySelector('[data-clean-age]');
    if (!el) return;
    /* If the field sits in an advanced-only block, reveal it so it can be fixed. */
    if (el.closest('.rk-adv')) {
      const advScope = el.closest('.page') || el.closest('.form-card');
      if (advScope) advScope.classList.add('show-adv');
    }
    try { el.scrollIntoView({ block: 'center', behavior: 'smooth' }); } catch (e) { /* ignore */ }
    try { el.focus({ preventScroll: true }); } catch (e2) { /* ignore */ }
    const box = el.closest('.path-box') || el.closest('.input-suffix');
    const mark = el.classList.contains('clean-check') ? el.closest('.clean-row') : (box ? box.querySelector('input') : el);
    if (mark && mark.classList) {
      mark.classList.add('is-invalid');
      setTimeout(function () { mark.classList.remove('is-invalid'); }, 1800);
    }
  };

  /* ---------- sidebar, nav, crumbs ---------- */
  function setText(id, text) { const el = document.getElementById(id); if (el) el.textContent = text; }

  RK.buildNav = function () {
    const defs = pageDefs();
    const nav = document.getElementById('navList');
    if (!nav) return;
    let html = '';
    RK.NAV.forEach(function (g) {
      html += '<div class="nav-group"><div class="nav-label">' + RK.esc(g.label) + '</div>';
      g.items.forEach(function (id) {
        const d = defs[id]; if (!d) return;
        html += '<button type="button" class="nav-item" data-nav="' + id + '" title="' + RK.attr(d.heading || d.title) + '">' +
          '<span class="nav-ico">' + RK.icon(d.icon, 17) + '</span><span>' + RK.esc(d.title) + '</span>' +
          (id === 'cleaner' ? '<span class="nav-pip" title="Disk helper"></span>' : '') +
        '</button>';
      });
      html += '</div>';
    });
    nav.innerHTML = html;
  };

  function updateNavActive(view) {
    document.querySelectorAll('#navList .nav-item').forEach(function (b) {
      const on = b.dataset.nav === view;
      b.classList.toggle('is-active', on);
      if (on) b.setAttribute('aria-current', 'page'); else b.removeAttribute('aria-current');
    });
  }

  RK.updateSidebarResolve = function () {
    const meta = RK.state.meta || {};
    const on = !!meta.resolve_running;
    const pill = document.getElementById('resolvePill');
    if (pill) {
      pill.classList.toggle('is-online', on);
      pill.title = on ? 'DaVinci Resolve is running on this PC' : 'DaVinci Resolve is not running — open it to use menu scripts';
      pill.style.cursor = 'pointer';
    }
    setText('resolvePillText', on ? 'Resolve running' : 'Resolve closed');
    const st = document.getElementById('sideStatus');
    if (st) {
      st.classList.toggle('is-online', on);
      st.innerHTML = '<span class="status-dot"></span><div><strong>' + (on ? 'Resolve is running' : 'Resolve is not open') + '</strong>' +
        (on ? 'Use Batch › Resolve menu scripts inside Resolve.' : 'Studio tools still work without it.') + '</div>';
    }
  };

  RK.updateSidebarDisk = function () {
    const d = RK.state.disk; if (!d) return;
    setText('diskMiniOut', d.total_human || '0 B');
    setText('diskMiniModels', d.models_human || '0 B');
    const ic = document.getElementById('diskMiniIcon'); if (ic) ic.innerHTML = RK.icon('cleaner', 14);
    const ar = document.getElementById('diskMiniArrow'); if (ar) ar.innerHTML = RK.icon('arrowUpRight', 13);
    const sum = (d.total_bytes || 0) + (d.models_bytes || 0);
    let outPct = 100, modPct = 0;
    if (sum > 0) {
      outPct = Math.round((d.total_bytes / sum) * 100);
      if (d.total_bytes > 0 && outPct < 4) outPct = 4;
      if (d.models_bytes > 0 && outPct > 96) outPct = 96;
      modPct = 100 - outPct;
    }
    const so = document.getElementById('diskSplitOut'), sm = document.getElementById('diskSplitMod');
    if (so) so.style.width = outPct + '%';
    if (sm) sm.style.width = modPct + '%';
  };

  /* ---------- suggestions chips ---------- */
  RK.loadChipsForView = function () {
    const root = document.getElementById('viewRoot');
    if (!root) return;
    const kinds = {};
    root.querySelectorAll('[data-chips]').forEach(function (el) { kinds[el.dataset.chips] = true; });
    Object.keys(kinds).forEach(function (kind) {
      const c = RK.state.suggest[kind];
      if (c && (Date.now() - c.at) < 25000) { RK.fillChips(kind); return; }
      RK.getJSON('/api/suggestions?kind=' + encodeURIComponent(kind)).then(function (d) {
        RK.state.suggest[kind] = { at: Date.now(), items: d.items || [] };
        RK.fillChips(kind);
      }).catch(function () {
        RK.state.suggest[kind] = { at: Date.now(), items: [] };
        RK.fillChips(kind);
      });
    });
  };
  RK.fillChips = function (kind) {
    const c = RK.state.suggest[kind];
    if (!c) return;
    document.querySelectorAll('#viewRoot [data-chips="' + kind + '"]').forEach(function (el) {
      const target = el.dataset.chipsTarget;
      const items = (c.items || []).slice(0, 5);
      if (!items.length) { el.hidden = true; el.innerHTML = ''; return; }
      el.hidden = false;
      el.innerHTML = '<span class="chips-label">Try</span>' + items.map(function (it) {
        return '<button type="button" class="chip" data-action="use-chip" data-target="' + RK.attr(target) + '" data-value="' + RK.attr(it.path) +
          '" title="' + RK.attr(it.path) + '">' + RK.esc(it.name) + '</button>';
      }).join('');
    });
  };

  /* ---------- main render ---------- */
  RK.renderCurrent = function (keepScroll) {
    const state = RK.state;
    const view = state.view;
    const def = RK.pageDef(view) || RK.pageDef('overview');
    const root = document.getElementById('viewRoot');
    if (!root) return;
    const y = window.scrollY || window.pageYOffset || 0;
    let html;
    if (view === 'overview') html = RK.renderOverview();
    else if (view === 'styles') html = RK.renderStyles();
    else if (view === 'editmachine') html = RK.renderEditMachine();
    else if (view === 'rotoscope') html = RK.renderRotoscope();
    else if (view === 'cleaner') html = RK.renderCleaner();
    else if (view === 'scripts') html = RK.renderScripts();
    else if (view === 'setup' && RK.renderSetup) html = RK.renderSetup();
    else html = RK.renderToolPage(view, def);
    root.innerHTML = html;
    updateNavActive(view);
    setText('crumbCur', def.title);
    const crumbRoot = document.querySelector('.crumb-root');
    if (crumbRoot) crumbRoot.textContent = def.group || 'Workspace';
    document.title = def.title + ' · ResolveKit Studio';
    RK.updateSidebarResolve();
    if (view === 'overview') RK.updateSidebarDisk();
    RK.updateRunPanel();
    RK.loadChipsForView();
    if (RK.onPageReady) { try { RK.onPageReady(view, def); } catch (e) { if (window.console) console.warn('page hook', e); } }
    if (view === 'styles' && RK.afterRenderStyles) RK.afterRenderStyles();
    if (view === 'editmachine' && RK.afterRenderEditMachine) RK.afterRenderEditMachine();
    if (view === 'rotoscope' && RK.afterRenderRotoscope) RK.afterRenderRotoscope();
    window.scrollTo(0, keepScroll ? y : 0);
  };

  RK.viewFromHash = function () {
    const h = String(location.hash || '').replace(/^#\/?/, '');
    return pageDefs()[h] ? h : 'overview';
  };
})(window.RK);
