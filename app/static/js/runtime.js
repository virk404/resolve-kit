/* ResolveKit Studio — runtime: jobs, events, cleaner, palette, toasts, init */
(function (RK) {
  'use strict';

  const S = RK.state;

  /* ======================================================================
     Toasts & modal
     ====================================================================== */
  function toast(kind, title, detail) {
    const root = document.getElementById('toastRoot');
    if (!root) return;
    while (root.children.length >= 4) root.removeChild(root.firstElementChild);
    const el = document.createElement('div');
    el.className = 'toast ' + (kind || 'info');
    const ico = kind === 'ok' ? 'check' : kind === 'err' ? 'alert' : 'info';
    el.innerHTML = '<span class="toast-ico">' + RK.icon(ico, 14) + '</span><div class="toast-copy"><strong></strong><span></span></div>';
    el.querySelector('strong').textContent = title || '';
    const span = el.querySelector('.toast-copy span');
    if (detail) span.textContent = detail; else span.remove();
    root.appendChild(el);
    const ttl = kind === 'err' ? 7000 : 4200;
    setTimeout(function () {
      el.classList.add('is-leaving');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 280);
    }, ttl);
  }
  RK.toast = toast;

  function openModal(html) {
    const root = document.getElementById('modalRoot');
    root.classList.remove('palette-root');
    root.innerHTML = html;
    root.hidden = false;
  }
  function closeModal() {
    const root = document.getElementById('modalRoot');
    root.hidden = true;
    root.classList.remove('palette-root');
    root.innerHTML = '';
    S.paletteOpen = false;
  }
  RK.openModal = openModal;
  RK.closeModal = closeModal;

  /* ======================================================================
     Activity drawer
     ====================================================================== */
  function renderActivity() {
    const list = document.getElementById('activityList');
    if (!list) return;
    if (!S.jobs.length) {
      list.innerHTML = '<div class="empty-state drawer-empty">' + RK.icon('history', 22) +
        '<strong>No runs yet</strong>Start any tool and it shows up here with its status and output.</div>';
      return;
    }
    list.innerHTML = S.jobs.map(function (j) {
      const page = RK.pageForTool(j.tool);
      const def = RK.pageDef(page) || {};
      const running = j.status === 'running';
      const bits = [j.tool];
      if (!running) bits.push(RK.fmtDuration(j.duration));
      bits.push(RK.fmtTime(j.started));
      if (j.status === 'failed' && j.returncode != null) bits.push('exit ' + j.returncode);
      return '<div class="act-item' + (running ? ' is-running' : '') + '">' +
        '<span class="act-ico">' + RK.icon(def.icon || 'bolt', 16) + '</span>' +
        '<div class="act-copy"><div class="act-label">' + RK.esc(j.label || j.tool) + '</div>' +
        '<div class="act-meta">' + RK.esc(bits.filter(Boolean).join(' · ')) +
          (running ? ' · <span data-elapsed="' + j.started + '">' + RK.elapsedText(j.started) + '</span>' : '') + '</div></div>' +
        '<div class="act-right">' + RK.statusChip(j.status) +
          '<button type="button" class="act-view" data-action="open-job" data-id="' + RK.attr(j.id) + '" data-tool="' + RK.attr(j.tool) + '" title="Open in tool">' + RK.icon('arrowUpRight', 13) + '</button>' +
        '</div></div>';
    }).join('');
  }
  function openActivity() {
    S.drawerOpen = true;
    document.getElementById('activityDrawer').classList.add('is-open');
    document.getElementById('activityDrawer').setAttribute('aria-hidden', 'false');
    document.getElementById('drawerBackdrop').hidden = false;
    renderActivity();
    refreshJobsQuiet();
  }
  function closeActivity() {
    S.drawerOpen = false;
    const d = document.getElementById('activityDrawer');
    if (d) { d.classList.remove('is-open'); d.setAttribute('aria-hidden', 'true'); }
    const b = document.getElementById('drawerBackdrop');
    if (b) b.hidden = true;
  }
  function updateBadge() {
    const badge = document.getElementById('activityBadge');
    if (!badge) return;
    const running = S.jobs.filter(function (j) { return j.status === 'running'; }).length;
    const n = running || S.jobs.length;
    badge.hidden = n === 0;
    badge.textContent = String(n);
    badge.title = running ? running + ' running' : S.jobs.length + ' runs this session';
  }

  /* ======================================================================
     Suggestions & form helpers
     ====================================================================== */
  function setFormValue(el) {
    const view = S.view;
    const id = el.dataset.target;
    if (!id) return;
    RK.formOf(view)[id] = el.dataset.value;
    RK.saveForms();
    RK.renderCurrent(true);
  }
  function setTab(el) {
    const view = S.view;
    RK.formOf(view).tab = el.dataset.tab;
    RK.saveForms();
    RK.renderCurrent(true);
  }
  function useChip(el) {
    const view = S.view;
    const target = el.dataset.target;
    const value = el.dataset.value || '';
    RK.formOf(view)[target] = value;
    RK.saveForms();
    const input = document.getElementById(RK.fieldId(target));
    if (input) { input.value = value; input.classList.remove('is-invalid'); }
    RK.updateRunPanel();
    if (RK.onFieldChange) { try { RK.onFieldChange(view, target, input); } catch (e) { /* ignore */ } }
  }
  function resetForm() {
    const view = S.view;
    const def = RK.pageDef(view);
    if (!def) return;
    if (view === 'clean' || view === 'cleaner') {
      RK.clean.sel = {}; RK.clean.models = {}; RK.clean.older = ''; RK.clean.mode = 'report';
      RK.renderCurrent(true);
      toast('info', 'Cleaner reset', 'Selection cleared — back to report mode.');
      return;
    }
    const d = typeof def.defaults === 'function' ? def.defaults(S.meta) : (def.defaults || {});
    S.forms[view] = JSON.parse(JSON.stringify(d || {}));
    RK.saveForms();
    RK.renderCurrent(true);
    toast('info', 'Form reset', def.title + ' is back to its default settings.');
  }

  async function doBrowse(btn) {
    const view = S.view;
    const target = btn.dataset.target;
    const kind = btn.dataset.browseKind || 'file';
    const filterKind = btn.dataset.filter || 'any';
    const title = btn.dataset.title || 'Select';
    const start = RK.fv(view, target);
    const old = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = RK.icon('refresh', 13, 'spin');
    try {
      const res = await RK.postJSON('/api/browse', { kind: kind, title: title, start: start, filter_kind: filterKind });
      if (res.path) {
        RK.formOf(view)[target] = res.path;
        RK.saveForms();
        const input = document.getElementById(RK.fieldId(target));
        if (input) { input.value = res.path; input.classList.remove('is-invalid'); }
        RK.updateRunPanel();
        if (RK.onFieldChange) { try { RK.onFieldChange(view, target, input); } catch (e2) { /* ignore */ } }
      }
    } catch (e) {
      toast('err', 'Could not open the dialog', e.message || String(e));
    } finally {
      if (document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
    }
  }

  function copyCommand() {
    const spec = RK.buildSpec(S.view);
    if (!spec) return;
    RK.copyText(RK.cmdFor(spec.tool, spec.args)).then(function () {
      toast('ok', 'Command copied', 'Paste it into a terminal any time you prefer the CLI.');
    }).catch(function (e) { toast('err', 'Copy failed', e.message || String(e)); });
  }
  function copyTranscript(el) {
    if (el) el.disabled = true;
    RK.getJSON('/api/captions/latest').then(function (d) {
      const text = String((d && d.transcript) || '');
      if (!text) {
        toast('info', 'No transcript yet', 'Run Captions (or Text Edit) first — then copy the transcript here.');
        return null;
      }
      const n = (d && d.word_count) || text.split(/\s+/).filter(Boolean).length;
      return RK.copyText(text).then(function () {
        toast('ok', 'Transcript copied', n + ' words copied to the clipboard.');
      });
    }).catch(function (e) {
      toast('err', 'Copy failed', e.message || String(e));
    }).then(function () {
      if (el && document.body.contains(el)) el.disabled = false;
    });
  }
  function copyConsole() {
    const id = S.pageJob[S.view];
    const e = id && S.jobEntries[id];
    if (!e || !e.lines || !e.lines.length) { toast('info', 'Console is empty', 'Run the tool first, then copy its output.'); return; }
    RK.copyText(e.lines.join('\n')).then(function () { toast('ok', 'Console copied', e.lines.length + ' lines copied.'); })
      .catch(function (err) { toast('err', 'Copy failed', err.message || String(err)); });
  }

  /* ======================================================================
     Disk cleaner interactions
     ====================================================================== */
  function syncCleanerModeBar() {
    const mode = RK.clean.mode;
    document.querySelectorAll('[data-action="set-clean-mode"]').forEach(function (b) {
      const on = b.dataset.mode === mode;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    const hint = document.getElementById('cleanModeHint');
    if (hint) hint.innerHTML = (RK.CLEAN_MODE_HINTS && RK.CLEAN_MODE_HINTS[mode]) || '';
  }
  function updateCleanerSelectionUI() {
    const box = document.getElementById('cleanSelection');
    const txt = document.getElementById('cleanSelectionText');
    const sel = RK.cleanerSelection();
    if (box) box.classList.toggle('has-selection', sel.count > 0);
    if (txt) txt.textContent = RK.cleanerSelectionText();
  }
  function setCleanMode(mode) {
    if (['report', 'preview', 'delete'].indexOf(mode) === -1) return;
    RK.clean.mode = mode;
    syncCleanerModeBar();
    RK.updateRunPanel();
  }
  function toggleCleanCat(key, checked) {
    const d = S.disk;
    const cat = d && d.categories.filter(function (c) { return c.key === key; })[0];
    if (checked) {
      if (!cat || !cat.bytes) return;
      RK.clean.sel[key] = true;
      if (RK.clean.mode === 'report') RK.clean.mode = 'preview';
    } else {
      delete RK.clean.sel[key];
    }
    const cb = document.querySelector('.clean-check[data-clean-cat="' + key + '"]');
    const row = cb && cb.closest('.clean-row');
    if (row) row.classList.toggle('is-selected', !!RK.clean.sel[key]);
    syncCleanerModeBar();
    updateCleanerSelectionUI();
    RK.updateRunPanel();
  }
  function toggleCleanModel(name, checked) {
    if (checked) {
      RK.clean.models[name] = true;
      if (RK.clean.mode === 'report') RK.clean.mode = 'preview';
    } else {
      delete RK.clean.models[name];
    }
    document.querySelectorAll('.clean-check[data-clean-model]').forEach(function (cb) {
      if (cb.dataset.cleanModel === name) {
        const row = cb.closest('.clean-row');
        if (row) row.classList.toggle('is-selected', checked);
      }
    });
    syncCleanerModeBar();
    updateCleanerSelectionUI();
    RK.updateRunPanel();
  }
  function openCleanConfirm() {
    const sel = RK.cleanerSelection();
    const older = String(RK.clean.older || '').trim();
    let rows = '';
    if (older) {
      rows += '<div class="confirm-row">' + RK.icon('clock', 15) + '<span class="c-name">Only files older than ' + RK.esc(older) + ' days</span><span class="c-sub">age filter</span><span class="c-size"></span></div>';
    }
    sel.cats.forEach(function (c) {
      rows += '<div class="confirm-row">' + RK.icon('folder', 15) + '<span class="c-name">' + RK.esc(c.label) + '</span><span class="c-sub">' + c.files + ' files</span><span class="c-size">' + RK.esc(c.human) + '</span></div>';
    });
    sel.models.forEach(function (m) {
      rows += '<div class="confirm-row is-model">' + RK.icon('cpu', 15) + '<span class="c-name">' + RK.esc(m.name) + '</span><span class="c-sub">Speech model</span><span class="c-size">' + RK.esc(m.human) + '</span></div>';
    });
    const html = '<div class="modal modal-danger" role="dialog" aria-modal="true" aria-labelledby="modalTitle">' +
      '<div class="modal-head"><div><div class="eyebrow">Free up space</div><h2 id="modalTitle">Delete selected files?</h2></div>' +
      '<button type="button" class="icon-btn" data-action="close-modal" aria-label="Close">' + RK.icon('close', 15) + '</button></div>' +
      '<div class="modal-body">' +
        '<p class="modal-text">This permanently removes the generated files below. Anything already imported into Resolve stays in your project, but the files on disk are gone for good.</p>' +
        '<div class="confirm-list">' + rows + '</div>' +
        '<div class="confirm-total"><span>Estimated space freed</span><strong>' + (sel.bytes ? 'up to ' + RK.humanBytes(sel.bytes) : 'nothing yet') + '</strong></div>' +
        (older ? RK.note('warn', 'With the age filter on, only files older than <strong>' + RK.esc(older) + ' days</strong> are deleted — the real total will be lower.') : '') +
        RK.note('danger', 'Source footage, <code>config.json</code> and the installed Resolve menu scripts are never touched.') +
      '</div>' +
      '<div class="modal-actions">' +
        '<button type="button" class="btn btn-ghost" data-action="close-modal">Cancel</button>' +
        '<button type="button" class="btn btn-danger" data-action="clean-confirm">' + RK.icon('trash', 15) + ' Delete permanently</button>' +
      '</div></div>';
    openModal(html);
  }
  function confirmClean() {
    closeModal();
    startRun('cleaner', { confirmed: true });
  }
  async function manualRefreshDisk(el) {
    if (el) { el.disabled = true; el.innerHTML = RK.icon('refresh', 14, 'spin') + ' Rescanning…'; }
    await refreshDisk(true);
    if (el && document.body.contains(el)) { el.disabled = false; el.innerHTML = RK.icon('refresh', 14) + ' Rescan'; }
    toast('ok', 'Footprint updated', 'Disk usage has been rescanned.');
  }

  /* ======================================================================
     Data refresh + job lifecycle
     ====================================================================== */
  function anyRunning() {
    return Object.keys(S.jobEntries).some(function (id) { return S.jobEntries[id].status === 'running'; });
  }
  function ensurePolling() {
    if (S.pollTimer) return;
    S.pollTimer = setTimeout(pollTick, 140);
  }
  RK.ensurePolling = ensurePolling;
  RK.anyJobRunning = anyRunning;
  async function pollTick() {
    S.pollTimer = null;
    if (S.tickBusy) { ensurePolling(); return; }
    S.tickBusy = true;
    try {
      const ids = {};
      Object.keys(S.jobEntries).forEach(function (id) { if (S.jobEntries[id].status === 'running') ids[id] = true; });
      const cur = S.pageJob[S.view];
      if (cur && S.jobEntries[cur]) ids[cur] = true;
      const list = Object.keys(ids);
      for (let i = 0; i < list.length; i++) await pollJob(list[i]);
    } catch (e) {
      if (window.console) console.warn('poll error', e);
    } finally {
      S.tickBusy = false;
    }
    if (anyRunning()) ensurePolling();
  }
  async function pollJob(id) {
    const e = S.jobEntries[id];
    if (!e) return;
    const was = e.status;
    let d;
    try { d = await RK.getJSON('/api/job?id=' + encodeURIComponent(id) + '&since=' + (e.next || 0)); }
    catch (err) { return; }
    if (Array.isArray(d.lines) && d.lines.length) {
      for (let i = 0; i < d.lines.length; i++) e.lines.push(d.lines[i]);
      if (e.lines.length > 4000) e.lines.splice(0, e.lines.length - 4000);
    }
    if (d.next != null) e.next = d.next;
    e.status = d.status;
    e.returncode = d.returncode;
    if (d.duration != null) e.duration = d.duration;
    if (d.started != null) e.started = d.started;
    if (d.ended != null) e.ended = d.ended;
    if (d.args && !e.args) { e.args = d.args; e.outputs = null; }
    if (S.pageJob[S.view] === id) RK.updateRunPanel();
    if (e.tool === 'ramp' && RK.emOnJobTick) RK.emOnJobTick(e);
    if (e.tool === 'roto' && RK.rotoOnJobTick) RK.rotoOnJobTick(e);
    if (was === 'running' && e.status !== 'running') onJobFinished(e);
  }
  function onJobFinished(e) {
    RK.ensureOutputs(e);
    const def = RK.pageDef(e.page) || {};
    const name = e.label || def.title || e.tool;
    if (e.status === 'done') toast('ok', 'Run finished', name + ' · ' + RK.fmtDuration(e.duration));
    else if (e.status === 'failed') toast('err', 'Run failed', name + ' exited with code ' + (e.returncode != null ? e.returncode : '?') + '. Check the output.');
    else toast('info', 'Run cancelled', name);
    if (e.tool === 'clean' && e.status === 'done' && RK.clean.mode === 'delete') {
      RK.clean.mode = 'report';
      RK.clean.older = '';
    }
    if (S.pageJob[S.view] === e.id) RK.updateRunPanel();
    refreshJobsQuiet();
    if (e.tool === 'clean') refreshDisk(true);
    if (e.tool === 'setup_check') refreshMeta(false).catch(function () {});
    if (e.tool === 'download_model') {
      refreshDisk(false);
      refreshMeta(false).then(function () {
        if (S.view === 'setup' || S.view === 'overview') RK.renderCurrent(true);
      }).catch(function () {});
      if (e.status === 'done') refreshJobsQuiet();
    }
    if (e.tool === 'ramp' && RK.emOnJobFinished) RK.emOnJobFinished(e);
    if (e.tool === 'roto' && RK.rotoOnJobFinished) RK.rotoOnJobFinished(e);
    if (RK.onJobFinished) { try { RK.onJobFinished(e); } catch (err) { if (window.console) console.warn('job hook', err); } }
  }

  async function refreshJobsQuiet() {
    let d;
    try { d = await RK.getJSON('/api/jobs'); } catch (e) { return; }
    S.jobs = d.jobs || [];
    updateBadge();
    if (S.drawerOpen) renderActivity();
    if (S.view === 'overview') RK.renderCurrent(true);
  }
  async function refreshDisk(rerender) {
    let d;
    try { d = await RK.getJSON('/api/disk'); }
    catch (e) { if (rerender) toast('err', 'Disk scan failed', e.message || String(e)); return; }
    S.disk = d;
    const cats = {};
    d.categories.forEach(function (c) { cats[c.key] = c; });
    Object.keys(RK.clean.sel).forEach(function (k) { if (!cats[k] || !cats[k].bytes) delete RK.clean.sel[k]; });
    const mods = {};
    d.models.forEach(function (m) { mods[m.name] = m; });
    Object.keys(RK.clean.models).forEach(function (n) { if (!mods[n]) delete RK.clean.models[n]; });
    RK.updateSidebarDisk();
    if (S.view === 'cleaner' || S.view === 'overview') RK.renderCurrent(true);
  }
  async function refreshMeta(rerender) {
    let d;
    try { d = await RK.getJSON('/api/meta'); } catch (e) { return false; }
    const prevResolve = S.meta ? !!S.meta.resolve_running : null;
    S.meta = d;
    RK.updateSidebarResolve();
    const changed = prevResolve !== null && prevResolve !== !!d.resolve_running;
    if (rerender || (changed && (S.view === 'overview' || S.view === 'setup'))) RK.renderCurrent(true);
    return true;
  }

  /* Start a fixed tool/args job (not built from the page form) and attach it to a page's run panel. */
  async function startToolJob(page, tool, args, label) {
    const curId = S.pageJob[page];
    const cur = curId && S.jobEntries[curId];
    if (cur && cur.status === 'running') {
      toast('info', 'Already running', 'Wait for the current task to finish, or press Stop first.');
      return false;
    }
    try {
      const res = await RK.postJSON('/api/run', { tool: tool, args: args, label: label });
      const job = res.job || {};
      const e = RK.ensureEntry(job, page);
      e.args = args; e.outputs = null; e.lines = []; e.next = 0; e.page = page; e.cancelling = false;
      RK.ensureOutputs(e);
      S.pageJob[page] = job.id;
      RK.updateRunPanel();
      ensurePolling();
      refreshJobsQuiet();
      toast('info', 'Started', label);
      return true;
    } catch (err) {
      toast('err', 'Could not start the task', err.message || String(err));
      return false;
    }
  }

  async function startRun(view, opts) {
    opts = opts || {};
    if (view === 'clean') view = 'cleaner';
    const def = RK.pageDef(view);
    if (!def || !def.tool) return;
    const spec = RK.buildSpec(view);
    if (!spec) return;
    if (!spec.valid) {
      RK.focusField(spec.field);
      toast('err', 'Almost there', spec.msg || 'Complete the form first.');
      return;
    }
    if (view === 'cleaner' && RK.clean.mode === 'delete' && !opts.confirmed) { openCleanConfirm(); return; }
    const curId = S.pageJob[view];
    const cur = curId && S.jobEntries[curId];
    if (cur && cur.status === 'running') return;
    try {
      const res = await RK.postJSON('/api/run', { tool: def.tool, args: spec.args, label: spec.label });
      const job = res.job || {};
      const e = RK.ensureEntry(job, view);
      e.args = spec.args; e.outputs = null; e.lines = []; e.next = 0; e.page = view; e.cancelling = false;
      RK.ensureOutputs(e);
      S.pageJob[view] = job.id;
      RK.updateRunPanel();
      ensurePolling();
      refreshJobsQuiet();
      toast('info', 'Run started', spec.label);
    } catch (err) {
      toast('err', 'Could not start the run', err.message || String(err));
    }
  }
  async function stopRun(view) {
    const id = S.pageJob[view];
    const e = id && S.jobEntries[id];
    if (!e || e.status !== 'running' || e.cancelling) return;
    e.cancelling = true;
    RK.updateRunPanel();
    try {
      await RK.postJSON('/api/cancel', { id: id });
      ensurePolling();
    } catch (err) {
      e.cancelling = false;
      RK.updateRunPanel();
      toast('err', 'Could not stop the run', err.message || String(err));
    }
  }
  async function fetchJobFull(id, page) {
    let res;
    try { res = await RK.getJSON('/api/job?id=' + encodeURIComponent(id) + '&since=0'); }
    catch (e) { toast('err', 'Could not load that run', e.message || String(e)); return; }
    const e = RK.ensureEntry(res, page || RK.pageForTool(res.tool));
    e.lines = res.lines || [];
    e.next = res.next || 0;
    e.status = res.status;
    e.returncode = res.returncode;
    e.duration = res.duration;
    e.started = res.started;
    e.ended = res.ended;
    if (res.args) { e.args = res.args; e.outputs = null; }
    if (page) e.page = page;
    RK.ensureOutputs(e);
    if (S.pageJob[S.view] === id) RK.updateRunPanel();
    if (e.status === 'running') ensurePolling();
    if (res.tool === 'ramp' && RK.emOnJobLoaded) RK.emOnJobLoaded(e);
    if (res.tool === 'roto' && RK.rotoOnJobLoaded) RK.rotoOnJobLoaded(e);
  }
  async function openJob(id, tool) {
    if (!id) return;
    const summary = S.jobs.filter(function (j) { return j.id === id; })[0];
    const t = summary ? summary.tool : (tool || (S.jobEntries[id] && S.jobEntries[id].tool));
    const page = RK.pageForTool(t);
    if (summary) RK.ensureEntry(summary, page);
    S.pageJob[page] = id;
    closeActivity();
    closeModal();
    if (S.view === page && RK.viewFromHash() === page) RK.renderCurrent(true);
    else navigate(page);
    await fetchJobFull(id, page);
  }

  /* ======================================================================
     Redeploy, open target, navigation
     ====================================================================== */
  function openTarget(target) {
    if (!target) return;
    RK.postJSON('/api/open', { target: target }).catch(function (e) {
      toast('err', 'Could not open', e.message || String(e));
    });
  }
  async function doRedeploy(el) {
    if (S.redeploying) return;
    S.redeploying = true;
    const btn = el || document.querySelector('[data-action="redeploy"]');
    if (btn) { btn.disabled = true; btn.innerHTML = RK.icon('refresh', 14, 'spin') + ' <span>Installing…</span>'; }
    try {
      const res = await RK.postJSON('/api/redeploy', {});
      await refreshMeta(false);
      if (S.view === 'scripts' || S.view === 'setup') RK.renderCurrent(true);
      const log = document.getElementById('deployLog');
      if (log) {
        log.hidden = false;
        log.textContent = (res.ok ? 'install.ps1 finished (exit 0)' : 'install.ps1 failed (exit ' + res.returncode + ')') + (res.output ? '\n' + res.output : '');
      }
      if (res.ok) toast('ok', 'Menu scripts installed', 'Restart Resolve or reopen Workspace › Scripts to see them.');
      else toast('err', 'Install failed', 'install.ps1 exited with code ' + res.returncode + '. Open Resolve menu scripts to see the log.');
    } catch (err) {
      toast('err', 'Install failed', err.message || String(err));
    } finally {
      S.redeploying = false;
      if (btn && document.body.contains(btn)) {
        btn.disabled = false;
        btn.innerHTML = RK.icon('refresh', 14) + ' <span>Install menu scripts</span>';
      }
    }
  }

  /* Simple / Advanced mode + in-page "More options (advanced)" toggle. */
  function setMode(mode) {
    const m = RK.applyMode(mode);
    S.showDetails = false;
    RK.renderCurrent(true);
    toast('info', m === 'advanced' ? 'Advanced mode on' : 'Simple mode on',
      m === 'advanced' ? 'Every technical option is now visible.' : 'Only the essential options are shown — advanced ones are one click away.');
  }
  function toggleAdv(el) {
    const page = el && el.closest ? el.closest('.page') : null;
    if (!page) return;
    const on = page.classList.toggle('show-adv');
    const span = el.querySelector('span');
    if (span) span.textContent = on ? 'Fewer options' : 'More options (advanced)';
    const ico = el.querySelector('svg');
    if (ico) ico.style.transform = on ? 'rotate(180deg)' : '';
  }

  /* Find DaVinci Resolve on this PC and remember the folder in config.json. */
  async function findResolve(el) {
    if (S.findingResolve) return;
    S.findingResolve = true;
    const btn = el || document.getElementById('findResolveBtn');
    const old = btn ? btn.innerHTML : '';
    if (btn) { btn.disabled = true; btn.innerHTML = RK.icon('refresh', 14, 'spin') + ' <span>Looking…</span>'; }
    try {
      const res = await RK.postJSON('/api/resolve/detect', {});
      if (res.ok) {
        toast('ok', res.already ? 'Resolve is already set up' : 'Found DaVinci Resolve', res.message || '');
        await refreshMeta(false);
        if (S.view === 'setup' || S.view === 'overview') RK.renderCurrent(true);
      } else {
        toast('err', 'Resolve not found', res.message || 'Install DaVinci Resolve 21 first, then try again.');
      }
    } catch (err) {
      toast('err', 'Could not search for Resolve', err.message || String(err));
    } finally {
      S.findingResolve = false;
      if (btn && document.body.contains(btn)) { btn.disabled = false; btn.innerHTML = old; }
    }
  }

  /* One-time speech model download into the local Hugging Face cache. */
  function downloadModel() {
    const meta = S.meta || {};
    const model = (meta.config && meta.config.whisper_model) || 'large-v3';
    if (S.view !== 'setup') navigate('setup');
    startToolJob('setup', 'download_model', ['--model', model], 'Download speech model (' + model + ')');
  }
  function closeSidebar() { document.body.classList.remove('sidebar-open'); }
  function navigate(view) {
    if (!RK.pageDef(view)) view = 'overview';
    closeSidebar();
    closeActivity();
    if (S.paletteOpen) closeModal();
    const cur = RK.viewFromHash();
    if (cur === view) {
      if (S.view !== view) { S.view = view; RK.renderCurrent(false); }
    } else {
      location.hash = view;
    }
  }

  /* ======================================================================
     Command palette (Ctrl+K)
     ====================================================================== */
  const PALETTE_ACTIONS = [
    { title: 'Bake a speed ramp', sub: 'Edit Machine — render the current speed ramp into a video file', icon: 'ramp', kind: 'Action', run: function () { navigate('editmachine'); setTimeout(function () { if (RK.emAction) RK.emAction('em-bake', null); }, 1100); } },
    { title: 'Cut out a subject', sub: 'Rotoscope — click the subject once, track it and export a cutout', icon: 'roto', kind: 'Open', run: function () { navigate('rotoscope'); } },
    { title: 'Run full setup check', sub: 'Open Setup & Help and run the full readiness report', icon: 'setup', kind: 'Action', run: function () { navigate('setup'); setTimeout(function () { startRun('setup'); }, 450); } },
    { title: 'Install Resolve menu scripts', sub: 'Add ResolveKit to Workspace › Scripts inside Resolve', icon: 'refresh', kind: 'Action', run: function () { navigate('scripts'); setTimeout(function () { doRedeploy(null); }, 380); } },
    { title: 'Download speech model', sub: 'One-time download for offline subtitles (about 3 GB)', icon: 'download', kind: 'Action', run: function () { navigate('setup'); setTimeout(function () { downloadModel(); }, 450); } },
    { title: 'Free up disk space', sub: 'See what ResolveKit has saved on this PC and clear it', icon: 'cleaner', kind: 'Action', run: function () { navigate('cleaner'); refreshDisk(true); } },
    { title: 'Open outputs folder', sub: 'Captions, edits, exports and reports live here', icon: 'folder', kind: 'Folder', run: function () { openTarget('state'); } },
    { title: 'Open config.json', sub: 'Settings for ResolveKit on this PC', icon: 'file', kind: 'File', run: function () { openTarget('config'); } },
    { title: 'Open README', sub: 'Help and guides', icon: 'book', kind: 'File', run: function () { openTarget('readme'); } }
  ];
  function paletteAll() {
    const defs = RK.pageDefs();
    const cmds = [];
    const seen = {};
    RK.NAV.forEach(function (g) {
      g.items.forEach(function (id) {
        const d = defs[id]; if (!d) return;
        seen[id] = true;
        cmds.push({ group: 'Go to', title: d.title, sub: (d.eyebrow || '') + ' · ' + g.label, icon: d.icon, kind: 'Open', run: function () { navigate(id); } });
      });
    });
    Object.keys(defs).forEach(function (id) {
      if (seen[id]) return;
      const d = defs[id];
      cmds.push({ group: 'Go to', title: d.title, sub: d.eyebrow || '', icon: d.icon, kind: 'Open', run: function () { navigate(id); } });
    });
    PALETTE_ACTIONS.forEach(function (a) { cmds.push(Object.assign({ group: 'Actions' }, a)); });
    return cmds;
  }
  function paletteFilter(q) {
    const tokens = String(q || '').toLowerCase().split(/\s+/).filter(Boolean);
    return S.palette.all.filter(function (c) {
      const hay = (c.title + ' ' + c.sub + ' ' + c.kind + ' ' + c.group).toLowerCase();
      return tokens.every(function (t) { return hay.indexOf(t) !== -1; });
    });
  }
  function highlightPalette() {
    const list = document.getElementById('paletteList');
    if (!list) return;
    const items = list.querySelectorAll('.palette-item');
    items.forEach(function (el, i) {
      const on = i === S.palette.index;
      el.classList.toggle('is-active', on);
      if (on && el.scrollIntoView) { try { el.scrollIntoView({ block: 'nearest' }); } catch (e) { /* ignore */ } }
    });
    const count = document.getElementById('paletteCount');
    if (count) count.textContent = S.palette.items.length + (S.palette.items.length === 1 ? ' result' : ' results');
  }
  function renderPaletteList() {
    const list = document.getElementById('paletteList');
    if (!list) return;
    const items = S.palette.items;
    if (!items.length) {
      list.innerHTML = '<div class="palette-empty">No tools or actions match that search.</div>';
      const c = document.getElementById('paletteCount'); if (c) c.textContent = '0 results';
      return;
    }
    let html = '', group = '';
    items.forEach(function (c, i) {
      if (c.group !== group) { group = c.group; html += '<div class="palette-group">' + RK.esc(group) + '</div>'; }
      html += '<button type="button" class="palette-item' + (i === S.palette.index ? ' is-active' : '') + '" data-action="palette-run" data-index="' + i + '">' +
        '<span class="palette-ico">' + RK.icon(c.icon || 'bolt', 16) + '</span>' +
        '<span class="palette-copy"><strong>' + RK.esc(c.title) + '</strong><small>' + RK.esc(c.sub || '') + '</small></span>' +
        '<span class="palette-kind">' + RK.esc(c.kind || '') + '</span></button>';
    });
    list.innerHTML = html;
    highlightPalette();
  }
  function applyPaletteFilter(q) {
    S.palette.items = paletteFilter(q);
    S.palette.index = 0;
    renderPaletteList();
    const list = document.getElementById('paletteList');
    if (list) { try { list.scrollIntoView({ block: 'start' }); } catch (e) { /* ignore */ } list.scrollTop = 0; }
  }
  function openPalette() {
    if (!S.meta) return;
    S.paletteOpen = true;
    S.palette.all = paletteAll();
    S.palette.items = S.palette.all.slice();
    S.palette.index = 0;
    const html = '<div class="palette" role="dialog" aria-modal="true" aria-label="Command palette">' +
      '<div class="palette-top">' + RK.icon('search', 18) +
        '<input class="palette-input" id="paletteInput" type="text" placeholder="Jump to a tool or action…" autocomplete="off" spellcheck="false" aria-label="Search tools and actions">' +
        '<kbd>Esc</kbd></div>' +
      '<div class="palette-list" id="paletteList"></div>' +
      '<div class="palette-foot"><span><kbd>↑</kbd><kbd>↓</kbd> navigate</span><span><kbd>Enter</kbd> open</span><span class="palette-count" id="paletteCount"></span></div>' +
    '</div>';
    openModal(html);
    const mroot = document.getElementById('modalRoot');
    if (mroot) mroot.classList.add('palette-root');
    renderPaletteList();
    const input = document.getElementById('paletteInput');
    if (input) { try { input.focus(); } catch (e) { /* ignore */ } }
  }
  function runPaletteIndex(i) {
    const cmd = S.palette.items[i];
    if (!cmd) return;
    closeModal();
    setTimeout(function () {
      try { cmd.run(); } catch (e) { toast('err', 'Action failed', e.message || String(e)); }
    }, 30);
  }

  /* ======================================================================
     Event wiring
     ====================================================================== */
  function handleAction(action, el) {
    switch (action) {
      case 'browse': doBrowse(el); break;
      case 'set-value': setFormValue(el); break;
      case 'set-tab': setTab(el); break;
      case 'run': startRun(S.view); break;
      case 'stop': stopRun(S.view); break;
      case 'reset-form': resetForm(); break;
      case 'copy-cmd': copyCommand(); break;
      case 'copy-console': copyConsole(); break;
      case 'copy-transcript': copyTranscript(el); break;
      case 'copy-script':
        RK.copyText(el.dataset.name || '').then(function () {
          toast('ok', 'Copied', (el.dataset.name || 'Script name') + ' copied to clipboard.');
        }).catch(function (e) { toast('err', 'Copy failed', e.message || String(e)); });
        break;
      case 'open': openTarget(el.dataset.open); break;
      case 'open-palette': openPalette(); break;
      case 'open-activity': openActivity(); break;
      case 'open-job': openJob(el.dataset.id, el.dataset.tool); break;
      case 'use-chip': useChip(el); break;
      case 'refresh-disk': manualRefreshDisk(el); break;
      case 'set-clean-mode': setCleanMode(el.dataset.mode); break;
      case 'clean-confirm': confirmClean(); break;
      case 'close-modal': closeModal(); break;
      case 'palette-run': runPaletteIndex(Number(el.dataset.index)); break;
      case 'redeploy': doRedeploy(el); break;
      case 'set-mode': setMode(el.dataset.mode); break;
      case 'toggle-adv': toggleAdv(el); break;
      case 'toggle-console': S.showDetails = !S.showDetails; RK.updateRunPanel(); break;
      case 'find-resolve': findResolve(el); break;
      case 'download-model': downloadModel(); break;
      default:
        if (action && action.indexOf('em-') === 0 && RK.emAction) RK.emAction(action, el);
        else if (action && action.indexOf('rt-') === 0 && RK.rotoAction) RK.rotoAction(action, el);
        else if (action && action.indexOf('p3-') === 0 && RK.previewAction) RK.previewAction(action, el);
        else if (action && action.indexOf('rr-') === 0 && RK.rrAction) RK.rrAction(action, el);
        break;
    }
  }

  function onFormEvent(ev) {
    const t = ev.target;
    if (!t || !t.matches) return;
    if (t.id === 'paletteInput') {
      if (ev.type === 'input') applyPaletteFilter(t.value);
      return;
    }
    if (ev.type === 'input' && t.matches('input[type="checkbox"], select')) return;
    if (ev.type === 'change' && t.matches('input:not([type="checkbox"]):not([type="radio"])')) return;
    if (t.matches('[data-field]')) {
      const view = S.view;
      const id = t.dataset.field;
      const f = RK.formOf(view);
      f[id] = t.dataset.checkbox ? (t.checked ? '1' : '') : t.value;
      t.classList.remove('is-invalid');
      RK.saveForms();
      if (view === 'broll' && id === 'lt-burn') { RK.renderCurrent(true); return; }
      RK.updateRunPanel();
      if (RK.onFieldChange) { try { RK.onFieldChange(view, id, t); } catch (e) { /* ignore */ } }
    } else if (t.matches('[data-clean-cat]')) {
      toggleCleanCat(t.dataset.cleanCat, t.checked);
    } else if (t.matches('[data-clean-model]')) {
      toggleCleanModel(t.dataset.cleanModel, t.checked);
    } else if (t.matches('[data-clean-age]')) {
      RK.clean.older = t.value;
      t.classList.remove('is-invalid');
      RK.updateRunPanel();
    }
  }

  function bindGlobalEvents() {
    document.addEventListener('click', function (ev) {
      const target = ev.target;
      if (!target || !target.closest) return;
      const themeEl = target.closest('[data-theme-set]');
      if (themeEl) { ev.preventDefault(); applyTheme(themeEl.dataset.themeSet); return; }
      const navEl = target.closest('[data-nav]');
      if (navEl) { ev.preventDefault(); navigate(navEl.dataset.nav); return; }
      const actEl = target.closest('[data-action]');
      if (actEl) { handleAction(actEl.dataset.action, actEl); return; }
      const openEl = target.closest('[data-open]');
      if (openEl) { ev.preventDefault(); openTarget(openEl.dataset.open); }
    });

    document.addEventListener('input', onFormEvent);
    document.addEventListener('change', onFormEvent);

    document.addEventListener('keydown', function (ev) {
      const key = ev.key;
      if ((ev.ctrlKey || ev.metaKey) && (key === 'k' || key === 'K')) {
        ev.preventDefault();
        if (S.paletteOpen) closeModal(); else openPalette();
        return;
      }
      if (S.paletteOpen) {
        if (key === 'ArrowDown' || key === 'ArrowUp') {
          ev.preventDefault();
          const n = S.palette.items.length;
          if (!n) return;
          S.palette.index = (S.palette.index + (key === 'ArrowDown' ? 1 : -1) + n) % n;
          highlightPalette();
          return;
        }
        if (key === 'Enter') {
          ev.preventDefault();
          runPaletteIndex(S.palette.index);
          return;
        }
      }
      if (key === 'Escape') {
        const modal = document.getElementById('modalRoot');
        if (S.paletteOpen || (modal && !modal.hidden)) { closeModal(); ev.preventDefault(); return; }
        if (S.drawerOpen) { closeActivity(); return; }
        if (document.body.classList.contains('sidebar-open')) closeSidebar();
      }
    });

    const bind = function (id, evt, fn) { const el = document.getElementById(id); if (el) el.addEventListener(evt, fn); };
    bind('openSearch', 'click', openPalette);
    bind('openActivity', 'click', openActivity);
    bind('closeActivity', 'click', closeActivity);
    bind('drawerBackdrop', 'click', closeActivity);
    bind('refreshActivity', 'click', function () { refreshJobsQuiet().then(function () { renderActivity(); }); });
    bind('sidebarToggle', 'click', function () { document.body.classList.add('sidebar-open'); });
    bind('sidebarBackdrop', 'click', closeSidebar);
    bind('resolvePill', 'click', function () { navigate('scripts'); });
    bind('modalRoot', 'mousedown', function (ev) { if (ev.target === this) closeModal(); });
    bind('modalRoot', 'pointermove', function (ev) {
      if (!S.paletteOpen || !ev.target || !ev.target.closest) return;
      const item = ev.target.closest('.palette-item');
      if (!item) return;
      const idx = Number(item.dataset.index);
      if (idx !== S.palette.index) { S.palette.index = idx; highlightPalette(); }
    });

    window.addEventListener('hashchange', function () {
      const v = RK.viewFromHash();
      if (v !== S.view) {
        S.view = v;
        RK.renderCurrent(false);
        if (v === 'overview') refreshJobsQuiet();
      }
    });

    document.addEventListener('visibilitychange', function () {
      if (!document.hidden && S.meta && !anyRunning()) refreshMeta(false).catch(function () {});
    });
  }

  function updateElapsed() {
    document.querySelectorAll('[data-elapsed]').forEach(function (el) {
      el.textContent = RK.elapsedText(el.dataset.elapsed);
    });
  }

  function hideBoot() {
    const boot = document.getElementById('boot');
    if (!boot) return;
    boot.classList.add('is-leaving');
    setTimeout(function () { boot.hidden = true; }, 430);
  }
  function showBootError(err) {
    const boot = document.getElementById('boot');
    const sub = document.getElementById('bootSub');
    if (boot) boot.classList.add('is-error');
    if (sub) sub.textContent = 'Could not reach the local Studio server (' + (err && err.message ? err.message : err) + '). Keep the Studio window open and reload this page.';
    if (window.console) console.error('ResolveKit Studio failed to start:', err);
  }

  const THEMES = ['studio', 'teal', 'warm', 'mono'];
  const THEME_KEY = 'rk_theme_v1';
  function applyTheme(name) {
    name = THEMES.indexOf(name) === -1 ? 'studio' : name;
    const root = document.documentElement;
    if (name === 'studio') root.removeAttribute('data-theme');
    else root.dataset.theme = name;
    try { localStorage.setItem(THEME_KEY, name); } catch (e) { /* ignore */ }
    document.querySelectorAll('[data-theme-set]').forEach(function (b) {
      const on = b.dataset.themeSet === name;
      b.classList.toggle('is-active', on);
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }
  RK.applyTheme = applyTheme;

  async function init() {
    let savedTheme = 'studio';
    try { savedTheme = localStorage.getItem(THEME_KEY) || 'studio'; } catch (e) { /* ignore */ }
    applyTheme(savedTheme);
    RK.applyMode(RK.getMode());
    RK.loadSavedForms();
    RK.buildNav();
    bindGlobalEvents();
    let meta, disk, jobs;
    try {
      const res = await Promise.all([
        RK.getJSON('/api/meta'),
        RK.getJSON('/api/disk').catch(function () { return null; }),
        RK.getJSON('/api/jobs').catch(function () { return { jobs: [] }; })
      ]);
      meta = res[0]; disk = res[1]; jobs = res[2];
    } catch (e) { showBootError(e); return; }
    S.meta = meta;
    S.disk = disk;
    S.jobs = (jobs && jobs.jobs) || [];
    RK.applyFormDefaults();
    RK.buildNav();
    S.view = RK.viewFromHash();
    updateBadge();
    RK.updateSidebarDisk();
    RK.updateSidebarResolve();
    RK.renderCurrent(false);
    ensurePolling();
    setInterval(updateElapsed, 1000);
    setInterval(function () {
      if (!document.hidden && !anyRunning() && !S.paletteOpen && !S.drawerOpen) refreshMeta(false).catch(function () {});
    }, 25000);
    hideBoot();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})(window.RK);
