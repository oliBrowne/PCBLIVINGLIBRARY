# Working on ecadlib

Requirements, the code layout, the test suites, the accuracy gate, releases and open next steps.

On this page:

* [Running the tests](#running-the-tests)
* [Robustness tests: real-world BOMs, fuzzers, CLI smoke](#robustness-tests-real-world-boms-fuzzers-cli-smoke)
* [End-to-end tests and the test pack (`tests/test_e2e.py`, `ecadlib testpack`)](#end-to-end-tests-and-the-test-pack-teststest_e2epy-ecadlib-testpack)
* [`eval`: accuracy test set and scorer (`ecadlib/eval/`)](#eval-accuracy-test-set-and-scorer-ecadlibeval)
* [Releases](#releases)
* [How the sample outputs in `out/` were made](#how-the-sample-outputs-in-out-were-made)

Tests: `python3 -m tests.test_ui` covers the workspace, web server, MCP server and CLI. `python3 -m tests.test_offline` covers the core modules. `python3 -m tests.test_footprints` checks generated footprints by part type against KiCad's library and the KLC rules.

Holds: `tests/test_hold_matrix.py` has a row for each hold code (`ecadlib/messages.py`, `ecadlib/holds.py`), or a line that says why it has none: a good part, which is released, and the same part with one thing wrong, which is held for that reason. `tests/test_hold_lifts.py` runs the checks that lift a hold, with a right and a wrong input each. A new hold needs a row (the test fails until it has one or says why not); the top of the file shows how to write it.

Requirements: Python 3.10 or later (tested on 3.11 and 3.13) with `requests`, `pandas`, `openpyxl`, `jsonschema`, `olefile`, `xlrd`, `pypdf` and `pypdfium2` (and `tomli` on Python 3.10), which pip installs. `pypdf` and `pillow` are optional extras. `easyeda2kicad` was installed only so its source could be read for the endpoints; nothing imports it at runtime.

```
PCBLIVINGLIBRARY/
├── ecadlib/                  # the package (one module per job; the main ones below)
│   ├── cli.py                # `ecadlib <command>`: every command is registered here
│   ├── app.py                # Workspace: the shared actions behind the web UI, MCP server and CLI
│   ├── bom_triage.py         # BOM CSV/XLSX -> triage report (.md + .csv); bom_inputs.py reads the formats
│   ├── librarian.py          # BOM -> library plan: reuse, KiCad libraries, EasyEDA, standard parts, datasheet reader
│   ├── release_check.py      # the release check every part passes before it is published
│   ├── datasheet.py          # the datasheet reader (any model through ecadlib/llm/), crosscheck.py its second read
│   ├── footprint_gen.py      # IPC-7351B generator -> .kicad_mod; footprint_adv.py: BGA, connectors, pad tables
│   ├── stdparts.py           # the standard package table (package_specs/)
│   ├── altium_lib.py         # pure-Python .PcbLib/.SchLib writer and reader (cfb.py: the OLE2 container)
│   ├── altium365.py          # Altium 365 release plan + push through the Nexar Design API
│   ├── altium_dblib_sync.py  # Altium without 365: the same plan -> .DbLib / .SVNDbLib library folder
│   ├── altium_menu.py        # the ecadlib menu inside Altium (kicad_menu.py: the KiCad plugin)
│   ├── kicad_export.py       # plan -> .kicad_sym + .pretty + .3dshapes + lib tables
│   ├── change_gate.py        # change control for released parts
│   ├── providers.py          # part sources: EasyEDA, JLCPCB / LCSC search, DigiKey/Mouser/Nexar
│   ├── mcp_server.py         # MCP server (stdio; mcp_http.py for HTTP)
│   ├── ui/                   # local web UI, one static page and a stdlib server
│   ├── eval/                 # accuracy set, scorer, replay gate and golden snapshots
│   └── package_specs/        # standard package specs (JSON) and the KiCad footprint name list
├── examples/                 # sample BOMs, symbol pin lists, a small KiCad library, plugin and workflow examples
├── tests/                    # `python -m tests.run_all` (no pytest needed); fixtures in tests/fixtures/
├── docs/                     # these pages; scripts/ui_screenshots.js retakes the web UI pictures
├── installer/windows/        # builds the Windows setup .exe
├── site/                     # the landing page (pcblivinglibrary.vercel.app)
└── out/                      # sample outputs, used by tests and docs (see out/README.md); do not regenerate
```

## Running the tests

```
python -m tests.run_all -j auto             # everything, one process per core; without -j one after the other
python -m tests.run_all test_kicad          # only the tests whose file.name contains this
python -m tests.run_all --list              # their names, nothing is run
```

* **A test that cannot run here** (no KiCad, not Windows, no browser) calls `skip("why")` from `tests/fixtures_lite.py`.
  It is printed as `skip`, never as `ok`, and the end of the run lists every skip with its reason. Each run in CI says
  how many it may have (`--max-skips`): more means that a tool went missing and its tests run nowhere. A new test that
  needs such a tool raises that number in the workflows. A package that ecadlib itself depends on is no reason to skip.
* **A test that crashes or hangs** (`--limit`, 900 s) is red, with where it was, and the files after it still run.
* **No test reaches the internet:** `tests/offline/sitecustomize.py` refuses every host but this computer, in the
  programs a test starts too (Python only: not a browser or KiCad). `ECADLIB_TESTS_NET=FILE` writes down each try.
* **The page tests** (`tests/test_ui_browser.py`) need a Chromium or Chrome: `ECADLIB_CHROMIUM=/usr/bin/google-chrome`.
  In CI the Linux job with Python 3.13 runs them.

## Robustness tests: real-world BOMs, fuzzers, CLI smoke

```
python3 -m tests.test_realworld_boms        # BOM exports as engineers make them, plus the error contracts
python3 -m tests.test_fuzz [SCALE]          # deterministic fuzzers (fixed seeds, ~12 s; SCALE=15 for a long run)
python3 -m tests.test_cli_smoke [--subprocess]   # every command: -h and a minimal offline run
```

* **BOMs:** Altium ActiveBOM CSV/XLSX (title rows, `Manufacturer Part Number 1/2`, totals), KiCad 8 (`${QUANTITY}`, `${DNP}`), JLCPCB, DigiKey and Mouser cart exports, Octopart, semicolon CSV with decimal commas in latin-1, UTF-8 with BOM, UTF-16 (Excel "Unicode Text"), hand-made Excel with merged title rows, a cover sheet, blank lines, DNP marks and `R1-R10` ranges. They were run through triage, librarian, resolve, release-check, kicad-export, dblib, dblib-sync, dedupe, upkeep, the web UI upload and the MCP tools.
* **Spreadsheet safety:** report CSVs go through `ecadlib/sheetsafe.py`. A cell that a spreadsheet would run as a formula (`= + - @`, tab, CR) gets a leading apostrophe, and `read_bom` removes it again. Numbers (`-5`, `+3.3`) are not changed. The DbLib's `.xlsx` stores every cell as text and its `.csv` keeps bare `=Name` references, so Altium's `=Value` Comment still works.
* **Fuzzers:** the BOM reader, `sexpr.parse`, the KiCad footprint/symbol importer, the Altium OLE readers (`.SchDoc`, `.PcbLib`), package-spec validation and build, `ecadlib.toml` loading, the web UI's JSON endpoints and the MCP tools. Each target may raise only its documented error type (listed in the file's docstring); anything else fails with the input that caused it.
* **CLI smoke:** every registered command answers `-h`. A minimal real invocation of each one (offline, in a temporary folder with `$HOME` redirected) must exit with an expected code, print no traceback and change nothing outside its output folder. `--subprocess` runs the installed `ecadlib` script instead, for the fresh-install check: `pip wheel --no-deps .`, install the wheel into a clean venv (Python 3.11 and 3.13), and run `python -m tests.test_cli_smoke --subprocess` from outside the checkout. `test_third_party_imports_are_declared` fails when a module imports a package that is not in `[project] dependencies` (only `pillow` and `pypdf` are optional extras).
* **Files and locales:** every report, plan, state and KiCad text file is read and written as UTF-8 whatever the system locale (Windows' cp1252 used to crash on `10kΩ`). `plan.json`, `librarian_state.json` and the datasheet batch state are replaced atomically (`ecadlib/fsutil.py`: temp file, fsync, rename), so a crash or a full disk leaves the previous file instead of a truncated one; a damaged HTTP cache entry counts as a miss. `python3 -m tests.test_review_rvh` holds the regression tests.

## End-to-end tests and the test pack (`tests/test_e2e.py`, `ecadlib testpack`)

```
python3 -m tests.run_all test_e2e test_testpack    # about a minute; the KiCad checks skip without kicad-cli / pcbnew
ecadlib testpack --out testpack                    # then open testpack/CHECKLIST.md in Altium Designer / KiCad
```

**Golden path.** `tests/test_e2e.py` runs the real `ecadlib` command in subprocesses, from an empty folder, as a user
would: `init --yes`; `project` on an Altium `.PrjPcb` (two `.SchDoc` sheets, written by ecadlib's test helper, not by
Altium); `librarian --offline` on a KiCad 7 hierarchical `.kicad_sch`, on that Altium BOM and on an `.xlsx`;
`release-check --allow` after the datasheet part is reviewed; `kicad-export` (three libraries into one KiCad project
folder), `kicad-dblib`, `export-parts`, `dblib-sync` and `altium365 push` (`--dry-run` and against a local fake Nexar).
Sources are offline and recorded (`tests/e2e_support.py`): real KiCad library files fetched from gitlab.com on 2026-10-16
(`tests/fixtures/e2e/kicad/`), put into the HTTP cache the way an online run leaves them; a SYNTHETIC EasyEDA payload;
SYNTHETIC Claude answers from a local server reached through `ANTHROPIC_BASE_URL` (which the datasheet reader now
honours, as the Anthropic SDKs do). Every other request goes to a dead proxy, so nothing reaches the internet.

Each output is then loaded by its tool:
* **KiCad** (7.0.11 here): `kicad-cli sym export svg` / `fp upgrade` / `fp export svg` on every library; pcbnew places
  every part of the database library's SQLite table through the project's `fp-lib-table` (DRC's library check finds each
  one, unchanged; a bogus library and a bogus name are reported, so the check is live) and DRC passes on a board of each
  library. The export is KiCad 8 format, so on KiCad 7 a KiCad 7 copy is loaded (`e2e_support.kicad7_copy`: properties to
  `fp_text`, `(hide yes)` to `hide`, `(fill no)` to `(fill none)`; pads untouched). The optional CI job `kicad` also runs
  these tests on KiCad 8 (PPA), as they are.
* **`.kicad_dbl` + SQLite** (no KiCad needed): every row's Symbol and Footprint is in the `.kicad_sym` / `.pretty`, every
  mapped column exists, and the rows are exactly the ready parts.
* **Altium** (file level only, nothing was opened in Altium Designer or Altium 365): every `.PcbLib` / `.SchLib` reads
  back with pyaltiumlib and ecadlib's reader with the same names; every Library Ref / Footprint Ref in the DbLib table and
  the parts table is in the file it names; the Altium 365 release (fake Nexar) names files uploaded in the same run, byte
  for byte our libraries, with the part's parameters.
* **MCP:** `ecadlib mcp` over stdio: initialize, tools/list, then `workspace_info`, `librarian_run`, `held_parts` and a
  call with a missing BOM (a clear error, no traceback).
* **Again, and after a crash:** the whole path runs a second and a third time on the same folder. The second run changes
  only the API log, the librarian's per-run state, `review.md` (written before the `--allow`) and init's
  `ecadlib.toml.proposed` (the rules file is kept); the third changes nothing but the log. A librarian killed with
  SIGKILL after its first parts recovers on the next run with the same plan and library files as an uninterrupted run.

Bugs these tests found, fixed (each with a test that fails without the fix): a KiCad part whose 3D model could not be
downloaded lost its official footprint; `kicad-export` replaced the project's whole library tables; `init` crashed
printing a numeric proposal; a re-run rewrote unchanged `.PcbLib` files with a new date, and `--allow` left `plan.json`
in a key order the next run changed. `.PcbLib` / `.SchLib` writes are now atomic.

**Test pack.** `ecadlib testpack --out DIR` builds six parts offline through the same pipeline (librarian with the
`standard` source and the pack's own KiCad library as `--lib`, release check, `dblib-sync`, `kicad-export`,
`kicad-dblib`, `export-parts`): 0603 resistor, SOT-23 NPN, SOIC-8 dual op amp, VQFN-16 with exposed pad, USB-C
receptacle (stacked pads, slots, NPTH) and a 1x05 2.54 mm THT header. `CHECKLIST.md` says what to open in Altium
Designer (the DbLib, with its Excel file at `C:\ecadlib\testpack`), Altium 365 and KiCad 8+, and what each part must
look like; `tests/test_testpack.py` checks those geometry claims against the files, reads the Altium side back and
loads the KiCad side in KiCad. Whether Altium Designer opens the DbLib, previews the parts and releases them is exactly
what the checklist is for: not verified here.

## `eval`: accuracy test set and scorer (`ecadlib/eval/`)

The live benchmark on 110 of these parts (method, results per family, every miss, cost, how to rerun) is in
[docs/benchmark.md](benchmark.md).

How often does the pipeline get a part right, and what does it cost? `ecadlib/eval/sets/kicad-v1.json` holds 331 real
parts with a known answer, taken from KiCad's official libraries (kicad-symbols 9280a93, kicad-footprints f8440fa):
chip passives 36, SOT 40, SOIC 30, TSSOP/MSOP/SSOP 30, QFN/DFN/SON 40, QFP 25, BGA/CSP 25, diodes 25, power SMD
(DPAK, LFPAK ...) 15, THT 30, connectors 35. Each case has the MPN, manufacturer, the package a BOM would name, a
datasheet link (315 of 331), the KiCad footprint it should match, the symbol's pin numbers and names, and `from`:
a KiCad symbol whose name is the MPN (footprint = its Footprint property, manufacturer from the datasheet's domain), a
connector footprint whose name carries the maker's part number (JST, Molex, Wurth), or a curated chip-passive ordering
code (Yageo, Panasonic, Murata, Samsung, KEMET, Lite-On; size code -> KiCad chip footprint). Only numbers are kept from
KiCad's files (pad centres, sizes, drills, courtyard box; pin names), CC-BY-SA 4.0 with the libraries exception.
`ecadlib eval build-set --symbols DIR --footprints DIR` rebuilds it from fresh checkouts (deterministic selection).

```
ecadlib eval run [--limit 30] [--family qfn,bga] [--model M] [--sources standard,easyeda,datasheet] -o out/eval/a
ecadlib eval run --record out/eval/rec -o out/eval/a      # live, and keep every Claude answer
ecadlib eval run --replay out/eval/rec -o out/eval/b      # re-score later (new scorer, new builder) without paying
ecadlib eval compare out/eval/a out/eval/b                # pass rate and $/part per family, cases that flipped
```

`run` writes one BOM of the cases and sends it through `librarian.run` (default sources: the rules' order without
`kicad`, which is the ground truth here). Whatever source answers, its `.kicad_mod` and `.SchLib` are scored
(`ecadlib/eval/score.py`): pad count and numbers; pad 1 (A1) position, which catches mirrored and rotated parts;
pitch (most common nearest-neighbour spacing); every pad's centre/size/drill; courtyard box; symbol pin numbers and
names (80 % of the names KiCad gives must agree after normalising overbars and case, or be a known spelling of KiCad's, and none may be on the wrong pin). Positions are compared after centring both pad boxes, so a
different origin is reported but does not fail. Tolerances (`--tol pos=0.05 size=0.10 pitch=0.01 courtyard=0.25
pin1=0.25 drill=0.05`) are looser than `footprint-bench`'s because a datasheet's nominal dimensions differ a little
from KiCad's. Thermal vias inside an exposed pad are ignored. The report (`report.md`, `report.json`) gives the pass
rate overall, per family and per answering source, per-field counts, tokens and USD per part (from the message's
usage block when live, cached or replayed; otherwise datasheet's estimate, rough without a key) and wall time. Without
a key and without `--replay` nothing is sent: parts that need Claude are reported unresolved, with an estimate.

Checked here (the live accuracy number is in [docs/benchmark.md](benchmark.md)): KiCad's footprints and symbols score 331/331 against
themselves; the scorer fails a 0.65 mm-pitch QFN built in place of a 0.5 mm one (pitch), a mirrored footprint (pin 1),
a missing exposed pad (pad count). The whole set through the `kicad` source (KiCad libraries served from local
clones; GitLab rate-limited the live crawl): first 295 parts resolved, 246 pass, with 29 connectors without a
symbol by MPN and 20 parts that got another part's footprint because both BOM lines named the same package (`SOIC-14`
for a 3.9 mm and a 5.3 mm body). Fixed (`fp_share.py`, below), and the eval BOM now gives chip passives and diodes
their R/C/L/D designator (a `U` line is not a capacitor to any source): 331 resolved, 302 pass, the 29 connectors
are the only failures. Shared footprints are still flagged (`footprint shared with`); they now have the same pads.
The `standard` source alone (offline, no key): 74 of 331 resolved, all 74 with the right footprint (0 wrong), 57
pass (the others get a footprint but no symbol by design: ICs, and TVS diodes, whose uni/bidirectional pin names the
MPN does not settle); chip 36/36, diode 21 resolved, sot 15. It answers only what the name settles: no JEDEC default
body any more (an earlier version gave 115 answers, 14 of them wrong, from bare `SO-14` / `SOIC-8` / `TDFN-12-1EP`). Estimate mode on the whole set: ~$0.60 per part on Opus 5.5
synchronous, mostly because PDFs that cannot be downloaded here are guessed at 30 pages.

### Accuracy can't silently drop: `eval gate` and `eval golden` (`ecadlib/eval/gate.py`, `golden.py`)

```
python -m ecadlib eval gate                     # whole set, offline, vs ecadlib/eval/baselines/kicad-v1.json (exit 1 on a drop)
python -m ecadlib eval gate --update            # deliberate change: rewrite the baseline, review the diff, commit it
python -m ecadlib eval gate --allow-unverified  # list parts built from the read's own numbers without failing for them
python -m ecadlib eval gate --make-replay       # rebuild the replay pack (after a set or standard-table change)
python -m ecadlib eval golden                   # rebuild testpack / demo / package_specs outputs, compare fingerprints
python -m ecadlib eval golden --update [--group specs]   # deliberate change: rewrite ecadlib/eval/golden/*.txt, commit
```

**Scoreboard** (CI job `scoreboard`, `ecadlib/eval/scoreboard.py`): `python -m ecadlib eval scoreboard [--update]`
replays REAL recorded reads (your assistant's, the 12 December 30-part BOM, `ecadlib/eval/realparts/e2e-1212/`: the
BOM, every recorded answer with its pages, each PDF's link and SHA-256; no PDF) offline in two passes (as shipped, and
the first read alone with the cross-check off), scores every part against KiCad's library (`truth.json`, pinned
commits; unverified truth where KiCad has none) and fails when a part released and right in
`ecadlib/eval/baselines/realparts-e2e-1212.json` is now wrong, a part is newly released and wrong, or a part that was
not released there now is (see "Who is released" below). About 12 s.
`--pdfs DIR` / `--fetch-pdfs` give it the PDFs (matched by SHA-256; report only, minutes). Results:
[docs/benchmark.md](benchmark.md#real-part-scoreboard-every-pr-offline-free).

**Who is released.** Both baselines list, part by part, whether it is released or held, and both checks fail when a
part that was held is now released, right or not: a lost hold raises no pass rate and no "wrong" count, it only makes
more parts go out with no person's look. If your change means it, run `python -m ecadlib eval gate --update` or
`python -m ecadlib eval scoreboard --update` and commit the file: the parts are then lines of the pull request that
somebody reads. Neither list counts the released parts or says when it was written, so two pull requests that release
different parts merge. A part or a bait of a baseline that a run does not have fails the check. A part
that is now held passes and is listed; run `--update` for it too, or nobody is told when that hold is lost again.

**Baits** (`ecadlib/eval/bait.py`). The parts of both checks are read right, so with every hold switched off they would
still pass. The scoreboard therefore also builds 22 made-up parts that are wrong on purpose (a recorded read taken for
a made-up part number and changed, or a BOM line that contradicts itself), one for each of the main rules that hold a
part. They are not all the rules: `tests/test_hold_matrix.py` has a row for each reason that can hold a part (or says
why there is none yet), and only that test sees the others go. The scoreboard's first line says `bait held 22 of 22`; it
fails when one is released or is held for something else than what is wrong with it, and `--update` does not change that.
A new hold rule gets its row in the matrix and, when only it stands between a wrong part and the library, its bait: a
function of a few lines that makes the wrong part and, with `wrong=False`, its right twin, which a test asks to be
released. Nothing in a bait may say something wrong about a real part.

**Gate** (CI job `accuracy-gate`, and a test in every run of the suite): `eval run` on all 331 cases with sources `standard,datasheet`,
no network (every request refused and counted) and no keys, the datasheet step answered from the committed replay pack
`ecadlib/eval/replay/kicad-v1.json.gz` (154 KB, one gzip JSON). The pack is **synthetic**, not a model's reading: the
answer a perfect reader would give, in the strict output schema the reader validates: printed min/nom/max dimensions
for the 122 packages the standard table gives by dimensions (gullwing, no-lead, QFP, chip; the IPC generator builds the land) and the
land-pattern table (`pad_table`) copied from the reference pads for the other 209 (BGA, connectors, THT, power), with the
case's pins; and the perfect answer to the cross-check's second read (`crosscheck.py`: the same critical numbers and
pins), so `[datasheet] cross_check = "auto"` runs as shipped (of the 263 reads, 169 pad-table reads
compare pin count and pins only and stay "unchecked", 71 are "self-checked" and 23 "skipped": no other source agrees with any, so all 263 are held for a person, 295 of the 331 cases in all; a held part is scored like a released one). So the gate measures the pipeline (reader checks, spec conversion, generators, pad tables, symbol writer,
librarian, scorer), not a model: the footprint is right when the reader's answer is right. How often ecadlib reads a
real datasheet correctly is the live benchmark, [docs/benchmark.md](benchmark.md). The gate fails when a family's pass rate drops more than `--tol` (default 0.01) below the
baseline, when any case that passes in the baseline fails, or when a case held in the baseline is now released; new
passes are listed (`--update` locks them in). Its first line says how many of the 331 are released and how many held.
Committed baseline: 328/331 (bga 25/25, chip 36/36, connector 33/35, diode 25/25, power 15/15, qfn 39/40, qfp 25/25,
soic 30/30, sot 40/40, tht 30/30, tssop 30/30), about 45 s. The three failures: footprint_adv's pad-table checks reject
two Neutrik jacks (no pad 1: pads `G`, `S`, `T`, and `1+`, `1-`) and one `_ThermalVias` package in whose copied
reference pads of two numbers overlap. (Two TO
cans failed before `sexpr.courtyard_bbox` counted arc-drawn courtyards; the set's three affected references were
rebuilt.) A real model's accuracy is still `eval run --record` / `--replay` with
a key (not run here: no key).

**Golden snapshots** (`tests/test_evalgate.py`, in the test job): normalised fingerprints of the files we write for the
six testpack parts, the demo BOM and 96 package specs (all `package_specs/*.json`, `advanced/*.json` and every 20th
standard-table entry, written the librarian's way: `convert_footprint` -> `write_pcblib`), in
`ecadlib/eval/golden/{testpack,demo,specs}.txt` (390 KB of text). One line per thing that matters: KiCad footprint
properties and every pad (more than 16 pads: pad 1 in full, the others grouped by shape/size/drill/layers with count,
centre box and hash), graphics per layer as count + bounding box + hash; symbol fields and every pin; Altium pads in mm,
every footprint / body / component parameter and every SchLib pin; DbLib and KiCad database rows. Not in it: uuids,
generator stamps, Altium UNIQUEIDs, GUIDs, MODELID / checksum and the file header's DATE / TIME (Altium files are read
back with `altium_lib`'s reader, so the container's timestamps never enter; a test writes the same footprint at two
`SOURCE_DATE_EPOCH`s: different bytes, same fingerprint). A change fails with a diff such as
`~ changed: spec/SOT-23.kicad_mod` / `-(pad 1 smd roundrect (at -0.9375 -0.95) (size 1.475 0.6) ...` / `+(... (size 1.485 0.6) ...`.

**Updating** after a deliberate change (a better generator, a new exporter field): run the command with `--update`,
read `git diff ecadlib/eval/baselines ecadlib/eval/golden`, and commit it in the same commit as the code that caused it,
saying why in the message. Never update to make an unexplained failure go away. When the set or the standard table
changes, `eval gate --make-replay` first (a test fails while the committed pack is stale).

## Releases

The version lives in one place, `ecadlib/__init__.py` (`__version__`); `pyproject.toml` reads it from there. To cut a release:

1. Bump `__version__` (for example `0.3.0`).
2. In `CHANGELOG.md`, rename `## [Unreleased]` to `## [0.3.0] - YYYY-MM-DD`, add a new empty `## [Unreleased]` above it, and update the compare links at the bottom.
   Start the section with a part `### In short`, written for somebody who uses ecadlib: what they have to look at, what is new, what is different. It becomes the notes on GitHub's release page, with a link to the rest of the section. Without that part the whole section does, up to the 125,000 characters GitHub takes.
3. Run `python -m tests.run_all`, commit, and merge to `main`.
4. Tag that commit and push the tag: `git tag v0.3.0 && git push origin v0.3.0`.
   Or, without a terminal, make the tag on GitHub's release page:
   `https://github.com/oliBrowne/PCBLIVINGLIBRARY/releases/new?tag=v0.3.0&target=main`, title `ecadlib 0.3.0`,
   then **Publish release**. The workflow attaches the files and replaces the notes with those from the changelog.

The `release` workflow (`.github/workflows/release.yml`) then checks that the tag, `__version__` and the changelog agree, runs the tests on Linux and Windows, builds the sdist, the wheel and the Windows installer (signed when [code signing](code-signing.md) is set up) and tries each. Only when all of that is green does it create the GitHub release with the notes from the changelog, and publish to PyPI. `.github/scripts/release_texts.py` makes the notes, and turns the README's links into full ones at the tag, because the README is also the project's page on PyPI, where `docs/START_HERE.md` leads nowhere. To see both beforehand: `python .github/scripts/release_texts.py notes v0.3.0`, and `readme v0.3.0`, which changes `README.md` in your checkout (`git checkout README.md` undoes it). The installer is attached twice, as `ecadlib-setup-0.3.0.exe` and as `ecadlib-setup.exe`: a link to the second name (`releases/latest/download/ecadlib-setup.exe`) never goes stale. Every PR also builds and smoke-tests the packages (the `package` job in `tests.yml`).

PyPI publishing uses [trusted publishing](https://docs.pypi.org/trusted-publishers/), so no API token is stored in the repository. The repository owner sets it up once:

* On PyPI, add a trusted publisher (a "pending publisher" before the first upload, under *Your projects > Publishing*): project `ecadlib`, owner `oliBrowne`, repository `PCBLIVINGLIBRARY`, workflow `release.yml`, environment `pypi`.
* On GitHub, create an environment named `pypi` (*Settings > Environments*). Restricting it to `v*` tags and adding a required reviewer is recommended.

If the `ecadlib` name is taken on PyPI, change `name` in `pyproject.toml` and the publisher entry to match.

## How the sample outputs in `out/` were made

These ran once, in 2026-10, from the repository root; tests read the results, so they stay as committed.

```
python3 -m pip install easyeda2kicad                       # 1.0.1, used only to read its endpoint code
python3 -m ecadlib.footprint_gen gen ecadlib/package_specs/*.json -o out/footprints/ecadlib.pretty
for each of 6 footprints:  python3 -m ecadlib.footprint_gen compare out/footprints/ecadlib.pretty/<fp>.kicad_mod \
      https://gitlab.com/kicad/libraries/kicad-footprints/-/raw/master/<Lib>.pretty/<fp>.kicad_mod   > out/footprints/compare_vs_kicad_official.txt
python3 -m tests.test_offline                               # 11/11 ok (incl. Altium 365 plan/push, Nexar schema, PcbLib/SchLib writer)
python3 -m ecadlib.bom_triage examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints -o out/triage_sample_bom
export SOURCE_DATE_EPOCH=1791936000                         # reproducible PcbLib dates
python3 -m ecadlib.altium_lib pcblib ecadlib/package_specs/*.json -o out/altium_models/PcbLib
python3 -m ecadlib.altium_lib schlib examples/symbols/*.json -o out/altium_models/SchLib
python3 -m ecadlib.altium365 plan examples/sample_bom.csv --triage out/triage_sample_bom.csv --models out/altium_models -o out/altium365/plan.json
python3 -m ecadlib.altium365 push out/altium365/plan.json --workspace https://example.365.altium.com --dry-run -o out/altium365/push_dry_run.json
```

The HTTP cache (`out/http_cache/`) and `__pycache__` were deleted after the runs. They are recreated on the next run.

Open work is in the [roadmap](../ROADMAP.md) and the [issues](https://github.com/oliBrowne/PCBLIVINGLIBRARY/issues).
