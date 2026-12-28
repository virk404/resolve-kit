# Screenshots and demo GIF

All images here are captured from the real **ResolveKit Studio** app on real footage with the
bundled sample clips. Nothing is a mockup.

| File | What it shows | Size |
|---|---|---|
| `overview.png` | Home ("Start here"): goal picker, readiness card with Fix links, recent runs, more tools | 1440x1000 |
| `style-studio.png` | Style Studio with Hinglish captions and caption looks | 1440×1000 |
| `edit-machine.png` | Edit Machine speed-ramp graph, anchors and bake controls | 1440×1000 |
| `rotoscope.png` | Rotoscope result on a beach-walk clip | 1440×1000 |
| `color.png` | Color page with a bundled Look and before/after split | 1440×1000 |
| `reel-recipe.png` | Reel Recipe result: highlights, ready-to-use files, rebuilt draft and storyboard | 1440×1000 |
| `demo.gif` | Animated tour built from overview, style-studio, edit-machine, rotoscope and color | 1200×720 |

## Rebuilding the demo GIF

`demo.gif` is generated from the five PNGs by a small Pillow script:

```powershell
python -m pip install pillow
python tools\make_demo_gif.py
```

Options: `--width 1000 --fps 6 --colors 96` makes a smaller file, `--out path.gif` changes the
destination. The script has no network access and uses fonts bundled in `fonts/`.

## Re-capturing screenshots (contributors)

- Run the studio from the suite folder and use **relative sample paths** (`samples\...`) in every
  input field, never a path containing your Windows username or personal folders.
- Use a browser window wide enough for the 3-column layouts; the page screenshots are 1440x1000.
  Capture Home (`#overview`) in Simple mode with the readiness card in its default state.
- Use footage you are allowed to publish (the README screenshots use free stock clips from
  Mixkit). Clips are local samples and are not committed to this repository.
- Before committing, check that no screenshot shows a real name, email, API key, local user
  profile path, browser tab title, or terminal history. Crop or retake instead of blurring when
  possible.
- Keep the hero order in the README: Style Studio and Edit Machine first, Rotoscope and Color
  second, then the Reel Recipe result (`#reelrecipe`, scrolled to the result card, with a saved
  recipe selected).
