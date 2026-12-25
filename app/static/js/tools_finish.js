/* ResolveKit Studio — tool pages, part 2 (Finish + Automate + System) */
(function (RK) {
  'use strict';
  RK.toolDefs = RK.toolDefs || {};

  function num(v) { return String(v == null ? '' : v).trim(); }
  function badNumber(v) { return num(v) !== '' && !isFinite(Number(num(v))); }
  function meta() { return RK.state.meta || {}; }

  /* ======================================================================
     AUDIO FX
     ====================================================================== */
  RK.toolDefs.audiofx = {
    title: 'Audio FX', group: 'Cut & finish', icon: 'audiofx', tool: 'audiofx',
    eyebrow: 'Cut & finish · Audio FX', heading: 'Broadcast-clean sound, one click.',
    blurb: 'Denoise and loudness-normalise dialogue, duck music under a voice, or pull beat timestamps for marker-perfect cuts. Every bit of processing runs locally with ffmpeg.',
    tags: ['Denoise + loudnorm', 'Voice-over ducking', 'Beat detection'],
    formTitle: 'Audio task', formDesc: 'Pick a job. Each one writes its result into state\\audio.',
    readyHint: 'Outputs land in state\\audio.',
    readyTarget: 'audio',
    defaults: function () { return { tab: 'clean' }; },
    form: function (view) {
      const tab = RK.fv(view, 'tab', 'clean');
      let h = RK.tabsBar(view, [
        { key: 'clean', label: 'Clean voice', icon: 'mic' },
        { key: 'duck', label: 'Duck music', icon: 'music' },
        { key: 'beats', label: 'Find beats', icon: 'audiofx' }
      ], tab);
      h += '<div class="tab-pane">';
      if (tab === 'clean') {
        h += RK.pathField(view, {
          id: 'af-input', label: 'Voice clip', kind: 'file', filter: 'media', required: true, chips: 'media',
          placeholder: 'C:\\Videos\\interview.wav', hint: 'Video or audio with dialogue.'
        });
        h += RK.segField(view, {
          id: 'af-denoise', label: 'Denoiser', wide: true,
          options: [
            { value: '', label: 'Default (config)' },
            { value: 'afftdn', label: 'FFmpeg afftdn' },
            { value: 'arnndn', label: 'RNN arnndn' }
          ],
          hint: 'The default comes from config.json. RNN uses the std.rnnn model listed in your config.'
        });
        h += RK.pathField(view, {
          id: 'af-out', label: 'Output file', kind: 'save', filter: 'audio',
          placeholder: 'state\\audio\\<clip>_clean.wav (default)', hint: 'Leave empty for the default name in <code>state\\audio</code>.'
        });
        h += RK.note('', 'Runs noise reduction and two-pass loudness normalisation to the target LUFS and true-peak ceiling set in <code>config.json</code>.');
      } else if (tab === 'duck') {
        h += RK.pathField(view, {
          id: 'dk-voice', label: 'Voice clip', kind: 'file', filter: 'media', required: true, chips: 'media',
          placeholder: 'C:\\Videos\\voiceover.wav', hint: 'The dialogue that should stay on top.'
        });
        h += RK.pathField(view, {
          id: 'dk-music', label: 'Music or background clip', kind: 'file', filter: 'media', required: true, chips: 'media',
          placeholder: 'C:\\Videos\\music.wav', hint: 'Automatically turns down whenever the voice is speaking.'
        });
        h += RK.pathField(view, {
          id: 'dk-out', label: 'Output file', kind: 'save', filter: 'audio',
          placeholder: 'state\\audio\\ducked.wav (default)', hint: 'Leave empty for the default name in <code>state\\audio</code>.'
        });
        h += RK.note('', 'Mixes voice and music with a <strong>sidechain-style duck</strong> so speech always stays clear.');
      } else {
        h += RK.pathField(view, {
          id: 'bt-input', label: 'Source clip', kind: 'file', filter: 'media', required: true, chips: 'media',
          placeholder: 'C:\\Videos\\music-video.mp4', hint: 'Video or audio with a steady beat.'
        });
        h += RK.toggleRow(view, {
          id: 'bt-markers', title: 'Add BEAT markers to the open timeline', badge: 'Studio only',
          hint: 'Needs the external Resolve API (Studio). On free, use the exported CSV to place cuts in Resolve.'
        });
        h += RK.note('', 'Writes a beat timestamp CSV into <code>state\\audio</code> and prints the estimated tempo.');
      }
      h += '</div>';
      return h;
    },
    args: function (view) {
      const tab = RK.fv(view, 'tab', 'clean');
      const a = [];
      if (tab === 'clean') {
        a.push('--input', num(RK.fv(view, 'af-input')), '--clean');
        const d = RK.fv(view, 'af-denoise');
        if (d) a.push('--denoise', d);
        const out = num(RK.fv(view, 'af-out')); if (out) a.push('--out', out);
      } else if (tab === 'duck') {
        a.push('--duck-voice', num(RK.fv(view, 'dk-voice')), '--music', num(RK.fv(view, 'dk-music')));
        const out = num(RK.fv(view, 'dk-out')); if (out) a.push('--out', out);
      } else {
        a.push('--input', num(RK.fv(view, 'bt-input')), '--beats');
        if (RK.fc(view, 'bt-markers')) a.push('--markers');
      }
      return a;
    },
    validate: function (view) {
      const tab = RK.fv(view, 'tab', 'clean');
      if (tab === 'clean' && !num(RK.fv(view, 'af-input'))) return { ok: false, msg: 'Choose a voice clip to clean.', field: 'af-input' };
      if (tab === 'duck') {
        if (!num(RK.fv(view, 'dk-voice'))) return { ok: false, msg: 'Choose the voice clip.', field: 'dk-voice' };
        if (!num(RK.fv(view, 'dk-music'))) return { ok: false, msg: 'Choose the music or background clip.', field: 'dk-music' };
      }
      if (tab === 'beats' && !num(RK.fv(view, 'bt-input'))) return { ok: false, msg: 'Choose a clip to analyse for beats.', field: 'bt-input' };
      return { ok: true };
    },
    label: function (view) {
      const tab = RK.fv(view, 'tab', 'clean');
      const src = tab === 'clean' ? RK.fv(view, 'af-input') : tab === 'duck' ? RK.fv(view, 'dk-voice') : RK.fv(view, 'bt-input');
      return 'Audio FX · ' + (tab === 'clean' ? 'Clean' : tab === 'duck' ? 'Duck' : 'Beats') + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function () { return [{ label: 'Audio output', target: 'audio', icon: 'audiofx' }]; }
  };

  /* ======================================================================
     COLOR
     ====================================================================== */
  RK.toolDefs.color = {
    title: 'Color', group: 'Cut & finish', icon: 'color', tool: 'color',
    eyebrow: 'Cut & finish · Color', heading: 'Know your footage. Grade it fast.',
    blurb: 'Read exposure and colour stats for any clip, apply a creative LUT to a single file, or batch-grade a whole folder of footage with the same look.',
    tags: ['Clip stats', 'LUT grading', 'Batch folder grade'],
    formTitle: 'Color task', formDesc: 'Stats are measured from the clip; LUT looks are baked in with ffmpeg. Nothing is uploaded.',
    readyHint: 'Results land in state\\color.',
    readyTarget: 'color',
    defaults: function () { return { tab: 'stats' }; },
    form: function (view) {
      const tab = RK.fv(view, 'tab', 'stats');
      let h = RK.tabsBar(view, [
        { key: 'stats', label: 'Clip stats', icon: 'eye' },
        { key: 'lut', label: 'Apply LUT', icon: 'color' },
        { key: 'batch', label: 'Batch folder', icon: 'layers' }
      ], tab);
      h += '<div class="tab-pane">';
      if (tab === 'stats') {
        h += RK.pathField(view, {
          id: 'cst-input', label: 'Clip to analyse', kind: 'file', filter: 'video', required: true, chips: 'video',
          placeholder: 'C:\\Videos\\episode01.mp4', hint: 'Any video file ffmpeg can read.'
        });
        h += RK.note('', 'Prints resolution, codec, duration, bitrate and signalstats (luma and colour averages), and saves a JSON copy in <code>state\\color</code>.');
      } else if (tab === 'lut') {
        h += RK.pathField(view, {
          id: 'clu-input', label: 'Source clip', kind: 'file', filter: 'video', required: true, chips: 'video',
          placeholder: 'C:\\Videos\\episode01.mp4', hint: 'The clip you want to grade. The split preview below updates as soon as a clip is selected.'
        });
        h += '<div id="colorPreview" class="p3-panel" data-preview="color"></div>';
        h += RK.pathField(view, {
          id: 'clu-lut', label: 'LUT file', kind: 'file', filter: 'lut', required: true, chips: 'lut',
          placeholder: 'C:\\Downloads\\look.cube', hint: 'Pick a built-in look above (it fills this path) or browse a .cube, .3dl or .look file on this PC.'
        });
        h += RK.pathField(view, {
          id: 'clu-out', label: 'Output file', kind: 'save', filter: 'video',
          placeholder: 'state\\color\\<clip>_graded.mp4 (default)', hint: 'Leave empty for the default name in <code>state\\color</code>.'
        });
      } else {
        h += RK.pathField(view, {
          id: 'cba-folder', label: 'Folder of clips', kind: 'folder', required: true,
          placeholder: 'C:\\Videos\\my_project', hint: 'Every video clip in this folder gets the same LUT.'
        });
        h += RK.pathField(view, {
          id: 'cba-lut', label: 'LUT file', kind: 'file', filter: 'lut', required: true, chips: 'lut',
          placeholder: 'C:\\Downloads\\look.cube', hint: 'The look applied to every clip in the folder.'
        });
        h += RK.note('', 'Graded clips are written to <code>state\\color\\graded</code>. Originals are never modified. Only files directly inside the folder are graded.');
      }
      h += '</div>';
      return h;
    },
    args: function (view) {
      const tab = RK.fv(view, 'tab', 'stats');
      const a = [];
      if (tab === 'stats') {
        a.push('--stats', '--input', num(RK.fv(view, 'cst-input')));
      } else if (tab === 'lut') {
        a.push('--input', num(RK.fv(view, 'clu-input')), '--lut', num(RK.fv(view, 'clu-lut')));
        const out = num(RK.fv(view, 'clu-out')); if (out) a.push('--out', out);
      } else {
        a.push('--batch', num(RK.fv(view, 'cba-folder')), '--lut', num(RK.fv(view, 'cba-lut')));
      }
      return a;
    },
    validate: function (view) {
      const tab = RK.fv(view, 'tab', 'stats');
      if (tab === 'stats' && !num(RK.fv(view, 'cst-input'))) return { ok: false, msg: 'Choose a clip to analyse.', field: 'cst-input' };
      if (tab === 'lut') {
        if (!num(RK.fv(view, 'clu-input'))) return { ok: false, msg: 'Choose a source clip to grade.', field: 'clu-input' };
        if (!num(RK.fv(view, 'clu-lut'))) return { ok: false, msg: 'Choose a LUT file (.cube, .3dl or .look).', field: 'clu-lut' };
      }
      if (tab === 'batch') {
        if (!num(RK.fv(view, 'cba-folder'))) return { ok: false, msg: 'Choose a folder of clips to grade.', field: 'cba-folder' };
        if (!num(RK.fv(view, 'cba-lut'))) return { ok: false, msg: 'Choose a LUT file (.cube, .3dl or .look).', field: 'cba-lut' };
      }
      return { ok: true };
    },
    label: function (view) {
      const tab = RK.fv(view, 'tab', 'stats');
      const src = tab === 'stats' ? RK.fv(view, 'cst-input') : tab === 'lut' ? RK.fv(view, 'clu-input') : RK.fv(view, 'cba-folder');
      return 'Color · ' + (tab === 'stats' ? 'Stats' : tab === 'lut' ? 'LUT' : 'Batch grade') + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function () { return [{ label: 'Color folder', target: 'color', icon: 'color' }]; }
  };

  /* ======================================================================
     B-ROLL
     ====================================================================== */
  RK.toolDefs.broll = {
    title: 'B-roll', group: 'Cut & finish', icon: 'broll', tool: 'broll',
    eyebrow: 'Cut & finish · B-roll & titles', heading: 'B-roll that matches the words.',
    blurb: 'Index a folder of B-roll and match it to keywords from your transcript — or generate a crisp lower-third title card and burn it onto a clip, in one pass.',
    tags: ['Keyword matching', 'Contact sheets', 'Lower-third titles'],
    formTitle: 'B-roll studio', formDesc: 'Match clips from your own library, or design a lower third. Everything stays on this PC.',
    readyHint: 'Matches, sheets and titles land in state\\broll.',
    readyTarget: 'broll',
    defaults: function () { return { tab: 'match' }; },
    form: function (view) {
      const tab = RK.fv(view, 'tab', 'match');
      let h = RK.tabsBar(view, [
        { key: 'match', label: 'Match B-roll', icon: 'search' },
        { key: 'lower', label: 'Lower third', icon: 'layers' }
      ], tab);
      h += '<div class="tab-pane">';
      if (tab === 'match') {
        h += RK.pathField(view, {
          id: 'bm-words', label: 'Words JSON', kind: 'file', filter: 'json', required: true, chips: 'words',
          placeholder: 'state\\captions\\episode01.words.json', hint: 'Transcript with word timings — from Captions or Text Edit.'
        });
        h += RK.pathField(view, {
          id: 'bm-library', label: 'B-roll library folder', kind: 'folder', required: true,
          placeholder: meta().config && meta().config.broll_library ? meta().config.broll_library : 'C:\\Videos\\B-roll',
          hint: 'Folder of clips indexed by file name and metadata.'
        });
        h += '<div class="field-grid">';
        h += RK.numField(view, { id: 'bm-max', label: 'Matches per keyword', placeholder: '4', min: 1, max: 20, step: 1, hint: 'Top candidates kept for each keyword.' });
        h += '<div class="field"></div>';
        h += '</div>';
        h += RK.toggleRow(view, { id: 'bm-sheets', title: 'Build contact sheets', hint: 'One 3×3 preview sheet per top candidate is saved in state\\broll\\sheets.' });
        h += RK.note('', 'Writes <code>&lt;name&gt;_broll.json</code> with ranked candidates for every keyword into <code>state\\broll</code>.');
      } else {
        h += RK.textField(view, { id: 'lt-title', label: 'Title', required: true, placeholder: 'Aarav Sharma', maxlength: 80, hint: 'Big bold name on the first line.' });
        h += RK.textField(view, { id: 'lt-sub', label: 'Subtitle', placeholder: 'Video Editor · Mumbai (optional)', maxlength: 100, hint: 'Leave empty for a title-only card.' });
        h += RK.pathField(view, {
          id: 'lt-png', label: 'PNG output', kind: 'save', filter: 'any',
          placeholder: 'state\\broll\\lower_third.png (default)', hint: 'Transparent PNG of the title card.'
        });
        h += RK.toggleRow(view, { id: 'lt-burn', title: 'Burn into a clip', hint: 'Overlays the PNG on a video between the start and end times.' });
        if (RK.fc(view, 'lt-burn')) {
          h += RK.pathField(view, {
            id: 'lt-burnin', label: 'Clip to overlay', kind: 'file', filter: 'video', required: true, chips: 'video',
            placeholder: 'C:\\Videos\\episode01.mp4', hint: 'The lower third is composited on top of this clip.'
          });
          h += '<div class="field-grid">';
          h += RK.numField(view, { id: 'lt-start', label: 'Start (s)', placeholder: '1.0', min: 0, step: 0.1 });
          h += RK.numField(view, { id: 'lt-end', label: 'End (s)', placeholder: '6.0', min: 0, step: 0.1, hint: 'When the title disappears.' });
          h += '</div>';
          h += RK.pathField(view, {
            id: 'lt-out', label: 'Burned video output', kind: 'save', filter: 'video', required: true,
            placeholder: 'state\\broll\\lower_third_demo.mp4', hint: 'Required when burning. Use an .mp4 path.'
          });
        }
        h += RK.note('', 'Writes the PNG (and optionally the burned clip) into <code>state\\broll</code>.');
        h += '<div id="brollGallery" class="p3-panel" data-preview="broll"></div>';
      }
      h += '</div>';
      return h;
    },
    args: function (view) {
      const tab = RK.fv(view, 'tab', 'match');
      const a = [];
      if (tab === 'match') {
        a.push('--words', num(RK.fv(view, 'bm-words')), '--library', num(RK.fv(view, 'bm-library')));
        const max = num(RK.fv(view, 'bm-max')); if (max) a.push('--max', max);
        if (RK.fc(view, 'bm-sheets')) a.push('--sheets');
      } else {
        const title = num(RK.fv(view, 'lt-title')), sub = num(RK.fv(view, 'lt-sub'));
        a.push('--lower-third', title + '::' + sub);
        const png = num(RK.fv(view, 'lt-png')); if (png) a.push('--png', png);
        if (RK.fc(view, 'lt-burn')) {
          a.push('--burn', num(RK.fv(view, 'lt-burnin')));
          a.push('--start', num(RK.fv(view, 'lt-start')) || '1.0');
          a.push('--end', num(RK.fv(view, 'lt-end')) || '6.0');
          a.push('--out', num(RK.fv(view, 'lt-out')));
        }
      }
      return a;
    },
    validate: function (view) {
      const tab = RK.fv(view, 'tab', 'match');
      if (tab === 'match') {
        if (!num(RK.fv(view, 'bm-words'))) return { ok: false, msg: 'Choose a words JSON file.', field: 'bm-words' };
        if (!num(RK.fv(view, 'bm-library'))) return { ok: false, msg: 'Choose your B-roll library folder.', field: 'bm-library' };
        const max = num(RK.fv(view, 'bm-max'));
        if (max && (!isFinite(Number(max)) || Number(max) < 1 || Number(max) > 20)) return { ok: false, msg: 'Matches per keyword should be between 1 and 20.', field: 'bm-max' };
      } else {
        if (!num(RK.fv(view, 'lt-title'))) return { ok: false, msg: 'Enter a title for the lower third.', field: 'lt-title' };
        if (RK.fc(view, 'lt-burn')) {
          if (!num(RK.fv(view, 'lt-burnin'))) return { ok: false, msg: 'Choose the clip to overlay the lower third on.', field: 'lt-burnin' };
          if (!num(RK.fv(view, 'lt-out'))) return { ok: false, msg: 'Choose an output file for the burned video.', field: 'lt-out' };
          if (badNumber(RK.fv(view, 'lt-start')) || badNumber(RK.fv(view, 'lt-end'))) return { ok: false, msg: 'Start and end must be numbers (seconds).', field: 'lt-start' };
        }
      }
      return { ok: true };
    },
    label: function (view) {
      const tab = RK.fv(view, 'tab', 'match');
      const src = tab === 'match' ? RK.fv(view, 'bm-words') : RK.fv(view, 'lt-title');
      return 'B-roll · ' + (tab === 'match' ? 'Match' : 'Lower third') + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function () { return [{ label: 'B-roll folder', target: 'broll', icon: 'broll' }]; }
  };

  /* ======================================================================
     QC REPORT
     ====================================================================== */
  RK.toolDefs.qc = {
    title: 'QC Report', group: 'Cut & finish', icon: 'qc', tool: 'qc',
    eyebrow: 'Cut & finish · QC', heading: 'Catch problems before upload.',
    blurb: 'Runs an automated quality audit on a clip — black frames, frozen video, dead audio, loudness and peak levels — and checks subtitles for timing and readability when you supply an SRT.',
    tags: ['Black frame & freeze detect', 'Loudness check', 'Subtitle sanity'],
    formTitle: 'What gets audited', formDesc: 'Pick a clip and, optionally, its SRT. The report is saved in state\\reports.',
    readyHint: 'The QC report lands in state\\reports.',
    readyTarget: 'reports',
    defaults: function () { return {}; },
    form: function (view) {
      let h = '';
      h += RK.pathField(view, {
        id: 'qc-input', label: 'Clip to inspect', kind: 'file', filter: 'video', required: true, chips: 'video',
        placeholder: 'C:\\Videos\\final_cut.mp4', hint: 'Video file on this PC.'
      });
      h += RK.pathField(view, {
        id: 'qc-srt', label: 'Subtitle file (optional)', kind: 'file', filter: 'srt', chips: 'srt',
        placeholder: 'state\\captions\\final_cut.srt', hint: 'Add a matching SRT to check cue timing, overlaps and reading speed.'
      });
      h += RK.note('', 'The console prints a pass/fail checklist and every finding; the full report is saved under <code>state\\reports</code>.');
      return h;
    },
    args: function (view) {
      const a = ['--input', num(RK.fv(view, 'qc-input'))];
      const srt = num(RK.fv(view, 'qc-srt')); if (srt) a.push('--srt', srt);
      return a;
    },
    validate: function (view) {
      if (!num(RK.fv(view, 'qc-input'))) return { ok: false, msg: 'Choose a clip to inspect.', field: 'qc-input' };
      return { ok: true };
    },
    label: function (view) { return 'QC · ' + (RK.basename(RK.fv(view, 'qc-input')) || 'clip'); },
    outputs: function () { return [{ label: 'QC reports', target: 'reports', icon: 'qc' }]; }
  };

  /* ======================================================================
     RENDER
     ====================================================================== */
  const RENDER_PRESETS = [
    { value: 'youtube', title: 'YouTube 1080p', sub: 'CRF 18 · slow · 192k audio', icon: 'render' },
    { value: 'shorts', title: 'Shorts / vertical', sub: 'CRF 18 · medium · 160k audio', icon: 'reframe' },
    { value: 'review', title: 'Review draft', sub: 'CRF 23 · veryfast · 128k audio', icon: 'eye' }
  ];
  function presetName(v) { return v === 'shorts' ? 'Shorts' : v === 'review' ? 'Review' : 'YouTube'; }

  RK.toolDefs.render = {
    title: 'Render', group: 'Cut & finish', icon: 'render', tool: 'render',
    eyebrow: 'Cut & finish · Render', heading: 'Deliver in the right format.',
    blurb: 'Export YouTube, Shorts and quick review renders with tuned H.264 settings, or render an autocut in a single pass. You can also snapshot the open Resolve timeline as a new version.',
    tags: ['YouTube · Shorts · Review', 'One-pass autocut render', 'Studio version snapshots'],
    formTitle: 'Render job', formDesc: 'Choose a preset and a source clip. Renders are written into state\\renders.',
    readyHint: 'Renders land in state\\renders.',
    readyTarget: 'renders',
    defaults: function () { return { tab: 'preset', 'r-preset': 'youtube', 'ra-preset': 'youtube' }; },
    form: function (view) {
      const tab = RK.fv(view, 'tab', 'preset');
      let h = RK.tabsBar(view, [
        { key: 'preset', label: 'Preset render', icon: 'render' },
        { key: 'autocut', label: 'Autocut + render', icon: 'autocut' },
        { key: 'version', label: 'Version snapshot', icon: 'history' }
      ], tab);
      h += '<div class="tab-pane">';
      if (tab === 'preset') {
        const preset = RK.fv(view, 'r-preset', 'youtube');
        h += RK.pathField(view, {
          id: 'r-input', label: 'Source clip', kind: 'file', filter: 'video', required: true, chips: 'video',
          placeholder: 'C:\\Videos\\final_cut.mp4', hint: 'The finished video to export.'
        });
        h += RK.choiceField(view, { id: 'r-preset', label: 'Delivery preset', cols: 3, options: RENDER_PRESETS });
        h += RK.pathField(view, {
          id: 'r-out', label: 'Output file', kind: 'save', filter: 'video',
          placeholder: 'state\\renders\\<clip>_' + preset + '.mp4 (default)', hint: 'Leave empty for the default name in <code>state\\renders</code>.'
        });
      } else if (tab === 'autocut') {
        const preset = RK.fv(view, 'ra-preset', 'youtube');
        h += RK.pathField(view, {
          id: 'ra-input', label: 'Source clip', kind: 'file', filter: 'video', required: true, chips: 'video',
          placeholder: 'C:\\Videos\\talking-head.mp4', hint: 'Silence is removed and only kept parts are rendered.'
        });
        h += RK.choiceField(view, { id: 'ra-preset', label: 'Delivery preset', cols: 3, options: RENDER_PRESETS });
        h += RK.pathField(view, {
          id: 'ra-out', label: 'Output file', kind: 'save', filter: 'video',
          placeholder: 'state\\renders\\<clip>_cut_' + preset + '.mp4 (default)', hint: 'Leave empty for the default name in <code>state\\renders</code>.'
        });
        h += RK.note('', 'Detects silent gaps and renders only the kept segments in one pass — no EDL import needed.');
      } else {
        h += RK.note('warn', '<strong>Studio only:</strong> version snapshots use the external Resolve scripting API. On Resolve 21 free this step reports “No timeline open”. Use the Captions and marker scripts from <code>Workspace › Scripts</code> instead.');
        h += RK.textField(view, {
          id: 'v-note', label: 'Snapshot note', placeholder: 'Rough cut before colour (optional)', maxlength: 120, badge: 'Studio only',
          hint: 'Saved next to the timeline map and marker snapshot in state\\versions.'
        });
      }
      h += '</div>';
      return h;
    },
    args: function (view) {
      const tab = RK.fv(view, 'tab', 'preset');
      const a = [];
      if (tab === 'preset') {
        a.push('--input', num(RK.fv(view, 'r-input')), '--preset', RK.fv(view, 'r-preset', 'youtube'));
        const out = num(RK.fv(view, 'r-out')); if (out) a.push('--out', out);
      } else if (tab === 'autocut') {
        a.push('--input', num(RK.fv(view, 'ra-input')), '--preset', RK.fv(view, 'ra-preset', 'youtube'), '--autocut');
        const out = num(RK.fv(view, 'ra-out')); if (out) a.push('--out', out);
      } else {
        a.push('--version');
        const note = num(RK.fv(view, 'v-note')); if (note) a.push('--note', note);
      }
      return a;
    },
    validate: function (view) {
      const tab = RK.fv(view, 'tab', 'preset');
      if (tab === 'preset' && !num(RK.fv(view, 'r-input'))) return { ok: false, msg: 'Choose a source clip to render.', field: 'r-input' };
      if (tab === 'autocut' && !num(RK.fv(view, 'ra-input'))) return { ok: false, msg: 'Choose a source clip to autocut and render.', field: 'ra-input' };
      return { ok: true };
    },
    label: function (view) {
      const tab = RK.fv(view, 'tab', 'preset');
      const src = tab === 'preset' ? RK.fv(view, 'r-input') : tab === 'autocut' ? RK.fv(view, 'ra-input') : 'timeline';
      return 'Render · ' + (tab === 'preset' ? presetName(RK.fv(view, 'r-preset', 'youtube')) : tab === 'autocut' ? 'Autocut' : 'Version snapshot') + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function (args) {
      if (args.indexOf('--version') !== -1) return [{ label: 'Version snapshots', target: 'versions', icon: 'history' }];
      return [{ label: 'Renders folder', target: 'renders', icon: 'render' }];
    }
  };

  /* ======================================================================
     WIZARD
     ====================================================================== */
  const STAGES = [
    { key: 'ingest', name: 'Ingest', sub: 'Organise + normalise sources', icon: 'download' },
    { key: 'captions', name: 'Captions', sub: 'Transcribe locally', icon: 'captions' },
    { key: 'autocut', name: 'AutoCut', sub: 'Trim silence', icon: 'autocut' },
    { key: 'variants', name: 'Variants', sub: 'Reframe the cuts', icon: 'reframe' },
    { key: 'qc', name: 'QC', sub: 'Audit every output', icon: 'qc' },
    { key: 'render', name: 'Render', sub: 'Final exports', icon: 'render' }
  ];

  RK.toolDefs.wizard = {
    title: 'Wizard', group: 'Automate', icon: 'wizard', tool: 'wizard',
    eyebrow: 'Automate · Wizard', heading: 'A whole folder, finished in one run.',
    blurb: 'Point at a folder of raw clips and let the wizard chain the pipeline: ingest, captions, autocut, reframe variants, QC and final renders. Run a dry run first to see the plan.',
    tags: ['6-stage pipeline', 'Folder in → deliverables out', 'Dry run supported'],
    formTitle: 'Pipeline setup', formDesc: 'Select the folder and the stages you want. Everything runs in order as one job.',
    readyHint: 'The pipeline tree lands in state\\wizard.',
    readyTarget: 'wizard',
    defaults: function () {
      return { 'stage-ingest': '1', 'stage-captions': '1', 'stage-autocut': '1', 'stage-variants': '1', 'stage-qc': '1', 'stage-render': '1', 'wz-mode': 'auto' };
    },
    form: function (view) {
      let h = '';
      h += RK.pathField(view, {
        id: 'wz-folder', label: 'Source folder', kind: 'folder', required: true,
        placeholder: 'C:\\Videos\\my_project', hint: 'Every clip in this folder is treated as source footage. Outputs are written to <code>state\\wizard</code>, never next to your sources.'
      });
      h += RK.sectionLabel('Stages to run');
      h += RK.stageGrid(view, STAGES);
      h += '<div class="field-hint">Leave all six on for the full pipeline (<code>--stages all</code>). Uncheck any stage you do not need.</div>';
      h += RK.sectionLabel('Caption settings');
      h += RK.segField(view, {
        id: 'wz-mode', label: 'Caption language', wide: true,
        options: [
          { value: 'auto', label: 'Auto-detect' }, { value: 'english', label: 'English' },
          { value: 'hinglish', label: 'Hinglish' }, { value: 'punjabi', label: 'Punjabi' }
        ], hint: 'Used by the captions stage for every clip in the folder.'
      });
      h += '<div class="field-grid">';
      h += RK.modelSelect(view, { id: 'wz-model', label: 'Whisper model', hint: 'Cached models run offline.' });
      h += RK.textField(view, {
        id: 'wz-project', label: 'Resolve project name', placeholder: 'resolve_kit_wizard (optional)', badge: 'Studio only',
        hint: 'Creates or uses a Resolve project. Safe to leave empty on free.'
      });
      h += '</div>';
      h += RK.toggleRow(view, {
        id: 'wz-dry', title: 'Dry run — plan only', badge: 'Recommended first', badgeCls: 'badge-cyan',
        hint: 'Prints what each stage would do and touches nothing. Great for checking the folder is right.'
      });
      return h;
    },
    args: function (view) {
      const a = ['--folder', num(RK.fv(view, 'wz-folder'))];
      const chosen = STAGES.filter(function (s) { return RK.fc(view, 'stage-' + s.key); }).map(function (s) { return s.key; });
      if (chosen.length) a.push('--stages', chosen.length === STAGES.length ? 'all' : chosen.join(','));
      a.push('--mode', RK.fv(view, 'wz-mode', 'auto'));
      const model = RK.fv(view, 'wz-model'); if (model) a.push('--model', model);
      const project = num(RK.fv(view, 'wz-project')); if (project) a.push('--project', project);
      if (RK.fc(view, 'wz-dry')) a.push('--dry-run');
      return a;
    },
    validate: function (view) {
      if (!num(RK.fv(view, 'wz-folder'))) return { ok: false, msg: 'Choose a folder of source clips.', field: 'wz-folder' };
      const count = STAGES.filter(function (s) { return RK.fc(view, 'stage-' + s.key); }).length;
      if (!count) return { ok: false, msg: 'Select at least one stage to run.' };
      return { ok: true };
    },
    label: function (view) {
      return 'Wizard · ' + (RK.basename(RK.fv(view, 'wz-folder')) || 'folder') + (RK.fc(view, 'wz-dry') ? ' · dry run' : '');
    },
    outputs: function (args) {
      if (args.indexOf('--dry-run') !== -1) return [];
      return [
        { label: 'Wizard output', target: 'wizard', icon: 'wizard' },
        { label: 'Renders', target: 'renders', icon: 'render' }
      ];
    }
  };

  /* ======================================================================
     SETUP CHECK
     ====================================================================== */
  RK.toolDefs.setup = {
    title: 'Setup Check', group: 'System', icon: 'setup', tool: 'setup_check',
    eyebrow: 'System · Readiness', heading: 'Make sure everything is wired up.',
    blurb: 'Checks Python, ffmpeg, Whisper, the Resolve install, script deployment and the local server — then prints a clear pass/fail list so you know what to fix before a real run.',
    tags: ['Python · ffmpeg · Whisper', 'Resolve paths', 'Scripts deployed'],
    formTitle: 'Your installation', formDesc: 'A live snapshot from the local server. Press Run to execute the full readiness check.',
    readyHint: 'The full checklist prints in the console.',
    defaults: function () { return {}; },
    form: function () {
      const m = meta();
      const scripts = m.scripts || [];
      const deployed = scripts.filter(function (s) { return s.deployed; }).length;
      const models = m.models_cached || [];
      const rows = [
        ['Python', m.python_version + ' · ' + RK.maskHome(m.python || '')],
        ['Suite root', RK.maskHome(m.suite_root) || '—'],
        ['State folder', RK.maskHome(m.state_dir) || '—'],
        ['Resolve install', RK.maskHome((m.config && m.config.resolve_install_dir) || '') || 'Not configured'],
        ['Resolve status', m.resolve_running ? 'Running' : 'Not running'],
        ['Scripts deployed', deployed + ' of ' + scripts.length + ' menu scripts', deployed === scripts.length && scripts.length ? 'ok' : 'off'],
        ['Whisper models', models.length ? models.map(function (s) { return String(s).replace(/^.*\//, ''); }).join(', ') : 'None cached yet'],
        ['Local app', (typeof location !== 'undefined' ? location.origin : 'http://127.0.0.1:8765')]
      ];
      let h = '<div class="info-list">';
      rows.forEach(function (r) {
        h += '<div class="info-row"><div class="info-key">' + RK.esc(r[0]) + '</div><div class="info-val ' + (r[2] || '') + '">' + RK.esc(r[1]) + '</div></div>';
      });
      h += '</div>';
      h += '<div class="note-banner ' + (deployed === scripts.length && scripts.length ? '' : 'warn') + '">' + RK.icon(deployed === scripts.length ? 'info' : 'alert', 16) +
        '<div>' + (deployed === scripts.length && scripts.length
          ? '<strong>All menu scripts are deployed.</strong> Inside Resolve open <code>Workspace › Scripts</code> to run them.'
          : '<strong>Some menu scripts are not deployed yet.</strong> Press “Redeploy scripts” below, then restart Resolve or reopen the Scripts menu.') + '</div></div>';
      h += '<div class="setup-actions">' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="config">' + RK.icon('file', 14) + 'Open config.json</button>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="readme">' + RK.icon('file', 14) + 'Open README</button>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="open" data-open="scripts">' + RK.icon('folder', 14) + 'Open scripts folder</button>' +
        '<button type="button" class="btn btn-soft btn-sm" data-action="redeploy">' + RK.icon('refresh', 14) + 'Redeploy scripts</button>' +
      '</div>';
      return h;
    },
    args: function () { return []; },
    validate: function () { return { ok: true }; },
    label: function () { return 'Setup Check'; },
    outputs: function () { return []; }
  };
})(window.RK);
