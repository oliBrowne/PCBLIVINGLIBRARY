# ecadlib landing page

A static page about ecadlib: what it does, the footprints it draws, how often it is right, what it costs, and how to start.
Its text is kept short on purpose: what a visitor needs to understand ecadlib, one or two sentences a section. Everything
else belongs in `docs/`, with a link. No build step and no framework; open it through any static server.

```
python3 -m http.server -d site 8000      # then http://localhost:8000
```

(Opening `index.html` straight from disk does not load `footprints.json`, because browsers block `fetch` on `file://`.)

## Files

* `index.html`, `site.css`, `site.js`: the front page. Same look as the web UI (Hairline: one ground colour, 1px lines,
  mono labels, ease-out motion), light and dark, and it holds still under `prefers-reduced-motion`. All of its text is
  in `index.html`: with no JavaScript, with a script that fails to load, and on paper, every section can be read.
* `keys.html`, `privacy.html`, `terms.html`, `404.html`: plain pages on the same style sheet. `privacy.html` says the
  same as `PRIVACY.md` (a test checks that both name the same services).
* `theme.js`: the light or dark choice, for every page. It loads in `<head>`, before the style sheet, so a saved choice
  is there before anything is drawn.
* `walk.js`, `walk.css`: the Altium and KiCad windows in the Workflow section. The prices and the hold in them,
  and the words in short, are what ecadlib shows for TLC5951DAP with KiCad's library left out (`[sources] order = ["standard", "datasheet",
  "easyeda"]`), because that library already has the part; the page says so. Everything is prefixed `wk-`.
* `hero.js`, `hero.css`: the first screen. Scrolling opens one BOM line (TLC5951DAP) into the six things ecadlib
  builds from it (BOM and search, datasheet, symbol, footprint, 3D model, library record), then turns it into the
  Altium panel. Light or dark with the site's theme: each colour in `hero.css` is a `light-dark()` pair, with the dark
  set repeated at the end for browsers without it (a test keeps the two in step); the footprint stays the PCB editor's
  dark screen in both. Its own layout on phones; one still frame under `prefers-reduced-motion`; a plain first screen
  without JavaScript. Every class, id and custom property is prefixed `xh-` so it never meets `site.css`
  (`tests/test_site.py` checks). The footprint's pad colour is one switch: `data-pads="editor"` (the PCB editor's red)
  or `"copper"` on the hero's `<section>` in `index.html`.
* `hero-data.js`: the TLC5951DAP footprint and symbol the hero draws, made by ecadlib's own `footprint_gen` and
  `symbol_layout`. Rebuild after changing either: `python3 scripts/build_site_hero.py` (a test fails while it is stale).
  The BOM, the source lines and the Altium panel in the hero are an example run, and the page says so.
* `hairline.js`: the line figure in "Your model", from [Hairline](https://github.com/lucasmarkes/hairline) (MIT,
  `hairline.LICENSE.txt`). Only the figures the page uses are in it. Rebuild to change them:
  `sh scripts/build_site_figures.sh`.
* `footprints.json`: six land patterns made by ecadlib's own IPC-7351B generator from `ecadlib/package_specs`, which
  the page draws like Altium's PCB editor. Rebuild after changing the generator: `python3 scripts/build_site_footprints.py`
  (a test fails while it is stale).
* `og.jpg`: the picture a link to the site shows in chat. Rebuild after changing the hero: `node scripts/build_site_og.cjs`.
* `robots.txt`, `sitemap.xml`: for search engines. A new page goes in the sitemap.

## With each release

These texts say what the program does and costs, and go out of date with it. They change in the pull request that goes out with the
release and not before, because `main` is live at once:

* `index.html`: the size of the installer and of the `pip` download, the default model (also in the settings example) and what a part
  costs with it (also in the last card of the opening), the numbers of the 998-line replay (README.md and
  docs/benchmark.md give the same ones), how often a part drawn by AI waits.
* `walk.js`: the price and the words of the AI step, which are what `ecadlib.ai_cost.quote` says for TLC5951DAP with the default model,
  and what its reads cost in a paid run.
* `privacy.html` and `PRIVACY.md`, with a new version line: what goes where. Something a release stops doing stays there as "up to
  version X", because people go on using older versions.

## Publishing

`vercel.json` at the repository root tells Vercel to serve `site/` as plain static files (no install, no build). Every
push to `main` updates https://pcblivinglibrary.vercel.app. Other branches are not deployed: Vercel's free plan allows 100
deployments a day, and once they are used up `main` is refused too. A branch that needs a preview link gets a name that
starts with `claude/site-`. The same file sets a Content-Security-Policy that lets a page load scripts, pictures and data
from this site only, as the privacy page promises: something added from another host will not load until it is named there.
