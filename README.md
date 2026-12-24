<p align="center">
  <a href="https://pcblivinglibrary.vercel.app">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="docs/readme/header-dark.svg">
      <img alt="ecadlib: your component library, kept alive" src="docs/readme/header-light.svg" width="880">
    </picture>
  </a>
</p>

<p align="center">
  <a href="https://pypi.org/project/ecadlib/"><img alt="PyPI" src="https://img.shields.io/pypi/v/ecadlib?color=c2622d&label=pypi"></a>
  <a href="https://github.com/oliBrowne/PCBLIVINGLIBRARY/actions/workflows/tests.yml"><img alt="Tests" src="https://github.com/oliBrowne/PCBLIVINGLIBRARY/actions/workflows/tests.yml/badge.svg"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-555"></a>
</p>

<p align="center">
  <a href="https://pcblivinglibrary.vercel.app"><b>Website</b></a> ·
  <a href="#try-the-demo"><b>Try the demo</b></a> ·
  <a href="https://github.com/oliBrowne/PCBLIVINGLIBRARY/releases/latest"><b>Windows installer</b></a> ·
  <a href="docs/README.md"><b>Docs</b></a>
</p>

ecadlib is a librarian for your component library, from the first BOM to the day a part goes obsolete. Give it a BOM
and it finds every symbol, footprint and 3D model you are missing, draws the ones nobody has from the datasheet, and
makes them match the rest of your library. **Every part is checked before it is released**: anything that fails a
check, or still needs a person, is held until someone signs it off. The rest goes to **Altium 365**, a database
library or **KiCad**. After that it keeps the library alive: released parts never change behind your back, and a
weekly check reports parts going end of life, upstream KiCad changes and drift in your Altium 365 workspace. Free and
open source (MIT). Datasheet reads use your own API key and whichever model you pick, or, with no key at all, an AI
assistant you already use (see [no API key](#no-api-key)).

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/readme/flow-dark.svg">
  <img alt="Read the BOM, find the part, draw the rest, check every part, release. Parts in doubt are held for a person, then signed off into the release." src="docs/readme/flow-light.svg" width="100%">
</picture>

## The whole life of a part

**1. Bring in the BOM.** Altium BOMs and ActiveBOMs, an Altium project (`.PrjPcb` / `.SchDoc`), KiCad BOMs and
schematics, or a hand-made CSV, XLSX or old XLS, with whatever column names it has. Each line comes back as already in your
library, available from a source, needs a footprint, or DNP. `ecadlib where-used` shows which projects use which part.

**2. Fill the library.** Your own libraries first, then the official KiCad libraries, then ecadlib's checked table
of standard packages. When none of them has it, a datasheet reader (Claude by default, or any model you choose, local
ones included) reads the package drawing and a deterministic IPC-7351B generator draws the land: chips, gull-wing and
no-lead ICs, QFPs, BGAs, connectors and pad tables. EasyEDA/LCSC, an unofficial source, always comes last: its pads are
compared with the package's standard land, and the part waits for a person (`[providers] unofficial = false` turns it
off). The order of the others is `[sources] order` in `ecadlib.toml`. Nexar, DigiKey and Mouser identify the part. A
ball-grid part whose datasheet has no ball map gets its pins from the maker's pin-out file (held as a draft for a person). Symbols follow one pin rule (inputs left,
outputs right, power top, ground bottom), and parts get a 3D model (KiCad's, EasyEDA's, or a package-shaped STEP that
ecadlib makes).

**3. Check every part.** Every pin has a pad, the footprint passes the [rule book](docs/footprint-rulebook.md), the 3D
height is plausible, the fields are filled in and the files read back. Datasheet reads are cross-checked against a
second read or the standard package table. A part that fails is held with the reason and the next step in plain words;
a missing maker, datasheet link or 3D height is only a note, unless you set it to `"hold"` under `[release]`. An
EasyEDA conversion always waits for a person. So does a datasheet read or a pinout from a family table, unless
something else agrees with it ([the rule](docs/librarian.md#parts-released-with-no-persons-look)). By default, two
agreeing reads of one datasheet by your own AI assistant can be enough: the part is released, and its review says that
no person checked it (`agreeing_reads = "hold"` under `[datasheet]` makes it wait). Optional sign-off names who must
approve before anything ships.

**4. Release it where you work.** Managed components in your **Altium 365** workspace, a `.DbLib`/`.SVNDbLib` database
library, plain `.SchLib`/`.PcbLib` files (written in pure Python, or built by Altium itself), an Altium install
package, or **KiCad** symbol, footprint and database libraries. One plan feeds all of them, and the KiCad and Altium
versions of every part are checked to match.

**5. Make it yours.** `ecadlib style learn` reads your existing libraries, and new parts follow the same naming,
descriptions, value formats and parameters. `ecadlib dedupe` finds the same part, footprint or symbol twice.

**6. Keep it alive.** Once a part is released, no library update can change it behind your back: a change to pins,
pads or the part's identity waits for a person, who sees it in plain words ("pad 5 removed; pad SH added"). `ecadlib
upkeep` runs as a weekly job in your library's repo and reports only what is new, in one report: parts going NRND,
last-time-buy or obsolete, stock running out, KiCad sources that changed upstream, and drift between your plan and
the Altium 365 workspace. `library.lock.json` lets a later version of ecadlib rebuild the same library and report any
drift.

<p align="center">
  <img alt="A held part in the web UI: the datasheet read and the standard package table disagree on pin pitch, so nothing was written; the panel says why and what to do next" src="docs/ui-held-part.png" width="100%">
  <br><sub>A held part says why and what to do next. Here the datasheet read and the standard package table disagree on
  pin pitch, so nothing was written to the library.</sub>
</p>

## Where you use it

* **Inside Altium Designer:** an **ecadlib** menu adds a part from its MPN, checks the project's BOM, builds the
  libraries and opens the parts that need a person, with Altium's own dialogs.
* **Inside KiCad:** a plugin (**Tools > External Plugins > ecadlib** in the PCB editor, and a toolbar button in the
  schematic editor of KiCad 9 and newer) opens an ecadlib window that does the same for KiCad projects. **Use in every
  project** (or `ecadlib kicad-install`) puts the library into KiCad's own tables, so every project sees it.
* **In your browser:** a local web UI (`ecadlib ui`) for the whole flow, from dropping a BOM to releasing to Altium 365.
* **From an AI agent:** an MCP server (`ecadlib mcp`) lets Claude, Codex, Grok or another agent run the same steps in
  conversation, with the same holds and cost checks.
* **On the command line and in CI:** every step is a command (`ecadlib -h` lists them), most with `--json` output.

All of them run on your own machine: your libraries and API keys stay there.

## Install

* **Windows, no terminal:** download **ecadlib-setup-&lt;version&gt;.exe** from the
  [Releases page](https://github.com/oliBrowne/PCBLIVINGLIBRARY/releases) and run it. A setup page opens where you
  paste an API key, pick a model and add ecadlib to Altium or KiCad. [docs/START_HERE.md](docs/START_HERE.md) walks
  through it.
* **Command line:** `pip install ecadlib` (Python 3.10+; Windows and Linux are tested on every change, macOS less so). The install is about 200 MB
  with everything it needs.
* **Did 0.4.1 or older make parts for you?** Some parts came out wrong: on the footprint of another package, with swapped pins
  or, in Altium, with supply pins connected to nothing. An update alone does not repair them: [which parts, and what to do](CHANGELOG.md#parts-that-041-or-older-made-look-at-these-first).
* **The newest code:** these docs follow the main branch, and anything [CHANGELOG.md](CHANGELOG.md) lists under
  *Unreleased* is not on PyPI yet. To get it:
  `pip install "ecadlib @ git+https://github.com/oliBrowne/PCBLIVINGLIBRARY"`.

Then run `ecadlib demo` (below) to see it work, and `ecadlib init` in the folder where your libraries and BOMs live.

## Setup

`ecadlib setup` (or the Windows app) opens a setup page: pick an AI model and paste its key, choose Altium and/or
KiCad, and add ecadlib to them. Every key stays on your computer and goes only to the company it belongs to
([how keys are stored](docs/api-keys.md)). `ecadlib doctor` checks the setup at any time.

An AI model is needed only for parts that must be drawn from a datasheet. The choices
([docs/models.md](docs/models.md)):

* **Claude with your own Anthropic key** (the default), or **Claude through your AWS account** (Amazon Bedrock,
  `[ai] provider = "bedrock"`, signed with your AWS credentials, no Anthropic key).
* **Another provider or a local model** (OpenAI-compatible APIs, OpenRouter, Ollama and others), with extra checks
  for smaller models.
* **No key at all:** `--read-with-assistant` hands each datasheet read to an AI assistant you already use
  ([below](#no-api-key)). Nothing is paid, and ecadlib sends nothing to an AI service.

Parts found in KiCad's libraries, EasyEDA/LCSC or the standard package table need no model and no key. With a key set, the
model also compares footprints from KiCad's libraries and the standard package table with the maker's drawing: one paid look per part, its price shown
first (`pad_drawing_check = "off"` under `[datasheet]` turns it off).

### DigiKey, Mouser and Nexar keys (optional, free)

With these, ecadlib asks the distributors who makes each part, what it is and where its datasheet is. **They are
optional:** without them, parts still come from KiCad's libraries, EasyEDA/LCSC and the standard packages, and a KiCad
library needs no key at all. Paste each key on the setup page's **Part lookups** card (or `ecadlib keys set NAME`),
then press **Check it works** (or run `ecadlib keys check`), which does one test search (free for DigiKey and Mouser; Nexar counts one part).

<details>
<summary><b>DigiKey</b>: Client ID and Client Secret (about 5 minutes)</summary>

1. Go to <https://developer.digikey.com> and click **Register / Login**. New here? **Register now**, then confirm
   your email. The first time, accept the **API User Agreement**.
2. **Organizations** > **+ Create Organization**. The name must be unique among DigiKey users (for example your name
   plus "ecadlib"). Click **Add organization**.
3. Open the organization's **Production Apps** tab > **+ Create Production App**.
4. Name `ecadlib`. **OAuth Callback** is required and must be https: type `https://localhost` (ecadlib never uses
   it). Under **Products**, set Product Information V4 to **ProductInformation V4**, leave the rest on None. Click
   **Add production app**. It is approved at once.
5. Click the app's name; its **Team App Details** page has the **Client ID** and **Client Secret** (later: Organizations > your organization >
   Production Apps > the app):
   `ecadlib keys set DIGIKEY_CLIENT_ID`, `ecadlib keys set DIGIKEY_CLIENT_SECRET`.

</details>

<details>
<summary><b>Mouser</b>: Search API key (free, 1,000 searches a day)</summary>

1. Open <https://www.mouser.com/api-search/> and click **Sign Up for Search API**. Sign in, or **Create a My Mouser
   Account** first.
2. In the form, **Phone** and **Company Name** are required (a hobbyist can write "Personal"; Company Type: Personal -
   Hobbyist, Student, Etc). Pick **Country** first: Language and Currency fill in after it. Application Name
   `ecadlib`, Application Type Internal desktop application, Userbase 1-10 Users, charged No, advertising No.
3. Tick **I agree to Mouser's Web API Terms of Service** > **Submit Request**.
4. Mouser emails the key (keep the email): `ecadlib keys set MOUSER_API_KEY`.

</details>

<details>
<summary><b>Nexar (Octopart)</b>: Client ID and Client Secret (free parts to start, then a plan)</summary>

1. Sign in or sign up at <https://portal.nexar.com>.
2. **Apps** > **Create App**. Tick **Supply** for part lookups, and **Design** too if you will release parts to
   Altium 365 (the scope cannot be changed later).
3. A new app looks up 0 parts until it has a plan: **Manage supply plan**. Or use the **Evaluation** app on your
   dashboard, which has free parts.
4. Copy the app's **Client ID** and **Client Secret**: `ecadlib keys set NEXAR_CLIENT_ID`,
   `ecadlib keys set NEXAR_CLIENT_SECRET`.
5. Altium 365 only: add the redirect `http://localhost:3000/login` to the app, then **Sign in to Altium 365** on the
   setup page or run `ecadlib nexar signin`.

</details>

Save the keys where you run ecadlib: the setup page, or a normal PowerShell / terminal window. A terminal inside a
sandboxed Windows app (such as the Claude desktop app) saves to a different folder; `ecadlib keys list` shows which
folder a window uses.

The full guide, with what to do when a check fails: [docs/part-lookup-keys.md](docs/part-lookup-keys.md), also on the
website at <https://pcblivinglibrary.vercel.app/keys>.

## Try the demo

```
pip install ecadlib
ecadlib demo
```

A few seconds, offline, no API keys. It builds a 7-part library (0603 resistors, a 0402 capacitor, an LED, a SOT-23
MOSFET, a SOT-223 regulator and a SOIC-16 chip) from a BOM bundled with ecadlib:

```
7 parts: 3 ready, 4 held in 0.7 s (held: KT-0603R, AMS1117-3.3, CH340C, AO3401A; that is expected, see the review)
written:
  ecadlib-demo/librarian/demo_bom_demo/plan.json     the library plan
  ecadlib-demo/librarian/demo_bom_demo/review.md     review: what to check, part by part
  ecadlib-demo/librarian/demo_bom_demo/models/       11 Altium files (.SchLib, .PcbLib), held parts' too
  ecadlib-demo/kicad/demo_bom_demo/                  KiCad: ecadlib_demo.kicad_dbl, ecadlib_demo.kicad_sym, ecadlib_demo.pretty/
next:
  ecadlib status --workspace ecadlib-demo  # one-screen summary
  ecadlib ui --workspace ecadlib-demo      # look at it in the browser (held parts, sign-off, exports)
  ecadlib init                             # set up for your own libraries and BOMs
```

CH340C is held on purpose (the demo has no symbol for it), so you see what a held part looks like. The regulator and
the MOSFET are held too: their pinouts come from a family table, and makers differ, so a person checks them against
the datasheet and releases them. The LED (KT-0603R) is held because only the BOM names its package, and the demo runs
no part search that could confirm it. `ecadlib ui --workspace ecadlib-demo` opens the result in your browser. The
picture below is from an earlier version, which did not hold the LED.

<p align="center">
  <img alt="Fill the library in an earlier version: 4 of 7 parts ready; AMS1117-3.3, CH340C and AO3401A held, each with the reason" src="docs/ui-librarian.png" width="100%">
</p>

## From BOM to Altium 365

The whole flow is five steps. The web UI (`ecadlib ui`), the **ecadlib** menu inside Altium and the MCP server run
the same steps.

**1. Set up once.** `ecadlib init` asks which tool you use, where your libraries are and which part sources to try,
learns your conventions from those libraries, writes `ecadlib.toml` and runs a setup check (`ecadlib doctor`).

```
ecadlib init
```

**2. Fill the library.** The librarian triages the BOM, reuses what you already have, and for each missing part tries
the official KiCad libraries, ecadlib's standard packages, the datasheet reader and finally EasyEDA (if allowed). It
writes the Altium files, a `plan.json` and a review, then runs the release check.

```
ecadlib datasheet estimate my_bom.csv            # optional: what the AI reads would cost, without web searches for datasheets
ecadlib librarian my_bom.csv                     # writes ecadlib_workspace/librarian/my_bom (the init workspace)
ecadlib status                                   # ready, held, waiting for sign-off
```

<a id="no-api-key"></a>**No API key?** Connect ecadlib to Claude Code, Claude Desktop or Codex as an MCP server and
ask it to build your BOM: the assistant reads the datasheets itself through the `assistant_reads` tools, with nothing
billed and no key to set up ([docs/mcp.md](docs/mcp.md#free-datasheet-reads-your-assistant-reads-them)). Without MCP,
add `--read-with-assistant` to the librarian command. Nothing is sent to any AI
service: each datasheet read the run needs is written to `<plan folder>/datasheet/assistant/` as a request, the PDF
pages and the answer format. Ask an assistant you already use (Claude Code, Claude Desktop or another chat that reads
PDFs) to answer each `request.md`, then run the same command again. The answers go through the same checks and holds
as a paid read. Details: [docs/bom-and-datasheets.md](docs/bom-and-datasheets.md#no-api-key-your-own-assistant-reads-the-datasheets-ds_assistantpy).

**3. Deal with held parts.** `ecadlib review` goes through them one at a time: why each is held, ranked symbol or
footprint candidates to pick from, or **release anyway** after you have looked (recorded in the plan).

```
ecadlib review ecadlib_workspace/librarian/my_bom/plan.json
```

**4. Sign off** (optional policy). With an `approvals.json` next to the plan, parts wait until the named people
approve them. A rejected part is held either way, policy or not, until it is approved again.

```
ecadlib approve ecadlib_workspace/librarian/my_bom/plan.json approve --part CH340C -m "pinout checked"
```

**5. Release to Altium 365.** Sign in once with `ecadlib nexar signin` (your own free Nexar app; ecadlib stays signed
in, see [docs/altium.md](docs/altium.md#signing-in-to-altium-365-ecadlib-nexar-signin)), check the plan with a dry
run, then push. Only parts that pass the release check are pushed: push checks each part's files again before it
uploads them, and held parts are never pushed. A part already in the workspace gets a new revision, and only after
change control lets it through.

```
ecadlib altium365 workspaces
ecadlib altium365 push ecadlib_workspace/librarian/my_bom/plan.json --workspace https://acme.365.altium.com --dry-run
ecadlib altium365 push ecadlib_workspace/librarian/my_bom/plan.json --workspace https://acme.365.altium.com
```

No Altium 365? `ecadlib dblib-sync` writes the same plan into a `.DbLib`/`.SVNDbLib` folder, `ecadlib altium-pkg`
builds an install package, and `ecadlib kicad-export` writes KiCad libraries.

## Your first real BOM: what to expect

With no keys at all, many parts are held on the first run. On 9 BOMs from open-source boards (2026-11-22, no keys,
no AI), 95 of 323 lines were ready; the rest waited for a pick, a datasheet or a person. Three things move held parts
along, all free:

* **Pick a symbol or footprint.** `ecadlib review` lists ranked candidates from KiCad's library for each held part
  (a Raspberry Pi Pico gets KiCad's Pico symbol and footprints, for example). Check the pinout, then pick one.
* **Give it the datasheets.** A part with no datasheet link cannot be read. Either add a **Datasheet** column with a
  link on each line (KiCad BOMs often have one), or save the PDFs yourself as `<MPN>.pdf` in one folder and add
  `[datasheet]` `folder = "datasheets"` to `ecadlib.toml` (a relative path is from the folder you run ecadlib in).
  The end of each run says how many parts had no datasheet to read.
  Free DigiKey and Mouser keys ([above](#digikey-mouser-and-nexar-keys-optional-free)) find links for many parts.
* **Answer the reads, then run again.** With `--read-with-assistant`, run the same librarian command after each round
  of answers until `READ_ME.md` lists nothing waiting. Expect two or three rounds: a read can ask for more pages, the
  pinout is asked for separately (as pictures of the pages), and the cross-check's second read comes in its own
  folder (answer it fresh, never by copying the first answer).

Even then, a part drawn from a datasheet read is often held for you to compare with the datasheet. It is released
with no person's look only when something else agrees with the read: for the footprint, the standard package table or a
second read of the same datasheet; for the symbol, the pin table printed in the datasheet or, where it has none, a read
of the pinout drawing. Two reads by one assistant can share a mistake. When your own assistant made both, the review
marks the part "released on two agreeing reads by your assistant, not checked by a person", and
`agreeing_reads = "hold"` under `[datasheet]` makes such parts wait for you instead. Check every part before you build
a board with it, released or not.

## After the release: keeping the library current

```
ecadlib part status ecadlib_workspace/librarian/my_bom/plan.json   # released parts with a change waiting for a person
ecadlib upkeep ecadlib_workspace/librarian/my_bom/plan.json                  # lifecycle, KiCad upstream, A365 drift
ecadlib style check ecadlib_workspace/librarian/my_bom/plan.json             # how far new parts are from your style (after `ecadlib style learn`)
```

[`examples/upkeep.yml`](examples/upkeep.yml) is a ready-to-copy weekly GitHub Actions job for your library repo. See
[change control](docs/change-control.md) and
[keeping the library current](docs/librarian.md#upkeeppy-weekly-upkeep-one-report).

## How far to trust it

The release check and the review hold are there because drawing parts is the easy half; checking them is the work.
What has been measured so far:

| What | Result | What it tells you |
|---|---|---|
| **Reading real datasheets** (the number that matters) | Live paid run, 2026-12-21: 81 of 110 real parts fully right, 4 built wrong (all 4 held for a person), 4 that could not be checked, 21 not built | Claude Sonnet 5.6 read the datasheets, for $20.14. The code was tuned on these same 110 parts, so expect less on yours. Nearly everything a model draws waits for a person: 17 of the 110 were ready with nobody looking, 10 of them plain capacitors. The 95 of 110 given here before was an internal test on saved reads, and fresh reads did not repeat it. Check every part before you build a board with it. Method, every miss and earlier runs: [docs/benchmark.md](docs/benchmark.md), [CHANGELOG](CHANGELOG.md). |
| **A 1000-part BOM** (998 lines of real parts, many makers) | 822 of 998 ready with no person's look, measured 2026-12-24 | An offline replay of the whole pipeline with saved datasheets and saved reads, nearly all of them by Claude Opus; the whole list has not been run with Claude Sonnet 5.6, the default. Ready means that the part passed ecadlib's own checks, not that it is right: a run in November did release one part built wrong (an oscillator's pad misread, fixed in PR #279). The rules were tuned on this list, so a new BOM gets less: on 1,434 real lists of open-source boards that they were not tuned on (38,250 parts), with no AI key and no part search, 33% were ready. What a comparison of ready parts with their datasheets found, and why the other 176 wait: [docs/benchmark.md](docs/benchmark.md#a-998-line-bom-replayed-on-2026-12-24-822-parts-ready). |
| **Real open-source BOMs**, no keys and no AI | 95 of 323 lines ready across 9 BOMs from open-source boards, measured 2026-11-22 on main with PR #284 | A fresh install as a new user, with no API key, no DigiKey / Mouser / Nexar keys and no EasyEDA (the test machine could not reach it). The rest wait for a key, a datasheet read or a person. Version 0.4.0 from PyPI got 0 of 16 ready on the first of those BOMs, where main of the same day got 6. What the test found was fixed in PR #284. |
| **Public BOMs in bulk**, no keys and no AI | 1,552 BOM files from 1,301 open-source hardware projects on GitHub, 2026-11-22: no crashes (one run stopped on a footprint name, now fixed) | A stress test of BOM reading, not an accuracy number. With fake BOMs in the same formats, it found three ways a part could be built wrong (a resistor value that disagreed with its part number, a chip size read as a value, a part number's size under a footprint name of another size); all three are held now (PR #285). With the KiCad source on 150 of the BOMs, the 68 ready ICs, connectors and switches were checked by hand and none was wrong. |
| **Real-part scoreboard**, on every pull request | 30 real parts, 2026-12-16: 3 released and right, **0 released wrong**, 15 held although the read was right, 12 not built | Your assistant's real free reads of one 12 December BOM, replayed offline through the checks and the build and scored against KiCad's library. It shows whether a change makes ecadlib better or worse on real reads; 30 parts the code has since been tuned on is a small set, not an accuracy rate. [docs/benchmark.md](docs/benchmark.md#real-part-scoreboard-every-pr-offline-free) |
| Footprint generator (replay check) | 328 / 331 on every pull request | Not reads: made-up answers that are right by design. For 122 of the 331 parts the generator draws the pads from the package's dimensions; for the other 209 it is given KiCad's own list of pads, so those only show that a list is carried over right. It does not test datasheet reading. |
| Altium Designer 26 | Tried | The generated libraries, the ecadlib menu and parts released to Altium 365. Older Altium versions are untested. |
| Keeping it current (lifecycle, KiCad upstream, Altium 365 drift, upkeep) | Offline tests; the KiCad upstream check run live | The distributor and Nexar calls are tested against their documented responses, not yet on a real library over months. |

## Where it's going

| When | What |
|---|---|
| Next: v0.5.0 (planned for 2026-11-30, not reached yet) | A proven BOM-to-Altium 365 flow: a fresh benchmark on parts the code was not tuned on, a full BOM released to a real workspace and placed in Altium Designer, house style tried on a real company library |
| v0.6.0, due 2027-01-15 | Easy to adopt: a signed Windows installer. The cost is shown before every AI step since v0.4.0, still without the web searches for missing datasheets, and not yet tried in Altium and KiCad |
| Parked | A library agent that opens review pull requests, and two-way Altium 365 sync (kept on a branch until the core flow is proven) |
| Out of scope | Assembly output for a fab house, SPICE models, pricing and stock, a hosted service |

The details are in [ROADMAP.md](ROADMAP.md) and [docs/PRODUCT_SPEC.md](docs/PRODUCT_SPEC.md).

## Documentation

Everything else lives in [docs/](docs/README.md):

* [Using ecadlib](docs/using-ecadlib.md): the web UI, the MCP server and the command line
* [The librarian](docs/librarian.md): the release check, held parts, sign-off, library rules and safe updates
* [Change control](docs/change-control.md) and [house style](docs/house-style.md)
* [Altium and Altium 365](docs/altium.md) and [KiCad](docs/kicad.md)
* [BOMs and datasheets](docs/bom-and-datasheets.md) and
  [footprints, symbols and 3D models](docs/footprints-and-symbols.md)
* [Bring your own model](docs/models.md), [API keys](docs/api-keys.md) and [costs](docs/costs.md)
* [DigiKey, Mouser and Nexar keys, step by step](docs/part-lookup-keys.md) (optional, free)
* [Using it from an AI agent (MCP)](docs/mcp.md)
* [Command line, setup and integrations](docs/command-line.md)
* [Working on ecadlib](docs/development.md): tests, the accuracy gate and releases

Changes are in [CHANGELOG.md](CHANGELOG.md). Hit a bug? `ecadlib report-bug` (or **Report a bug** in the web UI)
opens a GitHub issue filled in with the error, which you check before sending. Bug reports and pull requests are welcome: see
[CONTRIBUTING.md](CONTRIBUTING.md) (and [SECURITY.md](SECURITY.md) for anything private).

## Credits

Parts converted from EasyEDA come from the **JLCEDA/EasyEDA Official Library** ([easyeda.com](https://easyeda.com),
[lceda.cn](https://lceda.cn)), whose data asks anyone reusing it to credit it. Parts from the **KiCad libraries**
([gitlab.com/kicad/libraries](https://gitlab.com/kicad/libraries), CC-BY-SA 4.0 with a design-use exception) are
labelled `(CC-BY-SA 4.0)` in the footprint description. ecadlib keeps the credit on every such part (a `Credit`
property in KiCad, a `Library Credit` parameter in Altium) and writes a `NOTICE.txt` listing the third-party terms of
each librarian run, and copies it into the KiCad export, the dblib-sync folder and the altium-pkg package. Leave them in place if you share or publish the library.

## License

MIT. See [LICENSE](LICENSE).
