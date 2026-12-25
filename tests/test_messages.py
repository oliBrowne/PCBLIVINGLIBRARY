"""ecadlib.messages: every reason code has a plain sentence and a next step; every raw reason a module can produce
maps to a code. Run:
    python3 -m tests.run_all test_messages"""
import re
from pathlib import Path

from ecadlib import messages as M

ROOT = Path(__file__).resolve().parents[1] / "ecadlib"

# one raw reason per code, written the way the producing module writes it
EXAMPLES = {
    "librarian.run_file": "verify: SOD-323.PcbLib is a file of the librarian run /srv/ws/librarian/board@csv, whose parts "
                          "leave only through its own plan.json",
    "librarian.run_unknown": "verify: ecadlib wrote B130LAW.SchLib and SOD-323.PcbLib, but no librarian run of this plan "
                             "checked the part",
    "files.no_symbol": "files: no symbol model (.SchLib)",
    "files.no_footprint": "files: no footprint model (.PcbLib) (cannot be overridden)",
    "files.datasheet_not_pdf": "files: datasheet download refused by assets.nexperia.com (answered HTTP 403 with a web page): "
                               "the maker's site likely blocks automated downloads; BAT160A.pdf in your [datasheet] folder "
                               "is not a PDF (a web page saved as .pdf?): replace it with the PDF: download https://assets."
                               "nexperia.com/documents/data-sheet/BAT160_SERIES.pdf in a browser, save it as BAT160A.pdf and "
                               "run again (or read it alone with `ecadlib datasheet FILE.pdf --part BAT160A`)",
    "files.datasheet_refused": "files: datasheet download refused by www.analog.com (reset the connection): the maker's site "
                               "likely blocks automated downloads; download https://www.analog.com/media/en/technical-"
                               "documentation/data-sheets/LTM4671.pdf in a browser, save it as LTM4671.pdf in your "
                               "[datasheet] folder (datasheets) and run again (or read it alone with `ecadlib datasheet "
                               "FILE.pdf --part LTM4671`)",
    "files.missing": "files: footprint file missing: /srv/ws/models/PcbLib/X.PcbLib",
    "files.unreadable": "files: symbol file does not read back (ValueError: library is empty)",
    "files.missing_package": "files: footprint file not checked: the Python package olefile is not installed (pip install olefile)",
    "pins.no_pins": "pins: symbol has no pins",
    "pins.no_pads": "pins: footprint has no pads",
    "pins.pin_without_pad": "pins: symbol pins without a pad: 5-8",
    "pins.pad_without_pin": "pins: pads without a symbol pin: 9",
    "pins.linked_footprint": "pins: the symbol links footprint SOT-23_ALT, not the part's SOT-23",
    "pins.shared_number": "pins: pin number 7 is used by 2 different signals: WP, SDA",
    "pins.hidden_pin": "pins: hidden in the Altium symbol and joined to no net: VDDQ (A8, C1), G (8)",
    "pins.unnumbered_pad": "pins: 1 unnumbered copper pad(s) on no net (a thermal / exposed pad needs its pin's number; a mounting pad role mount in the pad table)",
    "padtable.no_pin1": "files: datasheet pad table: no pad numbered 1 (or A1) - pads named G, R1, S1, T1",
    "padtable.overlap": "files: datasheet pad table: pads 27 (pads[30]) and 28 (pads[34]) overlap: check their x/y (list same-net pads in same_net)",
    "padtable.duplicate": "files: datasheet pad table: pad 17 is listed twice at the same place",
    "padtable.symbol_waits": "files: datasheet pad table: the symbol waits for the footprint",
    "padtable.other": "files: datasheet pad table: pin_count is 8 but the table has 6 numbered pins",
    "footprint.overlap": "footprint: copper: pads 1 and 2 overlap by 0.050 mm",
    "footprint.polarity": "footprint: pinmap: the symbol puts the anode on pin 1 but LED footprints put the cathode on pad 1 "
                          "(the marked end): the part would be placed backwards",
    "footprint.pad_gap": "footprint: copper: pad pairs 1-2, 3-4 are 0.090 mm apart (< 0.1 mm)",
    "footprint.hole_clearance": "footprint: copper: pad 3 is 0.000 mm from the hole at (1.000, 2.000) (< 0.1 mm)",
    "footprint.zero_pad": "footprint: copper: pad 1 has no copper: size 1.95 x 0 mm",
    "footprint.custom_no_outline": "footprint: copper: pad 1 is a custom shape with no outline (no primitives): draw its "
                                   "copper or give the pad a plain shape",
    "footprint.no_pin1": "footprint: pin1: no pad numbered 1",
    "footprint.not_in_altium": "verify: footprint sma-edge: copper not written to the .PcbLib (B.Cu x2, Edge.Cuts x1); draw it in "
                               "Altium or choose another footprint",
    "footprint.bom_disagrees": "footprint: chip size: MPN C0603X104K5RACTU is a 0603 C but the footprint is C_0402_1005Metric "
                               "(0402): the BOM's footprint and its part number name two sizes; fix the BOM line",
    "footprint.clockwise": "footprint: pin1: pads are numbered clockwise; KiCad and IPC number counter-clockwise from pin 1 (seen from the top)",
    "footprint.ball_rows": "footprint: bga: row letters and rows disagree at balls A1, B2",
    "footprint.silk_on_pad": "footprint: silk: a filled silkscreen shape covers pad 4",
    "footprint.silk_close": "footprint: silk: silkscreen is 0.050 mm from pad 2 (KLC: >= 0.2 mm, 0.1 mm on tiny parts)",
    "footprint.no_courtyard": "footprint: courtyard: no courtyard on F.CrtYd",
    "footprint.courtyard_small": "footprint: courtyard: courtyard does not enclose every pad and the body outline",
    "footprint.pad_outside": "footprint: courtyard: pad 7 sticks out of the courtyard outline",
    "footprint.courtyard_open": "footprint: courtyard: courtyard is not a closed outline",
    "footprint.not_a_number": "footprint: geometry: pad 3 has a position or size that is not a number (nan / inf)",
    "footprint.too_far": "footprint: geometry: pad 3 has a position or size over 1000 mm: no footprint is that big (a unit or a slipped digit?)",
    "footprint.other": "footprint: fab: something new",
    "height.missing": "height: no 3D height (no 3D body and no HEIGHT)",
    "height.out_of_range": "height: 3D height 2.10 mm outside 0.8-1.45 mm for ^SOT-23",
    "bom.unread_column": "verify: BOM line D6: the line has no part number, and the column 'Designation' holds 'SS0840WS', "
                         "where 'SS0840WS' reads like a part number: that column is not read; if it is the part's number, "
                         "put it in the MPN column (or name the column in [bom.columns]); if it is not, empty the cell",
    "bom.header_one_cell": "verify: BOM line C1: row 3 has 6 cells but the header has 1 (an unquoted comma?): its cells after "
                           "the comma are in the wrong columns; quote the cell or fix the row",
    "bom.row_shifted": "verify: BOM line C2: row 98 has 10 cells but the header has 8 (an unquoted comma?): its cells after "
                       "the comma are in the wrong columns; quote the cell or fix the row",
    "bom.described_differently": "verify: BOM lines L8 and L7 have no part number and are built as one part IND-1210-15u "
                                 "(same value and footprint), but are described differently ('15uH, 1210 Inductor' vs "
                                 "'Ferrite Bead, 1K@100MHz'): give them part numbers if they are two parts, or one "
                                 "description if they are one",
    "bom.lines_differ": "verify: BOM lines U1 and U2 are one part TPS62130ARGTR but differ (Value 'TPS62130 3.3V Buck' vs "
                        "'TPS62130 1.2V Buck'): fix the BOM so the lines agree, or give them their own MPNs",
    "bom.word_unread": "fields: Manufacturer Part Number is empty: the BOM line's Value 'UUD1H101MNL1GS' says "
                       "'UUD1H101MNL1GS', which is not read as part of a plain two-pad chip capacitor (value, tolerance, "
                       "rating, dielectric, size): with no part number the part is not released as a generic one; give its "
                       "part number, or take the word out if it is a plain chip",
    "bom.two_ratings": "fields: Manufacturer Part Number is empty: the BOM line says 16V in its description and 25V in the column 'Voltage': "
                       "with no part number the part is not released as a generic one; correct one of the two, or give its part number",
    "bom.not_plain_chip": "fields: Manufacturer Part Number is empty: the BOM line says 'Polarised' ('Capacitor (SMD "
                          "Polarised Electrolytic)'): a capacitor with a + side is not a generic chip of its value and "
                          "size; give its part number",
    "bom.one_of_lines": "verify: BOM line C39 is one of 11 lines with no part number built as one part CAP-TBD (same value and "
                        "footprint), and the BOM line's Value 'TBD' says the value is not decided; write the one it has",
    "bom.fix_line": "verify: BOM line R26: Value 3.8k but the part number RC0402FR-073K83L is 3.83k by its Yageo code: "
                    "check it against the BOM line",
    "fields.no_part_number": "fields: Manufacturer Part Number is empty",
    "fields.no_value": "fields: Value is empty: the part's Comment shows it ('=Value'), so the placed part would show no "
                       "value; add a Value column to the BOM or write the value in the description",
    "fields.fix_value": "fields: Value 'Cap' has no number, so it names no capacitance: write the value in the BOM",
    "fields.bad_name": "fields: name '10_µF_≥10_V' has characters Altium libraries can't store ('≥'); rename it: named "
                       "'10_µF__10_V' instead",
    "fields.empty_why": "fields: Tolerance is empty: the house rules ask for it",
    "fields.other": "fields: something new about a field",
    "fields.no_datasheet": "fields: no datasheet link",
    "fields.no_description": "fields: Description is empty",
    "bom.value_unclear": "fields: Manufacturer Part Number is empty: the BOM line's Value '10k, 22k' names more than one "
                         "value ('10k' and '22k'): one part has one value; write the one it has, or give each value its own line",
    "bom.designators": "verify: BOM line R1: designator R1 is on another line too, with the Value '22k' instead of '10k': one "
                       "of the two lines is wrong; fix the BOM",
    "bom.two_columns": "verify: BOM line R1: the BOM line's Value names more than one value: 'Old Value' says '10k' and 'New "
                       "Value' says '47k': leave the right one, or name its column in [bom.columns]",
    "bom.part_number_cell": "fields: Manufacturer Part Number: the part number cell says 'Tantalum', which is no part number and "
                            "more than the name of a plain capacitor; with no part number the part is not released as a generic "
                            "one; give its part number",
    "bom.name_of_several": "part number: the BOM line gives none, and its Value AMS1117 is the name of more than one part (KiCad has "
                           "AMS1117-1.5, AMS1117-1.8, AMS1117-2.5 too, one for each voltage): put the whole part number in the part number column",
    "librarian.other_part": "part number: the BOM line's description 'BSS138 N-channel MOSFET' names BSS138, another part than its number 2N7002: "
                            "check which of the two the line is, then fix the BOM line",
    "librarian.drawn_other": "part number: the BOM line was drawn with the symbol AMS1117-5.0, another part than its number AMS1117-3.3: 5 V, not 3.3 V: "
                             "check which of the two the line is",
    "librarian.drawn_kind": "part kind: the BOM line was drawn with the symbol C_Small, a capacitor's, but the part built is a resistor: check which part "
                            "the BOM line is",
    "librarian.designator_clash": "part kind: the designator Q1 is a transistor's but KiCad has the part number LM393DR in its library Comparator: "
                                  "check which part the BOM line is",
    "bom.connector_word": "fields: Manufacturer Part Number is empty: the Description cell of J2 says 'female', which the footprint's name does not",
    "bom.number_open": "fields: Manufacturer Part Number is empty: the Value says 'STM32G474RBTx': the x stands for what is left open "
                       "(another x is another part): put the whole part number in the part number column",
    "bom.number_in_value": "fields: Manufacturer Part Number is empty: the Value says 'LM358DR': if that is the part's number, "
                           "put it in the part number column",
    "fields.empty": "fields: Manufacturer is empty",
    "parity.copper": "parity: F.Cu copper extent: KiCad nothing more / Altium (-0.81, -0.105, 0.81, 1.525) (copper on one side only, "
                     "x0, y0, x1, y1 mm; 1.1154 mm2)",
    "parity.pad_count": "parity: footprint pad count: KiCad 8 / Altium 9",
    "parity.pad_missing": "parity: pad 3 missing: KiCad present / Altium missing (at (1, 2))",
    "parity.pin_pad": "parity: pin 4 pad: KiCad pad / Altium no pad (pin -> pad mapping differs)",
    "parity.symbol": "parity: pin 2 name: KiCad GND / Altium VCC",
    "parity.courtyard": "parity: courtyard extent: KiCad (-1, -1, 1, 1) / Altium (-1, -1, 1, 2) (x0, y0, x1, y1 mm)",
    "parity.model3d": "parity: 3D model presence: KiCad SOT-23.step / Altium none",
    "parity.loose_copper": "parity: pad 1 copper: KiCad one pad / Altium a piece that meets no pad (its shape does not reach its "
                           "anchor: no net there)",
    "parity.pad": "parity: pad 1 size/rotation: KiCad (1, 0.8, 0) / Altium (1, 0.9, 0) (w, h mm, rotation deg)",
    "parity.other": "parity: exposed pad paste: KiCad 4 windows 50% / Altium 1 windows 80%",
    "verify.datasheet_read": "verify: datasheet reader output (footprint, symbol): compare with https://x.example/a.pdf; "
                             "see datasheet/*.review.md (3 items flagged)",
    "verify.sim_pin_map": "verify: sim model BSS138: pin map not verified (by position)",
    "store.removed": "verify: this part came from the shared store, which ecadlib no longer has (removed on "
                     "2026-12-15), so nothing can check whether its record was withdrawn: build it again",
    "verify.other": "verify: something a person must look at",
    "crosscheck.disagree": "cross-check disagrees, nothing written: second read: pitch read 0.5, second read 0.65",
    "crosscheck.unchecked": "cross-check unchecked: second read: not checked (refused)",
    "crosscheck.drawing_disagree": "pinout drawing: disagreed: pin 2 is S in the drawing, D in the symbol",
    "datasheet.no_link": "datasheet: no datasheet URL known",
    "datasheet.no_key": "needs datasheet reader (no API key): https://x.example/a.pdf (BOM)",
    "datasheet.awaiting_search": "datasheet: waiting for your OK to read it with AI (after a web search for it)",
    "datasheet.awaiting_ok": "datasheet: waiting for your OK to read it with AI (https://x.example/a.pdf)",
    "datasheet.not_downloaded": "the PDF was not downloaded here (sent as a URL): its content was not validated locally",
    "crosscheck.agreeing_reads": "datasheet read: released on two agreeing reads by your assistant, not checked by a person: compare it with the datasheet when you can ([datasheet] agreeing_reads = \"hold\" waits for your look instead)",
    "crosscheck.tie_break": "cross-check agreed once a difference was set aside: package type read custom, other source connector: a word only, the pads are built as the read lists them; check it on the drawing",
    "datasheet.sibling": "the datasheet TPS62130RGTR.pdf was handed over by your assistant: check it is this part's datasheet: the "
                         "PDF's running header names TPS62140, not TPS62130RGTR: it is a sibling part's datasheet",
    "datasheet.handed_over": "the datasheet LTC4060EDHC.pdf was handed over by your assistant (from https://x.example/a.pdf): check it is this part's datasheet from the maker",
    "datasheet.assistant_link": "the datasheet link came from the BOM your assistant uploaded: check it is this part's "
                                "datasheet from the maker (https://x.example/a.pdf is not on the maker's or a distributor's site)",
    "datasheet.unnamed": "the PDF at https://x/a.pdf doesn't mention LTC4060EDHC (no other link gave a PDF): check it is this part's datasheet",
    "datasheet.searched": "datasheet found by a web search, billed to your API key (cost.jsonl: web search), because no "
                          "link gave a PDF: check it is this part's current datasheet; [datasheet] web_search = false "
                          "turns the search off",
    "datasheet.archived": "datasheet from the Internet Archive's copy of https://x/a.pdf saved 2022-04-13 (the link gave no PDF "
                          "here): the maker may have a newer revision; check the package drawing against the current datasheet",
    "datasheet.some_pages": "only some pages were sent (pages 1-4 of 40): check nothing was missed",
    "datasheet.pinout_file": "the pins came from the maker's pin-out file https://www.latticesemi.com/view_document?"
                             "document_id=49386 (sheet HX8K, column 'BG121'): check it is this part's pin-out",
    "datasheet.pinout_missing": "no pin-out file: the datasheet names few of the package's balls, and https://docs.altera."
                                "com/x: the file does not name EPM240",
    "datasheet.outline_doc": "the package drawing came from 98ASS23174W (https://www.nxp.com/docs/en/package-information/"
                             "98ASS23174W.pdf), appended from page 55: check it is this part's package",
    "datasheet.outline_missing": "the datasheet has no drawing of this package, only its document number: 98ASS23174W (named "
                                 "on page 2; save it as 98ASS23174W.pdf in your datasheet folder)",
    "datasheet.family_pdf": "datasheet from your folder: LTM4671.pdf in the datasheet folder (a family datasheet: the name is the "
                            "start of LTM4671IY#PBF); check it covers this part",
    "datasheet.nc_to_ground": "no-connect pins the datasheet orders connected to ground, named so: 5, 6",
    "datasheet.active_low_bar": "pin names the datasheet prints with a bar over them, marked active low: SHDN, CHRG",
    "datasheet.dip_holes": "DIP holes: the datasheet prints no hole size, so KiCad's DIP hole and pad (0.8 mm / 1.6 mm) were "
                           "used in place of the read's; check the maker's recommended hole",
    "datasheet.land_in_notes": "footprint: the datasheet read gives the maker's recommended land in its notes only "
                               '("Recommended land (page 11): pads 0.8 x 1.0, 6.5 mm between rows."); compare any '
                               "footprint used here with that land",
    "datasheet.maker_land_kept_standard": "maker land: the datasheet prints its own land, but a second read did not confirm "
                                          "it pad by pad (it gave no pad to compare); the standard land "
                                          "Package_TO_SOT_SMD:SOT-23 is used",
    "datasheet.maker_land_pins": "maker land: a second read of the datasheet disagrees on the pins (pin_names: read 1 A, "
                                 "3 K, second read 1 K, 3 A): check the symbol and the pads against the datasheet",
    "datasheet.not_this_part": "datasheet: a person confirms the PDF read is this part's (the datasheet does not seem to "
                               "name this part)",
    "datasheet.read_doubted": 'datasheet: the first datasheet read says of itself: "Pad sizes estimated from the body.": check '
                              "it is this part's package, pins and pads",
    "datasheet.land_drawing": "datasheet: the land drawing dimensions another land than the read's: pad width 3.0 (the read: 2.1)",
    "datasheet.assistant_read": "datasheet: a person compares this read with the PDF (your assistant read it, so its own "
                                "review is not an independent check)",
    "datasheet.maker_land_waiting": "maker land: waiting for your assistant's second read: Q1-check-abc (see READ_ME.md "
                                    "there); the maker's land replaces the standard land Package_TO_SOT_SMD:SOT-23 when "
                                    "that read agrees with it pad by pad",
    "datasheet.standard_land": "standard land: the datasheet read identified SOIC-8_3.9x4.9mm_P1.27mm (8 pins, pitch 1.27, body "
                               "3.9 x 4.9 -> SOIC-8_3.9x4.9mm_P1.27mm); the read left terminal_length blank, so the checked "
                               "standard land was used. Check the package code on the drawing is this one",
    "datasheet.dip_rescue": "standard land: KiCad's DIP-40_W15.24mm_Socket (40 pins, body 13.97 x 52.58); the datasheet "
                            "draws no outline of this DIP, only its body size; a plain DIP's land is fixed by its pin "
                            "count and rows. Check the part's rows (300 or 600 mil) and that it has no lead-form option",
    "datasheet.tab_stub_drawn": "verify: footprint: the drawing places lead 2, which TO-263-2 has no pad for: the BOM's "
                                "'TO-263-2' and the datasheet's two-lead name say it is the middle lead cut short under "
                                "the tab; check the part has no full middle lead (else its land needs a pad for lead 2)",
    "datasheet.other_maker": "the datasheet read is another maker's (https://x/a.pdf, the KiCad symbol's link): no link of "
                             "this part's own maker gave a PDF; its package can differ, check it against the maker's own datasheet",
    "datasheet.tab_stub_unnamed": "verify: footprint: lead 2, on the tab's net, was taken as the middle lead cut short "
                                  "under the tab on the BOM's 'TO-252-2' and the drawing's 2 leads alone (the datasheet's "
                                  "own words do not name that package, as TO-263AB or \"2 Leads + Tab\" would); check "
                                  "the part has no full middle lead (else its land needs a pad for lead 2)",
    "datasheet.bridge_land": "footprint: the datasheet prints no hole or pad size for its KBU case, so KiCad's "
                             "Diode_Bridge_Vishay_KBU land was used (1.4 mm holes, 2.8 mm pads) and the pins were "
                             "numbered as KiCad numbers the case (+ 1, - 4); check the holes and pads against the "
                             "maker's recommendation",
    "datasheet.cut_pads": "footprint: the maker's land (page 1) cuts a circle of R 1.8 mm about its centre out of both pads; the pads "
                          "were built with it (custom pads in KiCad, regions in Altium)",
    "datasheet.rule_sized_pads": "footprint: the datasheet prints the holes but no pad size, so the pads were "
                                 "sized by KiCad's connector rule (the hole plus 0.5 mm of copper around it, narrower "
                                 "where the pins are close); check them against the maker's recommended land",
    "datasheet.tht_copper_unread": "footprint: the datasheet prints the hole but no pad size for pin pads 1, 2, 3; "
                                   "KiCad's connector rule (the hole plus 0.5 mm of copper) is KiCad's own land only for "
                                   "the pins of a pin header in rows at 2.5 mm or less whose holes are the drill the read "
                                   "gives, so these pads would be a guess at the maker's land: draw them from the maker's "
                                   "recommended land, or pick a footprint",
    "datasheet.joined_land": "joined_pins: pins 5,6,7,8 and the exposed pad are one pad on the maker's land; that merged "
                             "pad is built, not the standard table's separate pads, so the footprint matches the symbol's "
                             "one pin for it",
    "datasheet.sides_unlike_standard": "pin sides: the read's pins per side differ from the standard package "
                                       "QFN-16-1EP_4x4mm_P0.65mm's rows, so its land would put pads where the part has "
                                       "none (check pin_sides against the pin figure)",
    "datasheet.tab_joined": "tab: the datasheet numbers the tab 3, on pin 1's net; the land numbers it 1, so the symbol has "
                            "no pin 3 (check the pin table)",
    "datasheet.tab_cut_lead": "tab: the datasheet numbers the tab 4, and lead 2 is cut (N.C.); the land numbers the tab 2, "
                              "so it was numbered 4 (check the pin table)",
    "datasheet.tab_cut_pin": "symbol: pin 2 (N.C., the cut lead) left out: it has no lead and no pad",
    "datasheet.fuse_symbol": "symbol: the generic Polyfuse symbol (the datasheet numbers no pins, as a resettable fuse has "
                             "none to name: the BOM's designator and the part search both call the part a resettable "
                             "fuse, and the land is two separate pads, 1 and 2, right either way round)",
    "datasheet.fuse_pads_numbered": "pad numbers: the drawing numbers neither pad of this two-pad part, and a fuse has no "
                                    "polarity (the BOM's designator and the part search both call it a fuse): numbered 1 "
                                    "and 2 from the left; either way round is the same part",
    "symbol.unknown_pin_type": "symbol: pin type not known, drawn passive: pin 3 'analog'",
    "symbol.ball_placeholders": "symbol: pins missing ['A1', 'A2', 'A3'] ... (balls of the 10 x 10 grid with no symbol "
                                "pin; 100 of them named only with their own ball number, as ball A1 'A1': a placeholder, "
                                "not a name)",
    "datasheet.read_held": "datasheet: failed (DatasheetError: no footprint: the datasheet read left drill unresolved)",
    "datasheet.private_link": "datasheet: failed (DatasheetError: no datasheet link gave a PDF: https://10.0.0.5/ds.pdf: HTTP 403; "
                              "not given to the AI service to fetch: 10.0.0.5 is a private network's address; download it by hand "
                              "into a folder and set [datasheet] folder)",
    "datasheet.failed": "datasheet reader: failed (HTTP 500)",
    "librarian.lcsc_mismatch": "LCSC C123 is BSS84, not BSS138: fix the BOM's LCSC number",
    "librarian.footprint_guess": "footprint SOT-23 chosen by name: compare with the datasheet land pattern",
    "librarian.line_size_clash": "verify: footprint: the land built is PinHeader_1x03_P2.54mm_Vertical (2.54 mm pitch) but the "
                                 "BOM line says 2.45 mm pitch ('1x3 2.45mm Pitch Pin Header (Male)'): check which part the "
                                 "line is",
    "librarian.other_series_land": "verify: footprint: the land built is L_Sunlord_SWPA4030S, made for the SWPA4030S series, "
                                   "but the part number YNR4030-221M is not of that series: compare with the datasheet land "
                                   "pattern",
    "librarian.sister_land": "footprint: Package_SO:TSSOP-8_3x3mm_P0.65mm is KiCad's land for PCA9306DP (SOT505-1), but the "
                             "datasheet lists PCA9306DP1,125 as SOT505-2, another package (page 3 of "
                             "https://www.nxp.com/docs/en/data-sheet/PCA9306.pdf): use the land of SOT505-2",
    "librarian.symbol_pins": "symbol MCU_ST_STM32G0:STM32G0B1KETxN differs from the maker's pin table (page 52 of "
                             "https://www.st.com/resource/en/datasheet/stm32g0b1ke.pdf): pin 20 is VDD in the symbol and "
                             "VDDIO2 in the datasheet: check the pins against the datasheet",
    "librarian.symbol_hidden": "symbol MCU_ST_STM32G0:STM32G070RBTx hides pin 37 (NC/PA9), pin 42 (NC/PA10) as not connected, "
                               "though its name is a port pin's: check the pins against the datasheet",
    "librarian.symbol_match": "symbol Q_NMOS_GSD matched by the BOM's value",
    "librarian.other_makers_land": "footprint Diode_SMD:D_SMA: KiCad's symbol is Vishay's part, and digikey gives onsemi's "
                                   "SS34 as 'DO-214AB, SMC': compare with the datasheet",
    "librarian.diode_series_land": "footprint Diode_SMD:D_SMA: KiCad draws Diode:SS35 and its whole series on this one "
                                   "land; makers put such diodes in SMA, SMB or SMC packages, and no part search case "
                                   "for SS35 confirms it: compare with the datasheet",
    "librarian.bom_vs_symbol_footprint": "footprint: the BOM names QFN-48-1EP_7x7mm but the symbol's Footprint property is "
                                         "LQFP-48_7x7mm: check which package the part has",
    "librarian.leads_clash": "footprint: the land built is SOIC-8_3.9x4.9mm_P1.27mm (8 pins) but the BOM line says 14 pins ('Pins: 14'): check which "
                             "part the line is",
    "librarian.chip_size_clash": "footprint: the land built is 0402 (C_0402_1005Metric) but the BOM description says 0603 "
                                 "('CAP CER 0.1UF 50V X7R 0603'): check which size the part is",
    "librarian.size_code_clash": "footprint: the land built is 0402 (R_0402_1005Metric) but the part number NCP18XH103F03RB "
                                 "is an 0603: check which size the part is",
    "librarian.not_two_pads": "footprint: the land built is R_2512_6332Metric but the part search package names a part that is "
                              "not the plain two-pad one ('Number of Terminations: 4'): check which package the part has",
    "librarian.source_package_clash": "footprint: the land built is SOT-23-5 but the part search package names SC-70-5 "
                                      "('SC-70-5'): check which package the part has",
    "bom.default_not_written": "default not written: Voltage Rating '50V' ([parameters.defaults]), because 'CAP CER 0.1UF 16V X7R 0402' names another value",
    "librarian.own_land_no_land": "footprint: your own footprint MYSO was not compared with a standard package: the BOM description names one "
                                  "('IC THING 8VSSOP'), but ecadlib has no land of it that yours (9 pads at 0.5 mm pitch, 2.80 x 1.50 mm "
                                  "between the outer ones) can be compared with",
    "librarian.own_land_not_compared": "footprint: your own footprint MYCONN was not compared with a standard package: neither the "
                                       "BOM line, the part search nor the part number names one that ecadlib has a land for",
    "librarian.pins_other_maker": "pins: KiCad drew 2N7002 after onsemi's part and this one is Nexperia's: nothing compared their pin "
                                  "order, which makers of one number nearly always share",
    "librarian.own_direction_unchecked": "footprint: the direction was not checked: your own symbol calls pin 1 A and pin 2 K, and your "
                                         "own footprint MY_SMA shows no mark of either end that ecadlib can read",
    "librarian.read_land_clash": "footprint: the land built is MSOP-8_3x3mm_P0.65mm but this part's datasheet read gives "
                                 "a 1.27 mm pitch (the land's is 0.65 mm): check which package the part has",
    "librarian.edit_left_open": "verify: footprint: this read still fails a check the saved footprint edit does not settle: "
                                "self-check: name VQFN-16 says exposed pad, none was read, and the pin table lists pin 17 for "
                                "it: the part would be built without its exposed pad: compare the land with the datasheet",
    "librarian.kicad_land_waits": "verify: footprint: KiCad's SOT-23 is not yet compared with the maker's drawing: waiting "
                                  "for your assistant to read the package drawing: pads-x",
    "librarian.kicad_land_differs": "verify: footprint: KiCad's WSON-6-1EP_2x2mm_P0.65mm_EP1x1.6mm does not fit the maker's "
                                    "drawing (datasheet page 31): the drawing shows 6 pads, the footprint has 7",
    "librarian.package_unconfirmed_searched": "verify: package: only this BOM says which package SS34FA has (its footprint "
                                              "'SMC'; land built: standard:Diode_SMD:D_SMC) and the part search's "
                                              "listing does not name this package ('DO-221AC, SMA Flat Leads'): compare "
                                              "the land with the datasheet and release the part yourself, or fix the "
                                              "BOM line",
    "librarian.package_unconfirmed": "verify: package: only this BOM says which package B130LAW-7-F has (its footprint "
                                     "'SOD-323'; land built: standard:Diode_SMD:D_SOD-323) and no part search has confirmed it: add a "
                                     "free DigiKey or Mouser key (docs/part-lookup-keys.md) and run again so ecadlib "
                                     "can confirm it, or compare the land with the datasheet and release the part "
                                     "yourself",
    "librarian.replaced_symbol_land": "verify: package: the land built (kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm) is the one of "
                                      "Regulator_Test:TPS1234DSG, a near match of TPS1234DSGQ that somebody replaced by another symbol, and "
                                      "nothing else says which package TPS1234DSGQ has: pick its footprint too, or compare the land with the "
                                      "datasheet and release the part yourself",
    "librarian.symbol_contradicts_itself": "verify: package: KiCad's symbol MCU_Texas_MSP430:MSP430G2231IN14 names the footprint TSSOP-14_4.4x5mm_P0.65mm, but its own "
                                           "description names a 14-pin DIP outline, and nothing else says which of the two MSP430G2231IN14 comes in (land built: "
                                           "kicad:Package_SO:TSSOP-14_4.4x5mm_P0.65mm): check which package the part has",
    "librarian.picked_symbol_land": "verify: footprint: the symbol picked (Regulator_Test:TPS1234DGK) is drawn for MSOP-8_3x3mm_P0.65mm but the land built is "
                                    "SOIC-8_3.9x4.9mm_P1.27mm: check which package the part has",
    "librarian.package_not_plain": "verify: package: the part search's listing of KSP2222ATA says formed ('TO-226-3, "
                                   "TO-92-3 (TO-226AA) (Formed Leads)'), which is not the land built "
                                   "(standard:Package_TO_SOT_THT:TO-92_Inline): compare the land with the datasheet, "
                                   "then pick the right footprint or release the part yourself",
    "librarian.land_kind_clash": "footprint: the part is filed under Capacitors but the land built is R_0402_1005Metric, "
                                 "another kind's land: check which part the BOM line is",
    "librarian.value_prefix": "value: Value 10k is spelled with a resistance prefix but the part is filed under "
                              "Capacitors: check which part the BOM line is",
    "librarian.value_clash": "value: Value 43k but the BOM description 'RES 430 OHM 1% 0402' names another value: one of "
                             "the two is a slip; check which value the part is",
    "librarian.kind_word_clash": "part kind: filed under Resistors but the BOM description 'Capacitor 10k' names a "
                                 "capacitor: check which part the BOM line is",
    "librarian.symbol_kind_clash": "part kind: the symbol drawn is an inductor's but the part search description 'VARISTOR "
                                   "25V 120A 0805' names a varistor: check which part the BOM line is",
    "librarian.words_clash": "part kind: the BOM line says PNP but the part search description 'TRANS NPN 40V 0.2A SOT23-3' says NPN: "
                             "check the part number",
    "librarian.chip_other_package": "footprint: the land built is R_0603_1608Metric but the BOM footprint says 'SOT-89': check which "
                                    "package the part has",
    "librarian.check_failed": "check: the value check could not read this line (TypeError): check the part by hand",
    "librarian.edit_other_read": "footprint edit: the one saved by hand (rename 1=2 2=1; pat <pat@x.example>, 2026-12-22T09:55:33) "
        "was made on another read of the datasheet (pad 1 was at 2, 0 mm and is at -2, 0 mm now), so it is not used and the land is "
        "built as read: compare it with the datasheet, then make the edit again or drop it (ecadlib fp-edit)",
    "datasheet.no_bom_line": "check: this plan does not keep the part's BOM line (an older ecadlib made it, or the part number was changed since), so the checks "
                             "against it were not run: run the BOM again (the read is kept, it costs nothing)",
    "librarian.edits_unreadable": "check: /w/librarian/bom/footprint_edits.json cannot be read (it is not whole JSON), so "
                                  "the footprint edits made by hand are not known and nothing is saved over it. Put "
                                  "back a good copy, or move the file away to start with no edits",
    "mpn_decode.line_clash": "BOM line Q1: Value SI2318CDS and the part number AO3400A name two different parts: check which "
                             "of the two the line is, then fix the BOM line",
    "librarian.value_unchecked": "value not checked against the part number: nothing the tool reads says which value "
                                 "885012205018 is",
    "mpn_decode.two_makers": "Value LM7805 and the part number L7805CV are numbers of two makers for a similar part",
    "librarian.lcsc_unread": "LCSC number C25804 not compared with the BOM line: no part search said which part it is",
    "librarian.rating_clash": "rating: Value '10uF 50V' asks for 50 V but the part search's part (CAP CER 10UF 6.3V X5R "
                              "0805) is 6.3 V: the part is worse than the line asks for; fix the BOM line",
    "librarian.size_power": "rating: Value '10k 5W' asks for 5 W but the best chip resistor of its size 0603 is 0.4 W: the part is "
                            "worse than the line asks for; fix the BOM line",
    "librarian.asks_more": "rating: the BOM line asks for 60 V but the part search description 'MOSFET N-CH 30V 5.7A SOT23-3L' says 30 V: the "
                           "part is worse than the line asks for; fix the BOM line",
    "librarian.maker_clash": "maker: the BOM names Rohm but the part search lists onsemi for this part number: check "
                             "whose part it is",
    "librarian.whose_part": "maker: the part search lists UMW for SN65HVD230DR but its letters 'DR' are Texas Instruments's: check "
                            "whose part it is",
    "librarian.thermistor_type": "thermistor: NTC or PTC is not said by the line, its part number or the part search; "
                                 "write it in the description",
    "librarian.sensor_kind": "part kind: the line's words, part number NTCS0603E3103FMT or part search say both thermistor "
                             "and varistor: check which part it is",
    "librarian.variant_alternate": "variant alternate part MCP6002T-I/MS: footprint SOIC-8_3.9x4.9mm is the base part's (an "
                                   "Altium variant names no footprint for its alternate): check MCP6002T-I/MS comes in "
                                   "that package, or give the alternate its own footprint",
    "librarian.assistant_pick": "your assistant picked the footprint kicad:Package_SO:SOIC-8_3.9x4.9mm_P1.27mm, no person has: compare it with the datasheet",
    "librarian.easyeda": "EasyEDA C8734 conversion: check pads and pins against the datasheet (native converter, format assumed)",
    "librarian.read_lead_no_pad": "footprint: the land built has no pad 9, a lead the datasheet's read lists: check the "
                                  "package against the datasheet",
    "librarian.check_error": "symbol from kicad: an error stopped its checks (TypeError): compare with the datasheet",
    "librarian.family_pinout": "symbol pinout AMS1117 from the AMS1117-3.3 family table (ecadlib.stdparts): check pins 1-3 against the datasheet",
    "librarian.value_two_ways": "verify: value 4,700pF reads two ways: 4.7pF or 4700pF; write it without the comma",
    "approval.waiting": "awaiting approval: 1 approval from role librarian",
    "approval.changed": "changed since the release check: run release-check again",
    "change.bom_edited": "verify: change: the BOM line changed (SOT-23 -> SOT-323) and this run could not build the part "
                         "again (no symbol): read its datasheet, or put the BOM line back; released r1 is the old line's part",
    "change.line_waits": "change control: the BOM line changed (SOT-23 -> SOT-323) and released r1 is the old line's part: "
                         "approve the change built from the new line, or reject it to keep r1 for that line; a person approves "
                         "it (ecadlib part show out/plan.json AO3401A)",
    "change.held": "change control: new part with the MPN of released RES-0603-10k r1 (pad 1 moved 0.2 mm in x); a person "
                   "approves it: ecadlib part show",
    "dedupe.duplicate": "duplicate of R_10k_0603 (dedupe)",
    "plan.old_status": "old status: existing",
    "proof.doubt": "proof doubt: the pin 1 mark is on the other side",
    "proof.skipped": "proof skipped: ANTHROPIC_API_KEY is not set",
    "proof.finding": "proof: pad 1 width",
    "other": "something nobody wrote a sentence for",
}


def test_every_code_has_text_and_fix():
    for code, (text, fix, _) in M.CODES.items():
        assert text and fix, code
        assert fix.rstrip().endswith("."), (code, fix)
        assert text.rstrip("]").endswith((".", "}")), (code, text)


def test_every_code_has_an_example_that_explains_to_it():
    assert set(EXAMPLES) == set(M.CODES), set(M.CODES) ^ set(EXAMPLES)
    for code, raw in EXAMPLES.items():
        e = M.explain(raw)
        assert e["code"] == code, (code, raw, e)
        assert "?" not in e["text"] and "{" not in e["text"] and "[" not in e["text"], e
        assert not M.leaks(e["text"]) and not M.leaks(e["fix"]), e


def test_no_template_writes_brackets_of_its_own():
    """fill() keeps or drops each [...] by the {values} in it, and never prints the brackets: "put the PDF in your
    [datasheet] folder" came out as "your datasheet folder". So a bracket group in a template always holds a value."""
    for code, (text, fix) in [(c, v[:2]) for c, v in M.CODES.items()] + list(M.ERRORS.items()):
        for t in (text, fix):
            bare = [g for g in re.findall(r"\[([^\[\]]*)\]", t) if not re.search(r"{\w+}", g)]
            assert not bare, (code, bare)
    fix = M.explain(EXAMPLES["datasheet.no_link"])["fix"]
    assert fix == ("Add the datasheet link to the BOM line, save the PDF as MPN.pdf in your datasheet folder (set "
                   "`folder` under datasheet in ecadlib.toml), or pick a footprint by hand."), fix
    fix = M.explain(EXAMPLES["files.datasheet_refused"])["fix"]
    assert "save it as LTM4671.pdf in your datasheet folder (datasheets) and run again; or read it alone with ecadlib " \
           "datasheet FILE.pdf --part LTM4671; or pick" in fix, fix


REFUSED = ("files: datasheet download refused by www.analog.com (reset the connection): the maker's site likely blocks "
           "automated downloads; ")
URL = "https://www.analog.com/ltm4671.pdf"


def test_every_refused_download_line_explains_in_full():
    """Each way datasheet.refused_line writes its advice (folder set, not set, missing; a file there that is no PDF;
    an MPN with spaces or a '/'), and the lines of earlier versions kept in plans, come out whole: the file name and
    the --part value as written, nothing unfilled."""
    alone = " (or read it alone with `ecadlib datasheet FILE.pdf --part {}`)"
    tail = "; or read it alone with ecadlib datasheet FILE.pdf --part {}; or pick a footprint by hand."
    cases = [
        (f"download {URL} in a browser, save it as LTM4671.pdf in your [datasheet] folder (ds) and run again" + alone.format("LTM4671"),
         "files.datasheet_refused", f"Download the PDF in a browser ({URL}), save it as LTM4671.pdf in your datasheet folder "
                                    "(ds) and run again" + tail.format("LTM4671")),
        (f"download {URL} in a browser, set folder under [datasheet] in ecadlib.toml to a folder, save it there as "
         "DSPART1 REV A.pdf and run again" + alone.format('"DSPART1 REV A"'),
         "files.datasheet_refused", f"Download the PDF in a browser ({URL}), set `folder` under datasheet in ecadlib.toml to "
                                    "a folder, save it there as DSPART1 REV A.pdf and run again" + tail.format('"DSPART1 REV A"')),
        ("your [datasheet] folder (datasheetz) does not exist: fix folder under [datasheet] in ecadlib.toml, then download "
         f"{URL} in a browser, save it there as LM1117MPX-3.3-NOPB.pdf and run again" + alone.format("LM1117MPX-3.3/NOPB"),
         "files.datasheet_refused", "Your datasheet folder (datasheetz) does not exist: fix `folder` under datasheet in "
                                    f"ecadlib.toml, then download the PDF in a browser ({URL}), save it there as "
                                    "LM1117MPX-3.3-NOPB.pdf and run again" + tail.format("LM1117MPX-3.3/NOPB")),
        ("your [datasheet] folder (ds) cannot be read (PermissionError): fix folder under [datasheet] in ecadlib.toml, then "
         f"download {URL} in a browser, save it there as LTM4671.pdf and run again" + alone.format("LTM4671"),
         "files.datasheet_refused", "Your datasheet folder (ds) cannot be read (PermissionError): fix `folder` under "
                                    f"datasheet in ecadlib.toml, then download the PDF in a browser ({URL}), save it there "
                                    "as LTM4671.pdf and run again" + tail.format("LTM4671")),
        ("DSPART1 REV A.pdf in your [datasheet] folder cannot be read (PermissionError): replace it with the PDF: download "
         f"{URL} in a browser, save it as DSPART1 REV A.pdf and run again" + alone.format('"DSPART1 REV A"'),
         "files.datasheet_not_pdf", f"Replace DSPART1 REV A.pdf with the PDF: download it in a browser ({URL}), save it as "
                                    "DSPART1 REV A.pdf and run again" + tail.format('"DSPART1 REV A"')),
        # written by earlier versions, still in plans: the folder's way with the part's own name
        (f"download {URL} in a browser, save it as LTM4671.pdf in your [datasheet] folder and run again" + alone.format("LTM4671"),
         "files.datasheet_refused", f"Download the PDF in a browser ({URL}), save it as LTM4671.pdf in your datasheet folder "
                                    "(set `folder` under datasheet in ecadlib.toml) and run again" + tail.format("LTM4671")),
        (f"download {URL} in a browser and read it with `ecadlib datasheet FILE.pdf --part LM1117MPX-3.3/NOPB`",
         "files.datasheet_refused", f"Download the PDF in a browser ({URL}), save it as LM1117MPX-3.3-NOPB.pdf in your "
                                    "datasheet folder (set `folder` under datasheet in ecadlib.toml) and run again"
                                    + tail.format("LM1117MPX-3.3/NOPB")),
    ]
    for raw, code, fix in cases:
        e = M.explain(REFUSED + raw)
        assert (e["code"], e["fix"]) == (code, fix), (raw, e)
        assert not re.search(r"[{}\[\]?]", e["text"] + e["fix"]) and not M.leaks(e["text"] + e["fix"]), e
    e = M.explain(REFUSED.rstrip("; "))                             # nothing after the cause: still a whole sentence
    assert e["code"] == "files.datasheet_refused" and "?" not in e["fix"] and "{" not in e["fix"], e


def test_a_line_with_no_link_keeps_what_is_wrong_with_the_folder():
    """A BOM line with no link, and a [datasheet] folder that gave nothing for it (not there, no access, the part's
    file no PDF): the shown sentence says so, by the folder's name."""
    no_link = "No datasheet link is known, so the datasheet could not be read"
    for raw, said in (("datasheet: no datasheet URL known; your [datasheet] folder (datasheetz) does not exist",
                       ", and your datasheet folder (datasheetz) does not exist."),
                      ("datasheet: no datasheet URL known; your [datasheet] folder (ds) cannot be read (PermissionError)",
                       ", and your datasheet folder (ds) cannot be read (PermissionError)."),
                      ("datasheet: failed (DatasheetError: no datasheet URL known and DSPART1.pdf in your [datasheet] folder "
                       "is not a PDF (a web page saved as .pdf?): replace it with the PDF)",
                       ", and DSPART1.pdf in your datasheet folder is not a PDF."),
                      ("datasheet: no datasheet URL known", ".")):
        e = M.explain(raw)
        assert e["code"] == "datasheet.no_link" and e["text"] == no_link + said, (raw, e)
        assert not re.search(r"[{}\[\]?]", e["text"] + e["fix"]), e


def test_a_folder_file_with_spaces_in_its_name_is_named_whole():
    for name in ("BAT54S (1).pdf", "BAT54S datasheet.pdf", "BAT54S.PDF"):
        e = M.explain(f"verify: datasheet from your folder: {name} in the datasheet folder (named for another part "
                      "number that starts with BAT54); check it covers this part")
        assert e["code"] == "datasheet.family_pdf" and e["text"].endswith(f"({name})."), (name, e)


def test_held_fills_values_and_drops_optional_parts():
    t, f = M.held("crosscheck.disagree", field="pin pitch", first=0.5, second=0.65, page=34)
    assert t == "The two datasheet reads disagree on pin pitch (0.5 mm vs 0.65 mm); nothing was written to the library.", t
    assert f == "Check the datasheet (page 34) and pick one, or release anyway.", f
    t, f = M.held("crosscheck.disagree", field="pin count", first=8, second=10, other="table")
    assert t.startswith("The datasheet read and the standard package table disagree on pin count (8 vs 10)"), t
    assert f == "Check the datasheet and pick one, or release anyway.", f
    assert M.held("footprint.overlap", a="1", b="2")[0] == "Pads 1 and 2 overlap."
    assert M.held("height.out_of_range", h=2.1, lo=0.8, hi=1.45)[0] == \
        "The 3D height is 2.1 mm, outside the usual 0.8-1.45 mm for this package."
    try:
        M.held("no.such.code")
        assert False, "unknown codes must raise"
    except KeyError:
        pass


def test_override_notes_and_cleaning():
    e = M.explain("files: no symbol model (.SchLib) (cannot be overridden)")
    assert e["code"] == "files.no_symbol" and e["note"] == "This one cannot be released anyway.", e
    e = M.explain("height: no 3D height (no 3D body and no HEIGHT) (not covered by --allow)")
    assert e["code"] == "height.missing" and "released anyway" in e["note"], e
    assert M.explain(EXAMPLES["files.missing"])["text"] == "The footprint file is missing."
    e = M.explain("weird thing at /home/someone/ws/x/plan.json (ecadlib.stdparts)")
    assert e["code"] == "other" and "/home" not in e["text"] and "ecadlib." not in e["text"], e
    assert M.clean("see https://x.example/a/b.pdf") == "see https://x.example/a/b.pdf"       # URLs stay
    assert M.clean(r"wrote C:\Users\me\lib\X.PcbLib") == "wrote X.PcbLib"
    assert len(M.explain_all(["pins: footprint has no pads", "pins: footprint has no pads (not covered by --allow)"])) == 1


def test_words_and_counts():
    assert M.status_word("awaiting_approval") == "waiting for sign-off"
    assert M.status_word("something_new") == "something new"
    assert M.counts(["ready"] * 6 + ["held"] * 2) == "6 ready, 2 held"
    assert M.counts({"held": 1, "ready": 0, "awaiting_approval": 3}) == "1 held, 3 waiting for sign-off"
    assert M.counts([]) == "nothing yet"
    assert M.plural(1, "pin") == "1 pin" and M.plural(3, "pin") == "3 pins"


def test_errors_are_two_plain_lines():
    for code in M.ERRORS:
        t, f = M.error(code, what="The BOM", name="bom.csv", host="gitlab.com", why="bad")
        assert t and f and "\n" not in t + f and "?" not in t, (code, t, f)
    t, f = M.friendly_error(FileNotFoundError(2, "No such file", "/srv/secret/ws/bom.csv"))
    assert t == "A file was not found: bom.csv." and "/srv" not in t + f, t
    t, f = M.friendly_error(RuntimeError("boom at /srv/secret/x.py"))
    assert "/srv" not in t and "--debug" in f, (t, f)
    assert "/x" not in M.friendly_error(PermissionError(13, "denied", "/x/y"))[0]


# ---------------------------------------------------------------- nothing new without a sentence
def _src(name):
    return (ROOT / name).read_text(encoding="utf-8")


def test_every_release_check_rule_has_codes():
    rules = set(re.findall(r'\badd\("(\w+)",', _src("release_check.py")))
    assert rules >= {"files", "pins", "footprint", "height", "fields", "verify"}, rules
    rules |= {"parity"}                                   # added through add("parity", d["msg"])
    prefixes = {c.split(".")[0] for c in M.CODES}
    assert rules <= prefixes, f"release-check rules without a messages.CODES entry: {rules - prefixes}"


def test_every_footprint_check_error_has_a_specific_code():
    """Every error-level message footprint_check can write maps to a specific code (not footprint.other)."""
    src = _src("footprint_check.py")
    errs = re.findall(r'add\("error"(?: if [^,]+ else "warning")?, "(\w+)", f?"([^"]+)"', src)
    assert len(errs) >= 8, errs
    for rule, msg in errs:
        sample = re.sub(r"{[^}]*}", "1", msg).replace("1 mm", "0.1 mm")
        code = M.explain(f"footprint: {rule}: {sample}")["code"]
        assert code.startswith("footprint.") and code != "footprint.other", (rule, msg, code)
    # the copper-gap message is assembled from pieces
    assert M.explain("footprint: copper: pads 2-4 are 0.120 mm from pad 1 (< 0.1 mm)")["code"] == "footprint.pad_gap"


def test_every_parity_field_has_a_specific_code():
    src = _src("parity.py")
    found = re.findall(r'_d\(out, [^,]+, (f?"[^"]*"|\w+), "([^"]+)"', src)
    assert len(found) >= 20, found
    for what, field in found:
        w = {"what": "pad 1"}.get(what, what.strip('f"').replace("{wk}", "paste").replace("{p['num'] or '(unnumbered)'}", "1")
                                                      .replace("{n}", "1"))
        raw = f"parity: {w} {field}: KiCad 1 / Altium 2"
        e = M.explain(raw)
        assert e["code"].startswith("parity."), (raw, e)
        assert "?" not in e["text"], (raw, e)


NOTE_SITES = {   # file -> number of places that append a review / verify note (each has an EXAMPLES entry above)
    "librarian.py": 67, "datasheet.py": 16,
}


def test_new_review_notes_need_a_sentence():
    """Adding a place that writes a review or verify note fails here until messages.CODES has a sentence for it
    (add a pattern + an EXAMPLES line, then bump the count)."""
    for name, n in NOTE_SITES.items():
        src = _src(name)
        got = len(re.findall(r'\["(?:review|verify|needs_review)"\]\.append\(', src))
        assert got == n, f"{name}: {got} review/verify note sites, expected {n}: give the new one a messages.CODES entry"
