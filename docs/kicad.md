# KiCad

The KiCad side: the library as KiCad files, real KiCad checks and KiCad/Altium parity.

On this page:

* [`kicad_export.py`: the same library as KiCad files](#kicad_exportpy-the-same-library-as-kicad-files)
* [`kicad_install.py`: the library in KiCad itself, for every project](#kicad_installpy-the-library-in-kicad-itself-for-every-project)
* [Three ways to get the library into KiCad](#three-ways-to-get-the-library-into-kicad)
* [The ecadlib button in the schematic editor (KiCad 9 and newer)](#the-ecadlib-button-in-the-schematic-editor-kicad-9-and-newer)
* [`parity.py`: KiCad and Altium always match](#paritypy-kicad-and-altium-always-match)
* [Real KiCad checks (`tests/test_kicad_real.py`)](#real-kicad-checks-teststest_kicad_realpy)

## `kicad_export.py`: the same library as KiCad files

```
ecadlib kicad-export out/librarian/plan.json -o out/kicad --name mylib [--lib examples/kicad_lib] [--include-held] [--offline]
python3 -m tests.test_kicad_export
```

Writes what the librarian built for Altium as a KiCad library: `mylib.kicad_sym` (one symbol per plan part, named after it, with Reference, Value, Footprint `mylib:<footprint>`, Datasheet, Description, Manufacturer, MPN, supplier numbers such as `LCSC` and the plan's other parameters), `mylib.pretty/` (one `.kicad_mod` per footprint, renamed to the plan's footprint name), `mylib.3dshapes/` (STEP models, referenced as `${KIPRJMOD}/mylib.3dshapes/X.step`), `sym-lib-table` / `fp-lib-table` with `${KIPRJMOD}` paths (the library's own row is added or replaced; other rows, such as a project's own libraries or another export, are kept, so `-o` can be the KiCad project folder), and `kicad_export.json` (what came from where, and the checks). To put it into a KiCad project, export with `-o` set to the project folder (its own table rows stay), or copy `mylib.kicad_sym`, `mylib.pretty/` and `mylib.3dshapes/` and paste the two `lib` lines into the project's tables; copying the generated `sym-lib-table` / `fp-lib-table` over the project's would drop its rows. Held parts are skipped unless `--include-held`; output is sorted and repeatable.

* **Symbols:** a part whose symbol came from KiCad (`kicad:` or a `--lib` folder) gets that KiCad symbol again, with its `extends` chain flattened and renamed; an EasyEDA symbol is converted again from the EasyEDA data; anything else (datasheet reader, or a source that can't be reached) is drawn from its `.SchLib`, read back with `altium_lib.read_schlib` (pins with type, shape and visibility, body graphics, parts as units, display modes as De Morgan styles).
* **Footprints:** the plan's `.kicad_mod` when there is one, else the `.PcbLib` converted back. STEP files: a KiCad footprint's model comes from `kicad-packages3D` (through the HTTP cache) or next to a `--lib` footprint; a footprint with no KiCad model (every ecadlib-generated or standard one), or one whose KiCad model cannot be had (offline, not cached), gets its `.PcbLib`'s 3D model: the embedded STEP byte for byte, or the extruded body as a STEP (`<fp>_ecadlib.step` when the KiCad model's own name is taken), so KiCad and Altium both have the part in 3D. `kicad_export.json` says where each model came from.
* **Format:** KiCad 8 (`.kicad_sym` version 20231120, footprints at most 20240108), so KiCad 8, 9 and 10 can open it. KiCad 9/10 syntax from the upstream library is written the KiCad 8 way and flags KiCad 8 doesn't know are dropped.
* **Checks:** every file parses with `ecadlib.sexpr`, each footprint passes release_check's footprint rule at the level the release check recorded, and symbol pins are checked against footprint pads. **In KiCad itself** (7.0.11, see [real KiCad checks](#real-kicad-checks-teststest_kicad_realpy)): the `fp-lib-table` resolves in a KiCad project and its footprints match the library; KiCad 7 refuses the KiCad 8 symbol library as such, and loads it with the two KiCad 8 tokens (`exclude_from_sim`, `generator_version`) removed, every pin, graphic and field unchanged. The CI job `kicad` runs the same checks on KiCad 8, 9 and 10 (from the KiCad PPA). A KiCad 7 symbol's `ki_description` becomes the `Description` field.
* **License:** KiCad library content is CC-BY-SA 4.0. An export that includes some gets a `NOTICE.txt`, and the export stays out of git (`out/kicad/` is in `.gitignore`).

## `kicad_install.py`: the library in KiCad itself, for every project

```
ecadlib kicad-export out/librarian/plan.json -o ~/kicad-libs/mylib --name mylib --install
ecadlib kicad-install ~/kicad-libs/mylib [--kicad 9.0] [--dry-run] [--uninstall]
```

`kicad-export` alone writes a library for one project (`${KIPRJMOD}` paths). `--install` puts it into KiCad itself, the
way Preferences > Manage Symbol / Footprint Libraries and Configure Paths would: a `mylib` row in KiCad's own
`sym-lib-table` and `fp-lib-table` (`${ECADLIB_DIR_MYLIB}/mylib.kicad_sym`, `.../mylib.pretty`) and the path variable
`ECADLIB_DIR_MYLIB` = the `-o` folder in `kicad_common.json`; the footprints' 3D models are written as
`${ECADLIB_DIR_MYLIB}/mylib.3dshapes/X.step` (`--models-var`, remembered for later exports), so they show in every
project. `kicad-install DIR` does the install step alone (`--uninstall` takes it out again).

* Every KiCad version found (7 and newer) is done: `%APPDATA%\kicad\N.0`, `~/Library/Preferences/kicad/N.0`,
  `~/.config/kicad/N.0`, the Flatpak's folder, or `$KICAD_CONFIG_HOME/N.0`; `--kicad 9.0` picks one.
* Other rows, their order and layout are kept (rows KiCad wrote over several lines too). A row `mylib` that ecadlib
  wrote, or one that points at this very library, is replaced in place. A row `mylib` of your own that points
  somewhere else (also at a file with the same name in another folder) and a database row of that name are left
  alone: that KiCad is not changed, and the message says to pass another `--nick`. `--uninstall` only removes rows
  ecadlib wrote.
* Each library has a path variable of its own. When another library in another folder has the name already (`acme-parts`
  and `acme_parts` both give `ECADLIB_DIR_ACME_PARTS`), six characters of the folder's checksum are added, and the first
  library keeps working. Two installs started at the same time run one after the other.
* The file as it was before ecadlib first changed it is kept as `*.ecadlib-bak` and is never written over. Later
  copies are numbered (`*.ecadlib-bak-2`, `-3`, ...; the newest 5 are kept).
* A KiCad whose global tables don't exist yet is set up from its own template tables (so KiCad's libraries stay);
  without them it is skipped with a message: start that KiCad once, then run again.
* KiCad 7 can't read the KiCad 8 formats: its rows point at converted copies, `mylib.kicad7.kicad_sym` and
  `mylib.kicad7.pretty`. Run the install again after each export so the copies follow the library.
* KiCad reads these files when it starts and writes `kicad_common.json` when it closes: close KiCad first, start it
  again after.
* Checked in real KiCad 9.0.9 and 10.0.8 (`tests/test_kicad_install.py`): with only the global table (no project
  table) KiCad finds every footprint and every 3D model; with nothing installed it finds none.

## Three ways to get the library into KiCad

**The web page (`ecadlib ui`), step 3 "Send to Altium or KiCad", box "KiCad library".** After step 2 has filled the
library: *Export KiCad library* writes it to `<workspace>/kicad/<bom>/` (a library named `ecadlib_<bom>`, with
`${KIPRJMOD}` tables for one project). *Put it in KiCad (every project)* does the same and installs it as above
(`--install`): rows in KiCad's own tables, the path variable `ECADLIB_DIR_<BOM>` and 3D models through it. The result
lists each KiCad version found and what happened there. Close KiCad first and start it again after.

**The ecadlib window in the PCB editor, "Use in every project".** The project's own `ecadlib` library (what Fill the
library and Add part built) goes into KiCad's own tables as `ecadlib_<project>` (`ecadlib kicad-install <project>/ecadlib
--nick ecadlib_<project>`), so other projects can place its parts. Its 3D models are re-pointed at
`${ECADLIB_DIR_<PROJECT>}`, and later fills and adds keep that. The project's own `${KIPRJMOD}` rows stay. The window
says to close KiCad and open it again: KiCad reads the tables at start, and a KiCad left open can write over them.

**The schematic editor, Tools > Generate Legacy Bill of Materials...** The setup page's *Add to KiCad* (or
`ecadlib kicad-menu add-to-schematic [--kicad 9.0] [--remove]`) adds two entries to each KiCad's `eeschema.json`
(other entries are kept): *ecadlib: check BOM* (which parts the project's `ecadlib` library has; the report opens in the
browser) and *ecadlib: fill library* (builds the missing parts into `<project>/ecadlib/` and lists it in the project's
tables, so Place > Add Symbol shows them). Pick one and press Generate; the dialog shows ecadlib's answer. Each entry runs
`ecadlib_bom.py` (written next to KiCad's settings, with `ecadlib_cmd.json`) with ecadlib's own Python, isolated
(`python -I`), and it starts `ecadlib kicad-menu check-bom|fill NETLIST.xml` without the `PYTHONHOME` / `PYTHONPATH` KiCad
sets for its own Python: on Linux KiCad puts the system's `dist-packages` there, whose older numpy stopped ecadlib from
starting. The PCB editor window starts ecadlib the same way. By hand: `ecadlib kicad-menu fill PROJECT.xml|.kicad_sch
[--kicad 7] [--offline]`. Checked in real KiCad 9.0 (both entries listed with their help text, and both run).

## The ecadlib button in the schematic editor (KiCad 9 and newer)

```
ecadlib kicad-menu add-to-schematic [--kicad 10.0] [--remove]     # or the setup page's "Add to KiCad"
```

KiCad 9 added a plugin system (the KiCad API) whose plugins get a button in the schematic editor's top toolbar, which
the PCB editor's older Python plugins never could. *Add to KiCad* (and `add-to-schematic`) writes ecadlib's into each
KiCad 9+ documents folder, `plugins/ecadlib/` (`Documents\KiCad\N.0` on Windows and macOS, `~/.local/share/kicad/N.0`
on Linux, the Flatpak's `~/.var/app/org.kicad.KiCad/data/kicad/N.0`, or `$KICAD_DOCUMENTS_HOME`), and turns on
Preferences > Plugins > *Enable KiCad API* in `kicad_common.json`, because KiCad shows plugin buttons only with it on.
Close KiCad (all its windows) first and start it again after: KiCad reads plugins when it starts, and writes
`kicad_common.json` when it closes.

* **What it does.** The button at the right end of the schematic editor's toolbar opens the same ecadlib window as the
  PCB editor's (Add part from MPN, Check project BOM, Fill the library, Open review queue, Use in every project) for
  the project KiCad has open (KiCad passes its folder as `KIPRJMOD`). *Add part* builds the part into the project's
  `ecadlib` library and puts its symbol on the clipboard in the form KiCad's own Copy uses: press Ctrl+V (Cmd+V on a
  Mac) in the schematic editor and click where it goes. It comes in linked to `ecadlib:<symbol>`, not yet annotated
  (`U?`), with its footprint, part number and maker, as Place > Add Symbol would place it. A part with several units
  pastes unit A; add the others with Place > Add Symbol. *Copy the symbol again* puts it back on the clipboard after
  something else was copied. Paste before closing the window on a Linux desktop without a clipboard manager: there
  the copy goes with the window. If the symbol could not be copied, the window says to place it from Place > Add
  Symbol. A folder with several `.kicad_pro` files is used only when
  one is named like the folder; otherwise the window says it cannot tell which project is open.
* **The files.** `plugin.json` (KiCad's `api.v1` schema), `ecadlib_kicad.py` (the starter, `ecadlib/assets/kicad_api_plugin.py`),
  `ecadlib_window.py` (a copy of the PCB editor plugin, `ecadlib/assets/kicad_action_plugin.py`, which runs without
  `pcbnew` when the starter sets `ECADLIB_KICAD_API_PLUGIN`), `ecadlib_cmd.json` (the ecadlib command, as for the PCB
  editor's plugin), two icons and an empty `requirements.txt`. On Windows and macOS KiCad runs the starter with its own
  Python in a virtual environment that sees KiCad's wxPython. On Linux KiCad instead runs `ecadlib_kicad.sh`, which starts
  the Python KiCad is set to use (Preferences > Plugins, else `/usr/bin/python3`): Debian and Ubuntu leave out the
  `python3-venv` / pip a virtual environment needs, and in a real KiCad 10.0.8 without them the button never appeared.
* **PCB editor.** Up to KiCad 10 the PCB editor keeps its older plugin's button (which also places footprints), so
  this button is only in the schematic editor there. KiCad 11 drops the older Python plugins (kicad-python's own notes
  say so); for KiCad 11 and newer this button goes into the PCB editor too, as the way into ecadlib there.
* **Limits.** The launcher on Linux uses the interpreter set when ecadlib was added: after changing Preferences >
  Plugins > Python interpreter, run `add-to-schematic` again. Each press of the button starts its own window (a
  process of its own), so let one job finish before starting another on the same project. The Flatpak KiCad is
  skipped: it starts plugins inside its sandbox, where the ecadlib command is not.
* **`--remove`** deletes ecadlib's files from `plugins/ecadlib/` (anything else there stays) and leaves *Enable KiCad
  API* on, as other plugins may need it.
* **Checked 2026-11-12** in real KiCad 9.0.9 and 10.0.8 (the `kicad/kicad` Docker images, Linux): after
  `add-to-schematic` the button is in the schematic editor's toolbar, opens the window for the open project, and *Check
  project BOM* and *Add part* run (the parts were held there: the cloud machine cannot reach the part sources).
  `plugin.json` passes the schema KiCad ships (`tests/test_kicad_api_plugin.py`, run by the CI job `kicad` on KiCad 9
  and 10). **Not checked:** Windows and macOS KiCad (the virtual environment route), the Flatpak, KiCad 11 (not released), and *Add
  part* building a part all the way in this window (the line it shows is tested on its own).
* **Checked 2026-11-22**, the paste: the text a finished *Add part* job leaves (`JOB/paste.txt`, from
  `kicad_menu.schematic_paste`) pasted with Ctrl+V in real KiCad 9.0.9 and 10.0.8 places `ecadlib:RES-0603-10k` with
  footprint `ecadlib:R_0603_1608Metric` and its MPN (KiCad 10 also numbered it R3), and in KiCad 9.0.9 the window
  itself, started as the button starts it, copied it and the schematic editor pasted it. Not checked: Windows and
  macOS clipboards.

## `parity.py`: KiCad and Altium always match

```
ecadlib parity out/librarian/plan.json                                   # plan's .kicad_mod vs .PcbLib / .SchLib
ecadlib parity out/librarian/plan.json --kicad out/kicad [--name mylib] [--altium D:/libs/ecadlib]   # the exports
ecadlib parity pair X.kicad_mod X.PcbLib | Lib.kicad_sym:Name X.SchLib    # one pair of files
ecadlib parity survey [--quick] [--kicad-footprints DIR]                 # every generator / standard / KiCad footprint
python3 -m tests.run_all test_parity
```

The plan check exits 0 only when parts were compared and they all match. It exits 1 when a part differs, when a file
the plan names is not there, or when nothing could be compared at all (the report then says "Nothing was compared").

Reads both libraries back from the files actually written (KiCad through `sexpr`, Altium through `altium_lib`'s reader
and, when installed, `pyaltiumlib` as a second reader) and compares, per part: pad count and numbers; each pad's
position, size, rotation, shape (round / rect / rounded rect with corner %, custom polygon outline), side (top / bottom
SMD, plated through-hole, NPTH), drill (width, slot length, slot direction), paste and mask (on / off, manual margins);
paste / mask windows without copper and the exposed pad's paste coverage; courtyard extent; 3D model presence; symbol
pin count, numbers, names (`~{RST}` = `R\S\T\`) and electrical types; pins without a pad in one tool but not the
other; MPN, Manufacturer, Value, Description and Datasheet (KiCad symbol properties vs the DbLib row with `--altium`,
else the plan parameters); with `--kicad` and `--altium`, the `.kicad_dbl` SQLite rows vs the DbLib rows (same parts,
same symbol / footprint, same fields). Conventions live in one place (`_a2k`, `canon_pad`): KiCad frame, mm, y down;
Altium 1 mil = 10000 units with y up; a pad is reduced to rotation in [0, 90). Tolerances (`parity.TOL`): 0.001 mm for
positions, sizes, drills and margins, 0.005 mm courtyard, 0.01 degrees, 1 % corner radius. Where a pad is more than a
plain one (a custom shape, a ring, a trapezoid, cut corners, copper round an unplated hole or on one side of a plated
one) or the footprint has copper besides its pads, the copper of both files is drawn and compared as a whole: copper
farther than 0.03 mm from any copper of the other file holds the part, wherever it is and whatever drew it. A piece of a
custom pad that reaches the pad's anchor neither itself nor through other pieces holds the part too: KiCad calls it one
pad, Altium gives such copper no net. A text, a curve, a filled zone, a pad with another shape on the back (KiCad 9 pad
stacks) or any other copper ecadlib does not write to Altium holds the part when it is built ("copper not written to the
.PcbLib").
Paste follows KiCad's rule: a pad's opening grows by its paste margin plus its paste ratio of the pad's own width and
height (the footprint's values where the pad has none), and a plated hole has paste when its pad is on a paste layer. An
Altium library written before 2026-12-21 has neither the paste on plated holes nor the ratio: that is a warning to build
the part again, not a hold.

* **Release check / librarian:** rule `parity` (plan mode) holds a part with one line per field, e.g.
  `parity: pad 1 size/rotation: KiCad (1.95, 0.65, 0) / Altium (1.95, 0.6, 0) (w, h mm, rotation deg)`; `--allow`
  overrides it like the other rules. `[release] parity = "hold"` (default) | `"warn"` | `"off"`.
* **Also run by** `ecadlib testpack` (`parity.md`, export mode with both databases) and `ecadlib demo`; Workspace
  `parity(bom, kicad=False)` and the MCP tool `parity`.
* **Found and fixed:** `kicad-export` wrote no 3D model for any footprint without a KiCad one (every generated or
  standard footprint), while its Altium footprint carried a STEP: the KiCad export now writes the `.PcbLib`'s embedded
  STEP (byte for byte) or its extruded body as a STEP to `<lib>.3dshapes/` and references it. Running it over KiCad's
  own footprint library found four converter bugs, each with a regression test in `tests/test_parity.py`: a
  through-hole pad's drill offset was dropped (now written to the Altium hole-offset field, the layout KiCad's own
  Altium importer reads), an SMD pad's shape offset was ignored, copper-less mask / paste apertures became a square on
  paste only (now their round or custom shape on every layer they have), and `kicad-export` did not fold a custom
  pad's regions that only touch the anchor (or the mask / paste of a stroked outline) back into the pad.
* **Numbers (2026-10-16):** survey: 68 package specs (27 classic + 41 footprint_adv) through both the approval and the
  librarian converter, 615 standard-table footprints, each also converted back by `kicad-export`: 751 compared, 0
  mismatched. KiCad's own library (kicad-footprints f8440fa, fetched from gitlab.com, not committed), all 15468
  footprints through the librarian and `kicad-export` (`ecadlib parity survey --kicad-footprints DIR`, 3D paths not
  compared): 15442 match (248 of them with approximations of curves, trapezoids and cut corners, which are written exactly
  since 2026-12-22), 26 still differ (open: custom pads whose
  primitives do not touch their anchor, several pads of one number with thermal vias, exposed-pad detection).
  Testpack (6 parts, export mode, 6 / 6 database rows) and demo (6 ready parts then; 4 since its family-table
  pinouts are held, and those 4 match): all match.
* **Not verified:** nothing was opened in Altium Designer. A KiCad model that cannot be downloaded offline is replaced
  by the `.PcbLib`'s 3D model (see Footprints above); only a footprint with neither leaves its model out (parity reports
  it as `file missing`).

## Real KiCad checks (`tests/test_kicad_real.py`)

```
python3 -m tests.test_kicad_real          # needs kicad-cli and KiCad's pcbnew Python module; skips cleanly without
```

Run 2026-10-15 with KiCad 7.0.11 (`kicad-cli`, `pcbnew` from `/usr/bin/python3`). The pcbnew work runs in
`tests/kicad_pcbnew_job.py` in a subprocess (KiCad's Python is often not the one running the tests).

* **Footprints:** all 68 package specs, density A and C of the 27 IPC parts and 30 random BGA / header / connector specs
  (152 files, 6389 pads) load in pcbnew with our pad numbers, centres, sizes and layers, one closed courtyard outline
  with our box, and the same graphics per layer; `kicad-cli fp upgrade` writes the same pads back and `fp export svg`
  plots them all. Done by hand once more over 174 files and 120 random specs: no difference.
* **DRC** (`pcbnew.WriteDRCReport`, one net per pad number) on a board of all 122 spec footprints: the only findings
  are the ones KiCad 7.0.11's own footprints of the same names show on the same board (0.2 mm thermal-via drills,
  the 1.00 mm header's 0.15 mm pad gap, USB-C's stacked pads, mounting pads with one number, REF** over the SOT-23
  pin-1 triangle). Density C put REF** on the silk outline; fixed.
* **Library tables:** the exported `fp-lib-table` (`version 7`, `${KIPRJMOD}`) resolves in a KiCad 7 project; DRC's
  library check finds every footprint and reports none as different from the library (a wrong library or name is
  reported, so the check is live). `sym-lib-table` has the same syntax; KiCad 7 has no CLI that loads it.
* **Symbols:** see [KiCad export](#kicad_exportpy-the-same-library-as-kicad-files); EasyEDA symbols too (a slanted EasyEDA pin made KiCad reject the whole library: pins
  are now drawn at 0/90/180/270 with a note).
* **kicad_import** reads pads (number, centre, size, rotation, drill, slot direction, plating) exactly as pcbnew does:
  6304 pads of ours in the test, and by hand 71,605 pads of 2291 KiCad 7.0.11 library footprints (18 libraries) and
  2548 KiCad 7 symbols without an error after two fixes (text `(at x y unlocked)`, zero-length arcs).
* **PcbLib back to KiCad:** `kicad_export.footprint_from_pcblib` output for all 68 specs loads (on KiCad 7 after
  rewriting its KiCad 8 header and Reference/Value properties) with the same copper pads, holes and pad outlines.
* **STEP:** `step_gen` models of 10 families, put on a board, go through KiCad's OpenCascade reader
  (`kicad-cli pcb export step`) with no read error and every solid in the output; by hand all 68 specs (3151 solids).
* **KiCad 8, 9 and 10:** the CI job `kicad` runs these tests on Ubuntu's KiCad 7 and on KiCad 8, 9 and 10 from the
  KiCad PPA (since #220). By hand on 2026-10-31 in KiCad 9.0.9 and 10.0.8: export, `--install`, a new project's DRC
  through the global tables and the STEP export all work.
* **Not checked:** STEP geometry inside KiCad beyond loading.
