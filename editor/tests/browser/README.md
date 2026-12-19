# Browser checks of the editor page

The editor's page driven in a headless browser: the checks written while the editor's look was refreshed (tasks 2 to
13 of that work) and the checks of the 1.5 merge (t15: the Export window's world format 3 line, export and import of
a painted physics area, the Import window's Physics area row, and the Share window against an address nothing
answers and against the tests' fake site). One run ends with one line, `SUITE: N of M checks passed`.

This tier is opt-in. It is not part of the fast, build or all tiers and does not run in CI, and the editor does not
depend on anything it needs.

## What it needs

- Node 18 or newer.
- `playwright-core`, for example `npm install --no-save playwright-core` in this folder, or set
  `SCRAPEDIT_PLAYWRIGHT` to a folder whose `node_modules` has it.
- A headless Chromium: `npx playwright-core install chromium-headless-shell`, or set `SCRAPEDIT_CHROMIUM` to its
  executable. Only headless: the runner never opens a window.
- A stand-in game folder, never the real game: a folder with `game/SCRAPSCRAP/scrapscrap_Data` in which `level2` and
  `sharedassets2.assets` are copies (the rest may be links to the real game's files) and `pristine/` with copies of
  the two original files. The runner refuses a `level2` that is a link. Install and restore requests are refused in
  every section anyway; the only builds are of copies of the four-piles example, into the run folder.
- The editor's base data for the stand-in's game version: `--base-cache DIR` or `SCRAPEDIT_BASE_CACHE`, a folder
  holding `base-<build>` (`editor/data` of an editor that has done its first start). The run's editor does not do a
  first start of its own.
- The project's Python environment (`.venv` in the checkout, or `SUITE_PY`, for example in a git worktree).
- The comparison sections (t2, t5, t6, t8, t9, t47) start the editor of an earlier commit of the refresh branch
  beside this one (`git archive`), so they need that branch's history. Leave them out with `--only` where it is not
  there.

## Running it

From the project root:

```
SCRAPEDIT_STANDIN=/path/to/standin SCRAPEDIT_BASE_CACHE=editor/data python -I editor/tests/run.py --tier browser
node editor/tests/browser/run.mjs --standin DIR --base-cache editor/data   # the same, directly
node editor/tests/browser/run.mjs --standin DIR --only t15,t13            # some sections
node editor/tests/browser/run.mjs --standin DIR --shots                   # also the screenshots
```

Options: `--port` (default 8792; the next port is used too, and 8765 and 8767 are refused), `--tmp` (the run folder,
wiped at each run; default `scrapedit-browser-tests` in the system's temporary folder), `--out` (results and
screenshots; default `out/browser-tests`). A full run takes about 40 minutes.

The runner starts this checkout's editor with its own config, its own per-user folders (HOME, XDG_*, APPDATA) and its
own copy of the example levels, all in the run folder, starts one headless browser and runs the sections one after
another against it. The Share checks (t15) run a second editor on the next port, paired with an address nothing
answers and then with the tests' fake site (`editor/tests/fakesite.py`); nothing ever goes to the real site, and Share
is never pressed.

The `nomove` section holds the rule that no status readout moves a control: the rectangles of the top bar's buttons
and of the items of its three menus are the same to the pixel with the level saved, changed, undone, being saved and
refused by a save, and with more or fewer problems counted, at 1920 and 1366 wide and with a short and a long name.

The `restoffer` section holds the offer to switch a level on the foundation "original" to "rest": who is asked, the
one-click switch and its undo, the remembered "Keep as it is", an error staying in the bar, no bar while a build runs,
and every control's rectangle the same before, with and after the bar. With `--shots` it writes `prompt-1366.png` and
`after-switch-1366.png`.

`dropped.txt` lists earlier checks the runner does not run and why, and the checks changed to follow the page.
