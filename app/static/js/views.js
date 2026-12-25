/* ResolveKit Studio — custom views: Overview, Disk Cleaner, Resolve Scripts */
(function (RK) {
  'use strict';

  RK.customDefs = {
    overview: { title: 'Overview', group: 'Workspace', icon: 'overview', custom: 'overview' },
    styles: { title: 'Style Studio', group: 'Create', icon: 'palette', custom: 'styles' },
    editmachine: { title: 'Edit Machine', group: 'Create', icon: 'ramp', custom: 'editmachine', tool: 'ramp' },
    rotoscope: { title: 'Rotoscope', group: 'Create', icon: 'roto', custom: 'rotoscope', tool: 'roto' },
    cleaner: { title: 'Disk Cleaner', group: 'Automate', icon: 'cleaner', custom: 'cleaner', tool: 'clean' },
    scripts: { title: 'Resolve Scripts', group: 'Automate', icon: 'scripts', custom: 'scripts' }
  };

  RK.NAV = [
    { label: 'Workspace', items: ['overview'] },
    { label: 'Create', items: ['styles', 'editmachine', 'rotoscope', 'captions', 'textcut', 'reframe'] },
    { label: 'Cut & finish', items: ['autocut', 'scenes', 'audiofx', 'color', 'broll', 'qc', 'render'] },
    { label: 'Automate', items: ['wizard', 'cleaner', 'scripts'] },
    { label: 'System', items: ['setup'] }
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

  RK.renderOverview = function () {
    const meta = RK.state.meta || {};
    const disk = RK.state.disk || { total_human: '—', total_files: 0, models_human: '—', models: [] };
    const jobs = RK.state.jobs || [];
    const recent = jobs.slice(0, 6);
    const resolveOn = !!meta.resolve_running;
    const toolCount = (meta.tools && meta.tools.length) || 15;
    const scriptCount = (meta.scripts && meta.scripts.length) || 12;

    const visual =
      '<div class="hero-visual" aria-hidden="true">' +
        '<div class="mock-window">' +
          '<div class="mock-top"><span class="mock-dots"><i></i><i></i><i></i></span><span class="mock-title">ResolveKit — podcast_ep12_final.mp4</span><span class="mock-local">LOCAL</span></div>' +
          '<div class="mock-tracks">' +
            '<div class="mock-track"><span class="mock-track-label">V1</span><div class="mock-lane"><span class="mock-clip clip-a">Interview A</span><span class="mock-clip clip-b">B-roll</span><span class="mock-clip clip-c">Interview B</span></div></div>' +
            '<div class="mock-track"><span class="mock-track-label">V2</span><div class="mock-lane"><span class="mock-clip clip-v clip-d">B-roll overlay</span><span class="mock-clip clip-w clip-e">Lower third</span></div></div>' +
            '<div class="mock-track"><span class="mock-track-label">A1</span><div class="mock-lane"><span class="mock-wave" style="height:26px">' + waveBars() + '</span></div></div>' +
            '<div class="mock-track"><span class="mock-track-label">ST1</span><div class="mock-lane"><span class="mock-clip" style="width:64%;background:rgba(255,255,255,.07);border:1px solid rgba(255,255,255,.13);color:#e7ebf2">and that\'s how you edit in half the time…</span></div></div>' +
          '</div>' +
          '<div class="mock-playhead"></div>' +
          '<div class="mock-caption">and that\'s how you edit in half the time<span class="mock-cursor"></span></div>' +
        '</div>' +
        '<div class="mock-float float-one">' + RK.icon('captions', 16) + '<div><strong>Captions ready</strong><span>SRT · ASS · word timings</span></div></div>' +
        '<div class="mock-float float-two">' + RK.icon('clock', 16) + '<div><strong>Hours saved</strong><span>One click per pass</span></div></div>' +
      '</div>';

    const hero =
      '<section class="hero-home">' +
        '<div class="hero-home-copy">' +
          '<div class="eyebrow">Your local post-production cockpit</div>' +
          '<h1>Make cuts.<br><span class="grad-text">Not busywork.</span></h1>' +
          '<p>ResolveKit Studio turns DaVinci Resolve 21 free into a one-click studio — captions, autocuts, reframes, audio, color, QC and renders, all running locally on this PC. No cloud, no subscriptions.</p>' +
          '<div class="hero-cta">' +
            '<button type="button" class="btn btn-primary btn-lg" data-nav="captions">' + RK.icon('captions', 17) + 'Start with Captions</button>' +
            '<button type="button" class="btn btn-ghost btn-lg" data-action="open-palette">' + RK.icon('search', 17) + 'Explore all tools</button>' +
          '</div>' +
          '<div class="hero-badges">' +
            '<span class="mini-badge">' + RK.icon('qc', 13) + '100% local — nothing uploaded</span>' +
            '<span class="mini-badge">' + RK.icon('check', 13) + 'Resolve 21 free friendly</span>' +
            '<span class="mini-badge">' + RK.icon('bolt', 13) + toolCount + ' tools · ' + scriptCount + ' menu scripts</span>' +
          '</div>' +
        '</div>' + visual +
      '</section>';

    const stats =
      '<div class="stats-row">' +
        '<button type="button" class="panel stat-card" data-nav="cleaner" title="Open Disk Cleaner">' +
          '<span class="stat-top"><span class="stat-ico orange">' + RK.icon('cleaner', 15) + '</span><span class="stat-go">' + RK.icon('arrowUpRight', 13) + '</span></span>' +
          '<span class="stat-label">Outputs on disk</span><span class="stat-value">' + RK.esc(disk.total_human) + '</span>' +
          '<span class="stat-sub">' + disk.total_files + ' file' + (disk.total_files === 1 ? '' : 's') + ' in state + tests</span>' +
        '</button>' +
        '<button type="button" class="panel stat-card" data-nav="cleaner" title="Manage Whisper models">' +
          '<span class="stat-top"><span class="stat-ico">' + RK.icon('cpu', 15) + '</span><span class="stat-go">' + RK.icon('arrowUpRight', 13) + '</span></span>' +
          '<span class="stat-label">Whisper models</span><span class="stat-value">' + RK.esc(disk.models_human) + '</span>' +
          '<span class="stat-sub">' + disk.models.length + ' cached in Hugging Face</span>' +
        '</button>' +
        '<button type="button" class="panel stat-card" data-nav="setup" title="Open Setup Check">' +
          '<span class="stat-top"><span class="stat-ico">' + RK.icon('sparkles', 15) + '</span><span class="stat-go">' + RK.icon('arrowUpRight', 13) + '</span></span>' +
          '<span class="stat-label">Local engine</span><span class="stat-value">Python ' + RK.esc(meta.python_version || '—') + '</span>' +
          '<span class="stat-sub">' + (meta.python ? 'Local interpreter · runs offline' : 'Local server') + '</span>' +
        '</button>' +
        '<button type="button" class="panel stat-card" data-nav="' + (resolveOn ? 'scripts' : 'setup') + '" title="' + (resolveOn ? 'Open Resolve Scripts' : 'Open Setup Check') + '">' +
          '<span class="stat-top"><span class="stat-ico">' + RK.icon('scripts', 15) + '</span><span class="stat-go">' + RK.icon('arrowUpRight', 13) + '</span></span>' +
          '<span class="stat-label">DaVinci Resolve</span><span class="stat-value">' + (resolveOn ? 'Running' : 'Closed') + '</span>' +
          '<span class="stat-sub">' + (resolveOn ? 'Menu scripts are ready to use' : 'Open Resolve to run menu scripts') + '</span>' +
        '</button>' +
      '</div>';

    const quick = [
      { nav: 'styles', cls: '', icon: 'palette', title: 'Style Studio', desc: '62 caption looks incl. animated — preview in 16:9 or 9:16 reels, fine-tune, export.' },
      { nav: 'editmachine', cls: '', icon: 'ramp', title: 'Edit Machine', desc: 'Draw a speed-ramp curve, bake the ramped clip offline, hand the plan to Resolve.' },
      { nav: 'rotoscope', cls: '', icon: 'roto', title: 'Rotoscope', desc: 'Click the subject once — SAM 2.1 tracks it and exports an alpha cutout + matte for Resolve.' },
      { nav: 'captions', cls: '', icon: 'captions', title: 'Captions', desc: 'Transcribe locally with Whisper — SRT, ASS, word timings and styled captions.' },
      { nav: 'autocut', cls: '', icon: 'autocut', title: 'AutoCut', desc: 'Cut dead air from talking-head clips in one click.' },
      { nav: 'reframe', cls: '', icon: 'reframe', title: 'Reframe', desc: '9:16, 1:1 and PiP variants with face tracking.' }
    ];
    let quickHTML = '<div class="quick-grid">';
    quick.forEach(function (q) {
      quickHTML += '<button type="button" class="panel quick-card ' + q.cls + '" data-nav="' + q.nav + '">' +
        '<span class="quick-top"><span class="quick-ico">' + RK.icon(q.icon, 19) + '</span><span class="quick-arrow">' + RK.icon('arrowUpRight', 14) + '</span></span>' +
        '<span class="quick-title">' + q.title + '</span><span class="quick-desc">' + q.desc + '</span>' +
      '</button>';
    });
    quickHTML += '</div>';

    const recentHTML = recent.length
      ? recent.map(recentItem).join('')
      : '<div class="empty-state">' + RK.icon('history', 22) + '<strong>No runs yet</strong>Pick a tool and press Run — your last 30 runs show up here.</div>';

    const steps = [
      ['01', 'Drop your clips in one folder', 'Any folder of MP4/MOV footage works — the Wizard never touches your originals.'],
      ['02', 'Run the Wizard (or Captions)', 'Transcribe locally with Whisper; word timings, SRT and maps are saved.'],
      ['03', 'Tighten with Text Edit or AutoCut', 'Delete filler words from the transcript, or cut dead air automatically.'],
      ['04', 'Reframe, polish audio, add B-roll', 'Make 9:16 variants, clean the voice, drop in titles and matched B-roll.'],
      ['05', 'QC, then render', 'Audit the cut for black frames, freezes and loudness — then export.']
    ];
    let stepsHTML = '';
    steps.forEach(function (s) {
      stepsHTML += '<div class="wf-step"><span class="wf-num">' + s[0] + '</span><div class="wf-copy"><strong>' + s[1] + '</strong><span>' + s[2] + '</span></div></div>';
    });

    const lower =
      '<div class="home-lower">' +
        '<section class="panel recent-panel">' +
          '<div class="sub-head"><div><div class="eyebrow">Activity</div><h2>Recent runs</h2></div>' +
          '<button type="button" class="text-btn" data-action="open-activity">View all ' + RK.icon('arrowRight', 13) + '</button></div>' +
          '<div class="recent-list">' + recentHTML + '</div>' +
        '</section>' +
        '<section class="panel workflow-panel">' +
          '<div class="sub-head"><div><div class="eyebrow">Suggested path</div><h2>A finished short, start to end</h2></div></div>' +
          '<div class="workflow-steps">' + stepsHTML + '</div>' +
          '<div class="workflow-foot"><span>Every output lands under <code>state\\</code> — clear it any time from Disk Cleaner.</span>' +
          '<button type="button" class="text-btn" data-nav="wizard">Open Wizard ' + RK.icon('arrowRight', 13) + '</button></div>' +
        '</section>' +
      '</div>';

    return '<div class="page">' + hero + stats + quickHTML + lower + '</div>';
  };

  /* ======================================================================
     DISK CLEANER
     ====================================================================== */
  RK.cleanerDef = function () {
    return {
      title: 'Disk Cleaner', eyebrow: 'Automate · Disk Cleaner', heading: 'Reclaim space. Keep the good stuff.',
      blurb: 'See exactly what resolve-kit has written to disk, preview what would be removed, then clear it — one category or all at once. Whisper models are managed separately so you only re-download them on purpose.',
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
          (isModel ? '<span class="badge" style="border-color:rgba(183,148,255,.28);background:rgba(183,148,255,.09);color:#d4c2ff">AI model</span>' : '') +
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
      '<div class="disk-ov"><span class="disk-ov-label">Whisper models</span><strong>' + RK.esc(disk.models_human) + '</strong><span>' + disk.models.length + ' cached · Hugging Face</span></div>' +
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
      '<div class="clean-section-head"><span>Whisper models · Hugging Face cache</span><span>' + disk.models.length + ' installed</span></div>' +
      '<div class="clean-list">' + (disk.models.length ? disk.models.map(function (m) { return cleanRow(m, true); }).join('')
        : '<div class="clean-empty-note">No Whisper models cached yet.</div>') + '</div>' +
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
    'kit_14_rotoscope.py': { tag: 'Matte', cls: 't-cyan', icon: 'roto' }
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
        '<div class="hero-copy"><div class="eyebrow">Automate · Inside Resolve</div><h1>Run ResolveKit from inside Resolve.</h1>' +
        '<p>Resolve 21 free runs in-app menu scripts, so you can caption, place subtitles and drop markers without leaving the edit page. Install once, then use <code>Workspace › Scripts</code>.</p>' +
        '<div class="hero-tags"><span class="badge badge-accent">Workspace › Scripts</span><span class="badge">Resolve 21 free</span><span class="badge badge-cyan">' + deployed + ' of ' + total + ' scripts deployed</span></div></div>' +
      '</section>';

    const steps = [
      ['1', 'Open your timeline', 'In DaVinci Resolve 21 free, open the project and timeline you want to work on. The Edit page is fine.'],
      ['2', 'Go to Workspace › Scripts', 'Every deployed ResolveKit script shows up in the menu, named <code>kit_…</code>.'],
      ['3', 'Caption with kit_03 / 04 / 05', 'A console window opens, runs Whisper locally and writes SRT, ASS, words and the V1 map into <code>state\\</code>.'],
      ['4', 'Place subtitles with kit_06', 'Run <code>kit_06_import_latest_srt</code> once the console finishes — the newest SRT lands on subtitle track 1 (ST1).'],
      ['5', 'Markers, Text+ & speed ramps', '<code>kit_07</code> silence, <code>kit_08</code> scenes, <code>kit_09</code> V1 cuts, <code>kit_10</code> clears markers, <code>kit_01</code> creates the standard bins, <code>kit_12</code> places the latest captions as styled Text+ titles above V1, <code>kit_13</code> applies the latest Edit Machine speed ramp (Orange <code>RAMP</code> markers + best-effort retime).'],
      ['6', 'Cut a subject out with kit_14', '<code>kit_14</code> takes the latest Rotoscope result: imports the RGBA cutout and luma matte into the Media Pool and lays the cutout on V2 above the source clip on V1, aligned to the tracked range.']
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
        '<div class="eyebrow">Deployment</div><h3>Menu scripts</h3>' +
        '<div class="deploy-stat"><strong>' + deployed + '<span> / ' + total + '</span></strong><span>installed in Resolve</span></div>' +
        '<div class="deploy-path"><span>Installed folder</span><code>' + RK.esc(RK.maskHome(meta.scripts_deployed_dir) || '—') + '</code></div>' +
        '<div class="deploy-actions">' +
          '<button type="button" class="btn btn-primary btn-sm" data-action="redeploy" id="redeployBtn">' + RK.icon('refresh', 14) + ' <span>Redeploy scripts</span></button>' +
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
      '<span class="scripts-count">' + (allOn ? 'All installed — open Workspace › Scripts in Resolve' : 'Redeploy to install the missing scripts') + '</span></div>' +
      '<div class="scripts-grid">' + cards + '</div>' +
    '</div>';
  };
})(window.RK);
