/* ResolveKit Studio - Reel Recipe: break a reference Reel into a recipe, guide, draft + EDL */
(function (RK) {
  'use strict';

  const PAGE = 'reelrecipe';
  const RR = { data: null, slug: '', loading: false, err: '' };
  RK.reelRecipe = RR;

  const LANG_NAMES = {
    en: 'English', hi: 'Hindi', pa: 'Punjabi', ur: 'Urdu', bn: 'Bengali', ta: 'Tamil', te: 'Telugu',
    mr: 'Marathi', gu: 'Gujarati', kn: 'Kannada', ml: 'Malayalam', es: 'Spanish', fr: 'French',
    de: 'German', it: 'Italian', pt: 'Portuguese', ru: 'Russian', ar: 'Arabic', ja: 'Japanese',
    ko: 'Korean', zh: 'Chinese', id: 'Indonesian', tr: 'Turkish', nl: 'Dutch'
  };

  function esc(v) { return RK.esc(v == null ? '' : v); }
  function attr(v) { return RK.attr(v == null ? '' : v); }
  function num(v) { return String(v == null ? '' : v).trim(); }
  function pct(v) { return Math.round(Number(v) || 0) + '%'; }
  function langName(code) {
    const c = String(code || '').toLowerCase();
    if (!c) return '';
    return LANG_NAMES[c] || c.toUpperCase();
  }
  function fmtT(sec) {
    const s = Math.max(0, Number(sec) || 0);
    const m = Math.floor(s / 60);
    const r = s - m * 60;
    return m + ':' + (r < 10 ? '0' : '') + r.toFixed(1);
  }
  function mediaUrl(slug, rel) {
    return '/api/recipe/media/' + encodeURIComponent(slug) + '/' + String(rel || '').split('/').map(encodeURIComponent).join('/');
  }
  function optMeta() {
    const m = RK.state.meta || {};
    return (RR.data && RR.data.optional) || (m.reel_recipe && m.reel_recipe.optional) || {};
  }
  function lookName(id) {
    const looks = (RK.state.meta && RK.state.meta.reel_recipe && RK.state.meta.reel_recipe.looks) || [];
    const found = looks.filter(function (l) { return l.id === id; })[0];
    return found ? found.name : id;
  }

  /* ======================================================================
     Form
     ====================================================================== */
  RK.toolDefs = RK.toolDefs || {};
  RK.toolDefs.reelrecipe = {
    title: 'Reel Recipe', group: 'Create', icon: 'reel', tool: 'reelrecipe',
    eyebrow: 'Create · Reel Recipe',
    heading: 'See how any Reel is put together.',
    blurb: 'Pick a Reel you already have saved and Reel Recipe breaks it down for you: shots and b-roll, talking vs scenery, music and stems, sound effects, colour and Look, on-screen text and caption style, motion and speed ramps. You get a plain-English recipe, a step-by-step Resolve guide, a rebuilt draft video with EDL, and a ready caption file.',
    tags: ['Runs on this PC', 'Recipe + step-by-step guide', 'Draft MP4 + EDL', 'Works with Resolve free'],
    formTitle: 'Which Reel should we break down?',
    formDesc: 'Choose a Reel or short video saved on this PC. Nothing is downloaded from Instagram and nothing is uploaded.',
    readyHint: 'The recipe, guide, draft video and captions are saved in the Reel Recipe folder (state\\recipes).',
    readyTarget: 'recipes',
    defaults: function () {
      return {
        rrInput: '', rrName: '', rrTighten: '', rrStems: '1', rrOcr: '1', rrSpeech: '1',
        rrLook: 'auto', rrNoRebuild: '', rrNoLut: '', rrOcrFps: '2'
      };
    },
    form: function (view) {
      const opt = optMeta();
      const sample = (RK.state.meta && RK.state.meta.reel_recipe && RK.state.meta.reel_recipe.sample_video) || '';
      const speech = opt.whisper_model || '';
      let h = '';

      h += RK.pathField(view, {
        id: 'rrInput', label: 'Reel file', kind: 'file', filter: 'video', required: true, chips: 'media',
        placeholder: 'C:\\Videos\\my_reel.mp4',
        hint: 'An Instagram Reel you saved, or any MP4, MOV, MKV or WebM clip. Everything stays on this PC.'
      });
      if (sample) {
        h += '<div class="rr-sample-row"><button type="button" class="text-btn" data-action="rr-use-sample" data-path="' + attr(sample) + '">' +
          RK.icon('phone', 14) + ' Try the sample clip (' + esc(RK.basename(sample)) + ')</button></div>';
      }

      h += RK.sectionLabel('What to look for');
      h += RK.toggleRow(view, {
        id: 'rrStems', title: 'Split the audio into stems',
        badge: opt.demucs ? 'Demucs ready' : 'Optional add-on',
        badgeCls: opt.demucs ? 'badge-ok' : 'badge-studio',
        hint: opt.demucs
          ? 'Separates vocals, drums, bass and other instruments so you can hear how the mix is built. This is the slowest step - turn it off for a quick recipe.'
          : 'Needs the optional Demucs add-on (free, runs on this PC). Without it the recipe still covers loudness, beat and speech.'
      });
      h += RK.toggleRow(view, {
        id: 'rrSpeech', title: 'Write down what is said',
        badge: speech ? ('Speech model: ' + speech) : 'Open Setup &amp; Help',
        badgeCls: speech ? 'badge-ok' : 'badge-studio',
        hint: speech
          ? 'Uses the speech model already on this PC (no download). Gives you a transcript and fills the caption file when there is no on-screen text.'
          : 'No speech model is downloaded yet, so speech is skipped without downloading anything. Open Setup &amp; Help to add one.'
      });
      h += RK.toggleRow(view, {
        id: 'rrOcr', title: 'Read on-screen text and guess the caption style',
        badge: opt.rapidocr ? 'RapidOCR ready' : 'Optional add-on',
        badgeCls: opt.rapidocr ? 'badge-ok' : 'badge-studio',
        hint: opt.rapidocr
          ? 'Reads titles, captions and lower-thirds on every sampled frame, then matches the caption style to the nearest built-in style.'
          : 'Needs the optional RapidOCR add-on (free, runs on this PC). Without it on-screen text is skipped.'
      });
      h += RK.toggleRow(view, {
        id: 'rrTighten', title: 'Tighten long silent gaps in the draft',
        hint: 'Trims pauses longer than about 0.7 seconds out of the rebuilt draft so the pacing feels sharper. The recipe still describes the original.'
      });

      h += RK.sectionLabel('Colour in the draft');
      const lookOpts = [
        { value: 'auto', label: 'Auto — bake the closest Look (only if it matches 50% or more)' },
        { value: 'none', label: 'None — keep the original grade' }
      ];
      (((RK.state.meta || {}).reel_recipe || {}).looks || []).forEach(function (l) {
        lookOpts.push({ value: l.id, label: 'Always use ' + l.name });
      });
      h += RK.selectField(view, {
        id: 'rrLook', label: 'Look baked into draft.mp4', options: lookOpts,
        hint: 'The recipe always reports the closest built-in Look. This only decides whether it is burned into the rebuilt draft video.'
      });

      /* Advanced-only options */
      let adv = '';
      adv += RK.textField(view, {
        id: 'rrName', label: 'Recipe name (optional)', placeholder: 'Beach walk reel', maxlength: 60,
        hint: 'Used for the recipe folder name and titles. Leave empty to use the file name.'
      });
      adv += RK.toggleRow(view, {
        id: 'rrNoRebuild', title: 'Skip rebuilding the draft video',
        hint: 'Writes the recipe, guide, storyboard and caption file only - faster, no draft.mp4 or draft.edl.'
      });
      adv += RK.toggleRow(view, {
        id: 'rrNoLut', title: 'Never bake a Look LUT into the draft',
        hint: 'Keeps the draft colours untouched even when a Look matches well. The recipe still names the closest Look.'
      });
      adv += RK.numField(view, {
        id: 'rrOcrFps', label: 'Text scan frames per second', placeholder: '2', min: 0.25, max: 8, step: 0.25,
        hint: 'How often the on-screen text reader samples a frame. Higher catches fast captions but takes longer. Default 2.'
      });
      h += RK.details('More options (advanced)', adv, false, true);
      return h;
    },
    args: function (view) {
      const a = ['-i', num(RK.fv(view, 'rrInput'))];
      const name = num(RK.fv(view, 'rrName'));
      if (name) a.push('--name', name);
      if (!RK.fc(view, 'rrStems')) a.push('--no-stems');
      if (!RK.fc(view, 'rrOcr')) a.push('--no-ocr');
      if (!RK.fc(view, 'rrSpeech')) a.push('--no-speech');
      if (RK.fc(view, 'rrTighten')) a.push('--tighten');
      if (RK.fc(view, 'rrNoRebuild')) a.push('--no-rebuild');
      if (RK.fc(view, 'rrNoLut')) a.push('--no-lut');
      const look = RK.fv(view, 'rrLook', 'auto');
      if (look && look !== 'auto') a.push('--look', look);
      const fps = num(RK.fv(view, 'rrOcrFps'));
      if (fps && isFinite(Number(fps)) && Math.abs(Number(fps) - 2) > 0.001) a.push('--ocr-fps', fps);
      return a;
    },
    validate: function (view) {
      if (!num(RK.fv(view, 'rrInput'))) return { ok: false, msg: 'Choose a Reel file to break down.', field: 'rrInput' };
      const fps = num(RK.fv(view, 'rrOcrFps'));
      if (fps && (!isFinite(Number(fps)) || Number(fps) < 0.25 || Number(fps) > 8)) {
        return { ok: false, msg: 'Text scan frames per second must be between 0.25 and 8.', field: 'rrOcrFps' };
      }
      return { ok: true };
    },
    label: function (view) {
      const base = RK.basename(num(RK.fv(view, 'rrInput'))) || 'reel';
      return 'Reel Recipe · ' + base + (RK.fc(view, 'rrNoRebuild') ? ' · no draft' : '');
    },
    outputs: function () {
      return [
        { label: 'Recipes folder', target: 'recipes', icon: 'folder' }
      ];
    }
  };

  /* ======================================================================
     Results panel: loading + painting
     ====================================================================== */
  function ensureHost() {
    const root = document.getElementById('viewRoot');
    if (!root) return null;
    let host = document.getElementById('rrResults');
    if (!host) {
      const col = root.querySelector('.tool-form-col');
      if (!col) return null;
      host = document.createElement('div');
      host.id = 'rrResults';
      host.className = 'rr-results';
      col.appendChild(host);
    }
    return host;
  }

  function runningJob() {
    const id = RK.state.pageJob && RK.state.pageJob[PAGE];
    const e = id && RK.state.jobEntries && RK.state.jobEntries[id];
    return e && e.status === 'running' ? e : null;
  }

  function paint() {
    const host = ensureHost();
    if (!host) return;
    const d = RR.data;
    let h = '';
    const running = runningJob();
    if (running) {
      h += '<section class="panel rr-loading">' + RK.icon('refresh', 14, 'spin') +
        ' Working on <strong>' + esc(running.label || 'your Reel') + '</strong> — live progress is on the right. Results appear here as soon as it finishes.</section>';
    }
    if (RR.err) {
      h += RK.note('danger', 'Could not load saved recipes: ' + esc(RR.err));
    }
    if (!d && RR.loading) {
      h += '<section class="panel rr-loading">Loading your saved recipes…</section>';
    } else if (d) {
      if (d.recipe) h += renderRecipe(d.recipe, d);
      else h += renderEmpty();
      h += renderSaved(d);
    }
    host.innerHTML = h;
  }

  async function loadLatest(slug, quiet) {
    const host = ensureHost();
    if (!host) return;
    RR.loading = true;
    RR.err = '';
    if (!quiet) paint();
    try {
      const q = slug ? ('?slug=' + encodeURIComponent(slug)) : '';
      const d = await RK.getJSON('/api/recipe/latest' + q);
      if (d && d.recipe) {
        RR.data = d;
        RR.slug = d.recipe.slug || '';
      } else if (slug) {
        RR.err = 'That saved recipe could not be found - it may have been deleted.';
        if (!RR.data) { try { RR.data = await RK.getJSON('/api/recipe/latest'); RR.slug = (RR.data.recipe && RR.data.recipe.slug) || ''; } catch (e) { /* ignore */ } }
      } else {
        RR.data = d;
        RR.slug = '';
      }
    } catch (e) {
      RR.err = e.message || String(e);
    }
    RR.loading = false;
    paint();
  }

  function renderEmpty() {
    const opt = optMeta();
    const dots = [
      ['Audio stems (Demucs)', !!opt.demucs, opt.demucs ? 'ready' : 'optional - not installed'],
      ['On-screen text (RapidOCR)', !!opt.rapidocr, opt.rapidocr ? 'ready' : 'optional - not installed'],
      ['Speech model', !!opt.whisper_model, opt.whisper_model ? (opt.whisper_model + ' cached') : 'none cached - speech is skipped']
    ];
    let h = '<section class="panel rr-card">' +
      '<div class="rr-empty"><span class="rr-empty-ico">' + RK.icon('reel', 20) + '</span>' +
      '<div class="rr-empty-copy"><strong>No recipe yet</strong>' +
      '<span>Pick a Reel above and press <strong>Run</strong>. In a minute or two you get the recipe, a step-by-step Resolve guide, a rebuilt draft video with EDL, a storyboard and a caption file. Saved recipes show up here.</span></div></div>' +
      '<div class="rr-opt-line">' + dots.map(function (r) {
        return '<span><i class="rr-dot ' + (r[1] ? 'is-ok' : 'is-warn') + '"></i>' + esc(r[0]) + ': ' + esc(r[2]) + '</span>';
      }).join('') + '</div>' +
      (opt.demucs && opt.rapidocr ? '' : '<div class="field-hint" style="margin-top:8px">Optional add-ons are listed in <code>requirements-optional.txt</code> and in Setup &amp; Help. Reel Recipe works without them.</div>') +
      '</section>';
    return h;
  }

  /* ---------------------------------------------------------------------
     Recipe renderers
     --------------------------------------------------------------------- */
  function tag(text, cls) {
    return '<span class="rr-tag' + (cls ? ' ' + cls : '') + '">' + esc(text) + '</span>';
  }
  function fileLink(slug, rel, label, cls) {
    return '<a class="rr-file' + (cls ? ' ' + cls : '') + '" href="' + attr(mediaUrl(slug, rel)) + '" target="_blank" rel="noopener">' +
      RK.icon('file', 14) + esc(label) + '</a>';
  }
  function kindClass(kind) {
    if (kind === 'talking_head' || kind === 'presenter') return ' is-talk';
    if (kind === 'broll' || kind === 'broll_vo' || kind === 'still_card') return ' is-broll';
    return '';
  }

  function renderRecipe(rec, payload) {
    const slug = rec.slug || '';
    const s = rec.summary || {};
    const info = rec.input || {};
    const files = rec.files || {};
    const draft = rec.draft || {};
    const audio = rec.audio || {};
    const color = rec.color || {};
    const text = rec.text || {};
    const caps = text.captions || {};
    const speech = audio.speech || {};
    const stems = audio.stems || {};
    const loud = audio.loudness || {};
    const trans = rec.transitions || {};
    const shots = rec.shots || [];
    const ramps = rec.ramps || [];
    const capsFile = rec.captions_file || {};
    let h = '';

    /* ---- Header ---- */
    const audioTxt = info.has_audio
      ? ('audio ' + esc(info.audio_codec || 'present') + (info.audio_channels ? ' ' + esc(info.audio_channels) + ' ch' : ''))
      : 'no audio track';
    const tags = [];
    tags.push(tag(shots.length + ' shot' + (shots.length === 1 ? '' : 's'), 'is-accent'));
    if (trans.cuts) tags.push(tag(trans.cuts + ' cut' + (trans.cuts === 1 ? '' : 's')));
    if (s.talking_shots) tags.push(tag(s.talking_shots + ' talking'));
    if (s.broll_shots) tags.push(tag(s.broll_shots + ' b-roll'));
    if (color.look_id) tags.push(tag('Look: ' + color.look_name + ' · ' + pct(color.match_pct) + ' match'));
    if (caps.detected) tags.push(tag('Caption style: ' + caps.style_name));
    tags.push(tag(draft.ok ? 'Draft + EDL ready' : 'No draft', draft.ok ? 'is-ok' : 'is-warn'));
    h += '<section class="panel rr-card rr-head">' +
      '<div class="rr-head-top"><div class="rr-head-copy">' +
        '<div class="eyebrow">Your recipe' + (rec.created_local ? ' · ' + esc(rec.created_local) : '') + '</div>' +
        '<h2>' + esc(rec.name || 'Reel') + '</h2>' +
        '<p>From <code>' + esc(info.name || '') + '</code> · ' + esc(info.resolution || '') + ' (' + esc(info.aspect || '') + ' ' + esc(info.orientation || '') + ')' +
          ' · ' + esc(String(info.fps != null ? info.fps : '')) + ' fps · ' + fmtT(rec.duration) + ' · ' + esc(String(info.size_mb != null ? info.size_mb : '?')) + ' MB · ' + audioTxt + '</p>' +
        '<div class="rr-tags">' + tags.join('') + '</div>' +
      '</div><div class="rr-head-actions">' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="rr-open-folder" data-slug="' + attr(slug) + '">' + RK.icon('folder', 14) + ' Open folder</button>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="rr-refresh" data-slug="' + attr(slug) + '">' + RK.icon('refresh', 14) + ' Refresh</button>' +
      '</div></div></section>';

    /* ---- In one minute ---- */
    const hl = rec.highlights || [];
    h += '<section class="panel rr-card">' +
      '<div class="rr-card-head"><h3>' + RK.icon('book', 15) + ' In one minute</h3><span class="rr-card-sub">Plain-English summary</span></div>' +
      (hl.length ? '<ul class="rr-highlights">' + hl.map(function (x) { return '<li>' + esc(x) + '</li>'; }).join('') + '</ul>'
                 : '<div class="rr-card-sub">No summary was written for this recipe.</div>') +
      (rec.notes || []).map(function (n) { return RK.note('warn', esc(n)); }).join('') +
      '</section>';

    /* ---- Files + Resolve hint ---- */
    let fileBtns = '';
    if (draft.ok && files.draft) fileBtns += fileLink(slug, files.draft, 'draft.mp4', 'is-primary');
    if (files.edl) fileBtns += fileLink(slug, files.edl, 'draft.edl');
    if (files.srt) fileBtns += fileLink(slug, files.srt, 'captions.srt');
    if (files.storyboard) fileBtns += fileLink(slug, files.storyboard, 'storyboard.jpg');
    if (files.recipe_md) {
      fileBtns += '<button type="button" class="rr-file" data-action="rr-copy" data-slug="' + attr(slug) + '" data-file="recipe.md">' +
        RK.icon('copy', 14) + 'Copy recipe</button>';
    }
    if (files.guide_md) {
      fileBtns += '<button type="button" class="rr-file" data-action="rr-copy" data-slug="' + attr(slug) + '" data-file="guide.md">' +
        RK.icon('copy', 14) + 'Copy guide</button>';
    }
    h += '<section class="panel rr-card">' +
      '<div class="rr-card-head"><h3>' + RK.icon('download', 15) + ' Ready-to-use files</h3><span class="rr-card-sub">Saved in state\\recipes\\' + esc(slug) + '</span></div>' +
      '<div class="rr-files">' + fileBtns + '</div>' +
      '<div class="rr-resolve-hint"><strong>Finish it in DaVinci Resolve:</strong> open your project, then choose <code>Workspace › Scripts › kit_15 Reel Recipe</code>. ' +
        'It imports the draft, creates a timeline, adds coloured markers for cuts, b-roll, SFX, ramps and text, and puts the captions on ST1. ' +
        '<code>guide.md</code> walks through the rest, step by step.</div>' +
      '</section>';

    /* ---- Draft + storyboard ---- */
    const hasBoard = !!files.storyboard;
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('monitor', 15) + ' Watch the rebuild</h3>' +
      '<span class="rr-card-sub">' + (draft.ok ? 'Rebuilt from the reel\'s own shots' : 'Draft not rendered') + '</span></div>';
    if (draft.ok) {
      h += '<div class="rr-media-grid' + (hasBoard ? ' has-board' : '') + '">' +
        '<div><div class="rr-video-wrap"><video controls preload="metadata" playsinline src="' + attr(mediaUrl(slug, files.draft || 'draft.mp4')) + '"></video></div>' +
        '<div class="rr-media-cap"><strong>' + esc(draft.summary || 'Draft rebuilt') + '</strong>' +
          (draft.look_name ? ' · Look: ' + esc(draft.look_name) : '') +
          (draft.tightened ? ' · silent gaps tightened' + (draft.removed_sec ? ' (' + Number(draft.removed_sec).toFixed(1) + 's removed)' : '') : '') +
          (files.edl ? ' · cut list: <a href="' + attr(mediaUrl(slug, files.edl)) + '" target="_blank" rel="noopener">draft.edl</a>' : '') + '</div></div>' +
        (hasBoard ? '<div><div class="rr-board-wrap"><img src="' + attr(mediaUrl(slug, files.storyboard)) + '" alt="Storyboard of the reel\'s shots" loading="lazy"></div>' +
          '<div class="rr-media-cap"><strong>Storyboard</strong> · every shot with its number and start time.</div></div>' : '') +
        '</div>';
    } else {
      h += '<div class="rr-media-none"><strong>No draft video for this recipe.</strong> ' + esc(draft.note || 'Draft rebuild was turned off.') + '</div>';
      if (hasBoard) {
        h += '<div class="rr-media-grid" style="margin-top:10px"><div><div class="rr-board-wrap"><img src="' + attr(mediaUrl(slug, files.storyboard)) + '" alt="Storyboard of the reel\'s shots" loading="lazy"></div>' +
          '<div class="rr-media-cap"><strong>Storyboard</strong> · every shot with its number and start time.</div></div></div>';
      }
    }
    h += '</section>';

    /* ---- Shot list ---- */
    const fadeIn = Number(trans.fade_in) || 0;
    const fadeOut = Number(trans.fade_out) || 0;
    const dis = trans.dissolves || [];
    let shotSub = shots.length + ' shot' + (shots.length === 1 ? '' : 's') + ' · ' + Number(trans.cuts || 0) + ' cut' + (Number(trans.cuts || 0) === 1 ? '' : 's');
    if (dis.length) shotSub += ' · ' + dis.length + ' dissolve' + (dis.length === 1 ? '' : 's');
    if (fadeIn) shotSub += ' · fade in ' + fadeIn.toFixed(1) + 's';
    if (fadeOut) shotSub += ' · fade out ' + fadeOut.toFixed(1) + 's';
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('scissors', 15) + ' Shot list</h3><span class="rr-card-sub">' + esc(shotSub) + '</span></div><div class="rr-shots">';
    shots.forEach(function (sh) {
      const m = sh.motion || {};
      const f = sh.face || {};
      const fr = sh.framing || {};
      const kind = sh.kind_label || sh.kind || 'Shot';
      const thumb = sh.thumb
        ? '<div class="rr-shot-thumb"><img src="' + attr(mediaUrl(slug, sh.thumb)) + '" alt="Shot ' + attr(sh.index) + '" loading="lazy"></div>'
        : '<div class="rr-shot-thumb is-empty">#' + esc(sh.index) + '</div>';
      let meta = 'Motion: <strong>' + esc(m.label || 'not measured') + '</strong>';
      if (f.label && f.label !== 'No face') meta += ' · Face: ' + esc(f.label) + (f.pct ? ' (' + pct(Number(f.pct) * 100) + ' of shot)' : '');
      if (sh.speech_cover) meta += ' · Speech covers ' + pct(Number(sh.speech_cover) * 100);
      const notes = [];
      if (fr.note) notes.push(esc(fr.note));
      if (sh.ramp) {
        notes.push('<em>Possible speed change: ' + esc(sh.ramp.label || sh.ramp.kind || 'ramp') + ' (a guess)</em>');
      }
      let transTag = '';
      if (sh.transition_in && sh.transition_in !== 'start') {
        transTag = '<span class="rr-shot-kind">' + esc(sh.transition_in === 'dissolve' ? 'Dissolve in' : 'Cut in') + '</span>';
      }
      h += '<div class="rr-shot">' + thumb + '<div class="rr-shot-body">' +
        '<div class="rr-shot-top"><span class="rr-shot-num">#' + esc(sh.index) + '</span>' +
          '<span class="rr-shot-time">' + fmtT(sh.start) + ' → ' + fmtT(sh.end) + ' (' + Number(sh.duration || 0).toFixed(1) + 's)</span>' +
          '<span class="rr-shot-kind' + kindClass(sh.kind) + '">' + esc(kind) + '</span>' + transTag +
          (sh.ramp ? '<span class="rr-shot-kind">speed change?</span>' : '') + '</div>' +
        '<div class="rr-shot-meta">' + meta + '</div>' +
        (notes.length ? '<div class="rr-shot-notes">' + notes.join(' · ') + '</div>' : '') +
        '</div></div>';
    });
    if (!shots.length) h += '<div class="rr-media-none">No shots were detected.</div>';
    h += '</div>';
    const extras = [];
    if (dis.length) {
      extras.push('Dissolve' + (dis.length === 1 ? '' : 's') + ' at ' + dis.map(function (d) {
        return fmtT(d.t != null ? d.t : d.time) + (d.dur || d.duration ? ' (' + Number(d.dur || d.duration).toFixed(2) + 's)' : '');
      }).join(', ') + ' — noted in the guide, not baked into the draft so the timing stays exact.');
    }
    if (fadeIn || fadeOut) {
      extras.push('Fade ' + (fadeIn ? 'in ' + fadeIn.toFixed(1) + 's' : '') + (fadeIn && fadeOut ? ', ' : '') + (fadeOut ? 'out ' + fadeOut.toFixed(1) + 's' : '') + ' in the draft.');
    }
    if ((trans.fade_throughs || []).length) extras.push((trans.fade_throughs || []).length + ' fade-through black moment(s) detected.');
    if (extras.length) h += '<div class="rr-shot-notes" style="margin-top:9px">' + extras.map(esc).join('<br>') + '</div>';
    h += '</section>';

    /* ---- Motion & speed ramps ---- */
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('ramp', 15) + ' Speed ramps &amp; motion</h3>' +
      '<span class="rr-card-sub">' + (ramps.length ? ramps.length + ' suggestion' + (ramps.length === 1 ? '' : 's') : 'No clear speed ramp detected') + '</span></div>';
    if (ramps.length) {
      h += '<dl class="rr-kv">';
      ramps.forEach(function (rp, i) {
        const win = rp.window || rp.shot_window || [];
        const when = (rp.t_fast != null || rp.t_slow != null)
          ? ('fast around ' + fmtT(rp.t_fast || 0) + ', slow around ' + fmtT(rp.t_slow || 0) + (win.length === 2 ? ' (shot ' + fmtT(win[0]) + '–' + fmtT(win[1]) + ')' : ''))
          : '';
        h += '<dt>Suggestion ' + (i + 1) + '</dt><dd><strong>' + esc(rp.label || rp.kind || 'Speed change') + '</strong> ' +
          tag(rp.confidence || 'low', rp.confidence === 'high' ? 'is-ok' : (rp.confidence === 'medium' ? '' : 'is-warn')) +
          (rp.ratio ? ' <span class="muted">≈ ' + Number(rp.ratio).toFixed(1) + '× faster at the peak</span>' : '') +
          (when ? '<br><span class="muted">' + esc(when) + '</span>' : '') +
          (rp.note ? '<br>' + esc(rp.note) : '') + '</dd>';
      });
      h += '</dl>';
    } else {
      h += '<div class="rr-card-sub">Movement was steady in every shot, so there is no speed ramp to copy. ' +
        'Try a Speed Ramp only where the shot list says the camera moves fast.</div>';
    }
    h += '</section>';

    /* ---- Sound ---- */
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('audiofx', 15) + ' Sound, music &amp; stems</h3>' +
      '<span class="rr-card-sub">' + (audio.has_audio ? 'Everything measured on this PC' : 'No audio track') + '</span></div>';
    if (!audio.has_audio) {
      h += '<div class="rr-media-none">This reel has no audio track - silent b-roll or text-led. There is no music, speech or SFX to copy.</div>';
    } else {
      h += '<dl class="rr-kv">';
      if (loud.lufs != null) {
        h += '<dt>Loudness</dt><dd><strong>' + esc(Number(loud.lufs).toFixed(1)) + ' LUFS</strong>' +
          (loud.true_peak_db != null ? ' · true peak ' + esc(Number(loud.true_peak_db).toFixed(1)) + ' dB' : '') +
          (loud.target_note ? '<br><span class="muted">' + esc(loud.target_note) + '</span>' : '') + '</dd>';
      }
      const music = audio.music || {};
      h += '<dt>Music</dt><dd>' + (music.summary ? esc(music.summary) : 'No clear music bed detected.') +
        (audio.beat_note ? '<br><span class="muted">' + esc(audio.beat_note) + '</span>' : '') +
        (audio.bpm ? '<br><span class="muted">Tempo: ' + esc(String(Math.round(audio.bpm))) + ' BPM' + (audio.tempo_label ? ' · ' + esc(audio.tempo_label) : '') + '</span>' : '') + '</dd>';
      /* Stems */
      if (stems.status === 'done') {
        h += '<dt>Stems</dt><dd>' + (stems.summary ? esc(stems.summary) : 'Separated into four stems.') +
          (stems.feel ? '<br>' + esc(stems.feel) : '') +
          (stems.note ? '<br><span class="muted">' + esc(stems.note) + '</span>' : '') + '</dd></dl>';
        const tracks = stems.tracks || [];
        if (tracks.length) {
          h += '<div class="rr-meters">';
          tracks.forEach(function (tr) {
            const share = Math.max(0, Math.min(100, Number(tr.share_pct) || 0));
            const label = tr.file
              ? '<a href="' + attr(mediaUrl(slug, tr.file)) + '" target="_blank" rel="noopener" title="Open ' + attr(tr.file) + '">' + esc(tr.name || tr.id) + '</a>'
              : esc(tr.name || tr.id);
            h += '<div class="rr-meter"><span class="rr-meter-label">' + label + '</span>' +
              '<span class="rr-meter-track"><i class="rr-meter-fill' + (share < 1 ? ' is-dim' : '') + '" style="width:' + share + '%"></i></span>' +
              '<span class="rr-meter-val">' + esc(String(Math.round(share))) + '%</span></div>';
          });
          h += '</div>';
          h += '<div class="rr-media-cap">Vocals, drums, bass and other instruments as separate WAV files in <code>stems\\</code> — open one to hear exactly what it adds.</div>';
        }
        h += '<dl class="rr-kv" style="margin-top:9px">';
      } else if (stems.status === 'unavailable' || stems.status === 'failed' || stems.status === 'skipped') {
        h += '<dt>Stems</dt><dd><span class="muted">' + esc(stems.note || 'Stem separation did not run.') + '</span></dd>';
      }
      /* Speech */
      if (speech.status === 'done') {
        const lang = langName(speech.language);
        h += '<dt>Speech</dt><dd>' + (Number(speech.words) || 0) + ' word' + (Number(speech.words) === 1 ? '' : 's') +
          (lang ? ' · ' + esc(lang) : '') +
          (speech.coverage_pct != null ? ' · covers ' + pct(speech.coverage_pct) + ' of the reel' : '') +
          ' <span class="muted">(model: ' + esc(speech.model || 'cached') + ')</span></dd>';
        if (speech.note) h += '<dt>Speech note</dt><dd><span class="muted">' + esc(speech.note) + '</span></dd>';
      } else if (speech.status === 'unavailable' || speech.status === 'failed' || speech.status === 'skipped') {
        h += '<dt>Speech</dt><dd><span class="muted">' + esc(speech.note || 'Speech was not transcribed.') + '</span></dd>';
      }
      /* Beat sync */
      if (trans.cut_on_beat_pct != null && Number(trans.cuts || 0) > 0) {
        h += '<dt>Cuts on the beat</dt><dd><strong>' + pct(trans.cut_on_beat_pct) + '</strong> of cuts land on a musical beat</dd>';
      }
      /* SFX */
      const sfx = audio.sfx || [];
      h += '<dt>Sound effects</dt><dd>' + (audio.sfx_note ? esc(audio.sfx_note) : (sfx.length ? '' : 'No obvious standalone SFX hits found.')) + '</dd>';
      h += '</dl>';
      if (sfx.length) {
        h += '<div class="rr-table-wrap"><table class="rr-table"><thead><tr><th>Time</th><th>Likely sound</th><th>What to do</th></tr></thead><tbody>';
        sfx.forEach(function (sf) {
          h += '<tr><td class="mono">' + fmtT(sf.t) + '</td><td class="txt">' + esc(sf.label || sf.type || 'SFX') + '</td><td>' + esc(sf.note || '') + '</td></tr>';
        });
        h += '</tbody></table></div>';
      }
      if (speech.status === 'done' && speech.transcript) {
        h += '<details class="rr-more"><summary>' + RK.icon('chevronDown', 13) + ' Show transcript' + (langName(speech.language) ? ' (' + esc(langName(speech.language)) + ')' : '') + '</summary>' +
          '<div class="rr-transcript">' + esc(speech.transcript) + '</div></details>';
      }
    }
    h += '</section>';

    /* ---- Colour ---- */
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('color', 15) + ' Colour &amp; Look</h3>' +
      '<span class="rr-card-sub">' + esc(color.look_id ? ('Closest Look: ' + color.look_name) : 'No Look match') + '</span></div>';
    if (color.summary) h += '<div class="rr-look-line" style="margin-bottom:8px"><span>' + esc(color.summary.charAt(0).toUpperCase() + color.summary.slice(1)) + '.</span></div>';
    if (color.look_id) {
      const baked = !!(draft.ok && draft.look_id && draft.look_id === color.look_id);
      const notBaked = !baked && draft.ok;
      h += '<div class="rr-look-line"><strong>Closest bundled Look: ' + esc(color.look_name) + '</strong>' +
        tag(pct(color.match_pct) + ' match', Number(color.match_pct) >= 74 ? 'is-ok' : (Number(color.match_pct) >= 50 ? '' : 'is-warn')) +
        tag((color.confidence || 'low') + ' confidence') +
        (baked ? tag('baked into draft', 'is-ok') : (notBaked ? tag('not baked into draft', 'is-warn') : '')) +
        '</div>';
      if (color.look_note) h += '<div class="rr-media-cap">' + esc(color.look_note) + '.</div>';
      if (notBaked) h += '<div class="rr-media-cap">' + (Number(color.match_pct) >= 50 ? 'Look baking was turned off or overridden for this draft.' : 'The draft keeps the original grade because the match is below 50%. Pick <strong>Always use ' + esc(color.look_name) + '</strong> on the form to force it.') + '</div>';
      const alts = (color.alternatives || []).filter(function (a) { return a && a.match_pct != null; });
      if (alts.length) {
        h += '<div class="rr-media-cap" style="margin-top:7px">Other looks it resembles:</div><div class="rr-tags">' +
          alts.map(function (a) { return tag(a.name + ' · ' + pct(a.match_pct)); }).join('') + '</div>';
      }
      if ((color.adjustments || []).length) {
        h += '<div class="rr-media-cap" style="margin-top:8px"><strong>Grade tweaks to get closer:</strong> ' +
          esc((color.adjustments || []).map(function (a) { return typeof a === 'string' ? a : (a.label || a.note || JSON.stringify(a)); }).join(' · ')) + '</div>';
      }
    } else if (color.note) {
      h += '<div class="rr-media-cap">' + esc(color.note) + '</div>';
    }
    const st = color.stats || {};
    if (Object.keys(st).length) {
      function signed(v) { const n = Number(v) || 0; return (n > 0 ? '+' : '') + n.toFixed(2); }
      const statRows = [
        ['Brightness', pct((Number(st.brightness) || 0) * 100)],
        ['Colour strength', pct((Number(st.saturation) || 0) * 100)],
        ['Contrast', pct((Number(st.contrast) || 0) * 100)],
        ['Warm / cool', signed(st.warmth)],
        ['Black lift', Number(st.black_lift || 0).toFixed(2)],
        ['Shadow tint', signed(st.shadow_tint)],
        ['Highlight tint', signed(st.highlight_tint)]
      ];
      h += '<dl class="rr-kv" style="margin-top:10px">' + statRows.map(function (r) {
        return '<dt>' + esc(r[0]) + '</dt><dd>' + esc(r[1]) + '</dd>';
      }).join('') + '</dl>';
    }
    const pal = color.palette || [];
    if (pal.length) {
      h += '<div class="rr-media-cap" style="margin-top:10px"><strong>Main colours in the reel:</strong></div><div class="rr-palette">' +
        pal.map(function (p) {
          return '<span class="rr-swatch"><i style="background:' + attr(p.hex || '#000') + '"></i><span>' + esc(p.name || 'Colour') +
            (p.weight != null ? ' · ' + Math.round(Number(p.weight) * 100) + '%' : '') + '<code>' + esc(String(p.hex || '').toUpperCase()) + '</code></span></span>';
        }).join('') + '</div>';
    }
    h += '</section>';

    /* ---- On-screen text + caption style ---- */
    h += '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('captions', 15) + ' On-screen text &amp; caption style</h3>' +
      '<span class="rr-card-sub">' + (caps.detected ? ('Style match: ' + caps.style_name + ' · ' + pct(caps.match_pct)) : 'No caption style matched') + '</span></div>';
    if (text.ocr_status === 'skipped') {
      h += '<div class="rr-media-none">' + esc(text.note || 'Reading on-screen text was turned off for this run.') + '</div>';
    } else if (text.ocr_status === 'unavailable' || text.ocr_status === 'failed') {
      h += '<div class="rr-media-none">' + esc(text.note || 'On-screen text could not be read.') + '</div>';
    } else if (caps.detected) {
      h += '<div class="rr-look-line"><strong>Caption style: ' + esc(caps.style_name) + '</strong>' +
        (caps.style_category ? tag(caps.style_category) : '') +
        tag(pct(caps.match_pct) + ' match', Number(caps.match_pct) >= 74 ? 'is-ok' : (Number(caps.match_pct) >= 50 ? '' : 'is-warn')) +
        tag((caps.confidence || 'low') + ' confidence') + '</div>';
      if (caps.style_blurb) h += '<div class="rr-media-cap">' + esc(caps.style_blurb) + '</div>';
      if (caps.note) h += '<div class="rr-media-cap">' + esc(caps.note) + '</div>';
      const alts = (caps.alternatives || []).filter(function (a) { return a && a.match_pct != null; });
      if (alts.length) {
        h += '<div class="rr-media-cap" style="margin-top:7px">Other styles it resembles:</div><div class="rr-tags">' +
          alts.map(function (a) { return tag(a.name + ' · ' + pct(a.match_pct)); }).join('') + '</div>';
      }
      h += '<div class="rr-media-cap" style="margin-top:8px">Open <strong>Style Studio</strong> in ResolveKit Studio to preview and render this style, then place the SRT on ST1 (kit_15 or kit_06).</div>';
    } else if (text.note) {
      h += '<div class="rr-media-cap">' + esc(text.note) + '</div>';
    }
    const tracks = text.tracks || [];
    if (tracks.length) {
      const posName = { top: 'Top', middle: 'Middle', center: 'Centre', bottom: 'Bottom', lower: 'Lower third' };
      h += '<div class="rr-table-wrap"><table class="rr-table"><thead><tr><th>Start</th><th>Length</th><th>Where</th><th>Role</th><th>Text</th><th>Colours</th></tr></thead><tbody>';
      tracks.forEach(function (tr) {
        const txt = tr.text != null ? String(tr.text) : ((tr.texts || []).slice(0, 4).join(' / '));
        const cols = (tr.colors || []).join(', ');
        h += '<tr><td class="mono">' + fmtT(tr.start) + '</td><td class="mono">' + Number(tr.duration != null ? tr.duration : (Number(tr.end || 0) - Number(tr.start || 0))).toFixed(1) + 's</td>' +
          '<td>' + esc(posName[tr.position] || tr.position || '') + '</td><td>' + esc(tr.role_label || tr.role || '') + '</td>' +
          '<td class="txt">' + esc(txt) + (tr.changes > 1 ? ' <span class="muted">(' + esc(String(tr.changes)) + ' changes)</span>' : '') + '</td>' +
          '<td>' + esc(cols) + '</td></tr>';
      });
      h += '</tbody></table></div>';
      if (text.text_share_pct != null) h += '<div class="rr-media-cap">Text is on screen for about ' + pct(text.text_share_pct) + ' of the reel.</div>';
    } else if (text.ocr_status === 'done') {
      h += '<div class="rr-media-cap" style="margin-top:8px">No on-screen titles or captions were read in this reel.</div>';
    }
    /* Caption file */
    if (files.srt) {
      const srcTxt = capsFile.source === 'speech' ? 'from the spoken words' : 'from the on-screen captions';
      h += '<div class="rr-resolve-hint" style="margin-top:10px"><strong>captions.srt is ready</strong> — ' + esc(String(capsFile.cues || 0)) + ' cue' + (Number(capsFile.cues) === 1 ? '' : 's') + ' ' + srcTxt +
        '. <a href="' + attr(mediaUrl(slug, files.srt)) + '" target="_blank" rel="noopener" style="color:var(--accent-text)">Open captions.srt</a></div>';
    } else if (text.ocr_status === 'done' || speech.status === 'done') {
      h += '<div class="rr-media-cap" style="margin-top:8px">No caption file was written (no on-screen captions or speech were found).</div>';
    }
    h += '</section>';

    /* ---- Optional tools used ---- */
    const optNow = payload.optional || {};
    h += '<div class="rr-opt-line">' +
      '<span><i class="rr-dot ' + (optNow.demucs ? 'is-ok' : 'is-warn') + '"></i>Demucs stems: ' + (optNow.demucs ? 'available' : 'not installed') + '</span>' +
      '<span><i class="rr-dot ' + (optNow.rapidocr ? 'is-ok' : 'is-warn') + '"></i>RapidOCR text reader: ' + (optNow.rapidocr ? 'available' : 'not installed') + '</span>' +
      '<span><i class="rr-dot ' + (optNow.whisper_model ? 'is-ok' : 'is-warn') + '"></i>Speech model: ' + esc(optNow.whisper_model || 'none cached') + '</span>' +
      '<span>Everything ran on this PC.</span></div>';
    return h;
  }

  /* ======================================================================
     Saved recipes
     ====================================================================== */
  function renderSaved(payload) {
    const saved = payload.saved || [];
    let h = '<section class="panel rr-card"><div class="rr-card-head"><h3>' + RK.icon('history', 15) + ' Saved recipes</h3>' +
      '<span class="rr-card-sub">' + saved.length + ' saved · newest first</span></div>';
    if (!saved.length) {
      h += '<div class="rr-card-sub">Nothing saved yet.</div></section>';
      return h;
    }
    h += '<div class="rr-saved">';
    saved.forEach(function (r) {
      const cur = RR.data && RR.data.recipe && r.slug === RR.data.recipe.slug;
      const bits = [];
      if (r.created_local) bits.push(r.created_local);
      bits.push((r.shots || 0) + ' shot' + (r.shots === 1 ? '' : 's'));
      if (r.duration != null) bits.push(fmtT(r.duration));
      if (r.look_name) bits.push(r.look_name);
      if (r.has_stems) bits.push('stems');
      if (r.caption_style) bits.push(r.caption_style);
      h += '<div class="rr-saved-row' + (cur ? ' is-current' : '') + '">' +
        '<div class="rr-saved-copy"><strong>' + esc(r.name || r.slug) + (cur ? ' · showing' : '') + '</strong><span>' + esc(bits.join(' · ')) + '</span></div>' +
        '<div class="rr-saved-actions">' +
          '<button type="button" class="rr-icon-btn" data-action="rr-open-slug" data-slug="' + attr(r.slug) + '" title="Show this recipe" aria-label="Show ' + attr(r.name || r.slug) + '">' + RK.icon('eye', 14) + '</button>' +
          '<button type="button" class="rr-icon-btn" data-action="rr-open-folder" data-slug="' + attr(r.slug) + '" title="Open recipe folder" aria-label="Open folder for ' + attr(r.name || r.slug) + '">' + RK.icon('folder', 14) + '</button>' +
          '<button type="button" class="rr-icon-btn is-danger" data-action="rr-delete" data-slug="' + attr(r.slug) + '" data-name="' + attr(r.name || r.slug) + '" title="Delete this recipe" aria-label="Delete ' + attr(r.name || r.slug) + '">' + RK.icon('trash', 14) + '</button>' +
        '</div></div>';
    });
    h += '</div><div class="rr-media-cap" style="margin-top:9px">Recipes are plain files in <code>state\\recipes\\</code>. Deleting one removes its folder (recipe, draft, stems and thumbnails).</div></section>';
    return h;
  }

  /* ======================================================================
     Actions
     ====================================================================== */
  function scrollToResults() {
    const host = document.getElementById('rrResults');
    if (host && host.scrollIntoView) { try { host.scrollIntoView({ behavior: 'smooth', block: 'start' }); } catch (e) { host.scrollIntoView(); } }
  }

  async function copyDoc(slug, file, el) {
    const okFiles = { 'recipe.md': 1, 'guide.md': 1 };
    if (!okFiles[file]) return;
    const res = await fetch(mediaUrl(slug, file), { cache: 'no-store' });
    if (!res.ok) throw new Error('Could not read ' + file);
    const text = await res.text();
    await RK.copyText(text);
    RK.toast('ok', 'Copied', file + ' copied to the clipboard.');
    if (el && document.body.contains(el)) {
      const old = el.dataset.oldLabel || el.innerHTML;
      el.dataset.oldLabel = old;
      el.innerHTML = RK.icon('check', 14) + ' Copied';
      setTimeout(function () { if (document.body.contains(el)) el.innerHTML = old; }, 1600);
    }
  }

  function useSample(path) {
    if (!path) return;
    RK.formOf(PAGE).rrInput = path;
    RK.saveForms();
    const input = document.getElementById(RK.fieldId('rrInput'));
    if (input) { input.value = path; input.classList.remove('is-invalid'); try { input.focus(); } catch (e) { /* ignore */ } }
    if (RK.updateRunPanel) RK.updateRunPanel();
    RK.toast('info', 'Sample clip chosen', RK.basename(path) + ' is ready - press Run.');
  }

  RK.rrAction = async function (action, el) {
    const d = (el && el.dataset) || {};
    try {
      if (action === 'rr-refresh') {
        await loadLatest(d.slug || RR.slug, true);
        RK.toast('info', 'Recipes refreshed', 'Showing the latest saved files.');
      } else if (action === 'rr-open-slug') {
        await loadLatest(d.slug);
        scrollToResults();
      } else if (action === 'rr-open-folder') {
        const res = await RK.postJSON('/api/recipe/open', { target: d.slug ? 'recipe' : 'all', slug: d.slug || '' });
        if (res && res.path) RK.toast('ok', 'Opened folder', res.path);
      } else if (action === 'rr-copy') {
        await copyDoc(d.slug, d.file, el);
      } else if (action === 'rr-delete') {
        const name = d.name || d.slug || 'this recipe';
        if (!window.confirm('Delete the recipe "' + name + '"?\n\nThis removes its folder (recipe, draft video, stems, storyboard and caption file) from state\\recipes.')) return;
        await RK.postJSON('/api/recipe/delete', { slug: d.slug });
        RK.toast('ok', 'Recipe deleted', name);
        if (RR.slug === d.slug) RR.slug = '';
        await loadLatest('');
      } else if (action === 'rr-use-sample') {
        useSample(d.path || '');
      } else if (action === 'rr-go-setup') {
        location.hash = '#setup';
      }
    } catch (e) {
      RK.toast('err', 'Reel Recipe', e.message || String(e));
    }
  };

  /* ======================================================================
     Hooks (chained so earlier page hooks keep working)
     ====================================================================== */
  const prevPageReady = RK.onPageReady;
  RK.onPageReady = function (view, def) {
    if (typeof prevPageReady === 'function') { try { prevPageReady(view, def); } catch (e) { /* ignore */ } }
    if (view === PAGE) {
      RR.data = null;
      ensureHost();
      RR.loading = true;
      paint();
      loadLatest(RR.slug || '', true);
    }
  };

  const prevJobFinished = RK.onJobFinished;
  RK.onJobFinished = function (entry) {
    if (typeof prevJobFinished === 'function') { try { prevJobFinished(entry); } catch (e) { /* ignore */ } }
    if (!entry || entry.tool !== 'reelrecipe') return;
    if (entry.status === 'done') {
      RR.slug = '';
      if (RK.state.view === PAGE) {
        RK.toast('ok', 'Reel Recipe ready', 'Recipe, guide and draft saved.');
        loadLatest('', true).then(function () { scrollToResults(); });
      }
    } else if (entry.status === 'failed' && RK.state.view === PAGE) {
      loadLatest(RR.slug || '', true);
    }
  };
})(window.RK);
