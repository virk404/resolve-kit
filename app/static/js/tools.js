/* ResolveKit Studio — tool pages, part 1 (Create + Cut) */
(function (RK) {
  'use strict';
  RK.toolDefs = RK.toolDefs || {};

  function modeDefaults(meta) {
    const m = meta && meta.config && meta.config.captions_mode;
    return ['english', 'hinglish', 'punjabi', 'auto'].indexOf(m) !== -1 ? m : 'english';
  }
  function num(v) { return String(v == null ? '' : v).trim(); }
  function badNumber(v) { return num(v) !== '' && !isFinite(Number(num(v))); }

  /* ======================================================================
     CAPTIONS
     ====================================================================== */
  RK.toolDefs.captions = {
    title: 'Captions', group: 'Create', icon: 'captions', tool: 'captions',
    eyebrow: 'Create · Captions', heading: 'Subtitles in a click.',
    blurb: 'Turn the talking in your video into subtitles, word timings and caption files — all on this PC. Nothing is uploaded, and you never need an account.',
    tags: ['Runs on this PC', 'Subtitle files (SRT, ASS)', 'Shorts pack', 'Works with Resolve free'],
    formTitle: 'What should we caption?', formDesc: 'Pick a video or audio file. The speech is turned into text on this PC — the first run downloads the speech model.',
    readyHint: 'Subtitles land in the Captions folder (state\\captions).',
    readyTarget: 'captions',
    defaults: function (meta) {
      return {
        srcType: 'file', mode: modeDefaults(meta),
        style: (meta && meta.config && meta.config.captions_style) || ''
      };
    },
    form: function (view) {
      const isTimeline = RK.fv(view, 'srcType', 'file') === 'timeline';
      const mode = RK.fv(view, 'mode', 'english');
      const modeHint = {
        english: 'Transcribe English speech as-is.',
        hinglish: 'Hindi speech written in Latin letters — the way it sounds in chat.',
        punjabi: 'Punjabi speech written in Latin letters.',
        auto: 'Lets Whisper detect the spoken language first.'
      }[mode] || '';
      let h = '';
      h += '<div id="latestCaptions" class="latest-caps" hidden></div>';
      h += RK.sectionLabel('Source');
      h += RK.choiceField(view, {
        id: 'srcType', cols: 2, options: [
          { value: 'file', title: 'Single clip', sub: 'Any video or audio file on this PC', icon: 'file' },
          { value: 'timeline', title: 'Timeline V1 map', sub: 'Use a saved map JSON from Resolve', icon: 'layers' }
        ]
      });
      if (isTimeline) {
        h += RK.pathField(view, {
          id: 'map', label: 'Timeline V1 map', kind: 'file', filter: 'json', required: true, chips: 'map',
          placeholder: 'state\\maps\\Timeline 1_v1_map.json',
          hint: 'Found in <code>state\\maps</code> after captions run on a timeline. The original media is read with ffmpeg, so Resolve can stay open.'
        });
      } else {
        h += RK.pathField(view, {
          id: 'input', label: 'Video or audio file', kind: 'file', filter: 'media', required: true, chips: 'media',
          placeholder: 'C:\\Videos\\episode01.mp4',
          hint: 'MP4, MOV, MKV, WAV, MP3 and more. Nothing leaves your PC.'
        });
      }
      h += RK.textField(view, {
        id: 'label', label: 'Name this run (optional)', placeholder: 'episode01', adv: true,
        hint: 'Used in output file names. Leave empty to use the source file name.'
      });
      h += RK.sectionLabel('Language & accuracy');
      h += RK.segField(view, {
        id: 'mode', label: 'What language is spoken?', wide: true,
        options: [
          { value: 'english', label: 'English' }, { value: 'hinglish', label: 'Hinglish' },
          { value: 'punjabi', label: 'Punjabi' }, { value: 'auto', label: 'Detect it for me' }
        ], hint: modeHint
      });
      h += '<div class="field-grid">';
      h += RK.modelSelect(view, {
        id: 'model', label: RK.isAdvanced() ? 'Whisper model' : 'Caption accuracy',
        hint: 'Bigger = more accurate, slower. Cached models run fully offline.'
      });
      h += RK.numField(view, {
        id: 'wpc', label: 'Words per subtitle', placeholder: '4', min: 1, max: 12, step: 1, adv: true,
        hint: 'How many words share one subtitle. Default comes from config.json.'
      });
      h += '</div>';
      const allStyles = (RK.state.meta && RK.state.meta.styles) || [];
      if (allStyles.length) {
        const curStyle = RK.fv(view, 'style', '');
        const cats = (RK.state.meta && RK.state.meta.style_categories) || [];
        let opts = '<option value="">None — plain SRT + default ASS</option>';
        cats.forEach(function (c) {
          const items = allStyles.filter(function (s) { return s.category === c; });
          if (!items.length) return;
          opts += '<optgroup label="' + RK.attr(c) + '">';
          items.forEach(function (s) {
            opts += '<option value="' + RK.attr(s.id) + '"' + (s.id === curStyle ? ' selected' : '') + '>' +
              RK.esc(s.name) + (s.tag ? ' — ' + RK.esc(s.tag) : '') + '</option>';
          });
          opts += '</optgroup>';
        });
        h += RK.sectionLabel('Caption style (optional)');
        h += '<div class="field"><div class="field-head">' + RK.labelHTML('style', 'Caption look') +
          '<span class="badge badge-studio">Rendered file</span></div>' +
          '<select id="' + RK.fieldId('style') + '" class="input" data-field="style">' + opts + '</select>' +
          '<div class="field-hint">Adds an extra styled <code>&lt;label&gt;.&lt;style&gt;.ass</code> beside the SRT (burned captions, not editable in Resolve). The SRT stays untouched for ST1. Preview looks first on the <button type="button" class="st-link" data-nav="styles">Style Studio</button>.</div></div>';
      }
      h += RK.details('Output & Resolve options',
        RK.pathField(view, {
          id: 'outdir', label: 'Output folder', kind: 'folder', placeholder: 'state\\captions (default)',
          hint: 'Leave empty to use the default captions folder.'
        }) +
        RK.toggleRow(view, {
          id: 'noAss', title: 'Skip the .ass subtitle file',
          hint: 'SRT and word timings are still written. Turn on if you only need plain SRT.'
        }) +
        RK.toggleRow(view, {
          id: 'snapBeats', title: 'Snap cue boundaries to the beat', badge: 'Beat synced',
          hint: 'Finds musical beats with librosa and nudges each cue start/end onto the nearest beat (within 0.25 s). If librosa is not installed the captions simply keep their original timing — nothing fails.'
        }) +
        RK.toggleRow(view, {
          id: 'shorts', title: 'Build a YouTube Shorts pack', badge: 'Vertical 9:16',
          hint: 'Also writes &lt;label&gt;_shorts.zip: short cues (max 3 words), a 1080×1920 styled ASS, WebVTT/SRT, a plain transcript and how-to-use notes.'
        }) +
        RK.numField(view, {
          id: 'shortsWords', label: 'Max words per Shorts cue', placeholder: '3', min: 1, max: 6, step: 1,
          hint: 'Used when the Shorts pack is enabled. Shorter cues read better on vertical video.'
        }) +
        RK.toggleRow(view, {
          id: 'place', title: 'Place SRT on subtitle track 1 in Resolve', badge: 'Studio only',
          hint: 'Uses the external Resolve scripting API, which is Studio-only. On free, run kit_06_import_latest_srt from Workspace › Scripts inside Resolve.'
        }),
        undefined, true
      );
      h += RK.note('', '<strong>Using Resolve free?</strong> To caption the timeline that is already open in Resolve, run <code>Workspace › Scripts › kit_03 / kit_04 / kit_05</code> inside Resolve, then <code>kit_06_import_latest_srt</code> to place the subtitles. Full walkthrough under Batch → Resolve menu scripts.');
      return h;
    },
    args: function (view) {
      const a = [];
      if (RK.fv(view, 'srcType', 'file') === 'timeline') {
        const map = num(RK.fv(view, 'map'));
        if (map) a.push('--map', map);
      } else {
        const input = num(RK.fv(view, 'input'));
        if (input) a.push('--input', input);
      }
      a.push('--mode', RK.fv(view, 'mode', 'english'));
      const model = RK.fv(view, 'model');
      if (model) a.push('--model', model);
      const wpc = num(RK.fv(view, 'wpc'));
      if (wpc) a.push('--words-per-cue', wpc);
      const label = num(RK.fv(view, 'label'));
      if (label) a.push('--label', label);
      const outdir = num(RK.fv(view, 'outdir'));
      if (outdir) a.push('--outdir', outdir);
      const style = num(RK.fv(view, 'style'));
      if (style) a.push('--style', style);
      if (RK.fc(view, 'snapBeats')) a.push('--snap-beats');
      if (RK.fc(view, 'shorts')) {
        a.push('--shorts');
        const sw = num(RK.fv(view, 'shortsWords'));
        if (sw) a.push('--shorts-words', sw);
        if (style) a.push('--shorts-style', style);
      }
      if (RK.fc(view, 'noAss')) a.push('--no-ass');
      if (RK.fc(view, 'place')) a.push('--place');
      return a;
    },
    validate: function (view) {
      const isTimeline = RK.fv(view, 'srcType', 'file') === 'timeline';
      if (isTimeline && !num(RK.fv(view, 'map'))) return { ok: false, msg: 'Choose a timeline V1 map JSON to continue.', field: 'map' };
      if (!isTimeline && !num(RK.fv(view, 'input'))) return { ok: false, msg: 'Choose a video or audio file to continue.', field: 'input' };
      const wpc = num(RK.fv(view, 'wpc'));
      if (wpc && (!isFinite(Number(wpc)) || Number(wpc) < 1 || Number(wpc) > 12)) {
        return { ok: false, msg: 'Words per cue should be a number between 1 and 12.', field: 'wpc' };
      }
      const sw = num(RK.fv(view, 'shortsWords'));
      if (sw && (!isFinite(Number(sw)) || Number(sw) < 1 || Number(sw) > 6)) {
        return { ok: false, msg: 'Max words per Shorts cue should be a number between 1 and 6.', field: 'shortsWords' };
      }
      return { ok: true };
    },
    label: function (view) {
      const mode = RK.fv(view, 'mode', 'english');
      const src = RK.fv(view, 'srcType', 'file') === 'timeline' ? RK.fv(view, 'map') : RK.fv(view, 'input');
      return 'Captions · ' + mode + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function () {
      return [
        { label: 'Captions folder', target: 'captions', icon: 'captions' },
        { label: 'V1 maps', target: 'maps', icon: 'layers' }
      ];
    }
  };

  /* ======================================================================
     TEXT EDIT (textcut)
     ====================================================================== */
  RK.toolDefs.textcut = {
    title: 'Text Edit', group: 'Create', icon: 'textcut', tool: 'textcut',
    eyebrow: 'Create · Text Edit', heading: 'Edit video by editing text.',
    blurb: 'Turn speech into text, delete the “um”s and bad takes, then turn the cleaned-up text back into a cut. Three short steps: Prepare, Apply edits, Suggest cuts.',
    tags: ['Text transcript', 'Filler + retake finder', 'Cut list (EDL)'],
    formTitle: 'Edit by text', formDesc: 'Work through the steps in order. Each one saves into state\\textcut so the next step can pick it up.',
    readyHint: 'Files land in state\\textcut.',
    readyTarget: 'textcut',
    defaults: function (meta) { return { tab: 'prepare', 'prep-src': 'file', 'prep-mode': modeDefaults(meta) }; },
    form: function (view) {
      const tab = RK.fv(view, 'tab', 'prepare');
      let h = RK.tabsBar(view, [
        { key: 'prepare', label: '1 · Prepare', icon: 'mic' },
        { key: 'apply', label: '2 · Apply edits', icon: 'autocut' },
        { key: 'suggest', label: '3 · Find filler', icon: 'sparkles' }
      ], tab);
      h += '<div class="tab-pane">';
      if (tab === 'prepare') {
        const src = RK.fv(view, 'prep-src', 'file');
        h += RK.choiceField(view, {
          id: 'prep-src', cols: 2, options: [
            { value: 'file', title: 'Single clip', sub: 'Any video or audio file', icon: 'file' },
            { value: 'timeline', title: 'Timeline V1 map', sub: 'A saved map JSON from Resolve', icon: 'layers' }
          ]
        });
        if (src === 'timeline') {
          h += RK.pathField(view, { id: 'prep-map', label: 'Timeline V1 map', kind: 'file', filter: 'json', required: true, chips: 'map', placeholder: 'state\\maps\\Timeline 1_v1_map.json', hint: 'A list of the clips on track V1, saved by the Captions tool or a Resolve menu script.' });
        } else {
          h += RK.pathField(view, { id: 'prep-input', label: 'Video or audio file', kind: 'file', filter: 'media', required: true, chips: 'media', placeholder: 'C:\\Videos\\episode01.mp4' });
        }
        const mode = RK.fv(view, 'prep-mode', 'english');
        h += RK.segField(view, {
          id: 'prep-mode', label: 'Spoken language', wide: true, options: [
            { value: 'english', label: 'English' }, { value: 'hinglish', label: 'Hinglish' },
            { value: 'punjabi', label: 'Punjabi' }, { value: 'auto', label: 'Auto-detect' }
          ],
          hint: { english: 'Transcribe English speech.', hinglish: 'Hindi speech written in Latin letters.', punjabi: 'Punjabi speech written in Latin letters.', auto: 'Auto-detect the spoken language.' }[mode] || ''
        });
        h += '<div class="field-grid">';
        h += RK.modelSelect(view, { id: 'prep-model', label: RK.isAdvanced() ? 'Whisper model' : 'Speech accuracy', hint: 'Cached models run offline.' });
        h += RK.textField(view, { id: 'prep-label', label: 'Name this run (optional)', placeholder: 'episode01', adv: true, hint: 'Names the words JSON and transcript files.' });
        h += '</div>';
        h += RK.note('', 'Creates <code>&lt;name&gt;.words.json</code> and <code>&lt;name&gt;.txt</code> in <code>state\\textcut</code>. Edit the <code>.txt</code> — delete words or retakes you do not want — then run <strong>2 · Apply edits</strong>.');
      } else if (tab === 'apply') {
        h += RK.pathField(view, {
          id: 'apply-words', label: 'Words JSON', kind: 'file', filter: 'json', required: true, chips: 'words',
          placeholder: 'state\\textcut\\episode01.words.json', hint: 'Made by step 1, or by any captions run.'
        });
        h += RK.pathField(view, {
          id: 'apply-txt', label: 'Edited transcript', kind: 'file', filter: 'txt', required: true, chips: 'txt',
          placeholder: 'state\\textcut\\episode01.txt',
          hint: 'Remove the words or lines you do not want, save the file, then run this step.'
        });
        h += RK.toggleRow(view, { id: 'apply-tight', title: 'Also cut long natural pauses', hint: 'Removes dead air between sentences on top of the words you deleted.' });
        h += RK.toggleRow(view, {
          id: 'apply-import', title: 'Import the cut as a new Resolve timeline', badge: 'Studio only',
          hint: 'Needs the external Resolve API (Studio). On free, import the generated EDL from Resolve: File › Import › Timeline.'
        });
        h += RK.note('', 'Writes a tightened EDL and SRT into <code>state\\textcut</code>. The console lists every removed span.');
      } else {
        h += RK.pathField(view, {
          id: 'suggest-words', label: 'Words JSON', kind: 'file', filter: 'json', required: true, chips: 'words',
          placeholder: 'state\\textcut\\episode01.words.json', hint: 'Pick the words file to analyse.'
        });
        h += RK.note('', 'Finds filler words (<code>um</code>, <code>uh</code>, <code>like</code>…) and repeated retakes, prints them and saves <code>&lt;name&gt;.suggestions.json</code> in <code>state\\textcut</code>.');
      }
      h += '</div>';
      return h;
    },
    args: function (view) {
      const tab = RK.fv(view, 'tab', 'prepare');
      const a = [];
      if (tab === 'prepare') {
        a.push('--prepare');
        if (RK.fv(view, 'prep-src', 'file') === 'timeline') {
          const map = num(RK.fv(view, 'prep-map')); if (map) a.push('--map', map);
        } else {
          const input = num(RK.fv(view, 'prep-input')); if (input) a.push('--input', input);
        }
        a.push('--mode', RK.fv(view, 'prep-mode', 'english'));
        const model = RK.fv(view, 'prep-model'); if (model) a.push('--model', model);
        const label = num(RK.fv(view, 'prep-label')); if (label) a.push('--label', label);
      } else if (tab === 'apply') {
        a.push('--apply');
        const words = num(RK.fv(view, 'apply-words')); if (words) a.push('--words', words);
        const txt = num(RK.fv(view, 'apply-txt')); if (txt) a.push('--txt', txt);
        if (RK.fc(view, 'apply-tight')) a.push('--tight');
        if (RK.fc(view, 'apply-import')) a.push('--import');
      } else {
        a.push('--suggest');
        const words = num(RK.fv(view, 'suggest-words')); if (words) a.push('--words', words);
      }
      return a;
    },
    validate: function (view) {
      const tab = RK.fv(view, 'tab', 'prepare');
      if (tab === 'prepare') {
        if (RK.fv(view, 'prep-src', 'file') === 'timeline') {
          if (!num(RK.fv(view, 'prep-map'))) return { ok: false, msg: 'Choose a timeline V1 map JSON to continue.', field: 'prep-map' };
        } else if (!num(RK.fv(view, 'prep-input'))) return { ok: false, msg: 'Choose a video or audio file to continue.', field: 'prep-input' };
      } else if (tab === 'apply') {
        if (!num(RK.fv(view, 'apply-words'))) return { ok: false, msg: 'Choose the words JSON from step 1.', field: 'apply-words' };
        if (!num(RK.fv(view, 'apply-txt'))) return { ok: false, msg: 'Choose your edited transcript .txt file.', field: 'apply-txt' };
      } else {
        if (!num(RK.fv(view, 'suggest-words'))) return { ok: false, msg: 'Choose a words JSON file to analyse.', field: 'suggest-words' };
      }
      return { ok: true };
    },
    label: function (view) {
      const tab = RK.fv(view, 'tab', 'prepare');
      const src = tab === 'prepare'
        ? (RK.fv(view, 'prep-src', 'file') === 'timeline' ? RK.fv(view, 'prep-map') : RK.fv(view, 'prep-input'))
        : (tab === 'apply' ? RK.fv(view, 'apply-txt') : RK.fv(view, 'suggest-words'));
      return 'Text Edit · ' + (tab === 'prepare' ? 'Prepare' : tab === 'apply' ? 'Apply edits' : 'Suggest cuts') + ' · ' + (RK.basename(src) || 'clip');
    },
    outputs: function (args) {
      const out = [{ label: 'Text-edit files', target: 'textcut', icon: 'textcut' }];
      if (args.indexOf('--apply') !== -1) out.push({ label: 'EDLs', target: 'edl', icon: 'autocut' });
      return out;
    }
  };

  /* ======================================================================
     REFRAME
     ====================================================================== */
  RK.toolDefs.reframe = {
    title: 'Reframe', group: 'Create', icon: 'reframe', tool: 'reframe',
    eyebrow: 'Create · Reframe', heading: 'One video. Every shape.',
    blurb: 'Turn a landscape video into a vertical Reel or Short, a square post or a portrait clip — with automatic face tracking. Also makes a gameplay facecam layout and a safe-area guide preview.',
    tags: ['Face tracking', '9:16 · 1:1 · 4:5 · 3:4', 'Safe-area guide'],
    formTitle: 'Choose a layout', formDesc: 'Pick the shape you need, choose your clip and press Run. Faces are tracked on this PC.',
    readyHint: 'Reframed videos land in state\\variants.',
    readyTarget: 'variants',
    defaults: function () { return { mode: 'standard', aspect: '9:16', width: '1080' }; },
    form: function (view) {
      const mode = RK.fv(view, 'mode', 'standard');
      const aspect = RK.fv(view, 'aspect', '9:16');
      const aspectNote = {
        '9:16': 'Reels, Shorts and TikTok.',
        '1:1': 'Square feed posts.',
        '4:5': 'Portrait feed posts.',
        '3:4': 'Classic portrait.'
      }[aspect] || '';
      let h = '';
      h += RK.sectionLabel('Layout');
      h += RK.choiceField(view, {
        id: 'mode', cols: 3, options: [
          { value: 'standard', title: 'Standard reframe', sub: 'Face-tracked crop to any social ratio', icon: 'crop' },
          { value: 'pip', title: 'Gameplay PiP', sub: 'Facecam over gameplay, 9:16', icon: 'layers' },
          { value: 'safe', title: 'Safe-area guide', sub: '10s preview with title-safe margins', icon: 'eye' }
        ]
      });
      h += RK.sectionLabel('Source');
      h += RK.pathField(view, {
        id: 'input', label: mode === 'pip' ? 'Gameplay clip' : 'Source clip', kind: 'file', filter: 'video', required: true, chips: 'video',
        placeholder: 'C:\\Videos\\longform.mp4', hint: mode === 'pip' ? 'The main footage that fills the 9:16 frame.' : 'Landscape or vertical video on this PC.'
      });
      if (mode === 'pip') {
        h += RK.pathField(view, {
          id: 'pipcam', label: 'Facecam clip', kind: 'file', filter: 'video', required: true, chips: 'video',
          placeholder: 'C:\\Videos\\facecam.mp4', hint: 'Overlaid on the gameplay in a 9:16 frame.'
        });
      }
      h += '<div id="reframePreview" class="p3-panel" data-preview="reframe"></div>';
      h += RK.sectionLabel(mode === 'standard' ? 'Format' : 'Output');
      if (mode === 'standard') {
        h += RK.choiceField(view, {
          id: 'aspect', cols: 4, options: [
            { value: '9:16', title: '9:16', sub: 'Reels · Shorts · TikTok', icon: 'reframe' },
            { value: '1:1', title: '1:1', sub: 'Square feed post', icon: 'crop' },
            { value: '4:5', title: '4:5', sub: 'Portrait feed post', icon: 'crop' },
            { value: '3:4', title: '3:4', sub: 'Classic portrait', icon: 'crop' }
          ], hint: aspectNote
        });
        h += RK.numField(view, {
          id: 'width', label: 'Width in pixels', placeholder: '1080', min: 240, max: 4320, step: 2, adv: true,
          hint: 'Height follows automatically from the aspect ratio. 1080 fits every major platform.'
        });
        h += RK.toggleRow(view, {
          id: 'noDetect', title: 'Center crop — skip face tracking',
          hint: 'Faster. Use when there are no faces or the framing is already good.'
        });
      } else if (mode === 'safe') {
        h += RK.note('', 'Renders a 10-second preview with title-safe margins drawn on top, so you can check framing before posting.');
      }
      h += RK.pathField(view, {
        id: 'out', label: 'Save to (optional)', kind: 'save', filter: 'video', adv: true,
        placeholder: 'state\\variants\\<clip>_' + (mode === 'standard' ? aspect.replace(':', 'x') : mode) + '.mp4 (default)',
        hint: 'Leave empty for the default name in <code>state\\variants</code>.'
      });
      return h;
    },
    args: function (view) {
      const mode = RK.fv(view, 'mode', 'standard');
      const a = [];
      const input = num(RK.fv(view, 'input'));
      if (input) a.push('--input', input);
      if (mode === 'standard') {
        a.push('--aspect', RK.fv(view, 'aspect', '9:16'));
        const width = num(RK.fv(view, 'width'));
        if (width) a.push('--width', width);
        if (RK.fc(view, 'noDetect')) a.push('--no-detect');
      } else if (mode === 'pip') {
        const cam = num(RK.fv(view, 'pipcam'));
        if (cam) a.push('--pip', cam);
      } else {
        a.push('--safe');
      }
      const out = num(RK.fv(view, 'out'));
      if (out) a.push('--out', out);
      return a;
    },
    validate: function (view) {
      const mode = RK.fv(view, 'mode', 'standard');
      if (!num(RK.fv(view, 'input'))) return { ok: false, msg: mode === 'pip' ? 'Choose the gameplay clip to continue.' : 'Choose a source clip to continue.', field: 'input' };
      if (mode === 'pip' && !num(RK.fv(view, 'pipcam'))) return { ok: false, msg: 'Choose the facecam clip to overlay.', field: 'pipcam' };
      if (mode === 'standard') {
        const width = num(RK.fv(view, 'width'));
        if (width && (!isFinite(Number(width)) || Number(width) < 240 || Number(width) > 4320)) {
          return { ok: false, msg: 'Width should be between 240 and 4320 pixels.', field: 'width' };
        }
      }
      return { ok: true };
    },
    label: function (view) {
      const mode = RK.fv(view, 'mode', 'standard');
      const tail = mode === 'standard' ? RK.fv(view, 'aspect', '9:16') : mode === 'pip' ? 'PiP' : 'Safe area';
      return 'Reframe · ' + tail + ' · ' + (RK.basename(RK.fv(view, 'input')) || 'clip');
    },
    outputs: function () {
      return [{ label: 'Variants folder', target: 'variants', icon: 'reframe' }];
    }
  };

  /* ======================================================================
     AUTOCUT
     ====================================================================== */
  RK.toolDefs.autocut = {
    title: 'AutoCut', group: 'Cut & finish', icon: 'autocut', tool: 'autocut',
    eyebrow: 'Cut & finish · AutoCut', heading: 'Cut the dead air. Keep the flow.',
    blurb: 'Finds the silent pauses in a talking video, writes a cut list you can import into Resolve, and tells you exactly how much time it removed. The default settings suit most talking-head clips.',
    tags: ['Finds silent gaps', 'Cut list (EDL)', 'Runs on this PC'],
    formTitle: 'Trim the quiet parts', formDesc: 'Pick a clip and press Run. The default settings work for most talking videos.',
    readyHint: 'The cut list lands in state\\edl.',
    readyTarget: 'edl',
    defaults: function () { return {}; },
    form: function (view) {
      const d = (RK.state.meta && RK.state.meta.defaults && RK.state.meta.defaults.silence) || {};
      let h = '';
      h += RK.pathField(view, {
        id: 'input', label: 'Source clip', kind: 'file', filter: 'media', required: true, chips: 'media',
        placeholder: 'C:\\Videos\\talking-head.mp4', hint: 'Video or audio with speech. The storyboard preview shows what will be kept and cut.'
      });
      h += '<div id="autocutPreview" class="p3-panel" data-preview="autocut"></div>';
      h += RK.details('Advanced thresholds',
        '<div class="field-grid">' +
        RK.numField(view, { id: 'noiseDb', label: 'Noise floor (dB)', placeholder: String(d.noise_db != null ? d.noise_db : -35), step: '0.5', hint: 'Anything quieter counts as silence.' }) +
        RK.numField(view, { id: 'minSilence', label: 'Min silence (s)', placeholder: String(d.min_silence_sec != null ? d.min_silence_sec : 0.35), step: '0.05', min: 0.05, hint: 'Shorter gaps are left alone.' }) +
        RK.numField(view, { id: 'pad', label: 'Padding (s)', placeholder: String(d.pad_sec != null ? d.pad_sec : 0.12), step: '0.01', min: 0, hint: 'Breathing room kept either side of a cut.' }) +
        RK.numField(view, { id: 'minKeep', label: 'Min keep (s)', placeholder: String(d.min_keep_sec != null ? d.min_keep_sec : 0.8), step: '0.1', min: 0, hint: 'Skip kept segments shorter than this.' }) +
        '</div>' +
        RK.pathField(view, { id: 'out', label: 'Save cut list to (optional)', kind: 'save', filter: 'json', placeholder: 'state\\edl\\<clip>_autocut.json (default)', hint: 'Leave empty for the default path.' }),
        undefined, true
      );
      h += '<div class="rk-adv">' + RK.sectionLabel('Resolve integration (Studio only)');
      h += RK.toggleRow(view, {
        id: 'doImport', title: 'Import the cut as a new Resolve timeline', badge: 'Studio only',
        hint: 'Needs the external Resolve API (Studio). On free, import the EDL manually: File › Import › Timeline.'
      });
      h += RK.toggleRow(view, {
        id: 'markers', title: 'Add SILENCE markers to the open timeline', badge: 'Studio only',
        hint: 'Needs Resolve Studio. On free, run kit_07_silence_markers from Workspace › Scripts inside Resolve.'
      });
      h += '</div>';
      return h;
    },
    args: function (view) {
      const a = ['--input', num(RK.fv(view, 'input'))];
      [['noiseDb', '--noise-db'], ['minSilence', '--min-silence'], ['pad', '--pad'], ['minKeep', '--min-keep'], ['out', '--out']].forEach(function (pair) {
        const v = num(RK.fv(view, pair[0]));
        if (v) a.push(pair[1], v);
      });
      if (RK.fc(view, 'doImport')) a.push('--import');
      if (RK.fc(view, 'markers')) a.push('--markers');
      return a;
    },
    validate: function (view) {
      if (!num(RK.fv(view, 'input'))) return { ok: false, msg: 'Choose a clip to autocut.', field: 'input' };
      const nums = [['noiseDb', 'Noise floor'], ['minSilence', 'Min silence'], ['pad', 'Padding'], ['minKeep', 'Min keep']];
      for (let i = 0; i < nums.length; i++) {
        if (badNumber(RK.fv(view, nums[i][0]))) return { ok: false, msg: nums[i][1] + ' must be a number.', field: nums[i][0] };
      }
      const ms = num(RK.fv(view, 'minSilence'));
      if (ms && Number(ms) <= 0) return { ok: false, msg: 'Min silence must be greater than 0.', field: 'minSilence' };
      return { ok: true };
    },
    label: function (view) { return 'AutoCut · ' + (RK.basename(RK.fv(view, 'input')) || 'clip'); },
    outputs: function () { return [{ label: 'EDL folder', target: 'edl', icon: 'autocut' }]; }
  };

  /* ======================================================================
     SCENES
     ====================================================================== */
  RK.toolDefs.scenes = {
    title: 'Scene Detect', group: 'Cut & finish', icon: 'scenes', tool: 'scenes',
    eyebrow: 'Cut & finish · Scene Detect', heading: 'Find every cut point.',
    blurb: 'Spots where one shot changes to the next. List the timestamps, or split every scene into its own clip plus a cut list for Resolve.',
    tags: ['Finds scene changes', 'Split into clips', 'Resolve markers'],
    formTitle: 'What should we find?', formDesc: 'Scene detection looks at the picture, not the sound, and works on any video ffmpeg can open.',
    readyHint: 'Split clips and cut lists land in state\\edl and state\\prep.',
    defaults: function () { return { mode: 'detect' }; },
    form: function (view) {
      const mode = RK.fv(view, 'mode', 'detect');
      const d = (RK.state.meta && RK.state.meta.defaults && RK.state.meta.defaults.scenes) || {};
      let h = '';
      h += RK.choiceField(view, {
        id: 'mode', cols: 2, options: [
          { value: 'detect', title: 'Detect changes', sub: 'List scene-change timestamps', icon: 'search' },
          { value: 'split', title: 'Split into clips', sub: 'Cut every scene into its own file + EDL', icon: 'autocut' }
        ]
      });
      h += RK.pathField(view, {
        id: 'input', label: 'Source clip', kind: 'file', filter: 'video', required: true, chips: 'video',
        placeholder: 'C:\\Videos\\episode01.mp4', hint: 'Video file on this PC.'
      });
      h += RK.numField(view, {
        id: 'threshold', label: 'Sensitivity (how different a shot must look)', placeholder: String(d.threshold != null ? d.threshold : 0.35), min: 0.05, max: 0.95, step: 0.01, adv: true,
        hint: 'Between 0.05 and 0.95. Lower catches subtler cuts; higher catches only hard cuts.'
      });
      if (mode === 'detect') {
        h += RK.toggleRow(view, {
          id: 'markers', title: 'Add SCENE markers to the open timeline', badge: 'Studio only', adv: true,
          hint: 'Needs the external Resolve API (Studio). On free, run kit_08_scene_markers from Workspace › Scripts inside Resolve.'
        });
      } else {
        h += RK.note('', 'Every detected scene is written as its own clip, with a matching EDL for Resolve. Outputs land in <code>state\\edl</code> and <code>state\\prep</code>.');
      }
      return h;
    },
    args: function (view) {
      const mode = RK.fv(view, 'mode', 'detect');
      const a = ['--input', num(RK.fv(view, 'input'))];
      const th = num(RK.fv(view, 'threshold'));
      if (th) a.push('--threshold', th);
      if (mode === 'split') a.push('--split');
      else if (RK.fc(view, 'markers')) a.push('--markers');
      return a;
    },
    validate: function (view) {
      if (!num(RK.fv(view, 'input'))) return { ok: false, msg: 'Choose a video clip to scan.', field: 'input' };
      const th = num(RK.fv(view, 'threshold'));
      if (th && (!isFinite(Number(th)) || Number(th) < 0.05 || Number(th) > 0.95)) {
        return { ok: false, msg: 'Threshold should be between 0.05 and 0.95.', field: 'threshold' };
      }
      return { ok: true };
    },
    label: function (view) {
      return 'Scene Detect · ' + (RK.fv(view, 'mode', 'detect') === 'split' ? 'Split' : 'Detect') + ' · ' + (RK.basename(RK.fv(view, 'input')) || 'clip');
    },
    outputs: function (args) {
      if (args.indexOf('--split') === -1) return [];
      return [
        { label: 'EDL folder', target: 'edl', icon: 'scenes' },
        { label: 'Split clips', target: 'prep', icon: 'folder' }
      ];
    }
  };
})(window.RK);
