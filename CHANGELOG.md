# Changelog

All notable changes to ecadlib are recorded here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the
project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Until 1.0.0,
a minor release may change command-line options and file formats.

## [Unreleased]

## [0.4.2] - 2026-12-24

### In short

#### Parts that 0.4.1 or older made: look at these first

ecadlib 0.4.1 and older released some wrong parts, and nothing said so. An update alone repairs none of them. After it, run each of your
lists once with `--refresh`:

```
ecadlib librarian BOM.xlsx --refresh
```

On ecadlib's page that is **Redo all**. If you gave a folder with `-o` before, give the same one. ecadlib then builds every part again,
holds what it doubts and says why. What it holds can still be right, and the old version stays in your library until you decide. With an
AI key this costs money again: about 4 cents for a part from a library, about 27 cents for one built from its datasheet. The page shows
the price and asks first. With Claude, that price leaves out web searches for missing datasheets (about 2 to 4 cents each) and the reads of
what they find, but all of it stays within the maximum you agree to. The command line does not ask; it stops at $10 a run unless you set
another limit (`max_cost_usd` under `[datasheet]`).

To ask only about the parts below, write their names behind it, as they stand in your list:

```
ecadlib librarian BOM.xlsx --refresh SS34 LT1307CMS8
```

**1. Wrong footprint or wrong pins, in Altium and in KiCad.** Only `--refresh` is sure to find these. A normal run and
`ecadlib release-check` can pass over them without a word. We know of 73. SS34 and the diodes like it are the most common:

| Part | What ecadlib built | What the part is |
|---|---|---|
| SS22, SS23, SS24, SS25, SS26, SS28, SS210 | SMA | SMB, larger, from Vishay, onsemi and others |
| SS32, SS33, SS34, SS35, SS36, SS38, SS310 | SMA | SMC, larger, from Vishay, onsemi and others |
| MSP430G2111IN14, MSP430G2121IN14, MSP430G2131IN14, MSP430G2211IN14, MSP430G2221IN14, MSP430G2231IN14 | TSSOP-14 | DIP-14 |
| MSP430F1101AIDGV, MSP430F1111AIDGV, MSP430F1121AIDGV, MSP430F2101IDGV, MSP430F2111IDGV, MSP430F2121IDGV, MSP430F2131IDGV | TSSOP-20, pins 0.65 mm apart | TVSOP-20, pins 0.4 mm apart |
| MSP430F1122IPW\*, MSP430F1132IPW\* | TSSOP-28 | TSSOP-20 |
| MSP430F1122IDW\*, MSP430F1132IDW\* | SOIC-28, wide | SOIC-20, wide |
| PIC18F96J60-I/PF, PIC18F96J65-I/PF, PIC18F97J60-I/PF | TQFP-100, 12 x 12 mm | TQFP-100, 14 x 14 mm |
| LT1307CMS8\*, LT1307BCMS8\* | MSOP-10 | MSOP-8 |
| Si8663BD-B-IS, Si8663BD-AS | SOIC-16, narrow | SOIC-16, wide |
| TMC2224-LA\* | QFN-32 | QFN-28 |
| PC3H4, PC3H4A | SMDIP-4 | SOP-4, smaller |
| 1N5711UR, 1N5712UR, 1N6857UR, 1N6858UR | MELF | DO-213AA, smaller |
| AP7361C-10ER, AP7361C-12ER, AP7361C-15ER, AP7361C-18ER, AP7361C-25ER, AP7361C-28ER, AP7361C-33ER | SOT-223, pins 1 to 3: IN, GND, OUT | SOT-223, pins 1 to 3: GND, OUT, IN |
| AP130-15YR, AP130-18YR, AP130-20YR, AP130-25YR, AP130-28YR, AP130-30YR, AP130-33YR, AP130-35YR | SOT-89, pins 1 to 3: OUT, GND, IN | SOT-89, pins 1 to 3: GND, IN, OUT |
| BAT54AT, BAT54CT, BAT54ST, MMBT2222AT, 2N7002KT | SOT-23 | SOT-523, smaller |
| PCA9306DCT, PCA9306DCTR | VSSOP-8, pins 0.5 mm apart | SM8 (SSOP-8), pins 0.65 mm apart |
| AD8001ART, AD8001ART-REEL\*, AD8001ART-REEL7\* | SO-8 | SOT-23-5 |
| MIC4604YMT, MIC4604YMT-TR\* | SO-8 | TDFN-10, 2.5 x 2.5 mm |
| LM35DT | SO-8 | TO-220 |

\* Only 0.4.1 released these ten. 0.4.0 released nothing from the row of AP7361C down. A longer name can be wrong too: 0.4.1 also released
`MSP430F1122IPWR` and `LT1307CMS8#PBF`, but it held `AP7361C-33ER-13`, `BAT54AT-7-F` and `LM35DT/NOPB`.

Some makers do sell the diodes SS22 to SS310 in SMA. If your list names no maker for one, compare the footprint with the diode you buy.

Versions 0.3.0 and 0.3.1 also took some parts for one whose name is a letter or two shorter: 1N4007W and 1N5819W became diodes with wires,
2N7002W and BAV99W got the larger SOT-23, and PCF8574PW a DIP-16. A normal run holds those by itself.

When such a part is held, pick the right symbol and footprint on ecadlib's page or with `ecadlib review plan.json`, then sync, push or export your
library again. Until then the wrong one stays in it and can still be placed.

**2. Altium symbols with pins on no net.** Some pins, mostly supply and ground pins, could end up with no net in Altium. Their pads
are then not connected on the board. KiCad libraries are not affected.

- **Which parts.** Those made from 35 symbols of KiCad's library, among them TPD4E02B04DQA, TPS3430WDRC, CH334U, MIC5350,
  TPS7A4101DGN, LM76002, LM76003, LM76005, OPA855, OPA858, OPA859, nRF9160 and the memory MT41K256M16. Versions 0.3.0 and 0.3.1
  also did it with 23 more, among them the bare ESP32-S3 chip (not the WROOM module), CH340K and CH32V203C.
  [All 58 symbols with their pins](#altium-symbols-with-pins-on-no-net-made-by-030-to-041).
- **What to do.** A normal run holds such a part too, and names the pins. Build it again with `--refresh`, look at the change and approve
  it (**Approve the update** on ecadlib's page; in a terminal, `ecadlib part status plan.json` shows the change and the command). Then
  sync your Altium library or push to Altium 365 again.

**3. Resistors written `R100` or `R22`, without a part number.** 0.4.1 made 0.1 and 0.22 ohm of them. Many lists mean 100 and 22 ohm. A normal
run holds them too: write `100R` or `0.1R` in your list.

**For all of them**

- **In a design.** Update the part from the library and route it again where its pads or pins have changed. With one of the second kind,
  check that every pin in the list has its net.
- **On a board that is already made.** Compare the part with the table before you solder it, or order the board again. Pads of the second kind
  have no connection unless somebody drew one by hand.
- **In Altium 365, from version 0.3.0 or 0.3.1.** A push does not replace such a part, and ecadlib says so: replace it there by hand.
- **How we know.** We ran the old versions on these parts and read back what they built. The packages and pins are those of the makers'
  documents or of a distributor. What Altium does with a pin of the second kind is what its manual says; nobody has opened an old or a repaired
  part in Altium itself yet. There may be more wrong parts than we know of.

#### New in this version

- **Datasheets without an API key.** Claude Code, Claude Desktop or Codex can read them for ecadlib
  ([how](docs/mcp.md#free-datasheet-reads-your-assistant-reads-them)). ecadlib picks the pages and checks the answers as it
  does those of a paid read.
- **Lists without part numbers.** A chip whose full name stands under Value or Comment is now looked up by that name. A
  connector is released with a note when its line names KiCad's footprint in full.
- **Every line is compared with its part number.** When the value, the size, the voltage or the words of a line belong to
  another part than its number, the part is held and the reason names both.
- **Pads are compared with the maker's drawing.** Pads built from a datasheet are released without you only when a
  separate check confirms them against that drawing or the maker's table of pad sizes. With an AI key, KiCad's and the
  standard footprints are compared with the drawing too, as far as the datasheet has one.
- **Claude Sonnet 5.6 is the default model.** Reading a part's datasheet cost about 23 cents in our runs of December, against
  44 with Claude Opus 5.5; the look at the pads adds about 4 cents (an estimate). A model you picked stays picked.
- Old Excel lists (`.xls`) and lists saved as a web page are read.
- A held part gives one cause and one next step, in the same words on the page, in Altium, in KiCad and from your assistant.
- About 440 repairs.

#### What is different after the update

Update with `pip install -U ecadlib`, or on Windows with the installer from the release page.

- **If you used 0.4.1 with another model than Claude, look at your Anthropic account.** When a Claude key was stored as well, or
  `ANTHROPIC_API_KEY` was set on that computer, ecadlib also searched the web with Claude: once for each part without a datasheet, about
  2 to 4 cents each, with that part's number. With a model on your own computer the price said $0, and nothing limited these searches on
  the ecadlib page and in Altium and KiCad; the same held for a model whose price ecadlib did not know. With OpenAI, Gemini and others
  they stayed within the amount you had agreed to, and the command line stopped at $10 a run. `datasheet/cost.jsonl` in the library's
  folder lists every search with its cost. 0.4.0 did all this only with `web_search = true`. Now ecadlib searches only when Claude is the
  model you picked, and a price of $0 means that nothing is spent.
- **ecadlib no longer asks Claude to fetch private datasheet links.** With Claude as the model, 0.4.1 gave Claude the link of a datasheet
  that it could not download, also one into your own network, to a file in SharePoint, Google Drive or the like, or with a key in it. Now
  only a link that looks public goes there ([which ones do not](docs/bom-and-datasheets.md#private-datasheet-links)). If ecadlib finds no
  other datasheet, the part waits and says to save the PDF in your datasheet folder. An AI assistant you connected yourself
  (`ecadlib mcp`) can still see such a link, in the text that says why the part waits.
- **More parts can wait for you.** A package that only your list names waits until a part search or the part number
  confirms it: a free DigiKey or Mouser key does that. Lines that contradict their part number wait as well, and so do
  resistors written `R100` without a part number and chips whose KiCad symbol contradicts itself about the package.
- **Parts that you released yourself are asked about once more**, because a release by hand needs a reason now: **Release anyway** on
  ecadlib's page, or `ecadlib release-check plan.json --allow PART --reason "why"`.
- **With an AI key, KiCad's and the standard footprints are no longer free:** about 4 cents each for the look at the maker's
  drawing. The ecadlib page, Altium and KiCad show the price and ask first; the command line shows it and goes on.
  `pad_drawing_check = "reads"` under `[datasheet]` leaves these looks out.
- **Two agreeing reads by your own assistant release a part** without you, and its review says so. With
  `agreeing_reads = "hold"` under `[datasheet]` such parts wait for you.
- EasyEDA is asked last. What it draws always waits for you.
- Removed: the command `ecadlib dblib` (use `ecadlib dblib-sync`), the **Build .PcbLib / .SchLib** button, sending crash
  reports automatically, the GitHub, GitLab, Slack and Teams messages of `ecadlib upkeep`, `ecadlib style export-dataset`,
  the browser that ecadlib drove by itself to download datasheets, and the entries for SnapMagic and SamacSys, which never
  looked anything up. Settings files of 0.4.1 still load.
- If you use the ecadlib menu in Altium, close Altium and press **Add to Altium** on the setup page once more: that brings
  the new menu.

#### How far to trust it

*Ready* means that a part passed ecadlib's own checks, not that anybody compared it with its
datasheet. In our last paid test (21 December, 110 parts read live with Claude Sonnet 5.6, before the last changes), 81
parts were right. Four were built wrong, and ecadlib held all four for a person. We also tuned ecadlib on these 110 parts, so
expect less on yours. Compare a part with its datasheet before you build a board with it. [All results](docs/benchmark.md)

### Altium symbols with pins on no net, made by 0.3.0 to 0.4.1

KiCad draws some supply and ground pins on one spot, shows one of them, hides the others and joins them all. ecadlib wrote the
hidden ones into the Altium symbol without a net, so by Altium's manual their pads stay unconnected. 0.4.2 joins them to
the pin that is shown. The names are those of KiCad's library; a small `x` stands for any letter or digit. These parts are
rare: in 585 real parts lists of open-source boards (24,151 parts), three released parts came from such a symbol.
`ecadlib release-check plan.json` names the ones in a library and holds them, without building anything. What to do about
them stands [above](#parts-that-041-or-older-made-look-at-these-first).

Versions 0.3.0, 0.3.1, 0.4.0 and 0.4.1:

| KiCad's symbol | Pins with no net in Altium |
|---|---|
| Amplifier_Operational:ADL5303ACP | GND: 15 |
| Amplifier_Operational:HMC799LP3E | VCC: 12, 14 |
| Amplifier_Operational:LOG114AxRGV | V-: 17 |
| Amplifier_Operational:OPA569DWP | PAD: 21 |
| Amplifier_Operational:OPA855xDSG | V-: 9 |
| Amplifier_Operational:OPA858xDSG | V-: 9 |
| Amplifier_Operational:OPA859xDSG | V-: 9 |
| Battery_Management:BQ29330DBT | VSS: 23 |
| Connector:Conn_ARM_Cortex_Debug_ETM_20 | GND: 5, 15, 17, 19 |
| Driver:MAX4820xUP | GND: 12 |
| Driver_LED:iC-HTG | GND: 25 |
| Interface_USB:CH334U | GND: 12, 28 |
| Interface_USB:CH344Q | GND: 20 |
| Interface_USB:CP2615-xx-xM | GND: 33 |
| MCU_Module:Google_Coral | GND: 2, 3, 6, 9, 12, 15-36, 38-48, 51, 55, 68-75, 79-81, 86-120; VIN: 57-67 |
| MCU_Nordic:nRF9160-SIxA | GND_Shield: 1, 5-9, 11, 14, 17, 21, 27, 31, 36, 41, 44, 47, 50, 52, 56, 60, 62, 63, 65, 66, 68, 69, 72, 74-82, 85, 90, 94, 98 |
| MCU_WCH_RiscV:CH32V30xVxTx | VSS: 27, 49, 74, 99; VDD: 28, 75; VIO: 100 |
| Memory_NVRAM:CY14U256LA-BA | VSS: E6, F4 |
| Memory_NVRAM:CY14V256LA-BA | VSS: E6, F4 |
| Memory_RAM:AS6C1008-xxB | VCC: E1; GND: E6 |
| Memory_RAM:MT41K256M16HA | VDDQ: A8, C1, C9, D2, E9, F1, H2, H9; VSS: A9, B3, G8, J2, J8, M1, M9, P1, P9, T1, T9; VDD: B2, D9, G7, K2, K8, N9, R1, R9; VSSQ: B9, D1, D8, E2, E8, F9, G1, G9 |
| Memory_RAM:MT41K256M16LY | VDDQ: A8, C1, C9, D2, E9, F1, H2, H9; VSS: A9, B3, G8, J2, J8, M1, M9, P1, P9, T1, T9; VDD: B2, D9, G7, K2, K8, N9, R1, R9; VSSQ: B9, D1, D8, E2, E8, F9, G1, G9 |
| Memory_RAM:MT41K256M16TW | VDDQ: A8, C1, C9, D2, E9, F1, H2, H9; VSS: A9, B3, G8, J2, J8, M1, M9, P1, P9, T1, T9; VDD: B2, D9, G7, K2, K8, N9, R1, R9; VSSQ: B9, D1, D8, E2, E8, F9, G1, G9 |
| Oscillator:CVCO55xx | GND: 15, 16 |
| Power_Protection:ESDA6V1BC6 | COM: 5 |
| Power_Protection:TPD4E02B04DQA | G: 8 |
| Power_Supervisor:TPS3430WDRC | GND: 11 |
| RF_Amplifier:SGL0622Z | GND: 9 |
| Regulator_Linear:MIC5350 | GND: 9 |
| Regulator_Linear:TPS7A4101DGN | GND: 9 |
| Regulator_Switching:EA3036CQB | GND1: 13 |
| Regulator_Switching:LM76002 | SW: 2-5 |
| Regulator_Switching:LM76003 | SW: 2-5 |
| Regulator_Switching:LM76005 | SW: 2-5 |
| Switch:SW_MEC_5G | A: 2; B: 4 |

Versions 0.3.0 and 0.3.1 only. In a library of theirs the first run can also hold a few good parts, because these versions did
not store which pins KiCad marks as not connected. Building those again releases them.

| KiCad's symbol | Pins with no net in Altium |
|---|---|
| Driver:MAX4821xUP | GND: 12 |
| Driver_Motor:CP2119L | FO: 6; BO: 8 |
| Driver_Motor:CP3119M | FO: 6; BO: 8 |
| Driver_Motor:DRV8461SPWP | AOUT1: 5; AOUT2: 7; BOUT2: 9; BOUT1: 11; GND: 12, 14, 29 |
| Interface_USB:CH340K | GND: 11 |
| MCU_Espressif:ESP32-S3 | VDDA: 56 |
| MCU_WCH_RiscV:CH32V203CxTx | VSS: 35, 47 |
| MCU_WCH_RiscV:CH32V30xRxTx | VSS: 31, 47, 63; VDD: 48; VIO: 64 |
| Regulator_Linear:TPS78218DDC | GND: 4 |
| Regulator_Linear:TPS78223DDC | GND: 4 |
| Regulator_Linear:TPS78225DDC | GND: 4 |
| Regulator_Linear:TPS78227DDC | GND: 4 |
| Regulator_Linear:TPS78228DDC | GND: 4 |
| Regulator_Linear:TPS78230DDC | GND: 4 |
| Regulator_Linear:TPS78233DDC | GND: 4 |
| Regulator_Linear:TPS78236DDC | GND: 4 |
| Regulator_Switching:AOZ6663DI | GND: 9 |
| Regulator_Switching:AOZ6663DI-01 | GND: 9 |
| Regulator_Switching:LTC3245xDE | EP: 13 |
| Regulator_Switching:LTC3245xMSE | EP: 13 |
| Regulator_Switching:SCT2650STE | GND: 9 |
| Regulator_Switching:TPS51396A | VIN: 3-5; GND: 8, 18, 21 |
| Regulator_Switching:TPS568230 | VIN: 3-5; GND: 8, 18, 21 |

### What changed after 21 December

0.4.2 was first made ready on 21 December, and work went on until its release. Where an entry here says something else than one of
the part below it, this one is right.

#### Added

- More makers' own datasheet links are tried when a part search gave none or a dead one: Nexperia, Diodes, onsemi, ST,
  NXP, Molex, Würth, Bourns, Kingbright, Omron, JST (21 series), Nichicon, Same Sky, Mini-Circuits, Amphenol ICC, GCT,
  Allegro, Espressif and Samtec, and a distributor copy's file name in the
  folder of Diodes, Bourns, JST, Schurter, NDK or Abracon. At most two guesses a maker, each asked for once (no browser,
  no Internet Archive) and never sent to be read unseen. PRIVACY.md and the
  privacy page (version 1.10) name the makers' sites asked this way. A PDF found by such a guess is read only when it names the part
  (not only as the one it replaces), or when it has no text to tell by and the file served is named for the whole part
  number (or the part's JST series). One that prints only the family's number is read last, and held for a person.
- Those guesses use the makers' own file names more often, after a first run on 2,248 real BOM lines met many dead links:
  Nexperia's joint sheets (74HC_HCT595) and logic without its package code, Zener series (BZV55_SER), NXP's LPC groups (LPC111x), Diodes' chips without
  voltage and package (AP2112), onsemi's car versions (SZ, NSV) and bigger reels. NXP's and Nexperia's sites are each asked
  only for the parts they have. Of the 2,029 datasheet links KiCad's symbols give for these four makers, 1,080 are now
  among the guesses (674 before) and none is lost. Whether each link is alive today was not checked.
- `scripts/datasheet_coldstart.py` measures what a new user gets: every part's datasheet downloaded into an empty
  cache, one line a part (which link, what happened, whether the PDF names the part). No model is asked.

#### Security

- **Claude's web search runs only when Claude is the model you picked.** It also ran with another provider, or a model on your
  own computer, whenever a Claude key was stored: once for each part without a datasheet. The part's notes now say why no
  search was made.
- **A yes to $0 spends nothing.** An approved price of $0 was read as "no limit". And where there is no price to show, because no
  open part has a datasheet to read, nothing is bought: an assistant's `datasheet_batch` started searches there without your yes.
  `max_cost_usd = 0` in `ecadlib.toml` still means "no cap".
- **Claude is no longer asked to fetch private datasheet links.** A link ecadlib could not download was given to Claude to fetch, also one into
  your own network, or one that holds a key or a signature. Now only a public link is; a part that has none is held and says to save
  the PDF in your datasheet folder ([which links are private](docs/bom-and-datasheets.md#private-datasheet-links)).
  The Internet Archive is asked by the same rule, so it no longer gets links to files in SharePoint, Google Drive and the like.
  And the house style with AI (`--ai`) leaves out the links and file paths it recognises in your library: a network path (`\\server\sheets\x.pdf`) or a
  link without its `https://` in one of its fields was shown with the example parts.
- Over MCP, a symbol or footprint your assistant picks (`choose_part`) no longer releases a held part: the part is
  built with it and waits until you release it or pick that half yourself, also after a re-run. Any candidate could be
  put on a part never released before, and the part went ready.
- Your assistant's second read can no longer be edited to agree once it was compared and disagreed (the same for a pin
  drawing read). A corrected first read gets one new second read instead.
- A part read from a datasheet PDF your assistant handed over (`put_datasheet`, or a file it saved) waits for you to
  check the PDF, unless ecadlib downloaded it itself from the part's own link or its maker's site.
- One yes on the ecadlib page now starts one call over MCP, also when two calls or two servers use it at the same
  moment (a paid run could start twice). At most 50 requests wait for you in a workspace; after that the assistant is
  told to wait for your answers.
- Your yes to a paid read asked for over MCP names the parts and pays for those only. It used to pay for a read of
  other parts of the same BOM up to the same amount.
- MCP `altium_put_in` asks you on the ecadlib page before it writes your Altium library folder. It wrote the parts
  there first, and Altium's own question came after. The ecadlib menu in Altium works as before.
- MCP `save_rules` asks you on the ecadlib page before it saves a changed BOM column map (`[bom.columns]`): another
  column for the part number could release a held part. The page shows the old and the new columns.
- MCP `save_rules` no longer takes a parameter default that would give every part a datasheet link, a part number or a
  maker, also when a rename in `[parameters.names]` makes it one: that released a part read from the wrong datasheet.
- `[layers]` in `ecadlib.toml` takes only overlay and mechanical layers (KeepOut too for the courtyard). A drawing on
  copper, paste or solder mask is now an error when the file is read; it used to end up in the board.
- The question before an assistant's footprint is saved lists each pad's number and place and every value the footprint
  was made from. A land with its pad numbers turned by one place used to read the same as the right one. A 3D model on
  a network path (`\\host\share`) is refused over MCP.
- MCP `altium_dblib_sync`: a confined server (the default over HTTP) reads and writes a library folder only inside the
  workspace or a `--lib` folder; the question names the Windows folder (`win_dir`) the `.DbLib` will point to; a
  network share there is refused.
- MCP file arguments, and file names inside a project in the workspace, that point to another computer
  (`\\host\share`, `//host/share`) are refused before anything asks for the file: Windows would offer that computer
  your sign-in. A network folder you gave the server yourself (`--workspace`, `--lib`) still works.
- The datasheet's text in `assistant_read` stands between markers made new for each answer, so a line planted in a PDF
  can no longer end the block and read as instructions.
- Two texts said that parts wait for your sign-off when no rule asks for one (the `bom_to_library` prompt and the
  Claude Desktop bundle's description). They now say when a part waits for you.
- The ecadlib dialog in Altium says when your AI assistant built the job that waits (rebuild the menu to get it).
- "Add to Claude Code" on the setup page never runs a `claude` program found in the current folder, only one on PATH.
- The same for a datasheet link in a BOM your assistant uploaded (`upload_bom`): such a link is trusted only when it is on
  the maker's or a distributor's site (not its forum), or a part search or KiCad gives the same one. Otherwise the part waits for you. A
  BOM you upload on the page or give by its path works as before. A table ecadlib
  wrote in the workspace counts as your assistant's too when your assistant runs it as a BOM.
- A datasheet your assistant chose (`put_datasheet`, or a link to the maker's site in a BOM it uploaded) that is headed by
  a sibling part's number waits for you, also when it came from the maker's site.
- A rejection is no longer lost when the part's line leaves the BOM for one run, or the BOM is uploaded under another
  name: it holds the same part (part number and maker) in every BOM of the workspace until the person who rejected it
  approves, and the hold says which BOM's library it was recorded in. In a BOM your assistant uploaded, another maker's
  name or a packing tail (`/NOPB`) does not make it another part. Approvals and releases do not carry over.
- An `approvals.json` in the workspace folder now covers every BOM of the workspace. When a BOM your assistant uploaded
  has no sign-off policy but another BOM of the workspace has one, its parts wait and say how to settle it, so a BOM
  uploaded under a new name no longer goes round the policy. Your own BOMs are not affected.
- A yes to an install, a library sync, an export of held parts or a column map stays good when the call fails midway
  (Altium had the file open): the same call needs no second answer. A yes to a paid run is used up either way.
- Merging duplicates on the page or over MCP (`find_duplicates`) leaves a held part's files alone: pointed at another
  part's file, a part held for its own one (missing, or failing a check) went ready.
- MCP `altium365_push` asks you on the ecadlib page before each real push to Altium 365, showing the workspace, the
  parts it sends and the parts left out. It sends only the parts you saw. It used to push on the assistant's word. The
  ecadlib menu in Altium and the command line work as before.
- Links and file names hidden in a project, plan or library somebody sent you no longer make ecadlib read, copy or
  overwrite your own files: the export or the workspace stops and names the file.
- Python files lying in a project's folder are not run when the Altium or KiCad menu or your assistant starts ecadlib,
  and Claude Code, Codex and Windows' own `cmd.exe` are never looked up in the current folder.
- A datasheet link you did not write into a BOM yourself (from a part search, an assistant, a table ecadlib wrote) is
  refused when it points into your own network, also in the spellings that got past the check before.
- Your Mouser key, your sign-ins and the page's own key are not sent on to another server by a redirect, and the page's key
  goes only to a program that proves it is your own ecadlib. `ecadlib keys` never prints a word that may be the key.
- The commands ecadlib prints for you to copy treat a file or folder name as one word, so a name somebody else gave a
  folder cannot run in your shell.

#### Added

- A held part's datasheet can be read again, whole, by another model (`[datasheet] second_model`, off by default). The
  two reads count as agreeing only when they build the same pads, holes, outline and pins, and neither says it guessed
  something the page does not print. `second_release` decides whether that only shows next to the part or releases it.

#### Changed

- **A list without part numbers gives chips now.** Most KiCad and JLCPCB lists have no part number column: the chip's name
  stands under Value or Comment, and every chip, diode and transistor of them was held (402 of 585 real lists). A Value
  that is a part number written in full (`STM32F103C8T6`, `2N7002`, `AMS1117-3.3`) is now that line's part number, with
  every check a typed one gets, and the review says so. Not a connector's (`J5 | BMP280` is a header for that module), nor
  a number with an x for what is not said (`STM32G474RBTx`) or a name that more than one part has (`AMS1117`, which comes
  in several voltages): those are held as before, the last two with a clearer reason. `[bom.columns] mpn = "Value"` reads
  connectors from that column too, and it stays the Value. A part you released before stays as you released it, unless
  another column of its line gives a longer or another number.
- **The letters a maker puts after a chip's name are read by that maker's own table.** `AP2112K-3.3TRG1`, `W25Q128JVSIQ`,
  `ATmega328P-AU` and `SN65HVD230DR` waited for a look, because KiCad draws the chip without the letters that order it on a
  reel, lead-free, for a temperature, with more flash or in one of its packages. Such a part now comes out ready when the
  letters are on the list for its maker (`ecadlib/order_codes.py`, each row read in the maker's ordering table). Letters on
  no list still wait (`AP7361C-12ER`, whose pins stand the other way round; `ESP32-S3-WROOM-1-N16R8`), and so does a line
  that contradicts what is known of the part: another maker, `5 Volt` beside a 3.3 V regulator, "dual" beside a single
  transistor. The hold says which words do not fit. The part number decides, as it does for a part KiCad has in full: words
  copied from another row are not always noticed. A TVS whose type names its case (SMAJ, SMBJ, SMCJ) no longer waits
  because the line names another maker than KiCad's.
- A line whose other cells name another part than its number is held, whether the number was typed or read: a P-channel
  transistor's symbol on a 2N7002, a DigiKey code of an SS8550 beside an SS8050, `5V` in the description of an
  AMS1117-3.3, a coil described with another value than its number's code, a 2N7002 described as `BSS138` or a CH340G as
  `FT232RL USB UART`. A Zener's voltage is read from every way its number says it (ZMM18, BZX84C12, 1N4742A, MMSZ5242B), and
  `5.0` with no unit counts too. A part of another kind in the description (`3.3 V LDO for ESP32-S3`) or one this part replaces is
  no contradiction: none of 5,876 described lines of the 589 real lists is held for it.
- A plug, socket, pin header or terminal block with no part number is released, with a note to fill the number in, when its
  line names KiCad's footprint whole (`Connector_JST:JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical`), its symbol has the same contacts,
  and nothing the list says of it (any cell of the line, another row with its designator, a heading or a remark) adds to that
  name. The name becomes the description. Any other word holds it and is quoted: `female` on a pin header, `6 pin` on a 1x04,
  `DF3EA-04P-2V` on the footprint of the `-2H`, `BMP280`, a word nobody listed. `[release] mpn = "hold"` holds all of them as before.
- A part without a number keeps its name when its list comes back in another order. Of two connectors called `UART` the name went to
  whichever stood first, so the released one was held as a changed part. Read again in another order, 15 of 585 real lists still move
  a name to another part (60 before).
- A line whose words say another kind of part than its number is held, and the number decides what is drawn. `4.7uF tant` made a
  Murata GRM, a ceramic, a polarized capacitor and released it; so did `electrolytic`, and "ferrite bead" made a bead of a coil.
  Also held: `film` beside a ceramic's number, a ceramic's words beside a tantalum's, `RS485 transceiver` or `op amp` beside a CAN chip
  that KiCad has by its whole name, `dual` beside one transistor, `BSS138W` as the Value of a BSS138, and a diode whose line asks for more volts
  or amperes than its number has (`60V 2A` beside a B240A, which is a 40 V one). A part whose first line gives no footprint is
  compared with the one a later line names. A KiCad netlist (`.net`) is read with the Description typed on the schematic, not the
  symbol library's.
- **A line that says it is another part than its number is held, whatever cell says so.** A stress test changed one cell
  of right lines, and 177 of 488 still came out ready. Held now: `Zener` or `LED` in the description of a 1N4148W and
  `op amp` beside a timer (`ecadlib/part_kinds.py`: which words name which kind of part); an LM339's schematic symbol
  beside the number of an LM393, or a capacitor's on a resistor; `use BSS84`, `P-channel`, `5V version` or `TSSOP` under
  any other column; a comparator on `R7`; a description that is nothing but another part's number. What a part works
  with (`LED driver`, `for ESP32`, `LED ESP32`), the block of the board it is in (`Category: Sensors`), a second choice
  (`or BSS138`), a symbol with the same pins and a name KiCad does not know hold nothing. An LM393 on `R7` used to be
  filed as `RES-SOIC8-LM393DR`. Also held: `N-MOSFET 60V` beside a 30 V transistor, `3A Buck` beside a 1 A converter; a
  chip whose datasheet reading and whose part search print different body sizes (3x3 mm and `16-QFN (4x4)`); and, with
  no part search, a maker's name beside a number that only another maker has (TI and STM32F103C8T6, Molex and
  B2B-PH-K-S). The same goes for the parts lists hold most of: `22k` or `varistor` beside a 10k resistor's number
  (`thermistor NTC` drew a thermistor), `green` beside a red LED, `5 A` beside a 3 A fuse, `16 MHz` beside a 12 MHz
  crystal, `USB`, `XH` or `5.08mm` beside a JST PH connector, a polarized symbol beside a ceramic's number, a resistor
  on `U3`. The words are read in eight languages (`ecadlib/part_words.py`). A numbered resistor described as
  `feedback divider top` gets its symbol now. And a description that belongs to another part: `IC REG LDO 5V SOT-89-3`
  on a capacitor's line or `RES 10K 1% 0603` on a connector's, or nothing but `100nF 50V` on a resistor's
  (`LDO output cap` and `Hall sensor` hold nothing), `14 pin` or `through hole` beside a footprint of 8 surface pads,
  `5V output` beside a 3.3 V regulator, all of them also as a column of their own (`Number of Pins: 14`), and a shop's
  order code with another part's name in it.
- A symbol an assistant picks for a released part no longer replaces the released one when the line says another kind of part
  (an LED's on `RES 10K`): it waits as a change that says so, and approving it answers that.
- `Désignation` beside a column of values is read as the description, and a German `Bauteil` column of `R1, R2` as the designators.
- A resistor, capacitor or coil without a part number is filed with the ratings its list gives in columns of their own: `4u7` beside
  Dielectric X7R, Tolerance 10% and Voltage 16V was `CAP 4.7uF 0603`, and nobody could tell from the library which one to buy. Two
  lines of one part that say two ratings are held, and so is one line that does (16V in the description, 25V under Voltage, or `16V
  ceramic 25V` in one cell). A released one whose rating changes waits for approval, also when the list gave none for a run in between.
- An update no longer holds a released part because ecadlib now reads more of its line (an LCSC number beside an unchanged
  part number, `1nF` for `1n`), because of a word for the circuit in a resistor's or a capacitor's description
  (`USB-C configuration resistor`, `feedback divider top`; `LDO` alone still holds it, and so does `divider module`), or
  because a maker has two names (Royal Ohm / Uni-Royal). A part that kept its name when its value was typed another way keeps
  it on every later run.
- Two lines that went out wrong are held: a 1N4001 (50 V) beside `1000V 1A`, and a coil's part number beside `ferrite bead`, which was
  drawn as a bead.
- More resistors whose Value is a plain number are read as ohms. A price or stock column (`Unit Price (USD)`) no longer
  stops it, a part number that says the same resistance settles it, `220R`, `49.9` and `22` on other lines count as much
  as `10k` does, and an odd value (`400`) no longer makes the whole list one of chip codes; `472` still does. Where
  `220` stays open, the reason now says so: 220 ohm, or 22 ohm by the code printed on the part; write 220R or 22R.
- **A resistor written `R100` waits when its line has no part number.** On a part the R is the decimal point (0.1 ohm), but lists write 100 ohm so
  too. It went out as 0.1 ohm, and in the two real lists that also say which part it is, `R22`, `R100` and `R150` mean 22, 100 and 150 ohm. The hold
  names both values: write `100R` or `0.1R`. It is seen behind a size or a tolerance too (`1% R100`). `R010` and `0R1` read one way and go out as
  before, and beside a part number the number decides. **0.4.1 released such parts:** the next run of the list, or `ecadlib release-check`, holds the
  ones in your library.
- `ATMEGA328P` beside the part number ATMEGA8-16AU is held, and so is an ATMEGA32U4 described as `ATMEGA8 microcontroller`: a chip's
  name with one digit was not compared with the part number.
- **A chip waits when KiCad contradicts itself about its package.** 103 of KiCad's 18,186 symbols that name a footprint describe another package in
  their own words, and either of the two can be the wrong one: Si8663BD-B-IS names the narrow SOIC-16 and says SOIC-16W (it is wide), BAT54S names
  SOT-23 and says SOT-323 (it is SOT-23). Such a part goes out only when the list, the part search, the part number or the maker's datasheet says
  which of the two it is and names no other. A word that fits both settles nothing (`TQFP-100` is 12 and 14 mm wide), nor does KiCad's own footprint
  name in the list, which comes from the same symbol. **0.4.1 released these 31 on a wrong footprint, with a part search key and without one:**
  MSP430G2111IN14, G2121IN14, G2131IN14, G2211IN14, G2221IN14 and G2231IN14 (a DIP on a TSSOP), MSP430F1122IPW, F1132IPW, F1122IDW and F1132IDW (20
  leads on 28 pads), MSP430F1101AIDGV, F1111AIDGV, F1121AIDGV, F2101IDGV, F2111IDGV, F2121IDGV and F2131IDGV (0.4 mm pitch on 0.65 mm),
  PIC18F96J60-I/PF, PIC18F96J65-I/PF, PIC18F97J60-I/PF, LT1307CMS8, LT1307BCMS8, Si8663BD-B-IS, Si8663BD-AS, TMC2224-LA, PC3H4, PC3H4A, and 1N5711UR,
  1N5712UR, 1N6857UR and 1N6858UR (DO-213AA on the larger MELF). A part you already released stays as it is; run the list with `--refresh PART` to
  have it asked about.
- **A footprint cell that counts other leads, or gives another body width, no longer confirms a footprint:** `SOIC-14L`, `14-lead SOIC` or `SOIC-16
  7.5mm` beside the 3.9 mm SOIC-8 or SOIC-16. Only the bare count (`SOIC-14`) was read, so a letter or a word behind it let the part out.
- **A line of the parts list is checked against its part number, field by field.** Value, chip size, voltage, tolerance and
  dielectric are read from the maker's own order code and from the part search, and a part that is worse than its line (a
  6.3 V capacitor for "50V") or is another part is held with both sides named. So is a line whose words say the opposite of
  its part ("N-channel" on a P-channel MOSFET, "Zener 3V3" on a 5.1 V one, "common anode" on a common cathode pair). The
  designator's name makes no difference (CIN1, RSENSE1, "C7 to C9"): before, such a line was neither compared nor filled in
  from its part number.
- The LCSC number of a line is looked up on every line. One that is another part holds the line and is named; nothing of
  that other part's listing is used.
- A value that cannot be read for certain holds its line: several values in one cell, one designator on two lines with
  different values, a value still marked open ("TBD", "10k??"), a comma or a point that reads two ways. Words and marks in
  the part number column ("Fuse", "D_Zener", "1206", "same") are no part number.
- KiCad schematics and Altium projects get every check a CSV gets, and a sheet they name on a network path is not opened.
- A land is compared with what the line, the listing and the part number say about the package, also when it comes from your
  own library or from a datasheet read. An array, a four-terminal part or a side-looking LED never gets a plain two-pad
  land. A diode, LED or polarised capacitor whose land does not say which end pad 1 is waits for a person, and one built
  the wrong way round is held whatever its footprint is called.
- When you correct the BOM line of a released part, the released part is held as the old line's, and its files stay as they
  are until you approve or reject the new one (docs/change-control.md). A finished part is built again when its
  description, its maker or the item in your own library changed.
- A pad edit made by hand belongs to the read of the datasheet it was made on. After another read it is not used, and the
  part says so.
- **The docs say what the code does.** README, docs/benchmark.md and docs/librarian.md give the release rule as it is (by
  default two agreeing reads of one datasheet by your own assistant can release a part, marked so in its review), what
  the 328 of 331 measures and what is only a note. The setup page says what checking a BOM sends and how to switch it off.
- **The website shows what really happens.** The front page now has the numbers of the 21 December live run (81 of 110
  parts right, 4 built wrong and held, nearly every part a model draws waiting for a person) and of the replay of a
  998-line BOM (822 ready), what a datasheet read cost in the December runs (44 cents a part with Claude Opus 5.5, 23
  with Sonnet 5.6) and the order ecadlib looks for parts in. The Altium and KiCad walkthrough shows ecadlib's own words,
  the price, the hold and the release by a person. [docs/benchmark.md](docs/benchmark.md) lists every miss of both live
  runs, and neither the front page nor the README gives the internal test's 95 of 110 any more. The privacy page and
  PRIVACY.md (version 1.7) name the web search used for the pin-out file of a ball-grid part, and the opt-in crash
  reports that only version 0.4.1 has.
- A package only the BOM names is no longer held when a row of the part's own datasheet lists that very part number (or it with
  more ordering code behind it) with the package built, lead count included. A body size may also come from the sheet's own line
  for the same package code and lead count, or be left out where KiCad has a single land of that name. Everything else keeps the
  part held: a sibling's row, a sheet that names one package only, a sentence, an exposed pad or width the row leaves open,
  another package named for the part, another part's number or words like "replaces" on the same line, and any word beside the
  package's name that ecadlib does not know ("SMA, flat leads", "SOIC-8 EIAJ").
- **The website's opening animation is 30 % shorter**: 6 screens of scrolling on a laptop, not 8.5. The first and last
  screen and the moves between the beats lost the most, the six steps about a fifth.
- **The website says it in fewer words, and describes this version.** The front page has about 990 words (it had 1,650), the guide to
  the distributor keys 520 (1,030), the privacy page 1,490 (1,900), in larger letters. House style, file formats and upkeep are one
  short section; the details are in `docs/`. A 50-line BOM costs about $3.60 with Claude Sonnet 5.6, the default, with the look that
  compares pads with the maker's drawing (it was $4.40, with Opus 5.5 and without that look). The walkthrough shows the new price
  and what the part's reads really cost, $0.23. A part drawn wholly by AI "usually" waits for a person; the page said "nearly always"
  of every part that AI touched. Beside the 998-line replay stands what 1,434 real lists gave that ecadlib was not tuned on: 33%
  ready. The privacy page (version 1.11) lists who gets what, and PRIVACY.md has every detail. New in both: what is sent to compare a
  finished part's pads and pins with the maker's drawings, also for parts from KiCad's library, and that the Edge or Chrome on
  your computer was only driven up to version 0.4.1. They no longer name SnapMagic and SamacSys, which never got anything.
- **The privacy texts say what they had left out.** When you let AI write your house style guide (`--ai`, or its box on the ecadlib
  page), names, descriptions and parameters of parts from your own library are sent to it. For a line without a part number, the part
  searches and the AI get the name in its Value, the part searches also the one in its library reference. The link of a datasheet that ecadlib cannot
  download goes to Claude, which tries to fetch it; up to 0.4.1 also a private one: into your own network, to a file in SharePoint,
  Google Drive or the like, or with a key or a signature in it. And the price shown before a paid step leaves out Claude's web searches
  for missing datasheets and the reads of what they find; the pages on cost say so too. New tests ask for words in both texts for every
  request to an AI model, and hold the program to the links that the texts call private.
- **The advice on a held part works, and is the same everywhere.** The page, the release check, `ecadlib review`, your
  assistant and the Altium and KiCad windows now give one cause and one next step for a hold, in the same words. A
  column of values read as part numbers, an order number, a cell that holds the whole line and a package KiCad has under
  a near name each get their own sentence. "Release it anyway" is offered only where that is a right answer: not for a
  part without a symbol or footprint, nor where pins and pads do not match.
- With "No AI" set in ecadlib's settings no folder and no assistant's tool asks for paid reads any more; a folder whose
  `ecadlib.toml` had no `[ai]` section did.
- The last traces of the shared store of checked parts are gone. `[store]` in `ecadlib.toml`, or `"store"` in
  `[sources] order`, is refused like any unknown name. No release ever had the store.
- The accuracy gate fails when a part that was held is now released, not only when a right part goes wrong, and the
  scoreboard builds 22 made-up wrong parts and fails when one is released. Every reason that can hold a part has a test
  with a good part that has just that wrong, or says which other test covers it.
- **A held part leaves by no way.** The files of a librarian run leave only through the run's own `plan.json`, in every
  command, on the page and over MCP. `altium-pkg` on a run's folder or its `models/` packs that plan: held parts stay out
  and are listed with the reason. `altium365 plan --models` is for your own libraries; on a run it names the push command.
  Library files ecadlib wrote that no run vouches for (older plans, copies) are held until you release the part by name:
  `ecadlib release-check PLAN --allow PART --reason "why"`. An Altium 365 release needs a librarian run for the BOM.
  `kicad-pcm` names the parts it leaves out and writes no empty package.
- A part that is in Altium 365 and fails the release check now gets nothing there any more, no parameter update either,
  and the push says that the version released before is still there. `ecadlib review` also names ready parts that fail
  the check as it is now, and parts that wait for sign-off.
- **`dblib-sync` changes only its own cells in the parts workbook.** Your sheets, columns, notes, pictures, formulas and
  labels stay as they are (the whole workbook used to be written anew). A part that changes category takes your cells
  along, and a dated copy is kept before text of yours is written over.
- A part that was delivered and is held now is named by every sync and package, with what to do about the copy that is
  still in the library.
- Libraries from older versions sync again. A part whose Altium copper an older version drew wrongly is held, with the
  commands that renew it.
- **Finished pads are compared with the maker's own drawing before a part is released.** This covers pads built from a
  datasheet read and KiCad footprints that were picked by their name. A separate look at the datasheet's drawing pages,
  which is not told what was built, copies the printed dimensions, and ecadlib compares them with the pads in code. Two
  reads that made the same mistake used to agree with each other and release the part.
  - Pads built from a read are released only when they are the maker's printed copper, or when every lead of the maker's
    drawing lies on its pad and no printed land says otherwise. Otherwise the part waits.
  - A KiCad footprint waits when a lead misses its pad, or when the number of pads or the thermal pad is not the maker's.
    When there is nothing to compare, it is released as before with a warning that says so.
  - A read whose pads were the only open question is released when the drawing says it is this part's and gives exactly
    those pads.
  - It costs one more AI look for each such part. `pad_drawing_check = "off"` under `[datasheet]` turns it off.
  - The look also says whether every pad of the maker's land is a plain rectangle or circle. A land with a cut-out, a notch
    or a cut corner is not taken as proof for plain pads of the same size.
  - The look also copies the pad numbers the drawings print. Pads built from a read wait when a printed number sits on
    another pad, and pads a read listed one by one also wait when the drawing prints too few numbers to check them. In a
    ball grid the balls inside are settled by the letters and numbers round them, or by the labels along its sides.
  - Where a datasheet draws one package in several sizes (a 14-pin and a 20-pin SOIC), the look gets the pages of the
    size that is built.
  - Footprints from the built-in table of standard packages (SOT-23, SOIC-8, SMA) are compared too, by the rule for KiCad
    footprints.
  - Two false alarms are gone from that comparison: a SOT-23-5 whose pitch the maker prints only as a range, and
    packages with a metal tab opposite one row of leads (SOT-223, DPAK, LFPAK56). For pads built from a read of the
    datasheet the tab's length is not compared, so those still wait.
  - A pitch printed only as a range (0.55 to 0.75 mm) now has to contain the footprint's own pitch, so a smaller
    package no longer passes on a larger one's pads (SC-70-5 on a SOT-23-5).
  - A pad a little larger than a size the maker prints as a minimum no longer counts as wrong (0.3 mm, or 2 % of a large
    size); it proves nothing either.
  - A bare locating hole is no longer counted as a pad. Pads built from a read that has such holes wait, because where
    the holes go is not compared.
  - Two rows of pads that stand shifted along each other are no longer proved by the leads alone: each row was only
    compared about its own middle. Where a row lacks a pin, only the maker's land drawing proves
    the pads: no printed number says which place is empty.
  - A thermal pad the maker draws in several pieces of copper is not one solid pad: a part whose footprint has another
    number of pieces is held, KiCad's footprints too. The nine squares of KiCad's own ESP32 modules count as one pad now.
  - The looks at library footprints can be left out: a box beside the price on the ecadlib page, `looks` over MCP, and
    `pad_drawing_check = "reads"` as the default for every run. Those parts stay ready with the note that nothing was compared.
  - When the AI service gives no answer, or the cost cap is used up, a KiCad part stays ready with its warning and the look
    is offered again. A module's edge terminals may have a longer pad than a lead's, so good KiCad pads are no longer held.
  - A read you approve in the app, or send with `ecadlib datasheet batch`, needs the drawing as well. Such a part now also
    gets the checks a normal run ends with (a package only the BOM names, clashes with the BOM line, KiCad's symbol
    against the pin table); until now it was released without them. A plan made by an older version is held until you
    run the BOM again; the paid read is kept.
  - With an AI key set, a part whose footprint comes from KiCad's library is no longer free: one paid look compares it
    with the maker's drawing. The page, Altium, KiCad and `ecadlib datasheet estimate` show the price of these looks
    first and buy them only after your yes; `ecadlib librarian` prints it before the first look and keeps to the cost cap.
    They come after the parts to read, with what the cap has left. Without a key such parts are released as before,
    with the warning.
  - `ecadlib eval run` records the look and replays it. A recording made before has none, so its parts built from a read
    are held in a replay with their PDF on hand; `pad_drawing_check = "off"` scores them as before.
  - Not covered: chip sizes (0402, 0603), and leads that go through the board.
- **Claude Sonnet 5.6 is the default model** (Claude Opus 5.5 before), for datasheet reads, second reads, the looks at
  the maker's drawing, the visual check and as the first choice on the setup page (OpenRouter's list too). It costs half as much, and the price
  shown before a read is Sonnet's. A model you picked stays picked. Answers Opus gave while it was the default are still
  used and not paid for again. If you set `second_model = "claude-sonnet-5-6"`, set it to `"claude-opus-5-5"`: the second
  model has to be another one than the first read's. Sonnet named under `[datasheet]` (as in a saved copy of
  `ecadlib rules show`) wins over an `[ai]` model of Claude's, and is ignored for any other provider: name that one's
  model under `[ai]`.

#### Removed

- ecadlib no longer drives a browser by remote control to download a datasheet. Playwright, the package behind it, was
  167 MB of the install (364 MB before, 198 MB now, on Linux with Python 3.13) and got 1 of the 71 datasheets of the
  October benchmark run and 2 in the December one. A link that the two lighter ways are refused for goes on to the
  Internet Archive, the web search and your own browser, as before. The word `browser` in an old
  `[datasheet] download` list or in `ECADLIB_DOWNLOAD` is ignored, with a note, and `ECADLIB_BROWSER` does nothing.
- The **Build .PcbLib / .SchLib** button on the page, and the MCP tool `build_altium_models`. They converted a BOM's
  footprints from your KiCad libraries and wrote two generic symbols, with no check. **Fill the library** builds the
  same files, checks them, and **Export DbLib** or Altium 365 takes them from there. Files the button made stay where
  they are (`altium_models/` in the workspace).
- The part sources `snapmagic` and `samacsys`. Neither has a public API, and ecadlib never had a lookup behind them: a
  key you set for one did nothing but add a note to each line. An old `[providers] order`, `--providers` list or
  `library.lock.json` that names one beside other sources skips it, with a note.
- `ecadlib style export-dataset`, which wrote your library as training data for a model of your own.

#### Fixed

- An SMD can's name (CP_Elec_8x6.2) is its diameter and height, not a body's length and width: a read whose square
  base fits that can is no longer refused for it (Panasonic EEE-FK1C221P). A can of another size, or with no height
  read, is refused as before.
- A two-pad part whose maker prints pads wider than its terminals (Bourns SRP7030: 3.5 mm pads for 2.1 mm terminals)
  is no longer held for that width when its one land and its one package drawing stand on the same page, the pads are
  that land's and are at most twice as wide as the terminal.
- A capacitor whose land table's own row gave the pads is also released when the separate look at the drawing copied the
  whole table and could not say which row is this part's (Panasonic EEE-FK1C221P): the land it copied under that row's
  label has to be these very pads.
- Which of a TI datasheet's package drawings is the part's is read from its orderable parts' table ("VSSOP (DGK) | 8"
  and the drawing titled DGK0008A) when the look at the drawings could not tell (LM75AIMM/NOPB). A drawing without
  such a title, two codes for one part, or another number of pads leave it as it was.
- A Phoenix Contact terminal block whose hole plan is drawn with a broken row has its holes counted by the sheet's own
  product data (positions, one row, one pin a potential, pitch and hole), when the plan prints the same pitch and hole
  (1729128).
- A symbol file taken from KiCad by a near name carries the part's own description where the parts list or the part search
  gives one, not KiCad's text about the sister part (MAX485ESA+ said "±15kV ESD protection", which is the MAX485E's).
- Of several pinout pages, those whose figures are captioned for other devices alone ('Figure 2. MAX488/MAX490 Pin
  Configuration') no longer object to the one page captioned for the part. A drawing taken by its caption, or by its pad's
  label alone, does not confirm a symbol that leaves out an active-low mark the PDF's words ask for.
- The exposed pad's net may be printed as its label in the middle of the pinout drawing ('PADDLE GROUND (ON BOTTOM OF
  CHIP)', KSZ8081): only when nothing else but the part's name stands there.
- A pinout drawing captioned with the part's own package confirms KiCad's symbol though the page also draws another
  package's outline, captioned as such (MAX485: DIP/SO beside uMAX), or prints the names in a block diagram (IR2104).
  An outline no caption names still objects.
- A pin table with a column per package whose columns give the same numbers (TI's LM1117: TO-252, WSON, SOT-223, TO-263)
  is read in the column headed for the part's own package; it was held as 'headed for another package'. A tab that column
  numbers as one more lead (SOT-223: VOUT 2, 4) has to be on the pin the land has its tab on.
- A pin name with an active-low mark on its second function only ("DOUT//RDY") is compared as printed. A mark on a name with
  a sign or brackets ("/-In", "/REFIN1(+)", "/DO (IO1)") counts as one: a bar that the sheet does not print was confirmed.
- A pin table's exposed pad with a dash for its number and the words "DRB package only" no longer holds a part in another
  package. A symbol that has such a pad all the same, or any pad under a SOT-23, SC-70 or SOT-5xx, is held.
- A symbol without an exposed pad is held when the leads agree with a drawing or a list and the sheet's ruled pin table has
  a row for the pad.
- A pinout drawing beside another one: a label in several words ("HOLD# or RESET# (IO3)") belongs to the pin its near end
  stands at, not to one of the next drawing that its last word is closer to.
- A pinout drawing that prints a dot or a triangle where pin 1's number would stand, and 2 to the last, is read, when it says
  top or bottom view and the numbers run round it that way. Names in a block diagram do not doubt the page's one drawing
  captioned for the part's five-lead package.
- A pinout drawing that leaves the exposed pad out no longer holds a part whose pin table, on another page, has the pad.
- Values as people write them are read: "10 kOm", "1 Meg", "5.1 kR", "100 nanofarad", "0,1uF", "10'000", and a unit that stands
  in the column's heading. So are the BOM KiCad's PCB editor writes, the lists of EAGLE and KiBoM, Markdown tables, a table
  below a page of notes, and a second table on one sheet.
- A run says which column it read as what.
- A part number two makers use for different packages, and an LCSC number, no longer bring in the wrong listing. An answer
  of a part search that was cut off is not kept for a week any more, and a search that fails takes back nothing an earlier
  answer said: neither a hold nor a release.
- "A package only this BOM names" and the listing's package, value and maker are asked on the page's "Generate missing" and
  after a batch of datasheet reads too, not only in the librarian's own run.
- An approved change, and a symbol or footprint you picked, stay released on the next run; they used to be asked again. Two
  approvers see the same question.
- LCSC numbers are now read under the titles people use for them ("Supplier Part", "JLCPCB #", "Distributor code",
  "id"). A list whose numbers were skipped before gets them, and a column "JLCPCB Price" is no longer taken for one.
- A part number cell that holds only a body size ("D5.0mm", "6.3x7.7"), a case ("3216-18", "HC49") or an outline is no
  part number any more: the part is held as one with no number.
- A part weaker than its line asks for is held whatever the column is called: "50V" under "Vdc", "Vmax", "Spannung",
  "Spec" or in a comment ("must be 50V"), "10uF 50WV" and "10u 50" in the Value, "X7R" in any column.
- Power is compared too: "1W" on a part number that is a 0.1 W resistor is held, and so is a chip resistor asked for
  more watts than its size is sold with ("10k 5W" on an 0603).
- A second column for the package ("Package", "Size", "Case") that names another size or package than the footprint
  holds the part. Metric codes are read as metric when the title says so. Correct the cell and the next run releases
  the part.
- A line with no part number is held when any of its columns says the part is an array, a network, a PTC, an NTC, a
  trimmer or a tantalum, also in German, French, Spanish and Italian, or holds a tantalum's part number. "see resistor
  array R5" in the remarks holds nothing.
- "10k 3950K", "10k multiturn", "Gold cap" and "TaCap" are no plain chips any more: held.
- A Value with a question mark ("10k?") is held as not decided. When every resistor of a list has one, it is a lost
  ohm sign and is taken off.
- "DNP" beside a value ("100n DNP"), a star ("44uF*", "*Samsung") and a maker called "unknown" or "n.a." no longer end
  up in the finished part. Such parts lose the mark in their name: "RES-0603-10kDNP" is now "RES-0603-10k".
- A part number cell that names two different transistors, diodes or regulators ("MMBT3904, MMBT3906", "AMS1117-3.3 /
  AMS1117-5.0", "2N7002, BSS84") is held and both numbers are named. Before, the first one was built for every place
  on the line. True second choices ("MMBT3904LT1G / MMBT3904-7-F") stay as they were.
- A resistor, capacitor or coil is now held when a value code stands in its part number and no usual reading of it is
  the line's Value: 47uH with SRN4018-100M (10 uH), 1k with RNCP0603FTD10K0. Both values are named. A number with no
  value code in it (Würth 885012206071) keeps the note it had.
- A fuse's, coil's or LED's part number on a line of resistors or capacitors is held: 1 ohm on R1 with Littelfuse's
  0467001.NR.
- More resistor numbers are read whole, with size and tolerance: Stackpole RNCP / RNCF, TE CPF, Fojan FRC, Walsin WR,
  UNI-ROYAL's other rows and Panasonic's ERJ-PB / ERJ-S and ERA-V.
- Chip series that are never a plain two-pad part are held on a two-pad land by their part number alone, also when the
  shop's text names only the size or there is no shop text: four-terminal shunts (Vishay WSK, Ohmite LVK),
  wide-terminal resistors (ROHM LTR, Susumu PRL), resistor arrays (CAY16, EXB, YC164, 4D03 ...), feed-through and wide
  capacitors (Murata NFM, LLL) and common-mode filters (ACM, DLW). Plain shunts (WSL, WSLP, PMR) are not touched.
- A thermistor or ferrite bead whose Value or description says other ohms than its part number is held (100k with
  NCP18XH103F03RB, a 10k one; 220 ohm with BLM18PG121SN1D, 120 ohm), and so is a TVS diode of a lower voltage than the
  line names ("TVS 24V" with SMAJ12A).
- A short description that is another part of the same family is held: "AMS1117-5.0 regulator" on AMS1117-3.3,
  "MMBT3906" on MMBT3904. "Replaces ...", "compatible with ..." and the like are read as such.
- The value a distributor's own number says in clear is compared with the line's Value on resistors: DigiKey's
  311-10.0KHRCT-ND, P10.0KHCT-ND, 541- and RHM numbers and Mouser's 71-CRCW0402-10K-E3 (all 10k) beside a Value of 47R
  hold the line. A number that agrees, or that says nothing, changes nothing.
- A distributor's number is now also compared when the line has a part number of its own: 47R with RC0603FR-0747RL and
  DigiKey's 311-10.0KHRCT-ND (10k) is held.
- A capacitor of 1 mF or more on an 0805 or smaller is held ("Value 1mF reads as 1000uF, which no 0805 capacitor
  has"): mF is almost always a slip for uF or nF there.
- Descriptions that write the unit out are compared with the Value: "10 KILO OHM", "1 Meg", "0.47 microfarad", "4.7
  MFD", and the code in "CAP CER 104 50V" (100 nF).
- A part is held when the datasheet reader itself says that the sheet is another part's, that the package is unclear,
  or that pads or pins were guessed or unreadable, also in its own words ("not printed, so I chose 1.6 mm", "went with the
  24-lead one"). The hold quotes the reader's sentence.
- A footprint without a thermal pad or tab is held when the datasheet read's own package name, the BOM's footprint or
  the part search ("Exposed Pad", "PowerPAD", "-EP", "(5 Leads + Tab)") names one.
- Another part's datasheet that only compares itself with yours ("Replaces XYZ99", "Similar parts: ...") is no longer
  taken for your part's own: the part is held and the sentence is quoted.
- Pins that agree only with another package's pin table (headed "DCK PACKAGE" or "reverse pinout", or on a page that
  names only another package) no longer release a part, and the hold quotes the heading. A table headed with the
  package code in the part's own number (DRV, RGT) is no longer refused.
- When both datasheet reads give the same wrong pads, the numbers printed in the datasheet's land drawing now hold the
  part. The hold names both numbers.
- LEDs, diodes and polarized capacitors whose pads come from the datasheet's pad table now get the polarity mark at
  pad 1, and are released when pad 1 is the cathode (or the + of a capacitor). Reversed ones stay held.
- When two KiCad footprints with different pads carry the same part number, the shorter name is no longer taken
  without a look: the part is held and both footprints are named.
- A footprint from your own library is now compared with the package the line names: when its pads are another size,
  pitch or number, the part is held and the line says both ("the land built is MYRES (your own: 2 pads 1.02 mm apart,
  0.64 mm wide) but the part number names 0603"). The name of your footprint is not trusted alone. Where ecadlib has
  nothing to compare with, one review line says so.
- A diode or LED with a symbol and a footprint of your own is held when the symbol's pin 1 is the anode and the
  footprint draws the cathode bar at pad 1. When the footprint shows no mark, a review line says that the direction
  was not checked.
- An assistant can no longer set a default field, or shorten the list of required fields, without asking you. A
  default is not written on a part whose line, listing or part number says another value ("50V" on a 16 V capacitor);
  a note says so.
- If your rules do not require a part number, a diode, connector, crystal or IC known by its value alone is asked for
  its package. Resistors, capacitors and inductors go as before.
- A released part that gets another library's symbol, or the symbol of another kind of part (a resistor's for a
  capacitor's), waits for your approval. A symbol that is only renamed or redrawn still passes.
- Two exchanged balls are now found on small ball grids too (2x3, 3x2, 3x3 without its centre, a 4x4 ring).
- `dblib-sync`, `altium-pkg` and `release-check` end with the number of ready parts whose Altium library has less
  solder paste than KiCad's (libraries built before 2026-12-21), and how to build them again.
- `fp-edit same-net` refuses a pad that does not exist, and pads joined before a rename follow it. When an assistant
  asks for both, you can allow them in either order: before, with the rename allowed first, the other named pads that
  were gone, was saved and did nothing.
- `parity pair`, `export-parts`, `part show` and `part status` say what is wrong with a damaged file instead of
  "internal error" or "no held changes".
- The Altium menu starts Windows' own programs with their full path. Run `ecadlib altium-menu build` again to get it.
- A column of the parts list whose title is in Chinese, Japanese or Russian letters is read by the checks like any other
  ("类型" Tantalum, "耐压" 50V on a 16 V capacitor). Before, it was dropped and nothing said so.
- When no title names the Value column, it is found by its cells: a `Name`, `PartType` or `Resistance` column in which
  most resistor, capacitor and coil lines hold a value. Before, a wrong value there was compared with nothing.
- A line whose own cells name two values or two sizes is held: 10k under Value and 100k under `Resistance`, `100k 1%` under
  `Spec`, 0805 under `Body` on a 0603 footprint. A maximum, a total, a calculated or an old value is no second value.
- Columns called `Details`, `Specification`, `Parameters` or `Attributes` are read for watts, volts, tolerance and dielectric.
  A lead time ("12W"), a stock or the board's supply voltage is no rating of the part, and "½W" is read.
- A bare number that ends in 0 is ohms: `220` with a number that is 22 ohm (its code is 220) is held. `103` and `472` stay
  codes.
- The usual power of Walsin WR, Fojan FRC and UNI-ROYAL S chips is known: a line that asks for 1/4 W on a 0.1 W part is
  held. The power is also compared when the number is a distributor's.
- A capacitor above the largest value its chip size is sold with is held: 22 uF on an 0201, 10 uF on KiCad's
  `C_01005_0402Metric` (a metric 0402 is not an imperial one), 100 uF on an 0402.
- A regulator or Zener whose number says its voltage is compared with the volts its Value names: 3.3V with AMS1117-5.0,
  1117-5.0 with AMS1117-3.3, 5V1 with BZT52C3V3. So are a fuse's amperes and a crystal's megahertz with the part search's listing.
- The short name of a sister part is another part: 7805 with AMS1117-5.0, 3906 with MMBT3904, BAT54 with BAT54A and 2N7002DW
  with 2N7002 are held. Their pins are not the same.
- A list may have a column for each kind of value (`Resistance (kOhm)`, `Capacitance (uF)`, `Inductance`). Before, only one of
  them was read, and none when the unit stood in the title: the other parts had no value, and 0.1 under `Capacitance (uF)`
  beside a 10 nF part number went out.
- A part is built from its own BOM lines only. Before, its line was looked for by value in the whole BOM. A 10uF line without
  a footprint took the 0603 footprint of another 10uF line and was released on it. In a BOM without a Value column no line was
  found at all, so a word like `tantalum` in another column was never read.
- Every line of a part is compared with it, not only the first. When two lines are one 0603 part and the second one says
  "CAP 1uF 0805", the part is held and the message names the line ("BOM line C2").
- After an update, a part that an older version released on another line's footprint is held, with the reason.
- The page that lists the parts a saved footprint would be used for goes by each part's own line.
- `Q-ty` and `Q'ty` are read as the quantity, and `~` (KiCad's empty datasheet) as an empty cell. Parts were held as "described
  differently" because of them.
- A value read from a description keeps its watts: "SMD RES 10K-1%-1/16W" gives 10K-1%-1/16W. Before, it gave 10K-1%-1.
- A description that names another part of the board ("same part as R18/R19", "CH2 shunt (as R2)") is not read as 0.18 or 0.2 ohm.
- 10nH on a coil whose number says 10 uH is held (SRN4018-100M). So is a mounting hole, fiducial or test point whose Value
  names another size than its footprint: M3 on `MountingHole_2.2mm_M2`.
- `NC` behind a resistor's, capacitor's or coil's value ("10uF / 25V NC") is no part of the value.
- A TO-92 part is held on the straight-lead footprint when its description says "formed leads", not only when its case does.
- When KiCad drew a three-pin symbol after one maker's part and yours is another's, a review line says that nothing compared
  the pin order.
- `ecadlib footprint gen` and the web preview build the pads from a printed outer span or inner gap. Before, they drew standard
  pads and said nothing. A land with a number missing now gets a warning.
- The pin-1 mark points at pad 1 when the leads are on the right and the tab is on the left. Before, it lay on pad 2 and the
  part was held.
- `ecadlib` alone lists the commands in eight groups, with `ecadlib librarian` near the top.
- The power of the precision resistors Panasonic ERA, TE CPF and Stackpole RNCF (0402 and 0603) is known from the makers'
  tables: `10k 1/4W` with ERA-3AEB103V, a 0.1 W part, is held.
- Another maker's part with the same digits is another part: a sheet of the ZZ8002 that says "replaces XAM8002" is not the
  XAM8002's. A sheet that covers the part's own family ("SS32 THRU SS320", "ATtiny1614/1616/1617") is its own again.
- ESOP-8, HSOP-8 and "with thermal pad" ask for the thermal pad, and "without exposed pad" does not.
- More of the datasheet reader's own doubts hold the part ("I could not find the part in this document", "may be mirrored").
- Your own footprint is compared with the line on every run, also when it was picked by hand and in libraries built
  before. Another package of the same pitch is found (MSOP-10 pads on a 10-pin DFN), and SMA, SMB, SMC and SOT-89
  footprints drawn the makers' way are no longer refused.
- An assistant can no longer turn an allowed default into a rating by giving its field another name.
- No longer held: "RC network" or "LED array" in a note about the circuit, a stated second choice for one transistor
  ("MMBT2222A or MMBT3904"), SOT-23 as the family name beside a SOT-23-5 footprint, a crystal's size code, NXP's outline
  numbers, a header or socket named by its pins ("HDR26", "RJ45"), and connectors with no part number when your rules do
  not ask for one.
- `parity pair` says which file is the wrong kind when a symbol library is given for a footprint library.
- A part keeps its name when you type the part number its Value already says. `LM358` typed beside the Value `LM358`
  made it a new part, `LM358-LM358`, and the next run called it `LM358` again.
- A link to another maker's datasheet (the KiCad symbol's, for a Nexperia BSS138BK drawn from onsemi's) is tried last,
  after the Internet Archive's copy of the part's own link, and a read of it says so and is held for a person. It is
  known by its site, so a plan read again (`ecadlib datasheet batch plan.json`) keeps the hold.
- TI's and Analog Devices' link patterns are no longer tried for another maker's part (ST's NE555D) because a KiCad
  symbol links their site.
- C&K is Littelfuse, and Xilinx AMD, when makers are compared.
- A datasheet is no longer refused as a change notice because its legal text names one (ICM-42688-P) or because a
  notice is bound in front of it (Abracon's ASTMHT).
- Toshiba's reel code after a comma (SSM3K15AMFV,L3F) is no part of the number a datasheet must name.
- Maxim's land pattern documents are also looked for in Analog Devices' own folders.
- A datasheet page that only pictures a circuit board ("Printed Circuit Board for DFN Device") is no longer taken for
  the drawing of the part's package, so with `[datasheet] web_search_package` on the missing drawing is searched for.

- Datasheet page picking: pages a read needs were left out for some makers. A body width in mils ("SOIC 208-mil"), a
  temperature or "to 5 V" is no longer taken for a pin count or package; Vishay's "Recommended Minimum Pads", Murata's
  and ROHM's dimension headings, Microchip's "/SS" package codes, and a land figure on the page after its text are
  found. On 188 labelled reads, those with every printed page in the first try go from 157 to 180, at the same page
  count (5.3 pages on average), and long PDFs are scored a little faster.
- A symbol read from a datasheet is no longer released because the lines of a page, rebuilt from where the characters
  stand, agree with it. In a pin table with a number column per device those lines lose the dashes of the empty cells,
  and a read that had taken the sister device's column was confirmed: MCP6001R's for an MCP6001, the supply pins
  exchanged. What those lines object to still counts. Parts released on them alone are held again until the check ties
  the column to the part number.
- A land read from a datasheet is no longer released because KiCad's land for the series is close to it, when the
  datasheet's own land drawing prints other numbers. Vishay's IHLP-1616 was read with the 1.930 mm gap as the pad
  width; KiCad's land is within the comparison's tolerance of that, so the part was ready while its second read was
  still to come. It now waits.
- KiCad's land for a part confirms a land read from the datasheet only when every pad is within 0.05 mm of it in place
  and size. It was 0.15 mm, wide enough for a misread pad to pass.
- A pin with no printed name, named by its number, no longer gets an active-low bar because a line of the drawing runs
  above the digits. An inductor's pin 1 became "1 with a bar", which counted as a real name and held the part.
- A bar drawn over a pin name (active low) is no longer lost when the page draws the same bar again further along
  the line. International Rectifier's IR2104 draws its 8-lead package twice side by side, a bar over each SD: the two
  bars were joined into one line across the gap between the drawings, over neither name, so the page read as
  printing SD with no bar, and a symbol whose SD pin had lost its active-low mark could have agreed with it. A stroke
  now continues a bar only where that bar ends; pieces of one bar still join, in whatever order they are drawn.
- More KiCad library parts whose pinout is only a drawing are released without a look, where the drawing read already
  agreed with the library pin for pin and the check then failed to find the drawing in the PDF's own text. A two-row
  outline (DIP, SOIC, TSSOP) is now found by its numbering (1 beside the last pin, 2 beside the one before, down two
  lines), however wide its body is drawn: ATtiny85's two columns of numbers stand three pin pitches apart and were
  taken for two halves. A long label is placed by the number at its near end (ATmega328P's "(PCINT7/XTAL2/TOSC2)"
  was put by pin 9, not 10). A word is a copy of a label only when it is spelled as the label and stands beside a
  number: "Ground" in a pin table's function column, "ground." in a note and a legend under the outline are no
  labels. They confirm no pin, and in a sentence or a table's description they do not count against one either
  (ATmega328P-AU, W25Q32JV, W25Q128JV were held on "GND by 4/5").
  Every number on the page now competes for a label, so a name beside pin 14 of a bigger outline is not taken for a
  name of this one.
- Two ways a bigger package's drawing could pass for this part's are closed. The first row of a 16-pin outline
  (1 to 8 down one column) is no 8-pin drawing, and 1 to 48 of a 64-pin outline are no 48-pin drawing: the check
  dropped the numbers above the part's pin count before it looked for a drawing. A part in a four-sided package is
  never checked against a two-row outline on the same page, as a two-row part never was against a four-sided one.
- A pin named with a minus sign that stands alone on its line in a drawing ("D-" on the ATmega32U4's outline, "V-")
  is found by its pin. The PDF library gives a line-ending "-" as a special character, so the name read "D" plus an
  unreadable sign and the drawing was held with "43 of 44 names placed". The sign is read as "-" only where the
  library itself says it is a hyphen.
- International Rectifier's "Lead Assignments" page is sent to the pinout drawing read (IR2104: the page was never
  picked, and the read saw the package outline with no names).
- Where a library symbol names its one supply rail VCC and the drawing prints VDD (ATtiny1616), the PDF's text is
  asked for the drawing's spelling, and that word must stand by the pin. The comparison already took the two for one
  pin; the text check then looked for a word the page does not print. With the rails the other way round the text
  still refuses.
- A symbol built from a datasheet read is released when its pins agree with the datasheet's pin table as the page
  prints it, line by line. The free text check read a PDF's text in the order the file stores it, where a table's
  cells can run together ("422" for three number cells, "1V DD", "A L E R T"), or a table written column by column
  has no line with a pin's number and its name; such a part was held for a person although its pin table is in the
  text. Where that plain text shows no pin table, the same check, with every one of its rules, now runs on lines
  rebuilt from where the characters stand on the page (a table set landscape is read in its own direction), and the
  bars over active-low names are looked for on those lines too. Only an agreement counts: a doubt or a difference
  that only shows there keeps the part held (as a doubt: the pinout drawing is then not asked either).
- A symbol built from a datasheet read is released in three more cases where the datasheet's own text holds its
  pinout. (1) A pin table with one number column per device of a family ("MCP6001 MCP6001R MCP6001U"): the column is
  taken by where its numbers stand under the header, for the device whose printed name begins the part number (the
  longest such name; a name over several columns, a name the part's number continues with another digit, MCP602 for
  an MCP6021, or a variant letter no column names stays held), and the check is told
  the part and package it is checking. (2) Pin descriptions written as paragraphs ("SHDN (Pin 1): ...", with a
  device named where the devices differ) or as a numbered list under a "Pin" heading ("1: Anode"): they must give
  every pin of the part exactly once. (3) A pinout drawing of which only some pins could be read no longer counts as
  a difference when everything it does show agrees; a drawing that shows every lead is a whole drawing, whatever it
  prints for the exposed pad, and its difference stands. An agreement with a table or a list whose own title names
  another device ("Pin Functions - UCC27512", "UCC27512 Pin Functions") is not taken. The check is also told the
  part's package now, so a table with one number column per package, which used to hold every such part as a doubt,
  releases when exactly one column is headed by this part's package. The package comes from the listing's own device
  package; a listing's group ("8-TSSOP, 8-MSOP" for a TI VSSOP) picks no column by itself.
- A crystal's or ceramic resonator's symbol built from a datasheet read is released when the datasheet's own text
  says which pads are the crystal's and the read says the same for every pad. A crystal's sheet has no pin table:
  it says it in a note under the connection drawing ("#2 and #4 are connected to the cover", "Pin 2 and 3 are not
  connected to the GND (Floating)", "#1, #3 : X'tal"), in a terminal list ("(1) Input (2) GND (3) Output") or in the
  drawing's labels (GND / HOT beside #1 to #4). Only numbers marked as pads count, a part is a crystal by the part
  search's description (never an oscillator), and the text must settle every pad: one statement of a supply, enable,
  output or thermistor pad, two statements that differ, or pads nobody names confirm nothing. Only the standard
  pattern is released this way (the crystal on pads 1 and 3), and for a four-pad part only when the sheet's own
  drawing numbers the pads as the land does (#4 #3 over #1 #2 seen from the top; a bottom view's mirror image beside
  it is fine, any other numbering is not). A sheet whose pad drawing is only a picture stays held as before. A
  DigiKey "CERAMIC RES" is now known as a resonator.
- A single diode in a three-lead package whose datasheet draws ANODE and CATHODE beside their pin numbers gets its
  pin order from those words again when the package outline beside them has its caption underneath ("SOT-23",
  "CASE 318", "STYLE 8"). The caption stood close to the outline's third pin and was taken for that lead's label,
  which is only allowed to say "not connected", so the order was refused. A caption that is nothing but package
  names, a CASE number and a STYLE number labels no lead; any other wording by the third lead ("COMMON", "K1, A2")
  still refuses as before.
- A BOM line that names no maker, whose part number the part search lists under several makers none of which is the
  maker KiCad drew the symbol for, is no longer built on KiCad's land unchecked. KiCad's SS34 (Vishay's sheet) is drawn
  on the SMA land, while onsemi's and Taiwan Semiconductor's SS34 are SMC; a line "SS34" with no maker, listed under
  Slkor, onsemi and Taiwan Semiconductor with a clone's SMA case first, was released on the SMA land. It is now held
  for a look. A line with no maker and no listing, or listed under several makers that include KiCad's, is still taken
  as KiCad's maker's part (its Manufacturer filled from the symbol's datasheet link), as before.
- A datasheet names a part only where its part number stands as a token of its own. "74HC595D" was found inside TI's
  "SN74HC595D", so Nexperia's 74HC595D,118, 74LVC1G04GW,125 and 74HC4051D,653 were checked against TI's datasheets
  (the KiCad symbol's link); 74HC4051D,653 was released on TI's pin drawing. Another maker's longer part number no
  longer counts, nor does a number that goes on in digits (BAS16 inside BAS160); a part number of digits only may still
  stand glued to a drawing's title-block label ("SIZE1050281001") or be printed with leading zeros (Molex's
  0532610471 for 53261-0471).
- KiCad symbols named after the part number and its package (Regulator_Linear:LD1117S33TR_SOT223) are found for that
  part number. One counts as the part's exact name, so the part is built on KiCad's symbol and land with no hold,
  only when the tag names the symbol's own land, the part search's case for the exact part number names that land
  too, and nothing on the BOM line (footprint, description or value) names another package; anything else stays held
  for a look.
- A KiCad land drawn for another maker's part of the same number is confirmed by the part number's own ordering code
  when no listing gives a case: PCA9685PW, whose BOM names Texas Instruments while KiCad drew NXP's part, is built on
  KiCad's TSSOP-28 4.4 mm land because TI's and NXP's code "PW" is that 4.4 mm TSSOP. Only a code in ecadlib's
  maker tables that names that very land counts (PCA9685BS, a "PWP" HTSSOP or an unknown code still hold the part),
  and a listing's case that names another package still holds it. The longest code is read (TI's "NT" and "PT" are
  not "N" or "P" with a reel letter), and a DIP code confirms a DIP land only by its row spacing (a count-only
  "24-DIP" confirms nothing).
- A two-pin diode whose KiCad symbol carries another maker's land is built on the land the BOM maker's own listing
  names: onsemi's SS34 is listed "DO-214AB, SMC" while KiCad's SS34 carries D_SMA, so it was held as built on the
  wrong land; it is now built on D_SMC with KiCad's cathode-first symbol. Only when the BOM names the maker, the
  listing is that maker's for the exact part number, the case names a standard diode land, the symbol is a two-pin
  diode with pin 1 the cathode, and nothing on the BOM line names another land.
- KiCad logic symbols (74xx, 74xGxx, 4xxx) draw their gate pins without names, so a datasheet's pin table agreed on
  VCC and GND only and the part was held (SN74HC14DR, SN74LVC1G08DBVR). The unnamed pins are now read from the same
  table's own rows and number column and fitted gate by gate (each output its gate's Y, each input an A / B of that
  gate; a NAND / NOR symbol's De Morgan body style, which repeats every pin, is read once, and an error inside this
  check leaves the part to the checks that follow). It is refused when the table's rows are not one table, a number is printed twice or left out, a row cannot
  be placed in the columns, the labels do not fit the gates, or another column of the same size moves anything but an
  input to the other input of its own gate.
- A pin table that names every pin of a KiCad symbol but one supply pin, printed with a dash where its number goes
  (TI's SN74HC595 table prints "VCC — 20 —": the dash in the SOIC column is in TI's table itself), now confirms that
  pin by elimination: the other pins agree in one table and column, the column prints every other pin number once and
  leaves out only the supply's, no other row of that table prints the number left, the supply's own row has the dash
  in that column, and nothing on the page gives it another number of this part. Only a supply pin (a package never
  leaves its supply out); two pins left stay held.
- A footprint built from a datasheet read is now checked against KiCad's own land for the part's series in every
  KiCad library, not only the inductors': a switch, relay, trimmer, crystal or oscillator land named after the maker
  and the series (SW_SPST_Omron_B3FS-100xP, Potentiometer_Bourns_TC33X_Vertical, Oscillator_SMD_SeikoEpson_SG210-4Pin),
  after the part number's whole first word (SW_SPST_PTS645Sx43SMTR92), or after a bare series stem on a land of the
  part's own kind (SW_SPST_TL3342 for a switch), and Taiyo Yuden's NR land for an NRS part when the part's datasheet
  and KiCad's land both say "NR series". KiCad's land only checks the read's land, pad for pad and hole for hole, and
  only when every KiCad land the series name finds is the same land: a read that differs by one pad, or a series name
  KiCad drew two different lands for, stays held for a look. SG-210STF 25.0000ML3, NRS4018T100MDGJ and NRS5020T4R7MMGJ are released
  this way.
- KiCad's tact switch lands number the pads one contact joins alike (1, 1, 2, 2) where a datasheet read numbers them
  1 to 4, so they never matched the read's land. Such a land now checks the read's land when the copper is the same,
  pad for pad and hole for hole, every pad KiCad numbers once keeps its number, and KiCad's numbers join exactly the
  pads the read itself says are joined, under every turn of the land that fits; a read that pairs other pads, says
  nothing about the pairs, or sits on a square of pads that fits turned both ways is not checked this way. Only the footprint half is checked: the switch's symbol still
  needs its own check.
- A 32.768 kHz crystal whose part number is its series' KiCad land name and a value code (ABS25-32.768KHZ-T on
  Crystal_SMD_Abracon_ABS25-4Pin_8.0x3.8mm) is taken as that land's part as an MHz crystal already was; before, only
  an MHz value counted, and the kHz part was held for a look at its land. The pad count must still be the case's.
- A memory card socket on KiCad's own card land (microSD_HC_Molex_47219-2001) now gets KiCad's card symbol for that
  land: the one card or SIM symbol of KiCad's Connector library whose footprint filter names the land and whose pins
  are exactly its pads (Micro_SD_Card, not the card-detect variants with more pads), and only a symbol with the card's
  own contacts and shield. Two such symbols, none, or one with card detect, write protect or switch pins: no symbol,
  as before.
- A part whose case says "Exposed Pad" where KiCad's land for the part's own series is drawn without the centre pad
  (SHT40-AD1B-R2 on Sensirion_DFN-4_1.5x1.5mm_P0.8mm_SHT4x_NoCentralPad, as the maker advises) is now taken as that
  land's package when the case is otherwise that land's package and the symbol has no pad pin; the datasheet's pin
  table must still agree with the symbol, and must have no pad row (an exposed or thermal pad).
- A drawing that spells its labels out still holds a wrong pin order. A regulator's outline labelled INPUT, GROUND,
  OUTPUT confirmed no pin (a spelled-out word may be prose) and objected to none, so a symbol with IN and OUT
  exchanged was confirmed by the other package's outline on the same page, which prints IN, GND, OUT in that other
  order. A spelled-out word beside another pin's number in a drawing now counts against the symbol, unless it stands
  in a sentence or in a table row that describes the pin.
- A stray number beside the part's own outline no longer hides that outline. A 5-pin outline with "Figure 6" printed
  beside it was taken for part of a 6-pin drawing and left out, labels and all, and the other package's outline on
  the page then confirmed its own pinout for this part. A drawing is left out only when it is positively a bigger
  package's: a two-row outline of more pins found whole, or a row that keeps counting past the last pin at its own
  pitch. Any other drawing with the next number beside it confirms nothing, but its labels still object.
- A page that also prints the pin names where no pin number stands confirms nothing. Where a datasheet draws the
  numbers of this part's outline as curves, only the other package's outline has numbers in the text, and it
  confirmed that package's pinout for this part. When at least half of the names also stand beyond the reach of
  every printed number, outside sentences and described table rows, that page cannot confirm (another page can).
- The bar or slash a page prints on a pin name is compared with the symbol. A symbol and a drawing read that both
  lacked the active-low mark the page prints ("/CS", "/WP" and "/HOLD" on Winbond's W25Q32JV, the bar over RESET on
  Atmel's outlines) were confirmed by that very page. For each label found by its pin number, the mark the page
  prints (a leading "/", a trailing "#", a small n, a line drawn over the name, over one function of
  "(PCINT5/RESET/ADC0/dW)", or beside a name set bottom to top) must now be the symbol's mark for that function. A
  mark that cannot be told (the page's lines cannot be read, a trailing "*", a line over only part of a name) leaves
  the page unable to confirm. Expect more holds where a datasheet read dropped a bar the page draws: such a symbol
  was passed by the drawing check before and is now held with "RESET by pin 1 is printed active low (a bar, '/' or
  '#'), the symbol's is not".
- A datasheet read that lost the bar over one function of a pin name is not released. A pin with two functions is
  printed "ALERT/TACH" with the bar over ALERT alone; the text check compares a bar over a whole name only, so a
  read that named the pin "ALERT/TACH" with no bar agreed with the page, and the active-low alert would have gone
  into the library as active high. Where a table is read from the page's printed lines, in a device's column or
  from a pin list, the bars drawn on the page are now compared function by function: the symbol must mark exactly
  the functions the page bars ("~{ALERT}/TACH"). A bar over part of a name that the symbol does not mark the same
  way is a doubt, a mark the page does not show is not confirmed, and a page whose bars cannot be read confirms
  nothing.
- Two pin tables that the page prints side by side, or a table with a pair of number and name columns for each
  package, confirm neither package's pins from the printed lines. One printed line then holds two tables' rows
  ("2 IN- 2 OUT"), the row reader takes one number a line, and a read with the other package's numbers agreed as
  well as the right one. A page whose line says a table heading twice ("Pin Name Pin Name", "PIN NO. NAME PIN NO.
  NAME") is not read this way, and a page whose rows give one of the part's pin numbers the name of another of its
  pins (a second table printed beside or below the first, on other lines) is a doubt. A second table under a title
  that names another device is that device's and does not count.
- One datasheet no longer confirms two different pin maps. The further ways of reading the text (printed lines, a
  device's column, pin lists, a crystal's pad note) were tried in turn and the first agreement counted, so a read
  could agree with a pin list while the page's table printed other numbers for the same names, and the reverse.
  Every one of them is now asked, and an agreement counts only when none of the others says otherwise; a difference
  or a doubt from any of them holds the part with that reason. The one explained difference is the printed lines'
  about a table with a number column per device, which that device's own column settles. A crystal's pad note that
  gives a pad another role than the read counts as such a difference. If one of them cannot read the PDF at all,
  nothing is confirmed.
- An oscillator is not taken for a crystal when the part search calls it "OSCILLATORS", "OSC" or "VCTCXO", and a
  description from a part search that listed the part number under several makers does not make a part a crystal:
  a crystal's pad note confirms a read only for a part the search itself calls a crystal or a resonator.
- A datasheet read that KiCad's series land seemed to confirm is no longer released when it is another land in
  KiCad's numbers: a connector read counted from the other end, mirrored, or with two contacts swapped, beside shell
  or mounting pads KiCad numbers alike (MP, MP; SH x4), and a through-hole read whose holes are not KiCad's (a hole on
  one side only, a drill more than 0.2 mm off, a slot by either of its sizes). Such a part stays held for a look
  (code review of 2026-12-09).
- KiCad's Diode library draws a whole diode series on one land (SS22 to SS36 all on D_SMA) while makers sell the same
  numbers in SMA, SMB or SMC. Such a line ("SS35, Vishay", or "SS34" with no maker) was released on D_SMA with nothing
  confirming the land. KiCad's DO-214 land is now released only when the part search's case for that exact part number
  names it. Expect more holds on these diodes for anyone who has set up no distributor key: about 210 of KiCad's
  diode symbols are concerned.
- A KiCad symbol's datasheet link is no longer taken as the part's datasheet when the symbol's maker is not the
  part's maker. A part released on its maker's ordering code alone may then carry no datasheet link.
- The pinout drawing check leaves a part unchecked when any label placed by its own pin has a mark it cannot tell
  (a bar set half off the name, "RE*", "NRST"); a pin table or a second drawing no longer outvotes it. A capitalised
  "Input" or "Ground" beside another pin's number objects as "INPUT" does.
- Pin tables of two parts or packages are kept apart in more layouts: a table continued on the next page, tables one
  below the other, a table with a "Type" column between name and number, sibling parts whose tables name the same
  signals another way (GATE / G, ADJ / NC). A read that agrees with one table while another gives one of its pins a
  different name (4 = FB beside 4 = BYP) is held. This is asked of every agreement with
  a pin table now, also where the PDF's plain text shows both tables, which released such a part before. This also holds SN74HC00DR and SN74HC02DR when their tables stand on two pages.
- A legend printed "1: NAME" (a test circuit's terminals) is no longer read as a pin table's row. Only the dash form
  ("1- NAME") still is.
- **Datasheet pages: more of a part's own pages reach the reader.** Microchip's "Pin Diagrams", "Pin Allocation
  Tables", "Pin List" and "Pin Layout" pages now count as pin pages. A body width in mil or mm ("8-Pin SOIC 208-mil")
  is no longer read as a pin count, so a flash memory's own drawing page is sent and the same family at another width
  stays another package's, also when the width stands in a picture's caption or a bookmark ("8-PIN JEDEC 150MIL ...
  (SOIC)"). A drawing page that is only a picture under this package's title is sent. In a family datasheet the pin
  diagram that names the part's own member is sent before a sibling's, a pin table marked "(continued)" is sent whole
  also for a part with no package word of its own, and a table of contents or tape-and-reel page is not sent as a pin
  page. Free reads (your assistant): with a page budget above 40, a PDF of 41 to 60 pages is read whole when its
  first, cut read left something out; paid reads keep the cut. A number in a product name (ESP32-C3-MINI-1) is no
  longer taken for a pin count, while a family word glued to its outline number (PG-SOT223-4, U-DFN2020-6) still gives
  one.
- **Free reads: a wider read answered with a copy of the narrower read's answer is asked again.** A read of more pages
  is asked only because the read of fewer pages left something out. Five such reads of the 1000-part test were the
  earlier answer written again, the added pages unread. An answer that repeats the earlier one and cites the earlier
  read's page numbers, which are other datasheet pages in the wider read, is now set aside as `answer.copied.json`;
  the read waits again and its request says to read the pages afresh. The same answer citing the same datasheet pages
  is an honest read and is taken. If the copy cannot be set aside, the read stops and names the file to delete.
- **A through-hole part read from its datasheet is built on KiCad's own land when the datasheet's holes and housing
  match it.** KiCad has a land of its own for many terminal blocks, relays and trimmers, named after the maker and the
  type. It is found without the read (by the part number and maker, or by the type printed on the PDF's line with the
  order number) and used only when the read's holes have its pad numbers, positions and drills, the same spacing
  within 0.015 mm, hole by hole, the pitch its name gives, and its housing lies the same way round. No copper is taken from the read.
  A single-row connector gets the matching `Conn_01xNN` symbol, and the read's notes stay on the part as review lines.
  Such lands also count as the independent footprint check, as inductor series lands did. A type set with another dash
  than '-' (non-breaking hyphen, minus, en dash, soft hyphen) is read as that type; a type cut off at the end of its
  cell, or one that may go on in the next line, uses no land. A read unsure of its own holes, pitch or housing
  confirms no land. A sibling type, another maker (KiCad's kind words such as LED, Relay or Fuse are no maker),
  a mirrored view, another pitch or hole, or two lands that fit: held as before.
- A last letter T, R or TR counts as "the same part on a reel" only where it is one: after a package code of TI's
  (TPS62162DSG + R), and TR after a digit or a name's own letters (LIS2MDL + TR). Until now any letter before it would do,
  so a part went out with another package's or another pin order's drawing, without a word: the regulator AP7361C-12ER as
  the 12E, whose pins are the other way round; BAT54AT, BAT54ST and MMBT2222AT (SOT-523) on SOT-23; LM35DT (TO-220) on
  SO-8; TI's PCA9306DCTR on NXP's narrower PCA9306DC. These now wait for a look at the variant. In the part numbers
  of 589 real lists and of the 1000-part list only two change, both wrong before (AP7361C-12ER, PCA9306DCTR). A number's
  own package code is read the same way: TI's LM35DT and LM317MDT no longer say SO-8.
- **Land check: a printed number is the gap, the span or a pad size only where the drawing's lines say so.** The check
  of a read's two-pad land against the numbers its PDF prints gave each number its role by its value, so a wrong land
  could agree (Wurth 74437346100: the 2.95 mm pad length taken for the gap). The role now comes from the drawing: the
  two equal rectangles are the pads, two arrowheads on one line are a dimension, and the pad edges its ends stand on
  say what it measures. A land agrees only when two plain rectangular pads are all the drawing shows at the pads, the
  drawing dimensions the pad width and two sizes along the pads, and every size it dimensions is the read's. Bare
  numbers, a picture under the land title, pads of another shape (a rounded land around a paste opening), a third pad
  of any size, something drawn in the gap, pads under a view's caption (a bottom view), a flow or wave soldering land
  beside the reflow one, a solder paste or stencil drawing, one land title over two drawings, a second land title
  whose drawing was not read, or a drawing that was not read whole give no verdict, and the part keeps its hold. A drawing
  counts as millimetres only when its own page says so; inch marks, "in." and mils name inches, and inches are never
  agreed with as millimetres. Vishay's IHLP sheets, which print one pad layout per inductance range, are checked
  against the layout whose caption holds the inductance in the part search's description.
- **Standard table: plain DIP, SOT-553, SOT-23-8, TSOT-23-8 and the 44-lead TSOP type II.** 33 new lands, each KiCad's
  own, compared pad by pad like every other entry. A part search's case with its row spacing ('16-DIP (0.300",
  7.62mm)') builds KiCad's DIP when everything the search says is the plain moulded DIP: no display, bridge, switch,
  oscillator, module, socket, shrink pitch or mechanical relay. Where the datasheet was read too, its holes are
  compared with that land from pad 1, at any quarter turn; a maker's DIP land with oblong pads is compared by where
  its pads stand and is not held against KiCad's round pad. A case's width in words may be the longer side of a JEDEC
  body ('8-TSSOP (0.173", 4.40mm Width)' is the 4.4 x 3 mm TSSOP-8). Nexperia's outline code SOT-669 names the LFPAK56
  land. A case that counts its leads beside the tab ("D2PAK (5 Leads + Tab)") no longer names the two-lead land. A
  lead count before a package name must be the land's own unless the land has a tab or exposed pad: '8-SOT-23' no
  longer picks the three-lead land, '6-SOT-553' not the five-lead one. A part that is held anyway is not read a second
  time because a table check of its pin count alone agreed.
- **Pin text check reads more of a pin table's rows, and three ways it could confirm a wrong list are closed.** The
  check that confirms a symbol's pins against the datasheet's own text now reads a pin name that looks like a ball
  when its row spells the terminal out ('1 A1 anode'), a no-connect row that prints a run of pins ('5-12 N.C.'), and a
  name cell wrapped onto a second line.
  The rule for agreeing is unchanged: every named pin on its own number, in one column of one table. A row that says a
  not-connected pin must be tied to a net now disagrees instead of going unread. Closed: a pin table titled for
  another device of the family no longer confirms this part; a pin table printed sideways or upside down, where an
  active-low bar cannot be seen, no longer confirms names without a bar, nor does a pin printed both with and without
  one. Big datasheets are checked faster, because each page is read once.
- **A fuse read from its datasheet gets the generic Fuse symbol.** A fuse's datasheet numbers no pins, so such a part
  was held for its pin list. When the BOM's designator and the part search both call the part a plain fuse (never a
  holder, clip, block, cover, kit, tap, box or tool, never a thermal, leaded, cartridge or blade fuse, and never on
  the read's own words), its two unnumbered pads are numbered 1 and 2 and it gets the Fuse symbol (Polyfuse for a
  resettable one). Only two separate pads of one size, with no pin list, no joined pads and no polarity, terminal name
  or pin 1 mark anywhere in the read, in any wording; a note that joins a second unknown to the pad numbering keeps
  its hold. The symbol decides nothing about release: the footprint still needs its independent check, and such a land
  is held when the part number, the BOM or the part search names a size or a leaded mount. A fuse series' datasheet
  that spells the part number only in its part-numbering key ("0451 001. M R L" with a table of ampere codes) now
  counts as naming the part, by a code printed in the key's column of codes. A run with no API key builds such a fuse
  from its saved read in the same way.
- **A datasheet whose legal note wraps onto "Process Change Notification" is no longer refused as a notice.** A PDF
  that opens with a change notice's heading is not read as a datasheet. TDK InvenSense's datasheets carry a legal
  sentence on page 1 whose wrapped line reads "specified Product / Process Change Notification Method", and were
  refused (ICM-42688-P). A line that continues a running sentence is no heading. Real change and end-of-life notices
  stay refused.

- A gull-wing part with a square body and an exposed pad (TI's 3 x 3 mm PowerPAD HVSSOP) is no longer held because the
  second datasheet read gives the pad's length and width the other way round, when the maker's land can lie only one
  way: its thermal copper fits between the lead pads as read and would reach them turned. Any other difference holds.

- **The privacy page and PRIVACY.md (version 1.8) say how datasheets are really fetched and what a connected assistant
  gets.** Every install, not only one with the old `browser` extra, asks a site that refused it again the way a browser
  asks, and at the end opens the link in your own browser; both texts now say so, and PRIVACY.md how to turn it off. They
  also say that an AI assistant connected over MCP gets the BOM lines and datasheet pages it asks for. PRIVACY.md named
  `ecadlib lifecycle`, which is not a command; a test now checks every command it and the site's pages name.
- The website's opening has its depth in WebKit, the engine Safari is built on: there the stack of sheets was drawn flat,
  without perspective, and the chip's soft shadow was a hard grey disc.
- **The website's opening no longer cuts off its text.** On a small phone the last lines of its small print were missing, and
  in a page zoomed in to 300 % the buttons. A window with no room for the animation now shows the headline, the first
  paragraph and the buttons by themselves, and the menu of the sections scrolls when it is taller than the window.
- The website's headline stays where it first appears. On a slow connection it jumped up by the height of the header as soon
  as the opening's script had loaded. In high contrast mode the chosen button of a group can be told from the others.
- `/keys/`, `/privacy/` and `/terms/`, with a slash at the end, showed the website's pages without any style. They lead to the
  right page now.
- A screen reader no longer reads out some 160 scraps of text from the website's drawn Altium or KiCad window ("File, Edit, 1,
  2, PA7, 17"): it gets the window's description and the four steps below it.
- **110-part benchmark: six parts of the Opus 5.6 stand-in read now come out right (all still held for a person).** BTS6143D
  was built wrong: the table land with a pad under the cut middle lead replaced the maker's complete land (leads and tab,
  no pad there); a read that carries the whole land and places no lead where the table has one is now built as read.
  JST headers whose hole the layout prints only in the pad table (S10B-PH-K, S13B-EH, S28B-PHDSS) are sized by KiCad's
  connector rule like the ones with a drill of their own. A second read of pins the datasheet prints only marks for
  (bridge rectifiers GBU4A and KBU4A: ~ ~ + -, no numbers) agrees with a first read that numbered the same names in the same
  order. A pitch the read's own lead places confirm (1.14) is no longer sent back as "not a standard pitch", 5.08 mm
  (0.2 in) is a plausible through-hole pitch.
  A through-hole read whose own notes say it chose the pad sizes because the maker prints only holes (Neutrik's
  XLR jacks: 2.6 mm pads where KiCad has 3.4) is held as an unresolved pad size instead of passing its checks; the
  note must name pad or copper size and the admission in one clause. 1.3 and 4.58 mm are no longer sent back as "not a
  standard pitch".

- **The website keeps its text.** With JavaScript off, when one script did not load, and on paper, most of the front
  page was blank. All of its text is now in the page itself. A saved light or dark choice is there from the first
  moment, a phone gets a menu of the sections, the text below the footprint player no longer jumps while you read it, and
  the faint grey text of the first screen can be read.

- A right read of a part whose exposed pad is marked Do Not Connect (LTC2942-1) is no longer called incomplete for the
  pin the symbol leaves out on purpose: it asked for another read, which costs money with an API key. A pad named for a
  net (GND, VSS, VOUT) keeps its symbol pin even when the read types it no-connect.
- A DIP read that says it could not read a pin ("pin 6 omitted: could not read its name") is no longer taken for a DIP
  with that place left out: it stays a failed read.
- **A part built from a datasheet read is no longer held only for a blank Description.** With no part search (no DigiKey/Mouser key), 81 of 169 TI and ST chips read from their datasheets were held with "Description is empty", although the read had written a one-line summary of the part ("Positive high-voltage power-limiting hot swap controller, 9 V to 80 V, VSSOP-10"). That summary now fills an empty Description, marked as the read's and to be checked; a KiCad, EasyEDA or part-search description still wins, and filler text is refused. This changes the rule "a part with no source text is held for its Description" only for parts that have a datasheet read.
- **A KiCad subscript in a pin name is written plain in the Altium symbol.** `V_{DD}` came out literally as "V_{DD}" (UCC27511ADBVR pin 1); it is now "VDD" (`I^{2}C` is "I2C").
- More parts are released without a look (replay of a 998-line BOM, 2026-12-22):
  - pin tables drawn with ruled lines are read by their cells: names and number lists that wrap, a column per package,
    a table over several pages, a second function in brackets ("/WP (IO2)"), an exposed pad the text ties to a net;
  - a pinout drawing with printed pin numbers counts whichever way up it is shown, and a note that says other packages'
    drawings were passed over is no doubt. A drawing without printed numbers confirms nothing;
  - KiCad's lands for tactile switches, drilled connectors with their pitch over 5 mm, battery holders, test points
    (whatever their designator), JST housings that differ in colour only, plain headers, PowerPAK SO-8 and DO-201AD
    diodes are matched to the part by maker, number and pads;
  - two reads of one land are compared pad by pad where the drawing prints no numbers; the package word alone
    ("custom" against "gullwing") is no difference when every pad agrees.
- Wrong parts that could have been released are held:
  - a digit right after a KiCad name is another type number (PCA9306DP1 is not PCA9306DP and has another package);
  - a maker's land only one read gave is compared with nothing, so it waits for a second read of the pads; a chip or
    coil land that cannot fit its own body (doubled distance, inches marked mm) is a disagreement;
  - a no-lead body that fits its pins turned a quarter waits until the land drawing or another source settles it;
  - a power part's land numbered clockwise, a land that may be a bottom view, and a thermal land turned against its
    exposed pad wait for a person;
  - a pin table for another device or package on the same page, or one headed only for another package, confirms no
    symbol, KiCad's own included. When the datasheet calls a pin active low and neither the symbol nor the printed
    name shows it, the text confirms nothing;
  - a two-pin LED, diode or polarized capacitor whose footprint has no polarity mark, or whose mark or land convention
    contradicts the symbol's pins, however the datasheet spells anode and cathode;
  - a listing that says formed or bent leads, long body or flat leads, or more leads beside the tab than the land has;
  - pads built from a datasheet read when the listing says formed leads and the read did not take that drawing (a TO-92
    sheet draws the straight leads too), or when the listing counts more or fewer leads beside the tab than the footprint has;
  - a drilled footprint for a part listed as surface mount only, and the other way round, whatever source it came from;
  - a board connector whose listing gives another number of positions or another pitch than the footprint built;
  - a two-lead part whose listed lead spacing is not the distance of its holes;
  - a read that mostly disagrees with its own PDF's dimension table says so, and a second read alone does not release it;
  - a common-mode choke never gets the two-pin inductor symbol;
  - a pin list or paragraphs headed for another package ("PIN FUNCTIONS (SC-70)" for a SOT-23 part), or written about a
    sister device, confirm nothing; a table with several number columns confirms only through the column headed for this
    package or device;
  - a pin table stored column by column keeps its title too: one titled for a sister device confirms nothing, also when
    the title reads "Pin description of X" or is in Chinese;
  - a scanned page's text (what OCR read from the picture, or any words a person does not see on the page) can object to a
    read's pins but never confirms them;
  - pads built from the maker's own land are released only when the second read copied the same land;
  - a part whose letter ("MCP6231U") the datasheet sells beside the plain number in the same package, when the pin table's
    column is headed for the plain number only;
  - one supply name on two pins the datasheet names differently, and a fixed regulator given the adjustable one's pins;
  - a SIM or SD card socket never gets the microSD symbol because the BOM names a microSD land;
  - a battery holder, buzzer or diode whose + and - (or P and N) are exchanged between its symbol and its footprint;
  - a small no-lead part on a land it could also lie on turned a quarter, a two-row header whose numbering no drawing
    shows, a crystal numbered from the wrong corner, and a terminal block or connector that fits its land either way;
  - a read with a large dimension more than 0.25 mm off the PDF's own table, and a land from a PDF with no readable text.
- A second read refused for its form is read again once its answer is corrected.
- The paste opening of a pad is compared in the Altium and KiCad parity check.
- "Only this BOM says which package" now also holds a land built from the datasheet read (the reader is told the BOM's
  package), do-not-populate lines included, unless the datasheet's text, the part number's own code or a distributor
  listing ties the part number to that package. Maker part numbers of 4, 5, 8 or 9 digits (Würth, Molex, Keystone) are no
  longer taken for a chip size and let through. A package code no longer confirms a land with another lead count than
  the listing's. A listing confirms by its measurements too (SMD cans, crystals), and either KiCad land of SOT-223.
- The second look at a pinout drawing is sent the page with the drawing more often: rows of dots in a ratings table are
  no longer taken for a table of contents, and a page is found by its pinout heading or caption and by the package's pin
  numbers standing round an outline. The names in the symbol under check are never used to find it. When the choice of
  pages changed, an agreement releases the part only if no other page of the PDF may draw a pinout; else it stays held.
- A pinout drawing headed, captioned or marked with another device's name ("XY1235 Pin Configuration" for an XY1234), or
  with another package's ("TSSOP-8" for a SOIC-8), no longer confirms a symbol, on whichever page it was found; nor does
  one whose pins the PDF's own words give this part otherwise ("in the XY1234 pin 3 is SYNC"). A family's name (LMV3xx,
  SN74xx, LMV358/LMV324) and a package's other names still count as this part's.
- Over MCP (stdio), a ping, the tool list or a quick call is answered at once while a slow call runs. Each used to wait
  behind it for up to 45 seconds, and a client could give up on the server. Calls sent together now run together, so a
  script that needs one call's result for the next must wait for it.
- Over MCP, a call that changes a BOM another call is changing waits its turn (up to `--wait` seconds) and then runs,
  instead of being refused at once. Your assistant can save its answer to a datasheet read while a run goes on.
- An answer over the MCP server's `--max-chars` is now always whole JSON: one page of its long list, with `cut` saying how
  many of how many are shown and how to get the rest (`job_status` with the job's id and `offset`; nothing runs again).
  On a 998-part BOM most lists were cut into broken JSON, and parts after the cut looked absent. `held_parts`,
  `approval_status`, `release_check`, `triage_bom`, `datasheet_estimate`, `cross_checks` and `parity` take `offset` and
  `limit` too.
- The MCP server's instructions fit in 2 KB (they were 3.5 KB, and some clients cut the end off), with the rules on money,
  approval and data first. Details moved to the descriptions of the tools they are about.
- A wrong BOM path is said as that ("BOM not found", with the BOMs of the workspace), not as "no librarian plan".
- `assistant_reads` lists a second read that was not used (the first read's pad table copied, another part's answer) in
  `not_built`, with why and what to do. It used to say that nothing waits.
- `assistant_reads`, `librarian_run` and `release_check` name the parts that only your assistant's own two reads confirm
  (`released_on_your_reads`), so you can look at them. `needs_person` now counts the parts that wait for you (held or
  waiting for a sign-off); ready parts with a note are in `ready_with_notes`.
- A second read your assistant still owes is called "second read (your assistant)" in a part's notes, not by a model's name.
  Its request says that the answer has no page numbers and no null, and a read's `package_hint` is empty when it was
  only the part's own name.
- `edit_footprint` says which way x and y go (y down, as in KiCad), and the footprint candidates of a part no longer
  start with a heatsink, a mounting hole or a test point unless the part's own words name one.
- "Add to Claude Desktop / Claude Code / Codex" starts the installed `ecadlib` command, not `python -m ecadlib`: in a
  project folder with a file such as `requests.py`, that file ran and the server did not start.
- A librarian run over MCP or on the page can be stopped, and shows which part it is on, while the BOM is being looked up.
- The Claude Desktop extension no longer makes a folder named `${DOCUMENTS}` when its workspace was left unset, a settings
  file that is a link stays one, and a read-only settings file is left alone.
- Two libraries installed into KiCad at the same moment (`ecadlib kicad-install`, MCP `kicad_install`) both stay: one
  could overwrite the other's entry and both said installed.
- A KiCad symbol taken by the part's name is now compared with the maker's pin table whenever its datasheet can be had
  (the PDF's own text: free, no model, about a second a part and one download). A pin the datasheet clearly names
  otherwise holds the part and says which: STM32G070RBT6 and STM32G031K8T6 were released with PA9 and PA10 hidden as
  not connected, STM32G0B1KET6N with VDDIO2 named VDD, ADS1298IPAGR with a negative test pin named positive. Other
  spellings and extra functions do not hold a part, nor does a name the sheet itself prints for that pin elsewhere
  (another version's drawing or list). The check waits at most about 20 s a part for a download, asks a dead host or
  link once a run, follows `[datasheet] download`, and downloads nothing offline or for a part that is held anyway;
  when nothing could be compared, the part's record says why.
- CI: a newer push to a pull request now replaces its older Linux and Windows test runs, as it already did for the
  macOS run, so a burst of pushes no longer queues runs for commits that are gone. Runs on main are never replaced.
- Claude Opus 5.6 and Fable 5.2 have a price, so a dollar limit works on them instead of refusing every read. When one
  of the 5.6 models returns an answer that does not fit the form ("schema_enforcement_failed"), the answer is thrown
  away and the read is asked once more, not patched up. Such an answer never counts as the second read that agrees.
- A read whose second request failed with a server error still counts against the dollar limit: its first answer was
  billed. Before, the limit forgot it (twelve such reads cost $3.49 and counted $0).
- Prices of the other AI services brought up to date: Google doubled Gemini 4 Argon on 1 December, so a dollar limit
  let twice as much through. The setup page no longer offers GPT-5 or Gemini 2.5, which Google is retiring; it offers
  today's models of each service.
- `ecadlib project check BOARD.PrjPcb` works. It stopped with an internal error since the first day.
- Makers' datasheets download again on a company network, a VPN or behind a proxy that gives internet sites private
  addresses. To tell such a network from your own, ecadlib also looks up the address of `www.iana.org`.
- A second board's datasheet batch no longer replaces the first board's library: it gets a folder of its own.
- A BOM with a very long file name gets its folder and report instead of an error, and a PDF page of any size is drawn
  within about 1 GB of memory.
- A run says when the JLCPCB / LCSC search did not answer, and when part numbers stand in the Value column.
- Curved, cut and slanted pads reach Altium as the copper they are in KiCad, and so do the copper round an unplated hole,
  uneven circles, and shifted or smaller mask and paste openings. What cannot be written for Altium (copper text, curves
  and zones, a pad with another shape on its back, a piece of a pad that does not reach it) holds the part.
- A drawn symbol whose pins changed places among themselves, or a ball map that is mirrored, turned or has two balls
  exchanged, is held. A small change of the paste ratio only gives a note. Raspberry Pi Pico footprints are released again.
- A row of the BOM that names nothing no longer stops the whole library from being delivered.
- A sync that was stopped midway is finished by the next one. A newer footprint reaches a library Altium built also when
  its `.ecadstate` file is gone. A column heading with a line break or a `|` no longer damages the `.DbLib`, and a
  damaged one is repaired.
- A librarian's `plan.json` is no longer written over by another command, and a second plan in its folder is refused.
- A pin table or pinout drawing headed only for a sister part ("Pin Functions MCP6001R" in the datasheet of an
  MCP6001T-I/OT, the two supply pins the other way round) no longer confirms a datasheet symbol: the part waits for a
  person. A read that took the sister's pins agreed with the sister's table and was released. The header a family's sheet
  prints on every page is no such heading when a line of the sheet lists both parts.
- A power part is no longer held because the second datasheet read calls its metal tab by its place ("CASE", "TAB",
  "mounting base") where the first names its net ("K"). The place is no name, so the pin names count as not checked
  and wait for a person's look; a different net on the tab, or on any other pin, still holds the part.
- A power transistor's or regulator's metal tab, which the maker's pin table lists without a number ("mb D", "mounting
  base", "FIN GND", "TAB"), now confirms the symbol's tab pin, but only when that row prints the very name the symbol
  gives it. BUK7M10-40E, PSMN5R2-60YL and BUK9Y4R4-40E were held for this.
- A pinout whose table lists the exposed pad under a ground lead's name (UCC25800, ADM7170) is no longer called a
  contradiction when every lead agrees and the page itself ties the pad to that ground: the second read of the pinout
  drawing then decides, as for any part whose text does not settle it.
- The pinout drawing check no longer reports a difference between two names that are printed letter for letter the same
  (BCV61), and knows that SOT457 and SC-74 are one package.
- The pinout drawing check knows KiCad's DIG_0 as the drawing's "DIG 0" and KiCad's VS+ as a line driver's V+
  (MAX3232), reads "SOIC 208-mil" as a width and not 208 leads (Winbond, ISSI flash), reads DFN2626-10 as a DFN with 10
  leads, and no longer takes the second read's remark that another drawing on the page is another package for a doubt.
- A metal tab's row stands for the tab's number only when no line gives a lead that number: "P5 KS", "05 KS" and
  "5 ks Kelvin source" now count as such a line too.
- The same check now sees a lead's row whatever letters its name is written in ("5 Ks Kelvin source", "5 n.c. Not
  connected", "5 Vref Reference"). A date, a heading or a value that begins with the number is still no pin.
- V+ and VS+ are taken for one pin only when no other pin's name holds either of them ("VS+_OUT", "EN[VS+]", "VSP").
- "D2PAK and I2PAK pictures are other packages" is no doubt about a TO-220 (STP55NF06L); on a TO-263 it still is.
- A figure caption that runs over several lines and names two devices ("SN54AHCT125 J or W Package, SN74AHCT125 D ...")
  no longer holds the second one as another device's drawing. Nor does the caption of a neighbouring drawing with
  another number of leads ("32 TQFP" beside ATMEGA328P-PU's 28).
- The pinout drawing check reads chips with a numbered pad in the middle (LT3652, LTC4060, LT8610): the leads are
  compared as before, and the pad only passes when the page itself says in words which net it is.
- A through-hole part whose drawing shows only the holes (Würth terminal blocks) is no longer held because the shape of the
  maker's pads is not known, or because the drawing stands for a series, when the page prints this part's own row length.
- Pads built from the maker's recommended land are released only when something compared that land: the drawing's
  printed numbers, or the second read, which is now asked to copy the land drawing too. Before, two reads that agreed
  on the package released it, so a pad centre read at twice its value could go out (code audit of 2026-12-21).
- A datasheet part whose own package name picked the standard table entry it was checked against could never be
  released: no second read was asked. It is asked now, and it decides. With an API key this is one more small read for
  such a part, and for a part with the maker's land ([datasheet] cross_check = "off" makes none).
- Two reads of a power inductor no longer disagree because one took the body with its metal ends and the other without
  (Vishay IHLP): when the pads, the pin count and the width agree and the longer body is the one built, by 10 % at most,
  the difference is set aside.
- A three-lead part whose sheet prints a pitch up to 0.08 mm off the standard land's (Diodes' SOT-23, 1.83 mm for
  1.90 mm) is no longer held as another package.
- A maker's land that prints its outer span and the gap between the pads, and not the pad length, gives the pad length.
- A pin table with a column for each package is read by its ruled lines when one of its rows runs together in the PDF's
  text (24LC256). The text alone gave the pins no common column, and the part waited for a person.
- A crystal's datasheet names its series (ABM8), never one frequency (ABM8-16.000MHZ-B2-T): that no longer reads as a
  datasheet that doesn't mention the part, when the series heads the sheet's first page. A sheet that names it further on is
  another crystal's (ABM8G's says "low cost version of ABM8 crystal").
- A note under a pinout drawing that names a package with fewer leads ("not connected in the DFN5 package" under ST's
  8-pin drawing) no longer counts as the drawing's own package, which held the M24C02 in SO-8.
- With your assistant as the reader, a part that needs only its symbol from the datasheet is released when the pinout
  drawing agrees with it, as a part that needs both already was. The agreement was thrown away before.
- A single logic gate whose KiCad symbol leaves the gate's pins without names (only VCC and GND named) can be confirmed by the maker's
  table with one column per package: the pins are called what the gate makes them (output Y, inputs A and B), and every one
  must stand in this package's own column. Tri-state, inverted-input and larger gates still wait.
- A distributor's case that lists several packages ("8-TSSOP, 8-MSOP" for a VSSOP part) no longer picks the TSSOP column of
  a pin table that has no VSSOP column.
- The second read's copy of the maker's land is compared with every pad built, a power package's tab and the thermal pad
  too, and with the pad numbers the drawing prints. A thermal pad of another size than the one built, or a land that
  fits only a quarter turn round where the body does not bear that out, waits for a person. A land that sizes only the
  tab, or a thermal pad other than the exposed pad's own size, waits too.
- A family datasheet whose page header prints the letters once ("ATtiny1614/1616/1617") is no longer taken for the
  first member's own sheet, which held the ATtiny1616 and ATtiny1617.
- Two agreeing reads no longer release a footprint when the BOM, the part search or the maker's ordering code names
  another package than both took (a BOM that says DGK, TI's MSOP-8, with both reads on the SOIC-8 drawing). The part is
  held with one line, which names both packages.
- Pin labels of two words that share the first one ("SEG D", "SEG E", "DIG 0" on a MAX7219) are placed by their own pin
  numbers in the pinout drawing's text. They were cut to "SEG" and "DIG", so the drawing never confirmed such a chip, and
  two of them exchanged were not seen there.
- A library built before chokes and arrays had their own symbol file: such a released part keeps the shared one and its
  name, unless another part uses the same file. Those are built again, and a released one changes only once you approve it.
  A choke with no Value shows its part number on the schematic.
- "T-1 3/4 T/H" in an LED's description is a lamp size, not four terminals.
- A part built while the API failed on its second read is asked again on the next runs (five at most, then with
  `--refresh`). It counted as finished before and waited for a person for good.
- A KiCad connector whose contacts are named, not numbered (a 3.5 mm jack's T, TN, S; a 6-pin USB-C's A5, A9, A12, B5,
  B9, B12) is no longer held for "no pad numbered 1" when its symbol's pins are the same names, pad for pad; a datasheet
  read of the 6-pin USB-C power receptacle (A5, A9, A12, B5, B9, B12) likewise. A jack with no symbol, a numbered
  part missing its pad 1 and a bump grid without A1 still hold.
- A castellated module on a 1.1 mm pitch (LCC-18, no exposed pad) may have 0.8 mm terminals: the 0.75 mm cap on a lead's
  width is for fine pitches and keeps its place on a 1.27 mm WSON.
- A through-hole part whose drawing prints the hole and no pad size (terminal blocks, board-mount headers, test points)
  is now built and can be released without a person: the maker's hole is kept, 0.5 mm of copper goes round it (less, never
  under 0.3 mm, where pins stand close), and a note says so. It needs a second read that agrees on the place and size of
  every hole and on the side the housing stands on. KiCad draws bigger pads on some of these parts. Holes of more than
  one size, slots, lugs and pegs still wait, and so does a drawing with a recommended land.
- A plain connector or a one-pin test point whose pins have numbers and no names is no longer held for its pin names when
  the second read of the datasheet found no names either.
- Windows: a key or sign-in stored in the same moment the setup page read the key file could fail to be stored, or be
  taken as missing. Both now try again.
- Windows: the file with the key to a running ecadlib page goes when that page ends, also when the Altium menu reads it in
  the same moment (it stayed behind).
- While ecadlib moved to another workspace, the Altium / KiCad menu or a second start could be refused for a moment
  (the file with its key was gone before the old server was). The key now stays in place through the move.
- A KiCad symbol matched by its name and a suffix no longer brings its sister part's footprint: when the datasheet's
  ordering table lists the two part numbers with different outline numbers or drawing codes, the part is held and the line
  names both (NXP PCA9306DP is SOT505-1, PCA9306DP1 is SOT505-2, 0.9 mm narrower; the part search calls both "8-TSSOP", so
  PCA9306DP1,125 was released on the wrong one). A suffix that the table gives no other package holds nothing.
- A datasheet read that names a doubt ("not sure this drawing is of this part", "pitch: could be 0.65 or 1.27") now waits
  for a person whatever second read agrees with it. With another model's second read and a standard footprint it was
  released, and so was a standard footprint picked by a pitch or lead span that only one read gives. Only a plain blank
  for a size the standard footprint brings itself (terminal length, hole size) may stay open.
- Altium symbols: a pin name with the datasheet's minus sign (REFIN1(−), IN−) is written with a plain "-". It came out
  as "REFIN1(?)".
- The bar over an active-low pin name is also looked for on a page of the pin table that the reader was not sent (AD7124-4:
  the rows of CS and SYNC were on it, and the part was held because one read had left the bars out).
- Two agreeing reads by your assistant now also release a part whose read left a number blank that its footprint does not
  use, because a checked KiCad land is built in place of the read's pads (GBU4A, KBU4A). That already held for any other
  second source. Both reads must have given the sizes the land was picked by (body, pitch, pin count, exposed pad), and
  the release goes when the read's own pads are built after all.
- `ecadlib mcp --http`: a refused request (wrong origin, no token, not JSON) gets its answer on Windows too. The connection
  could close before the request was taken in, and the client then saw "connection aborted" in place of the reason.
- A held datasheet read now says what to check: the package, the pads or the pin names, and why nothing separate confirmed
  them ("the pads: the drawing could not be read in full (lead span)", "the pin names: ... the pinout drawing has not been
  read yet"). Before, the line only said to compare the read with the PDF. It changes no release and asks no model.
- A power package whose metal tab one read counts as a pin and the other does not (4 or 3 pins in SOT-223), or that the
  drawing calls "mb", is built on the land that numbers the tab as the drawing does, and that difference alone no longer
  asks a person to confirm the datasheet is this part's (LM317DCYR, BUK9Y4R4-40E). The tab's name still has to agree.
  A pin table that says "TAB" in every column, with the same numbers in each, no longer waits for which column is this
  part's (LM317 in SOT-223, whose drawing calls the tab 4).
- When KiCad's library server answers "too many requests" or drops the connection, ecadlib waits and asks again (twice).
  One such answer used to leave the part without the symbol and footprint KiCad has. If the server still does not answer,
  the held part says so and to run again, not that there is no symbol for it. The next run builds such a part again, also
  when another source had given its footprint.
- Pin tables: another package's pad row, a sister device's rows or bar, and "IOx" names no longer hold a right symbol. A
  no-connect pin the maker orders grounded is named GND/N.C. Long datasheets always send the page with the full part number.
- KiCad symbols matched by name are confirmed from more datasheets (tables in two halves, "nRST", letters a PDF puts on the
  wrong line, other dies' pages left out) and take the maker's pin names when its table and drawing both print them.
- Pin names are also proved from the drawing captioned for the part among its sisters', onsemi's pin style list (MOSFETs), a
  trimmer's numbered schematic and a single diode's drawn symbol.
- Two reads that agree on pad numbers no longer prove which side the drawing was seen from: both had taken a choke's
  underside for its top. Such a part waits for the drawing's own printed numbers. Differences that build nothing (an outline
  over the leads, a pad called "3,8", + and - as numbers, a cut corner) no longer count as disagreement.
- Pads built from a datasheet are released in more cases where the maker's drawing proves them: long switch pads, one-row
  resonators, locating holes and pad numbers KiCad's land confirms, and capacitor land tables.
- Parts whose reads were right are now built: round cut-outs in two-pad lands, holes printed at each pad, 3 and 5 mm LEDs,
  plain diodes with a named case, USB Micro-B shell pad 6, lettered audio jack pads. A body side with a tolerance grows once,
  not twice.
- Two pads that a datasheet read gives with their round cut-out (Würth WE-TPC coils) now agree with a second read, which can
  only give the rectangles round them, when the datasheet's own drawing shows that cut and prints its radius.
- A body outline that a read draws a quarter turned on its own pads is held, where its leads' span or pads on four sides show
  it. Two reads that take the body's sizes by letter (D, E) agreed on it before.
- A bar over one function of a pin's name (DS3231's INT/SQW) is read when the datasheet prints it with a font of its own.
- KiCad's active-low bars always stay; a symbol that differs from the datasheet only by such a bar is confirmed
  only when the sheet's own words call that pin active low.
- The look at the drawing understands a series' hole pattern with this part's own row, and a SOT-23's leads measured from the
  middle.
- Second reads that give a two-row no-lead body's sides by their letters no longer disagree when its pins fit only one way. A pin
  row that prints a name both with and without a bar proves neither.
- A two-pin part whose housing stands on one side is held when the maker's land prints both pad numbers the other way round, also
  when its pins are only called 1 and 2.
- Sheets that also sell a reversed-polarity version, and lands drawn from the solder side, prove no pad order. A fixed-voltage
  regulator never takes the adjustable version's pin drawing.
- One row of three or more pads, numbered from end to end, where the maker's land prints no numbers at them: a second read that
  gives every pad the same place and size no longer ends in a hold when the separate look at the drawing copies the numbers
  from another view and they are the read's own (CSTNE8M00G550000R0).
- The check against the leads' drawing took a foot printed only as a least length ("0.75 MIN") for its real length and called the
  maker's own land wrong (LM317DCYR). The foot now counts as that long up to the edge of the body.
- A transistor drawn with G, S and D (or B, E and C) on a SOT-23 outline and no pin numbers takes that order when the
  letters' places in the PDF's text give the package's usual one and `Top View`, never `Bottom View`, is printed by that
  drawing (DMG3415U, DMP2035U, DMG2305UX). Letters that are only part of a picture still hold the part, whatever two reads
  say. So does any place in the text that puts a pin number beside another terminal, an order in words, talk of swapped
  or mirrored pins, a view of the page from below or behind, or a sheet that does not print the part's very number. A sheet's own document number is no longer taken for another part's number.
- The numbers-only symbol of a tactile switch with one contact between two pads (434121025816), or of a piezo transducer
  the sheet calls externally driven (CMT-1603-SMT-TR), needs no pin names to be confirmed: which pad is 1 changes nothing.
  The kind comes from the part search's whole description, never from the read; any name, polarity, lamp, joined pad or
  third pad, in the read or in the sheet's text, holds the part as before.
- A tact switch whose datasheet read says its joined contacts as two whole pairs ("pins 1 and 2 are common, pins 3 and 4
  are common"; "1-2 are one terminal, 3-4 the other") is compared with KiCad's own land for its series like one that says
  "connected": every pad's place and size, and the pads KiCad's numbers join, must be the read's (TL3342).
- A plain transistor on a TO-220 land whose sheet prints G D S (or B C E) along the leads of its TO-220 picture and no pin
  numbers takes that order from the PDF's text, when it is the package's usual one, the page names this part and package
  alone and no sentence says otherwise (FQP30N06L). A picture seen from the back (S D G) or a legend gives nothing.
- A single MOSFET on SOT-223 whose printed pin numbers two reads give alike is confirmed when it is G D S with the drain on
  the tab, 4 (STN1NF20). Any other order, and a bipolar transistor, is held as before.
- A four-pad crystal on other pads than 1 and 3 (ABS25: 1 and 4) is confirmed when a sentence of the sheet gives the pads
  that are not connected or grounded, the symbol has the same, and KiCad's own land, which the part is built on, numbers
  the maker's pads the same way round. "Not connected to each other" is no longer read as "not connected".
- A part whose pins come from a table or the text of its datasheet is held when another page of the same PDF gives them
  otherwise: a sentence that names the part and its pin, or an ending the sheet sells as the reversed pinout. For a
  transistor any place counts that puts a pin number beside another terminal ("pin 1 is the source", "1 - Emitter,
  2 - Base, 3 - Collector") or speaks of swapped pins. Until now only pins read off an outline drawing were compared
  with the sheet's words. A list of all three pins is read however it is written ("1S 2G 3D", "1 2 3 S G D", circled
  numbers, Chinese or Japanese names), beside a letter drawing too. The rows of the sheet's own table, the words of its
  drawing and the list of lead orders a maker prints with a case ("STYLE 6: PIN 1. BASE") are no contradiction.
- The pins of KiCad's BAV99 and of 125 more of its diodes (SMAJ5.0A and its series, SM6T, 1.5KE, general double diodes) get
  the names KiCad draws them with. Its library calls the BAV99's anode "K" and its cathode "A", and an SMAJ5.0A's cathode
  "A1". The drawing and the pin numbers were right, and so is a board wired in the schematic; a script or an assistant that
  goes by the names turned the diode round. A diode already released keeps its names until you build it again
  (`librarian BOM --refresh PART`), and that change waits for your approval.
- A KiCad footprint whose hole is smaller than the least size the maker's drawing prints is held, unless the drawing shows that
  the lead goes in: a lead it calls square or round, at its thickest, a square one over its corners. Such a part is released with
  a warning that gives both holes. Until now a 1.0 mm hole passed for a printed 3.0 mm as "up to 0.00 mm from the maker's printed
  land", because it was compared with itself. A hole inside the maker's printed tolerance is no longer called another size (JST
  PH: KiCad's 0.75 mm for 0.7 to 0.8 mm).
- In 35 of KiCad's symbols some ground and supply pins got lost on the way to Altium (TPD4E02B04DQA, TPS3430WDRC, CH334U, OPA858xDSG,
  the memory MT41K256M16TW), with 0.3.0 and 0.3.1 in 23 more (the bare ESP32-S3 chip, CH340K, TPS782xxDDC). KiCad draws such pins
  on one spot, shows one and hides the others; every version up to 0.4.1 wrote the hidden ones without a net, so their pads stay
  open and nothing says so. They are joined to the shown pin now, as in KiCad.
  **An update does not repair a part you already have, it holds it and names the pins.** Build it again with
  `ecadlib librarian BOM --refresh PART`, then approve the change with `ecadlib part approve`. On a board that already uses such a
  part, check that the pins named have their net. If your library was made by 0.3.0 or 0.3.1, run your list twice: the first run
  also holds a few parts that are right (STM32F205), because those versions did not keep which pins KiCad marks as not connected.
- The release check holds every part whose Altium symbol hides a pin and joins it to no net, also a symbol of your own. Pins called
  NC or NIC and those KiCad marks as not connected may stay hidden.
- **Picking another symbol for a held part no longer lets a wrong footprint out.** Many parts get the footprint that KiCad names in
  the symbol its name search found. When that symbol was only a near match and you picked another one (`ecadlib resolve`, or Pick in
  the review), the part went out ready with the footprint of the symbol you had just replaced: a SOIC-8 land under the symbol of the
  MSOP-8 variant. Now you are asked, and so you are whenever the library draws the symbol you picked for another footprint than the
  one built. A picked symbol also no longer lifts a question about the footprint itself (an SS34 whose maker nobody names, a part that
  its own datasheet lists in another package). Pick the footprint too, the one built or another, and these questions are settled: the
  part goes out and later runs do not ask again. A footprint you picked is no longer held because the symbol names another one. A part
  that is released already stays as it is while the symbol waits, and the footprint you pick releases the two together. Every version up
  to 0.4.1 released such parts. **The next run of your list asks about the ones that are in your library**, each once: pick the footprint
  or release the part as it is, and it goes out again.
- `librarian BOM --refresh PART` draws a symbol you picked by hand anew from its library, with its pin map. Until now it stayed as an
  older version had drawn it, and the part was proposed without its footprint, 3D model and datasheet link.
- A pick for a released part that still waits (its pins do not fit, or a question is open) is built again as what you picked. One that
  you rejected, or took back with `ecadlib part revert`, does not come back unless you pick it again, and what you had picked and
  released before it stays. Every version up to 0.4.1 released the old drawing under the name of the refused symbol as soon as the
  description of the part changed. Picking the released symbol again ends the wait of another one. Resistors, capacitors and coils
  share one symbol file: there a waiting symbol is decided for all of them (`ecadlib part approve` or `part reject`).
- When the BOM line of a released part has changed, a symbol you pick for it no longer lets out the footprint your assistant picked with it,
  nor the other way round: the part waits until you approve the change or pick that half too. `ecadlib part approve` takes such a
  change now and answers the questions that `ecadlib part show` lists with it; until now it refused every one that had a question open.
- **A symbol that was repaired after its release now reaches Altium 365.** When all that changed was which pins are hidden, the net of a
  hidden pin, the unit a pin belongs to or the shape of a pad within the same outline, `altium365 push` said `up_to_date`, sent
  nothing and noted the change as published, although a person had approved it. The supply pins that 0.4.0 and 0.4.1 hid without a net
  (see above) would have stayed so in your workspace. Such a change is sent now, once, as a new revision of the same component. A part
  that did not change, or whose change still waits for you, is left alone as before. A part that 0.3.0 or 0.3.1 released to Altium 365
  is still refused, because those versions kept no record of it: replace its symbol there by hand. A change of only these things that
  you approved and pushed with 0.4.0 or 0.4.1 is not sent afterwards, because those versions noted it as published: replace that symbol
  there by hand, too.

### What changed from 22 November to 21 December

#### Added

- **Real-part scoreboard, run on every PR.** `ecadlib eval scoreboard` replays real recorded datasheet reads (your
  assistant's reads of the 12 December 30-part BOM: first read, second read, pin drawing read) offline through the
  real checks and build, scores each part against KiCad's library footprint and symbol (pinned commits; truth written
  from the datasheet where KiCad has none, marked unverified) and prints a table: released and right, released and
  wrong, held with a right read, held with a wrong read, not built, plus whether the second read agreed and whether
  the first read alone was right. The new `scoreboard` CI job fails when a part released and right in
  `ecadlib/eval/baselines/realparts-e2e-1212.json` turns wrong or a part is newly released and wrong (`--update` locks a
  deliberate change in). No PDF or PDF text is committed. The optional KiCad job loads every footprint and symbol it
  builds in kicad-cli and pcbnew. Baseline: 7 released and right, 0 released and wrong, 11 held with a right read,
  12 not built; see [docs/benchmark.md](docs/benchmark.md#real-part-scoreboard-every-pr-offline-free).
- **A replayed second read of your assistant counts as your assistant's.** `eval run --replay` of a recording marked
  `reader: assistant` gives its second read and pin drawing read to the cross-check as your assistant's (self-checked,
  released only as two agreeing reads), never as an independent source; a replay never sends a pin drawing read.
- **Every MCP tool in the guide.** [docs/mcp.md](docs/mcp.md#every-tool) now has a table of all 58 tools: what each
  does, whether it changes nothing, writes in the workspace or may overwrite something, and whether `--tools core`
  keeps it. 21 tools (`doctor`, `part_candidates`, `preview_footprint` and others) were named nowhere in the docs, and
  the guide said "about 50 tools"; `ecadlib mcp --help` said core has 24 tools (it has 27). Both counts now come from
  the server, and a test fails when a new tool has no row.
- **Your assistant can open the ecadlib page for you.** When it asks for your yes (a sign-off, a release anyway, a
  paid run), it now calls `open_ecadlib_page`, which opens ecadlib's page in your browser at that request, so you no
  longer need a terminal and `ecadlib start`. It approves nothing: you answer on the page. Without `--workspace`, `ecadlib mcp`
  now uses the workspace picked on the setup page, the same one the page shows, and `workspace_info` says where its
  workspace came from. See [docs/mcp.md](docs/mcp.md#which-workspace-and-opening-the-page).
- **`put_datasheet` over MCP.** When ecadlib could not download a datasheet, the read asked the assistant to save the
  PDF at a path, which Claude Desktop and claude.ai cannot do, so the part stayed stuck. The new tool takes a link
  (downloaded with ecadlib's usual checks) or the PDF itself, checks it is a whole PDF that opens and names the part,
  and saves it where the next `assistant_reads` picks it up. It also works for a part with no datasheet link at all
  (`assistant_reads` now lists those). A scanned PDF with no text is saved but said unconfirmed, and its part held
  until you check it.
- **Stopping a slow call from the assistant.** When Claude Code, Codex or another client gives up on an ecadlib call
  (its timeout, or you pressed Esc), ecadlib now stops the work too: a librarian run or the free datasheet reads stop
  at the next part and keep the finished ones, instead of running on unseen. The MCP guide now says plainly that
  progress updates come over stdio only, not over `--http`.
- **Ready-made prompts over MCP.** Claude Code now shows ecadlib's `bom_to_library`, `read_waiting_datasheets` and
  `why_held` as slash commands: the assistant walks a BOM through triage, the librarian, the free datasheet reads
  and the release check, or explains why parts are held. Each tells the assistant never to approve or release a part
  for you and to stop and ask wherever ecadlib asks you; it ends by sending you to ecadlib's page for the sign-off.
- **Add ecadlib to Claude Desktop, Claude Code or Codex in one click.** The setup page has three new buttons next to Add to Altium and Add to KiCad: each shows what it would add to that assistant's settings and writes only when you press Write it (the old file kept as `.ecadlib-bak`, your other servers and comments untouched). There is also a Claude Desktop extension: `python3 scripts/build_mcpb.py` builds `ecadlib-<version>.mcpb`. See [docs/mcp.md](docs/mcp.md#installing-it-in-one-click).
- **Your assistant can put the library into KiCad and your Altium DbLib folder.** Over MCP the library stopped in the
  workspace: KiCad's tables and a DbLib folder needed `ecadlib kicad-install` or `ecadlib dblib-sync` at a terminal. The
  new tools `kicad_install` and `altium_dblib_sync` first show what they would change (the KiCad versions found, the
  library table rows and path variable, every file written, the parts left out and why), and change it only after
  your yes on the ecadlib page, writing nothing but the files that list named. Both are in `--tools core`.
- **MCP `altium_put_in`: an assistant hands parts to the Altium open on the same PC.** It goes through the ecadlib
  menu your own setup installed (Add to Altium, or `altium-menu install-menu`, which now notes its folder): `mpn`
  builds one part as *Add part from MPN* does, `bom` fills the library from a BOM in the workspace as *Fill the
  library* does. The job runs like the menu's own, is left as *Keep working* leaves one, and the running Altium is
  asked to finish it (`wake`); Altium asks you first (FinishBackgroundJob asks before it puts in a job an assistant
  made), and only after your yes builds the library files and installs the library. Busy or closed Altium: the next
  ecadlib menu entry offers it. Windows only; it never starts Altium and never releases to Altium 365. Rebuild the
  menu (Add to Altium again) so its script asks; an older menu is refused.
- **HTML BOM pages are read.** A BOM saved as a web page (KiCad's HTML BOM script, KiBoM's HTML output, Altium's
  HTML export, or a web tool's `.xls` that is really HTML) was refused with "open it in Excel". ecadlib now reads the
  page's BOM table itself, merged header cells included. A page with no BOM table (an interactive BOM), with two
  BOM tables, or with cells that cannot be read for sure (a table, form field, struck-out or hidden text inside a
  cell) is refused with a clear message rather than guessed. Found on real open-source BOMs: 16 pages now read.
- **`edit_footprint` over MCP.** A held through-hole part whose datasheet prints no hole said "confirm it with
  `ecadlib fp-edit ... hole`", which an assistant with no shell (Claude Desktop) could not do. The new tool shows the
  pad table and asks you for the hole, renumbered pads or pads on one net on the ecadlib page, as `approve_part`
  does; your yes saves the edit under your name. It never saves an edit by itself, and the part still waits for your
  sign-off. See [docs/mcp.md](docs/mcp.md).
- **Free datasheet reads over MCP.** Claude Code, Claude Desktop and Codex can now read the datasheets themselves,
  with no API key and nothing billed: `assistant_reads` runs the librarian and lists the reads waiting,
  `assistant_read` hands one over as page pictures, their text and the answer's schema, and `assistant_answer`
  checks the answer and saves it. The answers go through the same parser, cross-check and holds as a paid read.
  The librarian now also asks for these reads when it runs `--offline` (they send nothing anywhere), so a PDF you
  already saved is read without a network. An answered read that still builds no part is listed with the
  reason, so the assistant can fix it. See [docs/mcp.md](docs/mcp.md#free-datasheet-reads-your-assistant-reads-them).
- **Old Excel `.xls` BOMs** (Excel 97-2003) are read like `.xlsx` ones: a cover sheet before the BOM, title rows,
  house column names, hidden sheets and columns left out, merged cells filled down, numbers as typed. `xlrd` (BSD-3,
  pure Python) is a new dependency for this; an older install says `pip install xlrd`. `ecadlib init` also learns
  from `.xls` BOMs and from an Altium DbLib's `.xls` table.
- **A datasheet with no package drawing gets the drawing its product page lists** (Neutrik's connectors in the
  110-part benchmark: the product sheet the BOM's page link gives has photos only, and the drawing is a PDF of its own
  on the same page). When the BOM links a maker's product page and the PDF it gave holds no drawing of the part's
  package, the page already fetched is looked at again (its links read from where it was served) and the first PDF on
  it named for the part (its whole part number in the file name or the link's text, with nothing after it but a sheet
  number, a revision or a drawing word; never a 3D model, certificate, manual, catalogue, notice or a file on another
  host) that is short and about the part is appended like a package document. No search and nothing billed. The review
  names it, and the part waits for a person's look.
- **A ball-grid part whose datasheet has no ball map gets its pins from the maker's pin-out file** (FPGAs and CPLDs:
  EPM240F100, EPM1270M256, ICE40HX8K-BG121 and M2GL090T-FG484 in the 110-part benchmark were held with no pins, because
  their datasheets point to a file of its own). When a read of a BGA names fewer than half its balls, ecadlib looks
  for that file on the part's product pages (the BOM's links and the page its datasheet came from), then, with
  `[datasheet] web_search_pinout` (on by default, and only while `web_search` is on), with one web search billed like
  the datasheet search and counted in `max_cost_usd`. A spreadsheet (XLSX, XLS), a text table (tab, comma or space
  aligned) or a PDF table is read only when its own heading names the device (never its family alone, a letter-suffix
  variant such as EPM240Z for EPM240, or another density beside it), exactly one column is this package's (its code, or
  its pin count and kind: F100 is "100-Pin FBGA"), every ball of the read's grid is given once with a name on a line of
  its own, and two files that read give the same pins. Intel's own PDFs read (checked 12-08 against the real EPM240 and
  EPM1270 files, and Lattice's iCE40 workbook, with no ball named otherwise than an independent reading of them): two
  package headings set close enough to read as one ("100-Pin FBGA 100-Pin MBGA") are cut apart over their own balls,
  and a long list of pin numbers run into the next column's balls is cut where that column starts. A table with a
  second header in it, a cell wrapped over two lines (the first row's too), a footnote mark left in a name (a raised
  digit in a PDF, a superscript in a workbook, XLS or XLSX, in UTF-16 too), two columns' headings run together in one
  header cell, a name, optional function or bank of two words (a column set close runs into it: "CLK I", "12 IO"), two
  balls in one cell with no comma between them, a bus index or active-low star glued to a name (DQ[0], WE*: never cut
  off as a mark), a heading naming another device beside this one (5M240Z beside EPM240, EPM240Z beside EPM240G; a
  list of the device's own variants or ordering codes reads), two columns that fit the package (never told apart by
  the first row's cells) or a ball the datasheet itself names otherwise (a word or a digit more: "20 TMS", "CLK10" for
  CLK1) refuses the file, and a caption under one table is never the next table's heading. Anything else gives no pins: the part stays held, never with half a symbol. A generic I/O name becomes
  KiCad's IO<bank>_<ball>[/function]. The pins always wait for a person's look, and a second read of the datasheet is
  compared only with the balls the datasheet names. The file that gave the pins is kept in `web_search.json` as
  "<part> pin-out file" (and on disk with the PDFs: only that file), and read first on every later run, offline too;
  what a search found is saved before anything is downloaded, so a stopped run never pays for it again; a search that
  gave no pins is not made again for 30 days for that datasheet, and the links it found that may still give a file (a
  site that was down, a web page, two files that disagree) are tried again for free; a search whose answer can't be
  read or priced is billed once at its worst case and remembered as finding nothing (the datasheet and package-drawing
  searches too), and one datasheet downloaded on one run and sent as its link on the next is searched for once. A
  generic I/O pin's bank is its number however the file writes it ("B1", "Bank 1", "I/O Bank 3A"). A part makes 12
  downloads at most for it, 16 MB each (a
  product page 8 MB), and its product pages leave half of them for the links kept and the search's; a file a download
  way gets (browser headers, curl_cffi, the browser) is the file, read to 16 MB at most whatever way gets it. A
  workbook's cells are counted whatever its sheet parts are named and however they are written. No search is made by an assistant's read (`--read-with-assistant`), an offline run or an
  estimate, and an `ecadlib eval` re-score or replay downloads nothing (it reads the file a live run kept). See
  docs/librarian.md.

#### Security

- **A footprint an assistant saves over MCP now needs your yes.** `approve_footprint` used to save whatever land the
  assistant passed, under any name, and the librarian then used it ahead of KiCad's library and the standard table and
  released BOM parts on it with no hold (a 1206 land was released for an 0603 resistor in the review). The call now
  only asks: the ecadlib page shows the name, pads, pitch, span and body, whether a footprint of that name exists
  already, and which parts of your plans would take it, and saves it on your Yes. The list of parts is worked out
  when the page shows the request, from the plans as they are then, so it is also right for a request asked before
  the librarian ran; it is part of what your Yes is checked against. A name KiCad's library or the standard table
  already has is refused over MCP, and again when you answer. `preview_symbol` with `save` asks the same way, and the
  page lists the symbol's pins (number, name, type; the first 100) so you can check them against the datasheet. The
  page's own footprint generator and the command line are unchanged. See
  [docs/mcp.md](docs/mcp.md#what-only-you-can-grant).
- **A BOM line that names a KiCad or standard-table footprint keeps it.** A footprint saved in the workspace under
  another name (`R_0603_ACME`) was taken, by its package, for a line that names `R_0603_1608Metric` exactly, and the
  part was released on it. A workspace footprint is now matched by package only for a line that names no KiCad-library
  or standard-table footprint (an empty cell, `0603`, a name no library has); it is still taken by its own name. A
  library you give with `--lib` is used as before.
- **Your Yes on the page is for exactly what it showed.** The answer used to name only the request's id, so a request
  file changed between the page showing it and your click was carried out as changed (a $0.50 approval became
  $5,000 in the review). The page now sends back a fingerprint of what it showed and the answer is refused when the
  request, or the hold reasons it lists, are different by then. A grant is bound to the request's own content and to
  the workspace the page runs in, never to what the request file claims.
- **A request is tied to the part as it was when asked.** A release anyway, a sign-off and an OK to write held parts
  now carry a content stamp of each part they name. If the assistant rebuilds a part while the request waits (by
  replacing a datasheet answer), your Yes is refused, an OK given before no longer counts, and it must ask again.
- **Datasheet links written so that two programs read two servers are not downloaded.** A link such as
  `http://127.0.0.1:80\@datasheets.example.com/x.pdf` passed the check as `datasheets.example.com` while the download
  went to this computer (or a router, or a cloud metadata address). A backslash, blank, control character or `user@`
  part before the path now refuses the link, also for a page's PDF link and a redirect. So a link with a login in it
  (`https://user:password@host/x.pdf`) is no longer downloaded: take the login out, or put the PDF in the datasheets
  folder. A server name with letters outside ASCII (`www.würth-elektronik.de`) is downloaded as before, checked under
  the name it is sent to; one that two programs encode as two names (`straße.de`) is refused.
- **`ecadlib mcp --http --no-auth`** refuses a request from any web page, also one on another local port, unless its
  origin was given with `--allow-origin`; every POST must be `Content-Type: application/json`.
- **A cache key that is not a plain file name is refused**, so a changed `job.json` in a datasheet request folder can
  no longer name a file outside the workspace to delete.
- docs/mcp.md and `ecadlib confirm` now say plainly that the page confirm stops an assistant that has only MCP, not
  one with a shell on your account.
- **Crash-report endpoint: a counter gets its expiry in the same step it is made**, so a store failure no longer
  leaves one behind for good; one address written in different forms counts once.
- **Privacy text (version 1.5) names every outside host the code asks** and states the crash-report limits. A test
  reads the hosts out of the code and fails when the privacy texts do not name one.

- **A very long BOM cell no longer ties the BOM reader up.** A cell thousands of characters long, cut into short
  pieces by `/`, ` - ` or brackets, was compared piece by piece with every maker name, and one cell could take
  minutes (a megabyte cell took two). A text over 200 characters is not a maker's name and is no longer compared.
- **The setup page's key check does not follow a redirect.** `requests` takes only the `Authorization` header off a
  redirect to another server, so an `x-api-key` would have gone along. The check now stops at the redirect.

From the 2026-11-23 code review. None of these was seen being used.

- **The local page needs this run's key.** A program on the computer that was not opened by ecadlib is refused (it
  could swap the stored API key, start a paid read or move the workspace). The page opens as before from the app, the
  command line and the Altium / KiCad menus; an address typed by hand in a fresh browser shows "Open this page from
  ecadlib". Values from files are shown as text, and only the page's own script runs. The key is kept in the browser
  tab, not in a cookie (a cookie of 127.0.0.1 goes to every local server), and on Linux a program of another account
  is refused outright.
- **A key goes only to the service it is for.** A settings file in the current folder can no longer send a stored key
  to another server: a gateway of your own needs `ecadlib keys allow NAME HOST` once (or `ECADLIB_KEY_HOSTS`). The cost
  dialogs name the server. The Altium 365 sign-in token is sent only to Altium's own servers; the headless browser
  checks every redirect, in frames too, and a popup requests nothing. An address written so that two programs could
  read two servers out of it (a backslash, a `user@` part) is refused.
- **Over MCP the person approves, not the assistant.** A release anyway, a part approval and a paid read asked by an
  MCP client wait for `ecadlib confirm ID` typed at a terminal. `save_rules` over MCP takes only harmless settings.
  What `ecadlib confirm` shows is plain text (no control codes from the request), and its question names what "yes"
  records.
- **A release anyway needs a reason** and is recorded in the ledger with who and when; an `allow` block written into
  plan.json by hand no longer counts. Parts released anyway before this version are held until released again with a
  reason (`ecadlib release-check --allow PART --reason "why"`).
- **Crash reports:** nothing of the sender's choice reaches a public issue (error names and the OS come from fixed
  lists), new issues are limited per address, and a browser page cannot file them. The saved report blanks webhook
  addresses, folders outside ecadlib's own and short keys.
- **Windows:** the KiCad and Altium runners no longer start `ecadlib`, `python`, `git` and the like from the project
  or current folder. Run "Add to KiCad" / `ecadlib altium-menu build` again to get the new runner.
- **Privacy text** now lists the part searches that need no key (jlcpcb.com, jlcsearch.tscircuit.com, lcsc.com), the
  datasheet hosts and the crash-report store; the address hash is keyed.

#### Fixed

- **A maker's land left in a read's notes is asked for, and three plain DIPs are built instead of held** (110-part
  benchmark, all still held for a person). LTV-352T's paid read of 8 December wrote the maker's land in its notes and left
  the lead foot blank, so the read failed and EasyEDA's land, 0.7 mm off, was used: such a read is now asked once for the
  land itself, and is never built on IPC pads while its notes give a maker's land. 16550, 27C256 and AM26LS31CN said
  honestly that no hole or land is printed and were held with nothing built: a DIP named with its sizes
  (PDIP-40_13.97x52.58mm), a DIP drawn with its body and lead span but no land, and an unread "pad_table pad size" now
  get KiCad's plain DIP land.

- **Saved datasheet answers survive an update.** Upgrading from 0.4.1 would have asked for (and billed) every datasheet
  read again: the 12 December change to the reading instructions (#405) left only the answers from before 30 October
  recognised. Every version whose answers still count is now listed (`datasheet.SCHEMA_HISTORY`), for paid reads and for
  your assistant's, and a test fails when the instructions change and the new version is not added.
- **A do-not-fit line gets a free read from your assistant** (#440). A line at quantity 0 skipped the datasheet read so
  no paid read was spent on it, which also skipped your assistant's free read: the ESP32-C3FH4 at quantity 0 was told
  a read would be listed and none ever was. A paid reader still skips it. A password-protected PDF handed to
  `put_datasheet` is now refused with a plain message instead of "FileNotDecryptedError".
- **An image-only drawing page under the running header is sent to the read** (#439). TI's TPS2120YFPR package
  outline is a picture with only the page header and footer as text, so it was not taken as a drawing page and the
  read had no body size or ball diameter.
- **`put_datasheet` no longer promises a read that never comes** (#438). For a part already built from a standard or
  KiCad land (the MMPC0402-1R0MT 0402 inductor) it said a read would be listed; it now says no read is asked, why the
  part is held, and that comparing it with the datasheet is up to you.
- **An exposed pad the datasheet marks Do Not Connect is no longer a symbol pin** (#437). The 12-08 paid read of LTC2942-1 gave
  the pad as a 7th symbol pin "EP" typed no-connect; the datasheet says "Exposed Pad (Pin 7): Do Not Connect" and
  KiCad's symbol has the 6 leads. A read's exposed-pad row typed no-connect, or named do-not-connect and not a net,
  now leaves the symbol (with a review line) and stays a pad of the footprint. A pad on a net stays a pin.
- The datasheet text check now reads a pin-table row that names a range of pins ("1I0 to 4I0  2, 5, 11, 14", only when the names and numbers match one for one and rise in order), a row glued to the end of the line above it ("...as possible.IO2 5 2"), and a table that runs onto the next page with one column per package when its header names this part's package; such parts can now be confirmed instead of held.
- An unread housing outline is not an unread hole. A read of the RM51-3021-85-1012 relay listed its pad table's body (where the housing sits around the pins) as not clearly dimensioned, and that was taken to mean the hole sizes were unread, so the part was held as printing no hole size although its drawing prints 4 x 1.3 mm holes. Only the pad table itself, or a part of it other than its body, outline or housing, now counts as the holes left unread; the relay is still held, for the right reason (the drawing prints the hole but no pad size). MCP test 2026-12-15.
- A DIP with a pin place left out is a plain DIP. ST's VIPER06XN (DIP-7: a DIP-8 with pin 6 left out for the high-voltage gap, KiCad's DIP-8-N6_W7.62mm) was held three times on a right read: "pins missing ['6']", "name DIP-8-N6_W7.62mm says 8 pins, pin_count is 7", and then a build failure because KiCad's DIP holes went only into a table numbered 1..N. The pin and name checks now take the read's own pad-table numbers, and each pin is placed by its number in the full DIP (pads 1-5, 7 and 8 at KiCad's places, 1.6/0.8 mm). This holds only when the part says the place is left out: KiCad's -N suffix (DIP-8-N6), an odd DIP count (DIP-7) or a note that the pin is removed or omitted; a plain DIP-8 read that drops a pin is still held. MCP test 2026-12-12.
- A datasheet is cut to its picked pages even when a link inside it trips pypdf. Espressif's ESP32-H2 datasheet has links naming a page whose box is an indirect object, and pypdf 7.4 failed while writing them; the cut was refused, all 68 pages went whole, and the assistant's free read was shown the cover and contents instead of the package drawing on page 64. The cut now retries without the link annotations (notes drawn on the page, its own words, stay). MCP test 2026-12-14.
- A chip's printed land is checked against its length, where its pads are. The "pads past the leads" check measured a two-terminal part's pad_center against body_width, so Quectel's YC0010AA chip antenna (5.2 x 2.0 mm, pads 2.6 mm from the centre) was refused against its 2.2 mm width. Chip and molded parts are now checked against body_length, in the read's review and in the footprint check; a land past the ends is still caught. MCP test 2026-12-14.
- A read's own pads that no read compared are no longer released on two agreeing reads by your assistant. For an in-line bridge whose case gets KiCad's land, the check of the read's guessed pads is waived, since those pads are not built; when the librarian builds them after all (the symbol came from another source), the part waits for a person. The release on two agreeing assistant reads (#397) lost that waiver and released those pads, flagged only as not checked by a person. With KiCad's bridge land built it is still released, flagged.
- A read's note that a pad's own size or place was not printed holds the pads again. Since outline and keep-out notes stopped holding the copper (#396, #402), notes like "mounting pads: no copper dimension given" (taken for a keep-out by its "no copper") or "body outline and pad 3 width not dimensioned" (taken for an outline note) no longer held the read: its pads were built as it guessed them, and no wider read was asked. They were still not released without a person. The outline and keep-out notes themselves are unchanged.
- A mounting or shield pad is never pin 1. Since a connector's lettered contacts can have their pin 1 at the first lettered one (C1 of a SIM socket), mounting pads named MP1, MP2, MP3 counted as lettered contacts too: a footprint with pins 2 and 3 and no pin 1 passed the footprint check and the release check's "no pad numbered 1" on MP1. Mounting and shield pads are now left out of that rule.
- A pad with no number is no longer counted as a numbered pin. The check read is told to give a pad the pages do not number "number": "", and ESP32-S3-MINI-1's 8 unnumbered centre GND pads, sent so as thermal, made "pin_count is 65 but the table has 66 numbered pins", so the part could never build. The pad-table check, the footprint description and the accuracy gate now count only pads with a number. MCP test 2026-12-15.
- A part number's trailing suffix is no longer read as a pin count. name_facts took the last number of any name, so a read named ESP32-S3-MINI-1 (65 pads) got "self-check: name ESP32-S3-MINI-1 says 1 pins, pin_count is 65", and ESP32-WROOM-32 said 32. The count is now only the number straight after the package family (SOIC-8, QFN-32-1EP, DIP-8-N6, SOT-23-5, TO-220-3). MCP test 2026-12-15.
- A three-terminal part's pin list printed "1- Ground/Adjust / 2- VOUT / 3- VIN" now confirms its pinout, and its pin 3 is no longer taken for an exposed pad. AMS1117-3.3 (SOT-223) was held as "pinout from family table" with "page 1's table names 2 of 3 pins: the exposed pad VI=3 is not printed as this part's exposed pad": the text check read no row where the number has a dash glued on, knew no "Ground/Adjust" as the ground pin, and with no pin count took the last of three pins for a pad. MCP test 2026-12-15.
- release_check.md says why the datasheet reader built nothing when it tried. MCP1725 (its two reads disagreed), ESP32-S3-MINI-1 (its read failed a count check) and R-78E (the datasheet prints no pad size) said only "There is no symbol for this part yet. Next: ... let the datasheet reader draw one"; the reason was in review.md alone. The reader's own reason now comes first, the no-symbol / no-footprint lines no longer send you to the reader, and a read that built nothing is no longer told to "try again later". MCP test 2026-12-15.
- **A pin name with a space is written the way KiCad reads it.** KiCad pin names take no spaces: it read the
  STM32G071's `PA11 [PA9]` as `PA11_[PA9]`, so the exported library was not what KiCad loaded (the scoreboard's
  symbol-load check failed on KiCad 7, 8, 9 and 10). The KiCad export now writes the `_` itself and notes it.
- A two-row DFN whose second read gives D and E as lettered, the other way round from the build's frame, is no longer held when the turned way is no part. MCP1725 (DFN-8 2 x 3): the first read gave E 3.00 across the pad rows, the second D 2.00 as lettered; turned, the 1.3-1.75 mm pad and two 0.3 mm terminals are longer than the 2.00 mm body, but the builder said so with its size check ("the exposed pad would overlap the terminals") and only its clearance message counted, so the part was held as "disagree on body length (3 mm vs 2 mm)". MCP test 2026-12-15.
- Pins from a maker's pin-out file are no longer released on two agreeing reads by your assistant. Such a symbol's second read compares only the balls the datasheet itself names, so the file's pin names wait for a person. Since two agreeing assistant reads release a part (#397), they released these names too: the same part waited for a person with an independent second read and was released with your assistant's. The footprint can still be released on the two agreeing reads; the file's names wait as before.
- A part whose two assistant reads disagree now says why it was not built. `assistant_reads` listed an answered read that built nothing under not_built, but not one held because the check read disagreed, so the assistant saw SIMCom's A7670E and Silicon Labs' MGM240PB32VNA3 only as "no symbol or footprint yet" and could not tell you why. Such a part is now listed with the disagreement (both values). MCP test 2026-12-14.
- A maker's land drawn with its outer span instead of a centre distance is kept. Many land drawings print the span across the pad rows (Z, Y1) and the pad length but no centre-to-centre C; a read had to work out the pad centre itself or leave the land out, so two reads of one part could disagree only on the sum (FUSB302 MLP-14: span 2.43, pads 0.58). A read now copies the span (land.pad_outer_span) or the inner gap (land.pad_inner_gap, a G) as printed and ecadlib works out pad_center; a span and a centre that disagree hold the part for a look. Free 30-part batch 2026-12-12.
- A connector whose contacts are lettered as printed has a pin 1. A SIM socket (Molex 47553-2001: C1, C2, C3, C5, C6, C7 and card-detect CD1, CD2) read with the printed names was refused as "no pad numbered 1 (or A1)", and a read renumbered to get past that disagreed with the check read, so no honest pair of reads could build it. When most pins share one letter prefix that starts at 1, that first contact is pin 1 (footprint_adv.pin_one), in the pad-table check, the footprint check and the release check. MCP test 2026-12-12.
- A connector's mounting pads are no longer cross-checked as a two-pad part's land. 1.0K-FX-10PWB-RL (10 pins in an array, 2 mounting pads) got "could not be cross-checked (a pad 2.3 mm long is too short for a 17.1 mm body)", a reason that fits a resistor. land_text.two_pads now skips a pad table with arrays, with mounting or shield pads, or on a part with more than 2 pins. MCP test 2026-12-12.
- A read's note about the part's outline no longer holds its copper. "housing outline position relative to the pads (not dimensioned)" held 1.0K-FX-10PWB-RL unbuilt as "the pads would be built as the read guessed them", only because the note says "pads". The outline places silkscreen and courtyard, not copper; the note still keeps the part for a person's look. MCP test 2026-12-12.

- **A part number typed onto the datasheet counts.** A reseller's copy of a datasheet often writes the part number
  as a typed note over an older one: BOOMELE's PJ-307C sheet (an LCSC copy) shows "PJ-307C/3.5mm" that way over a
  covered "PJ305C". ecadlib's text reader left such notes out, so `put_datasheet` (and a PDF dropped in the pdfs
  folder) refused the part's own datasheet as not naming it. Notes drawn on the page now count; sticky notes and
  hidden notes still don't. Found by the daily MCP test on 2026-12-11.
- **A long connector is not a unit mix-up.** Any size over 60 mm was held as "implausible for an SMD package (unit
  mislabelled?)", also for connectors, headers and custom parts. The Myoung BH-18650-A5BJ001-2D battery holder (77.8 mm,
  two through-hole terminals) was held on that line and never reached the check that says what really holds it. Those
  families now allow 200 mm (a DIMM socket is 140 mm); a mil value labelled mm is still caught. Found by the daily MCP
  test on 2026-12-09.

- **No pointless second read of the maker's land.** With your assistant reading datasheets, a part whose datasheet
  prints its own land no longer waits for the assistant to read that land a second time: the same reader on the same
  PDF is no independent check, so the standard land is kept and the review says why. Part numbers whose only digits
  come after a dash (SS-13D07VG4, MSK-12C02) are now found in their own datasheet, which was held as "a scan?" before.
- **The request to save a footprint shows its exposed pad.** When your assistant asks to save a footprint it made, the
  page now counts the exposed pad among the pads and gives its size ("9 pads (one is the exposed pad, 1.6 x 2.4 mm)"),
  where every DFN or QFN was shown one pad short before. A DFN with leads on two sides shows one land span, not two.
  Datasheet pages headed "Appearance drawing" (or 外觀尺寸) are now read as the outline drawing.

- **BOM reading, from a property-based fuzz hunt (2026-12-06).** The copy `ecadlib dedupe --bom` writes keeps each
  row's own width: padded to the widest row, a row shifted by an unquoted comma lost its hold in the copy and read
  with the wrong MPN and footprint. An `.xlsx` cell with a carriage return or tab (Excel stores `_x000D_`,
  `_x0009_`) is read as Excel shows it, not with `_x000D_` on the end of the part number. A Qty or designator cell
  of thousands of pasted digits is read as text; it ended triage with an internal error.
- **Footprint generator limits, from a property-based fuzz hunt (2026-12-06).** A hand-written or read package spec
  with a gross slip was built as given, or hung the generator. Now refused with the reason: a nominal outside its
  own min and max (a 100 mm body on a D_SMA), a maker's land, tab or second lead span over 60 mm, a footprint over
  300 mm across or from its origin (`center_at`, a header pitch typed in mils, `courtyard_excess`), a pad table pad
  or hole under 0.05 mm, more than 5000 table pads, 200 header rows or 2500 thermal vias on a pad. The pad table
  check no longer divides by a zero pitch or builds every number up to a 16-digit pad number, and the footprint
  checker refuses a coordinate over a metre (it walked the silk line for minutes, then passed it). A maker's land
  whose pads sit past the leads by more than their own length is refused on every path, not only in a datasheet
  read. All shipped specs and standard packages build byte for byte as before.
- **Library writers and the release check, from a property-based fuzz hunt (2026-12-06).** `dblib-sync`: a new part
  whose symbol or footprint name gives the same file name as a part already in the library ('A/B' and 'A_B') no
  longer replaces that part's model file; the new part is refused with the reason. `kicad-export`: a part exported
  before keeps its files when writing it fails this time (its footprint was removed, or its symbol reported as
  gone from the plan). `export-parts` writes the table whole or not at all, so a run stopped half way never leaves
  a shorter, valid-looking parts.csv. `release-check`: a plan entry it cannot get through (a footprint name Altium
  cannot store, a field of the wrong kind) is held with the reason; it ended every publisher with a traceback.
- **Datasheet reads see what each dimension means for each package type.** The read's schema kept only the first
  sentence of each dimension's description, so a gull-wing part (DPAK, SOIC) was told only the chip meaning of
  body length; it now carries the whole description (gull-wing body length runs along the pin rows).
- **A part with a numbered tab (DPAK / TO-252-5, its fin as pin 6) is no longer held for "pin count 6 vs 5"** when
  the check read leaves the tab out of its count but lists the same pins, the tab's included. A check read that
  lists a different set of pins, or is two short, still holds the part.
- **Page numbers in a free read match what your assistant was shown.** A held part said "page 93" for a read of 6
  pages: messages name the datasheet's own pages while the read's pictures counted from 1. Each picture is now
  labelled with its datasheet page, and the feedback to a paid read names the page as that model was sent it.
- **A part waiting for your assistant's read says so plainly.** `not_built`, review.md and "what was tried" showed
  the raw "AssistantPending: ... (see READ_ME.md there)", pointing at the wrong folder. They now say which read it
  waits for, and when a wider read was asked for, what the earlier answer fell short on.
- **Free datasheet reads no longer loop on more pages that cannot help.** A maker's land that failed the land check
  on a page the read already had was asked again with more and more pages (6, then 12, then 26 for one part), the same
  failure each time. The part is now held at once, saying which page holds the land and what to check there, and a
  read with more pages is never asked again for the same reasons. Such a read is listed as kind `wider`, not `first`.
- **A missing olefile says what to install.** Without the olefile package, reading an Altium `.SchLib`, `.PcbLib`
  or `.SchDoc` stopped with a bare "No module named 'olefile'": `ecadlib project` printed it as a warning and the MCP
  server reported it as an internal error to send as a bug report. It now says plainly that olefile is missing and
  to run `pip install olefile`; a missing package over MCP is no longer treated as a bug.
- **A free datasheet read is no longer billed to the paid model in the cost table.** A read your own assistant made
  over MCP was written to `cost.jsonl` and the review's cost table under the configured model's name (for example
  `claude-opus-5-5`) with its price "n/a", so `--max-total-usd` refused the folder as unpriced. It now reads
  "your assistant (free)", $0, and the table's total says how many reads were free.
- **A broken datasheet PDF is no longer handed out as a read.** A PDF that does not open, or whose pages cannot be
  drawn, was handed to your assistant as "read the pictures below" with no pictures, and an answer written from
  nothing was accepted. It is now marked broken_pdf, the assistant is told to fetch it again, and no answer is taken.
  `assistant_read` also keeps its page pictures under about 4 MB: pages left out are named, to ask for next.
- **`assistant_answer` refuses what the build would refuse, naming the field.** A first read's answer is checked against the full output schema (a `pad_table` body as x/y/w/h is refused at `$.package.pad_table.body`), and a pad's own w/h or d now beats the pad table's default_pad, so shield slots are no longer drawn as the default's round pad.
- **A footprint turned so pin 1 is upper left keeps its origin at the package centre.** The half turn was made about the middle of the pin centres, so an LED with 1.0 and 2.1 mm pads ended up with its origin 0.55 mm off the body.
- **A drawing page whose only text is its dimension remark is sent** ("All dimensions are in mm, tolerance is ±0.1mm unless otherwise noted": XINGLIGHT XL-2835WWC-02 p7); a tape, reel or reliability page with the same remark is not.
- **A ROHM drawing page headed "Physical Dimension Tape and Reel Information" is sent to the datasheet read**; it
  was taken for a tape-and-reel page, so parts like BD33KA5WF were read without their package drawing.
- **A height printed only as a nominal sets the 3D body's height**, with a note, instead of the family's default.
- **A coaxial connector on KiCad's own land gets a symbol.** A U.FL, SMA or MMCX receptacle (designator J, P, X, CN or
  CON) whose footprint came from KiCad's Connector_Coaxial library now gets KiCad's own Conn_Coaxial symbol, when that
  symbol's footprint filter names the land and its pins 1 and 2 are exactly the land's pads, as a USB connector already
  gets KiCad's USB symbol. Before, U.FL-R-SMT-1(01) built its footprint and was held with "no symbol model".
- **A free datasheet read is told why its earlier answer was refused.** When your assistant's answer failed the checks
  (a land that would not solder the lead it read, say), ecadlib asked for more pages and never said why, so the same
  misread came back. STM32G071RBT6 was read twice with the land's 10.30 mm taken as centre to centre, then asked for
  40 pages, and the assistant gave up. The next read's request now lists the checks' reasons, as a paid read's
  feedback turn does, and `assistant_reads` shows them as `earlier_answer_refused`.
- **A long pin table goes whole when its "(continued)" caption sits at the foot of the page.** ST's text layer puts
  "Table 12. Pin assignment and description (continued)" after the rows, so only the table's first page was sent and
  the STM32G071RBT6 read stopped at pin 17 with nothing built. Now the table's pages go together, as a table marked
  at the top of its pages already did.
- **The BOM's package picks the datasheet pages.** With no Footprint column, a read was asked for the part number's
  package with no package named, so a long datasheet could send another package's drawing (STM32G071RBT6, "LQFP-64"
  in the description: its WLCSP25 and UFQFPN48 pages). The description's package words ("LQFP-64", "VQFN-32 (RHB)")
  now go with the request, and TI's "Generic package view" page of another package (RGE-24 for an RHB-32 part) is
  no longer sent as this one's. An answer already saved is kept (also one your assistant wrote), and the cross-check
  does not count the description as a check of its own.
- **More symbols confirmed against the datasheet's own pin table.** Three things in TI's "Pin Functions" tables hid
  pins from the free text-layer check, so a datasheet-read symbol waited for you: a description that wraps onto the
  row and glues to the pin name ("ground terminal forGND 1"), a pin named like a BGA ball with two numbers ("L1 8,
  9"), and the exposed pad printed by name only ("PGND PowerPAD"). TPS563201 and TPS63020 now confirm all their pins.
- **Fuses built at the wrong size from the BOM's land.** Littelfuse 466, 468 and 469 chip fuses (1206) are now read from the part number like the 467 (0603), and Bourns MF-R / MF-RX / MF-RG / MF-RHT radial PolyFuses are held on a chip land. Found on real BOMs: 0468003.NR on an 0603 land and MF-R300 on an 1812 land were released.
- **A librarian run with no API key uses the datasheet answers already saved.** Parts read earlier, by a paid
  read or by your assistant over MCP, said "needs datasheet reader (no API key)" on `librarian --refresh` without a
  key and lost the symbol and footprint the saved answer had built. They are built from the saved answer again, and
  nothing is sent anywhere. A run with no saved answer at all downloads nothing, as before.
- A datasheet read of TI's TO-92 formed leads (2.6 mm) or a 6 x 6 mm tact switch's holes (6.5 x 4.5 mm) no longer
  fails the pitch self-check. LM317LCLPR's whole-PDF read, which had the body outline, was set aside for it and an
  earlier read with no body was kept, so the part was not built. A 6.5 mm pitch is still
  flagged "implausible (unit mislabelled?)", as for every part over 5 mm.
- A part held because the two datasheet reads give different pin names now says which names (`2 GND; 4 GND vs
  2 #2; 4 #4`) instead of "disagree on the numbers (? vs ?)".
- **A librarian re-run no longer holds a released part for a change it did not make.** When the datasheet read
  failed this time and the run built no symbol (or no footprint), the part was held as "symbol removed"; the run now
  keeps the released files and says so. A rebuild that wrote the released content in other bytes records the pair
  (a `rebuilt` ledger line), so a later run no longer takes its recipe for an edit outside ecadlib; a recipe edited
  outside ecadlib is still put back. When a run builds the released revision again it clears the librarian's own stale held change.
- The datasheet cross-check no longer holds a part when one read names only one function of a multi-function pin
  (ATmega328P pin 29: `PC6/~RESET` in one read, `PC6` in the other). A lost active-low mark, another pin, or a
  function shared by two pins still holds it.
- **Fewer holds on what a read says it could not read, when the build does not use it.** A two-terminal part whose
  maker's land sizes the pads is no longer held for an unsure terminal width (SRP4020-2R2M is now released on the
  PDF's own land numbers). A note about "pad" numbering, positions or size no longer says the part "would be built
  without" an exposed pad it does not have; it holds as the pads, saying they would be built as the read guessed
  them.
- **More maker lands are confirmed by the datasheet's own text.** A family sheet's land table (Panasonic FK cans:
  one row per size code) is now checked on the row whose size code the part's own ordering line prints, with the gap,
  pad length and pad width told apart by the table's and the drawing's letters; a read that is not that row is held
  as disagreeing. A standard part and its vibration-proof twin on one line are told apart only by the column header
  over each and the land page's section headings, else the part stays held. The row is taken only from the ordering
  table's size-code column, the case size the row prints must be on the part's line, the PDF must be of the one
  series the part number carries, and when the land page heads its tables ("Standard products") the column header
  over the part number must name that heading, twin or not (EEE-FC1V101P, whose list prints only "Part No.", stays
  held). A lone land drawing printed at 2:1 and IHLP sheets with two captioned layouts are not confirmed: wrong lands
  agreed on the real sheets. A saved second read that names another
  part of the series is no longer used, and a polarized part whose read-built land has no polarity mark is not
  released.
- **KiCad's own land found by name in three more cases.** A pin count that KiCad writes with a leading zero now
  matches the maker's plain one (Hirose DF13-2P-1.25DSA is KiCad's Hirose_DF13-02P-1.25DSA; DF13-2P still never
  matches DF13-12P or DF13-20P, and DSA never DS). A size such as "3.5mm" in a KiCad name is no longer taken for the
  part number (Jack_3.5mm_CUI_SJ-3523-SMT_Horizontal). A short all-digit part number right after its maker's name
  (BatteryHolder_Keystone_1042_1x18650 for Keystone 1042) is picked only when the BOM and the part search name that
  maker, and it is still compared with the datasheet's land before release.
- **The free check of a symbol's pins against the datasheet text reads more tables, and one false agreement is
  gone.** A transistor's terminal word ("drain") now confirms a pin only as its row's own name, never inside a spec
  line ("ID drain current VGS = 5 V" had confirmed D on pin 5). A pin's active-low bar is taken from its own row in
  the PDF (bars printed letter by letter, "#1" pin numbers, a bar over a name with a small subscript after it), and
  is only ever added.

- **Symbol checks, from a property-based fuzz hunt (2026-12-06).** With `[symbols] stack_power` on, a supply's side
  letter was dropped: an isolator's GND_B was hidden onto the net GND and VCC_B stacked on VCC. They are now kept
  apart. A generated footprint with two pads swapped was released when the two pins were numbered signals (IN_1 /
  IN_2, GPIO_1 / GPIO_2) or two rails (VDD_18 / VDD_33); only one supply's instances (VDD_1 / VDD_2) are
  interchangeable now. One pin number with two signals (R-SY-3) is also caught for 'Drain 1' / 'Drain 2', 'OUT A' /
  'OUT B' and Q / ~{Q}. A KiCad symbol whose hidden stacked pin is listed before the shown one is read back from
  the .SchLib with the shown power pin still shown. `ecadlib symbol` says what is wrong with a bad JSON pin list
  in one line, not "internal error". None of KiCad 9's 10,191 library symbols is newly flagged.
- **A resistor Value written as a plain number is read as ohms when it can be nothing else.** `22`, `4.7`, `0`,
  `49.9 1%` on R1 with no part number were held with only "Description is empty" (136 of 575 real open-source
  BOMs). They are now described (`RES 22Ω 0402`) and released like `22R`: 359 parts on those BOMs, none lost. A
  three- or four-digit number (`100`, `2150`) is read as ohms only when the same BOM writes two or more resistors
  with k or M (`10k`, `4k7`), holds no chip code or size as a resistor Value (`103`, `0603`) and the number is an
  E24 / E96 resistance; otherwise `100` may be the code for 10 Ω and the part stays held, as before. Still held: a
  designator that is not R<number> (F1, RN1, RV1), a `Unit` / `Resistance` column or a unit in the Value header, a
  part number that is not read or reads another value, a description naming another value (on any line built as
  the same part), and power-rating fractions (`0.25`). Capacitors and inductors are unchanged.
- **Code review of 2026-12-06, release checks.** Each of these holds more parts than before and releases none that
  was held:
  - **An exposed pad named for a net is no longer confirmed by a drawing that leaves the pad out.** A QFN or DFN drawn
    with its leads only, on a symbol whose extra pin is named `GND`, `VSS` or `PGND`, was released without anything
    saying the pad is ground, even when the same page called it the switch node, a negative rail or floating. Now
    the page's text must say the exposed or thermal pad is that ground (for example "Exposed pad: connect to GND"),
    with no "not", "float", "or" or other net in the sentence; otherwise the part is held. The ground has to follow
    the pad's words in the same sentence or table row ("GND pin: connect to the plane near the thermal pad" says
    nothing of the pad), and a pad the page calls a drain, cathode, output or input, ties to ground through a
    capacitor or resistor, or names in capitals (`Exposed pad = BOOT`) is held, as is a `VSS` the page gives a
    voltage. A table row is no longer read into the next row, so "Thermal pad - Connect to GND" above an `NC` row
    is confirmed. When the pin table goes on over the page ("Pin Functions (continued)"), that page is read
    for the pad's row too, under the same rules (BQ25601's "Thermal Pad" row). A pin named for the pad
    itself (`EP`, `PAD`, `Exposed Pad`) is set aside as before. The pad's number printed in brackets or in the
    middle of a large QFN drawing is now seen too (footnote marks such as `(1)` beside the drawing are not read as
    pin numbers).
  - **A datasheet read whose checks stop on an internal error is held in every pass.** In the batch pass and in
    `ecadlib datasheet batch PLAN` (the app's paid reads) such a part came out ready with no hold; the normal pass
    already held it ("an error stopped its checks").
  - **Pads a quarter turn against the body no longer agree when the second read leaves a body number out.** A turn
    by a quarter is accepted only when both reads give both body sizes and the body is square, or turned with them.
  - **A datasheet read that names another body holds the land.** A part search that lists the 3x3 mm member of a
    family for a 2x2 mm DFN-8 (the same pin count and pitch) built that land and nothing was said. The read's body,
    lead span and exposed pad are now compared with the land built, for no-lead and QFP packages, and for a
    gull-wing read that left its lead span or foot length blank. TI's and Microchip's three-lead SOT-23 package code
    (`DBZ`) now holds a part built on another three-lead land.
  - **A re-run checks an edited description or manufacturer.** A ready part is still skipped and not built again,
    but the checks that compare the BOM line with the land, value and maker are asked again, so a line edited to
    name another size, value or maker holds the part as a new run would. The hold goes again when the line is put
    right, and a line edited twice carries one hold, not two; a hold the part got when it was built is never lifted
    this way.
  - **Your assistant no longer reviews its own datasheet read.** With `reader = "assistant"` and the opt-in AI hold
    reviewer on, the same assistant could mark its own read ready. Such a read now carries a hold only a person can
    lift.
  - **The SOT-23 pad layout is given only to a read whose package name is a SOT-23 family name.** A read named
    SOT-89 whose description mentioned SOT-23 got the SOT-23 layout; any text naming another outline now stops it.
- **A maker's part number in a column the reader does not read holds a line that has none.** A tantalum whose part
  number sat under `Manufacturer Ref`, `Artikelnummer`, `Alternate`, `Remarks`, `Current Part Number` or a column
  with no header, or beside a maker's name in the cell, was built as a plain ceramic chip from the line's value and
  footprint; so was a resistor array (`4816P-1-103LF`) and a line whose MPN cell was empty, `N/A` or the designator.
  Now every unread cell of such a line is looked at, whatever its header. A house part number (`100-00123`) under a
  part-number header holds the line too. Not held: a distributor's order code (`311-10.0KHRCT-ND`,
  `603-RC0603FR-0710KL` under a Mouser header, a Farnell number), which is still to be decided; an LCSC code
  (`C25804`); quantity, price, placement, link, date, rating, footprint, board and stock columns; a house number that
  only repeats the kind, size and value (`RES-0603-10K`); a note that names another line's part (`MCP73831 charge
  current setting` on a resistor). To release a held line, put the maker's part number in the MPN column or empty the
  cell. See [docs/bom-and-datasheets.md](docs/bom-and-datasheets.md).
- **Excel cells that show a unit the file does not store.** A Value cell formatted `0.0"k"` shows 4.7k and stores
  4.7; the line was built as a 4.7 ohm resistor. In `.xls` and `.xlsx` BOMs the Value, Footprint and MPN columns are
  now read as shown (`4.7k`, `100 nF`, `0603` for a zero-padded 603, `C0603` for `"C"0000`). A format that cannot be
  read exactly as Excel shows it (a percent, a unit typed without quotes such as `0.0µF`, rounding), and a date or
  time in those columns, hold the line.
- **A Value `4E7` is held, not turned into 40000000.** `4E7` is how many BOMs write 4.7 ohm, and Excel rewrites it as
  `4.00E+07`: both spellings are held on resistor, capacitor and inductor lines. `1E-07` and `4.7E+03` are still
  converted, and a result above 1 Gohm, 1 F or 1 H is held.
- **One line for a resistor and a capacitor with a Value that has no unit** (`"R1, C1"`, `100`) is held: the first
  designator decided which part was built. Designators of one kind of part (`COL1, ROW1, R6`) are not.
- **A TVS or zener whose series name gives another package than the footprint cell is held.** `SMBJ5.0A` with
  footprint `SMA` was built on the SMA land. SMAJ / SMBJ / SMCJ, P4SMA / P6SMB / 1.5SMC and 1SMA / 1SMB / 1SMC part
  numbers are now compared with the land; the series name never picks the land.
- **Microchip and TI DIP codes name the right row spacing** (40-pin `-I/P`: 0.600"; 22 to 28 pins: no width, both
  are made).

- **KiCad export: a part whose footprint step fails is left out and reported**, instead of being published with an
  empty footprint field. An earlier exported version of the part is kept.
- **DbLib sync: a row you typed in by hand is never rewritten or pruned.** Its part is reported as an error;
  `--take-over-rows` hands the row to ecadlib. If `ecadlib_sync.json` is lost and the library folder has moved,
  ecadlib can no longer prove its own rows and asks for `--take-over-rows` once.
- **KiCad install: your own library row that points somewhere else is never replaced or removed**, the first backup
  of a table is kept (later ones are numbered), and KiCad 7 gets footprints it can read (`LIB.kicad7.pretty`).
- **Add to Altium works when ecadlib is installed in a folder with a space** in its path.
- **KiCad library parts kept while held keep their CC-BY-SA credit.**
- **Use in every project: two KiCad projects with the same name each get their own library name**, so the second no
  longer re-points the first one's library. Existing installs keep their names.

- **Change control: copper added to a released footprint is held.** A text string, arc, via, fill or region on any
  copper layer (inner layers too), a KiCad copper zone and a keep-out change are now part of the fingerprint, in
  Altium and KiCad files. Before, copper text across two pads went unnoticed and shipped as revision 1.
- **A footprint with copper besides its pads** (a net tie, an antenna trace) can be released; it used to fail with
  "footprint unreadable".
- **Text edited inside a released .SchLib is settled.** Another MPN or manufacturer written into a released symbol
  is held and the released file is put back. A changed description, designator, comment or Value is recorded as a
  new revision. Before, the edit was reported on every run and never settled.
- **`ecadlib parity` exits 1 and says "Nothing was compared"** when it compared no part; a missing .PcbLib or
  .SchLib is a difference, not "skipped".

- **The accuracy gate fails when a built part is unverified**, and shows "unverified" next to "built wrong"
  everywhere. Before, 23 parts built from a misread land gave "built wrong 0, unverified 23" and a green gate.
  `eval gate --allow-unverified` lists them without failing.
- **Cost records: dated and Bedrock model names pay the model's long-prompt and cache-read prices.** A dated Haiku
  read over 100K tokens was recorded at a fifth of its cost. A model with no known price still has no cost, never $0.
- **`eval run --repeat N` with no cap given** shares the default cap across the whole command instead of spending
  N times it.
- **Cut features:** the Nexar part search no longer asks for prices or stock, and `kicad-pcm` no longer packages
  SPICE model folders.

- **Wide SOIC from the distributor gets its standard land.** DigiKey's '16-SOIC (0.295", 7.50mm Width)' has no "W"
  in it, so it was read as a narrow SOIC and found no land at all. A SOIC 7 mm or more wide is now the wide body
  (KiCad's SOIC-16W_7.5x10.3mm, SOIC-24W_7.5x15.4mm). Widths whose lands differ in pads (SOIC-20W and SOIC-28W
  come in two lengths, 8-SOIC 5.30 mm too) still give no land.
- **Right parts held by how the pinout drawing is drawn.** A KiCad symbol matched by name is checked against the
  datasheet's pinout drawing before it is released. Three kinds of drawing held right parts: a QFN drawn with its
  leads only, no number on the exposed pad, while the symbol has the pad as its last pin, on ground (BQ25601); a
  KiCad logic symbol whose gate pins carry no names (74LVC2G34, 74AHCT125: each gate's pins must now be the
  drawing's `1A` / `1Y` / `/1OE` of one gate, its output the Y, its barred OE the inverted input); and a page that
  draws the part's QFN beside its TSSOP (a drawing with pin numbers on four sides is another package). A swapped
  pin, a gate's pins mixed with another gate's, a pad that names a supply, or a drawing whose text prints a number
  for the pad is still held.
- MCP `job_status` waits at most 50 s per call, whatever `wait_seconds` asks: Claude Code and Codex give up on a call
  after 60 s, so an agent that asked for 600 s got an error instead of the progress.
- MCP `assistant_read` and `assistant_answer` find the read by its id when the `bom` path is mistyped and only one
  read has that id, instead of failing with "BOM not found" and losing the answer.
- `export_dblib` and `export_kicad` (MCP and web UI) list the parts they wrote by name in `parts`, beside the count,
  so an assistant can say which parts reached the library.
- MCP `librarian_run` rows leave out `tried` when `why` already ends with it, and empty fields: a 31-part BOM's
  answer went from 51 KB to 32 KB, small enough for Claude Code to show instead of saving it to a file.
- A land-pattern table (Microchip's RECOMMENDED LAND PATTERN: Contact Pitch, Contact Pad Spacing and Width) is no
  longer read as the part's dimension table. Its "E" is the contact pitch, so a right lead span was rejected for
  "differing from the table": ATECC608A-TNGTLSS-G read with E 6.00 mm was held because the land table said 1.27 mm.
- Datasheet page pick: a Texas Instruments datasheet's Package Option Addendum no longer stands in for the package
  drawing, and its tape-and-reel pages no longer score for naming the part number, so the read is sent the
  MECHANICAL DATA and LAND PATTERN DATA pages (BQ24075RGTR was sent neither; INA226AIDGSR missed its land pattern).
- **DbLib folder with Altium open (Windows).** The DbLib's `.xlsx` table open in Altium (its DbLib connection) or
  Excel made `dblib-sync` / the DbLib export stop with an error after the model files were already replaced, before
  `ecadlib_sync.json` was written. The table, `.DbLib` and `.csv` are now written through a temp file and retried while
  the file is held; a table that stays open is said ("close it there and sync again"), its rows count as not synced and
  the state keeps the rows the table still has. The MCP `export_altium_dblib` reply and the web UI now list the parts
  not written with the reason (`failed`), e.g. a `.SchLib` / `.PcbLib` open in Altium. `altium-pkg` copies libraries
  through a temp file too, so one open in Altium is never left half written.
- A two-lead diode such as a SOD-323 or SOD-123 read with its pin count but no pad list is no longer held for a blank pitch: two leads facing each other have no pitch. Before, BAT54JFILM read over MCP built no footprint.
- A SOT-23-3 or SOT-23-5 (also SC-70, SC-59, SOT-323/353, TSOT) read with its pitch but no pad list is no longer held for an odd pin count: it gets the standard layout (pin 1 top left, numbered counter-clockwise) and a review note to check it against the drawing. Before, LMV321ILT read over MCP built no footprint. Other odd-count packages, or a pitch that does not fit the body, are still held.
- A Microchip drawing page whose text comes out of the PDF as glyph names (`/g42/g50/g44/g38`, a subset font with no
  character map) is read again: the names are turned back into letters before pages are picked, so the package
  drawing and its dimension table are sent. Before, MCP1725's SOIC drawing on p25 was never picked and its read had
  no lead dimensions. Text that only looks like a glyph name ("b/g/n", a path) is left as it is.
- `--read-with-assistant`: `READ_ME.md` no longer says "no PDF yet: download it first" for a pinout read, which sends
  pictures of the pages and no `sent.pdf`. A new user whose PDF was already in their `[datasheet] folder` was told to
  download it again.
- **First BOM with no keys:** parts held because nothing gave a datasheet (no link in the BOM, and no DigiKey,
  Mouser or Nexar key to find one) were held with no word at the end of the run. The librarian now says how many, and
  what to do: save each PDF as `<MPN>.pdf` in a `[datasheet] folder`, add a Datasheet column, or add a free DigiKey or
  Mouser key. `ecadlib doctor` and the librarian's missing-key note now name `--read-with-assistant` as the free way,
  and `doctor` no longer warns about a missing model key when `[datasheet] reader = "assistant"`.
  docs/bom-and-datasheets.md no longer says the cross-check's second read is skipped without a key (it is asked of
  your assistant since #287).
- Docs for new users: the README has a "Your first real BOM: what to expect" section (why many parts are held on a
  first run with no keys, and the free ways to move them along: picking candidates, giving ecadlib the datasheets, and
  answering reads over two or three rounds). START_HERE's command-line path now uses the workspace `ecadlib init`
  sets up, so `ecadlib status` sees the plan, and links to that section.

- **First run, for someone new** (v0.6.0 "Easy to adopt"). Found by installing ecadlib in a clean folder and
  following the docs as a new user:
  - When no browser can be opened (SSH, Linux with no desktop, WSL), `ecadlib setup`, `ecadlib ui` and `ecadlib start`
    now print the one-time link to open instead. Before, they printed only the plain address, which the page refuses
    without the key, so a new user was stuck on "this page has no key".
  - A BOM given to a command that takes `plan.json` (`kicad-export`, `review`, `release-check`, `altium-pkg`,
    `resolve` and others) now says "... is a BOM" and to run `ecadlib librarian` first, instead of "not valid JSON:
    Expecting value".
  - A mistyped command suggests the closest one ("did you mean `ecadlib librarian`?") instead of listing every command.
  - `ecadlib keys set` with no terminal to type in reads the key from standard input without the "input may be
    echoed" warning, and an empty key says how to give one (`--stdin`, a terminal window, or the setup page).
  - After `kicad-export`, the suggested way into KiCad for every project is `kicad-export ... --install`, shown even
    when parts are held. The old suggestion, `kicad-install` on the same folder, warned that the 3D models would not
    load and sent you back to re-export. `ecadlib init` names `--install` too.
  - docs/START_HERE.md has a command-line path (install, demo, setup, BOM, review, KiCad or Altium) and covers
    "No matching distribution found" (Python older than 3.10) and "ecadlib is not recognized" (`python -m ecadlib`).

A code review on 2026-11-23 found ways a wrong part could come out ready with no hold, all in the paths that release a
part with no person's look. Each was shown with made-up inputs, none was seen in a real part. They are held now:

- A resistor or capacitor with no part number is released as a generic chip only when every word on its BOM line is
  understood (value, tolerance, rating, dielectric, size). `10uF tantalum`, `47uF electrolytic`, `1k x4` in the Value,
  Comment or any other column are held.
- A chip size is taken from a part number only when a maker's rule reads the whole number (Venkel's
  `C0603X7R500-104KNE` was read with TDK's metric code and built as an 0201).
- Words beside a size or package name in the footprint column (`0603 x4`, `0603 8P4R`, `1206 4-terminal`,
  `SMB Gull Wing`, `TO-220 Full Pack`) hold the part instead of building the plain land.
- A capacitor with a part number is built as an unpolarized chip only when something says it is ceramic or film (a
  decoded MLCC number, a dielectric in the text, KiCad's own chip name). Tantalum and polymer series that were not on
  the list (Vishay TMCM, T58, AVX TACR) are held.
- A bare number in the Value column (`1210` for 1.21 k) is no longer read as the chip size.
- A transistor's, SO-8 MOSFET's or diode's pin order is taken from the datasheet's text only when the text is about
  this part's package (a family sheet's TO-92 table no longer gives its order to the SOT-23 part).
- Active-low marks are compared in the free pin checks (Q and not-Q swapped, EN for not-EN), and pins a read calls NC
  must be NC in the datasheet's table too.
- A series diode pair with a joined `CATHODE/ANODE` label is no longer read as one diode.
- The check of a land against the PDF's printed numbers no longer agrees with pads turned 90 degrees, nor with another
  size's row of a family table.
- The second read is asked for the terminal's length and width and for the pins on each side of a no-lead package; a
  footprint built from a read's own numbers is released only when every number that places or sizes a pad was
  compared. Second-read answers saved before this change do not cover those numbers and are asked for again.
- A no-lead package whose read gives no pins per side is held, not built with a quarter of the pins on each side.
  The exception is a square package named QFN (or VQFN, WQFN, LFCSP and the like) with 12 or more pins that cannot
  sit on two sides at its pitch; it is released only when the second read gives the same sides.
- A small terminal read at half or 1.5 times its size is a disagreement between the two reads.
- A PDF saved by your assistant is tested to name the part, like a downloaded one.
- An assistant answer is used only for the request its folder was written for.
- A schema error in a read no longer switches off the checks of the built footprint; an entry the read lists as
  unresolved holds however it is worded.
- Another maker's listing is never taken as this part's package or LCSC number (BOM says Vishay SS34, the source lists
  only onsemi's).
- BOM reader: a `Package (mm)` column of only 0603 / 0402 is noted and held; lines with no part number that differ in
  an unmapped column (Color, Tolerance, Voltage) are held instead of merged; words before the number in a
  `Manufacturer/MPN` cell are the maker only when ecadlib knows the maker; a crafted MPN cell no longer hangs the reader.
- Lines with no part number: every merged line is read for words such as tantalum, array or x4, not only the first;
  a case letter or a lone `+` beside the value, and a bare yes or number under a header such as `Polarized` or `Pins`,
  hold the part. Buying columns (price, stock, supplier name) and two names of the plain symbol (`R`, `R_Small`,
  `Res1`) no longer keep lines apart.
- A pin order taken from a datasheet's text counts only when the table's own heading names this part's package; a pin
  a read calls NC is confirmed only by a no-connect row in the table.
- Another maker's listing gives no description, datasheet link or CAD answer either. One company under two names is
  one maker (MCC, Unisonic/UTC, Cree/Wolfspeed, Silicon Labs/Skyworks, NXP standard parts/Nexperia and others).
- A metric size code in a part number that is also an inch size (TDK `C0603...`) is used only when the line names
  that maker.
- A PDF saved by your assistant that has no text to tell the part by (a scan) is flagged for a person.
- Third pass: a size code with another kind's prefix (`CP1206`, `LED0603` on a resistor) holds; the symbol column of
  a line with no part number must name the plain symbol; `bipolar` no longer cancels `tantalum`; a search result that
  names no maker, or two, is not the BOM maker's listing; a text pin order is tied to the part's own number, not to a
  list of package names; the place of three single numbers on a land drawing no longer rules out pads turned 90
  degrees; an unresolved entry of a read holds unless it is about weight, marking, packing and the like.
- A capacitor with a part number ecadlib cannot read is no longer released on KiCad's `C_0603_1608Metric` name alone:
  the line or the part search must say it is ceramic.
- Lines with no part number: words that say nothing about the build (EAGLE's "European symbol", makers, function
  notes, DNP) no longer hold a plain resistor or capacitor; a word holds when it names another build (tantalum, array,
  network, MELF, thermistor ...), and short codes must still be understood.
- **A folder name or value the console cannot show prints as "?"** instead of stopping `init`, `status` or any
  other command.
- **A settings file saved as UTF-16** (Notepad's "Unicode") is read by `init`, `doctor`, the MCP server and
  everywhere else. A file in another encoding is named in the message.
- **`ecadlib footprint gen` no longer writes a footprint whose own check reports an error.** It exits non-zero;
  `--write-failed` writes the file anyway so you can look at it.
- **3D models:** the polarity band sits at pad 1's end; a QFP read the other way round gets a real model; a small
  two-lead part is turned to a footprint drawn upright or with pad 1 on the right.
- **Held parts written with `--include-held`** are marked in the footprint and the KiCad database row as well as
  the symbol. A footprint is marked only when every part using it in that export is held.
- **`dedupe`, `step-gen` and `check`** say what is wrong with a wrong or cut-off file instead of "internal error".
- **EasyEDA footprints are checked before they are used.** The live 110-part benchmark built 10 parts wrong, every one from an EasyEDA footprint (a 9-pad LFPAK33, a power package numbered another way, chip and QFP lands that are not the standard land). An EasyEDA footprint is now compared with the standard land of its package when there is one: pads numbered or placed otherwise and it is not used, nor EasyEDA's symbol, and the next source builds the part; the same pads sized otherwise and the standard land is built instead, keeping EasyEDA's symbol (a chip resistor or capacitor is then built by the standard source alone; a diode or LED keeps EasyEDA's own land). Pad numbers that do not fit the pin count any package name gives (the BOM's, the part search's, EasyEDA's own) are refused, as is a tab numbered past the leads in place of a cut lead. EasyEDA's symbol beside another source's land is used only when EasyEDA's own footprint is that land. EasyEDA parts are still held for a person's look; this stops a wrong one being built at all. Replaying the benchmark's 10 real EasyEDA answers: 6 now match KiCad, BTS6143D is refused (Infineon numbers its tab 3, EasyEDA 6), and the other 3 were checked against the makers' datasheets: none is a bad land. The benchmark now scores a part right by a land checked by hand in the errata whichever source built it (ISL8117FVEZ's 3 x 3 mm exposed pad), and LTV-352T's Lite-On land was added to the errata. The benchmark report now says how many built-wrong parts were held.
- **`assistant_read` with a page range far past the datasheet** (`"1-99999999999"`) no longer uses all memory and
  takes the MCP server down: the range is cut to the read's pages first.
- **A sign-off comment, role or part that starts with `--`** (asked over MCP) no longer ends your Yes with a network
  error and the request still waiting: it is recorded as text, and a command's refusal inside an answer is shown.
- **A page that cannot take your answer says so.** A page opened by a second `ecadlib start` or the Altium / KiCad
  menu showed a Yes button that always failed; it now shows the request and the one way to answer it.
- **One unreadable request no longer hides the others.** A request file whose values are of the wrong type (a number
  where part names belong) made the page's Waiting for your answer list fail and `ecadlib confirm` stop with a
  traceback, for every waiting request. Such a file is now left out and cannot be answered.
- **`ecadlib confirm` no longer stops on a request file of the wrong shape** in the workspace's `confirm` folder:
  that file is skipped and the others are listed.
- **Footprint edits made by hand are no longer lost** (2026-12-06 review). A `footprint_edits.json` that was cut
  off or held something else (a sync conflict, a full disk) was read as "no edits", and the next edit of any part
  saved over it: every other part's renamed pads, same-net groups and confirmed holes were gone with no warning. Now
  `ecadlib fp-edit`, the ecadlib page and the librarian say the file cannot be read and name it, nothing is saved
  over it, and a part built from a datasheet is held until the file is put right. Two edits made at the same moment
  (two terminals, or the page and the command line) now both stay. An edits file whose inside is the wrong shape
  (a rename saved as text, a hole that is not a number) is refused the same way. When an edit has to wait for
  another ecadlib command that is using the plan, it says so after two seconds instead of looking stuck.
- **A JSON file that is not a plan, given as the plan,** is said in one line ("not a librarian plan") by `approve`,
  `parity`, `resolve`, `review`, `part`, `where-used`, the librarian's re-run and `rebuild --check`, as
  `kicad-export` and `release-check` already did. Before, they stopped with "internal error" and saved a bug report.
- **A damaged `.xlsx` BOM** (a broken download or sync) gives the "not a readable Excel workbook" message in every
  BOM command instead of an internal error.
- **Very long BOM cells no longer take minutes.** A part number, value, footprint, maker or quantity cell over
  1,000 characters (a description or a datasheet link: 4,000; any cell: 32,767, the most a spreadsheet cell holds)
  is not read: its line is held and says which cell to shorten. A designator list is read up to 32,767 characters,
  so a line of thousands of decoupling capacitors is fine. The same holds for the fields of a KiCad schematic or
  netlist and the parameters of an Altium project. One cell of 80,000 characters used to take one to three minutes.
- **A BOM row of empty cells whose Designator cell holds only commas** (the first row of some exports) is no
  longer read as a part with no name, held for ever.
- **`step-gen` checks a package spec file the way `footprint gen` does.** A dimension typed as text or a list, a
  number that is not finite, a size over a metre or more than 4,096 pins or ball places gives one line saying
  which field is wrong; before it was an internal error, or ran for minutes with nothing printed (the largest real
  packages have under 3,000). A spec file that built before still builds: keys of your own (a note, the
  datasheet's name) are ignored and a dimension written as a bare number is its nominal, as they always were.
  `footprint gen` takes a count written as `0.0` or `8.0`.
- **`symbol`: a name Altium cannot store** (an emoji, a line break) is said as a plain error with no bug report, and
  a symbol too large for one Altium part says so and suggests `--split`.
- **Record files holding the wrong kind of JSON** (`null`, a list): `librarian_state.json`, `library.usage.json` and
  a DbLib folder's `ecadlib_sync.json` are named in a plain message, as a file that is not JSON at all already was.
- **A designator or quantity with thousands of digits** no longer stops the run.
- **Parts held although both datasheet reads said the same thing** (110-part benchmark, 2026-12-07) now build.
  The cross-check took a pin named in words by one read and by its short form in the other ("collector TR2; base TR1
  and TR2" and "C2/B1/B2") for a disagreement, when every function of the short name names a phrase of the words and
  every phrase is named; and the same for a common anode listed as "a1, a2" against "A". A pin one read names only by
  its own number ("PIN 1") is no disagreement, but then the pin names count as unchecked, never agreed (a pin whose id
  is letters, such as a shield "S1" or a tab "TAB", named by its id is still a name, and a name the numbered read gives
  another pin still differs). A two-row
  no-lead package whose second read gives the body and exposed pad the other way round now agrees when that way round
  is no part (AT24CS01-MAHM: the turned pad and both terminals are longer than the body across the rows, and the
  builder refuses it). A swapped pin, a short name that fits two pins or only part of a pin, or a turn the numbers
  allow both ways still holds the part.
- **A ceramic DIP is no longer held for a body "through its pin holes".** Its body is as wide as its row spacing, so
  the outline's edges lie on the rows; a plain DIP's body centred on its two columns (within a hole of them) and as
  wide as the body the read gives is now left out of that check for the columns, not its ends (UCC1895J builds
  KiCad's pads).
- **TI's image-only land pattern page goes with the drawing even when the page budget is full** (two pages at most,
  after a drawing continuation page that went): TLC5951DAP's thermal land page was left out because two pin pages and
  the ordering page had filled the budget.
- **Datasheets whose text comes out as glyph codes are read** ("/G73/G82/G70" for "IRF", "/c39/c36" for "DA"), in
  the character order whose text reads as a datasheet's words: International Rectifier's IRFS4115 package outline
  page was invisible to the page picker.
- **A read's one feedback turn now goes wherever its route stops on the answer.** It went only where the route
  would stop on a failed answer, so a read the route kept with its land written in the notes only (BCV61, at 6 of 13
  pages) was never asked for it. An answer whose `other_json` came back empty, naming nothing unresolved, is now
  asked once for its pin count, land, pin places, tab and pad table, or to name what the pages do not print. The
  turn's answer is kept only when the route rates it at least as well, would stop on it too and ranks it no lower
  than an earlier step's answer: a worse retry never replaces the answer the route kept.
- **The kicad-v1 errata gain C3D08060G and BCV61**, two parts a fresh read can now build: C3D08060G is scored against
  Wolfspeed's own recommended land (Rev. H p5: lead pads 1.540 x 3.556, tab 10.668 x 8.890, about a millimetre off
  KiCad's TO-263-2_TabPin1), as C3D02065E is; BCV61's pin 1 named "C2/B1/B2" is the datasheet's "collector TR2; base
  TR1 and TR2", where KiCad names only the collector. Both checked by hand against the PDFs the 2026-12-06 run read.
- **A plain DIP that its datasheet never draws gets KiCad's DIP land** instead of being held for a blank pad table
  (16550: TI's PC16550D sheet prints only "PDIP (40) 52.58 mm x 13.97 mm" in its device table and draws the PLCC).
  Only when the BOM names a plain DIP-N, the read found no drawing at all (no lands, pads, lead or land sizes) and
  names nothing but that DIP, the read's pin table numbers exactly 1..N, the PDF prints one body for that package
  whose width is a JEDEC 300 or 600 mil DIP's and whose length holds N/2 pins at 2.54 mm, any pitch or body the read
  gives is that DIP's too, the read says through-hole or nothing about mounting, neither the read nor the part search
  says gull-wing, SMD, shrink, 400 mil, optocoupler, bridge, DIP switch or socket, and the part search names no other
  package (SOIC, SSOP, QFN, QFP, CFP, PLCC and the like): the rows come from that body, printed on a line that names
  that DIP and no other package, never from a bare "DIP-40". Eight pins or more only (smaller DIPs are mostly
  optocouplers and bridges with lead-form options). A read with no pitch or body is built but held for a look, with
  no second read paid for (nothing for it to compare). Off with `[datasheet] standard_land = "off"`.
- **A D2PAK or DPAK whose drawing names only its family takes the lead count from the BOM** (TO-263-2, TO-252-2) where
  the drawing agrees: it places that many leads, or the datasheet's own words name the two-lead package (JEDEC's
  TO-263AB, "2 Leads + Tab", in the read's name, description, drawing or the drawing code it read). Then the middle
  lead cut under the tab, on the tab's net, takes the tab's number as KiCad's land does (IRFS4115: IR's "D2Pak
  (TO-263AB)", 1 Gate, 2 and 4 Drain, 3 Source, now builds KiCad's TO-263-2, not a three-lead land; the symbol's pin 4
  goes). Nothing in a read tells a stub from a full lead it missed, so such a land is released only when the
  datasheet's own words name the two-lead package and the drawing places no lead there; otherwise it is built but
  held for a look. The read's own words for three leads (TO-263AA, TO-263-3, "3 Leads + Tab", "three-lead", "(3L)",
  "3 terminals", TI's R-PSFM-G3) stop the BOM's count. A read whose name counts the leads as the BOM does (often the
  BOM's package hint, "TO-263-2") takes the same path; before, no land fitted it and the read's own pads were built
  (IRFS4115 in a fresh read, 2026-12-08: leads 1 and 3 and tab 4 built for KiCad's 1, 2 (tab) and 3). A word of the
  read that only repeats the BOM's package is not the datasheet's own word for the two-lead package, and a SOT-223's
  middle lead is never taken as cut.
- **An in-line bridge rectifier whose datasheet prints no hole or pad size is built on KiCad's land for its case**
  (KBU4A, GBU4A, DNA40U2200GU in the 110-part benchmark: Vishay and IXYS draw the case, mark "- ~ ~ +" on it and print
  neither holes nor pin numbers). KiCad's Diode_THT lands for the KBU, KBL, GBU, GBL and GUFP cases are built exactly
  as KiCad draws them, with the pins numbered as KiCad numbers the case ("+" 1, the AC leads, "-" last). Only when the
  datasheet's own words name one of those cases and nothing in the BOM, the part search, the part number or the read
  names another case (GBU4A, MB6S, DB107 ...), another package or a surface-mount form (a BOM package cell or the
  search's case text may hold only the case and its lead count; a line with no footprint cell, named after the part,
  counts as the case its number begins with), the read says the hole is not printed and gives no hole or land of its
  own, its pins are one
  "+", one "-" and the AC leads with "+" and "-" at the ends of the row, and the body it reads, both sizes, and any
  pitch it reads are KiCad's for that case. KiCad's hole and pad are its contributors' choice, not the maker's: the
  part's review says so, and it is released like any other read (a second read is made, as for any read). The BOM's
  case is then not the BOM's word alone (the datasheet names it). A person's saved fp-edit for the part takes the
  rescue away (the edited read's own pads are built and checked as before). These lands are never offered by the
  standard table's own search (a datasheet symbol numbered its own way would put "+" on the "-" pad). Off with
  `[datasheet] standard_land = "off"`.
- **A header whose datasheet prints the holes but no pad size is built with KiCad's connector pad rule** (S28B-PHDSS:
  JST's PC board layout gives 0.7 mm holes at 2 mm and no pad), instead of being held with nothing built; the part's
  review says the pads were sized by the rule, with no hold of its own: it is judged like any other read (a
  through-hole read built from its own pad table still waits for a person, as no second source compares holes yet).
  Only for a connector read whose only open note says nothing but that the pad copper is not printed, that gives the
  drill with no note doubting it, and whose pins stand in one row or two rows on one grid at one pitch of 2.5 mm or
  less (not 2.54 mm: see the through-hole entry below); any second unknown (an ambiguous hole, another variant's drawing, mounting pegs, row spacing), in that note or
  a note of its own, still holds as before, and so does a TO-92, an LED or a DIP read as a pad table.
- **A read that gives the maker's whole land no longer fails the schema for the foot length it does not need.** The
  schema asks a gullwing, QFP, QFN, chip or molded read for its foot (terminal_length, or inner_span), but when the
  maker's land sizes every pad the build takes none, and the read already said so; the schema line made such a read
  "failed", so the route kept a worse answer (LTV-352T in a fresh stand-in run, 2026-12-08: the all-pages read with
  Lite-On's land was dropped for the 6-page read with no land, which built nothing). Every other schema error stands.
  With no foot read, the land is still checked against the leads: each pad must reach 0.3 mm in from the shortest lead
  tip (a two-terminal part: under the body, 0.3 mm or a tenth of its length in from its end), or the read fails as
  before; a land centre read as the pad's outer end no longer passes.
- **A size, voltage or speed after a dash is no longer read as a range of part numbers** ("iCE40-1K" was the part
  numbers ICE40 to ICE41, so a 2013 iCE40 sheet without the BG121 package was taken for ICE40HX8K-BG121; "LM2596-12"
  was LM2512 to LM2596, "LM1117-33" LM1117 to LM1133). A dash between two numbers is a range when the second repeats
  the first's letters (MAX22201-MAX22207, either way round, or MAX3221E-MAX3223) or has three digits or more and the
  same ending (ADM2582E-2587E); a slash names the parts it lists and no others (AD5272/74 and ADM2587E/82E count,
  MAX1617A/MAX1619 is not MAX1618).
  A family sheet that names the part only in its ordering table further in is still refused, as a board guide's
  bill of materials or a cross-reference guide would be.
- **Three kinds of wrong part are now held** (found by checking 521 ready parts of real open-source BOMs against
  their makers' packages). The BOM line's own text contradicts the land its Footprint column names: a pitch
  (`5.08mm Pitch` on a `P5.00mm` terminal block land) or a body size (`4.5x4.1mm` power inductor on `L_0402`).
  Or an inductor's land is one maker's series and the part number is another's (a Coilcraft MSS7341 on Taiyo
  Yuden's NR-60xx land). On 6,897 ready parts of 575 real BOMs this holds 9, none of them a part known to be right.
- **A header's pad-copper note is read as a whole** (S13B-EH: "through-hole pad copper size and shape (pad_table
  w/h/d): not printed - page 2 gives only the hole phi0.9 +0.1/0; left null" held a read that is right). When the
  datasheet prints a header's holes but no pad copper, KiCad's connector-rule pads are built only when the whole note
  is one of a few shapes: the copper said missing ("pad (annular ring) diameter not printed", "no pad size given"),
  only the hole given ("the PC board layout prints only the hole diameter", "page 2 gives only the hole phi0.9
  +0.1/0"), or the field left null, joined by ; , : or a dash. A hole value in the note must be the read's drill (its
  nominal or min, a tolerance's ends its max and min), and every pin's hole in the pad table must be that drill or
  inside its printed tolerance. Any other wording holds the read unbuilt: three reviews of the old word-by-word
  reading found notes that said the copper is printed somewhere else ("pad copper size given on the recommended
  footprint - not on the drawing") or doubted something else and were built all the same, some of them on main too.
  Every note the 998-part replay and the 110-part stand-in reads give builds as before, plus S13B-EH's. And when the
  pages read print a recommended land (a "land pattern" heading in the PDF's text), KiCad's rule never stands in for
  it, whatever the note says: the read is held and asked to read the pad size from that page.
- **EasyEDA's land is not used when it has no pad for a lead the datasheet's read lists.** A read that is not built
  (its cross-check disagreed, or a check held it) still lists the part's pins. FDMT800100DC in a 110-part stand-in run
  (2026-12-08): the read listed pins 1 to 9, the bottom drain pad being 9 after the leads, as every exposed pad is
  numbered; its cross-check disagreed, so EasyEDA, asked last, built its land, which numbers the drain pad 8 and has no
  pad 9, and the part was built wrong. Now neither EasyEDA's footprint nor its symbol is used and the part is held,
  saying which lead has no pad. The pins are the read's own (its pin table before pins on one pad are joined into one
  symbol pin, the pin and thermal pads its own pad table draws), and the exposed pad's number as the read would build
  it, whether or not its pin table lists the pad; a pad named EP, exposed or thermal pad, or heat slug always counts.
  Left out: a lead among the leads the read's own land places that it has no pad for, when the read lays its pads out
  itself (its pad table, or the leads it places with its tab: the cut middle lead of BD33FC0FP's TO-252, listed N.C.;
  a no-connect lead that has a pad, as on BAT160A's SOT-223, is a lead; a row past its leads, as an exposed pad's, is
  asked), a tab the read numbers after the leads (its tab, unless the pin table names it as a pad or the read's own
  pad table draws it, or, on a leaded package, a pin named TAB or heatsink: KiCad numbers a SOT-223 or TO-252 tab
  with a lead's number, and a TO-220's tab is no pad), on a leaded package numbers listed past its signal pin count (a
  tab or mounting pads), a removed lead's place ("Missing", "Pin removed", "NP", "-"), mounting and shield pads (a
  connector's "Fixing pad" too), and pads named EP or TP. A datasheet's "01" is pad 1 (a land's "01" is not). Leads
  the read joins with the pad (a MOSFET's drain leads), when its pin table names them one net, may be one pad
  numbered with the lowest of them, as KiCad's TDSON-8-1 numbers them. When a standard land that the BOM or a part
  search names (not EasyEDA's own package label) vouches for the land, it is built as before, but held, saying which
  lead it has no pad for.
- **With `--datasheet-batch`, EasyEDA and the checks after the sources wait for the batch's answer.** EasyEDA, asked
  last, was asked while the read still waited for its batch, so it built both halves and the read that came back had
  nothing left to build; and the checks run once the sources are done (the BOM's land against the symbol's, the
  line's own clashes, a package only the BOM names, the description) ran before the batch's answer, so they never saw
  a land built after it. Now EasyEDA is asked once the answer is in, only for a half the read did not build, and the
  checks run after it, as they do without a batch. While a batch's answer is not back, and in `ecadlib datasheet
  estimate` (with a batch or without one, a datasheet link found or not), EasyEDA is not asked: the run that reads
  the datasheets asks it, so the part is not left built from EasyEDA alone and skipped as done, never read (the app's
  free pass, priced but not read, still asks EasyEDA). What is fetched after the batch goes into `library.lock.json`
  too. Parts held on an earlier version are built again on the next run.
- **A ball-grid read that names its balls only with their own numbers is not built with those names.** EPM240F100
  in the 110-part paid run (2026-12-08): its datasheet is the MAX II family handbook, which prints no ball map, and the
  read listed all 100 balls named "A1" to "K10", their own ball numbers. Every ball had a pin, so neither the pin-out
  file finder (a read naming fewer than half the balls) nor the missing-balls check fired, and the symbol was built
  with those names. A ball named only with its own number ("A1", "a-1", "A01", "(A1)", "Ball A1", "pin_a1"; not
  "A1#", "IO_A1" or a port's bit such as "P1_0" on ball P10) now counts as unnamed, as a ball the read leaves out does:
  the maker's pin-out file is looked for, the datasheet's real names are still checked against it, and with no file
  the part is held, saying which ball is named with its own number. When a quarter of the package's balls or more are
  named so, all of them count; fewer, and one keeps its name only when it can be a signal's: written bare ("A3"), no
  other pin named the same, and a pin on another ball named with the same letters (an SRAM's address line A3 on ball
  A3 among A0 to A17). The read's own words for the package never skip the check; only a package it calls a connector
  or a pin header, whose contacts are named by their place, is left as it is, and another family only when its numbers
  make a grid (a relay's coil A1/A2 among its contacts does not). With the file giving the pins, a second read is
  compared with the first without the balls either names only with their own number.
- The benchmark scorer reads a no-connect pin named "N/C" (Diodes' AL8860: "7 | N/C | No Connection") as KiCad's
  "NC". It took the slash for a pin with two functions, N and C, and sorted them to "CN", so a symbol with the
  datasheet's own name failed on that pin, and an "N/C" pin that KiCad's symbol leaves out counted as a wrong extra
  pin. Only the score changes; no part is built differently.
- **A through-hole part whose datasheet prints only the holes is held, not built with guessed pads.** When the read
  gave a pad a hole and no copper size, the pad was sized by KiCad's connector rule (the hole plus 0.5 mm of copper),
  which is KiCad's own land only for JST-style pin headers. On anything else the pad was a guess: with Neutrik's
  drawings, two XLR jacks were built with 2.6 mm pads where KiCad's are 3.4 mm, while three other Neutrik reads that
  said the copper was missing were held. Such a part is now held unbuilt, naming the pads that have only a hole,
  whether or not the read said so, and `ecadlib datasheet` says so in its review. The rule now stops at 2.5 mm:
  KiCad's 2.54 mm pin headers have round 1.7 mm pads, where the rule gave a 1.74 x 2.0 mm oval, so a 2.54 mm header
  whose datasheet prints only the holes is held too, said or not. A plain DIP whose holes are not printed keeps
  KiCad's DIP pads, and a hole you confirm with `ecadlib fp-edit ... hole` still builds with KiCad's ring round it.
- **A plain DIP read that leaves every hole and pad size blank gets KiCad's DIP pads.** A DIP whose datasheet draws
  the body and the leads but no hole (TI's AM26LS31CN and UCC1895J) took KiCad's DIP hole and pad (0.8 mm / 1.6 mm)
  only when the read listed the holes as unread. A read that left every size blank as the drawing does, and listed
  nothing because nothing printed was unreadable, failed its own check build and the part was held. A table with no
  hole or pad size at all now takes KiCad's DIP pads too, with the same note to check the maker's hole. A table
  with any size of its own, or a hole the read gives, is still the read's, and only a plain DIP's rows qualify.
  Only a custom table counts as blank (a connector's datasheet prints its holes), and a blank one is held when the
  pages read print a recommended land. A plain DIP's two columns must now face each other and be numbered
  counter-clockwise seen from the top, so a second column read a pitch off or a bottom view copied unmirrored is not
  taken as one; every row must be through-hole, by its own type or the default's; polygon copper or a slot counts
  as a size of the read's own; a lead width over 0.7 mm in any form refuses the 0.8 mm hole; the body is checked
  against the pads that will be built; and `ecadlib datasheet` says the pads are KiCad's, since the file it writes
  has none.

#### Changed
- A part released on two agreeing reads by your assistant now also goes through the pinout drawing check when the PDF's text has no pin table, as any other part does. On the real-part scoreboard four parts now wait for that drawing read (baseline 3 released and right, 0 released and wrong, 15 held with a right read, 12 not built); none is released wrong.
- Rewording a hold can no longer quietly turn it into advice. The datasheet route sorted a read's self-check lines into hard holds and advice by copying two phrases word for word ("too far apart to build from" and "the part would be built without its exposed pad"); reworded where they are written, a body far from its own name, or a part built without its exposed pad, would have been released as advice. Those phrases and the "change control:" prefix now live in one place (ecadlib/holds.py) that both the writer and the matcher name, and a test rewords them and checks the part is still held. Nothing held or released changes, and every message reads the same. Architecture review 2026-12-15.
- Holds carry a fixed reason code beside their words. The datasheet reader now gives the lines that hold a part a code where it writes them (ecadlib/holds.py: `ds.too_far`, `ds.no_exposed_pad`, `xcheck.disagreed`, and the lines that say the PDF may not be this part's, such as `ds.web_search`, `ds.drawing_elsewhere` and `xcheck.set_aside`), and the route and the librarian decide on a coded line by its code instead of by matching its English. A code only adds a hold: a line with no code, such as one read back from a file, is still decided by its words. The words people read are unchanged, and tests check that every coded line's words and code give the same decision, so no part is held or released differently. Architecture review 2026-12-15.
- Two agreeing free reads release a part, flagged. With `reader = "assistant"`, a part whose second read (the cross-check) agrees with the first is now built and released instead of waiting for a person, and its review says "released on two agreeing reads by your assistant, not checked by a person". The cross-check still reports it as self-checked, since both reads are the same assistant reading the same PDF. `[datasheet] agreeing_reads = "hold"` keeps the old rule (decision 2026-12-01). A disagreeing second read, or a PDF that may be another part's, still holds. The setting is a rules file key like any other, and over MCP your assistant cannot change it.

- **Shorter MCP tool descriptions.** The tool list an assistant receives with every request is about 4,700
  characters shorter (45,392 to under 40,700), with repeated and padded wording cut and each tool's title sent once. Every sentence about cost,
  your yes, sign-off, what is held and what is refused over MCP is kept. This makes room for new tools.
- **A package only the BOM names is held until something confirms it.** A line with a maker part number whose
  Footprint cell or description names the package was built on that package with nothing to say the BOM was right:
  on 589 real open-source BOMs, B130LAW-7-F (SOD-123) was built on the BOM's SOD-323, SS34FA on SMC, a 1206 fuse on
  an 0603 land. Such a part is now held, and the reason says which case it is and what to do: no part search ran
  (add a free DigiKey or Mouser key), the listing names another package or none ecadlib can compare, several makers
  list the number, no listing was found, or the line is do-not-populate. In every case you can compare the land
  with the datasheet and release the part, or pick the footprint yourself, which settles the hold. Confirmed, so
  released as before: a part search listing that names the land built, the part number's own size or package code
  when it names that land (`RC0603FR-0710KL`, `TPS54331DR` on SOIC-8), KiCad's own symbol-and-footprint pair, a
  KiCad footprint named after the part, a symbol in your own library that carries the same footprint. Not affected:
  lines with no part number (or with `RED`, `0603`, `Conn_01x04` in that cell), and lines that name no package (the
  land came from the part search or KiCad). Expect fewer ready parts on a run with no distributor keys: on the 145
  real BOMs that have such parts, about one ready part in six is now held. The bundled demo shows it: 3 ready and 4
  held (the LED waits), where it was 4 and 3. See [docs/part-lookup-keys.md](docs/part-lookup-keys.md).

- **Fingerprint schema 8.** Libraries released earlier show no change after the upgrade: a part with no copper
  besides its pads keeps the same hashes, and older releases are compared through their saved files.

- Expect more holds: these checks hold some correct parts too (for example an MLCC from a maker ecadlib has no
  part-number rule for, with no dielectric on the line).

- **EasyEDA is asked last.** Every EasyEDA conversion is held until a person has compared it, so EasyEDA answering
  first kept parts held that the standard table or the datasheet read could have built: in the live 110-part
  benchmark of 2026-12-07 (`--sources easyeda,standard,datasheet`) 10 parts were held on EasyEDA answers while the
  parts built from datasheet reads were 34 of 34 right. EasyEDA now builds only what the other sources could not,
  whatever `[sources] order` or `--sources` says, and the default order is `kicad, standard, datasheet, easyeda`. Its
  facts (LCSC's datasheet link, maker, package) are still taken at its place in the order, so the datasheet read finds
  the same links as before. EasyEDA's symbol beside another source's land now also needs the same pitch and spread of
  pads. Parts held on an EasyEDA answer by an earlier version are built again on the next run. Expect more datasheet
  reads (and their cost) on BOMs with LCSC numbers: a part EasyEDA would have built and held is now read first. EasyEDA's
  own package label (the part search's case when only EasyEDA gave one) no longer picks or confirms a standard land:
  it is a CAD label, not a distributor's listing, and with EasyEDA last the standard table would otherwise have
  released such parts with no second source. Changing the default order changes the rules' fingerprint, so
  `ecadlib rebuild` reports that the library rules changed.

#### Removed

- `ecadlib upkeep` no longer opens GitHub / GitLab issues or pull requests (`--github`, `--gitlab` and their options now stop with a one-line message), and the `[notify]` webhooks (Slack, Teams, JSON) and `ecadlib notify` are gone; the weekly checks and their report (.md and .json) are unchanged, and an old ecadlib.toml with `[notify]` or the `[agent]` GitHub / GitLab keys still loads, with a one-line note that they are ignored.
- **The shared store of checked parts** (it was never switched on: there was no public store). `ecadlib store`,
  `ecadlib store-repo`, the `[store]` settings, the store as a source, its upkeep check and the MCP `store` source are
  gone. A part an older
  ecadlib built from the store, or released because a store record agreed with it, is held until you release it
  yourself or build it again (`ecadlib librarian BOM --refresh PART`).

- **Leftovers of parked and cut features.** Altium 365 pull and the library agent were parked on 2026-10-19 (branch
  `parked/agent-and-a365-pull`) and price and stock tracking was cut, but code for them stayed on main: the plan
  statuses `existing` and `deleted_in_workspace`, the "Already in Altium 365" report section, the release check's
  special case for pulled parts, the agent queue's statuses and migration kinds, the review-queue item shape in the
  visual check, and the price, stock and order-size fields read from distributor answers (only the LCSC number is still
  read from them). A plan written by those features still loads: a part with one of their statuses is held, with the
  reason "the plan gives this part the status ..., which only a removed feature wrote", until it is built again.
- **Automatic crash reports.** ecadlib no longer offers to send crash reports by itself: the one-time question after
  a crash, the setup page's switch, `ecadlib report-bug --auto` and the site's `api/crash-report.js` endpoint are gone,
  with `api/_crash-report-allow.json` (an 8,000-line generated list that most commits had to rebuild, and a steady
  source of merge clashes) and `scripts/build_crash_report_allow.py`. There are no outside users yet, so it was carrying
  cost without use. Bugs are still saved on your computer, and `ecadlib report-bug` still opens a pre-filled GitHub
  issue you read before sending. ecadlib now sends nothing to this project at all; the privacy texts say so.

- **The `ecadlib dblib` command.** With a plan it only ran `ecadlib dblib-sync`; with a BOM and `--draft` it wrote an
  unchecked table skeleton whose rows named .SchLib / .PcbLib files it never wrote. Use `ecadlib dblib-sync plan.json
  --to DIR`, which writes the DbLib, its table and the parts' model files, release-checked parts only. Calling
  `ecadlib dblib` now says so and writes nothing. The web UI's and MCP's DbLib export already went through dblib-sync
  and are unchanged.

## [0.4.1] - 2026-11-22

The first release since 0.4.0, with four weeks of work from `main`. Nothing in it needs a new setting, but a few
defaults changed (below, under *Changed defaults*). It is a patch-numbered release because 0.5.0 is kept for the proven
BOM-to-Altium 365 flow.

**Why upgrade.** On a fresh install with no keys and no AI (2026-11-22), 0.4.0 got 0 of 16 parts ready on the first
real open-source BOM tried (The Open Book) in 212 s; `main` of the same day, just before the last fixes in this
release, got 6 of 16 in 20 s. Across 9 real open-source BOMs, `main` with #284 got 95 of 323 lines ready with no keys.
1,552 public BOM files ran through it (one run stopped on a footprint name, now fixed), and together with fake BOMs
in the same formats they showed three ways to build a part wrong; all three are held now (#285). On a 1000-part BOM (998 lines, offline replay with saved datasheets,
datasheet reads by Claude Haiku 5.5 on Amazon Bedrock, 2026-11-20) 709 lines were ready with no person's look, and
none was found built wrong (one found wrong in the first run was fixed by #279 before that count). These are
measurements on those sets, not a promise for your BOM: check parts before you build a board with them.

**Highlights.**

- Datasheet reads with no API key and no cost: `--read-with-assistant` hands each read to an AI assistant you
  already use, with the same checks as a paid read.
- Claude through Amazon Bedrock (`[ai] provider = "bedrock"`), signed with your AWS credentials.
- KiCad: a toolbar button in the schematic editor (KiCad 9+), and `ecadlib kicad-install` / *Use in every project*
  to put a library into KiCad's own tables.
- More datasheets found by themselves: every download way in a plain `pip install`, the Internet Archive's copy of a
  dead link, distributor copies labelled as such, and a web search (on by default, billed to your own key).
- Step-by-step DigiKey, Mouser and Nexar key guide, and `ecadlib keys check`.
- Many more safety checks that hold a wrong part for a person instead of building it, and many false holds released
  where an independent source agrees.
- Real BOMs read better: EAGLE text BOMs, combined Manufacturer/MPN columns, Octopart and Digi-Key exports, DNP lines.
- Opt-in automatic crash reports.

**Changed defaults** (the first two can be set back):

- `[datasheet] web_search` is on: a part no free way finds a datasheet for gets one web search, billed to your own
  Claude key (about $0.03 a part on Haiku 5.5, counted in `max_cost_usd`). `web_search = false` turns it off.
- An empty Manufacturer, a missing datasheet link, and a plain resistor or capacitor with a value and size but no
  MPN are now notes, not holds. `[release] manufacturer = "hold"`, `datasheet = "hold"` and `mpn = "hold"` bring the
  holds back.
- `pip install ecadlib` now installs Playwright and curl_cffi, so the install is larger (a few hundred MB).

### Fixed

- A pitch printed only as a range (onsemi's TO-220 outline: G 2.42-2.66 mm, no nominal) is built on the standard pitch at the range's middle, with a note. The read used to be refused as "no nominal value printed" and asked for every page, which can only print the same range (MCP test 2026-12-12: MC78M05CTG). A range whose middle is no standard pitch, or one wider than a quarter of it, still holds.
- A footprint whose datasheet read gives an unplated hole only as its diameter ("2x Ø0.65", USB4105's two pegs) is built with that hole: it failed with "a npth pad needs a drill" (free MCP batch).
- A part whose datasheet read lists its own pads no longer waits for a person only because the second read gave the package another type name (custom vs gullwing) while placing every pad the same way (PTS645SM43, free MCP batch).
- A datasheet read that says a keep-out area ("No conductive traces in this area") is drawn without its size no longer sends the read back as a wider read of every page, which can only say the same (MCP test 2026-12-12: U.FL-R-SMT-1 got a 34-page read for it). The note places no pad, so it does not hold the copper; the part still waits for a person, who draws the area, and a note that names a copper field is still that field's.
- A molded power inductor's printed body (Bourns SRP1265A, 13.5 x 12.5 mm) is no longer called a reading error. The molded family check allowed 1.0 to 9.0 mm, sized for tantalums and diodes, so the honest read was refused and sent back for every page (MCP test 2026-12-12). A coil now gets up to 25 mm; any other molded body keeps the old range.
- **A free read that asks for a page it doesn't hold is told what to do.** A read holds a few picked pages,
  numbered 1-N. When your assistant asked for datasheet page 19 of a 6-page read, ecadlib said only "this read has
  pages 1-6". It now names the datasheet pages the read holds and says to answer from them: ecadlib asks a wider read
  with more pages when it needs one.
- **A DPAK's 2.28 mm pitch counts as standard.** ST prints the DPAK lead pitch as 2.28 mm (STD25NF20). ecadlib's
  list of usual pitches had 2.29 mm, just past its tolerance, so a correct datasheet read was questioned as a unit or
  reading error and sent back for a wider read.
- Datasheets: a custom or connector footprint whose pads the read placed itself (a pad table copied from the maker's land) is no longer released because a second read agreed on the body, pin count, pin names or pin sides: that check never looks at the pads. It now needs the land drawing's printed numbers to agree (or, for an exposed-pad table, a second read agreeing on every number the table was checked against); otherwise it is held for a look, and the review says why. Footprints built from a standard table instead, and land blocks (three numbers sizing a row of pads, already checked by the copper check), are unchanged. Found on Haiku 5.5 through Bedrock: SiT1533's pad 3 was read 0.2 mm wide at 0.9 where the drawing has 0.4 at 0.8, and the part was released.

### Added

- KiCad 9 and newer, the ecadlib button in the schematic editor: *Add part* now hands the part it built to KiCad's own
  Paste. The window puts the symbol on the clipboard in the form KiCad's Copy uses, so Ctrl+V (Cmd+V on a Mac) in the
  schematic editor puts it on the cursor to place, linked to `ecadlib:<symbol>` with its footprint, part number and
  maker filled in, as Place > Add Symbol would. Before, the part had to be looked up again in Place > Add Symbol. A
  part with several units pastes unit A (the window names the others). *Copy the symbol again* puts it back after
  another copy. The job writes the text to `JOB/paste.txt` (`kicad_menu.schematic_paste`). Pasted and placed in real
  KiCad 9.0.9 and 10.0.8 (Linux).
- A second way to find parts sold only at LCSC: `lcsc_search` (on by default after `jlcpcb_search`, before `easyeda`). When JLCPCB's part search refuses (on the 1000-part run it answered 403 after the 12th line, so 914 lines never got an LCSC number) or lists nothing, the MPN is looked up in the free jlcsearch parts index and each exact match's LCSC product page is read for maker, package, description and datasheet link. Only an exact MPN counts; a product page that names another part or number is not used; with clone listings no single maker is named. A 403/429 from either site stops it for the rest of the run. `ecadlib sources-check` (weekly) now checks both endpoints too. `[providers] unofficial = false` keeps it out.
- Claude through Amazon Bedrock: `[ai] provider = "bedrock"` (with `region`, else `AWS_REGION`) sends the same datasheet reads to Claude on your AWS account, signed with your AWS credentials, with no Anthropic key. `model` stays the Claude name (`claude-haiku-5-5`); ecadlib sends the region's inference profile. No Message Batches, refusal fallback or web search through Bedrock, and it does not fetch PDF links, so a datasheet ecadlib could not download is not read. See docs/models.md.
- Datasheet reads confirmed by more of the datasheet's own text (free, no model). A pinout drawing ("8-pin package connections, top view") now counts like a pin table: each pin number is paired with the name printed beside it, by position on the page, and a name halfway between two numbers is never guessed. A pin table on another page for a package with more pins than the part (TL074's 20-pin LCCC table after its 14-pin SOIC one) no longer keeps the part waiting. On the 17 reads of the 1000-part sample, 5 symbols are now released with no person's look instead of 2 (TL074CDR, M24C02-WMN6TP, SI4401BDY-T1-E3 added); none of 403 deliberately scrambled pinouts was accepted.
- Datasheets: molded and chip parts (power inductors) whose datasheet prints the maker's land but not the terminal length are built from that land instead of failing (NRS4018). With no terminal to compare, the land must reach the body's ends and its pads must not meet, or the read fails its checks.
- Datasheets: a two-row DFN whose maker letters D and E the other way round (ST's TDFN-12 2 x 3 mm, D = 3 along the pins) is turned to its rows when they fit only one way, instead of failing its checks (STM6601).
- Datasheets with `--read-with-assistant`: a part whose PDF ecadlib could not download now asks your assistant to download it into `datasheet/assistant/pdfs/<MPN>.pdf` (its `request.md` says what was tried); the next run reads the read from it. The part's log says "read by your assistant" instead of a model's name.

- Datasheets: reads with no API key and no cost. `ecadlib librarian BOM --read-with-assistant` (or `[datasheet] reader = "assistant"`) sends nothing to any AI service: each datasheet read the run needs is written to `<plan>/datasheet/assistant/<part>-<key>/` (the pages a model would be sent, as PDF and pictures, its instructions and the answer's schema), and `READ_ME.md` there lists what waits. Your own assistant (Claude Code, Claude Desktop, any chat that reads PDFs or images) writes `answer.json` in each folder; the next run reads it exactly as a model's answer, with the same checks and release rules. On a 1000-part real BOM about 330 parts waited on a datasheet read; before this, only a paid key or a hand-made patch could make those reads. See docs/bom-and-datasheets.md.
- Setup: a step-by-step guide to the optional DigiKey, Mouser and Nexar keys, in three places that say the same: a new **Part lookups** card on the setup page (paste, Save, **Check it works**), `docs/part-lookup-keys.md`, and a "Distributor keys" page on the website (`/keys`). `ecadlib keys check [digikey|mouser|nexar]` runs one test search (NE555DR) with the saved keys (free for DigiKey and Mouser) and says what to fix when it fails. Nexar's check asks for one result, as Nexar counts every part it returns.
- Datasheets: the web search for a part with no datasheet (`[datasheet] web_search`) is now **on by default**. It runs only after every free way has failed for the part (each link by every download way, your datasheet folder, the Internet Archive's copy), and it is billed to your own API key: about $0.03 a part on Haiku 5.5, counted in `max_cost_usd` and written to `cost.jsonl`. The part's review says its datasheet was found by a search. It runs before the hand-off to your own browser, so nothing asks you to download a file by hand while a way that runs by itself is left. Turn it off with `web_search = false`, or for one run with `ECADLIB_NO_WEB_SEARCH=1`. A search that found no PDF of the part is not repeated for 30 days, so a part with no datasheet anywhere is not paid for on every run. It needs a Claude key; with none, or another provider, nothing is searched and the part goes on as before.
- Datasheets: the second search, for a package drawing the datasheet does not have, has its own switch, `[datasheet] web_search_package`, off by default. **If you had `web_search = true` and want that search, add `web_search_package = true`.**

- Datasheets: when none of a part's datasheet links gives a PDF (the link is dead, or the maker's site refuses every way of downloading it), ecadlib now uses the Internet Archive's saved copy of the link (`[datasheet] archive`, on by default; free, no key). The copy must name the part like any other PDF, and the part's review says where it came from and the day it was saved, because the maker may have a newer revision. Only public links are sent to archive.org: never a link to your own network, an intranet name, or a link holding a user name, key or signature. It comes before your own browser is opened and before a paid web search. When its newest capture is not the PDF, up to two older captures are tried. Requests to the Archive are 4 s apart, and a "too many requests" answer stops ecadlib asking it for an hour. See docs/bom-and-datasheets.md.
- Datasheets: the JLCPCB part search's answer names LCSC's own copy of a part's datasheet; that link is now kept and tried after the BOM's and the official sources' links. Before, only the `lcsc.com/datasheet/<C>.pdf` pattern was tried, which now gives a web page for some parts.
- Datasheets: `pip install ecadlib` now also installs Playwright, which drives the Edge or Chrome already on the machine (headless) for datasheet links a maker's site refuses to every lighter way. With curl_cffi (below) every automatic download way now runs after a plain install; nothing has to be installed or run by hand. A machine with neither Edge nor Chrome still needs `playwright install chromium`.
- Datasheets: `pip install ecadlib` now installs curl_cffi, the download way that gets past makers' sites that refuse scripts (analog.com, st.com, Nexperia). It was part of the optional `[browser]` extra, so only the Windows installer had it and a plain pip install could not download those datasheets.

- Automatic crash reports, opt-in: off until the person says yes (asked once in the terminal after the first bug, or the setup page's switch, or `ecadlib report-bug --auto on`). Each bug then sends only its error type, the lines of ecadlib's own code it went through, where it happened and the versions, never the message, to a small endpoint on the project site that files one public GitHub issue per distinct crash (label `auto-report`; repeats raise a count). The endpoint takes only values it knows (file and function names from `api/_crash-report-allow.json`, built by `scripts/build_crash_report_allow.py`; command names; error classes; version numbers) and limits reports per address, overall and for new issues (optionally in a Redis store set up in Vercel). At most 10 a day per user account; a dead endpoint delays a command's exit by 1.5 s at most; `ECADLIB_NO_CRASH_REPORTS=1` and `DO_NOT_TRACK=1` turn it off. PRIVACY.md, the privacy page and the terms say so.
- `ecadlib kicad-install DIR` and `ecadlib kicad-export ... --install`: put a KiCad library into KiCad itself, so every project sees it without its own copy. A row in KiCad's global `sym-lib-table` and `fp-lib-table` for each KiCad version found (7 and newer), a path variable `ECADLIB_DIR_<NAME>` for the library folder in `kicad_common.json`, and 3D model paths through that variable (`--models-var`). Other rows and settings are kept (with a `.ecadlib-bak` copy). A KiCad whose global tables don't exist yet is set up from its own template tables, else skipped. KiCad 7 gets a KiCad 7 copy of the symbols. `--uninstall` takes it out again. Checked in real KiCad 9 and 10: footprints and 3D models resolve with no project table.

- KiCad, three more ways in (see docs/kicad.md, "Three ways to get the library into KiCad"). The web page's step 3 has a "KiCad library" box: *Export KiCad library* and *Put it in KiCad (every project)*. The ecadlib window in the PCB editor has *Use in every project*: the project's library goes into KiCad's own tables as `ecadlib_<project>`, its 3D models through a path variable. The schematic editor gets *ecadlib: check BOM* and *ecadlib: fill library* in Tools > Generate Legacy Bill of Materials (added by the setup page's *Add to KiCad*, or `ecadlib kicad-menu add-to-schematic`). New commands: `ecadlib kicad-menu fill`, `kicad-menu add-to-schematic`, `kicad-install --nick`.

- KiCad 9 and newer: an ecadlib button in the schematic editor's toolbar, through KiCad's plugin system (the KiCad API). It opens the same ecadlib window as the PCB editor's button (check the BOM, fill the library, add a part from its MPN, review queue, use in every project) for the project KiCad has open. The setup page's *Add to KiCad* and `ecadlib kicad-menu add-to-schematic` write it into each KiCad 9+ `plugins/ecadlib/` folder and turn on Preferences > Plugins > *Enable KiCad API* (KiCad shows plugin buttons only with it on); `--remove` takes it out. For KiCad 11, which drops the PCB editor's older Python plugins, the button is also set for the PCB editor (not tried: KiCad 11 is not out). Checked in real KiCad 9.0.9 and 10.0.8 on Linux; Windows, macOS and the Flatpak (skipped) not tried.

### Fixed

- Real BOMs from open-source boards (a fresh-install test with nine of them, 2026-11-22), read better:
  - A column with the maker and the part number together (`Manufacturer/MPN`: `YAGEO RC0402FR-071KL`) is split into
    the two; `A X, B Y` gives the first maker's part, the second named as an alternate. Before, the maker's name was
    part of the MPN (`Octavo_Systems_OSD3358-512M-BSM`) and nothing was found for it.
  - Octopart's `Unit Price (@ Batch Size: 1)` column was read as the footprint (a "footprint" 0.45 held parts that
    KiCad's library has), and its row of distributor names as a part with no name.
  - A DigiKey order number in the MPN column (`WM15144-ND`) was released as the maker's part number. It is now left
    out of the MPN, kept as the DigiKey number (Supplier 2), and said in the review.
  - A line whose every cell says `DNP` became a held part named `DNP`; it now names no part (still DNP in triage).
  - `ANY` under MPN and Manufacturer (Tomu's BOM) held each passive as "a maker's name, not a part number"; it is a
    placeholder: no MPN, no maker.
- A plain resistor or capacitor with a value and a size but no MPN (most passives in hobby KiCad BOMs) is a note to
  fill the MPN, not a hold. `[release] mpn = "hold"` holds it again. Inductors, beads and every other part with no
  MPN are still held. On the nine BOMs: 71 of 325 parts ready before, 95 of 323 after (the DNP-only lines are no part),
  with no API key, no AI and no part-lookup keys.
- CI: a Windows job installs the wheel in a clean venv on Python 3.10 and 3.13 and runs a new user's first
  commands, without `PYTHONUTF8` (the test job sets it). The installed-package smoke test now also runs the librarian
  on a small BOM (maker/MPN in one column, Ω and µ) and `ecadlib status`.
- KiCad export: a part the librarian called passive only from its BOM line's letter (R5, C3, L1 with a folder that does not say so) got passive pins in the Altium symbol but kept its source's pin types (input, output) in the KiCad one. The plan now records the decision (`librarian.passive`) and the export and `resolve` use it.
- Open items of the deep-dive testing (2026-11-12), closed:
  - Datasheet reader: a read that names a package of the standard table is now compared with it pad by pad, not only by the box around its leads. Held now: a terminal read twice too long or half as long on a larger part (the pads grow inwards, the box stays the same) and a two-pad part's length and width the other way round. A pad's centre over 0.5 mm from the package's, or a side over 0.75 mm and a quarter off, holds the read. Lands with a tab are left out of this check. An exposed pad far from the size its own name states (over 0.4 mm and a quarter) holds the read; it was a note before. A body far from the size code in its name (`EIA-3528`, `3216Metric`) holds the read. On the sweep of 609 one-value misreads: held 467 -> 484, built with changed pads 56 -> 40, gross ones 5 -> 3. The 88 real reads of the 2026-10-25 benchmark: none is newly held. A value read twice or half its size whose pads stay inside what makers draw for that package still cannot be told from the numbers.
  - BOM: a spreadsheet formula in the part-number cell (`=cmd|'/c calc'!A1`, `+SUM(..)`, `@SUM(..)`) is not a part number: the part is held. Lines with no part number that share a value and footprint but are described differently (a red and a green LED, a 50 V and a 16 V capacitor) are still one part, but that part is held and the review names the lines. A designator on the lines of two parts (R3 = 10k and R3 = 1k) is said in the review of both parts and on the terminal.
  - Release check: a hold the librarian recorded (`librarian_state.json`) that was taken out of `plan.json` by hand still holds the part, in the release check and at every export. Someone who edits both files can still clear it: the files are not signed.
  - Footprint check: a pad of custom shape with no outline (no primitives) is an error.

- Deep-dive testing of the review fixes (2026-11-12), two gaps closed:
  - Standard parts: the description words that mean "not a two-pad chip" or "has a + side" missed how distributors and makers really write them. Of 65 such BOM lines 46 still came out ready as a plain chip; 5 do now (made-up abbreviations). Held now: `RES NET`, `RESNET 8P4R`, `R-PACK`, quad / dual / pair, `x4`, `4x10k`, bussed / isolated / convex, 4-wire and `4T` sense resistors, trimmers and potentiometers, dividers, `CMC`, coupled / bifilar / 2-in-1 inductors, T / pi / line filters, X2Y capacitors, `LED RGBW` (the W had hidden the RGB), `red/green`, `R+G`, common-cathode pairs; and as polarized: POSCAP, OS-CON, SP-Cap, hybrid, MnO2, `Ta`, `TANTCAP`, `CAP ELECT`, Elko, e-cap, supercapacitors, and tantalum / electrolytic in German, French, Spanish, Polish and Chinese. An LED the description calls reverse mount, side view or right angle no longer gets the plain chip land. A word list can never be complete: a part described in words it does not know is still built as the chip its size names.
  - Datasheet reader: a read that names a package of the standard table but builds lead pads far from that package's land (a side of the box around them over 0.75 mm and a quarter off) is held. Names with no numbers in them gave the name checks nothing to compare, so a 3.1 x 1.6 mm chip read under the name `R_0402_1005Metric`, an SMA body named `D_SOD-123` and a 0402 read 5 mm wide all passed as "ok". A tab package's thermal pad is left out of the comparison (makers draw it in too many sizes). Of 609 one-value misreads of the suite's true packages, 56 are still built with changed pads (82 before), 5 of them gross (12 before). On the 88 real reads of the 2026-10-25 benchmark the check stops one, a read that had already failed, and no right one.

- Datasheet reader, second group from the full review (2026-11-10): more wrong reads are held for a person instead of built. Held now: a body far from the body the package name states; a lead span far from the named standard package's, or far past the foot; a lead wider than the body side it sits on; a body side under 0.1 mm; a value or feature the read itself lists as unread but that would be built anyway (a guessed lead span, a missing exposed pad); a QFN / DFN with no pin split unless the body is square and the count a multiple of 4; a pad number listed twice with another missing; a whole row of a generated footprint numbered backwards. A `same_net` group from the read is used only when the pin table gives those pins one name. `resolve` suggests a pin map only when one pin and one pad are left. Words beside a package name that mean another land ("SMA FLAT", "Mini", "formed leads", a different lead count, "EPAD") no longer resolve to the plain standard package, and SC-90 is SOD-323F. A held part written by `kicad-export --include-held` says "HELD, NOT RELEASED" in its symbol description and carries the reasons in an `ecadlib Status` field. Some parts that were built before are now held; not fixed: a mirrored tab part given as a pad table, and the held mark is on the symbol only, not the footprint.

- Datasheet fetch: when the headless browser's driver process had died, the next fetch asked the dead driver to close and waited for ever (the datasheet was given up after the full time limit). A driver that is gone is now just let go and a new browser is started. With Playwright 1.64 and later ecadlib could also no longer find the driver's process, so a fetch that never finished could not be stopped; the process is now caught as Playwright starts it, whatever the release.
- Safety fixes from the full code review of 2026-11-10 (ways a wrong part could be released with nobody stopping it):
  - A part the BOM's description calls an array, a network, a common-mode choke, 3- or 4-terminal, a balun or RGB / bi-colour is no longer built as the two-pad chip its footprint column's size (`0805`, `1206`) names, and gets no generic two-pin symbol: it is held and looked up by its part number.
  - A capacitor the description calls tantalum, polymer, aluminium, niobium, electrolytic or polarized is polarized whatever its part number is (the series prefix list is only extra evidence): no unpolarized symbol, no symmetric chip land.
  - Release check: a footprint file the checker, the rule book or the KiCad / Altium comparison crashes on holds that part ("could not be checked") instead of passing it on a warning; such a file on a generated footprint no longer stops the run for every part.
  - `kicad-export`: a part that fails the export's own last checks (the footprint as exported, symbol pins against its pads) is skipped like a held part, with nothing of it written and no publish recorded; a version exported before stays. With `--include-held` it is written and marked held.
  - Every plan has a plan lock, not only plans in a workspace: a reject or approval recorded while `release-check`, `review`, `resolve` or a librarian run was writing a plan in `out/librarian/` could be overwritten. The second command now waits, or says to decide again.
  - `ecadlib fp-edit`: nothing is saved for a footprint that was not read as a pad table (the saved rename later renumbered the symbol's pins only), and a rename onto a number another symbol pin keeps is refused.
  - Symbol re-layout keeps both pins when one number carries two different signals, so the "pin number used by 2 different signals" hold still fires.
  - A released `.SchLib` whose own MPN, Value or other parameters were edited in the file is no longer shipped as the released revision by `dblib-sync`, the Altium 365 push and `kicad-export`: the released copy goes out, with a warning.

- KiCad starting ecadlib: the PCB editor window and the schematic editor entries start ecadlib without the `PYTHONHOME` / `PYTHONPATH` KiCad sets for its own Python. In KiCad 9 on Linux that path put the system's older numpy ahead of ecadlib's and ecadlib stopped at start ("C extension: None not built"). The `PYTHONPATH` ecadlib was set up with is saved in `ecadlib_cmd.json` and kept.
- `kicad-install` / `kicad-export --install` messages: `--uninstall` no longer ends with "restart KiCad to see LIB"; a KiCad version that stopped part way (KiCad 7 with no library table yet) is no longer reported as installed; the export summary names the path variable its tables use and, with `--install`, no longer suggests exporting into a project instead (it suggests `kicad-install` when not installing).
- KiCad PCB editor window (`assets/kicad_action_plugin.py`, `kicad_menu.py`, `kicad_pcm.py`): the job (`kicad-menu run-job`) now lists the library in the project's sym-lib-table / fp-lib-table itself, finding an existing pretty-printed `ecadlib` row instead of adding a duplicate (KiCad refused the whole table), so a window closed mid-job loses nothing; the next press of the ecadlib button offers to place a footprint such a job built. Open review queue shows its failures (ecadlib not found, no result, an error result) instead of closing; every job's output goes to its log. The python fallback probe runs in an empty folder and imports `ecadlib.kicad_menu`, so a project's `ecadlib/` library folder no longer passes for the package. A placed footprint gets the next free reference of its part's prefix and the part's value, not `REF**` and the footprint name. The Plugin and Content Manager zip carries `ecadlib_cmd.json`, and with both installs present only the first copy registers. A KiCad 7 window passes `--kicad 7` and gets KiCad 7 symbol and footprint files (KiCad 7 refused the 20231120 symbol library). The PCM schema lookup on Windows tries KiCad 7.0 through 15.0.

- Commands that download (librarian, triage, datasheet, resolve, kicad-export and the others with `--cache`) keep their download cache, and with it the paid datasheet answers, in `<workspace>/http_cache` when a workspace is set up: the same cache the web UI, the MCP server and the menus use. Before, it was `out/http_cache` of whatever folder the terminal was in, so a run from another folder or from the web UI downloaded and paid for the same datasheets again. Without a workspace (or when its folder is missing) it is still `out/http_cache`, and an `out/http_cache` that already holds downloads keeps being used until the workspace has its own, so answers paid for before are not paid for again; `ecadlib review` looks in both.
- Setup page: the Altium 365 address is saved as the workspace's own address (`https://acme.365.altium.com/`) when a page of the workspace was copied (`.../projects`); an address with a line break, a tab or a `user:password@` in it is refused instead of saved (the password would have been kept in `ecadlib.toml`). Errors name the full folder that was typed ("give the workspace as a full path, e.g. C:\Users\...\Documents\ecadlib", not "e.g. ecadlib"), and a workspace folder that cannot be made says so instead of "Something went wrong".
- Bug reports also blank quoted values with spaces or escaped quotes (`password='my pass phrase'`), `client_id=` values and the company name in an Altium 365 address.

### Changed

- The first part looked up in a new workspace no longer waits about 4 minutes for the KiCad library name index. ecadlib now ships a copy of that index, and a workspace without one starts from it; it is refreshed from gitlab.com after 30 days as before. If gitlab.com times out or answers 429 while building it, the shipped copy is used instead of none, so the part is not built without the KiCad library. `scripts/build_kicad_index.py` refreshes the copy before a release; `ECADLIB_KICAD_SNAPSHOT=0` turns it off.

- An empty Manufacturer no longer holds a part: the release check gives a note to fill it before ordering (`[release] manufacturer = "hold"` brings the hold back). Add part in Altium with the Manufacturer box left empty now fills it from the free LCSC/JLCPCB part search when that exact MPN is listed under one maker, and says where it came from; when the same MPN is listed under several makers (clones), nothing is filled and the triage says so.

- The ecadlib dialog in Altium: its buttons light up under the mouse and darken while held, the close mark turns red under the mouse, and the header shows the small ecadlib mark. While ecadlib works, the window keeps its height (the buttons no longer jump), the rows are redrawn only when they change, and the status line counts the seconds. While Altium builds and installs the library, the dialog says Altium is busy and ignores clicks, so a click made during the build no longer lands on the result's buttons. The result rows come in about four times faster. The "still working" question no longer stacks or marks a job that finished meanwhile as stopped.

### Fixed (2026-10-29 full test in Altium)

- A symbol that matches the part number once a reel or lead-free code is taken off (NE555D + R, TPS62162DSG + R, -TR, PBF) no longer holds the part as "check the variant". An R or T after a separator (ATmega8A-P + T is TQFP, not PDIP) still holds. The KiCad symbol's datasheet link names the maker (www.ti.com: Texas Instruments) when the part search has no single maker, and only if that maker is among the ones it lists.
- No datasheet link is a note, not a hold (`[release] datasheet = "hold"` holds it again); the Altium result says so on a ready part, as it does for an empty Manufacturer.
- A part source answering that the account's limit is used up (Nexar: "You have exceeded your part limit of 0") no longer counts as unreachable: a part number no source knows says Not found again, and the BOM check stops counting those lines as "source refused/unreachable".
- The Altium dialog's status line no longer runs past its edge while Altium builds and installs the library; long progress text ends in "...".

### Also in this release (pull requests merged without their own changelog lines)

Summarised from the pull requests; each PR's description has the details.

- Part search (DigiKey, Mouser, Nexar, LCSC): value and size read from makers' part numbers (#252); the part
  search's case text kept and used, so fewer parts are held after it (#253, #254, #266); DigiKey's case found when
  several makers share a part number (#258), its token renewed on a long run instead of HTTP 401 for every later part
  (#257), its per-minute limit waited out and its daily limit stopped at (#260); Mouser's NXP case read after its
  category (#260) and Mouser paced (#255); a typo-away listed number suggested, maker names in an MPN cell held
  (#268); Molex zero-padded numbers and renamed makers matched, and the review says why no source lists a part
  (#264); a Nexperia/NXP packing code (`,125`) is not part of the part number (#276); messy MPN cells cleaned (#266).
- Kinds of parts: thermistors and varistors get their own kind and KiCad's own symbols (#261); fuses, test points and
  mounting holes get symbols (#252), and fiducials and mounting holes release (#259); tantalum case lands and AVX chip
  sizes (#252, #259); Coilcraft "XXX" inductor lands (#266); bead values in kilo-ohms (#268); diodes and LEDs in axial,
  DO-15, PowerDI-123 and SOD-882 cases and a two-way TVS symbol (#269); transistors and SOT diodes, including SO-8
  MOSFETs and diodes named by ANODE/CATHODE words (#272).
- Releasing more parts with no person's look, only when an independent source agrees (#256, #263, #267, #270, #271,
  #273, #275, #277): KiCad matches by name checked against the part search and the part number; a maker's land read
  released when the PDF's land drawing prints its sizes; pinouts confirmed from a datasheet's pin drawing by a second
  picture-only read checked against package rules; free checks that use the part's own PDF from your datasheet folder
  or your assistant's downloads. An error inside one of these checks keeps the part held (#271).
- Holding wrong parts (the datasheet reader and the BOM): reader holds for misreads found on parts the code had not
  seen (#245, #247), on tab packages (#238), and for lead widths read half or twice, a named exposed pad left
  out, or a pitch that is not the package name's (#243); a BOM with no Value column no longer releases resistors,
  capacitors and inductors with a blank value (#240); a resistor or capacitor whose Value is only a rating (`50V`,
  `X7R`, `1%`, `0603`) or whose sizes clash is held (#249, #250); foreign-language and EAGLE BOM headers read (#249);
  a part's own symbol kept on a re-run (#254); fixes from the 100-part real BOM run, including stacked pins, TVS
  direction and connector symbols (#255).
- Real BOMs from public hardware projects (#285): EAGLE Partlist / Values text exports read (they were refused or
  read as one garbled column); EAGLE's `Part` column of designators beside a real MPN column is the designator; MPN
  cells holding a size and value (`0805, 4.7uF`), a Digi-Key order code (`-ND`) or plain words (`Blue LED`) are not
  used as the part number. Held now instead of built wrong: a resistor whose bare-number Value disagrees with its part
  number's code (Value `430`, MPN `0603WAF4302T5E` = 43k), `0603M` / `1608M` read as a resistance, and a chip passive
  sized only by its part number under a footprint name of another chip size. A footprint name Altium can't store holds
  that part instead of stopping the run; an .xlsx openpyxl refuses is read by the plain reader; a Git LFS pointer file
  says so.
- Datasheets: distributor copies labelled as such, and every link listed when a PDF must be fetched by hand (#274).
- Site: a new Altium and KiCad walkthrough (#231).
- Testing fixes: BOM grouping, metric chip sizes, duplicate part names, designators that name no entry, kicad-install
  safety, plugin and command crashes (#242); LCSC package ranking, EasyEDA conversion, reader over-holds, edited
  ledger lines, the spend cap across repeats and JSON errors (#244); `step-gen` takes a `.kicad_mod` file and the
  DbLib export is ready for pandas 4 (#230).
- Benchmark: a stricter scorer (a footprint from the reader's own land counts as right only when that land was checked
  against the datasheet) and active-low pins from the PDF (#236, #237); `eval run --skip` for the held-out part of
  the set (#243); the site's benchmark card made honest (#228).

## [0.4.0] - 2026-10-27

The first release since 0.3.1. It writes files 0.3.1 cannot read (librarian_state v3), so it is a minor release. Highlights: the release gate (only parts that pass the release check publish), change control (`ecadlib part`), the live accuracy benchmark at 87 of 110 parts fully right on the parts the code was tuned on (docs/benchmark.md), `ecadlib nexar signin`, `ecadlib mcp --http`, and the time and review lines in `ecadlib status`.

### Added

- Bug reports the user sends themselves: an error ecadlib did not expect (from a command, the web UI, the MCP server or the Altium / KiCad menu) is saved on this computer with API keys, tokens, e-mail addresses, the user name and home folder blanked out. `ecadlib report-bug` and **Report a bug** in the web UI show that text and open a pre-filled GitHub issue; nothing is sent unless the user presses Submit there. PRIVACY.md and the site's privacy page say so.
- A dimension printed as a nominal with two one-sided tolerances is read as min/nom/max in either order, including an unsigned zero side: "0.7 +0.1/0" (JST's board hole) is 0.7 to 0.8 mm, "3.56 -0.25/+0.15" reads like "3.56 +0.15/-0.25". An unsigned non-zero side ("0.7 +0.1/0.05") stays unread, since it could mean either way.
- An answer the parser rejected is kept (`datasheet_results/rejected/`), and a later parser that reads it uses it with no new read, so a parser fix can be re-scored for free.
- When an answer leaves out a maker's land that its pages print (or TI's PowerPAD thermal land), the one feedback turn names the page and the land fields, so the part can build instead of being held. A saved batch answer gets that turn in a later live run too; `--cached-only` never sends it.
- pypdfium2 is now a core dependency, so `[datasheet] zoom_drawings` can render close-ups on every install. With zoom on and no renderer, the reader warns once and marks each part `zoom_skipped`, and `ecadlib eval run` stops before it reads.
- A maker's land can give only the thermal land (`land.ep_across` / `ep_along`, and `ep_mask_*`), for a land page that sizes the thermal pad but not the signal pads (OPA569DWP p19): the signal pads come from IPC-7351B and the thermal pad from the datasheet. Before, the reader had to leave the land out, and the part was held for a missing PowerPAD land. A land that gives only some of pad_length / pad_width / pad_center, or none of the pads, is flagged. The benchmark counts such a land as the maker's when the exposed pad is its thermal land. The reader's schema changed, so answers saved before are read again on the next live run.
- The self-check takes a package name's EP size that the land page gives (its copper or mask opening) or that lies within the drawing's min-max. TLC5951DAP was read right and still refused, since its EP3.39x6.35 is TI's mask opening, not the midpoint of the 5.05-6.35 x 2.69-3.39 pad.
- A wider retry keeps every page an earlier, narrower try sent, including the whole-PDF retry when it is cut to the page limit. TLC5951DAP's 22-page retry had lost the land pages 49-52 that its 6-page first try sent.
- Solder-mask-defined thermal lands (TI PowerPAD). The datasheet reader can give the mask opening on the thermal land (`land.ep_mask_across` / `land.ep_mask_along`) when the land page draws it smaller than the copper, and the footprint draws it as KiCad does: copper only on the thermal pad, a mask-only opening of its own, and the paste windows inside the opening (TLC5951DAP: 5.2 x 12.5 mm copper, 3.39 x 6.35 mm open). Altium gets the copper pad tented and the opening as a Top Solder region. The pad check takes a mask-only opening over a pad's centre as that pad's mask, the paste check measures such a land's paste against its opening, and a rectangular mask window read back from Altium is a mask-only pad again. A mask opening read the other way round is turned with a note, and one that cannot fit the copper is left out with a note. The silkscreen and courtyard now clear the thermal land drawn, not the package's smaller pad. A maker's thermal land that reaches the lead pads (OPA569DWP: TI's "Minimum Area" copper of 7.59 x 12.95 mm runs 0.17 mm into the SOIC-20W lead pads) is still held, and the hold now says so (or, when the land would fit turned, that it was likely read the other way round). The reader's schema changed, so answers saved before are read again on the next live run.
- `[datasheet] web_search = true` (off by default): when no link, part source or folder file gives a part's datasheet, one Claude web search asks for the maker's current PDF; each link found is downloaded and kept only if it names the part, the cost counts toward `max_cost_usd`, and the link is remembered so the part is not searched again. See docs/librarian.md.
- A datasheet link that answers 200 with an empty page counts as refused, so the browser-headers and Chrome-fingerprint ways are tried (infineon.com gives a script nothing; the 2ED21824S06J PDF downloads the second way).
- The datasheet reader can give a maker's land whose pin 1 pad is drawn another size (`land.pin1_length` / `land.pin1_width`: onsemi's WDFN8 pin 1 0.88 mm long where the others are 0.78, Nexperia's SOT143B pin 1 1.0 mm wide where the others are 0.6), and the footprint draws pin 1 that size, keeping the row's outer end and its lead's centre line, as KiCad does. Before, NCP4308AMT and BCV61 came out with every pad the same. The reader's schema changed, so answers saved before are read again on the next live run. The kicad-v1 errata gain a pad renumbering for AH1806-W (`reference.renumber`): Diodes' SC59 has pin 2 alone on one side, where KiCad's SOT-23 numbering puts pin 3, so a footprint built the datasheet's way is scored right.
- Part descriptions say what the part is, never which tool made the file. A part with an LCSC number gets LCSC's own description of it (a JLCPCB parts search for that number), e.g. "-20℃~+70℃ 16MHz 20pF ±10ppm ±30ppm HC-49S-SMD-2P-Mini Crystals ROHS" for C2975360, which was "Crystals, CRYSTAL-SMD_L7.0-W4.0-LS7.8" (EasyEDA's tag and footprint name). The part search's text comes before EasyEDA's own, a shared Resistor / Capacitor symbol's "Resistor" is no longer the part's description, and nothing is made up from the category and package ("IC, C2975360" for a crystal): a resistor, capacitor or inductor no source described is described from its own BOM line ("RES 10kΩ 1% 0603"), any other part without source text is held for its Description. Footprints and symbols lose "generated by ecadlib (prototype - review before use)", "converted by ecadlib.easyeda_convert" and "read from the datasheet by ecadlib.datasheet"; a converted EasyEDA footprint is described from its package ("CRYSTAL-SMD, 7.0 x 4.0 mm body, 2 pads") and keeps EasyEDA's credit in a Credit field. Only a KiCad-library footprint names its source in the description, with its CC-BY-SA 4.0 label. Parts already released keep their text until they are built again (`--refresh`, or added again from the menu).
- EasyEDA / LCSC parts get EasyEDA's own 3D model: the STEP file the footprint names is downloaded, placed on the footprint (its rotation, centre and board side), embedded in the PcbLib and gives the body height, so LCSC parts such as the YXC crystal X322512MSB4SI are no longer held for "no 3D height". A model that looks turned or off the pads is flagged for review; the footprint records `easyeda:<uuid>` with EasyEDA's credit. If the download fails, the generated model or box is used as before.
- A missing or out-of-range 3D height is a note to check, not a hold: the part goes into the library and the Altium dialog says to check its 3D body. `[release] height = "hold"` brings the hold back.
- **Release anyway** in the Altium dialog: a held part (other than a missing file or a change waiting for approval) can be released from the ecadlib popup. It shows why the part is held, asks why it is fine, and releases it like the review queue (`release-check --allow` with your name and reason, revision 1 in the change-control ledger), then puts it into the library.
- Datasheet downloads get past makers' sites that refuse scripts (analog.com, Nexperia). When ecadlib's own request is refused (403, 429, 503, a bot-check page, a dropped connection, a TLS or certificate error; never a 404 or a host that never answers), it tries a desktop browser's headers, then Chrome's TLS fingerprint (curl_cffi), then a headless Edge or Chrome (Playwright) in a fresh profile that does not say it is driven by a script, and last, in a run someone is watching, opens the link in your own browser and takes the PDF from your Downloads folder. On by default (`[datasheet] download`, `handoff`, `handoff_wait_s`, `downloads_folder`); `pip install "ecadlib[browser]"` adds the two optional tools. Nothing solves a CAPTCHA, signs in or reads your browser's cookies. The cached PDF records the way that got it (`via`), as does `ecadlib eval run`, which never hands off.
- `[datasheet] folder`: a folder of datasheet PDFs you downloaded by hand, for makers' sites that refuse scripts and for BOM lines with no link (#129). A file named for the part (`<MPN>.pdf`, or the MPN then a separator) is read before any link. A family datasheet (`LTM4671.pdf` for `LTM4671IY#PBF`) is read only when no link gave a PDF, and a file named for another part number (`BAT54S.pdf` for `BAT54`) only when no link gave a PDF here and your browser got none either (before a refused link is left to the API to fetch); both hold the part until a person confirms the file. The part keeps its public link, and only the file's name is recorded. A refused download now says to save the PDF there as `<MPN>.pdf` (`-` for a character no file name can hold, as in `LM1117MPX-3.3/NOPB`), says how to set the folder when none is, and first names a file already there that is not a PDF. A folder that does not exist or cannot be read is named in the review and in what was tried, the links are tried as ever, and `ecadlib doctor` warns about it. `[datasheet] standard_land` (default `off`) uses the checked standard land when a read's pin count, pitch, body and exposed pad fit exactly one standard package (`auto`: only when the read left a number blank or the datasheet prints no land). `ecadlib eval run --datasheets DIR` reads a benchmark's hand-downloaded PDFs and gives the pass rate without them.
- Change control (#105): no library update can silently change a released part. Every writer (librarian re-runs, `upstream --update`, `upkeep --apply`, resolve, dedupe, datasheet passes, style apply and the KiCad / DbLib / Altium 365 publishers) compares what it would leave with the released revision, classifies each difference (identity, electrical, geometry-major, geometry-minor, cosmetic) in plain words, and holds what the `[change]` policy says to hold until a person approves it (`approvers = 2` is the two-person rule). New: `ecadlib part status|show|diff|history|approve|reject|revert|fingerprint`, the append-only `library.ledger.jsonl` with every released file kept for revert, the held update and the revisions in the web UI, an approved change pushed as a new Altium 365 component revision (optional life-cycle transition `[change] a365_transition`), `ecadlib project check|freeze|scan` (KiCad drift and freeze, the Altium 365 out-of-date list, the usage index), and an upkeep `changes` check. Corpus run over KiCad 9.0.8 to 10.0.0: 234 parts held, all real changes, none missed (docs/change-control.md).
- The datasheet reader asks for the maker's thermal-pad land (`land.ep_across` / `land.ep_along`, e.g. TI PowerPAD's 3.4 x 5 mm around a 3 x 3 mm exposed pad), and the footprint's exposed pad uses it, as KiCad does. The reader's schema changed, so answers saved before are read again on the next live run; `ecadlib eval run --cached-only` still scores them (sync and batch runs).
- Fixes from the first live benchmark runs (#42). A dimension printed with its tolerance (6.5±0.2, 3.56 +0.15/-0.25) or as a range (6.3~6.7) gives min and max instead of being left blank (LP38693MP-1.8). A blank pin count is taken from the package name or the pin table when they agree, never from a depopulated name like SOIC-14-16 (UCC25800). A read whose optional-fields text is filler ("x") is no longer thrown away, and a part's route keeps its best answer when a later read comes back worse (CY14U256LA-BA). A fine-pitch BGA land read as SMD-defined whose copper would not fit the pitch is built copper-defined with a note (TPS628436YKA). The kicad-v1 errata gain PCA9557BS (KiCad's reference is the 3 x 3 mm variant; the BS part is SOT629-1, 4 x 4 mm at 0.65 mm) and 27C256 (pins O0-O7 as the datasheet names them, and its real DIP-28 body).
- `[datasheet] max_cost_usd` gives back the worst case it held for a request the API answered with an error, or a batch request that errored, expired or was cancelled: none of them is billed. In the #42 Sonnet 5.5 run those holds stayed on the books and the cap refused 34 parts at $6.21 of real spend. A timeout keeps its hold, since the API may still have run it.
- `ecadlib eval run` no longer charges a live run with the estimate of a part that got no answer (a download the API's fetcher gave up on, or a rejected read): it cost nothing, and the report said so with a made-up price (the first Opus 5.5 run showed $32.41 against $16.00 really spent). A datasheet the API's fetcher timed out on or could not connect to counts as no PDF, like one it could not download.
- The live accuracy harness (#42): `ecadlib eval run` records each part's datasheet (URL, SHA-256, pages sent) and the reader's prompt version, gives every failed part a failure type (no PDF, blank dimension, cross-check hold, wrong unit, wrong variant, mirrored, misread table, thermal pad, misread dimension, maker land, symbol) and reports the pad match over the footprints built. `ecadlib eval pin REPORT` pins the PDFs a run read (`<set>.pins.json`; `eval run --pins`), so a later run flags a datasheet the maker changed. `ecadlib eval publish REPORT` writes the results page: one headline (model, parts, pass rate, pad match, cost per part, failures by type), then every miss. The **Accuracy benchmark (live)** GitHub workflow runs it on demand with a cost cap (no schedule; needs the `ANTHROPIC_API_KEY` secret).
- docs/benchmark.md: the live accuracy benchmark on 110 real parts (#42), with the method, results per family, every miss and its cause, the cost and the commands to run it again; the website shows the headline numbers.
- `ecadlib eval run` tells a footprint that uses the datasheet's recommended land pattern (the maker's example board layout) apart from a misread: when it misses KiCad's pads only because KiCad works its land out from the package dimensions, the report says so and gives the pass rate counting those as right (`summary.maker_land`, per case `maker_land` and `kicad_differs_maker_land`). Checked by hand on CD4066BM, UCC256301 and BCR430UW6.
- A test set can carry an errata file (`<set>.errata.json`) of cases where KiCad's reference disagrees with the datasheet, checked by hand: the field is scored right when ours is what the datasheet says, and the report lists it. kicad-v1 has one: AH1806-W, whose SC59 pins 2 and 3 KiCad swaps.
- The standard source knows DO-201AD (axial, 15.24 mm bend), MicroMELF and SC-82AB, from KiCad's hand-drawn footprints (618 packages, each benched against KiCad). Three #42 benchmark parts (1N5400, BAV301, NCP662) now build without a datasheet.
- `ecadlib eval run --cached-only` re-scores a live run's out folder with nothing sent: its cached answers, and the answers of its collected batches downloaded again (free), are read by the current code; a part that would need another read is reported, not sent.
- `ecadlib eval run --batch` sends the datasheet reads as one Message Batch (half price); the report prices those parts at the batch rate, and recordings keep it so a replay gives the same cost.
- `ecadlib status` shows how long the last BOM run took, step by step: triage, build, release check, review (from the release check to the last sign-off, `--allow` or resolve choice) and the Altium 365 push, with ecadlib's own time and the total (#44). Each plan folder keeps a `timing.jsonl`; `status --json` has `last_run` and a `timing` per plan.
- `ecadlib status` shows the review rate: of the parts built, how many passed first time, are held (with the top reasons), were approved, rejected or changed by a person (#45). `status --json` has `review`, overall and per plan.
- docs/START_HERE.md asks people trying ecadlib to send those two lines.
- `ecadlib eval run` reports the parts that never reached the model (no datasheet PDF could be fetched) apart, with the pass rate without them (`summary.no_datasheet`, `summary.with_datasheet`).
- A logo: the Sprout Trace mark (a copper trace growing from a via into two leaves) on the website, its favicon, the web UI, the KiCad toolbar button and the Windows icon, with copper as the one accent colour. docs/brand.md has the rules; `site/brand/` has the files.

- The Altium dialog, the KiCad window and the web UI show the model and the cost of every AI step before it starts, and wait for a click: Fill the library and Add part run every free source, then price the datasheet reads a part still needs ("3 parts need the datasheet read by AI (claude-opus-5-5): about $0.42, at most $1.10"). Above `[datasheet] ask_above_usd` (new, default $1.00) or `max_cost_usd` they ask a second time. The reads are held to the amount approved, and the real cost (from the API's usage) is shown next to the estimate afterwards (#49). The house style guide is priced the same way. `Workspace.ai_quote` / `ai_read`, `/api/ai/quote`, `/api/ai/read`, `/api/style/guide`; `ecadlib/ai_cost.py`.
- `ecadlib doctor` warns when a paid AI key comes only from an environment variable, which other programs can read and bill.
- docs/api-keys.md: where your key lives, who can read it, and how the cost is shown.
- `ecadlib mcp --http`: the MCP server over Streamable HTTP for agents that cannot start a local program, such as Grok through the xAI API. A bearer token is required (`--token` / `ECADLIB_MCP_TOKEN`, else one is printed), web page origins are refused, and file arguments must stay inside the workspace and `--lib` folders.
- `ecadlib mcp --tools core|read-only|<names>` (or `ECADLIB_MCP_TOOLS`) offers fewer tools, for small models and remote agents.
- MCP tools `upload_bom`, `ai_quote`, `ai_read`, `house_style_guide` and `job_status`; every tool has a title and read-only / destructive / internet hints; the server sends usage instructions on connect.
- docs/mcp.md: setup for Claude Code, Claude Desktop, Codex and Grok.
- docs/START_HERE.md walks an Altium user from the installer to a project BOM released into Altium 365, all from the ecadlib menu: the Nexar token and workspace, Check this project BOM, Fill the library with the AI cost shown first, the review queue for held parts, and the Components panel (#51).

### Removed

- To keep one maintainer on the BOM-to-Altium 365 flow, about 7,000 lines are gone from `main` (the last code with all of them is the `archive/before-trim` branch; `pip install "git+https://github.com/oliBrowne/PCBLIVINGLIBRARY@archive/before-trim"`): the JLCPCB assembly check and BOM / CPL export (`ecadlib assembly`, #104 is now out of scope), the SPICE / IBIS model finder (`ecadlib sim-models`), the price, stock and alternates report (`ecadlib sourcing` and upkeep's `sourcing` check; Nexar, DigiKey and Mouser still identify parts), the library hub (`ecadlib hub`), and the team server with sign-in, roles, Docker and HTTPS (`ecadlib team`, `ui --team`, the compose files). The library agent (`ecadlib agent`, `agent-watch`, `queue`) and two-way Altium 365 sync (`ecadlib a365` pull / status / reconcile; `ecadlib altium365 push` stays) are parked on the `parked/agent-and-a365-pull` branch. The KiCad plugin manager package is frozen: it still builds but gets no new features. The removed commands say where the code went; an `ecadlib.toml` with `[sim]`, `[hub]`, `[assembly]`, the old `[agent]` keys or the upkeep price keys still loads and those keys are ignored, as is `notify` `batch_ready` / `part_held`.
- The Fusion Electronics / EAGLE (`ecadlib eagle-export`, `.lbr`) and EasyEDA Pro (`ecadlib easyeda-export`, `.elibz`) exports, with their web UI buttons, `POST /api/export/tool`, the Workspace and MCP `tool_export`, the Fusion and EasyEDA columns of the library hub, the `fusion/` and `easyeda/` folders of `ecadlib testpack` and the `[release] eagle` / `easyeda` checks (#50). Why: no user asked for them, neither was ever opened in the real tool, and about 3,000 lines of writers and read-back took one maintainer's time away from the BOM-to-Altium 365 flow. The two commands now print that the last version with them is 0.3.1 (`pip install "ecadlib==0.3.1"`); an `ecadlib.toml` that still sets `[release] eagle` or `easyeda` loads, and the keys are ignored. Importing parts *from* EasyEDA / JLCPCB is unchanged.

### Changed

- The cross-check holds fewer parts that would build right, and nothing that would build wrong. A read of a standard table package whose only difference from the table is its length and width the other way round (AT24CS01-MAHM's UDFN-8 read 2 x 3 against the 3 x 2 table, AL8860MP's MSOP-8 exposed pad 1.8 x 1.5 against 1.5 x 1.8), with pin count, pitch and exposed pad agreeing and no second read disagreeing, is built from the table's land and reviewed instead of held; a part with no table entry is never turned to fit (LTC2942-1 stays held). Two reads that differ only in the exposed pad's own pin, one numbering it past the leads and the other leaving it out (MAX22201), or one naming it by its net and the other calling it the pad (OPA569DWP "V-" and "PowerPAD", PCA9557BS "VSS" and "exposed center pad"), agree; two numbers past the leads, a read with no exposed pad, or a tab numbered inside the leads still disagree.
- Only parts that pass the release check are published. `altium365 push`, `dblib-sync` / `altium-pkg`, `kicad-export`, `kicad-dblib`, `export-parts` and exporter plugins run the check again on each part's files before they write them out; a plan's `ready` is no longer taken on trust (`altium365 plan --models`, the web UI's triage plan and a hand-edited plan said `ready` for parts nothing had checked, and a file changed after its check went out as it was). A part that fails is skipped as held with its reasons (exporter plugins get it marked `held`), unless a person released it anyway (`--allow`). `export-parts` takes `--rules` like the others. Parameter updates of a part already in the workspace send no files and are not re-checked. `kicad-export` keeps the symbol and footprint it exported before for a released part it now holds, and `kicad-dblib --export` keeps its database row (they used to take it out and say the part had left the plan); a hand edit to the library since is copied aside as before, not kept.
- Parts from a source that needs a second look are held until a person releases them: an EasyEDA conversion, a symbol pinout from a family table (SOT-23 and other pinouts differ by maker), a KiCad symbol matched by its MPN minus an ordering suffix, and a KiCad footprint picked by a near name. These were review notes only, so such parts went to Altium 365 with no sign-off. Picking another symbol or footprint for that half (`ecadlib resolve`, the review queue's Pick) drops the hold once change control applies the pick; approving the part does not: release it anyway once it is checked. The offline demo now holds 3 of its 7 parts (AMS1117-3.3 and AO3401A for their family pinouts).
- EasyEDA / LCSC and the JLCPCB search (undocumented endpoints) stay on by default and are always asked after the official APIs (they were briefly opt-in; parts such as YXC crystals are only on LCSC). `ecadlib init` asks whether to use them; `[providers] unofficial = false` turns them off.
- `[datasheet] max_cost_usd` defaults to $10 per run (0 = no cap), so a scripted run on a big BOM has a ceiling. `--yes` no longer lifts the cap; `--max-cost-usd N` on `ecadlib datasheet` and `ecadlib eval run` changes it for one run. The dialogs still ask twice above `ask_above_usd` (or a cap you set).
- `ecadlib eval run` without an API key reports the parts that needed the AI read as "not run: no API key", not as wrong, and prices them as an estimate.
- When a setting fails to load and ecadlib falls back to a default (a model setting, a house-style parameter name, a model's guide rails), it prints a warning and review.md / review.html lead with it, instead of carrying on silently.
- The Altium DelphiScript units (`ecadlib_menu.pas`, `ecadlib_dialog.pas`, `ecadlib_build.pas`) are real files in `ecadlib/altium_scripts/`, no longer Python strings; what ecadlib writes into Altium is byte-for-byte the same. docs/altium-release-checklist.md is the manual AD26 pass for every release.
- API keys are read from ecadlib's own key store when they are needed and are never copied into the environment (they used to be copied into each ecadlib process's environment, which every program it started inherited). A stored key now comes before an environment variable of the same name; the variable is used only when nothing is stored. The Altium menu README no longer suggests `setx`. The eval gate and golden builds never read the key store.
- pypdf is a core dependency (it was the `[pdf]` extra): without it a large datasheet (the 1976-page SAM E70 family sheet) could not be cut to the pages that matter and every read of it failed.
- MCP: a missing or wrong argument is now a tool error the model can read (it was a protocol error), naming the arguments the tool takes; `null` optional arguments, numbers and booleans sent as text and objects sent as JSON strings are accepted. `librarian_run`'s `refresh` takes a list of part names and `refresh_all` redoes everything (`refresh: true` still works). Answers are compact JSON without `\u` escapes and are cut at `--max-chars` (default 80,000) with a hint.
- Datasheet downloads are more reliable. A PDF download that times out, loses its connection (reset included), or gets 429 or a 5xx is tried twice more with backoff, honouring Retry-After up to 30 s; a TLS or proxy refusal is not retried, and later links on a host that failed every try get one try each in that run. After every BOM, part-search and source link, the maker's own URL pattern is tried for Texas Instruments (`ti.com/lit/ds/symlink/<part>.pdf`) and Analog Devices / Linear (`analog.com/.../data-sheets/<part>.pdf`), full part number first, then the base part (LT8610EMSE#PBF -> lt8610, TPS26630PWPR -> tps26630). When a maker's site refuses the download (403 with a web page, a reset connection, a timeout on every try) and the API cannot fetch it either, the held part says so and how to get round it: download the PDF in a browser and read it with `ecadlib datasheet FILE.pdf --part MPN`. The User-Agent is unchanged; PDF requests ask for `Accept: application/pdf,*/*;q=0.8`.

### Fixed

- `release-check --allow` on a part already allowed for the same failures keeps the date it was first allowed, so re-running a librarian or `ecadlib testpack` on a new day no longer rewrites `plan.json`.
- A through-hole part's EasyEDA 3D model sits at its real depth: EasyEDA's z is where the model's bottom goes, so a 2.54 mm header (z = -3 mm) no longer sinks 3 mm into the board, and its height reads 8.5 mm, not 5.5.
- Typing a bare LCSC number (e.g. `C9002`) in Altium's Add part uses EasyEDA's part again; it was refused as "BOM says C9002" and held with no symbol or footprint.
- `ecadlib.cli.main` called in-process (tests, an app that embeds ecadlib) puts `-q` / `-v` / `--json` and `sys.argv` back when it returns, so the caller's own output is not left unstyled. Three tests that failed only now and then under `pytest -n 4` are fixed: the terminal-style test (it inherited `--json` from another test), the browser UI test (fixed scroll pauses became waits) and the fresh-install doctor test (it no longer fails where the optional browser extras are not installed).

- `ecadlib eval run --cached-only`: an answer saved from another step of a part's route is reported with the pages that read was sent. Before, its sidecar showed the pages this run's picker would send now, and today's zoom pages. TLC5951DAP's re-score named a land page (51) that the scored read never saw.
- Makers' AES-encrypted datasheets with no open password (Panasonic's AQY282GS) are read: ecadlib now depends on `pypdf[crypto]`, since pypdf needs the cryptography package for AES. Without it the PDF's text came back empty, so no pages were picked for the part.
- Datasheet reads of tab packages (DS2-24): `pin_count` counts each pad number once, as `package_schema.json` says. A tab that is a lead's pin again (SOT-223-3_TabPin2) adds nothing and needs `pin_positions`; a tab with its own number counts (TO-252-2: 3). SOT-223-3_TabPin2, TO-252-2, TO-252-3_TabPin4, TO-263-2 and single-row parts like TO-263-5_TabPin3 can now pass the checks; before, each was held whatever `pin_count` it gave. A blank `pin_count` is no longer filled from a SOT/TO outline number (SOT-223 -> 223). The bundled SOT-223-3_TabPin2 spec says 3; a spec file that says 4 still builds.
- `ecadlib kicad-pcm` (DS2-42): a changed library built again the same day got the same date version and zip name, so it overwrote the published zip and KiCad never offered the update. It now takes the version after the package's previous one (patch + 1) whenever that is today's date or later. The previous version comes from the package's own zips, packages.json and kicad_pcm.json, so several libraries in one folder keep their own versions, and `repository.json`'s `update_timestamp` only moves forward. A `--pkg-version` that is not newer than the previous build's for a changed library is refused.
- A BOM value with a comma before exactly three digits (`4,700pF`: 4.7 pF with a decimal comma, 4.7 nF with a thousands comma) was read as 4.7 pF and matched a 4.7 pF part (DS2-43). Such a value now picks, renames and merges no part by its value, and the librarian holds the part for a person to check (write the value without the comma, or release it anyway). Change control uses the same rule.
- Web UI: an Altium 365 push whose workspace field was not text (true, a number, a list) crashed in the push with "Something went wrong (AttributeError ...)"; it is now refused in one line ("workspace must be a non-empty string"). The web endpoint fuzzer found it.
- The Altium rebuild (`altium-native`, ecadlib_build.pas) dropped a through-hole pad's drill offset, so the copper sat centred on the hole, and `altium-native compare` never checked the offset (DS2-34). A library Altium already rebuilt with the old script and recorded as built is not checked again on its own: if your parts have offset pads, run `ecadlib altium-native compare` on the library folder, then `ecadlib altium-native write --rebuild-all` for the libraries it lists.
- Add part from MPN (Altium and KiCad menus): a part number pasted twice (Ctrl+V pasted on both the key and its character) is cut back to one and the box's paste now replaces its text; a miss on text that reads as a description ("SOSET 16M 20PF 10PPM") says so; an LCSC number or lcsc.com link is looked up by that number; and a part not found while `[providers] unofficial = false` says LCSC was not asked and which file and setting turn it on, instead of "no part source knows this part number".
- Fixes from testing PRs #81-#103 by running them (tests in `tests/test_review_1018_merges.py`):
  - A failed Altium build installs the library you had again (it was uninstalled to build); the dialog says "Not found" for a bad part number, and a wrong LCSC number is no longer reported as a bad MPN.
  - `dblib-sync`: a library file open in Altium is reported by name and skipped, instead of stopping halfway with "[Errno 13] Permission denied".
  - ICs "with integrated MOSFETs" stay in the ICs table, not Transistors.
  - Footprint hashes recorded before #97 are computed again (librarian_state v3, `ecadlib migrate`), so a re-run shares a footprint the library already has instead of writing a second copy.
  - Altium 365 push: a part is matched by its exact name or a revision of it, never a colleague's part whose name only starts the same (LM358 vs LM358-N).
  - `ecadlib status`: a push that failed is not shown as released, an interrupted run does not hide the last finished one, and the total time is never negative.
  - A NOTICE.txt you wrote yourself is never overwritten.
  - MCP: `save_rules` cannot change where model requests (and the stored API key) go; the first calls to an HTTP server share one job list, so the one-writer-per-BOM lock holds; a "still running" job stays readable for the caller it was named to; `altium_menu` takes a Windows `win_dir` under `--confine`.
  - Benchmark scoring: an erratum no longer hides wrong pins it does not list; a "maker's land" narrower than the leads read from the same drawing is not counted as the maker's; pad-table bodies turn by the direction the pin rows run (SOT-223, DIP-6, DIP-8).
  - `fp-edit` reads a part's latest spec, and a datasheet read whose `other_json` comes back as an object is accepted.
- Fixes from the second debug sweep of the librarian side (tests in `tests/test_debugsweep_librarian.py`):
  - `ecadlib rebuild --check --keep DIR` no longer deletes anything of yours. `--keep` on the library's own folder deleted the library before copying it, and a project folder named like the library (the folder holding its BOM and cache, or another project's library) was replaced by the copy. It now refuses (exit 2) a copy that would be, hold or sit inside the library or anything the lock reads (BOM, HTTP cache, `--lib` folders and files, rules file), and replaces an existing `DIR/<library name>` only when an earlier `--check --keep` made it (`.ecadlib-rebuild-copy`). `python -m ecadlib.rebuild` prints the refusal in one line too.
  - `ecadlib upkeep`'s a365 check: parts pushed to Altium 365 under the house parameter names (`[parameters.names]`) no longer show as drifted.
  - `library.lock.json` stores each part's `--lib` input files (`local[].file`) relative to the library folder, like the BOM, cache and libraries, so `rebuild --check` works on a clone or a moved project and checks the clone's own files. A lock written with absolute paths still reads; the next librarian run rewrites it.
  - `ecadlib part diff` takes a library file on a drive letter (`C:\lib\X.SchLib`, `C:/lib/X.SchLib:NAME`); the path was cut at the first colon.

- A gull-wing exposed pad read long side first (TLC5951DAP's PowerPAD, 5.7 x 3.04 mm) is turned to run with the body; across the rows it pushed every pad's heel out past the body.
- A DIP or other pad table with its rows down the page now gets a body (and courtyard) that runs with the rows: 27C256's courtyard was 37 mm wide.
- Two parts whose datasheet packages share a name but not their numbers (ISL8117FVEZ and TPS26600PWP, both HTSSOP-16) keep their own spec file; `ecadlib fp-edit` reads each part's own.
- `ecadlib eval` pin names: "N.C." is KiCad's "NC".
- `eval run --cached-only` scores a part from its best saved answer for the same datasheet when the route now asks for a step the live run never sent (it went another way past an answer the old parser rejected).
- A BGA body read the other way round from its ball grid (CY14U256LA-BA: 8 x 6 balls, body 10 x 6 mm) is turned so its long side runs with the grid's long side, with a note.
- Benchmark scoring: a pin name spelled out ("Enable", "Ground") counts as KiCad's "EN" / "GND"; the eval BOM names through-hole diodes D, as a real BOM does, so DO-41 / DO-201AD parts resolve from the standard table.
- Datasheet answers whose `other_json` objects left out optional fields (a land without `pad_center_y`, a tab given as bare numbers, a number as text) were rejected as "not valid under any of the given schemas"; they are now read (missing optional fields become null, a bare number for a range is its nominal). The #42 benchmark lost 23 paid answers to this.
- A batch answer the parser rejected is downloaded again from its collected batch (free, within the API's 29 days) and read by the current code, instead of being bought again on the next run.
- The pin-1 triangle of a tiny QFN (QFN-16 1.8x2.6 mm) moves out past the top-row pads instead of sitting 0.07 mm from pad 16 (KLC F5.1).
- `[datasheet] max_cost_usd` counts each answer at what it really cost once it comes back, not at its worst-case estimate. A multi-round run (more pages, a stronger model) was refused its second round long before real spend reached the cap: the #42 benchmark's first round was held at $24.61 and cost $3.42.
- Converted footprints were all labelled "(CC-BY-SA 4.0)" in their description, including EasyEDA parts, your own `--lib` files and footprints ecadlib generated; only parts from the KiCad libraries are labelled now (#54).
- A part whose symbol or footprint comes from the KiCad libraries now gets a `Library Credit` parameter on the Altium side, as EasyEDA parts already did, and the librarian writes a `NOTICE.txt` in its output folder naming the third-party terms of the parts in it (#54).
- MCP `librarian_run` ran the paid datasheet reader without a price or a yes. It now prices those parts (`ai`) like the other front ends, and `ai_read` needs the approved amount. `learn_house_style` with `ai` returns a quote too.
- MCP calls that take longer than `--wait` (default 45 s) answer with a job id for `job_status` instead of running into the client's timeout (Codex waits 60 s).
- MCP: a child process (kicad-cli, pdftoppm, git) can no longer write into the protocol stream on stdout.
- The Altium menu and the web UI no longer tell you to put NEXAR_TOKEN in an environment variable and restart: the token is read from ecadlib's key store (setup page, Optional keys).
- Datasheet page picking: a family sheet's "LQFP144, 144-lead LQFP" no longer counts as this part's LQFP-100 (a bare family word matched every LQFP), and the drawing and land-pattern slots never go to a page about another package. The SAM E70 sheet (1976 pages) now sends the LQFP100 drawing instead of the LQFP144 and QFN pages.
- Standard parts: DO-41 (DO-204AL, SOD81) on a diode resolves to KiCad's D_DO-41_SOD81_P10.16mm_Horizontal.
- Datasheet checks: 1.25 mm (JST GH) is a standard pitch.
- Datasheet reader: an answer whose `other_json` the model fenced or wrapped in a sentence is read instead of rejected.
- Datasheet download: a plain http:// link that fails here is tried again over https before it is sent to the API.
- BGA / WCSP footprints: a ball grid that fits the body only turned a quarter turn (the datasheet's length x width on the other axis than its rows x columns, TPS628436YKA) turns the body and says so in the report, instead of refusing the read.
- A datasheet read that leaves a needed dimension blank without listing it as unresolved says which one.
- Datasheet download: a link that gives a product HTML page (ENS210) is followed once to the datasheet PDF the page links to; the provenance keeps the page as `page_url`.
- Datasheet reader: a plain http:// datasheet link sent to the API for it to fetch is sent as https:// (the API answered "Only HTTPS URLs are supported"; 7 parts of the live benchmark).
- Cross-check: two reads that name a pin with different wording agree: "K" and "cathode (K)", "A" and "anode", "VO" and "VO (output)", "V_{SS}" and "VSS", or "GND" and "PowerPAD" for the exposed pad. 18 benchmark parts were held on wording like this.
- Datasheet reader: the live API refused every read ("Schemas contains too many parameters with union types (184 ...). limit: 16"). The request now asks for the dimensions as a list of named records (min / nom / max as printed text, "" where blank) and the optional family fields as one JSON text, with no nullable fields; the answer is turned back into the same extraction as before, so checks, the result cache and recorded answers are unchanged. The cross-check's second read had the same problem (26 union fields) and is fixed the same way.
- Datasheet reader: the optional family fields reached the model without their descriptions, so a land pattern's `pad_center` came back as the datasheet's C (row to row) and SOT-23-6 pads sat 2.4 mm out instead of 1.2 (BCR430UW6, AH1806-W). The descriptions are back, `pad_center` says C / 2, and a pad_center past the leads is flagged.
- `ecadlib eval`: KiCad's pin-name markup (`V_{SS}`) matches the datasheet's plain `VSS`.
- Datasheet reader: an answer with no `unresolved` list crashed ("'NoneType' object is not iterable"), and a read that left a needed dimension blank crashed the footprint build (`KeyError: 'terminal_length'`, "'>' not supported between NoneType"). The part is now left for review with "no footprint: the datasheet read left terminal_length unresolved". A bug in a source names its file and line in the part's log.
- Datasheet reader: a maker's link that refuses this machine (HTTP 401, 403 or 429: Nexperia, Renesas, Altera on the live benchmark) is sent as a URL for the API to fetch, as a blocked host already was; only a 404-style error, an HTML page or an oversized file rules a link out.

- Altium 365 push: symbols and footprints are released under the `[folders] root` too (`<root>/Models/Symbols`, `<root>/Models/Footprints`), not always under `Components/Models`, so a test root keeps everything together.
- Altium 365: Nexar renamed `DesRevision.id` to `revisionId`; push, `a365 pull/status` and `upstream check-a365` asked for the old field and every lookup failed with HTTP 400. The test schema is updated to match.
- Altium 365 push: a nested component folder (`ecadlib-test-47/ICs`) is released under its parent folder's id; Nexar takes only one folder name there and refused the path ("AddALU_FoldersInvalid folder HRID"). Missing parent folders are created (`desCreateFolder` with the live `parentFolderId` / `folderId` fields).
- Altium 365 push: a symbol or footprint several parts share (Capacitor, C_0603) is released with the first part and linked by the others; releasing it again failed with "AddALU_ItemsDuplicate item HRID". A symbol or footprint item named like its component gets `-SYM` / `-FP` (Altium 365 refused "Duplicate ID").
- Altium 365: looking a component up by name matched other items too (Altium's sample part `CMP-017-000002-1` for `AMS1117-3.3`), so a push or lifecycle update could change a part that is not ours. Only an item of that name (or its revision) counts now.

### Fixed

- Altium menu: a failed Altium build keeps the previous library files, installs nothing and says so instead of "Ready". When Altium stops the build script part way (a script error writes no report), the menu puts the moved-aside library back.
- Altium menu: shared resistor / capacitor / inductor symbols carry no footprint, so each DbLib row's Footprint Ref picks it; passive parts get Passive pins; distributor categories (including LCSC's "LED Indication - Discrete") route parts to the Capacitors, Transistors, Diodes, Crystals and Connectors tables; *Open review queue* lists the menu's held parts; an MPN no source knows is "Not found", not held.
- A space in an MPN becomes `_` in the DbLib part name (`FC-135 32.768KA-AG0` → `FC-135_32.768KA-AG0`); the Manufacturer Part Number column keeps the space.

## [0.3.1] - 2026-10-17

### Added

- Altium builds the libraries itself (`ecadlib/altium_native.py`, docs/altium-native.md): every `.PcbLib` / `.SchLib` ecadlib writes gets a `.ecadbuild` recipe, and a DelphiScript (`ecadlib_build.pas`) rebuilds them inside Altium with its own object API; `ecadlib altium-native write|compare` and a *Rebuild with Altium* step in `altium-pkg` (`--no-native-build` to skip). `compare` reads Altium's result back pad by pad and pin by pin.
- The ecadlib menu in Altium lets Altium build the library files itself before it reinstalls the library: each job copies the parts' build recipes into the library folder and writes `ecadlib_build.txt`, and the menu calls `BuildLibraries` (`ecadlib_build.pas`, now part of the menu's script project). The dialog says when a library failed to build. `native_build=0` in `ecadlib_menu.ini` turns it off.
- Altium footprints carry the designator on the assembly drawing too: KiCad's `${REFERENCE}` on F.Fab becomes a `.Designator` on Mechanical 13 (the `[layers] assembly` layer), and footprints without one get it centred on the body. `ecadlib parity` and the footprint check compare it between KiCad and Altium (#37).
- Edits made in Altium are kept: each library ecadlib copies into a library folder gets a `.ecadstate` (the hash of ecadlib's file and of the file Altium built from it). A library someone changed in Altium afterwards is no longer rebuilt by the native build or replaced by `dblib-sync` / `altium-pkg`; they report it instead (`dblib-sync --overwrite-edits`, `altium-native write --rebuild-all` replace it). Libraries Altium already built and ecadlib has not changed are not rebuilt on every run.
- `ecadlib fp-edit PLAN --part P show|rename OLD=NEW|same-net A,B|undo`: fix a held part's datasheet pad table by hand, e.g. a connector whose pads are named 1+ / 1- or T / R / S (a footprint still needs a pad 1 or A1, so a person picks it). The edit is kept in `footprint_edits.json` next to the plan, applied whenever the librarian builds the part, and noted on the part with who made it. A part held because its datasheet pad table failed the check now says which check failed and what to do (no pad 1: rename a pad with `fp-edit`; pads of two nets overlap: `same-net` if they are one net, else pick a footprint), instead of "there is no footprint yet".
- `ecadlib sources-check` and a weekly `sources-canary` workflow: checks the unofficial EasyEDA / JLCPCB endpoints against known parts.

### Changed

- Pads on one net may overlap in a datasheet pad table: pads whose pins share a name in the pin table (VIN on pins 1, 2 and the paddle) are put in `same_net` automatically (NC / DNC pins never are). An exposed pad listed twice at the same place with another size (for its thermal vias) is one pad, not a misread; an exact copy is still an error. The accuracy gate's baseline moves to 328/331 (qfn-DAC60504).
- Official part APIs first: the default provider order is Nexar, DigiKey, Mouser, then the unofficial JLCPCB search and EasyEDA. Nexar / DigiKey / Mouser answers now give the LCSC number and datasheet link. `[providers] unofficial = false` turns the unofficial endpoints off completely.

- Altium (Altium 365 first) and KiCad are the supported targets. The Fusion Electronics / EAGLE and EasyEDA Pro exports are marked experimental in the README and `ecadlib -h`: they keep working but get no new features and may be removed later.

### Fixed

- BOM intake: `C1~C4` designator ranges are counted; European decimal quantities are not multiplied by ten; one cp1252 byte no longer garbles a UTF-8 CSV; `DNP` / `DNF` in the Value or MPN cell marks the line; a quantity-only footer row is not a part; an MPN that Excel turned into scientific notation is flagged.
- DbLib table: parts go to the right table (LCSC long descriptions, `easyeda:C7593` is an LCSC number, an IC package outranks the description words, menu parts follow their source).
- Altium: variants per channel and part, variant alternates by Design Item ID, the encoding of a DbLib Altium saved is kept, prune removes the STEP files ecadlib wrote, sheet name case, menu jobs and pin numbers; the native build keeps recipe footprint names as stored and keeps a library when a STEP file is missing.
- KiCad export: re-export touches nothing unchanged and never loses hand edits; Altium keep-outs and non-copper regions are not written as copper; Bottom Paste / Bottom Solder and fill rotation are kept; KiCad name clashes are reported; a database row never points at another part's symbol.
- 3D models: the STEP model is turned to the footprint's pads, and more EasyEDA / LCSC package names get the right body.
- House style: `style learn` needs coverage before a setting is high and does not write low settings; `power_side = "left"` puts a lone ground at the bottom.
- Standard parts refuse land variants, exposed-pad SOTs and contradicting size codes.
- The approval gate works under house parameter names, and placeholder MPNs are handled.
- Models: the feedback turn is capped, API keys are redacted, unit repair is strict, configured key names are used.
- Altium: DbLib table names Altium's database driver can open, install scripts written in cp1252, and a warning for Unicode pin names.
- Team server: no self-approval through the plan approval route, and an odd `sign_as` is a plain 400.
- Security: no API key in network error messages, framing refused in local mode, a deeply nested JSON body is a plain 400.

## [0.3.0] - 2026-10-17

### Added

- KiCad: the ecadlib window in the PCB editor (`ecadlib/assets/kicad_action_plugin.py`, `ecadlib/kicad_menu.py`): an ecadlib button in the top toolbar and Tools > External Plugins entries open a dark window like the Altium dialog with Add part from MPN (live lookup, then the footprint placed), Check project BOM (counts per kind, Later / Fill the library now, the report on request) and Open review queue; it does not block KiCad. `ecadlib kicad-menu run-job` does the work with the Altium menu's actions and a KiCad library as the target; `ecadlib kicad-menu check-bom "%I"` hooks into the schematic editor's Generate BOM. The plugin package (`kicad-pcm --plugin`, setup page's Add to KiCad) gains the toolbar icon. Fixed: the plugin ran ecadlib in the project folder, where `python -m ecadlib` imported the project's `ecadlib/` library folder. Tried in KiCad 7.0.11.
- Altium menu: the ecadlib dialog (`ecadlib/altium_forms.py`, `ecadlib_dialog.pas` + `.dfm`): Check project BOM, Add part from MPN and Fill the library run in one dark dialog like Altium's own, with the live lookup, a progress line, a count with one row per kind and Later / Fill the library now, then reinstall the library; no browser unless a part needs a person (review queue) or you ask for the full report. `run-job` writes `progress.ini` and the result's `big` / `row1..` lines and has an `open` action for reports in the workspace. `dialogs=0` keeps the plain message boxes. Run in Altium Designer 26.10 on a real PC.
- Symbol house rule for every IC (`symbol_layout`, `[symbols] power_side`): inputs left, outputs right, power on top, ground on the bottom (`"top"`, the default), or the top and bottom edges empty with power at the top of the left side and ground at its bottom (`"left"`). Applies from 1 pin (`layout_pins` default was 40), to EasyEDA IC symbols, and to KiCad library symbols whose pin text would overlap in Altium. New groups `other_in` / `other_out` from names (IN+, TRIG, THRES, FB / OUT, Q, DISCH, PGOOD, SW) and pin types, `other` for pins with no direction (moved between sides to keep the body square); `power_out` (VOUT, VCAP) now goes right. `symbol_layout.text_problems` finds pin names or numbers that overlap or run out of the body; `check` and `ecadlib symbol` report them. Found on the NE555DR from EasyEDA in Altium, whose VCC / RST / GND names ran into the side pin names.
- `fp_tidy.py`: converted EasyEDA footprints are tidied to the rule book: the reference on silk above the part and `${REFERENCE}` on fab, rounded-rectangle SMD pads (copper size and place unchanged), silk under the body removed, a pin-1 dot beside pad 1 when silk shows none, the fab pin-1 corner chamfered, the value moved below the part, silk specks and doubled segments removed, silk widths set to 0.12 mm and an outline that crowds a pad row pulled in to 0.2 mm clearance. Each change is noted on the part. The EasyEDA converter now keeps silk arcs (pin-1 notches) and draws the body region (layer 99) as the fab outline.
- Symbols: a dual or quad part's pins go one channel at a time (1IN-, 1IN+, 2IN-, 2IN+).
- Librarian: a converted footprint is named after its .kicad_mod file (EasyEDA's package name made the rule book report "footprint name is not its file name"), and an LCSC number ecadlib found itself fills Supplier 1 / Supplier Part Number 1 and the LCSC link, as one from the BOM does.
- `ecadlib eagle-export` (`eagle_export.py`) and `ecadlib easyeda-export` (`easyeda_pro_export.py`): the library as an Autodesk Fusion Electronics / EAGLE `.lbr` and an EasyEDA Pro `.elibz` (symbols, footprints, devices with their fields; STEP models beside them), built from `kicad-export`. Every footprint is read back and compared pad by pad with its KiCad original, mask and paste also as layer areas, symbols pin by pin, and through KiCad's own importers where pcbnew is found. Release-check rules `[release] eagle` / `easyeda` (`hold` / `warn` / `off`, default `warn`), web UI buttons, `POST /api/export/tool`, Workspace and MCP `tool_export`. Surveyed on 1,927 KiCad library footprints; `tests/test_tool_exports.py`. Each export writes `INSTALL.md` (import steps, STEP model per footprint, differences) and one hand-off zip; the web UI and MCP return it; Fusion parts carry Fusion's standard attributes (PACKAGE, CATEGORY_L1/L2, VENDOR/VPN) and passives a user value; `ecadlib testpack` exports both with a checklist section for each tool. Pin name / number visibility is carried and compared (resistor and capacitor pins were read as hidden).
- Your library across tools (`ecadlib/hub.py`): a **Your library** page in the web UI (shortcut `l`), `ecadlib hub`, Workspace `hub` / `hub_part` / `hub_fix` / `hub_build_bom`, `GET /api/hub`, `GET /api/hub/part`, `POST /api/hub/fix` (librarian), MCP `library_hub` / `library_hub_part`. Every part once, from your libraries (`--lib` and `[hub] libraries`: .SchLib, .PcbLib, .DbLib, .kicad_sym, .pretty, .kicad_dbl, Altium 365 lists) and ecadlib's plans, with a cell per tool (Altium, Altium 365, KiCad, Fusion, EasyEDA): missing, same, different or behind, compared on pads, pins and value. Last changed and by whom per part and per copy (git commit, Altium 365 revision, file date plus the web-app action), history of added / changed / removed copies in `<workspace>/hub/history.jsonl`, a part page with footprint pictures, pinout sketch, sources, release check, sign-off, where-used (`[hub] projects`), lifecycle and history, and fix buttons (make the KiCad version, Altium 365 dry run, build a library-only part with ecadlib). `hub.register_tool()` lets other tools' readers fill their columns. New `[hub]` rules section. The page opens on a tile per tool (parts, libraries, last change and by whom, what it lacks) that shows your library as it is in that tool, next to Compare all. Parts copy between Altium and KiCad (`POST /api/hub/copy`, librarian; `ecadlib hub --copy-to`; MCP `library_hub_copy`) into `<workspace>/hub/library`, and into a KiCad or Altium project from `[hub] projects` (its lib tables or .PrjPcb), with a Project filter using KiCad and Altium where-used.
- Web UI, more fluid and human-friendly: first-visit welcome with *Try it with a sample BOM* (`POST /api/demo`) and the setup check; drop a BOM anywhere; live per-part progress lines and a Stop button for long jobs (`POST /api/job/cancel`); parts as cards with a footprint picture and chips (status, cross-check, KiCad / Altium, cost and model); a side panel per part with the held reason and next step in plain words (`ecadlib/messages.py`), both values of a disagreement and the datasheet page; Undo for approve / reject / release anyway; search, filters, keyboard shortcuts (`?`); skip link, labels, contrast checked in both themes, reduced motion. `ecadlib/partview.py`, Workspace `library_parts` / `demo_bom`, `GET /api/parts`, MCP `library_parts`.
- The terminal, human-friendly (`ecadlib/term.py`): one status vocabulary (✓ ready, ! held, ○ waiting for sign-off), colour and symbols only on a terminal (never with `NO_COLOR`, `--json` or in CI), tables that fit the width, a summary block with what was written and the next commands, a live progress line for `librarian`, "waiting on X (12 s)" for slow network sources and model calls, and `-q` / `-v` on every command; used by `demo`, `init`, `doctor`, `librarian`, `triage`, `release-check`, `status`, `kicad-export`, `dblib-sync`, `altium-pkg`, `parity`, `eval gate`, `migrate`, `rebuild`, `agent status`, `queue list`. New `ecadlib review`: held parts one at a time with the reason in plain words; pick a candidate, release anyway or open the datasheet (never asks with `--yes` or when piped). `--json` output is unchanged; `ecadlib agent status` prints a summary and takes `--json` for the old JSON.
- One voice for everything people read (`docs/ui-voice.md`, `ecadlib/messages.py`): every held reason (release check, footprint check, KiCad/Altium match, cross-check, datasheet reader, standard parts, sign-off, library agent) has a code, a plain sentence and a next step (`messages.held(code, **values)`, `messages.explain(raw_reason)`); plans and `--json` keep their machine strings. Reports rewritten outcome first, grouped by what to do: `review.md` plus a new `review.html` (web UI look, light/dark), `release_check.md`, datasheet `*.review.md`, parity, eval `report.md`, test pack `CHECKLIST.md`, agent PR body and notifications, `ecadlib doctor`, Altium menu and KiCad plugin dialogs, init questions, MCP errors. Workspace `librarian_run` rows gain `word`/`says`, `held_parts` gains `reasons`; kicad-export `skipped` entries gain `says`. Tests: `tests/test_messages.py` (a new reason without a sentence fails), `tests/test_ui_voice.py` (snapshots, no internal names or absolute paths).
- `ecadlib style` (`house_style.py`): teach ecadlib your house style. `learn --from DIR` learns description patterns, value formats, common parameters, active-low pin notation and example parts on top of what `init` infers, and writes `house_style.json`. `direct "TEXT"` adds written direction. `learn --ai` has any configured model (`[style]`, else `[ai]`) write a guide and turn the direction into validated `ecadlib.toml` settings (`--write-rules`). The librarian adapts new parts by code when a profile exists (`[style] apply = "auto"|"off"`). `check` / `apply [--ai]` work on a plan; a model's rewording is rejected when it adds a number, and identity fields are never shown. Help scales with the model's tier. `export-dataset` writes chat-format JSONL for fine-tuning your own model. UI card, Workspace methods, MCP tools `learn_house_style`, `house_style`, `check_house_style`, `apply_house_style`. Guide: `docs/house-style.md`.
- Footprint rule book (`docs/footprint-rulebook.md`, `ecadlib/footprint_rules.py`): what a footprint must contain and look like, drawn from KLC F1-F9, KiCad's official library, IPC-7351 naming, Altium's IPC wizard layer conventions and Bogatin's public guidance. New rules `name` (KLC and IPC-7351 names checked against pin count, EP / MP count, pitch, body, chip codes, BGA grid and pad), `meta`, `attr`, `origin`, `layers`, `padshape`, `tht`, `vias`, `text`, `model`, `margin`, `polarity`, `graphics`, `connect`, `pinmap` (reversed diode / LED / polarized capacitor) and `silktext` (silkscreen text 0.5-2.0 mm, not over pads, the designator not over the body; also on the `.Designator` the Altium export writes and on the PcbLib read back, after the first real Altium run showed `.Designator` over an EasyEDA part), plus `check_pcblib` for the Altium side. `ecadlib check` runs the whole book (`--summary` for a library, `--geometry-only` for the old checks); the release check holds ecadlib's own and converted parts for `name`, `layers`, `attr`, `tht`, `vias` and `silktext` errors and every part for `pinmap`. Calibrated on 4,976 official KiCad footprints (errors on 0.5 %, all read); 24 of them are golden test fixtures.

- `ecadlib eval gate` (`ecadlib/eval/gate.py`): CI accuracy gate (own job `accuracy-gate`): the 331-case eval set offline with standard parts and a committed synthetic replay pack (`eval/replay/kicad-v1.json.gz`), checked against `eval/baselines/kicad-v1.json` (327/331); fails when a family drops more than 1 % or a passing case breaks; about 20 s. `ecadlib eval golden` (`ecadlib/eval/golden.py`): normalised fingerprints of the KiCad and Altium files for the testpack, the demo and 96 package specs (`eval/golden/*.txt`, no uuids, GUIDs or dates), checked by `tests/test_evalgate.py`; `--update` regenerates them for one reviewed commit.
- Updates never break a library: every file ecadlib writes and reads back has a schema version and a migration registry (`ecadlib/migrate.py`); older files are migrated (on disk only after a backup in `.ecadlib_backup/`), files from a newer ecadlib are refused with one "made by ecadlib X.Y; upgrade ecadlib" line. `ecadlib migrate [--check] [--dry-run]`, a doctor line, Workspace `file_formats`, MCP `file_formats`. `librarian_state.json` is now v2 (footprint name + geometry hash). Proved with sample workspaces made by v0.2.0, v0.3.0 and two later commits (`tests/fixtures/upgrade/`). The librarian writes `library.lock.json` (per part: fetched inputs with hashes, datasheet PDF / model / prompt version, ecadlib version, rules hash, output hashes); `ecadlib rebuild --check` rebuilds offline and reports drift (Workspace `rebuild_check`, MCP `rebuild_check`).

- Datasheet cross-checks (`crosscheck.py`): every footprint read from a datasheet is checked against the standard package table or an independent second read of only the critical numbers (reversed pages, cached, costed in `cost.jsonl`). A disagreement holds the part with both values in the review. Rules `[datasheet] cross_check = "auto"|"always"|"off"` (default `auto`) and `cross_check_model`. `[ai] temperature = "auto"` sends temperature 0 and a seed only to models that accept it, so default Claude requests are unchanged. Eval `--repeat` / `consistency` metric. Workspace + MCP `cross_checks`. Offline tests only.
- `ecadlib altium-menu` (`altium_menu.py`): an "ecadlib" menu inside Altium Designer, a DelphiScript script project with Add part from MPN, Check this project BOM and Open review queue; each entry runs `ecadlib altium-menu run-job` hidden through a request.ini / result.ini exchange, reinstalls the DbLib (or points at Altium 365), and an optional `.DXPPrf` adds the menu. Workspace `altium_menu` and MCP tool of the same name. The .pas is checked offline against a cited API allow-list; never run inside Altium.
- `ecadlib parity` (`parity.py`): reads back the KiCad and the Altium library of every part and compares pads, drills, paste / mask, exposed pad, courtyard, 3D model, pins, pin-to-pad mapping, key fields and the `.kicad_dbl` vs DbLib rows, with explicit tolerances; the release check (librarian, agent) holds a mismatched part with a per-field diff (`[release] parity = "hold" | "warn" | "off"`); `parity survey` covers every generator and standard-table footprint; run by `testpack` and `demo`; Workspace `parity` and MCP tool.
- `ecadlib kicad-pcm` (`kicad_pcm.py`): the library as a KiCad Plugin and Content Manager package (zip for "Install from File...", optional `repository.json`/`packages.json` with `--base-url`), metadata checked against KiCad's PCM schema; symbols point at `PCM_<lib>`, 3D models at `${KICADn_3RD_PARTY}`; `--kicad 7` writes KiCad 7 files; `--plugin` packages a pcbnew action plugin "ecadlib: add part". `ecadlib altium-pkg` (`altium_pkg.py`): Altium hand-off folder with a `.LibPkg` (compile to IntLib), a DelphiScript install project and a relative DbLib. Workspace `tool_packages` and MCP tool of the same name. Installed and checked in real KiCad 7.0.11; not run in Altium.

- First run (`ecadlib/firstrun.py`, `ecadlib/clihelp.py`): `ecadlib demo` builds a small library from a bundled BOM offline with no keys (1 s here); `ecadlib init` asks for the tool, library folders, workspace and sources (`--yes` / `--tool` / `--lib` / `--workspace` / `--sources`), writes them to `[setup]`, then runs the doctor and prints the next commands; `[setup] libs / workspace` are the default `--lib` / `--workspace`. Every command and subcommand has a description and examples in `-h`; `librarian` and `kicad-export` take `--json`; the librarian prints progress and a `note:`/`fix:` line when a source was unreachable or the datasheet reader has no key; a missing `--lib` folder, an unwritable `-o`, a BOM without recognised columns or without rows give one line and a fix.
- Bring your own model (`ecadlib/llm/`, README section 33): `[ai]` provider `anthropic` (default, requests unchanged) or `openai-compatible` (OpenAI, OpenRouter, Gemini, Ollama, LM Studio, vLLM, llama.cpp presets; keys from env vars only), capability profiles (table + endpoint detection + `[ai.profiles]`), guide rails in layers (support for every model incl. one feedback retry with the checks' exact errors; capability and tier-scaled guidance: JSON repair, examples, split steps, hold on doubt), mixed ladders (`name:model`), `ecadlib ai show|rails`, doctor `ai model` line, `eval run --provider/--base-url/--assist`. Fixed: `ecadlib eval compare` crashed printing its text.

- `ecadlib testpack --out DIR`: a 6-part Altium + KiCad test pack (0603 R, SOT-23, SOIC-8, VQFN-16 with exposed pad, USB-C, THT header) built offline through the librarian and every exporter, with a `CHECKLIST.md` of what to open in Altium Designer, Altium 365 and KiCad and what each part must look like (its geometry claims are checked by `tests/test_testpack.py`).
- `tests/test_e2e.py`: the golden path through the real CLI in subprocesses from an empty folder (init, Altium project BOM, librarian on a KiCad schematic / Altium BOM / .xlsx with recorded KiCad, EasyEDA and Claude answers, release check, KiCad / Altium / Altium 365 exports), each output loaded by its tool (KiCad 7 kicad-cli + pcbnew DRC through the written library tables; pyaltiumlib and ecadlib's reader; a fake Nexar for the release), `ecadlib agent run` against a bare git remote with PR / queue / approve / push, `ecadlib mcp` over stdio, a second and third run (no file changes) and a killed librarian (recovers). The datasheet reader honours `ANTHROPIC_BASE_URL` (gateways, proxies, local test servers).
- Cheaper datasheet reads (`ecadlib/ds_route.py`): every PDF is cut to the pages for this part's package (drawing, land pattern, pin table, ordering row; `[datasheet] page_budget = 6`) and widened when the answer is incomplete; `[datasheet] route = "ladder"` starts each part on Haiku 5.5 / Sonnet 5.5 / Opus 5.5 by package family, pins and pages and escalates when datasheet's checks fail (default stays one model, Opus 5.5); failed cheap answers are cached as failed steps, never as the answer; tokens and USD per answer in `<out>/datasheet/cost.jsonl`, the librarian review, `ecadlib status` and the per-model estimate; `ecadlib datasheet pages` shows what a read would send.
- `ecadlib eval`: an accuracy test set and scorer. `ecadlib/eval/sets/kicad-v1.json` holds 331 real parts in 11 families (chip passives, SOT, SOIC, TSSOP/MSOP, QFN/DFN, QFP, BGA/CSP, diodes, power SMD, THT, connectors) with MPN, manufacturer, package, datasheet link, the KiCad footprint it should match and the symbol's pins, each recording where it came from (`ecadlib eval build-set` rebuilds it from KiCad library checkouts). `eval run` sends the set through the librarian with any sources and scores each part (pad count, pin 1, pitch, pads, courtyard, symbol pins and names): pass rate overall / per family / per source, tokens and USD per part, wall time; `--record` / `--replay` save and re-score Claude's answers without paying; `eval compare A B` shows the flips. `footprint-bench`'s `numbers()` no longer fails on an SMD pad with only a drill offset.

- Standard parts without Claude (`ecadlib stdparts`, librarian source `standard`, now in the default `[sources] order` between easyeda and datasheet): chip passives (size from the footprint, value/description or MPN: Yageo, Murata, Samsung, KEMET, TDK, Panasonic, Vishay, Stackpole, Bourns, KOA, Uni-Royal) and 615 named standard packages (SOT/SOD/SMA-SMC/MELF/DPAK/TO-220/TO-92, SOIC/TSSOP/MSOP/SSOP/QFN/DFN/QFP with the size in the name) are built offline, each checked against KiCad's official footprint (`stdparts bench`); R/C/L/LED/diode symbols, and BJT/MOSFET/LDO pinouts for listed MPN families (review note). Ambiguous names resolve to nothing; it never runs ahead of the KiCad library and never replaces a half already found. `footprint_gen` honours a spec's `ipc_family` (KiCad's force_small_pitch).
- Library agent watch step (`ecadlib agent-watch [--dry-run]`, MCP `agent_watch_scan`, `[agent.watch]` rules): new, changed and removed parts in watched BOM files, folders (including web UI uploads), Altium projects and Altium 365 projects (Nexar queries schema-checked, not yet run live), with state in `agent/watch_state.json`.
- Library agent (`ecadlib agent run|serve|status|approve|reject|push`): watches projects, builds and proves new parts through the librarian, opens one GitHub PR per review batch with before/after pictures (or writes the batch to `agent/batches/` without a token or git), pushes approved parts to Altium 365, turns upkeep findings into queue items; `[agent]` rules (off by default) and an optional `agent` Docker Compose profile.
- Library agent review queue (`ecadlib/agent_queue.py`, `ecadlib queue`): a durable, locked work-item store under `<workspace>/agent/queue/` with a state machine, history, batches and per-part dedupe. A **Review queue** page in the web UI shows the change, the build, the proof findings and before/after pictures, with Approve (approver role), Reject and Rebuild (librarian role); approvals are also recorded through `approvals.py`. MCP tools: `agent_queue_list`, `agent_queue_get`, `agent_queue_decide`.
- Visual proof (`ecadlib visual-check`, `Workspace.visual_check`, MCP `visual_check`, `[agent.proof]` rules): top-view footprint and symbol PNGs (pin 1, pitch, dimensions, grid, BGA maps) next to the datasheet pages, one Claude call with a JSON-schema verdict checked strictly (pass / doubt / fail / skipped without a key), cached by content hash, with a cost cap.
- Command-line quality of life: `ecadlib doctor [--json]` (Python, packages, tools, API key names, `ecadlib.toml` errors with file:line, workspace, library folders; exit 1 on any FAIL; MCP `doctor`), `ecadlib status [--json]` (read-only workspace summary; `Workspace.status`, MCP `workspace_status`), `ecadlib completion bash|zsh|fish` (generated from the argparse tree), one-line errors with a hint instead of tracebacks (`--debug` / `ECADLIB_DEBUG=1` for the traceback), `ECADLIB_LIB` / `ECADLIB_WORKSPACE` / `ECADLIB_CONFIG` as defaults for `--lib` / `--workspace` / the rules file, and `--json` on `triage`, `release-check` and `approve ... status`.
- Connections to other tools (`ecadlib/notify.py`, `ecadlib/forge.py`, `ecadlib/plugins.py`): `[notify]` webhooks (Slack, Microsoft Teams workflow, generic JSON) for agent batches ready, held parts, upkeep changes and EOL/NRND, with URLs and tokens only from named environment variables, retries with backoff and no effect on the run when a post fails (`ecadlib notify show|test`); GitLab merge requests (REST v4, self-hosted base URL) for the agent's review batches and `ecadlib upkeep --gitlab issue|pr`, picked by the origin remote or `[agent] git_host`; part-source and exporter plugins through the `ecadlib.providers` / `ecadlib.exporters` entry points, `[providers] order`, `ecadlib plugins list|export`, MCP `list_plugins` / `plugin_export`, and an example plugin in `examples/ecadlib_example_plugin/`.
- Integration inputs and outputs (`bom_inputs.py`, `kicad_dblib.py`, `parts_export.py`): BOMs straight from KiCad schematics (hierarchical sheets, DNP, exclude-from-BOM, multi-unit) and KiCad XML / S-expression netlists, checked against KiCad 7.0.11's own netlist export; `.xlsx` read without openpyxl; `[bom] columns` takes a list of house names and helps find the header row; `ecadlib kicad-dblib` writes a KiCad 7+ database library (`.kicad_dbl` over ODBC to SQLite, one table per category, a `Database` row in `sym-lib-table`); `ecadlib export-parts --format csv|json|xlsx` writes the parts table with stable columns for PLM / ERP imports. Workspace methods and MCP tools `export_parts` and `kicad_dblib`.

- Web UI: a **Past triages** list that any signed-in user (viewer and up), and local mode, can open read-only (`GET /api/triage/history`, `/api/triage/result`, MCP `triage_history`). Each upload is now stored in its own folder, `uploads/<time>-<random>/<name>`, so BOMs with the same file name no longer overwrite each other, or each other's reports.
- Resolve held parts: work through the release check's held items and record how each was fixed.
- KiCad export: write the library's symbols, footprints and 3D models as KiCad libraries.
- Altium DbLib/SVNDbLib sync: keep a database library in step with the living library.
- STEP generation: build simple 3D bodies for generated footprints.
- Sourcing and alternates: look up stock and suggest drop-in alternates per BOM line.
- Approvals and dedupe: sign off parts before release and merge duplicate library entries.
- Weekly upkeep (`ecadlib upkeep`): lifecycle, KiCad upstream, price/stock and Altium 365 drift in one run,
  only new changes reported, one rolling GitHub issue or a PR with applied KiCad reconversions; `examples/upkeep.yml`.
- Live datasheet reader (`ecadlib datasheet batch|estimate PLAN|BOM`, `librarian --datasheet-batch`, MCP `datasheet_batch`/`datasheet_estimate`): a whole BOM's missing symbols and footprints from datasheets in one Message Batch, with datasheet download and PDF checks, page selection, retries and backoff, a request log without the key, a cost estimate and cap, a result cache, and a self-check. All results are held as `verify`.
- Run the team server for a team in one command: `python3 -m ecadlib team setup` (or `scripts/team-setup.sh`) writes `.env` (no secrets), builds the image, creates the first admin in the data volume without writing the password anywhere, and starts ecadlib behind Caddy (Let's Encrypt for a public name, Caddy's internal CA for an IP/LAN name) or with your own certificate (`docker-compose.own-cert.yml`); `Dockerfile` (non-root, `/data` volume, health check), `docker-compose.yml` with `--trusted-proxy` pinned to Caddy's fixed address, and a `docker` workflow that runs the stack on PRs and publishes to ghcr.io only on `v*` tags.
- Team server (`ecadlib ui --team`, `ecadlib team add-user|set-role|reset-password|remove|list`): sign-in with scrypt-hashed passwords, viewer/librarian/approver/admin roles enforced per route, CSRF tokens, lockout, built-in TLS (`--cert/--key`) or `--allow-http` behind a proxy, optional trusted SSO proxy header, approvals signed as the signed-in user, per-user jobs, `team_audit.jsonl`, and a users page. Local mode is unchanged.
- Harder footprints: BGA/LGA/CSP grids (JEDEC row letters, depopulated balls or a ball map, IPC-7351B land from the ball size, NSMD/SMD), pin headers, connectors and odd shapes from a datasheet `pad_table` (mm/mil/in, y up/down, bottom views, datum origins; polygon pads, slots, NPTH, mounting/shield pads, split paste, thermal vias, keep-outs, union courtyard) with consistency checks; BGA and connector rules in `ecadlib check`; BGA/connector STEP models; `ecadlib footprint-bench` compares 20 parts pad by pad with KiCad's library.
- Simulation models (`ecadlib sim-models`): built-in R/C/L SPICE models, vendor SPICE/IBIS models found and parsed, pin maps checked, attached as Altium SIM/SI links and KiCad `Sim.*` fields.
- Tidy big-chip symbols (`ecadlib symbol`, `ecadlib/symbol_layout.py`): pins grouped by function (power top, ground bottom, control/debug left, ports right), ports in order, same-name power pins stacked, optional multi-part split, SVG preview; used for datasheet and EasyEDA symbols of 40+ pins, `[symbols]` rules section.

### Changed

- Web UI redesign in the Hairline style (github.com/lucasmarkes/hairline): one ground colour, 1px lines, mono labels, status shown as a toned dot on a hairline pill, and motion that eases out (cards and rows rise in, a sliding underline in the step bar, a sweeping progress line), all held still under `prefers-reduced-motion`. Animated line figures from Hairline: a chip seating on its footprint in the BOM drop zone (`scripts/hairline/seat.js`, our own), a conveyor while a BOM check or the librarian runs, and empty sieves and drawers for empty lists. The bundle is `ecadlib/ui/static/hairline.js` (25 KB, served at `/hairline.js`), rebuilt by `scripts/build_ui_figures.sh`.
- Footprint preview looks like Altium's PCB editor: black board on a 0.5 / 2.5 mm grid, Top Layer pads in red with their numbers, through-hole pads in Multi-Layer silver, assembly outline in magenta, courtyard in green, the origin as a cross, and Altium-style layer tabs under it.

### Fixed

- A part no source describes is no longer held for an empty Description: the librarian writes a plain one from the plan ("IC, SOIC-8, Texas Instruments LM358DR"), records it as written by ecadlib, and the release check warns instead (LM358DR from Add part from MPN was held only for this when the KiCad index was rate-limited).
- Model rail plans were cached by the rules table's id(): a new table could get a freed one's plan (an extra feedback turn with `feedback_retry = false`; test_ds_route flaked on Windows CI). Cached by content now.
- The menu build checks that no DelphiScript routine is called above where it is written (Altium stopped on "Undeclared identifier: ClipboardMpn").
- Altium dialog: it moves by dragging its header (it has no Windows title bar).
- Altium dialog: Ctrl+V / Shift+Insert / Ctrl+C / Ctrl+X / Ctrl+A work in the MPN and manufacturer boxes (Altium took them as its own shortcuts), a Paste link sits by the MPN box, a part number on the clipboard is filled in when Add part opens, row values are cut to what the right-hand column shows, and the Next note keeps the dialog's width.
- Altium projects (`altium_project.py`, the menu's Check this project BOM / Fill): `[DeviceSheetN]` sheets are read (next to the project, as written, or in Altium's device-sheet and data folders / `$ECADLIB_DEVICE_SHEETS`) and one that cannot be found is a warning, not a silent skip (Altium's Bluetooth Sentinel example lost 10 sheets, 45 components); multi-channel sheets (`REPEAT(CH,1,4)`, or one file under several sheet symbols; the name is RECORD=32, the old check read 33) are listed once per channel with Altium's channel designators (`ChannelDesignatorFormatString`, default `$Component_$RoomName`); a component without an MPN parameter whose Comment reads as a part number uses the Comment (Content Vault parts), with a warning and a triage note.
- Found in Altium AD26 with NE555DR (EasyEDA C7593): EasyEDA footprints put REF** on silk above the courtyard and the value on fab below it (1 mm, 0.15 mm stroke; before both sat at the centre, so Altium drew ".Designator" across the pads), a `${REFERENCE}` goes on fab in the body (0.5-1.0 mm), and a pin-1 dot inside the body is moved beside pad 1, 0.2 mm clear of the pads; the result passes `footprint_rules` text / silktext. `texts_from_kicad` keeps a Fab-layer reference on Mechanical 13 (only a silk reference becomes Top Overlay).
- Altium vault item ids (`CMP-1035-02800-1`, the LibRef / Comment / Part Number of Content Vault and Altium 365 parts) are never used as an MPN: not from parameters, the Comment, ActiveBOM or the triage's LibRef fallback (`altium_project.is_vault_id`).
- JLCPCB answering 403 (or 429) is reported as "JLCPCB refused the request (403)"; nothing more is sent to JLCPCB in that run (no retries) and the other sources are still tried.
- Repeat channels whose sheet symbols share one name (Bluetooth Sentinel: six "Red_LED") get numbered rooms (Red_LED1 ... Red_LED6), so designators are unique.
- A held part that another ecadlib version or build (`librarian.BUILD_REV`, stamped in the state) or other rules built is built again on the next run; it was skipped, so the release check judged the old version's models and fields ("silk 0.000 mm", "Description empty" after upgrading). Ready parts are still kept untouched (`--refresh` rebuilds them).
- Standard chip resistors / capacitors (0201 ... 2512) and SOT-23 / SOD-123 / SOD-323 / SOT-323 get a package default 3D height when nothing better is known; the release check warns "HEIGHT from package default ..., verify" instead of holding the part.
- `ecadlib doctor --altium-menu X.ini` checks the ini's `workspace=` (relative to the ini's folder) unless `--workspace` is given.
- Report CSVs (triage, review, release check, project BOM, where-used, sourcing, lifecycle, dedupe, upstream) are written as UTF-8 with a BOM so Excel shows ± and µ; ecadlib's own readers (pandas, `read_bom`) already accept it.
- `ecadlib altium-menu` (found on a Windows PC with Altium AD26, ecadlib in a venv, no API key): `build` writes `command="<sys.executable>" -m ecadlib` on Windows when no `--command` is given and fills an empty `command=` of an existing `ecadlib_menu.ini` (before, the runner looked only on PATH / `py -3` / `python` and a venv install failed with "ecadlib was not found"); the script's and `altium-pkg`'s `IsInstalled` / `UninstallAll` loop over `InstalledLibraryCount`, the count `InstalledLibraryPath` indexes (was `AvailableLibraryCount`). `ecadlib doctor` checks the menu's `command=` (`--altium-menu`, or an `ecadlib_menu.ini` in the current folder / `out/altium_menu`).
- EasyEDA footprints: silk lines are cut back to 0.2 mm from the pads and a silk circle within 0.1 mm of a pad is left out (EasyEDA outlines can run up to or over the copper; converted chip passives were held for "silkscreen is 0.000 mm from pad 1"). The part search's own description (JLCPCB `describe`, EasyEDA `description`, else its category + package) fills an empty Description.
- KiCad library index: tree pages are fetched with a 20 s timeout; a build that stops (timeout, HTTP 429) is not retried for 15 min (1 h after a 429), so runs in between go straight to the other sources, and resumes from the cached pages afterwards (`--refresh-index` retries at once).
- `dblib-sync` / `altium-pkg`: the Excel connection's `Data Source` stays machine-independent on every OS (`--win-dir`, else the `C:\ecadlib\library` placeholder), never the library folder's absolute path; Altium opens the workbook through `DatabasePathRelative=1`, so the folder can be moved. A connection edited in Altium is kept.
- `footprint_check`: an F.Cu lead and a B.Cu heat spreader under thermal vias no longer count as overlapping copper.

- Cross-check: a pad-table (custom) read counts a numbered exposed pad as a pin (package_schema), the standard table does not; such reads of EP packages (WSON, LFCSP, TQFN, MSOP-EP) were held as "pin count 13 vs 12". The eval gate's replay pack now also answers the second read.
- `sexpr.courtyard_bbox` ignored `fp_arc` / `fp_circle` courtyards: round cans (TO-18, TO-46) got a 2 x 2 mm box off to one side, also in the eval set's references (3 rebuilt; `tht-LM134H`, `tht-SFH216` now pass the gate). `footprint_adv`: pad names `H…` / `S…` were mounting / shield pads (outside a detected JEDEC grid), so audio-jack sleeve contacts, rotary-encoder switch pins S1/S2 and H/S ball rows lost their pins; only `MP`, `SH` (KiCad's names) and `MH`/`MTG`/`MOUNT`/`MECH`/`NPTH` are non-pins now.
- KiCad library import (librarian) and `kicad-export`, found by `parity survey` over KiCad's own footprint library: a through-hole pad's drill offset is kept (Altium hole-offset field; before, the copper sat on the hole), an SMD pad's shape offset moves its copper, copper-less mask / paste apertures keep their round or custom shape and both their layers (before: a square on paste only), and `kicad-export` folds a custom pad's regions that touch the anchor, and the mask / paste of stroked outlines, back into the pad without swallowing separate paste polygons.
- `kicad-export`: footprints without a KiCad 3D model (all generated and standard ones) now get the Altium footprint's model (its embedded STEP, or its extruded body as a STEP) in `<lib>.3dshapes/`; before, the KiCad library had no 3D model where Altium had one.
- `ecadlib dblib`: the Excel `.DbLib` names its workbook relative to itself (`DatabasePathRelative=1`), so the folder can move.
- Web UI: a step bar (1. Check a BOM, 2. Fill the library, 3. Send to Altium, Review queue, Footprints, Status, Settings), a "what happened, what next" line after every action, a Status card (`GET /api/status`) and an in-page setup check (`GET /api/doctor`, admin in team mode), the librarian's progress in its own card, a note telling team viewers which role they need, and `tests/test_ui_browser.py` (Chromium via Playwright at desktop and phone width; skips without it).

- Web UI: a BOM that can't be read now gives one plain line (no `ValueError`, no server path, and the error is scrolled into view); "Check again" is disabled with a reason when there is no BOM; the queue's filter chips work from the keyboard; white-on-light-blue buttons in dark mode; no `/favicon.ico` 404; the triage result opens next to the BOM instead of below the review queue; a queue approval the plan refuses no longer says "approvals.py refused".
- Found by the new end-to-end tests (`tests/test_e2e.py`): a KiCad library part whose 3D model could not be downloaded (offline, blocked host) lost its official footprint (the librarian fell back to another source); the model is now just made here. `kicad-export` replaced the whole `fp-lib-table` / `sym-lib-table` (a second library, a project's own rows or the database row were dropped); it now adds or replaces only its own row, in place. `ecadlib init` crashed printing a numeric proposal (`symbols.pin_length`). Re-running the librarian rewrote an unchanged `.PcbLib` with a new date and `release-check --allow` left `plan.json` in a key order the next run changed: a second run now changes no library file. `.PcbLib` / `.SchLib` are written atomically.
- Librarian: two BOM lines with the same footprint name no longer share one footprint file unless the pads are the same (`ecadlib/fp_share.py`); a different land pattern gets its own name (the real package name, else `<name>_<part>`), carried into `footprint.ref`, the `.PcbLib`, the symbol's footprint link, `resolve`, the KiCad export and the agent. Parts an older run shared by name only are re-resolved; files parts already have keep their names. Eval over the `kicad` source: 20 wrong shared footprints -> 0. `eval run` gives chip passives and diodes R/C/L/D designators (chips were unresolved by every source). `stdparts`: pin-removed variants (`SOIC-8-N7`, `SOIC-14-16`) are no longer resolved as the full package.
- `standard` source never guesses: an IC family name without a body size (`SOIC-8`, `SO-14`, `TSSOP-14`, `LQFP-100`; `MSOP-8` excepted, JEDEC has one), a QFN/DFN or `-1EP` name without the exposed-pad size, and `TO-252-2` / `TO-263-2` / DPAK / D2PAK without a library prefix (KiCad also has `_TabPin1`) now return nothing, so the next source (datasheet) answers; TVS diodes get the footprint only (uni- or bidirectional pin names are not certain from the MPN). Eval, `standard` alone: 115 answers with 14 wrong -> 74 answers, 0 wrong.

- Datasheet route / stdparts / eval review (rvK): `[datasheet] max_attempts` no longer ends a ladder on a cheaper model (the last try allowed goes to the top model); a synchronous refusal / max_tokens answer is costed from its usage block (was a 6,000-token estimate); a missing API key no longer logs phantom costs and caches every step as failed (the next run used to start on the top model); a stale failed step at the end of a route no longer pays in a loop; the eval reports every paid answer of a part's route (and replays it), prices Haiku 5.5's >100K-token tier, and fails two pin names swapped between pins; stdparts gives nothing for tantalum / polymer / electrolytic capacitors (was a chip-capacitor land and an unpolarized symbol).
- Library agent batch PRs: when a part's new build has fewer files than its last one (a part removed from its BOM before a requested rebuild: nothing built, no AFTER pictures), its old pictures now leave the batch branch, and its other old files stay recorded in `batch.json`; before, they were forgotten and stayed in the open PR even after the part was rejected (rare soak-test failure).
- Inputs / exports / Altium review (rvJ): unannotated `R?` symbols in a `.kicad_sch` are counted one by one (two were one part); `kicad-dblib` merges tables and columns that differ only in case (SQLite crashed) and, on Windows, rewrites a database KiCad has open in one transaction; `export-parts --format xlsx` drops control characters openpyxl refused; the KiCad database library and parts export read and write UTF-8 on every locale; SchLib text gets Altium's `%UTF8%` twin for every non-ASCII value (`±`, `°`, `µ` too, as Altium writes it); on Windows the plan lock waits past msvcrt's 10-second limit and atomic writes retry while another process holds the file open.
- Hooks review: GitLab API calls and webhook posts no longer follow HTTP redirects (urllib resent `PRIVATE-TOKEN` / `Authorization` to whatever host a 30x named); a GitLab origin on a self-hosted host with `[agent] gitlab_api` left at gitlab.com is refused instead of sending that host's token to gitlab.com; a provider plugin whose constructor or `configured()` raises, or one in `[providers] order` that fails to load, no longer stops triage; `[notify]` skips the remaining posts once its time budget is used up.
- Plan rewrites wait for the library agent: `release-check`, `resolve choose` and `dedupe --merge` on an agent plan wait for `agent/plan.lock`, and the web UI / MCP release check, choose and merge refuse while the agent rebuilds (locked methods call unlocked internals, so choose and merge re-check without deadlocking), so an `--allow` is no longer dropped by the agent's save. `dedupe --merge` keeps the first `plan.json.pre-dedupe` and timestamps later backups. `approve status` names a policy from `[release.approvals]`. `count_refs` reads `R1 - R4` and counts `U1A, U1B` once.
- Core pipeline review: text files are UTF-8 on every platform (a `10kΩ` BOM value crashed the triage report on Windows, and a `µ` written as cp1252 could not be read back); plan and state files are written atomically, so a crash no longer leaves a truncated `plan.json`; `resolve choose` re-checks every part that shares the model file it overwrites (they stayed `ready`); prices like `0,125 €` are 0.125, not 125; RKM names `1F5` / `1m5` instead of `15` / `1M5`; `dedupe --bom` remaps the BOM sheet, not a cover sheet; lifecycle reads a DbLib in a folder named with `#`; concurrent HTTP cache writers no longer share one temp file, and a damaged cache entry is a miss.
- Checked against real KiCad 7.0.11 (`tests/test_kicad_real.py`, skips without KiCad; optional CI job `kicad`): `kicad_import` failed on footprint text `(at x y unlocked)` (48 of 2291 KiCad 7 library footprints sampled) and on zero-length arcs; KiCad 7 symbols lost their `ki_description`; an EasyEDA pin with a slanted path made KiCad reject the whole symbol library; an SMD-defined BGA land could leave 0.02 mm copper gaps without an error; density C put REF** on the silk outline; `footprint-bench` crashed on a drill offset. `test_kicad_export`'s kicad-cli check now knows KiCad 7 cannot open the KiCad 8 export.
- Spreadsheet formula injection: every report and export CSV (triage, sourcing, release check, librarian review, dedupe and its BOM copy, where-used, project BOM, lifecycle, upstream, the agent's library BOM) writes cells starting with `= + - @`, tab or CR with a leading apostrophe (`ecadlib/sheetsafe.py`); plain numbers such as `-5` stay, the DbLib keeps Altium's `=Value` literal, and BOMs read back unchanged. Excel number cells read as typed (`1e-07` F becomes `100n`, `1.0` becomes `1`), so part names never show exponents. UTF-16 BOMs without a byte-order mark are detected and read.
- Team server security review: the sign-in lockout could be beaten with parallel requests (now counted before the password check), **Change password** checked the current password with no lockout, a removed user's sessions came back when the name was added again, `TEAM_USERS.JSON` (case-insensitive disks) or a hard link served the password hashes, team files could be triaged as a BOM, sign-in accepted 20 MB JSON bodies, the Docker stack believed a `proxy_user_header` from `team.json` that Caddy passed on from any client, and the audit line was written after the response (a flaky test).
- Datasheet batches: a create whose answer was lost (timeout, 5xx) leaves a marker; the next run lists recent batches and adopts the matching one instead of paying twice, and refuses to resubmit an unconfirmed one without `--yes`. `output_config.effort` is only sent to models that accept it (stepping down to a supported level), 200K-context models get the 100-page PDF limit, worst-case estimates include a fallback re-run, responses are shape-checked by hand when jsonschema is missing, and a part's spec and symbol JSON never overwrite each other.
- Datasheet reader and visual proof (review): `[datasheet] max_cost_usd` now holds on every path (the librarian's synchronous calls, the single-part CLI with new `--rules`/`--yes`, cumulatively across parts) and refuses a model with no known price; collecting an already-submitted batch is never blocked by the cap. A visual proof no longer says "pass" when the model marked every check not_applicable (pad_count / pin_count / pin_numbers must match). Staggered pin headers report their real pitch and alternating numbering. Password-protected or damaged PDFs give a clear error instead of a crash when cut to pages, and a page the model cites outside the pages sent is flagged instead of shown as an original page number.
- Team server hardening: one deadline per request (a client trickling bytes held a thread forever), a cap on connections per address, listen backlog 128 (60 simultaneous sign-ins got connection resets), `team_audit.jsonl` rotation with tail-only reading, and per-address rate limiting of unauthenticated refusals in the audit log.
- Library agent follow-up (rvC): rejected/failed parts' files leave the batch branch and the PR says so; decided batches with a pushed part get one "ready to merge" comment and stay open, those with nothing pushed are closed; `[agent] manufacturer_aliases` extends the built-in maker alias table; every approval path respects `agent/plan.lock`; manufacturer names are normalised in part keys (ST/STMicroelectronics/blank = one part) with a one-time migration of queue and watch state; `agent run --dry-run` writes nothing.
- Library agent, long-run safety (review rvC; `tests/test_agent_soak.py`): a pass killed between the scan and the queue no longer loses those changes; items left in `building`/`proving` by a dead pass (or after a clock step back) are resumed instead of stuck forever; an approve made while the librarian ran is no longer overwritten in `plan.json`; an approve is refused when the part was rebuilt after the reviewer opened it; approved removals/upkeep findings and parts whose files changed since approval are no longer pushed to Altium 365; a change after approval is no longer lost once the part is pushed; one bad change, a concurrent reject or a rules typo no longer stops the run or `serve`; PR bodies escape part data (HTML, links, @mentions, "fixes #N"); the batch branch starts from the remote base (local unpushed commits were pushed); retried parts get a new batch and closed PRs are replaced; a half-written BOM no longer reports every part removed; weekly upkeep restarts after a clock that ran ahead; upserting a huge BOM is no longer quadratic.
- Real-world BOMs and robustness (tests `test_realworld_boms.py`, `test_fuzz.py`, `test_cli_smoke.py`): `olefile` is now a core dependency (on a plain `pip install` the release check held every part and `kicad-export` wrote nothing); European decimals (`4,7k`, `2,2µF`) parse as 4.7 k / 2.2 µF, not 4 Ω / 2 F; a `Total` footer row is no longer a part; DigiKey's own `Part Number` is not taken as the MPN; a workbook's BOM sheet is found behind a cover sheet; a CSV named `.xlsx` reads, a corrupt workbook is a clear error; quoted cells spanning lines and `R1–R4` (en dash) ranges read right; UTF-16 BOMs upload in the web UI / MCP; `sourcing`, `upkeep` and the lifecycle reader honour the rules' `[bom] columns`; `parts.xlsx` keeps `=Value` as text, not an Excel formula; unreadable BOMs, bad `ecadlib.toml` and malformed KiCad / Altium files give a message, not a traceback; package-spec validation is ~40x faster.
- Footprints and symbols (review): same-looking supply pins (VDD1 / VDD2 of an isolator, VDD18 / VDD33) are no longer stacked onto one spot, which joined them in Altium; hidden power pins keep their Altium HiddenNetName in the KiCad export; single-row SMD pin headers get KiCad's single-row land (they used the dual-row one) and the 2.00 mm dual-row land is KiCad's; drill-only through-hole pads honour the pad rotation; BGA row H is no longer taken for mounting holes (footprint_check, release_check); a BGA with A1 depopulated passes, a misnamed ball is reported instead of switching the BGA rules off; SMD-defined lands keep their paste margin in the PcbLib, and PcbLib -> KiCad keeps mask margins and tented pads; STEP models of SMD headers no longer push pins through the board, and rotated connector pads turn in the model. The KiCad benchmark grows from 20 to 57 footprints (2942 pads). PcbLib -> KiCad writes polygon pads as KiCad custom pads; `symbol_layout.check` reports pins lying on or crossing another pin's line; `thermal_vias.unit` accepts mil / in / the table's unit; a 0.17 mm ball gets IPC-7351B's 0.15 mm land (was 0.14).

- Library agent integration (end-to-end test `tests/test_agent_e2e.py` with the real watch, queue, visual check and agent): the proof now gets the queue item's built footprint, symbol and datasheet (it always said "nothing to check"). `ecadlib agent approve|reject` no longer crashes. A rebuild keeps who asked for it, so that person cannot approve it. A BOM line without an MPN no longer stops the run. A part changed in its source while in review is rebuilt and its PR updated. The queue's batch record gets the PR link. `visual-check PART --workspace` reads librarian plans again. The batch PR links http(s) datasheets and does not name a model when no proof ran.
- Altium interop, checked against 553 Altium-saved Celestial Library files and pyaltiumlib (nothing opened in Altium): the PcbLib reader saw records on Mechanical 17-32 as Mechanical 16, so `rules infer` proposed Mechanical16 as the courtyard layer (and `87` as the 3D body layer); `%UTF8%` text in Altium SchLibs (CJK, `μ`) was read as `?`; the SchLib writer turned text cp1252 can't hold (`10kΩ`, `≤`) into `?` and now writes Altium's `%UTF8%` twin; a filled fab polygon with the rules' assembly layer on any mechanical layer but 13/15 crashed the PcbLib writer (`KeyError`); one Altium 365 footprint name cp1252 can't hold stopped `a365 pull` before it wrote anything.

- Footprint approval now writes the Altium `.PcbLib` for through-hole parts (pin headers, connectors, custom), with drills, slots, NPTH holes and polygon pads as anchor pad + copper/mask/paste regions instead of a bounding rectangle; BGA NSMD pads get their mask expansion. SMD output is unchanged. The footprint preview fits its view to the actual pads, holes and courtyard, so through-hole connectors are no longer drawn off-centre.

## [0.2.0] - 2026-10-14

### Added

- Packaging for PyPI: complete project metadata, `pdf`, `altium` and `all` extras,
  version single-sourced from `ecadlib.__version__`, `ecadlib --version`, this changelog,
  a CI job that builds and smoke-tests the sdist and wheel, and a tag-triggered release
  workflow (GitHub release plus PyPI trusted publishing).
- Altium 365 workspace exporter through the Nexar Design API (`ecadlib altium365 plan|workspaces|push`),
  with every GraphQL operation validated against Nexar's published schema and a dry-run mode.
- Pure-Python Altium `.PcbLib` / `.SchLib` writer (`ecadlib altium-lib`): SMD and through-hole pads,
  arcs, keep-outs, extruded and embedded-STEP 3D bodies, multi-part symbols, hidden pins,
  designator and comment text, pin graphics (clock, inverted, active-low) and De Morgan display modes.
- Local web UI (`ecadlib ui`) and MCP server (`ecadlib mcp`) on a shared Workspace layer, plus the
  single `ecadlib` command for all tools.
- KiCad library import (`kicad_import`): official KiCad footprints, symbols and STEP models converted
  to Altium files, with provenance recorded in `manifest.json`.
- Datasheet reader (`datasheet`): Claude reads a PDF and fills the package spec and the symbol.
- Lifecycle watcher (`lifecycle`): checks part status with Nexar, DigiKey and Mouser and can write the
  lifecycle back to Altium 365.
- Librarian (`ecadlib librarian`): one command from a BOM to a filled library, sourcing missing parts
  from KiCad, then LCSC/EasyEDA, then the datasheet reader; available in the UI and the MCP server.
- Release check (`ecadlib release-check`): holds back parts that fail pin/pad, footprint, 3D-height,
  required-field and verification checks before an Altium 365 push; `--allow` overrides per part.
- Upstream change alerts (`ecadlib upstream check-kicad|check-a365`): diffs KiCad sources against
  imported parts and reports Altium 365 drift from the release plan.
- Footprint checker (`ecadlib check`) for KLC/IPC rules; SOT-223 tabs, polarity marks, QFP and
  DFN families; IPC-7351B numbers taken from the tables KiCad builds its library with.
- GitHub Actions workflow running the offline test suite (`python -m tests.run_all`) on every PR.

### Changed

- `jsonschema` is a runtime dependency; the example package specs ship as package data
  (`ecadlib/package_specs`).
- Altium 365 push skips parts already up to date, sends the merged parameter set, and never
  pushes parts the release check held.

### Fixed

- Real-world BOM shapes: Altium ActiveBOM, UTF-16 files, designator ranges, binary and
  headerless BOMs, and generic LibRefs no longer promoted to MPNs.
- Independent review findings in the core modules, the Altium writer (P1-P11) and the UI,
  MCP server and footprint code (U1-U14).

### Security

- Query-string secrets (API keys, tokens) are redacted from the HTTP cache.
- The UI checks the Host header, listens on loopback only, and reads BOMs only from the workspace.

## [0.1.0] - 2026-10-13

### Added

- Initial prototypes: IPC-7351B footprint generator driven by `package_schema.json`, BOM triage
  against local KiCad libraries and public part sources, and Altium Database Library (DbLib) export.

[Unreleased]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.4.2...HEAD
[0.4.2]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/oliBrowne/PCBLIVINGLIBRARY/releases/tag/v0.1.0
