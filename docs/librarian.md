# The librarian: BOM to released library

The librarian run, held parts, sign-off, library rules, safe updates and keeping the library current.

On this page:

* [`librarian.py` and `release_check.py`: one command from BOM to library](#librarianpy-and-release_checkpy-one-command-from-bom-to-library)
* [`approvals.py` and `dedupe.py`: sign-off and duplicates](#approvalspy-and-dedupepy-sign-off-and-duplicates)
* [`rules.py` and `ecadlib init`: one file for your library conventions](#rulespy-and-ecadlib-init-one-file-for-your-library-conventions)
* [Same part, same answer: cross-checks and repeatable reads (`crosscheck.py`, `llm/sampling.py`)](#same-part-same-answer-cross-checks-and-repeatable-reads-crosscheckpy-llmsamplingpy)
* [Updates never break a library: `migrate.py`, `library.lock.json` and `ecadlib rebuild`](#updates-never-break-a-library-migratepy-librarylockjson-and-ecadlib-rebuild)
* [`lifecycle.py`: lifecycle watcher (keep the library current)](#lifecyclepy-lifecycle-watcher-keep-the-library-current)
* [`upstream.py`: upstream change alerts](#upstreampy-upstream-change-alerts)
* [`upkeep.py`: weekly upkeep (one report)](#upkeeppy-weekly-upkeep-one-report)

## `librarian.py` and `release_check.py`: one command from BOM to library

```
python3 -m ecadlib.librarian examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints -o out/librarian \
        [--sources kicad,standard,datasheet,easyeda] [--allow PART] [--refresh [PART ...]] [--refresh-index] [--offline]
python3 -m ecadlib.release_check out/librarian/plan.json [--allow PART --reason "why"] [--unallow PART]
python3 -m tests.test_librarian; python3 -m tests.test_release_check
```

Triages the BOM, converts parts already in your `--lib` libraries, and for anything still missing tries in order:
* **kicad**: the official KiCad libraries. A name index is built once from the GitLab tree API and cached. Symbols match the MPN by exact name, KiCad `x` wildcards, or the MPN minus an ordering suffix; the footprint comes from the symbol's Footprint property, the BOM footprint, or a footprint named after the MPN. R/C/L/LED use `Device:*` plus the footprint by package. KiCad's Diode library draws whole series on one SMA, SMB or SMC land (SS34, SS210, SS310), while makers sell those numbers in all three cases: such a land is held unless the part search's listing of this part names it, also when the BOM names it too. A series name in the part number that names the land (SMAJ58A on SMA) is enough. A symbol can also contradict itself: 103 of them name one footprint and describe another package in their own words (Si8663BD-B-IS: the narrow SOIC-16 and "SOIC-16W"). Such a chip is held unless the list, the part search, the part number or the maker's datasheet says which of the two it is; a word that fits both (`TQFP-100`, `MSOP`) settles nothing, a line that names both settles nothing, nor does KiCad's own footprint name in the list, which a KiCad export copies from that symbol. When a search lists such a number under several makers, the maker is left empty.
* **standard**: `ecadlib.stdparts` ([standard parts](footprints-and-symbols.md#stdpartspy-standard-parts-without-claude)), offline: chip passives and standard packages built from checked dimensions, plus symbols for R/C/L/LED/diodes and listed transistor/LDO families. Never placed ahead of kicad; fills only a missing half.
* **datasheet**: `ecadlib.datasheet`, when the part's datasheet is known (a link, or a PDF in your `[datasheet] folder`) and something can read it: a key for the model you picked, a model on your own computer, or your own assistant (`--read-with-assistant`). A model is never asked with `--offline`: that is network and it may bill, so the part is held with "--offline: datasheet not read". `--datasheet-batch` reads every part that reaches this step as one Message Batch ([datasheet reader](bom-and-datasheets.md#datasheetpy-datasheet-reader-step-1-of-the-design)).
* **easyeda**: asked last, whatever `[sources] order` or `--sources` says (Oliver 2026-12-07): every EasyEDA conversion is held until a person has compared it, so it builds only what the sources above could not. At its own place in the order it still gives its facts (its datasheet link, maker, LCSC number, package), so the datasheet read finds LCSC's datasheet link as before. In the live benchmark of 2026-12-07 (`--sources easyeda,standard,datasheet`), EasyEDA answering first kept 10 parts held that the standard table or the datasheet read could have built. By LCSC number, through a native converter (`easyeda_convert.py`). The converted footprint is checked first (`easyeda_check.py`): when the package is a standard one (EasyEDA's own package name or the line's, read by `stdparts`), EasyEDA's pads must be the standard land's pads numbered and placed alike, or neither the footprint nor EasyEDA's symbol is used; pads placed alike but sized otherwise (same pitch and spread) get the standard land instead, with EasyEDA's symbol (a chip R/C/L: the standard source's shared symbol; a diode, LED or polarized capacitor keeps EasyEDA's own land, since which end its symbol calls pin 1 is not known). When only EasyEDA's own label names the package (nothing on the BOM line, no part search listing, no maker's code in the part number), that standard land waits for a person too. When another source already built the land, EasyEDA's symbol is used only if EasyEDA's own footprint is that land numbered alike, with the same pitch and spread of pads (BUK7M10-40EX: EasyEDA's SOT-1210 beside the standard LFPAK33). A package with no standard land must have no pad numbers past the pin count its name gives (SOIC-8, TO-252-5, 8-PowerTDFN). EasyEDA's package and the line's naming two different standard lands: not used. (Live benchmark 2026-12-07: all 10 parts built wrong came from EasyEDA footprints.)

Outputs in `out/librarian/`: `models/`, a `plan.json` for `altium365 push` recording each part's source, `review.md/.csv` (what came from where and what needs a person), and the release-check report. Re-running skips finished parts unless `--refresh` is given (a symbol you picked by hand is then drawn anew from its library, with its pin map; a footprint you picked stays as it is: pick it again to have it made anew); a skipped part is not built again, but the checks that compare its BOM line (description, value, manufacturer, package) with what was built are asked again, so an edited line that now contradicts the part holds it. That includes a land you picked by hand, whichever library it is from. Such a hold lasts only as long as the line contradicts the part: put the line right and the next run takes it out again (a hold the part got when it was built stays until it is built again with `--refresh`).

The release check runs at the end and works on any plan. A part is **held** (and `altium365 push` skips it) unless: every pin has a pad and every pad a pin (mechanical and mounting pads excepted); no pin of the Altium symbol is hidden without a net to join it (pins called NC, or not connected in KiCad's symbol, excepted); a footprint link in the symbol names the part's footprint; the footprint passes `footprint_check` (KiCad-library parts: pad overlap, courtyard and pin 1); the MPN and the Description are filled in; the files exist and read back; and nothing from a source that needs a second look is unreviewed (datasheet-reader output, an EasyEDA conversion, a pinout from a family table, a KiCad symbol or footprint picked by a near name) unless something else agrees with it ([below](#parts-released-with-no-persons-look)). A missing or implausible 3D height, an empty Manufacturer, a missing datasheet link, and a generic resistor or capacitor or a [connector on the footprint its line names](bom-and-datasheets.md) with no MPN are notes by default: `height`, `manufacturer`, `datasheet` or `mpn` = `"hold"` under `[release]` holds the part for it. A person releases a held part with `--allow` / Release anyway; picking another symbol or footprint for that half (`ecadlib resolve`, the web UI's Pick) also drops the note once the pick is applied, for an EasyEDA conversion once neither half comes from EasyEDA (a datasheet read that is held always needs `--allow`). `--allow PART` overrides the failures present at that moment and is recorded in the plan; missing or unreadable files cannot be overridden. Every publisher that reads a plan (`altium365 push`, `dblib-sync` / `altium-pkg`, `kicad-export`, `kicad-dblib`, `export-parts` and exporter plugins) runs the check again on the files as they are and holds a part that fails it, whatever `status` the plan says; `kicad-export` (and `kicad-dblib --export`, for the part's database row) keeps the version it exported before of a released part it now holds, unless the library file was edited by hand since.

Live run on the sample BOM (2026-10-14): 11 of 14 ready, 3 held. TYPE-C-31-M-12 has no symbol and KiCad's footprint has intentionally overlapping same-net pads. FTSH-105 has no footprint, LCSC number or datasheet. X322512MSB4SI has no crystal symbol chosen automatically. That run had no EasyEDA (blocked from the sandbox) and no datasheet step (no API key). Both have run live since: see the [benchmark](benchmark.md).

### Fixing held parts: `resolve.py`

```
python3 -m ecadlib.resolve out/librarian/plan.json list                               # held parts and why
python3 -m ecadlib.resolve out/librarian/plan.json --part X322512MSB4SI show          # both halves, pins vs pads
python3 -m ecadlib.resolve out/librarian/plan.json --part X322512MSB4SI list          # ranked candidates
python3 -m ecadlib.resolve out/librarian/plan.json --part X322512MSB4SI choose symbol kicad:Device:Crystal_GND24
python3 -m ecadlib.resolve out/librarian/plan.json --part P choose symbol kicad:Lib:Name --map S1=SH   # pin -> pad
python3 -m tests.test_resolve
```

You don't need to edit `plan.json` by hand. `list --part` ranks candidates for the missing half (or for both halves):
* official KiCad names (`kicad:Lib:Name`, from the librarian's cached index)
* your `--lib` libraries (`local:Lib:Name`)
* ecadlib's package specs (`spec:Name`, built by `footprint_gen`)
* any `alternatives` recorded on the item

Picking a symbol changes what is drawn, not which package the part has: the footprint stays the one that was built. You are asked about it when the library draws the symbol you picked for another footprint, and when the footprint came with a near match that you have just replaced and nothing else says which package the part has. Pick the footprint too and both questions are settled. A part that 0.4.1 or an older version released is asked the same on the next run, without `--refresh`.

A name is listed only with evidence, and the list says which: the part number or its maker's series is in the name, it is the package the BOM line names (a footprint), or, for a generic part, the line says every word of the name (`D_TVS`, `TestPoint`, a `Conn_` symbol for the pad count). A library of another class of part is never offered (no LED or fuse holder for a TVS diode). Pitch, pin grid, body size and other shared words only rank the list. With no evidence there is no candidate; the answer is then to give the full part number or the datasheet in the BOM and fill the library again. The best names are opened, and their pins or pads are compared with the item's other half using the release-check rule. A full match ranks first and is marked "same pin count": that is true of many wrong parts too, so look at the part before you choose. A near miss gets a suggested `--map`.

`choose` converts the part into `models/` the same way the librarian does. A footprint file another part uses is shared only when the pads are the same; otherwise the chosen footprint gets its own name (`LED_0603_1608Metric_LED_0805_2012Metric`), so the other part keeps its released pads. The part's symbol then links that name (its `.SchLib` is relinked in place, whatever source drew it); parts sharing that symbol file are re-checked with it. A KiCad symbol `choose` writes carries the KiCad libraries' CC-BY-SA credit, as the librarian's do. It then updates the item, recording "chosen by user" in `librarian.tried`, and `librarian_state.json`, so a librarian re-run keeps the choice. Finally it re-runs the release check on that item (and on the parts sharing a file it rewrote). The Python API (`held`, `show`, `candidates`, `choose`) returns plain dicts and lists.

Live run on a copy of the 14-part plan (2026-10-14):
* TYPE-C-31-M-12: top candidate `Connector:USB_C_Receptacle_USB2.0_16P` (same pins), now **ready**. With a symbol present, the stacked A1/B12 pads are warnings.
* X322512MSB4SI: the four 4-pin `Crystal_GND23/24` symbols match. `Crystal_GND24` was chosen, and it is now **ready**. Which pins are ground still has to be checked against the datasheet.
* FTSH-105-01-L-DV-K: the top candidates are the `PinHeader_2x05_P1.27mm` footprints (10 pads, match). With `_Vertical_SMD` chosen, the only hold left is the missing datasheet link.

## `approvals.py` and `dedupe.py`: sign-off and duplicates

```
ecadlib approve out/librarian/plan.json status
ecadlib approve out/librarian/plan.json approve --part CH340C [--role librarian] [-m "pinout checked"] [--user "Ann <ann@x.com>"]
ecadlib approve out/librarian/plan.json reject  --part AO3401A -m "pin 3 is the drain"
ecadlib dedupe  out/librarian/plan.json [--lib out/altium_models --lib out/altium/ecadlib.DbLib ...] [--merge] [--bom BOM.csv]
python3 -m tests.test_approvals; python3 -m tests.test_dedupe
```

**Approvals.** Put an `approvals.json` (or `.toml`) next to the plan, for example `{"required": 2, "roles": ["librarian"], "users": {"ann@x.com": ["librarian", "hardware"]}}`. Other keys are `no_self_approval` (default true: whoever gave the `--allow` override cannot approve that part), `applies_to` (`all` or `allowed`), `parts` (glob patterns) and `reject_blocks`. An `approvals.json` in the workspace folder covers every BOM of the workspace that has none next to its own plan. When a BOM your assistant uploaded has no policy but another BOM of the workspace has one, its parts wait and say so (the same BOM uploaded under a new name would otherwise need no sign-off): copy the file next to this plan or move it to the workspace folder, or put `{"required": 0}` next to this plan when it needs no sign-off. With a policy, the release check marks parts that pass but are not yet signed off as `awaiting_approval`, and `altium365 push` releases only parts that are ready **and** approved. Without a policy approvals are recorded but not required; a current reject still holds the part (`awaiting_approval`: not pushed or exported) until the same person approves it again. The reject also holds that part (same part number and maker) when its line leaves the BOM and comes back, and in every other BOM of the workspace; the hold names the BOM whose library it was recorded in. Approvals and releases count only for the plan they were given in. Each decision is stored in the part's `approvals` list with who, when, role, comment and a hash of the part's `.SchLib`/`.PcbLib` bytes and key fields. If any of those change later, the approval goes stale and push holds the part again. Identity comes from `--user`, then `$ECADLIB_USER`, then `git config user.name/email`. Every decision, including refused ones, is appended to `approvals_audit.jsonl` next to the plan. `release-check --allow P --user U --reason "why"` records who gave the override and why, in the plan and in the library's ledger (`library.ledger.jsonl`); an `allow` block in plan.json counts only with that ledger line. The librarian keeps approvals across re-runs.

**Duplicates.** `dedupe` compares the plan with existing libraries: `.SchLib`, `.PcbLib`, `.kicad_mod`, a `.DbLib` with its SQLite or Excel file, and the Altium 365 component list from a `check-a365 --state` file (it reads `a365_state.json` next to the plan automatically). It finds three kinds of match:
* the same MPN once packaging suffixes are stripped (`/TR`, `-REEL7`, `-RL7`, `T&R`, `#TRPBF`, `#TRMPBF`, `(LF)(SN)`, `,115`). A suffix with no separator, like TI's `RGTR`/`RGTT`, is kept unless you add a pattern to `dedupe.json`;
* the same footprint geometry under another name (pads and courtyard, with `.PcbLib` and `.kicad_mod` compared directly);
* the same symbol pinout, for symbols with 3 or more pins.

It also reports footprints and symbols that share a name but differ. Each group gets a recommended keeper; `--keep` overrides it. `--merge` first saves the plan as `plan.json.pre-dedupe` (kept from the first merge; later merges save `plan.json.pre-dedupe-<UTC time>`), then rewrites plan references to the keeper. A duplicate part gets `duplicate_of`, and push skips it. Footprint and symbol references are pointed at the keeper's file. A merge on ecadlib's page or over MCP leaves a held part's files alone, so it never lifts a hold. It also writes `dedupe_map.csv` (and, with `--bom`, a remapped BOM copy). Library files, DbLib rows and workspace components are only reported, never changed or deleted.

Live run on a copy of `out/librarian/plan.json` (2026-10-14), with `--lib out/altium_models out/altium_models_kicad out/footprints out/altium/ecadlib_sqlite.DbLib`:
* No MPN duplicates.
* One geometry duplicate: `R_0402_1005Metric` = `C_0402_1005Metric` in `out/footprints`.
* 13 name conflicts, where `out/altium_models` and `out/footprints` hold different versions of the same footprint name (e.g. SOIC-8 pads 1.95×0.60 vs 1.965×0.58 mm), plus three symbols that differ from older conversions.

All 13 of the librarian's `.PcbLib` files hash the same as their source `.kicad_mod`.

## `rules.py` and `ecadlib init`: one file for your library conventions

`ecadlib.toml` holds your naming conventions, required parameters, folder map, layer mapping, footprint density, source order, BOM column names and approval policy. Every tool reads it: the librarian, `altium_export`, `altium365`, `altium_dblib_sync`, `kicad_import`, `altium_lib pcblib`, `footprint_gen gen`, `release_check`, `upstream check-a365`, `kicad_export`, the web UI and the MCP server. Each CLI takes `--rules PATH`. Without it, the tool looks for `ecadlib.toml` in the input's folder and its parents, then in the current folder and its parents (a Workspace uses its own `ecadlib.toml`). Without any file, the outputs are byte-for-byte what they were before (a test checks this).

**Making the file (minimal setup).** `ecadlib init --from DIR [--from DIR ...] [--a365 parts.json] [--yes]` scans:

* `.SchLib`/`.PcbLib`: component and footprint naming patterns, parameter names and how often each is used, which mechanical layers carry the courtyard, assembly and 3D body, and the density (from IPC name suffixes, or from chip pad toe-to-toe compared with IPC-7351 A/B/C);
* `.DbLib` and its data (`.xlsx`/`.csv`/`.sqlite`; for `.mdb` only the field map is read);
* an Altium 365 part list (an `altium365` state file, or JSON in the shape `{name, folder, parameters, symbol, footprint}`): folders and parameters;
* KiCad `.kicad_sym`/`.pretty`, and BOM/parts spreadsheets (column names).

Names are pattern-mined per category (`RES_{package}_{value}_{tolerance}`, `R{package}_{value}`, `{mpn}` ...) with value style (`4K7`, `4.7k`, `4.7kΩ`) detected. The written file says, for every setting, where it came from and how confident the guess is. Confidence counts how much of the library shows the convention, not only how much of the evidence agrees: a setting backed by fewer than 3 parts, footprints or symbols, or a footprint layer seen in fewer than half of the footprints (one `.Designator` in 48 footprints), is low. Low settings are not written; they are listed as comments at the top of the file, and ecadlib's default stays. The courtyard is never learned onto a layer that holds the library's 3D bodies, and a `.Designator` on a mechanical layer is not proposed when the library has silkscreen on the overlay. `init` asks a question only where the evidence is split (the best pattern under 60% with a runner-up at 20% or more); `--yes` takes the best guess. If `ecadlib.toml` already exists, `init` shows a diff, writes the proposal to `ecadlib.toml.proposed` and changes nothing unless you confirm or pass `--force` (the old file is kept as `.bak`).

The UI has a **Library rules** card (type the folders to scan, review the proposals with their evidence, edit the TOML, save; replacing an existing file asks first and shows the diff). The MCP server has `propose_rules` and `save_rules`.

`ecadlib rules check [PATH]` validates a file (errors name the bad key and suggest the nearest valid one) and prints the effective rules; `ecadlib rules show` prints the built-in defaults.

Plans keep ecadlib's own parameter names internally; your house names (`[parameters.names]`) are applied at the outputs: the Altium 365 push, DbLib export and sync, KiCad export, and the A365 drift check. When you adopt house names in a library already synced or pushed, the next dblib-sync blanks the value under ecadlib's old name (the empty column and its DbLib field map stay) and the next push drops the old-named workspace parameter, so each field has one value.

**Accuracy and limits.** On synthetic libraries in four house styles (classic Altium SchLib/PcbLib, glued names in a DbLib, MPN-named Altium 365 list, KiCad), inference gets 34 of 34 settings right, and parts planned with the inferred file come out named like the existing ones. Not checked: no real customer library has been scanned and nothing written was opened in Altium; IPC-7351 names from the generator are approximate; name case (upper/lower) is not inferred; `.mdb` DbLib data is not read. Because the current folder's `ecadlib.toml` is used when the input folder has none, a stray file there will change output; pass `--rules` to be explicit.

## Same part, same answer: cross-checks and repeatable reads (`crosscheck.py`, `llm/sampling.py`)

A footprint read from a datasheet (any provider or model) is not accepted on one reading alone. Before the
footprint is written, `ecadlib.crosscheck` compares the critical numbers with an independent second source.
These numbers are package type, pin count, pitch, body length/width, lead span, exposed-pad size and the pin table.

| Source | When | Cost |
|---|---|---|
| Standard table (`stdparts` / `package_specs`) | the BOM package or the read's package name resolves to a standard table and at least 2 fields can be compared | free, offline |
| Second read | otherwise. It is a separate request with a different prompt that asks only for the critical numbers, with the same picked pages **in reverse order**, optionally on another model (`cross_check_model`) | one small request (`max_tokens` 8000), cached, logged in `cost.jsonl` (`verdict: "cross-check"`, `purpose: "cross_check"`), counted against `max_cost_usd` |

```toml
[datasheet]
cross_check = "auto"        # "auto" (default) | "always" | "off"
cross_check_model = ""      # "" = the model that made the first read
```

- `auto` (the default) always runs the free table check. It pays for a second read only when no table covers
  the package and the datasheet supplies the footprint (a part whose footprint came from KiCad/EasyEDA only has its
  symbol read). We chose this default because a wrong footprint costs a board spin, while the extra read costs a few
  cents and runs once per PDF/part/model because it is cached.
- `always` adds a second read even when the table agrees. `off` gives the behaviour before this change.
- Comparison is done in code. The tolerance is `max(abs, rel x value)`: pitch 0.01 mm; body and lead span 0.10 mm
  or 3 %; EP 0.10 mm or 5 %. Against a table, a value also agrees when the table nominal lies inside the read's
  printed min..max. Pins are compared by count, numbers and normalised names.
- **Agree**: the footprint is confirmed and marked `cross_check: agreed`, and the report says which fields were checked.
  The part is released once its symbol is confirmed too ([the rule](#parts-released-with-no-persons-look)).
  **Disagree**: the part is **held** and nothing is written. Both values go to the review (`review.md` section "Cross-checks
  of datasheet reads" and the datasheet report). Neither value is picked or averaged.
  **Unchecked** (the second read refused, was over budget, or had nothing comparable): the part is built, with a review item, and
  waits for a person.
- With `batch = true`, the first reads go in the batch and the second reads are sent synchronously afterwards.
- The single-read CLI (`ecadlib datasheet PDF --part`) is not cross-checked; the librarian and the eval are.
- **A second model for held parts** (`second_model`, off by default). A part held only because nothing independent
  confirmed its read is read again, whole, by another model from the same pages (`two_reads.py`). It counts as agreed
  only when both build the same pads, holes and outline and the same pins with the same active-low marks, and neither
  says in its notes that it chose something the page does not print (pin numbers, which end is positive). The
  footprint's numbers must also stand in the PDF's text: every pad, hole and spacing on one page that shows a pad layout,
  or, where ecadlib works the pads out from the package, its dimensions on one page. So a part whose numbers are only in
  a picture stays held. A pin's name may say nothing the other read does not. Two reads by
  the same model never count, and the second model is not asked where the PDF's own text or its pinout drawing names the
  pins otherwise. `second_release = "show"` (the default) only says so next to the part; `"release"` lets
  the part go out. A PDF that may not be the part's own always waits for a person. It is one more full read for each held
  part, within `max_cost_usd`; it is not available when your assistant does the reading. On 22 December 2026, 46 of 187
  parts read by two Claude models passed this check. Checked against the datasheet pages (by a third Claude read) or
  KiCad's part and the maker's land, none had a wrong pin or a pad in a wrong place. That is too few parts to promise
  that none ever will: two models can still misread the same number or both leave
  out the same mounting pad. Leave `second_release` at `"show"` for parts nobody will look at.

```toml
[datasheet]
second_model = "claude-opus-5-5"     # "" (default) = no second model; another model than the first read's (the same one is said at the start of a run)
second_release = "show"              # "show" (default) | "release"
```

- Workspace `cross_checks(bom)` and MCP tool `cross_checks` list agreed / disagreed / unchecked parts of a librarian plan.

**Pads against the maker's drawing.** Two reads can make the same mistake, and a KiCad footprint picked by its name
(or one from the built-in table of standard packages) was never compared with the datasheet. So before a part is
released, one more look (`ecadlib.drawing_read`) gets pictures of the pages that draw the land and the package, the part number and the package name, and nothing about the pads that were
built. It copies each printed dimension with what it measures. `ecadlib.drawing_check` then compares them in code.

| The drawing says | Pads built from a read | KiCad or standard footprint picked by name |
|---|---|---|
| the pads are the maker's printed copper | released | released |
| every lead lies on its pad, no land printed | released | released |
| every lead lies on its pad, the printed land differs or could not all be read | **held** | released |
| a lead misses its pad, or another number of pads | **held** | **held** |
| the printed land differs, leads could not be compared | **held** | **held** when more than 0.3 mm away, or when the distance is not known; else released with a warning |
| nothing to compare (no key, no PDF, no drawing) | **held** | released with a warning |

A hole inside the maker's printed tolerance is the maker's. A library footprint with a smaller hole is held, unless the drawing says
that the leads are square or round and the thickest one goes in, a square one over its corners; then it is released, and the warning
gives both holes.

```toml
[datasheet]
pad_drawing_check = "auto"  # "auto" (default) | "reads": library footprints (KiCad's, standard packages) only when you ask | "off"
```

- It is one more request for each part it applies to, with up to 5 page pictures. It is cached, and it counts against `max_cost_usd`. A part
  that something else already holds is not asked about. Library footprints come last, after every part has been read, and
  use what the cap has left: past it they are released with the warning. A saved look counts without a key too.
- With a key set, a part whose footprint comes from KiCad's library or the standard packages therefore costs a look as well. The page, Altium, KiCad
  and `ecadlib datasheet estimate` name these looks and their price, and buy them only after your yes; until then the part is
  released with the warning. `ecadlib librarian` prints the price before the first look.
- On the ecadlib page these looks have a box of their own beside the reads, and the price follows it, so you can buy only the
  reads. With `pad_drawing_check = "reads"` the box starts empty and the command line leaves these looks out; pads built from
  a read are still compared.
- Pads built from a read need a drawing that is surely this part's. The part is held when a page draws two packages, when
  the drawing does not say whose it is, when the maker's package drawing contradicts the maker's land, or when a printed
  number of the land was too hard to read. It is also held when pads with length and width swapped would fit as well.
- When the AI service gives no answer (busy, no credit, a refused key) or the cost cap is used up, that says nothing of
  the part. KiCad's footprint stays as it was, with the warning; pads built from a read stay held. The next run, and the
  next price shown, offer the look again.
- The look also says whether every pad in the maker's land is a plain rectangle or circle. If not, or if it cannot tell, the
  land is not taken as proof for the pads built here. The same goes for a built pad that is not plain itself, and for a
  printed radius too large for a rounded corner. A shape the look mistakes for a plain one is not noticed.
  A KiCad footprint picked by name is still released when every lead lies on its pad, whatever the shape of the maker's land.
- It does not cover chip sizes such as 0402 or 0603 (resistors, capacitors, LEDs, fuses), or leads that go through the board.
- The look also says in how many pieces of copper the thermal pad is drawn. A footprint whose thermal pad is in another number
  of pieces is held, KiCad's too: nine squares with bare board between them are not one solid pad. When the look cannot
  tell, pads built from a read wait. The size of the single squares is not compared.
- A KiCad footprint that is released because every lead lies on its pad, though the maker prints another land, says by how
  many millimetres its pads differ (`land_check` in `librarian_state.json`, and the part's sources tried).
- The look also copies the pad numbers the drawings print. Pads built from a read are held when a printed number sits on
  another pad. When the read listed its pads one by one, the part is also held if the drawing prints too few numbers to
  check them all ("1" and "4" with two pads between them say what the two are). For a KiCad footprint picked by name the
  printed numbers are not used.

**Repeatable runs.** `[ai] temperature = "auto"` (default) sends `temperature 0` (plus a fixed `seed` on
OpenAI-compatible endpoints) only to models known to accept it. Recent Claude models (Opus 5.x / 4.7+, Sonnet 5.x)
and reasoning models (gpt-5 and later, o-series, `*reasoner*`) get no sampling parameters, so **a default Claude request is
byte-identical to before** (the golden hashes in `tests/test_llm.py` are unchanged). A provider profile can set `sampling =
true|false`. A number forces that temperature, and `"off"` never sends one. Sampling is not part of the cache key,
so answers already paid for are kept. Cached answers, sorted output and content-derived GUIDs make repeat runs give the same files.

**Eval.** Each row records `cross_check` and a `files` fingerprint: the bytes for KiCad, and the read-back
records for Altium, so the `.PcbLib` header date/time does not count. The summary counts agreed/disagreed parts.
`ecadlib eval run ... --repeat 2` re-runs the set from the recorded answers and reports **Consistency**: the share
of cases with identical files and cross-check results. `ecadlib eval consistency A B` compares two result files
(exit 2 on any difference).

The tests use fake and recorded answers (`tests/test_crosscheck.py`). What the second read did in live runs is in the
[benchmark](benchmark.md).

## Datasheets you downloaded, and standard lands from a read (`[datasheet] folder`, `standard_land`)

Some makers' sites refuse downloads from scripts (analog.com and Nexperia did in the benchmark of 2026-10-18), and
some parts have no link at all. Download those PDFs by hand into one folder and point ecadlib at it:

```toml
[datasheet]
folder = "~/datasheets"     # <MPN>.pdf, read before any link; "" = links only
standard_land = "auto"      # "auto" (default) | "off" | "always"
```

- The file is matched by MPN, ignoring case and punctuation: `<MPN>.pdf` first, then the MPN alone after a separator
  (`数据手册-TP4056.pdf`), else the MPN followed by a separator (`LTM4671IY-PBF_datasheet.pdf`, `TP4056中文资料.pdf`;
  `WS2812B-2020.pdf` never beats `数据手册-WS2812B.pdf` for `WS2812B`). Names compare as part numbers do elsewhere in
  ecadlib: `µ` is `U`, accented and full-width letters are plain, and every other letter counts (`К561ТМ2.pdf` is never
  `К561ЛН2`'s, `HX-2.54-4P直针` never takes `HX-2.54-4P弯针.pdf`). Before or after a part number in letters and digits, a
  Chinese, Japanese or Korean word or a symbol is a separator (`数据手册-TP4056.pdf`); a symbol inside it (`°`, `×`, `±`) is
  not. That file is read before any link, and a BOM line with no link at all is read from it too. Any other match is
  used only with a hold that names the file (the part is not released until a person confirms the PDF is this part's),
  and only after the part's own links: the longest name the MPN starts with, with only words after it (`LTM4671.pdf` or
  `LTM4671 中文资料.pdf` for `LTM4671IY#PBF`, at least 4 characters and half the MPN; never another variant's such as
  `HX-2.54-4P弯针.pdf` or `PH2.0-2×4P.pdf`, and no name with a word at all where the part number has a word or symbol of
  its own: `HX-2.54 弯针.pdf` is no family file of `HX-2.54-4P直针`'s) is a family datasheet, read when no link gave a PDF
  (before ecadlib opens a refused link in your browser), and a name that goes on with more letters or digits
  (`BAT54S.pdf` for `BAT54`, `LM317HV.pdf` for `LM317`) is another part number, read only when no link gave a PDF here
  and your browser got none either (before a refused link is left to the API to fetch). A part whose own link works
  never reads either.
- When a maker's site refuses the download, the review says to save the PDF in this folder as `<MPN>.pdf` and run
  again. A character no file name can hold (`/ \ : * ? " < > |`) is written as `-` (`LM1117MPX-3.3-NOPB.pdf` for
  `LM1117MPX-3.3/NOPB`), and that file is then read as the part's own. With no `folder` set, it says how to set one. A
  file already there under that name that is not a PDF (a web page saved as `.pdf`) is named first: replace it.
  `ecadlib datasheet batch PLAN` run again says this as the folder is now: once an answer comes back (even one held
  by the cross-check), or the link no longer gives a PDF at all, the advice goes; while the site still refuses the
  link and no answer came back (the API busy, over the cost cap, a batch not back yet or expired), it stays.
- A `folder` that does not exist, is not a folder or cannot be read (no access) is named, by its name only, in the
  refused link's review line, in what was tried for a line with no link and in the part's error; the links are tried
  as ever, and `ecadlib doctor` warns about it.
- The part keeps its public datasheet link in the library; the read's provenance records only the file's name, never
  a path on your machine.
- `ecadlib eval run --datasheets DIR` does the same for a benchmark run. The report counts the parts read from the
  folder and gives the pass rate without them, so the number for maker links stays its own.

**Standard land from a read.** A read that left one number blank (a missing terminal length, tab length or annular ring) used to
be held with no footprint. Now, `stdparts.identify` checks whether the read's pin count, pitch, body and exposed pad fit
exactly one package in the checked standard table, within the family the drawing is titled with. Every other table
entry the read could be, and every KiCad generic package that is not in the table, counts as a rival; a rival with
other pads makes it ambiguous, and then nothing changes. The chosen entry must also agree with the whole read, lead span included.

- `auto` (the default since the held-out test of 2026-11-13): the table's land is used when the read left a number blank
  or the datasheet prints no land of its own. A maker's recommended land, when printed, is kept.
- `off`: the read's pads.
- `always`: the table's land whenever the read identifies one.
- The symbol and the 3D height (`height_max`, when read) still come from the read. The review says which package was identified and asks a person to check
  the package code on the drawing.
- Fed every table entry as if a datasheet printed exactly its numbers, `identify` names 294 of 618 (itself or an
  entry with the same pads) and never one with other pads (`tests/test_datasheet_folder.py`). The other entries are
  ambiguous or a package type the table does not cover (chips, SOT, connectors). Its own effect on the live benchmark has not
  been measured apart.

## A web search for a datasheet nobody linked (`[datasheet] web_search`)

Maker links die: documents get new numbers, sites move their files, a link lands on a product page instead of the PDF.
When none of a part's links, part sources or folder files gives its PDF (or the BOM line has no link at all), ecadlib
asks Claude's web search tool for the maker's current PDF. This is on by default since 2026-11-14, because a part
with no datasheet cannot be built at all and nothing else finds a copy that lives at another address. Every free way
runs first (each link by every download way, your datasheet folder, the Internet Archive's copy), so only a part that
would otherwise have no datasheet is searched for.

**It is billed to your own API key: about $0.03 a part** (Haiku 5.5, measured 2026-10-22: $1.04 for 41 parts). It
counts toward `max_cost_usd`, each search is a line in `cost.jsonl`, and the part's review says its datasheet was
found by a search. To turn it off, set `web_search = false`; for one run, set `ECADLIB_NO_WEB_SEARCH=1`.

```toml
[datasheet]
web_search = true          # on by default; false = never search (a part with no datasheet is then held)
web_search_model = ""      # "" = claude-haiku-5-5 (see the 2026-10-22 test below)
web_search_max_uses = 3    # searches per part
web_search_package = false # the second search below, for a package drawing the datasheet lacks: off by default
web_search_pinout = true   # the third, for a BGA part's pin-out file when its product page links none: on
```

- One short request per part names the MPN, the BOM's maker and the package, and asks for direct PDF links: the
  maker's own first, then a major distributor's copy. Each link is only a candidate: it is downloaded the usual way
  and kept only if it is a PDF that names the part.
- The cost (tokens plus $10 per 1,000 searches; about $0.03 to $0.36 a part on Opus 5.5 in the 2026-10-21 test, mostly
  the search results it reads) counts toward `max_cost_usd` and is written to `cost.jsonl` (via "web search"). A
  search that could pass the cap (budgeted at its worst case) is not sent, and the part's review says so. After **Read
  with AI** the cap is the amount you approved.
- A link found is kept in `<out>/datasheet/web_search.json`, so the part is not searched again. A search that ran and
  found no PDF of the part is kept there too, for 30 days, so a part with no datasheet anywhere is not paid for on
  every run (delete its entry to search sooner). A search that failed (the API was down) is tried again next run.
- ecadlib searches only when Claude through Anthropic is the model you picked: with another provider, a local model or
  Bedrock no search is made and the part goes on as before. `--offline` never searches.
- The links are downloaded in this order: the maker's own site (a label of the host starts with the maker's name),
  then a major distributor's copy (Mouser, DigiKey, Arrow, Farnell, LCSC, ...), then any other site. A mirror's copy
  can be an old revision, so it is used only when no better copy gives the part's PDF.
- The 2026-10-21 test on the kicad-v1 parts whose links had died: 14 of the 16 tried were found (6 on the maker's
  site, 8 as distributor copies).
- The 2026-10-22 test on the 41 kicad-v1 parts whose BOM links were dead (`$2` cap each): Haiku 5.5 found 39 (23 on
  the maker's site, 12 distributor copies, 4 mirrors) for $1.04, about $0.025 a part. Opus 5.5 found 14 of the 18 its
  cap let it try for $1.47: it often answered from memory without searching, and those were its misses. So the search
  runs on Haiku unless `web_search_model` names another model.
- Whether a search is made is decided by the model that reads your datasheets, not by a key: a stored Claude key, or a
  Claude model named in `web_search_model`, starts none. In a `ladder` one Claude model through Anthropic is enough.
  The part's notes say when no search was made, and why.

**A through-hole part with no printed hole.** Some datasheets give the leads but never the hole: NXP's KTY83
(an axial glass sensor) and Vishay's GBU4A (a bridge with four flat pins) print no hole, pad or footprint in any of
their documents. A plain DIP gets KiCad's DIP hole. Any other part is held, because the hole would be a guess. The hold
suggests the IPC-2222 level B hole: the largest lead size plus 0.20 mm, rounded up to 0.05 mm (KTY83's 0.55 mm wire
gives 0.75 mm). For a flat or square lead, use its diagonal. If the suggestion is right, a person confirms it with
`ecadlib fp-edit PLAN --part PART hole`, or gives another size with `hole 1.7`. Every through-hole pin then gets that
hole and KiCad's pad around it, the edit is noted with who made it, and the part builds on the next librarian run.
When other values are blank too (KTY83 has no bend spacing), the hold says the hole alone does not build it.
An edit settles only what it changes. When the read still fails another check that can build the part wrong (a body that
does not match the package's name, an exposed pad left out), the part is built with the edit and held, and the hold names
that check. An edit that could not be made (a pad the new read does not have) settles nothing: the part is held as if
there were no edit.
An edit belongs to the datasheet read it was made on, and is kept with that read's pads and pin names. When the part is
read again and the pads are others (the BOM's link was put right, the PDF is a new one), the edit is not used: the part
is built as read and held, and the hold says what moved. Compare the footprint with the datasheet, then make the edit
again or drop it (`undo`). The next librarian run builds a part whose edit was made, changed or dropped since it was built.
The edits are kept in `footprint_edits.json` beside the plan. If that file cannot be read (cut off by a sync tool, or
holding something else), ecadlib says so and names it, saves nothing over it, and holds the parts built from a
datasheet until a good copy is back (or the file is moved away and the edits made again). Two edits made at the same
moment, from two terminals or from the ecadlib page and the command line, are both kept.

**The package drawing, when the datasheet has none.** Some datasheets have no drawing of the part's package at all. Neutrik's
product sheets have only photos and spec tables. Altera, Lattice and Microchip family sheets keep their BGA drawings in
a separate package-information document. An onsemi revision dropped a package. On the 2026-10-23 live benchmark these
were 12 of the 17 parts held for a blank dimension. With `web_search_package = true` (off by default; it was part of
`web_search` until 2026-11-14), such a part gets a second search, for its
package drawing: a package-information document, a case outline, a product drawing or a PCB layout.

- It runs only after a read that left a dimension the footprint needs blank, so a part read right from its datasheet
  never pays for a search. The PDF's text must also show no drawing of this package: no dimension table for it, no
  short page captioned as its drawing, and no image-only page after the first (that page may be the drawing). A PDF
  with no text layer is never searched for. When a drawing is found, the part is read again with it, on the same
  model.
- A PDF the search finds is kept only if it names the part, a document number the datasheet gives for it, or the
  part's package with its pin count (FBGA-484, not just "BGA"). Its pages go after the datasheet's, like an outline
  document's. The review says where the drawing came from, and that it must be checked against the part's package.
- The search costs the same as a datasheet search. It is written to `cost.jsonl` as "web search (package drawing)".
  The link it finds is kept in `web_search.json` as "<part> package drawing". A search that found nothing is kept
  there too, for 30 days and for that datasheet only, so re-running a held part doesn't pay for the same empty
  search again. Delete the entry to search sooner.
- If nothing is found, the first read stands and the review says no package drawing was found. The part is still
  held for the blank dimension.

**The pin-out file, when the datasheet has no ball map.** FPGA and CPLD family datasheets (Intel MAX II, Lattice iCE40,
Microchip IGLOO2) leave each device's ball map to a file of its own: a spreadsheet, a text table or a PDF. On the
2026-12-07 benchmark, EPM240F100, EPM1270M256, ICE40HX8K-BG121 and M2GL090T-FG484 were held with no symbol pins for
this. When a BGA read names fewer than half its balls, ecadlib looks for the file (`ecadlib/pinout_files.py`):

- First the file that gave the part's pins before: it is kept in `web_search.json` as "<part> pin-out file", and the
  file itself in the datasheet cache (only that file: no other download is kept there), so a later run (an offline
  one too) reads it again and looks nowhere else. It is dropped when its link is gone (404 or 410), too big or no
  longer public. A link that answers with a web page for a run (a bot check, the file moved) is kept to try again for
  free, with no search that run; a site that is down or a run that is offline keeps it too.
- Then the part's product pages: the BOM's links and the page the datasheet came from (never the datasheet's own
  link, another PDF link or a document server's link). A link must be on that page's own server and name the device,
  and say it is a pin-out or name the package code. Nothing is billed.
- Else, with `web_search_pinout = true` (the default) and `web_search` on, one web search for the device's pin-out file,
  billed and capped like the datasheet search and written to `cost.jsonl` as "web search (pin-out file)". What it
  found is written to `web_search.json` before any of it is downloaded, so a run stopped half way (Ctrl-C, a crash)
  never pays for it again; an answer that can't be read or priced is billed once at its worst case and remembered as
  finding nothing (so are the datasheet and package-drawing searches'). One datasheet downloaded on one run and sent
  as its link on another is the same datasheet: it is searched for once. When no file
  it found gives pins, the search is not made again for 30 days for that datasheet (delete the entry to search sooner), and the links that may still give a file (a site that was down, a web
  page that may be a bot check, two files that disagree) are tried again on each run, for free. A search the cost cap
  cuts short says so and keeps nothing. No search is made by a read of your own assistant, an offline run or an
  estimate, and an `ecadlib eval` re-score (`--cached-only`) or replay downloads nothing at all: it reads only the
  file a live run kept (copy the datasheet cache with the out folder to re-score elsewhere).
  `ECADLIB_NO_WEB_SEARCH=1` turns the search off for one run.
- A part makes 12 downloads at most for its pin-out file (product pages, document pages and files together), each of
  16 MB at most (a longer one is cut off there and refused; a product page 8 MB). The product pages leave half of them
  for the links kept from before and the search's links. A download way (`[datasheet] download`: browser headers,
  curl_cffi) that gets past a bot check gives the file, read to 16 MB at most as ecadlib's own request
  is. The datasheet's own link is never downloaded as a pin-out file. A short message a site serves at a file's link (a rate-limit notice, JSON, XML, a script) is never
  taken for the file; a UTF-16 text file (Excel's "Unicode Text") is read.
- A file gives pins only when all of this holds: the table's own heading (its title, its PDF page's first lines, its
  sheet's name) names the device, never its family alone, a letter-suffix variant (EPM240Z is not EPM240) or another
  density beside it; exactly one column is this package's, by its code (BG121) or its pin count and kind (EPM240F100's
  F100 is "100-Pin FBGA", never "100-Pin MBGA"), or a "Pin" / "Ball" column under a heading that names the package
  code and no other package of as many balls; every ball of the read's grid is given once, each with a name on a line
  of its own; two files that read give the same pins; and every ball the datasheet names itself has the same name in
  the file (VCCIO for the file's VCCIO1, GND for its GNDIO and IO/GCLK0 for its IO1_B3/GCLK0 agree). A file of up to
  16 MB, 60 PDF pages, 20,000 rows, 256 columns and 500,000 cells (counted in the workbook's XML before it is read,
  whatever its parts are named and however they are written: UTF-16 with or without a byte-order mark, a namespace
  prefix; a workbook with a DTD is
  refused), with no run of PDF text longer than 400 characters and no glyph without a place, is read. Balls written
  with a leading zero (A01) are the grid's. A heading that lists the device with its own variants or ordering codes
  ("EPM240, EPM240G", "EPM240 and EPM240G", "EPM240T100, EPM240F100") is the device's.
- Columns set close in a PDF (Intel's own MAX II files): two headings set closer than a word gap read as one run
  ("100-Pin FBGA 100-Pin MBGA") are cut between their words when the rows' balls under them stay apart in two groups
  and exactly one cut makes each part a column's heading; a run of pin or ball numbers alone that runs into the next
  column ("10, 26, ..., 135 A1, A16,") is cut where that column starts. A package code alone under a group heading
  ("Package" over "F256") heads its column.
- What refuses a file, because it could give a ball the wrong name: a table with a second, different header in it (two
  tables run together); any cell a PDF wraps over two lines, the first row's too, and a name wrapped beside a ball list
  broken after a comma; a footnote mark left in a name (a raised digit is left off, judged by its font size and
  baseline, however many marks follow a name; a superscript in a workbook cell refuses it); a ball in two tables
  under different names; a header cell holding two columns' headings (columns set closer than a gap between words run
  together: "PIN NAME TYPE"), or a name that ends in a number on its own ("IO 13", the next column's); a bracket,
  parenthesis or star glued to a name (DQ[0], BA(0), WE*: a bus index or an active-low name, never cut off as a
  mark); a superscript in an XLS workbook cell, or in an XLSX's strings whatever their part is named or however they
  are written; a name, an optional function or a bank of two words (a column set close runs into it: "CLK I",
  "12 IO", "VREFB1N0 IO"; an NC's words, another name in brackets after a name and "Bank 1" are one); two balls in
  one cell with no comma between them (two packages' columns run together); a heading that names another device
  beside this one (a letter-suffix variant, or the same number under another prefix: 5M240Z beside EPM240, EPM240Z
  beside EPM240G); two columns that fit the package, however the first row below the header reads. A caption set under one table is never taken as the next table's heading, a title line above a
  two-line header is never read as part of the header, the first row's wrapped cell is never read into the header, and
  a space-aligned table's two-line header is never joined by its cells (its words are not under each other).
- A generic I/O name the file gives many balls becomes KiCad's form, IO<bank>_<ball>, with the pin's optional function
  after a slash (IO1_E1/GCLK1); the bank is its number however the file writes it (B1, Bank 1, I/O Bank 3A, 1A), or
  its one-word name (Bottom). A ball whose bank the file does not give, or gives as no bank's name, refuses the file.
- The pins always wait for a person's look: the review names the file, its pages or sheet and its column ("check it is
  this part's pin-out"), and the hold's fix opens the file's link. With the cross-check on, a second read of the
  datasheet is compared only with the balls the datasheet names itself (it names no others): a name with a word or a
  digit more in the file ("20 TMS", "CLK10" for CLK1) disagrees, an active-low name written another way (~{CE}, CE#,
  nCE, CE*, /CE) agrees. The cross-check
  record says the other names came from the file ("pin names from the maker's pin-out file"). When no file gives pins,
  the review says what each file failed on, and the part is held with no pins, as before. Both lines are explained
  in whatever list they are shown (the hold reasons' "verify: datasheet: " too), with the file's whole link.

## Updates never break a library: `migrate.py`, `library.lock.json` and `ecadlib rebuild`

**Versioned files.** Everything ecadlib writes and reads back later has a schema version, one integer per kind of file
(`ecadlib/migrate.py`, `KINDS`): `plan` (plan.json), `librarian_state` (now v3), `approvals_audit`, `http_cache`, `rules`
(ecadlib.toml), `approvals_policy` (approvals.json), `lock`, `ledger` (library.ledger.jsonl) and `usage`
(library.usage.json). Files other code iterates (a plan is a JSON list) keep the
version in the folder's `ecadlib_schema.json`; files a person edits and the lock carry a top-level `schema_version`
(absent = 1). A folder without a version is a workspace from before versioning (v1 of everything).

* **Older** files are migrated: in memory when they are only read (`migrate.read`), on disk when a command writes the
  folder anyway (the librarian, `ecadlib migrate`), after a copy to `<folder>/.ecadlib_backup/<kind>-v<old>-<time>/`.
  Migrations are registered in `MIGRATIONS` and are safe to run twice. Two so far: `librarian_state` v1 -> v2
  records each footprint's name and geometry hash (what `fp_share` would compute from its `.kicad_mod` anyway; a
  footprint shared by name only is left unchecked so the librarian re-checks it), and v2 -> v3 computes each recorded
  hash again, because the hash now covers pad shapes and holes (one whose `.kicad_mod` is gone is dropped).
* **Newer** files are refused with one line, never misread: `librarian/board/plan.json was made by ecadlib 0.5.0 (plan
  schema 2; this ecadlib 0.3.0 reads up to 1): upgrade ecadlib to the build that made it (pip install -U ecadlib; when
  that says it is up to date, the main-branch build: pip install -U "ecadlib @ git+https://github.com/oliBrowne/PCBLIVINGLIBRARY")`
  (a main-branch build can write a newer format while still saying the last release's version). Checked when the web UI / MCP
  workspace opens, by the librarian, HTTP cache, rules and approvals loaders. A kind only a newer ecadlib
  knows is left alone.
* `ecadlib migrate [PATH] [--check] [--dry-run] [--json]` lists every versioned file under PATH (ok / old / new) and
  migrates the old ones; `--check` exits 1 when anything needs migrating or is newer and, like `--dry-run`, writes
  nothing. `ecadlib doctor` has a "file formats" line. Workspace `file_formats(migrate=False)`, MCP tool `file_formats`.

**Proved on real old workspaces.** `tests/fixtures/upgrade/*.tar.gz` (180 KB) are workspaces made by the code of four
earlier commits (`python3 -m tests.upgrade_fixtures build OLD_CHECKOUT LABEL`, run from a `git worktree` of that commit,
offline, from the end-to-end tests' recorded KiCad / EasyEDA inputs, through that version's own Workspace API):
`v0.2.0` (da4e1ad), `v0.3.0` (9916ca1: + approvals, ecadlib.toml), `r5-agent` (f2eedbf) and `r7-stdparts`
(26ca9a5). `tests/test_upgrade.py` opens each with today's code: the librarian
migrates the state (backup byte-identical to the original), keeps the parts the old version finished (files
untouched) and builds the rest exactly as a fresh build would (same statuses and sources); Ann's approval from 0.3.0
still counts (content hash unchanged).

**Reproducible rebuilds.** The librarian writes `<out>/library.lock.json` at the end of every run (no timestamps: a
re-run that changes nothing leaves it byte-identical). Per part: the BOM-line fingerprint, the ecadlib version and
rules hash it was built with, every HTTP response its sources fetched (`method`, URL with secrets redacted, sha256 of
the text; recorded as they arrive by `rebuild.Recorder`), the `--lib` files it came from, for datasheet parts the PDF's
sha256, model, provider and prompt/schema version (`datasheet.schema_version()`), and the sha256 of every file written
(plus a normalised hash). Plus the BOM's path and sha256, sources, libraries, cache folder and rules file.

`ecadlib rebuild LIB --check [--keep DIR] [--json]` copies the folder, deletes every model file the librarian made
(files chosen with `ecadlib resolve` stay), runs the librarian again from the lock with `--offline` (the HTTP cache and
the cached model answers only: a model is never called) and reports per part and file *identical*, *normalised* (same
after blanking the `.PcbLib` header's DATE/TIME, the only wall-clock value ecadlib writes; GUIDs and unique ids are
derived from content) or *DRIFT*, plus inputs that changed (BOM, rules, a cached response, a `--lib` file) and parts
built by another ecadlib version. Exit 0 / 1 (drift) / 2 (no lock, BOM missing, or a refused `--keep`). `--keep DIR`
puts the copy in `DIR/<library name>`, which must not be, hold or sit inside the library or anything the lock reads
(BOM, HTTP cache, `--lib` folders and files, rules file); an existing `DIR/<library name>` is replaced only when an
earlier `--check --keep` made it (it holds `.ecadlib-rebuild-copy`). `ecadlib rebuild LIB` rebuilds in
place. Workspace `rebuild_check(bom)`, MCP tool `rebuild_check`. Tested: the 5-part BOM rebuilds with 0 drift; a
cached KiCad footprint edited under the lock is reported as a changed input and a drifted `.PcbLib`; a changed BOM is
reported; a datasheet part rebuilds from its cached answer while a fake API server records zero calls.

## `lifecycle.py`: lifecycle watcher (keep the library current)

```
ecadlib upkeep examples/sample_bom.csv --checks lifecycle     # one BOM or plan.json: this check alone (upkeep, below)
python3 -m ecadlib.lifecycle examples/sample_bom.csv libs/parts.sqlite out/altium365/plan.json \
        [--a365 https://<ws>.365.altium.com] [--providers nexar,digikey,mouser,jlcpcb_search] \
        [--state out/lifecycle_state.json] [-o out/lifecycle_report] [--strict] [--offline]
python3 -m ecadlib.lifecycle out/altium365/plan.json --update-a365 --workspace <url> [--apply]
python3 -m tests.test_lifecycle
```

`ecadlib upkeep` is the command for it. The module takes what the command does not: several inputs at once, a DbLib's
database, a workspace's own components (`--a365`) and `--update-a365`.

Reads parts from BOMs, a DbLib's SQLite database (`parts.sqlite`), a `plan.json` or (with `--a365`) the released components of a workspace, and checks them against Nexar Supply (Octopart), DigiKey v4, Mouser and JLC stock. Statuses are normalised to `active < nrnd < ltb < obsolete` or `unknown`; a part takes the worst status and the highest stock its sources report. Each run is compared with the `--state` snapshot and written to `.md` and `.csv`. Exit codes: 0 nothing got worse, 1 a part got worse, 2 bad input, 3 no source answered (missing secrets or blocked network). `--update-a365` writes a `Lifecycle` parameter to released components (dry run unless `--apply`; it sends the full parameter set with `replaceExisting: true` so nothing is duplicated). `examples/lifecycle-watch.yml` is a sample weekly GitHub Actions job. Credentials: `NEXAR_CLIENT_ID`/`NEXAR_CLIENT_SECRET` (lifecycle needs a Nexar plan with Tech Specs), `DIGIKEY_CLIENT_ID`/`DIGIKEY_CLIENT_SECRET`, `MOUSER_API_KEY`, `NEXAR_TOKEN` for workspace access. Secrets are never written to the HTTP cache. **Not tested live:** every vendor host is blocked from this sandbox; the parsers are tested against the documented response shapes.

## `upstream.py`: upstream change alerts

```
python3 -m ecadlib.upstream check-kicad out/altium_models_kicad/manifest.json [-o out/upstream_kicad] [--update] [--offline]
NEXAR_TOKEN=... python3 -m ecadlib.upstream check-a365 out/altium365/plan.json --workspace <url> \
        [--folder Components] [--state out/a365_state.json] [-o out/upstream_a365]
python3 -m tests.test_upstream
```

Every `kicad_import` conversion records in `<out>/manifest.json` where each output came from: source URLs (footprint, STEP, symbol and its `extends` parents), sha256 and git blob id, the last GitLab commit, a pad/courtyard/pin summary, the output hash and the converter version. `check-kicad` asks the GitLab API for each source's blob id without downloading, then fetches and diffs only changed files: pads added, removed, moved or resized, courtyard changes, pins added, removed or renamed, and files deleted or renamed upstream. `--update` reconverts the changed parts. `check-a365` compares a release plan with the workspace: missing components, parameter, comment, description, folder and model-name differences (parameters added by hand in Altium 365 are not drift), and workspace components the plan doesn't list. Nexar exposes no symbol or footprint revision, so `--state` records component revisions and model GUIDs and flags changes since the last run. Exit codes: 0 no changes, 1 changes, 2 error. `examples/upstream-watch.yml` is a sample weekly job. **Tested live** against gitlab.com; `check-a365` only against a mock (Nexar is blocked here).

## `upkeep.py`: weekly upkeep (one report)

```
ecadlib upkeep library/altium365/plan.json [--bom bom.csv] [--manifest models/manifest.json] [--workspace URL] \
        [--checks lifecycle,upstream,a365,changes] [--state out/upkeep_state] [-o out/upkeep] [--apply]
python3 -m tests.test_upkeep
```

This runs the lifecycle watcher, the KiCad upstream check, the Altium 365 drift check and the change-control check together, in one process. It compares the results with what the last run saw (`--state DIR`) and reports only what is **new**. That covers parts that became NRND, last time buy or EOL; stock that ran out or came back; KiCad sources that changed, were renamed or were deleted; new Altium 365 drift rows; and released parts with changes waiting for approval or projects that use an older revision ([change control](change-control.md)). The output is one `out/upkeep.md` plus `.json`. Exit codes: 0 nothing new, 1 new changes, 2 error. When a check fails, the other checks still run, its state is kept, and its changes are reported again next time.

A check without credentials is **skipped**, not failed, and the report says what to set. Lifecycle needs Nexar, DigiKey or Mouser keys. A365 needs `NEXAR_TOKEN` and a workspace, from `--workspace` or `[altium365] workspace`. Upstream needs the provenance `manifest.json` that `kicad_import` writes. It is found next to the plan or in `<plan dir>/models/`.

`--apply` only reconverts KiCad parts whose upstream source *changed*. Renamed and deleted sources are left for a person. The report lists the library files it changed, for you to review and commit. Upkeep posts nothing anywhere: opening a GitHub / GitLab issue or pull request (`--github`, `--gitlab`) and the `[notify]` webhooks were removed on 2026-12-15, and those options are refused with a message saying so. [`examples/upkeep.yml`](../examples/upkeep.yml) is a ready-to-copy weekly workflow for **your** library repo that puts the report in the job summary and keeps it as a build artifact, with the secrets it reads listed at the top. It is not active in this repo. The same checks are available from the web/MCP side as the `upkeep_run` tool (`Workspace.upkeep_run`). **Not tested live:** GitLab (the KiCad upstream check's reads), Nexar and the distributors are fakes in the tests.


## Parts released with no person's look

A part built from a guess or a single source waits for a person (`verify:` holds). It is released on its own only when
something else agrees, never on a confidence score: a second read by your assistant, or a source independent of the guess.

* **Two agreeing reads by your assistant:** when the second read (the cross-check, read afresh) agrees with the first, the
  part is built and released without waiting for you, but it is flagged in its review as "released on two agreeing reads by
  your assistant, not checked by a person", because both reads came from the same assistant and the same PDF. Compare it
  with the datasheet when you can. To have such parts wait for your look instead, set `agreeing_reads = "hold"` under
  `[datasheet]`. A second read that disagrees always holds the part. When the PDF's text has no pin table that names the
  pins, a symbol is released this way only once a read of the pinout drawing agrees too.

A source independent of the guess is, for each kind of guess:

* **Datasheet read:** the footprint must agree with the standard package the BOM or the part search (DigiKey / Mouser
  case text for this exact MPN) names (`crosscheck`), or with a second read of the same pages; a table entry picked by
  the read's own package name does not count, so the second read is asked for such a part. A second read by a paid
  model that agrees counts with no flag, although by default the same model makes both reads (`cross_check_model`
  names another). Pads built from the maker's recommended land need that land compared as well: with the numbers its
  drawing prints, or by the second read copying the drawing (every pad, the tab and the thermal pad, and the numbers
  printed at them). Two agreeing reads do not count when the BOM, the part search or the ordering code names another
  package than they took. The symbol must agree with the pin table printed in the same PDF, read from its text layer
  with no model (`ecadlib.pin_text`): every named pin on one line with its number, all in one column of one table. A
  table whose other columns number the same pins differently (SOIC and SOT-23 columns, or a variant with swapped
  supplies) is not an agreement, because the text does not say which column is this part's; nor is a table or drawing
  headed only for a sister part (MCP6001R for an MCP6001). A scanned PDF never agrees. Nor does a page that another
  page of the same PDF contradicts: a sentence that names this part and gives its pin another name, or says its pins
  are swapped or reversed. For a transistor any place counts that puts a pin number beside another terminal ("pin 1 is
  the source"). The package the read gives is also compared with the BOM line's own words, the part search's listing,
  the maker's order code in the part number (TI's `PW`) and the ordering table in the same PDF: another family, pin
  count or chip size than any of them holds the part, whichever land was built. Two names of one outline (SOT-25 and
  SOT-23-5, SC-70 and SOT-323) are no contradiction, and a name ecadlib does not know says nothing.
* **A land from your own library**, or one you saved in the workspace, is compared with the BOM line and the part search
  too, as far as its name says what it is: `R0603`, `RESC1608X55N`, `SOT23-3`, `SOIC8`, `SMA`. A chip size, package,
  kind of part or pin count that contradicts it holds the part, and so does a listing of an array or a four-terminal part
  on a land of two pads. Its pads are compared as well, whatever it is called: they must sit where the pads of the
  standard land do that the BOM line, the part search or the part number names (0402 pads on an 0603 line are held).
  Longer or shorter pads at the same place are your style and stay ready. When none of them names a package ecadlib has
  a land for, a review line says that the footprint was compared with nothing. This is asked again on every run, also of a
  footprint you picked by hand and of a library an older version built.
* **The Footprint cell of a two-pad chip** (resistor, capacitor, coil) is compared with the chip that was built also when the size came from another
  cell. Beside a part number, a cell that says another size or another body holds the part: `RF-C0402` beside the number of an 0201, `MELF` beside
  an 0603. A cell that says neither (`SMD`, `Observed_R6`) does not. Without a part number every word of the cell has to be understood of that chip.
  A second column for the package (`Package`, `Case`) is read the same way. A footprint you picked for that line settles the question.
* **KiCad symbol matched by name + an ordering suffix**, and **a family-table pinout** (SOT-23 regulators, transistors):
  the part search's case for this exact MPN must name the symbol's own land, and the datasheet's pin table must agree as
  above.
  Letters on the maker's list in `ecadlib/order_codes.py` need neither: they order the same chip (a reel, lead-free, a
  temperature, more flash) or name the package KiCad draws. They count for that maker only: another maker on the line or in
  the part search holds the part, except a TVS whose type names its case (`SMAJ` is every maker's SMA), and a bare `D`, `N` or `P` (TI's, but onsemi's and ST's too) counts only where the line
  names TI or that package. The words of the line are held against what KiCad, the part number and the part search say of the
  part, now and on every later run: another voltage for a regulator, a diode or a transistor, another memory size, another
  number of channels or another kind of part holds it. Supply voltages, test conditions and a diode's current do not count
  (of 394 such parts in 589 real lists every number was right), and words copied from another row are not always noticed.
  A part KiCad has by its whole name is held only by words that cannot be true of it: another kind of chip (`op amp` beside a CAN
  transceiver), or "dual" beside a single transistor or diode.
* **KiCad footprint picked by name** (named after the MPN or its series): released when a datasheet read gave the
  maker's own land and it is the same land (every pad within 0.15 mm; the whole footprint may be turned, never mirrored).

Everything else keeps its hold, and the reason says what did not agree.

## A line that contradicts its part number

The part number decides what is built. Every other cell of the line is then held against it, on every run and for every line
of the part. A cell that says the line is another part holds it, and the hold quotes the cell. A cell ecadlib cannot read, or
one that says what the part is for, holds nothing.

* **Description, Type, Category:** another kind of part (`Zener` beside a 1N4148W, `op amp` beside a timer; the kinds are in
  `ecadlib/part_kinds.py`), another voltage, memory size or number of parts in the package, or nothing but another part's
  number (`BAT54C` beside a BAT54S). `LED driver`, `for ESP32`, `LED ESP32` and `turns off the LDO` say what it works with, not
  what it is. A plain resistor's number is a resistor whatever the words say: `NTC divider` holds nothing, `thermistor NTC` does.
  Some lists are sorted by the blocks of the board (`Category: Sensors` on a pull-up), so a `Category` or `Class` counts only when
  it names a resistor, capacitor, coil or bead, or a transistor's or diode's type (`NPN`, `Zener`). Read in English, German,
  French, Spanish, Portuguese, Italian, Russian and Chinese (`ecadlib/part_words.py`).
* **A description of another part** beside a resistor, capacitor, coil, LED, plug or switch: `IC REG LDO 5V SOT-89-3` on a
  capacitor, `RES 10K 1% 0603` on a connector, nothing but `100nF 50V` on a resistor (`ecadlib/other_part.py`). One that also
  says what the passive is or does holds nothing (`LDO output cap`, `MOSFET gate pull-down`, `crystal load`), and neither does
  what a plug leads to (`Hall sensor`, `LED power`), what an LED shows (`GPS lock`) or the converter a coil is in (`boost 5V`).
* **Leads and mounting:** `14 pin` or `through hole` beside a footprint of 8 surface pads. A thermal pad or a tab may be counted
  or not.
* **Output voltage:** `5V output` or `12V to 5V` beside a 3.3 V regulator or reference. What it is fed with (`from 12 V`,
  `5V input`) holds nothing.
* **A column of one figure** (`Number of Pins`, `Voltage - Output`, `Frequency`, `Pitch`, `Gender`) is read as if the
  description said so (`ecadlib/param_columns.py`). A range, a list and a title that is not in English are not read.
* **A shop's order code** with the name of another part in it (`595-LM339DR` beside an LM393).
* **What a part is bought by:** another colour than an LED's number says, other amperes than a fuse's, another frequency than a
  crystal's, `resettable` on a fuse that blows, microhenry on a ferrite bead, a remark `0.1%` on a 1 % resistor.
* **Connector:** another kind than the footprint built (`USB` on a JST one), another series (`XH` on JST PH), USB type or pitch,
  `female` on a pin header.
* **Ratings:** more volts than the transistor, diode or fuse stands, more amperes than the regulator gives (`N-MOSFET 60V` beside
  an AO3400A of 30 V), by the text of the part search or of KiCad's symbol. A resistor's and a capacitor's are compared too.
* **Schematic symbol** (`LibRef`, `Symbol`): one of another kind (a capacitor's on a resistor, a polarized one on a ceramic's
  number, a ferrite bead's on a coil's), or KiCad's symbol of another part when its kind, voltage, memory size or pins differ
  from the one built (an LM339 beside an LM393). One with the same pins is a stand-in and holds nothing (a 1N4007 drawn for a
  1N4002), and so does a name KiCad does not know.
* **Any other column:** a cell that tells to use another part (`use BSS84`, `replaced by AO3400A`), or that holds nothing but
  what the part is (`P-channel`, `5V version`, `TSSOP`). A condition or a second choice (`or BSS138`, `if out of stock`)
  holds nothing, and columns of alternatives are not read.
* **Designator:** a part on the letters of another kind, a comparator on `R7`, a diode on `Q1` or a resistor on `U3`. A pair of
  transistors in one package on `U2` is fine, and so is a 0 ohm link anywhere.
* **Manufacturer:** another maker than the part search lists for the number. With no part search, another maker than the only
  one whose numbers begin so (TI beside an STM32F103C8T6, Molex beside JST's B2B-PH-K-S). A maker that sells copies under the
  original number holds nothing.

The part search's package is compared too: a chip read as 3x3 mm that the search lists as `16-QFN (4x4)` is held.

Not noticed: words copied from another row that fit this part too, a remark that is only `op amp` or `MCU`, a package that
ecadlib has no name for, the symbol of another part with the same pins, a voltage on a TVS that may be the rail it protects, a
TVS called a Zener, a small transistor called a `gate driver`, `dual` on a single regulator, `audio power amplifier` on an op
amp, what a column such as `Function` says, and what no source states (the volts of many a fuse).
