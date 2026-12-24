# Accuracy benchmark: real parts, live datasheet reads

How often does ecadlib build a part right when it has to read the datasheet itself? This page gives the measured
answer on 110 real parts, how it was measured, what counts as a miss, and how to run it again. It is the live
counterpart of the accuracy gate (`ecadlib eval gate`, 328/331 on a committed synthetic replay pack, run on every PR).
The gate is a check of the generator and the pipeline: it says the footprint is right *when the reader's answer is
right*. This page measures the whole thing, reading included: how often ecadlib reads a real datasheet correctly.

## Real-part scoreboard (every PR, offline, free)

`ecadlib eval scoreboard` sits between the two: it replays **real** recorded reads, not synthetic ones, but needs no
key and no network, so CI runs it on every PR (the `scoreboard` job). The reads are the ones your assistant (Claude
sub-agents on the free MCP route) made for the 30-part BOM of the 12 December 2026 end-to-end batch: first read, the
wider read that replaced it when it asked for more pages, the cross-check's second read and the pin drawing read, with
the pages each was given. The set (`ecadlib/eval/realparts/e2e-1212/`) holds those answers, the BOM and each PDF's
link, SHA-256, size and page count, never a PDF or its text. Each part is scored against KiCad's library footprint
and symbol of the same part or package (pinned commits); where KiCad has none the truth was written from the datasheet
and is marked unverified, and where the datasheet recommends its own land and KiCad's differs, matching the maker's
land also counts as right (listed apart). Right: same pad numbers, pad centres within 0.05 mm, sizes within 0.10 mm,
each copper gap to the next pad at least 80 % of KiCad's, drills within 0.05 mm, pitch within 0.01 mm, pin 1 in place
(a mirror image fails), the same symbol pin numbers and 80 % of the pin names with none on the wrong pin; the
courtyard and a turn of the whole footprint are not scored.

Baseline on main (2026-12-16, no PDFs given, the run CI makes):

| Outcome | Parts |
|---|---|
| released, right | 3 |
| released, wrong | 0 |
| held, the read was right (a false hold) | 15 (4 by the maker's own land) |
| held, the read was wrong | 0 |
| not built | 12 |

Released on two agreeing reads of your assistant: 1 part (SRP1265A-100M, a footprint only), none wrong. Until
2026-12-15 evening it was 5: TPS54560DDAR, FUSB302BMPX, AP63205WU-7 and RP2040 had their symbols released on the two
agreeing reads alone. Their symbols now also wait for the pinout drawing check, as any symbol with no pin table in
the PDF's text does, and with no PDF there is no drawing to check. Second read against the first read alone
(26 parts with reads): the 9 second reads that agreed all agreed with a right first read; of the 8 that disagreed, 5
were with a first read that was right (the part was then not built), 1 with a wrong one (FH34SRJ: no mounting pin in
the symbol), 2 where the first read alone builds nothing either. A run with the PDFs (`--pdfs DIR` or `--fetch-pdfs`,
matched by SHA-256) takes about 11 minutes here and is a report only: 5 released and right, 0 wrong, 12 held on a
right read, 13 not built. There TPS54560DDAR's pins agree with the PDF's own pin table, ABM8-16.000MHZ-B2-T's
recorded drawing read agrees, and AP63205WU-7 is not built (the land-page check reads the PDF). FUSB302BMPX and
RP2040 are held because the set has no recorded drawing read for them; with your assistant connected, it is asked
for one.

## Live run of 2026-12-21: 81 of 110 parts right (74 %)

The newest live run, and the one the front page quotes. Claude Sonnet 5.6 read the datasheets of the 110 parts below
as they were that day, with the code of 21 December and sources `standard,datasheet,easyeda`. No part was left unread.

| Outcome | Parts |
|---|---|
| Right, every part | **81 (74 %)**: 68 match KiCad exactly, 13 follow the maker's datasheet where KiCad differs |
| Built wrong, all held for a person | 4: three Neutrik connectors (NC3FAAV1-0, NC3FBH2-DA, NC3MBV-1), whose drawings give the holes but no pad size, so the model chose one; and MKE02Z16VLD4, whose symbol has longer pin names than KiCad's (its footprint is right) |
| Built, could not be checked | 4: LTC7810, UCC256301, AP1117-18, AL8860MP (the land comes from the read alone and KiCad's differs) |
| Not built | 21 |

**No AI was needed for 23 of the 81**: the ten chip parts, the ten diodes and three through-hole parts come from the
standard-package table. A read gave 66 parts their footprint or symbol, and 58 of those are right.

**Nearly every part waited for a person.** 93 of the 110 were held and 17 were ready. Ten of the 17 are capacitors from
the standard-package table. Of the 66 parts built from a read, 7 were ready with nobody looking: AH1806-W, CD4066BNS,
TLP2361, TLP2745, AD5274BRM and LP38693MP-1.8 (right) and UCC256301 (not checked). So plan to compare what the AI draws
with the drawing before you use it.

**The misses.**

* 8 whose last read still failed a check: EPM240F100, EPM1270M256, ICE40HX8K-BG121, FDMT800100DC, DNA40U2200GU, GBU4A,
  MC33063MNTXG, 16550.
* 7 where the second read disagreed: ENS210, LTC2942-1, C3D02065E, C3D08060G, KBU4A, NLJ2MDXX-V, UCC25800.
* 5 whose read did not add up to a footprint: NSJ12HF-1, OPA569DWP, BSC026N08NS5, IR4301, UCC1895J.
* 1 where the read left needed sizes blank: M2GL090T-FG484.
* The 4 built wrong and the 4 not checked, in the table above.

| Family | Right | Family | Right |
|---|---|---|---|
| chip | 10/10 | qfn | 6/10 |
| diode | 10/10 | bga | 6/10 |
| sot | 9/10 | power | 6/10 |
| soic | 8/10 | tht | 5/10 |
| tssop | 8/10 | connector | 5/10 |
| qfp | 8/10 | | |

**Cost.** The API's own usage comes to $20.14 over 198 calls, 10 of them web searches by Claude Haiku. 87 parts had
their datasheet read, for 23 cents each on average and $0.62 for the dearest. The report's own total is lower ($18.60)
because it leaves out some of the follow-up calls.

**Against Claude Opus 5.5.** Opus's answers of 8 December, scored again for free with the code of 21 December, give 76
right and 1 built wrong. On the 99 parts both models read, each got 63 right. A part read by Sonnet 5.6 cost about
half as much (23 cents, not 44), but it built the three Neutrik connectors where Opus stopped.

This is the same tuned set as below, so expect less on parts of your own. An internal test of 9 December, with Claude
sub-agents in place of the API, scored 95 after many rounds of fixes against the same saved reads. Fresh reads did not
repeat it: the same kind of test scored 80 on 21 December. The live run is the number to go by.

## A 998-line BOM replayed on 2026-12-24: 822 parts ready

The whole pipeline, run offline on a BOM of 998 real parts from many makers, with the datasheets, the distributors'
answers and the AI reads saved from earlier runs (nearly all are Claude Opus sub-agents', on the pages ecadlib
sends; the whole list has not been run with Claude Sonnet 5.6, the default). It shows how many parts get through
with no person's look, **not** how many are right: ready means that the part passed ecadlib's own checks. This run
did not compare the parts with their datasheets; another test did, see below.

**Expect less on a BOM of your own.** This list is a clean one, with a part number on nearly every line that needs
one (72 of the ready lines are fiducials, test points and mounting holes), and ecadlib was tuned on it: on 21
December it gave 727. 1,434 parts lists of open-source boards from GitHub that it was not tuned on (38,250 parts,
more than half of the lists without a column of part numbers), run on the same day with KiCad's library and the
standard packages alone (no AI key, no part search), gave 33% ready.

**Seven of those ready parts were wrong.** Every ready part was gone through by program and by eye. That showed two
resistors written `R100` and `R150` that mean 100 and 150 ohm, two lines that name two different chips, and three
parts for which KiCad's own symbol names the wrong footprint. The last change before this release holds all seven.
We know of none left in these lists, but the pins of their chips were only read through, not compared with the
makers' sheets one by one.

**Are the ready parts right?** On 23 and 24 December the ready parts with a part number, 708 at that time, were
compared with their makers' datasheets. AI readers read each sheet without knowing what ecadlib had built, and a
program compared their answers with the finished part. For about 520 of them the part's own sheet could be had. No
wrong pin number and no pad that misses its lead turned up; of the 288 parts compared on the second day, 59 have
pads that differ from the ones the maker prints, by less than 0.6 mm in size and up to 0.5 mm in place. Two parts
had the symbol of another kind of part, and four diodes had wrong names on their pins (the drawing and the pin
numbers were right). Both are repaired for every part built from now on; a part that is in a library already keeps
its symbol until it is built again. For the other parts there was no sheet to be had, or only a sister part's.

That comparison has limits. AI readers can misread too, and ecadlib's code has changed since. Of the chip resistors,
capacitors and coils only size and value were compared where the maker prints no pads. The bars over active-low pin
names were not compared on the second day.

200 parts of the 998, picked at random, were set aside on 21 December to be counted only: 148 were ready then, 162
are now. That is no clean test, because other work on ecadlib since then may have looked at some of them.

Every question about a part was answered once. With the answers saved before 24 December 2026 alone, 800 parts are
ready; 28 parts had a question that nobody had answered, and Claude Sonnet 5.6 answered those on that day. The web
search for datasheets was off, and a read could take up to 60 pages at once, where ecadlib sends 6 first and more
when something is missing. Up to 68 of the ready parts used a PDF that was put there for the run; on your own BOM
ecadlib has to get it itself, or the part waits.

AI drew the symbol or the footprint of 150 parts. 96 of them went out with no person's look; of the 41 where it drew
both, 9. 35 ready parts have pads built from a read: a separate look at the maker's drawing confirmed 32 of them,
and 3 are the row of the maker's table of pad sizes that the part number belongs to (their drawing carries only
letters).

| Why the other 176 wait for a person | Parts |
|---|---|
| Nothing but the assistant's own two reads vouches for the part | 41 |
| The datasheet read fails one of its checks | 41 |
| The two reads disagree | 27 |
| No distributor lists the part number in the saved run | 20 |
| KiCad's symbol was matched by name only, or its variant is not confirmed | 15 |
| The BOM and the part search name different makers | 12 |
| The pads could not be shown to match the maker's drawing | 11 |
| No datasheet could be had | 3 |
| Other | 6 |

Most of the saved reads are older than the last change to the reading instructions; this run took them as they were.

## Live run of 2026-12-08: 72 of 110 parts right (65 %)

The live run before that. Claude Opus 5.5 read the datasheets of the 110 parts below as they were that day, with the
code of 8 December, sources `standard,datasheet,easyeda` and a spending limit.

| Outcome | Parts |
|---|---|
| Right, every part | **72 (65 %)**: 61 match KiCad exactly, 11 follow the maker's datasheet where KiCad differs |
| Built wrong, all held for a person | 4: EPM240F100 and LTC2942-1 (the symbol), FDMT800100DC and LTV-352T (EasyEDA's footprint) |
| Built, could not be checked | 1: UCC256301 (its land comes from the read alone and KiCad's differs) |
| Not built | 33, of which 11 were not read, or not to the end, because the run reached its spending limit |

**Nearly every part waited for a person.** 97 of the 110 were held and 13 were ready. Ten of those 13 are chip
capacitors from the standard-package table. Of the 52 parts with a footprint or a symbol from a datasheet read, 49 are
right, but only 3 were ready with nobody looking: CD4066BNS and AD5274BRM (right) and UCC256301 (not checked).

**The misses.**

* 11 stopped by the spending limit: MAX22201, IRFS4115, 27C256, LP38693MP-1.8, HCPL-314J, AL8860MP, NCP4308AMT,
  AD7616, TXB0101YZP, C3D08060G, 16550.
* 6 where the read left a needed size blank: five Neutrik connectors with no body outline (NSJ12HF-1, NC3FAAV1-0,
  NC3FBH2-DA, NC3MBV-1, NLJ2MDXX-V) and M2GL090T-FG484.
* 6 whose last read still failed a check: EPM1270M256, GBU4A, MC33063MNTXG, IR4301, S28B-PHDSS, S10B-PH-K.
* 6 whose read did not add up to a footprint (a land or a hole size missing, or a size that cannot be right):
  OPA569DWP, BSC026N08NS5, DNA40U2200GU, C3D02065E, BTS6143D, S13B-EH.
* 3 where the second read disagreed: AH1806-W, BCV61, KBU4A. 1 with no PDF: ICE40HX8K-BG121.
* The 4 built wrong and the 1 not checked, in the table above.

| Family | Right | Family | Right |
|---|---|---|---|
| chip | 10/10 | soic | 6/10 |
| diode | 10/10 | bga | 5/10 |
| qfp | 9/10 | qfn | 5/10 |
| tssop | 9/10 | tht | 5/10 |
| sot | 7/10 | power | 4/10 |
| | | connector | 2/10 |

**Cost.** The API's own usage comes to $33.20 over 174 calls. 76 parts had their datasheet read, for 44 cents each on
average and $1.66 for the dearest; 2 more were only searched for one, for 2 cents each. The report's own total is lower
($30.41 over 74 parts) because it leaves out some of the follow-up calls.

This is the same tuned set as below, so expect less on parts of your own. Do not compare the 72 with the 87 below: that
one scored saved answers again with code written after the run; this one asked the model afresh, under stricter rules
for holding a part, and stopped at its limit.

## Result of 2026-10-25: 87 of 110 parts right (79 %) on the parts it was tuned on

| | 2026-10-25 reads, re-scored on 10-25 (PR #194 code) |
|---|---|
| Right, every part | **87/110 (79 %)**: 69 match KiCad exactly, 18 follow the maker's datasheet where KiCad differs |
| Built wrong (scorer of the time) | 0 on this tuned set: every one of the 87 footprints built scored right; the 23 misses are parts held or not built. The scorer has been made stricter since (below), and parts the code had not seen did get built wrong |
| Built from a datasheet read: right | 52 of 52 built (34 match KiCad exactly, 18 by the datasheet) |
| Built from the standard-package table: right | 35 of 35 |
| Pad match over the footprints built | 89.0 % (1,504 of KiCad's 1,690 pads, 87 footprints) |
| Without the one PDF downloaded by hand | 86/109 (79 %) |

**On the code merged since: 86/110.** A free re-score of the same answers on main (2026-10-29)
loses MC33063MNTXG: a stricter rule from the #196 bug hunt now refuses the drawing a web search found, because
nothing in it ties that package to this part. The earlier pass was a lucky guess, so the hold is the right answer.

**How it was measured.** The answers are the datasheet reads of a live run on 2026-10-25 (Claude Opus 5.5, zoom on,
sources `standard,datasheet`, cap $30), which scored 77/110 and cost $25.46, plus targeted paid re-reads of AQY282GS
($0.11) and 2ED21824S06J ($0.23, from Infineon's PDF downloaded by hand). Those saved answers were then re-scored for
free (`--cached-only`, nothing sent) on the maintainer's Windows PC with the code of PR #194: 87/110. The later
merges (#195 and the #196 bug hunt) were checked after every round with a free cached re-score in the cloud, which
did not change.

**What moved it from 77 to 87.** General product fixes after the run (the cross-check and land rules, the DO-34
axial table entry, fewer false holds), two paid re-reads, and fairer grading: five parts where KiCad's reference
disagrees with the datasheet are scored right, with the evidence in the errata file. Of the gains since the 2026-10-23 run (64/110), about 13 are general product fixes, 4-5 fairer grading and 2
answer-key errata.

**Read it with care.** The fixes were made while looking at these same 110 parts, so 79 % is the score on parts
the code was tuned on. A fresh set of 30-50 parts it has never seen is the real accuracy check and has not been run
yet. The 23 misses: 15 parts whose saved read has no cross-check (a live read would score them, BTS6143D has never
been read), 4 reads that left a dimension blank, 2 held because the cross-check disagreed, and 2 held for another
reason (EPM240F100 has no pin list, OPA569DWP's thermal land read as its body). None of the 23 was built.

| Family | Right | Family | Right |
|---|---|---|---|
| chip | 10/10 | soic | 6/10 |
| diode | 10/10 | sot | 6/10 |
| qfp | 9/10 | tssop | 6/10 |
| bga | 6/10 | qfn | 4/10 |
| power | 6/10 | connector | 3/10 |
| tht | 3/10 | | |

The target in #42 is a 97 % pad match on live reads. **This is still short of it.** The sections below describe
the earlier 2026-10-21 run in full; the method ("What was measured") is the same for both.

## Run of 2026-10-21

Set kicad-v1, Claude Opus 5.5 and Haiku 5.5, sources `standard,datasheet`, Message Batches, code at
main 4f78db8, pages picked automatically:

| | Opus, zoom on | Opus, default settings | Haiku 5.5, default |
|---|---|---|---|
| Right, every part | **43/110 (39 %)** | 39/110 (35 %) | 31/110 (28 %) |
| Counting the maker's land as right (below) | 46/110 (42 %) | 42/110 (38 %) | 32/110 (29 %) |
| Built from a datasheet read: right | 20 of 35 built | 16 of 35 built | 8 of 26 built |
| Built from the standard-package table: right | 23 of 24 | 23 of 24 | 23 of 24 |
| Pad match over the footprints built | 72.6 % (939/1,293 pads, 59 footprints) | 72.2 % (921/1,276, 59) | 65.0 % (606/933, 50) |
| Parts with no PDF to read | 19 | 19 | 19 |
| Real cost (API usage) | $23.19, $0.21 a part | $18.73, $0.17 a part | $0.92, under a cent a part |

"Zoom on" is `[datasheet] zoom_drawings = true`: the drawing and land-pattern pages are also sent as close-ups. It
is off by default. It needs a PDF renderer (pypdfium2, which pip installs with ecadlib, or poppler's `pdftoppm`); an eval run with zoom on and no renderer stops before it reads. The 2026-10-23 run's venv had none, so that run read every part without close-ups. Over the default it got AH1806-W, TPS70345, STULPI01A, NCP4308AMT and S10B-PH-K right and lost
TC2030 (the cross-check's second read disagreed, so it was held), for $4.46 more.

**Read the split, not just the total.** 23 of the right parts are standard packages (chip resistors and capacitors,
diodes, SOT-23 and the like) built from ecadlib's own table with no model involved; that table is right on 23 of
24. The part of the pipeline this benchmark is really about is the datasheet read: with zoom on, 20 of the 35
footprints built from a datasheet were right, and 51 parts got no footprint at all (no PDF, a dimension left blank,
or held because the second read disagreed). A held part is the intended behaviour, not a wrong part in a library:
it waits for a person.

**Against earlier runs.** On 2026-10-19 the same set scored 33/110 (Opus, default settings, $16.00), and on
2026-10-18 30/110 ($14.34). On 10-19, 10 of the 21 footprints built from a datasheet were right; now 20 of 35 are,
so the gain is in the datasheet reads, not in the table. It comes from code, not from re-tuning to the answer key:
downloads that get past maker sites that refuse a script (#145: 39 parts without a PDF became 19; 49 PDFs came
plain, 19 with Chrome's TLS fingerprint, 1 through a headless browser, 2 were sent as a link), the cross-check's
new rules, and a fix to batch reads (#147) where one part's hold was given to every part waiting with it. The zoom
run lost no part that was right on 10-19.

**Haiku 5.5** reads for under a cent a part and scores 31/110 (27 on 10-19). Most of its losses are holds: its
cross-check's second read disagreed on 29 parts, against 17 for Opus, so it builds fewer parts rather than more
wrong ones.

The target set in #42 is a 97 % pad match. **These runs are still well short of it.** The rest of this page says
where the misses are.

## What was measured

* **The set.** `ecadlib/eval/sets/kicad-v1.json`: 331 real parts, each a KiCad symbol whose footprint is in KiCad's
  official library, with the maker's datasheet link KiCad gives. The benchmark takes 10 parts from each of 11
  package families (110): bga, chip, connector, diode, power, qfn, qfp, soic, sot, tht, tssop.
  On 2026-10-25 AUIPS6011R was replaced by BTS6143D, an Infineon high-side switch on the same KiCad TO-252-4
  footprint: AUIPS6011R is discontinued and Infineon has pulled its datasheet, so no read could score it, and
  BTS6143D is in production with a KiCad link that downloads. Scores before that date count AUIPS6011R.
* **The pipeline.** The same librarian a BOM run uses, with KiCad's library switched off as a source (it is the
  answer key). A part is built from the standard-package table when its package is a standard one, else from the
  datasheet: the PDF goes to Claude, the answer is checked, and the footprint generator builds the land.
* **The answer key.** KiCad's footprint and symbol for the part. A part is right when every pad is within 0.05 mm
  of KiCad's (centre) and 0.10 mm (size), the pitch, pad numbers, pin 1 and courtyard agree, and the symbol has
  KiCad's pins with at least 80 % of the names. The origin is reported but does not fail a part (KiCad puts THT
  origins on pin 1). Thermal vias are not compared.
* **Right by the datasheet.** The maker's datasheet is the truth and KiCad's library the fallback (project rule since
  2026-10-21). KiCad works most lands out from the package dimensions (IPC-7351B) and sizes some courtyards from a
  nominal body per pin count (every DIP-16 is 20.32 mm long). So a part that misses KiCad only where it follows the
  datasheet counts as right, and the report lists each one under "Right by the datasheet":
  - `maker_land`: every pad that differs is the datasheet's own recommended land (its example board layout), and that
    land still covers the leads read from the same drawing. In the zoom run: CD4066BM (TI D0014A, p25: 1.55 x 0.6 pads
    on 5.4 mm), BCR430UW6 (Diodes SOT26, p8: X 0.55, Y 0.80, C 2.40), both checked by hand against the datasheet page
    on 10-18, and C8051F320-GQ, not yet checked by hand. KiCad's pads are 1.95 and 1.6 mm long.
  - `datasheet_body`: only the courtyard differs, and ours is the IPC courtyard (0.1-0.5 mm excess) around our pads
    and the largest body the datasheet gives, centred on the pads: AM26LS31CN (TI body 18.92-19.69 mm) and 27C256
    (37.0 mm, longer than the 35.56 mm KiCad allows for any DIP-28).
  The report still gives the exact KiCad match count next to it. A misread land or body would be followed too; the
  checks above (leads covered, body centred on the pads, nothing else wrong) are what keeps that out.
* **KiCad errata.** One case where KiCad's reference disagrees with the datasheet is scored right, with the
  evidence in `ecadlib/eval/sets/kicad-v1.errata.json`: AH1806-W, whose SC59 pins 2 and 3 KiCad swaps (Diodes
  AH1806 datasheet p1-2: pin 2 GND, pin 3 OUTPUT).

## By family (2026-10-21 run)

| Family | Zoom on | Default | 10-19 (Opus) | Notes |
|---|---|---|---|---|
| chip | 10/10 | 10/10 | 10/10 | standard table |
| diode | 9/10 | 9/10 | 9/10 | |
| tssop | 6/10 | 5/10 | 4/10 | |
| bga | 5/10 | 4/10 | 1/10 | |
| qfp | 3/10 | 3/10 | 0/10 | 3 ATSAME70 reads still miss |
| soic | 3/10 | 3/10 | 2/10 | |
| sot | 3/10 | 2/10 | 3/10 | |
| tht | 2/10 | 2/10 | 2/10 | |
| connector | 1/10 | 1/10 | 1/10 | 5 Neutrik parts have no PCB drawing in the PDF |
| qfn | 1/10 | 0/10 | 1/10 | |
| power | 0/10 | 0/10 | 0/10 | |

## Where the misses are (2026-10-21 run)

**The 15 footprints built from a datasheet that miss KiCad (zoom run)** are mostly not misread numbers: the read
is right and the footprint is built by different rules than KiCad's.

* Courtyard only, every pad right (3): AM26LS31CN, 27C256, SM13B-GHS-TB. ecadlib draws the courtyard around the
  pads; KiCad draws it around the body (DIP body, connector housing).
* Every pad off by the same amount (6), a land-size rule: CD4066BM, BCR430UW6 and C8051F320-GQ follow the maker's
  land; ATSAME70N19A/N20A (all 100 pads 0.125 mm), ISL8117FVEZ (0.4 mm) and LTC7810 (0.175 mm).
* Pads KiCad merges (2): FDMT800100DC and BSC026N08NS5, drain leads merged into the exposed pad (3 and 5 pads).
* Thermal pad (1): TLC5951DAP got the package's exposed metal (3.04 x 5.7 mm); KiCad's copper is the PowerPAD
  land (5.2 x 12.5 mm).
* Real reading errors (about 3): S28B-PHDSS numbered from the other end; ATSAME70Q19A-AN's pin table was not on the
  pages sent (footprint right, no symbol pins); LTC7810's symbol has 49 pins to KiCad's 34 (KiCad merges repeated
  power pins).

The larger loss is the 51 parts that get no footprint at all. All 67 misses of the zoom run:

* **19 had no PDF to read.** 12 have no usable link in the set (dead links, HTML pages): ENS210, ICE40HX8K-BG121,
  MKE02Z16VLD4, GBU4A, C3D02065E, KBU4A, AUIPS6011R, AP1117-18, 2ED21824S06J, HCPL-314J, C3D08060G, 16550. The rest are links that still fail every way ecadlib tries (404 behind a 403, or no answer): EPM240F100,
  EPM1270M256, LTV-352T, DNA40U2200GU, BAT160A, BAT160C, IPS6011RPBF. A person with the PDF can give it to
  ecadlib directly; the benchmark does not. On 10-19 there were 39 of these; the new download chain got 20 more,
  including all 11 analog.com parts.
* **17 were held because the cross-check's second read disagreed**: BUK7M10-40EX, TC2030, LT3652IDD,
  PSMN5R2-60YL, IP4234CZ6, OPA569DWP, LTC2942-1, AT24CS01-MAHM, BCV61, PCA9557BS, S13B-EH, UCC256301, IR4301,
  LT8610, MAX22201, IRFS4115, AL8860MP. Holding them is the intended behaviour (nothing wrong is published); they are
  counted as misses.
* **14 reads left a dimension blank** (held, nothing built): the PDF has no PCB drawing (Neutrik NC3FAAV1-0,
  NC3FBH2-DA, NC3MBV-1, NLJ2MDXX-V), the PDF is the wrong document (M2GL090T-FG484's link gives a press release,
  LTC4060EDHC's gives the LTC4054 sheet), or one number is missing or given only as a minimum (LP38693MP-1.8's lead
  length is printed "0.9 MIN", which the reader's schema rejects; KTY83, NSJ12HF-1, TLP2361, MC33063MNTXG,
  BQ51051BYFP, UCC1895J, MKL24Z32VLK4).
* **7 scored misread_dimension**, all covered above: ISL8117FVEZ, ATSAME70N19A-AN, ATSAME70N20A-AN, LTC7810,
  AM26LS31CN, SM13B-GHS-TB, 27C256.
* **3 follow the maker's land pattern** (above), and **2 have a right footprint but a different symbol**
  (ATSAME70Q19A-AN; SM6T100A, never read, standard footprint).
* **2 are the package KiCad merges**: FDMT800100DC and BSC026N08NS5 were read as 8 leads and an exposed pad; KiCad
  merges the drain pins into the pad (3 and 5 pads).
* **The rest**: BD33FC0FP (a TO-252 with a tab, read without the tab's position, so no footprint), TLC5951DAP
  (built the 3.04 x 5.7 mm exposed pad; KiCad uses a 5.2 x 12.5 mm thermal land), S28B-PHDSS (numbered from the
  other end, mirrored against KiCad).

## Review

The benchmark builds what a BOM run builds, but no one reviews it, so `ecadlib status` has no approvals to count
(#45). What the 2026-10-21 run did show: every one of the parts built from a datasheet was held for a person to compare
with the drawing before release, with the pages to check in its `datasheet/<part>.review.md`; the 17 cross-check
disagreements were held with both values side by side. Today a read that something else agrees with is released with
no person's look ([the rule](librarian.md#parts-released-with-no-persons-look)); in the live run of 2026-12-21 that was
7 of the 66 parts built from a read. The review rate on a real library (passed first time, approved, rejected, changed) comes from
`ecadlib status` on a workspace after people have reviewed it, and the trial reports quote it.

## Cost and time

From the API's own usage (cost.jsonl), all in Message Batches at half price:

* Opus, zoom on: $23.19 ($0.21 a part over the set), 7.67 M tokens in, 0.36 M out, about 80 minutes.
* Opus, default settings: $18.73 ($0.17 a part), 6.57 M tokens in, 0.36 M out, about 50 minutes, plus $6.68 of
  that for the cross-checks the #147 bug had skipped on the first pass.
* Haiku, default settings: $0.92, 7.64 M tokens in, 1.14 M out.

The reports' own totals are a little lower ($21.69 and $18.01); the figures above are from the usage the API
returned. The re-scores (`--cached-only`) cost nothing.

## Running it again

```
ecadlib eval run --set kicad-v1 --limit 110 --sources standard,datasheet --batch \
    --record bench/rec -o bench/run                      # live: reads every datasheet, about $19
ecadlib eval run --set kicad-v1 --limit 110 --sources standard,datasheet \
    --replay bench/rec -o bench/replay                   # free: the saved answers, scored by today's code
ecadlib eval run --set kicad-v1 --limit 110 --sources standard,datasheet --cached-only -o bench/run
                                                         # free: re-score the live run's folder in place
ecadlib eval run --set kicad-v1 --skip 110 --limit 40 --sources standard,datasheet --batch \
    --record bench/rec-held -o bench/held                # live, held-out: 40 parts the benchmark never read
ecadlib eval compare bench/run bench/replay              # what changed, per family and per part
ecadlib eval pin bench/run                               # pin the PDFs read (URL + SHA-256) in kicad-v1.pins.json
ecadlib eval publish bench/run -o docs/benchmark-results.md   # the results page: headline, failures by type
```

The run needs an Anthropic API key (`ecadlib keys`); `[datasheet] max_cost_usd` caps what one run may spend
($10 by default; the 110-part batch runs cost $18.73 and $23.19, so pass `--max-cost-usd 35`; `--yes` does not lift it), and the estimate, which leaves out web searches for missing datasheets, is shown before anything is sent. `report.md` and `report.json`
in the out folder have every part's result, the reason for each miss, and the cost. `--max-cost-usd` is per run: a
run resumed in the same out folder may spend it again. For a cap over all the folder's runs, pass `--max-total-usd N`:
what the folder's `cost.jsonl` already holds counts against it, and nothing is sent when it is used up. Any model works: `--model`, or
`--provider` and `--base-url` for another provider.

Each run records, per part: the datasheet it read (URL, SHA-256, pages sent), the reader's prompt version (a hash of
its schema and instructions, so two runs are comparable only when it matches), the model, tokens, cost and time.
With a pins file (`kicad-v1.pins.json`, or `--pins`), a part whose maker has since changed the PDF is flagged
`CHANGED since pinned`.

Every failed part gets one failure type:

| Type | What it means |
|---|---|
| no_pdf | no datasheet PDF (no link, a dead link, or the maker's site refused the download) |
| not_read | not read in this run (`--cached-only`, or waiting for the cost OK) |
| blank_dimension | the read left a needed dimension blank: held, nothing built |
| held_cross_check | held: the cross-check's second read disagreed |
| held_failed_read | held: the last read still failed a check that could build it wrong |
| no_footprint | no footprint for another reason |
| wrong_unit | a unit mistake (mil or inch read as mm, or the reverse) |
| wrong_variant | the wrong package or variant (pin count or pitch differs) |
| mirrored | pad 1 in the wrong place: mirrored or rotated |
| misread_table | a pad table misread (pads in the wrong place or size) |
| thermal_pad | only the exposed or thermal pad differs |
| misread_dimension | a dimension misread or made up (pads or courtyard off); the part's review page tells which |
| maker_land | follows the datasheet's own land pattern, which KiCad's differs from |
| symbol | the footprint is right; the symbol's pins or names differ |

The **Accuracy benchmark (live)** workflow in GitHub Actions runs the same thing on demand (Actions tab, choose the
model, the part count and a cost cap; it needs the `ANTHROPIC_API_KEY` repository secret). It has no schedule: a
weekly run costs money each week, so it is switched on only when wanted. The results page is in the run summary
and its artifact.

## Next steps toward 97 %

1. Accept a dimension the drawing gives with one bound only ("0.9 MIN"), with a review note (LP38693MP-1.8,
   IRFS4115's tab; draft PR #148).
2. Check that a downloaded PDF names the part before reading it (M2GL090T-FG484, LTC4060EDHC).
3. Look at the 17 cross-check holds one by one: which of the two reads was right, and whether the rules are too
   strict.
4. Build footprints by KiCad's own rules where the read is already right: courtyard around the body as well as the
   pads, the land size worked out as KiCad's generator does, drain leads merged into the pad on power DFNs, and the
   PowerPAD land as the thermal copper (about 10 of the 15 built-but-wrong parts, an estimate; a free
   `--cached-only` re-score shows the real effect).
5. TO-252 tab parts read without the tab's position (BD33FC0FP), and ATSAME70Q19A-AN's pin table.

## A held-out check

Every reader fix so far was made while looking at the same 110 parts the headline counts, so the headline can
flatter the reader. The set holds 331 parts and `--limit 110` reads the first 110 of its interleaved order;
`--skip 110` runs the other 221, which no live run has read. With no model at all (`--sources standard`, free) the
two halves score alike: 22 of 110 and 40 of 221 fully right from the standard-package table, none built wrong in
either (2026-11-12).

**The datasheet reader on 40 held-out parts (2026-11-13).** 40 of the 221 were read from their PDFs, with Claude
reading in a chat session in place of the API (`--replay`, no cost), not as a live API run. The first pass, on the
code of the time, built 16 right and 1 wrong; once more of their PDFs had been downloaded, 23 right and 7 wrong.
The causes were fixed (PRs #245 and #247) and the same 40 then scored 27 right and 0 wrong. Those fixes were made
while looking at these 40, so they are no longer unseen parts either: the clean number after the fixes is not a
measure of accuracy on new parts. The lesson is the one the rest of this page gives: built-wrong parts do happen on
parts the code has not seen, which is why a read waits for a person unless something else agrees with it. By default
two agreeing reads of one datasheet by your own assistant can be enough; the review marks such a part as not checked by
a person, and `agreeing_reads = "hold"` under `[datasheet]` makes it wait
([the rule](librarian.md#parts-released-with-no-persons-look)).

**A stricter scorer (2026-11-12, PR #236).** A footprint drawn from the reader's own land now counts as right only
when that land was checked by hand against the datasheet (the errata file cites the page); otherwise it scores as
*unverified*, neither right nor built wrong. The headline above was scored before this change.

**Built wrong, held or not (2026-12-07).** A part counts as built wrong whenever its footprint or symbol was built and
is wrong, whether or not the librarian held it for a person's look: a person asked to compare could still pass it. The
report now says how many of them were held (`outcome.built_wrong_held` in report.json). The live 110-part run of
2026-12-07 built 10 wrong, all from EasyEDA footprints and all held; EasyEDA footprints are now checked against the
standard land and the package's pin count before use (`ecadlib/easyeda_check.py`), and the 10 answers replayed through
that check give 6 on KiCad's land, BTS6143D not built from EasyEDA, and 3 that still differ from KiCad (LTV-352T and
FDMT800100DC on EasyEDA's land, ISL8117FVEZ on the standard land EasyEDA's exposed-pad size names). Checked against
the makers' datasheets, none of those 3 is a bad land: ISL8117FVEZ's 3 x 3 mm exposed pad is Renesas M16.173A's (KiCad's
reference is TI's 3.4 x 5); FDMT800100DC's EasyEDA land is the older Fairchild recommended land within about 0.15 mm,
numbering the drain pad 8 (its own symbol does too) where the errata number it 9; LTV-352T's pads sit where KiCad's do,
sized 1.3 x 0.6 where Lite-On prints 1.0 x 0.8 at 0.1 mm wider spacing (KiCad's 2.0 x 0.64 is not Lite-On's either).
A land checked by hand in the errata now scores a part right whichever source built it, not only a datasheet read, so
ISL8117FVEZ on the standard land counts right; LTV-352T's land was added to the errata and its EasyEDA land still
counts wrong.
