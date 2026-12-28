/* ResolveKit Studio — custom views: Overview, Disk Cleaner, Resolve Scripts */
(function (RK) {
  'use strict';

  RK.customDefs = {
    overview: { title: 'Home', group: 'Start', icon: 'overview', custom: 'overview' },
    styles: { title: 'Style Studio', group: 'Create', icon: 'palette', custom: 'styles' },
    editmachine: { title: 'Edit Machine', group: 'Create', icon: 'ramp', custom: 'editmachine', tool: 'ramp' },
    rotoscope: { title: 'Rotoscope', group: 'Create', icon: 'roto', custom: 'rotoscope', tool: 'roto' },
    cleaner: { title: 'Free up space', group: 'Batch', icon: 'cleaner', custom: 'cleaner', tool: 'clean' },
    scripts: { title: 'Resolve menu scripts', group: 'Batch', icon: 'scripts', custom: 'scripts' }
  };

  RK.NAV = [
    { label: 'Start', items: ['overview', 'setup'] },
    { label: 'Create', items: ['styles', 'editmachine', 'rotoscope', 'reelrecipe', 'captions', 'textcut', 'reframe'] },
    { label: 'Cut & finish', items: ['autocut', 'scenes', 'audiofx', 'color', 'broll', 'qc', 'render'] },
    { label: 'Batch', items: ['wizard', 'cleaner', 'scripts'] }
  ];

  RK.clean = { sel: {}, models: {}, older: '', mode: 'report' };

  function statusChip(status) {
    const map = {
      running: ['s-running', 'Running'], done: ['s-done', 'Done'],
      failed: ['s-failed', 'Failed'], cancelled: ['s-cancelled', 'Cancelled']
    };
    const s = map[status] || ['', status || 'Idle'];
    return '<span class="status-chip ' + s[0] + '">' + s[1] + '</span>';
  }
  RK.statusChip = statusChip;

  /* ======================================================================
     OVERVIEW
     ====================================================================== */
  function waveBars() {
    let out = '';
    for (let i = 0; i < 42; i++) {
      const h = (0.25 + 0.7 * Math.abs(Math.sin(i * 1.37 + 0.6) * Math.cos(i * 0.41))).toFixed(2);
      out += '<i style="--h:' + h + '"></i>';
    }
    return out;
  }

  function recentItem(job) {
    const pageId = RK.pageForTool(job.tool);
    const def = RK.pageDef(pageId) || {};
    const dur = job.duration != null ? RK.fmtDuration(job.duration) : '';
    const meta = [job.tool, dur, RK.fmtTime(job.started)].filter(Boolean).join(' · ');
    return '<button type="button" class="recent-item" data-action="open-job" data-id="' + RK.attr(job.id) + '" data-tool="' + RK.attr(job.tool) + '" title="Open in ' + RK.attr(def.title || pageId) + '">' +
      '<span class="recent-ico">' + RK.icon(def.icon || 'bolt', 15) + '</span>' +
      '<span class="recent-copy"><span class="recent-label">' + RK.esc(job.label || job.tool) + '</span><span class="recent-meta">' + RK.esc(meta) + '</span></span>' +
      statusChip(job.status) +
    '</button>';
  }
  RK.recentItem = recentItem;

  /* Readiness snapshot shared by Home and Setup & Help. */
  RK.readiness = function () {
    const meta = RK.state.meta || {};
    const scripts = meta.scripts || [];
    const deployed = scripts.filter(function (s) { return s.deployed; }).length;
    const total = scripts.length;
    const defModel = (meta.config && meta.config.whisper_model) || 'large-v3';
    const bestCached = RK.modelCached(defModel);
    const quickCached = RK.modelCached('small');
    const ffOk = meta.ffmpeg !== false;
    return {
      ffmpeg: { ok: ffOk, label: ffOk ? 'Ready' : 'To do' },
      scripts: { ok: total > 0 && deployed === total, deployed: deployed, total: total },
      speech: {
        ok: bestCached || quickCached,
        best: bestCached,
        quick: quickCached,
        model: defModel
      }
    };
  };

  RK.renderOverview = function () {
    const meta = RK.state.meta || {};
    const jobs = RK.state.jobs || [];
    const recent = jobs.slice(0, 6);
    const r = RK.readiness();

    const hero =
      '<section class="hero-start">' +
        '<div class="eyebrow">Start here</div>' +
        '<h1>What do you want to do?</h1>' +
        '<p>ResolveKit gives you one-click tools for DaVinci Resolve: subtitles, cutting silence, vertical reframes, clean audio, colour, quality checks and exports. Everything runs on this PC — nothing is uploaded and no account is needed.</p>' +
        '<div class="hero-badges">' +
          '<span class="mini-badge">' + RK.icon('qc', 13) + '100% local — nothing uploaded</span>' +
          '<span class="mini-badge">' + RK.icon('check', 13) + 'Works with Resolve 21 free</span>' +
          '<span class="mini-badge">' + RK.icon('heart', 13) + 'No subscription</span>' +
        '</div>' +
      '</section>';

    const goals = [
      { nav: 'reelrecipe', icon: 'reel', title: 'Break down a Reel', desc: 'Turn a reference Reel into a recipe, a step-by-step guide and a rebuilt draft.' },
      { nav: 'captions', icon: 'captions', title: 'Add subtitles', desc: 'Turn the talking in your video into captions and subtitle files.' },
      { nav: 'autocut', icon: 'autocut', title: 'Cut out the silence', desc: 'Trim the quiet gaps from a talking video and get a cut list.' },
      { nav: 'reframe', icon: 'reframe', title: 'Make it vertical', desc: 'Turn landscape footage into a Reel or Short with face tracking.' },
      { nav: 'audiofx', icon: 'audiofx', title: 'Clean up the sound', desc: 'Remove hiss, even out loudness, or find the beat in a track.' },
      { nav: 'render', icon: 'render', title: 'Export a video', desc: 'Make a YouTube, Shorts or review MP4 — or trim and export at once.' },
      { nav: 'wizard', icon: 'wizard', title: 'Finish a whole folder', desc: 'Batch runs captions, cutting, reframing, checks and exports for you.' }
    ];
    let goalsHTML = '<div class="goal-grid">';
    goals.forEach(function (g) {
      goalsHTML += '<button type="button" class="panel goal-card" data-nav="' + g.nav + '">' +
        '<span class="goal-ico">' + RK.icon(g.icon, 19) + '</span>' +
        '<span class="goal-copy"><span class="goal-title">' + g.title + RK.icon('arrowUpRight', 14) + '</span>' +
        '<span class="goal-desc">' + g.desc + '</span></span>' +
      '</button>';
    });
    goalsHTML += '</div>';

    let speechText;
    if (r.speech.best) speechText = 'Ready — the “Best” speech model is downloaded.';
    else if (r.speech.quick) speechText = 'The Quick model is ready. “Best” downloads the first time you use it.';
    else speechText = 'Not downloaded yet. Subtitles need it once (about 3 GB).';

    const readyRows =
      '<div class="ready-row ' + (r.ffmpeg.ok ? 'is-ok' : 'is-todo') + '">' +
        '<span class="ready-ico">' + RK.icon(r.ffmpeg.ok ? 'check' : 'alert', 15) + '</span>' +
        '<span class="ready-copy"><strong>Video engine</strong><span>' + (r.ffmpeg.ok ? 'ffmpeg is ready on this PC.' : 'ffmpeg is missing — run Setup.cmd again to install it.') + '</span></span>' +
        (r.ffmpeg.ok ? '<span class="ready-ok-tag">Ready</span>' : '<button type="button" class="btn btn-ghost btn-sm" data-nav="setup">Fix</button>') +
      '</div>' +
      '<div class="ready-row ' + (r.scripts.ok ? 'is-ok' : 'is-todo') + '">' +
        '<span class="ready-ico">' + RK.icon(r.scripts.ok ? 'check' : 'clock', 15) + '</span>' +
        '<span class="ready-copy"><strong>Resolve menu scripts</strong><span>' + (r.scripts.ok ? 'All ' + r.scripts.total + ' scripts are installed in DaVinci Resolve.' : r.scripts.deployed + ' of ' + r.scripts.total + ' scripts installed. One click finishes the job.') + '</span></span>' +
        (r.scripts.ok ? '<span class="ready-ok-tag">Ready</span>' : '<button type="button" class="btn btn-ghost btn-sm" data-nav="setup">Fix</button>') +
      '</div>' +
      '<div class="ready-row ' + (r.speech.ok ? 'is-ok' : 'is-todo') + '">' +
        '<span class="ready-ico">' + RK.icon(r.speech.ok ? 'check' : 'clock', 15) + '</span>' +
        '<span class="ready-copy"><strong>Speech model</strong><span>' + RK.esc(speechText) + '</span></span>' +
        (r.speech.ok ? '<span class="ready-ok-tag">Ready</span>' : '<button type="button" class="btn btn-ghost btn-sm" data-nav="setup">Fix</button>') +
      '</div>';

    const speechAction = (r.speech.best && r.speech.quick) ? '' :
      '<div class="ready-foot"><button type="button" class="btn btn-soft btn-sm" data-action="download-model" id="homeDownloadModel">' +
        RK.icon('download', 14) + ' Download speech model now</button></div>';

    const detailRows = [
      ['ResolveKit Studio', 'v0.1.2'],
      ['Python', RK.esc(meta.python_version || '—') + ' · ' + RK.esc(RK.maskHome(meta.python || '') || 'local')],
      ['Resolve install', RK.esc(RK.maskHome((meta.config && meta.config.resolve_install_dir) || '') || 'Not set yet')],
      ['Resolve status', meta.resolve_running ? 'Open' : 'Not open'],
      ['Suite folder', RK.esc(RK.maskHome(meta.suite_root || '') || '—')],
      ['Outputs folder', RK.esc(RK.maskHome(meta.state_dir || '') || '—')]
    ];
    let detailsHTML = '<div class="info-list">';
    detailRows.forEach(function (row) {
      detailsHTML += '<div class="info-row"><div class="info-key">' + RK.esc(row[0]) + '</div><div class="info-val">' + row[1] + '</div></div>';
    });
    detailsHTML += '</div>';

    const readiness =
      '<section class="panel ready-panel">' +
        '<div class="sub-head"><div><div class="eyebrow">Readiness</div><h2>Is everything ready?</h2></div>' +
        '<button type="button" class="text-btn" data-nav="setup">Setup &amp; Help ' + RK.icon('arrowRight', 13) + '</button></div>' +
        '<div class="ready-list">' + readyRows + '</div>' + speechAction +
        RK.details('Details', detailsHTML + '<div style="height:10px"></div>', false) +
      '</section>';

    const recentHTML = recent.length
      ? recent.map(recentItem).join('')
      : '<div class="empty-state">' + RK.icon('history', 22) + '<strong>No runs yet</strong>Pick something above and press Run — your last runs show up here.</div>';

    const recentPanel =
      '<section class="panel recent-home">' +
        '<div class="sub-head"><div><div class="eyebrow">Activity</div><h2>Recent runs</h2></div>' +
        '<button type="button" class="text-btn" data-action="open-activity">View all ' + RK.icon('arrowRight', 13) + '</button></div>' +
        '<div class="recent-list">' + recentHTML + '</div>' +
      '</section>';

    const more = [
      { nav: 'textcut', icon: 'textcut', title: 'Edit by text' },
      { nav: 'scenes', icon: 'scenes', title: 'Find scene cuts' },
      { nav: 'broll', icon: 'broll', title: 'B-roll & titles' },
      { nav: 'color', icon: 'color', title: 'Colour & looks' },
      { nav: 'qc', icon: 'qc', title: 'Quality Check' },
      { nav: 'styles', icon: 'palette', title: 'Caption looks' },
      { nav: 'editmachine', icon: 'ramp', title: 'Speed ramps' },
      { nav: 'rotoscope', icon: 'roto', title: 'Cut out a subject' },
      { nav: 'reelrecipe', icon: 'reel', title: 'Reel Recipe' },
      { nav: 'scripts', icon: 'scripts', title: 'Resolve menu scripts' }
    ];
    let moreHTML = '<div class="more-tools">';
    more.forEach(function (m) {
      moreHTML += '<button type="button" class="more-tool" data-nav="' + m.nav + '">' + RK.icon(m.icon, 14) + m.title + '</button>';
    });
    moreHTML += '</div>';

    const morePanel =
      '<section class="panel more-panel">' +
        '<div class="sub-head"><div><div class="eyebrow">More tools</div><h2>Everything else ResolveKit can do</h2></div>' +
        '<button type="button" class="text-btn" data-action="open-palette">' + RK.icon('search', 13) + 'Search all tools</button></div>' +
        moreHTML +
        '<div class="field-hint">Hover any tool in the sidebar to see what it does. Switch to Advanced in the sidebar if you want every technical option in view.</div>' +
      '</section>';

    return '<div class="page">' + hero + goalsHTML +
      '<div class="home-cols">' + readiness + recentPanel + '</div>' + morePanel +
    '</div>';
  };

  /* ======================================================================
     DISK CLEANER
     ====================================================================== */
  RK.cleanerDef = function () {
    return {
      title: 'Free up space', eyebrow: 'Batch · Free up space', heading: 'Reclaim space. Keep the good stuff.',
      blurb: 'See what ResolveKit has saved on this PC, preview what would be removed, then clear it — one category or all at once. Source videos, your settings and installed Resolve scripts are never touched.',
      tags: ['Report · Preview · Delete', 'Never touches source files', 'Models kept separate'],
      icon: 'cleaner'
    };
  };

  function cleanRow(cat, isModel) {
    const empty = !isModel && !cat.bytes;
    const on = isModel ? !!RK.clean.models[cat.name] : !!RK.clean.sel[cat.key];
    const name = isModel ? cat.name : cat.label;
    const hint = isModel ? 'Re-downloaded the next time you transcribe with this model.' : cat.hint;
    const key = isModel ? 'model' : 'cat';
    const attr = isModel ? 'data-clean-model="' + RK.attr(cat.name) + '"' : 'data-clean-cat="' + RK.attr(cat.key) + '"';
    const openKey = isModel ? 'models' : cat.key;
    const human = isModel ? cat.human : (cat.bytes ? cat.human : '0 B');
    const files = cat.files || 0;
    return '<div class="clean-row' + (isModel ? ' clean-row-model' : '') + (on ? ' is-selected' : '') + (empty ? ' is-empty' : '') + '">' +
      '<label class="clean-main" title="' + RK.attr(name) + '">' +
        '<input class="clean-check" type="checkbox" ' + attr + (on ? ' checked' : '') + (empty ? ' disabled' : '') + '>' +
        '<span class="clean-check-ui">' + RK.icon('check', 11) + '</span>' +
        '<span class="clean-info"><span class="clean-name">' + RK.esc(name) +
          (isModel ? '<span class="badge" style="border-color:rgba(183,148,255,.28);background:rgba(183,148,255,.09);color:#d4c2ff">Speech model</span>' : '') +
          (empty ? '<span class="badge">empty</span>' : '') +
        '</span><span class="clean-hint">' + hint + '</span></span>' +
        '<span class="clean-meta"><strong>' + RK.esc(human) + '</strong><span>' + files + ' file' + (files === 1 ? '' : 's') + '</span></span>' +
      '</label>' +
      '<button type="button" class="mini-open" data-action="open" data-open="' + RK.attr(openKey) + '" title="Open folder" aria-label="Open ' + RK.attr(name) + ' folder">' + RK.icon('external', 14) + '</button>' +
    '</div>';
  }

  RK.cleanerSelection = function () {
    const disk = RK.state.disk;
    if (!disk) return { count: 0, bytes: 0, cats: [], models: [] };
    const cats = disk.categories.filter(function (c) { return RK.clean.sel[c.key] && c.bytes > 0; });
    const models = disk.models.filter(function (m) { return RK.clean.models[m.name] && m.bytes > 0; });
    const bytes = cats.reduce(function (a, c) { return a + c.bytes; }, 0) + models.reduce(function (a, m) { return a + m.bytes; }, 0);
    return { count: cats.length + models.length, bytes: bytes, cats: cats, models: models };
  };

  function human(bytes) {
    const n = Number(bytes) || 0;
    if (n < 1024) return Math.round(n) + ' B';
    if (n < 1048576) return (n / 1024).toFixed(1) + ' KB';
    if (n < 1073741824) return (n / 1048576).toFixed(1) + ' MB';
    return (n / 1073741824).toFixed(2) + ' GB';
  }
  RK.humanBytes = human;

  RK.cleanerSelectionText = function () {
    const s = RK.cleanerSelection();
    if (!s.count) return 'Nothing selected yet — tick categories or models below, or run a footprint scan.';
    return s.count + ' item' + (s.count === 1 ? '' : 's') + ' selected · up to ' + human(s.bytes) + ' can be freed';
  };

  RK.CLEAN_MODE_HINTS = {
    report: '<strong>Report only.</strong> Prints what is on disk. Nothing is deleted.',
    preview: '<strong>Preview deletion.</strong> Adds <code>--dry-run</code> — lists the exact files that would go, removes nothing.',
    delete: '<strong>Delete selected.</strong> Removes the ticked categories and models, after one confirmation.'
  };

  function cleanerRunCard(def) {
    const mode = RK.clean.mode || 'report';
    const modes = [
      { key: 'report', label: 'Report only', icon: 'eye' },
      { key: 'preview', label: 'Preview', icon: 'search' },
      { key: 'delete', label: 'Delete', icon: 'trash' }
    ];
    let modeBtns = '';
    modes.forEach(function (m) {
      const on = m.key === mode;
      modeBtns += '<button type="button" class="seg-btn' + (on ? ' is-active' : '') + '" data-action="set-clean-mode" data-mode="' + m.key +
        '" role="tab" aria-selected="' + (on ? 'true' : 'false') + '">' + RK.icon(m.icon, 14) + m.label + '</button>';
    });
    const extra = '<div class="clean-mode-bar">' +
      '<div class="clean-mode-label">Cleaner mode</div>' +
      '<div class="seg seg-wide" role="tablist" aria-label="Cleaner mode">' + modeBtns + '</div>' +
      '<div class="clean-mode-hint" id="cleanModeHint">' + (RK.CLEAN_MODE_HINTS[mode] || '') + '</div>' +
      '<div class="clean-run-note">' + RK.icon('info', 14) + '<div>Report and Preview are always safe. Delete asks for confirmation first and never touches your footage, config or installed scripts.</div></div>' +
    '</div>';
    return RK.runCardHTML('clean', def, extra);
  }

  RK.renderCleaner = function () {
    const def = RK.cleanerDef();
    const hero =
      '<section class="page-hero">' +
        '<div class="hero-icon">' + RK.icon('cleaner', 27) + '</div>' +
        '<div class="hero-copy"><div class="eyebrow">' + def.eyebrow + '</div><h1>' + def.heading + '</h1><p>' + def.blurb + '</p>' +
        '<div class="hero-tags">' + def.tags.map(function (t) { return '<span class="badge">' + t + '</span>'; }).join('') + '</div></div>' +
      '</section>';

    const disk = RK.state.disk;
    if (!disk) {
      return '<div class="page">' + hero +
        '<div class="tool-layout"><div class="tool-form-col"><section class="panel form-card"><div class="form-body">' +
        '<div class="empty-state">' + RK.icon('cleaner', 22) + '<strong>Scanning disk footprint…</strong>Reading state, tests and the Whisper model cache.</div>' +
        '</div></section></div>' + cleanerRunCard(def) + '</div></div>';
    }

    const stateCats = disk.categories.filter(function (c) { return c.group === 'state'; });
    const rotoCats = disk.categories.filter(function (c) { return c.group === 'roto'; });
    const testCats = disk.categories.filter(function (c) { return c.group !== 'state' && c.group !== 'roto'; });
    const filled = stateCats.filter(function (c) { return c.bytes > 0; });
    const empty = stateCats.filter(function (c) { return !c.bytes; });
    const sel = RK.cleanerSelection();

    let body = '';
    body += '<div class="clean-overview">' +
      '<div class="disk-ov"><span class="disk-ov-label">Outputs on disk</span><strong>' + RK.esc(disk.total_human) + '</strong><span>' + disk.total_files + ' files · state + tests + cache</span></div>' +
      '<div class="disk-ov"><span class="disk-ov-label">Speech models</span><strong>' + RK.esc(disk.models_human) + '</strong><span>' + disk.models.length + ' downloaded · one-time</span></div>' +
    '</div>';
    body += '<div class="clean-selection' + (sel.count ? ' has-selection' : '') + '" id="cleanSelection"><span class="clean-selection-dot"></span><span id="cleanSelectionText">' + RK.esc(RK.cleanerSelectionText()) + '</span></div>';

    body += '<div class="clean-section">' +
      '<div class="clean-section-head"><span>Suite outputs · state\\</span><span>' + filled.length + ' with files</span></div>' +
      '<div class="clean-list">' + (filled.length ? filled.map(function (c) { return cleanRow(c, false); }).join('') : '<div class="clean-empty-note">Nothing here yet — outputs appear as you run tools.</div>') + '</div>' +
    '</div>';

    if (empty.length) {
      body += '<details class="clean-empty"><summary>' + RK.icon('chevronDown', 13) + ' ' + empty.length + ' empty categor' + (empty.length === 1 ? 'y' : 'ies') + '</summary>' +
        '<div class="clean-empty-list">' + empty.map(function (c) { return cleanRow(c, false); }).join('') + '</div></details>';
    }

    if (rotoCats.length) {
      body += '<div class="clean-section">' +
        '<div class="clean-section-head"><span>Rotoscope cache · Rotoscope\\cache</span><span>' + RK.esc(rotoCats[0].human || '0 B') + '</span></div>' +
        '<div class="clean-list">' + rotoCats.map(function (c) { return cleanRow(c, false); }).join('') + '</div>' +
        '<div class="field-hint">Cached frames grabbed for the Rotoscope frame picker. Safe to delete — they are regenerated on demand. Project frames, masks and rendered outputs under <code>Rotoscope\\projects</code> are kept.</div>' +
      '</div>';
    }

    body += '<div class="clean-section">' +
      '<div class="clean-section-head"><span>Speech models · for subtitles</span><span>' + disk.models.length + ' downloaded</span></div>' +
      '<div class="clean-list">' + (disk.models.length ? disk.models.map(function (m) { return cleanRow(m, true); }).join('')
        : '<div class="clean-empty-note">No speech models downloaded yet.</div>') + '</div>' +
      '<div class="field-hint">Deleting a model frees a lot of space, but it will download again the next time you transcribe with it. ' +
      (disk.hf_dir ? 'Location: <code>' + RK.esc(disk.hf_dir) + '</code>' : '') + '</div>' +
    '</div>';

    if (testCats.length) {
      body += '<div class="clean-section">' +
        '<div class="clean-section-head"><span>Test media</span><span>tests\\media</span></div>' +
        '<div class="clean-list">' + testCats.map(function (c) { return cleanRow(c, false); }).join('') + '</div>' +
      '</div>';
    }

    body += '<div class="clean-age">' +
      '<label for="cleanOlder">' + RK.icon('clock', 14) + ' Only files older than</label>' +
      '<div class="input-suffix"><input id="cleanOlder" class="input" type="number" min="0" step="1" data-clean-age value="' + RK.attr(RK.clean.older) + '" placeholder="Any age"><span>days</span></div>' +
      '<div class="field-hint">Leave empty to include everything. Only files modified before the cutoff are removed.</div>' +
    '</div>';

    const form =
      '<section class="panel form-card">' +
        '<div class="panel-head">' +
          '<div><div class="eyebrow">What to clear</div><h2>Choose files to clean</h2>' +
          '<p>Only generated outputs are listed. Source footage, config.json and the installed Resolve scripts are never touched.</p></div>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="refresh-disk" title="Rescan disk usage">' + RK.icon('refresh', 14) + ' Rescan</button>' +
        '</div>' +
        '<div class="form-body">' + body + '</div>' +
      '</section>';

    return '<div class="page">' + hero +
      '<div class="tool-layout"><div class="tool-form-col">' + form + '</div>' + cleanerRunCard(def) + '</div>' +
    '</div>';
  };

  /* ======================================================================
     RESOLVE SCRIPTS
     ====================================================================== */
  const SCRIPT_META = {
    'kit_01_init_bins.py': { tag: 'Bins', cls: '', icon: 'folder' },
    'kit_03_captions_english.py': { tag: 'Captions', cls: '', icon: 'captions' },
    'kit_04_captions_hinglish.py': { tag: 'Captions', cls: '', icon: 'captions' },
    'kit_05_captions_punjabi.py': { tag: 'Captions', cls: '', icon: 'captions' },
    'kit_06_import_latest_srt.py': { tag: 'Subtitles', cls: 't-cyan', icon: 'textcut' },
    'kit_07_silence_markers.py': { tag: 'Markers', cls: 't-violet', icon: 'autocut' },
    'kit_08_scene_markers.py': { tag: 'Markers', cls: 't-violet', icon: 'scenes' },
    'kit_09_v1_cut_markers.py': { tag: 'Markers', cls: 't-violet', icon: 'layers' },
    'kit_10_clear_markers.py': { tag: 'Markers', cls: 't-green', icon: 'trash' },
    'kit_12_styled_textplus_captions.py': { tag: 'Text+', cls: 't-cyan', icon: 'palette' },
    'kit_13_speed_ramp.py': { tag: 'Retime', cls: 't-green', icon: 'ramp' },
    'kit_14_rotoscope.py': { tag: 'Matte', cls: 't-cyan', icon: 'roto' },
    'kit_15_reel_recipe.py': { tag: 'Recipe', cls: 't-green', icon: 'reel' }
  };

  RK.renderScripts = function () {
    const meta = RK.state.meta || {};
    const scripts = meta.scripts || [];
    const deployed = scripts.filter(function (s) { return s.deployed; }).length;
    const total = scripts.length || 11;
    const allOn = deployed === total && total > 0;

    const hero =
      '<section class="page-hero">' +
        '<div class="hero-icon">' + RK.icon('scripts', 27) + '</div>' +
        '<div class="hero-copy"><div class="eyebrow">Batch · Inside Resolve</div><h1>Run ResolveKit from inside Resolve.</h1>' +
        '<p>DaVinci Resolve 21 free can run small helper scripts from its own menu. That means you can caption, place subtitles and add markers without leaving the edit page. Install them once, then pick them from <code>Workspace › Scripts</code>.</p>' +
        '<div class="hero-tags"><span class="badge badge-accent">Workspace › Scripts</span><span class="badge">Resolve 21 free</span><span class="badge badge-cyan">' + deployed + ' of ' + total + ' scripts deployed</span></div></div>' +
      '</section>';

    const steps = [
      ['1', 'Open your timeline', 'In DaVinci Resolve 21 free, open the project and timeline you want to work on. The Edit page is fine.'],
      ['2', 'Go to Workspace › Scripts', 'Every deployed ResolveKit script shows up in the menu, named <code>kit_…</code>.'],
      ['3', 'Caption with kit_03 / 04 / 05', 'A console window opens, runs Whisper locally and writes SRT, ASS, words and the V1 map into <code>state\\</code>.'],
      ['4', 'Place subtitles with kit_06', 'Run <code>kit_06_import_latest_srt</code> once the console finishes — the newest SRT lands on subtitle track 1 (ST1).'],
      ['5', 'Markers, Text+ & speed ramps', '<code>kit_07</code> silence, <code>kit_08</code> scenes, <code>kit_09</code> V1 cuts, <code>kit_10</code> clears markers, <code>kit_01</code> creates the standard bins, <code>kit_12</code> places the latest captions as styled Text+ titles above V1, <code>kit_13</code> applies the latest Edit Machine speed ramp (Orange <code>RAMP</code> markers + best-effort retime).'],
      ['6', 'Cut a subject out with kit_14', '<code>kit_14</code> takes the latest Rotoscope result: imports the RGBA cutout and luma matte into the Media Pool and lays the cutout on V2 above the source clip on V1, aligned to the tracked range.'],
      ['7', 'Rebuild a Reel with kit_15', '<code>kit_15</code> takes the latest Reel Recipe result: imports <code>draft.mp4</code>, creates a timeline, adds coloured shot / cut / SFX / ramp / text markers and places <code>captions.srt</code> on ST1.']
    ];
    let stepsHTML = '';
    steps.forEach(function (s) {
      stepsHTML += '<li><span class="step-num">' + s[0] + '</span><div><strong>' + s[1] + '</strong><p>' + s[2] + '</p></div></li>';
    });

    const guide =
      '<section class="panel guide-panel">' +
        '<div class="guide-head"><div><div class="eyebrow">Step by step</div><h2>How to run a script</h2></div>' +
        '<span class="badge badge-ok">Works on Resolve free</span></div>' +
        '<ol class="guide-steps">' + stepsHTML + '</ol>' +
        '<div class="guide-note">' + RK.icon('alert', 15) + '<div><strong>Why some options say “Studio only”:</strong> the external Resolve scripting API is Studio-only. Free edition only exposes in-app menu scripts, so CLI flags like <code>--place</code>, <code>--import</code> and <code>--markers</code> are skipped gracefully — use the kit scripts on this page instead.</div></div>' +
      '</section>';

    const deploy =
      '<section class="panel deploy-panel">' +
        '<div class="eyebrow">Install</div><h3>Menu scripts</h3>' +
        '<div class="deploy-stat"><strong>' + deployed + '<span> / ' + total + '</span></strong><span>installed in Resolve</span></div>' +
        '<div class="deploy-path"><span>Installed folder</span><code>' + RK.esc(RK.maskHome(meta.scripts_deployed_dir) || '—') + '</code></div>' +
        '<div class="deploy-actions">' +
          '<button type="button" class="btn btn-primary btn-sm" data-action="redeploy" id="redeployBtn">' + RK.icon('refresh', 14) + ' <span>Install menu scripts</span></button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="scripts_deployed">' + RK.icon('folder', 14) + ' Open folder</button>' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="scripts">' + RK.icon('file', 14) + ' Source</button>' +
        '</div>' +
        '<div class="fineprint">Runs <code>install.ps1</code>: copies the ' + total + ' <code>kit_*.py</code> scripts and writes the suite-root pointer. Restart Resolve or reopen the Scripts menu afterwards.</div>' +
        '<pre class="deploy-log" id="deployLog" hidden></pre>' +
      '</section>';

    let cards = '';
    scripts.forEach(function (s) {
      const sm = SCRIPT_META[s.name] || { tag: 'Script', cls: '', icon: 'code' };
      const num = (s.name.match(/^kit_(\d+)/) || [])[1] || '··';
      const bare = s.name.replace(/\.py$/, '');
      cards += '<article class="panel script-card">' +
        '<div class="script-top"><span class="script-id"><span class="script-num">' + RK.esc(num) + '</span><span class="script-tag ' + sm.cls + '">' + sm.tag + '</span></span>' +
        '<span class="script-status' + (s.deployed ? '' : ' is-off') + '">' + (s.deployed ? 'Deployed' : 'Not deployed') + '</span></div>' +
        '<span class="script-icon">' + RK.icon(sm.icon, 17) + '</span>' +
        '<h3 class="script-title">' + RK.esc(s.title) + '</h3>' +
        '<p class="script-desc">' + RK.esc(s.desc) + '</p>' +
        '<div class="script-foot"><span class="script-name" title="' + RK.attr(bare) + '">' + RK.esc(bare) + '</span>' +
        '<button type="button" class="copy-mini" data-action="copy-script" data-name="' + RK.attr(bare) + '">' + RK.icon('copy', 12) + ' Copy name</button></div>' +
      '</article>';
    });

    return '<div class="page">' + hero +
      '<div class="scripts-top">' + guide + deploy + '</div>' +
      '<div class="scripts-head"><div><div class="eyebrow">The toolkit</div><h2>' + total + ' menu scripts</h2></div>' +
      '<span class="scripts-count">' + (allOn ? 'All installed — open Workspace › Scripts in Resolve' : 'Press Install menu scripts to add the missing ones') + '</span></div>' +
      '<div class="scripts-grid">' + cards + '</div>' +
    '</div>';
  };

  /* ======================================================================
     SETUP & HELP
     ====================================================================== */
  RK.renderSetup = function () {
    const meta = RK.state.meta || {};
    const disk = RK.state.disk || {};
    const r = RK.readiness();
    const scripts = meta.scripts || [];
    const def = RK.pageDef('setup') || {};
    const cfg = meta.config || {};
    const rawDir = cfg.resolve_install_dir || '';
    const dirOk = !!rawDir && meta.resolve_configured !== false;
    const jobId = RK.state.pageJob && RK.state.pageJob['setup'];
    const jobEntry = jobId && RK.state.jobEntries ? RK.state.jobEntries[jobId] : null;
    const downloading = !!(jobEntry && jobEntry.tool === 'download_model' && jobEntry.status === 'running');

    const hero =
      '<section class="page-hero">' +
        '<div class="hero-icon">' + RK.icon('setup', 27) + '</div>' +
        '<div class="hero-copy"><div class="eyebrow">Start · Setup &amp; Help</div><h1>Set up once. Then just edit.</h1>' +
        '<p>Three things need to be in place before the tools can do their best work: the video engine, the Resolve menu scripts and the speech model. Each card below tells you if it is ready — and gives you a button if it is not.</p>' +
        '<div class="hero-tags"><span class="badge">Video engine</span><span class="badge">Resolve menu scripts</span><span class="badge">Speech model</span></div></div>' +
      '</section>';

    /* 1. Video engine (ffmpeg) */
    let ffCard;
    if (r.ffmpeg.ok) {
      ffCard =
        '<div class="setup-card is-ok">' +
          '<span class="setup-ico">' + RK.icon('check', 19) + '</span>' +
          '<div class="setup-copy"><h3>Video engine <span class="setup-pill is-ok">Ready</span></h3>' +
            '<p>ffmpeg is installed on this PC. Cutting, reframing, audio clean-up and exporting all use it.</p></div>' +
        '</div>';
    } else {
      ffCard =
        '<div class="setup-card is-todo">' +
          '<span class="setup-ico">' + RK.icon('alert', 19) + '</span>' +
          '<div class="setup-copy"><h3>Video engine <span class="setup-pill is-todo">To do</span></h3>' +
            '<p>ffmpeg is missing. The tools that read or write video need it.</p>' +
            '<p class="setup-hint">Close this window, open the ResolveKit folder and double-click <code>Setup.cmd</code> again. It will offer to install ffmpeg for you (you just answer yes or no).</p></div>' +
          '<div class="setup-side"><button type="button" class="btn btn-ghost btn-sm" data-open="suite">' + RK.icon('folder', 14) + ' Open folder</button></div>' +
        '</div>';
    }

    /* 2. Resolve menu scripts */
    const scriptsOk = r.scripts.ok;
    const scriptsCard =
      '<div class="setup-card ' + (scriptsOk ? 'is-ok' : 'is-todo') + '">' +
        '<span class="setup-ico">' + RK.icon(scriptsOk ? 'check' : 'scripts', 19) + '</span>' +
        '<div class="setup-copy"><h3>Resolve menu scripts ' +
          (scriptsOk ? '<span class="setup-pill is-ok">' + r.scripts.deployed + ' of ' + r.scripts.total + ' installed</span>'
                     : '<span class="setup-pill is-todo">' + r.scripts.deployed + ' of ' + r.scripts.total + ' installed</span>') + '</h3>' +
          '<p>These add ResolveKit to <code>Workspace › Scripts</code> inside DaVinci Resolve — captions, subtitle placement, silence and scene markers, Text+ captions, speed ramps and rotoscope.</p>' +
          (!scriptsOk && r.scripts.total ? '<p>Press the button and we will copy the ' + (r.scripts.total - r.scripts.deployed) + ' missing script' + ((r.scripts.total - r.scripts.deployed) === 1 ? '' : 's') + ' into Resolve. Restart Resolve afterwards.</p>' : '') +
        '</div>' +
        '<div class="setup-side"><button type="button" class="btn ' + (scriptsOk ? 'btn-ghost' : 'btn-primary') + ' btn-sm" data-action="redeploy" id="redeployBtn">' +
          RK.icon('refresh', 14) + ' <span>' + (scriptsOk ? 'Reinstall menu scripts' : 'Install menu scripts') + '</span></button></div>' +
      '</div>';

    /* 3. Speech model */
    let speechPill, speechText;
    if (r.speech.best) {
      speechPill = '<span class="setup-pill is-ok">Downloaded</span>';
      speechText = 'The “Best” speech model is downloaded and ready. Subtitles and Text Edit now run fully offline.';
    } else if (r.speech.quick) {
      speechPill = '<span class="setup-pill is-todo">Quick ready</span>';
      speechText = 'The Quick speech model is ready. Download “Best” for the cleanest subtitles (about 3 GB, one time).';
    } else {
      speechPill = '<span class="setup-pill is-todo">Not downloaded</span>';
      speechText = 'Subtitles need a speech model. “Best” is about 3 GB and gives the cleanest captions; “Quick” is about 0.5 GB. Either is a one-time download, then it works offline.';
    }
    let speechBtn = '';
    if (!r.speech.best) {
      speechBtn = '<div class="setup-side"><button type="button" class="btn ' + (r.speech.ok ? 'btn-ghost' : 'btn-primary') + ' btn-sm" data-action="download-model" id="setupDownloadModel"' + (downloading ? ' disabled' : '') + '>' +
        RK.icon('download', 14) + ' <span>' + (downloading ? 'Downloading…' : (r.speech.quick ? 'Download Best model' : 'Download speech model now')) + '</span></button></div>';
    }
    const speechCard =
      '<div class="setup-card ' + (r.speech.best ? 'is-ok' : 'is-todo') + '">' +
        '<span class="setup-ico">' + RK.icon(r.speech.best ? 'check' : 'captions', 19) + '</span>' +
        '<div class="setup-copy"><h3>Speech model <span class="setup-pill ' + (r.speech.ok ? 'is-ok' : 'is-todo') + '">' + (r.speech.best ? 'Downloaded' : (r.speech.quick ? 'Quick ready' : 'Not downloaded')) + '</span></h3>' +
          '<p>' + RK.esc(speechText) + '</p>' +
          (downloading ? '<p>The download runs in the output panel on the right. You can keep using other tools while it finishes.</p>' : '') +
        '</div>' + speechBtn +
      '</div>';

    /* 4. DaVinci Resolve app location */
    let resolveCard;
    if (dirOk) {
      resolveCard =
        '<div class="setup-card is-ok">' +
          '<span class="setup-ico">' + RK.icon('check', 19) + '</span>' +
          '<div class="setup-copy"><h3>DaVinci Resolve <span class="setup-pill is-ok">Found</span></h3>' +
            '<p>ResolveKit knows where DaVinci Resolve is installed: <code>' + RK.esc(RK.maskHome(rawDir)) + '</code>' + (meta.resolve_running ? ' — and it is open right now.' : '.') + '</p></div>' +
          '<div class="setup-side"><button type="button" class="btn btn-ghost btn-sm" data-action="find-resolve" id="findResolveBtn">' + RK.icon('search', 14) + ' <span>Find again</span></button></div>' +
        '</div>';
    } else {
      resolveCard =
        '<div class="setup-card is-todo">' +
          '<span class="setup-ico">' + RK.icon('search', 19) + '</span>' +
          '<div class="setup-copy"><h3>DaVinci Resolve <span class="setup-pill is-todo">Not set yet</span></h3>' +
            (rawDir
              ? '<p>The saved Resolve folder (<code>' + RK.esc(RK.maskHome(rawDir)) + '</code>) could not be found. It may have been moved or uninstalled.</p>'
              : '<p>We have not found DaVinci Resolve on this PC yet. Install DaVinci Resolve 21 (free) first, then press the button — ResolveKit will look in the usual places and remember where it is.</p>') +
          '</div>' +
          '<div class="setup-side"><button type="button" class="btn btn-primary btn-sm" data-action="find-resolve" id="findResolveBtn">' + RK.icon('search', 14) + ' <span>Find Resolve on this PC</span></button></div>' +
        '</div>';
    }

    const infoRows = [
      ['Version', 'ResolveKit Studio 0.1.2'],
      ['Python', RK.esc(meta.python_version || '—') + ' · ' + RK.esc(RK.maskHome(meta.python || '') || '—')],
      ['Suite folder', RK.esc(RK.maskHome(meta.suite_root || '') || '—')],
      ['Outputs folder', RK.esc(RK.maskHome(meta.state_dir || '') || '—')],
      ['Resolve install', RK.esc(RK.maskHome(rawDir) || 'Not set')],
      ['Resolve status', meta.resolve_running ? 'Open' : 'Not open'],
      ['Menu scripts folder', RK.esc(RK.maskHome(meta.scripts_deployed_dir || '') || '—')],
      ['Speech model in config', RK.esc(cfg.whisper_model || 'large-v3') + ' · ' + (disk.hf_dir ? RK.esc(RK.maskHome(disk.hf_dir)) : 'Hugging Face cache')],
      ['Local app', RK.esc(typeof location !== 'undefined' ? location.origin : 'http://127.0.0.1:8765')]
    ];
    const rrOpt = (meta.reel_recipe && meta.reel_recipe.optional) || {};
    infoRows.push(['Reel Recipe add-ons', 'Demucs stems: ' + (rrOpt.demucs ? 'ready' : 'not installed') +
      ' · RapidOCR text: ' + (rrOpt.rapidocr ? 'ready' : 'not installed') +
      ' · Speech model: ' + (rrOpt.whisper_model ? RK.esc(rrOpt.whisper_model) + ' cached' : 'none cached')]);
    let infoHTML = '<div class="info-list">';
    infoRows.forEach(function (row) {
      infoHTML += '<div class="info-row"><div class="info-key">' + RK.esc(row[0]) + '</div><div class="info-val">' + row[1] + '</div></div>';
    });
    infoHTML += '</div>';

    const advanced =
      '<details class="advanced setup-advanced rk-adv" id="setupAdvanced">' +
        '<summary>' + RK.icon('code', 15) + '<span>Advanced details &amp; files</span><span class="adv-chev">' + RK.icon('chevronDown', 13) + '</span></summary>' +
        '<div class="advanced-body">' + infoHTML +
          '<div class="setup-actions">' +
            '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="config">' + RK.icon('file', 14) + ' Open config.json</button>' +
            '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="readme">' + RK.icon('book', 14) + ' Open README</button>' +
            '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="scripts">' + RK.icon('folder', 14) + ' Open scripts folder</button>' +
            '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="state">' + RK.icon('folder', 14) + ' Open outputs folder</button>' +
            '<button type="button" class="btn btn-ghost btn-sm" data-open="suite">' + RK.icon('folder', 14) + ' Open ResolveKit folder</button>' +
          '</div>' +
          '<div class="field-hint">Reel Recipe add-ons are optional and free: install them on this PC with <code>pip install -r requirements-optional.txt</code> (Demucs for audio stems, RapidOCR for on-screen text). Reel Recipe works without them.</div>' +
          '<div class="field-hint">Press <strong>Run full check</strong> in the panel on the right for a detailed pass/fail report of every engine, package and path.</div>' +
        '</div>' +
      '</details>';

    const left =
      '<section class="panel form-card">' +
        '<div class="panel-head"><div><div class="eyebrow">Setup</div><h2>What needs setting up?</h2>' +
        '<p>Press the buttons on any card that is not ready. Nothing here changes your videos, and all downloads stay on this PC.</p></div></div>' +
        '<div class="form-body"><div class="setup-stack">' + ffCard + scriptsCard + speechCard + resolveCard + '</div>' + advanced + '</div>' +
      '</section>';

    return '<div class="page">' + hero +
      '<div class="tool-layout"><div class="tool-form-col">' + left + '</div>' + RK.runCardHTML('setup', def) + '</div>' +
    '</div>';
  };
})(window.RK);
