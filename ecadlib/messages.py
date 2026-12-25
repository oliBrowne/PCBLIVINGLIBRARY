"""Every sentence a person reads about a part's state, in one place (the shared voice: docs/ui-voice.md).

The tiny API front ends call (web UI, terminal, reports, Altium menu, KiCad plugin, MCP):

    held(code, **values) -> (text, fix)      # a reason code -> one plain sentence and the next step
    explain(reason)      -> {code, text, fix, note, raw}
                                              # any hold reason / review line already in a plan -> the same
    error(code, **values) -> (text, fix)     # an error: what went wrong, how to fix it
    friendly_error(exc)  -> (text, fix)       # an exception -> the same, without a traceback or a server path
    status_word(status)  -> "ready" | "held" | "waiting for sign-off" | ...
    counts(statuses)     -> "6 ready, 2 held"
    clean(text)          -> text without absolute paths or internal module names

Plans keep their machine strings (`hold_reasons`: "pins: symbol pins without a pad: 5-8"), so --json output and
plan.json never change; front ends show explain(reason)["text"] / ["fix"] and keep the code alongside.

Templates: {name} is a value; [ ... {name} ... ] is an optional part, left out when any value in it is missing.
A code with no table entry raises KeyError in held(); tests/test_messages.py fails when a release-check rule, a
footprint-check rule or a parity field has no entry here."""
import re

# ---------------------------------------------------------------- the words
STATUS = {"ready": "ready", "held": "held", "awaiting_approval": "waiting for sign-off", "duplicate": "duplicate",
          "pass": "ready", "allowed": "released anyway", "rejected": "rejected", "failed": "failed", "pending": "waiting",
          "match": "KiCad and Altium match", "mismatch": "KiCad and Altium differ"}
ORDER = ("ready", "released anyway", "held", "waiting for sign-off", "duplicate")


def status_word(status):
    """A plan status -> the word people see (unknown statuses: underscores become spaces)."""
    s = str(status or "").strip()
    return STATUS.get(s, s.replace("_", " "))


def counts(statuses, order=ORDER):
    """Iterable of statuses (or {status: n}) -> "6 ready, 2 held, 1 waiting for sign-off" (zero counts left out;
    "nothing yet" when empty)."""
    n = {}
    items = statuses.items() if isinstance(statuses, dict) else ((s, 1) for s in statuses)
    for s, k in items:
        w = status_word(s)
        n[w] = n.get(w, 0) + int(k)
    keys = [w for w in order if n.get(w)] + sorted(w for w in n if w not in order and n[w])
    return ", ".join(f"{n[w]} {w}" for w in keys) or "nothing yet"


SOURCES = {"kicad": "KiCad library", "local": "your library", "easyeda": "EasyEDA", "standard": "standard parts",
           "datasheet": "datasheet reader", "resolve": "picked by a person", "spec": "package spec",
           "generated": "footprint generator"}


def source_word(src):
    """"kicad:Package_TO_SOT_SMD:SOT-23" -> "KiCad library (SOT-23)"; "datasheet:https://..." -> "datasheet reader";
    empty -> "none"."""
    s = str(src or "").strip()
    if not s:
        return "none"
    kind, _, rest = s.partition(":")
    word = SOURCES.get(kind)
    if not word:
        return clean(s)
    name = "" if kind == "datasheet" or "://" in rest else rest.split(":")[-1]
    return f"{word} ({name})" if name else word


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


# ---------------------------------------------------------------- held reasons
# code -> (text, fix, patterns). patterns: regexes matched (re.search) against a raw reason (release-check
# "rule: message", librarian review lines, cross-check summaries); their named groups are the values.
_PART = r"(?:.*?--part (?P<part>'[^']*'(?:\"'\"'[^']*')*|\"[^\"]+\"|[^`\s]+))?"   # a --part value, quoted as part_arg quotes it
_CELL = r"(?:'(?:[^'\\]|\\.)*'|\"(?:[^\"\\]|\\.)*\")"      # a BOM cell as repr() quotes it
_LINE = r"^verify: BOM lines? (?P<refs>.+?)"
# what a line check says of another line of the part (librarian._of_line): that check's own sentence, with the line named
_OF_LINE = re.compile(_LINE + r": (?P<said>.+)$", re.S)
# a line with no part number the tool does not take for a plain chip: the release check's field reason, or the same said
# of one of several lines that are one part (altium_export)
_NO_NUMBER = (r"^(?:fields: .+? is empty: |verify: BOM line (?P<refs>.+?) is one of \d+ lines with no part number built "
              r"as one part .+?, and )")


def unquote_part(v):
    """A --part value as datasheet.part_arg wrote it (bare, "double" or shell 'single' quoted) -> the part number."""
    v = str(v or "")
    if v[:1] == "'":
        import shlex
        try:
            return shlex.split(v)[0]
        except (ValueError, IndexError):
            return v.strip("'")
    return v.strip('"')


# a plain run skips a finished part, so "fill the library again" would change nothing
_BUILD_AGAIN = "Build the part again: ecadlib librarian BOM --refresh PART. Report it if the two still differ."

CODES = {
    # a plan whose parts use library files ecadlib wrote for another one, or for none that is known (held_out)
    "librarian.run_file": ("{file} is from the librarian run in {run}, whose parts leave only through its own plan.",
                           "Use the plan in that folder: its released parts go, and ecadlib review shows the held ones. "
                           "If another command wrote over that plan, run the librarian on the BOM again.",
                           [r"^verify: (?P<file>.+?) is a file of the librarian run (?P<run>.+), whose parts leave only"]),
    "librarian.run_unknown": ("ecadlib wrote {files}, but no librarian run of this plan checked the part.",
                              "Run the librarian on the BOM and use the plan it writes, or compare the part with its datasheet "
                              "and release it by name (ecadlib release-check PLAN --allow PART --reason \"why\").",
                              [r"^verify: ecadlib wrote (?P<files>.+?), but no librarian run of this plan"]),
    # files (release check rule `files`; cannot be released anyway)
    "files.no_symbol": ("There is no symbol for this part yet.",
                        "Have ecadlib read its datasheet and draw one, or pick a symbol yourself.",
                        [r"^files: no symbol model", r"^no symbol found"]),
    "files.no_footprint": ("There is no footprint for this part yet.",
                           "Have ecadlib read its datasheet and build one, or pick a footprint yourself.",
                           [r"^files: no footprint model", r"^no footprint found"]),
    # the maker's site refused the PDF here (403 web page, reset connection, timeouts) and the API's fetcher failed too
    # (datasheet.refused_line); first: the part's own file in the datasheet folder is a web page saved as .pdf
    "files.datasheet_not_pdf": ("{bad} in your datasheet folder {problem}, and {host} would not let ecadlib download the "
                                "datasheet (it {why}).",
                                "Replace {bad} with the PDF: download it in a browser[ ({url})], save it as {file} and run "
                                "again; or read it alone with ecadlib datasheet FILE.pdf[ --part {part}]; or pick a "
                                "footprint by hand.",
                                [r"datasheet download refused by (?P<host>\S+) \((?P<why>[^)]*)\).*?automated downloads; "
                                 r"(?P<bad>.+?\.pdf) in your \[datasheet\] folder (?:(?P<not_pdf>is not a PDF)|(?P<cut>is cut off)|cannot be "
                                 r"read \((?P<err>\w+)\))(?:.*?download (?P<url>\S+) in a browser)?"
                                 r"(?:.*?save it as (?P<file>.+?\.pdf) and run again)?" + _PART]),
    "files.datasheet_refused": ("{host} would not let ecadlib download the datasheet (it {why}): the maker's site most "
                                "likely blocks automated downloads (bot protection).",
                                "{advice}; or read it alone with ecadlib datasheet FILE.pdf[ --part {part}]; or pick a "
                                "footprint by hand.",
                                [r"datasheet download refused by (?P<host>\S+) \((?P<why>[^)]*)\)"
                                 r"(?:.*?automated downloads; (?P<note>your \[datasheet\] folder \(.*?\) .+?): fix folder "
                                 r"under \[datasheet\])?(?:.*?download (?P<url>\S+) in a browser)?"
                                 r"(?P<unset>, set folder under \[datasheet\] in ecadlib\.toml to a folder)?"
                                 r"(?:.*?save it (?:there )?as (?P<file>.+?\.pdf) (?:in your \[datasheet\] folder "
                                 r"(?:\((?P<folder>[^)]*)\) )?)?and run again)?" + _PART]),
    "files.missing": ("The {kind} file is missing.",
                      "Fill the library again so the file is written.",
                      [r"^files: (?P<kind>symbol|footprint) file missing"]),
    "files.missing_package": ("The {kind} file could not be checked: the Python package {package} is not installed.",
                              "Install it with pip install {package} (it comes with ecadlib; `ecadlib doctor` checks "
                              "every package), then check the parts again.",
                              [r"^files: (?P<kind>symbol|footprint) file not checked: the Python package "
                               r"(?P<package>[\w.-]+) is not installed"]),
    "files.unreadable": ("The {kind} file is damaged and does not open.",
                         "Fill the library again; if it happens again, report it with the file attached.",
                         [r"^files: (?P<kind>symbol|footprint) file does not read back"]),
    # pins (rule `pins`)
    "pins.linked_footprint": ("The symbol is linked to the footprint {linked}, but this part's footprint is {own}. Altium would place "
                              "the linked one.",
                              "Pick the footprint {linked} for this part too, or another symbol; or change the link in Altium.",
                              [r"^pins: the symbol links footprint (?P<linked>.+), not the part's (?P<own>.+)"]),
    "pins.no_pins": ("The symbol has no pins.", "Pick another symbol.", [r"^pins: symbol has no pins"]),
    "pins.no_pads": ("The footprint has no pads.", "Pick another footprint.", [r"^pins: footprint has no pads"]),
    "pins.pin_without_pad": ("Symbol {pins_have} no pad on the footprint.",
                             "Pick a footprint that matches the symbol's pin numbers, or release anyway if those pins are not connected.",
                             [r"^pins: symbol pins without a pad: (?P<pins>.+)"]),
    "pins.pad_without_pin": ("Footprint {pads_have} no pin on the symbol.",
                             "Pick a symbol that has those pins, or a footprint that matches; release it anyway only if they are "
                             "mounting pads that need no net.",
                             [r"^pins: pads without a symbol pin: (?P<pads>.+)"]),
    "pins.shared_number": ("Symbol pin number {n} carries {k} different signals ({names}), so they would be joined "
                           "on one pad.",
                           "Check the pin table: give each signal its own pin number, then fill the library again.",
                           [r"^pins: pin number (?P<n>\S+) is used by (?P<k>\d+) different signals: (?P<names>.+)"]),
    "pins.hidden_pin": ("The Altium symbol hides pins and joins them to no net: {pins}. Nothing on the schematic shows them, so their pads "
                        "would stay unconnected.",
                        "Build the part again (ecadlib librarian BOM --refresh PART), then approve the change (ecadlib part approve); until then "
                        "this stays. Versions up to 0.4.1 made some symbols from KiCad's library this way. In a symbol of your own, show the pin in "
                        "Altium or give it its net.",
                        [r"^pins: hidden in the Altium symbol and joined to no net: (?P<pins>.+)"]),
    "pins.unnumbered_pad": ("The footprint built by ecadlib has {n} copper pad(s) with no number, so they are on no net "
                            "(a thermal pad the datasheet prints as '-' would not reach GND).",
                            "Give the pad the number of the pin it belongs to (the pin table names the thermal pad's net), or mark it role "
                            "mount in the pad table if it is only a mounting pad.",
                            [r"^pins: (?P<n>\d+) unnumbered copper pad"]),
    # the datasheet's pad table failed footprint_adv.check_pad_table, so no footprint was built (librarian, release check)
    "padtable.no_pin1": ("The footprint read from the datasheet has no pad numbered 1 or A1[ (its pads are {pads})], so "
                         "nothing says which pad is pin 1.",
                         "Find pin 1 in the datasheet, rename that pad to 1 and the others in order (ecadlib fp-edit PLAN "
                         "--part PART rename OLD=1 ...), then fill the library again.",
                         [r"datasheet pad table: no pad numbered 1(?: \(or A1\))?(?: - pads named (?P<pads>.+))?"]),
    "padtable.overlap": ("In the footprint read from the datasheet, pads {a} and {b} overlap, and their pins have "
                         "different names, so they would join two nets.",
                         "If the datasheet shows them as one net, join them (ecadlib fp-edit PLAN --part PART same-net "
                         "{a},{b}); if not, a pad was misread: compare the land pattern with the datasheet, or pick a "
                         "footprint by hand (ecadlib resolve).",
                         [r"datasheet pad table: pads (?P<a>\S+) \([^)]*\) and (?P<b>\S+) \([^)]*\) overlap"]),
    "padtable.duplicate": ("The datasheet read lists pad {pad} twice at the same place and size, which usually means a "
                           "row of the land-pattern table was read twice.",
                           "Compare the land pattern with the datasheet, then read it again or pick a footprint by hand.",
                           [r"datasheet pad table: pad (?P<pad>\S+) is listed twice at the same place"]),
    "padtable.symbol_waits": ("The symbol was read from the datasheet too; it is written once the footprint passes.",
                              "Fix the footprint (the other reason here); the symbol comes with it.",
                              [r"datasheet pad table: the symbol waits for the footprint"]),
    "padtable.other": ("The footprint read from the datasheet does not add up: {detail}.",
                       "Compare the land pattern with the datasheet; fix it with ecadlib fp-edit, or pick a footprint "
                       "by hand (ecadlib resolve).",
                       [r"datasheet pad table: (?P<detail>.+)"]),
    # footprint (rule `footprint`: footprint_check findings, or the PcbLib minimum)
    "librarian.sister_land": ("The footprint {land} is KiCad's for {name} ({theirs}). The datasheet lists {mpn} as {ours}, "
                              "which is another package.",
                              "Open page {page} of the datasheet and find the package drawing of {ours}. Pick or draw a "
                              "footprint for that one.",
                              [r"^(?:verify: )?footprint: (?P<land>\S+) is KiCad's land for (?P<name>\S+) \((?P<theirs>[^)]+)\), but the "
                               r"datasheet lists (?P<mpn>.+?) as (?P<ours>.+?), another package \(page (?P<page>\d+) of"]),
    "footprint.overlap": ("Pads {a} and {b} overlap[ by {mm} mm].",
                          "Pick another footprint or fix the pad sizes; if the pads are one net on purpose, release anyway.",
                          [r"pads (?P<a>\S+) and (?P<b>\S+) overlap(?: by (?P<mm>[\d.]+) mm)?"]),
    "footprint.pad_gap": ("Some pads are closer together than the fab can reliably make ({detail}).",
                          "Compare the land pattern with the datasheet; release anyway if your fab can make it.",
                          [r"^footprint: copper: (?P<detail>pads? .*? (?:apart|from pad \S+))"]),
    "footprint.hole_clearance": ("Pad {pad} is only {mm} mm from a mounting hole.",
                                 "Move the pad away from the hole, or pick another footprint.",
                                 [r"pad (?P<pad>\S+) is (?P<mm>[\d.]+) mm from the hole"]),
    "footprint.zero_pad": ("Pad {pad} has no copper (size {size} mm).",
                           "Give the pad its size from the datasheet, or pick another footprint.",
                           [r"pad (?P<pad>\S+) has no copper: size (?P<size>\S+ x \S+) mm"]),
    "footprint.custom_no_outline": ("Pad {pad} is a custom shape with no outline, so it has almost no copper.",
                                    "Draw the pad's copper, give it a plain shape, or pick another footprint.",
                                    [r"pad (?P<pad>\S+) is a custom shape with no outline"]),
    "footprint.not_in_altium": ("The Altium footprint is not complete: KiCad's {fp} also has {lost}, which ecadlib does not write "
                                "for Altium.",
                                "If you only use KiCad, release it anyway. For Altium, pick another footprint, or release it anyway "
                                "and draw what is missing there.",
                                [r"^(?:verify: )?footprint (?P<fp>.+?): copper not written to the \.PcbLib \((?P<lost>.+?)\)"]),
    "footprint.no_pin1": ("No pad is numbered 1, so pin 1 cannot be found.",
                          "If the datasheet numbers the pads that way (a jack's T, R, S; USB-C's A1, B1), release it anyway. "
                          "If not, pick a footprint numbered as in the datasheet.",
                          [r"no pad numbered 1", r"^footprint: no pin 1 pad"]),
    "footprint.bom_disagrees": ("The BOM's footprint and part number do not fit together: {what}.",
                                "Check which of the two is right and correct the BOM line, then run again.",
                                [r"^footprint: (?:chip size|mount): (?:MPN )?(?P<what>.+?): the BOM's footprint and its part "
                                 r"number (?:name two sizes|disagree)"]),
    "footprint.clockwise": ("The pads are numbered clockwise; KiCad and IPC number them counter-clockwise.",
                            "Number the pads counter-clockwise from pin 1 (seen from the top), or pick another footprint.",
                            [r"numbered clockwise"]),
    "footprint.ball_rows": ("The ball rows and their letters do not line up[ ({detail})].",
                            "Compare the ball map with the datasheet.",
                            [r"^footprint: bga: (?P<detail>.+)"]),
    "footprint.silk_on_pad": ("Silkscreen covers pad {pad}.",
                              "Move the silkscreen off the pad, or pick another footprint.",
                              [r"silkscreen shape covers pad (?P<pad>\S+)"]),
    "footprint.silk_close": ("The silkscreen is only {mm} mm from pad {pad}.",
                             "Move the silkscreen away from the pads (0.2 mm is usual), or release anyway.",
                             [r"silkscreen is (?P<mm>[\d.]+) mm from pad (?P<pad>\S+)"]),
    "footprint.no_courtyard": ("The footprint has no courtyard.",
                               "Add a courtyard around the pads and body, or pick another footprint; release it anyway if it "
                               "needs none (a logo, a net tie).",
                               [r"no courtyard"]),
    "footprint.courtyard_small": ("The courtyard does not cover every pad and the body.",
                                  "Make the courtyard bigger, or pick another footprint.",
                                  [r"courtyard does not enclose"]),
    "footprint.pad_outside": ("Pad {pad} sticks out of the courtyard.",
                              "Make the courtyard bigger, or pick another footprint.",
                              [r"pad (?P<pad>\S+) sticks out of the courtyard"]),
    "footprint.courtyard_open": ("The courtyard outline is not closed.",
                                 "Close the courtyard outline, or pick another footprint.",
                                 [r"courtyard is not a closed outline"]),
    "footprint.not_a_number": ("The footprint has a position or size that is not a number (nan / inf).",
                               "Read the land pattern again from the datasheet, or pick another footprint.",
                               [r"is not a number \(nan / inf\)"]),
    "footprint.too_far": ("The footprint has a position or size over a metre: no footprint is that big.",
                          "Check the unit of the land pattern (mils read as mm?), or pick another footprint.",
                          [r"over \S+ mm: no footprint is that"]),
    "librarian.read_lead_no_pad": ("The footprint built has no pad for {lead}, which the datasheet's read lists; it "
                                   "was built from the package the BOM or the part search names.",
                                   "Check the package against the datasheet, then fix the BOM's footprint or release "
                                   "the part anyway if it is right.",
                                   [r"^(?:verify: )?footprint: the land built has no pads? (?P<lead>.+?), (?:a lead|leads) "
                                    r"the datasheet's read lists"]),
    "librarian.bom_vs_symbol_footprint": ("The BOM names the footprint {bom}, but {who} {sym}.[ ecadlib used {used}.]",
                                          "Check in the datasheet which package the part comes in. If the footprint used is that one, "
                                          "release it anyway. If not, correct the BOM line, or pick another footprint or symbol.",
                                          [r"^(?:verify: )?footprint: the BOM names (?P<bom>.+?) but (?P<who>the symbol's Footprint property is|"
                                           r"the symbol found for this part number names|the letters '[^']+' in its part number mean) "
                                           r"(?P<sym>\S+): check which package"]),
    "librarian.line_size_clash": ("The footprint built is {have}, but the BOM line says {said}.",
                                  "Check which of the two is right, then correct the BOM line or pick the right footprint.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but the BOM line says "
                                   r"(?:the part is )?(?P<said>.+? mm(?: pitch)?) \("]),
    "librarian.leads_clash": ("The footprint built is {have}, but the BOM line says {said}.",
                              "Check which part and which package the line is, then fix its part number, its footprint or its words.",
                              [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but the BOM line says "
                               r"(?P<said>\d+ pins|surface mount|through hole) \("]),
    "librarian.chip_size_clash": ("The footprint built is a {have} chip, but the BOM's {where} says {said}.",
                                  "Check which size the part is, then fix the BOM's footprint or its {where}.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>\S+) \(\S+\) but the BOM "
                                   r"(?P<where>description|value|column '[^']*') says (?P<said>\S+) "]),
    "librarian.size_code_clash": ("The footprint built is a {have} chip, but the part number {mpn} is an {said}.",
                                  "Check which size the part is, then fix the BOM's footprint or its part number.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>\S+) \(\S+\) but the part number "
                                   r"(?P<mpn>\S+) is an (?P<said>\S+):"]),
    "librarian.not_two_pads": ("The footprint built is {have}, for a plain part with two pads, but the {where} says "
                               "{said}.",
                               "Check the pads in the part's datasheet: an array, a 4-terminal or a wide-terminal part "
                               "needs a footprint of its own.",
                               [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but the (?P<where>part search|"
                                r"part number \S+)(?: package| description)? names a part that is not the plain two-pad one "
                                r"\((?P<said>['\"].+)\):"]),
    "librarian.source_package_clash": ("The footprint built is {have}, but the {where} names {said}.",
                                       "Check which package the part has in its datasheet, then fix the BOM line or "
                                       "pick the right footprint.",
                                       [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but the "
                                        r"(?P<where>BOM footprint|BOM description|BOM remark|BOM value|BOM column '[^']*'|schematic symbol|part search package|"
                                        r"part search description(?: of the line's LCSC number \S+)?|"
                                        r"datasheet's ordering table \(page \S+\)|part number|read's own package name|footprint's own name|"
                                        r"part number's .+? package code '\w+') (?:names|says) (?P<said>.+?) \("]),
    "librarian.own_land_no_land": ("Your own footprint {have} ({pads}) was not compared with anything: the {where} names a package "
                                   "({quote}) of which ecadlib has no such land.",
                                   "Compare its pads with the datasheet once.",
                                   [r"^footprint: your own footprint (?P<have>.+?) was not compared with a standard package: the "
                                    r"(?P<where>.+?) names one \((?P<quote>.+)\), but ecadlib has no land of it that yours "
                                    r"\((?P<pads>.+)\) can be compared with"]),
    "librarian.own_land_not_compared": ("Your own footprint {have} was not compared with anything: neither the BOM line nor "
                                        "the part search names a standard package.",
                                        "Compare its pads with the datasheet once; write the package in the BOM line's "
                                        "description to have it compared.",
                                        [r"^footprint: your own footprint (?P<have>.+?) was not compared with a standard "
                                         r"package"]),
    "librarian.pins_other_maker": ("KiCad drew this symbol after {theirs}'s part and yours is {ours}'s. Nothing compared their pin "
                                   "order, which makers of one number nearly always share.",
                                   "Look at the pin table in {ours}'s datasheet before you order boards.",
                                   [r"^pins: KiCad drew .+? after (?P<theirs>.+?)'s part and this one is (?P<ours>.+?)'s: "]),
    "librarian.own_direction_unchecked": ("Which way round this part sits was not checked: {detail}.",
                                          "Compare the symbol's ends and the footprint's pad 1 with the datasheet once; a line on "
                                          "the cathode's side of the footprint's silkscreen lets ecadlib do it.",
                                          [r"^footprint: the direction was not checked: (?P<detail>.+)"]),
    "librarian.read_land_clash": ("The footprint built is {have}, but this part's datasheet read gives {said}.",
                                  "Check which package the part has in its datasheet, then fix the BOM line or pick "
                                  "the right footprint.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but this part's datasheet "
                                   r"read gives (?P<said>.+?): check which package"]),
    "librarian.edit_left_open": ("The datasheet read still fails a check your footprint edit does not settle: {said}.",
                                 "Compare the footprint with the datasheet, then release the part yourself or read the "
                                 "datasheet again.",
                                 [r"^(?:verify: )?footprint: this read still fails a check the saved footprint edit does "
                                  r"not settle: (?P<said>.+): compare the land with the datasheet"]),
    "librarian.package_unconfirmed_searched": ("Only the BOM says which package {mpn} has (its {said}): {why}.",
                                               "Compare the footprint with the datasheet and release the part "
                                               "yourself, or fix the BOM line.",
                                               [r"^(?:verify: )?package: only this BOM says which package (?P<mpn>.+?) has "
                                                r"\(its (?P<said>.+?); land built: .+?\) and "
                                                r"(?P<why>a do-not-populate line is not looked up in any part search|"
                                                r"the part search lists this number under several makers, so no listing "
                                                r"is this part's|the part search's listing does not name this package "
                                                r"\(.+?\)|the part search found no listing of this part number|"
                                                r"the BOM line has no part number to look it up by):"]),
    "librarian.package_unconfirmed": ("Only the BOM says which package {mpn} has (its {said}); no part search has "
                                      "confirmed it.",
                                      "Add a free DigiKey or Mouser key and run again, so the part search can confirm "
                                      "the package. Or compare the footprint with the datasheet and release the part "
                                      "yourself.",
                                      [r"^(?:verify: )?package: only this BOM says which package (?P<mpn>.+?) has "
                                       r"\(its (?P<said>.+?); land built: "]),
    "librarian.replaced_symbol_land": ("The footprint {land} came with the symbol {sym}, whose name is only a near match of {mpn} and which "
                                       "was replaced by another one. Nothing else says which package {mpn} has.",
                                       "Pick the footprint too, or compare this one with the datasheet and release the part yourself.",
                                       [r"^(?:verify: )?package: the land built \((?:\w+:)*(?P<land>[^:()]+)\) is the one of (?P<sym>\S+), "
                                        r"a near match of (?P<mpn>.+?) that somebody replaced by another symbol"]),
    "librarian.symbol_contradicts_itself": ("KiCad's symbol {sym} names the footprint {land}, but its own description names {said}. Nothing else says which "
                                            "package {mpn} has.",
                                            "Look the package up in the part's datasheet. If the footprint is wrong, pick the right one; if it is right, release "
                                            "the part yourself.",
                                            [r"^(?:verify: )?package: KiCad's symbol (?P<sym>\S+) names the footprint (?P<land>\S+), but its own description "
                                             r"names (?P<said>.+?), and nothing else says which of the two (?P<mpn>.+?) comes in \(land built: "]),
    "librarian.picked_symbol_land": ("The symbol that was picked, {picked}, is drawn for {sym}, but the footprint built is {have}. Another "
                                     "package can have its pins in another order.",
                                     "Check in the datasheet which package the part comes in and which pin is which there. Then pick the right "
                                     "footprint or symbol, or release the part yourself if both are right.",
                                     [r"^(?:verify: )?footprint: the symbol picked \((?P<picked>.+?)\) is drawn for (?P<sym>.+?) but the land built is "
                                      r"(?P<have>.+?): check which package"]),
    "librarian.package_not_plain": ("{who} says {said}, and the footprint built ({land}) is another form of it.",
                                    "Compare the footprint with the datasheet, then pick the right one or release the "
                                    "part yourself.",
                                    [r"^(?:verify: )?package: (?P<who>the part search's listing of .+?|the BOM (?:description|footprint)) "
                                     r"says (?P<said>.+?) \(.+\), which is not the land built \((?P<land>.+?)\): compare "]),
    "librarian.kicad_land_waits": ("The footprint {land} waits to be compared with the maker's drawing.",
                                   "Let your assistant answer the drawing request, then run again.",
                                   [r"^(?:verify: )?footprint: (?:KiCad's|the standard) (?P<land>\S+) is not yet compared with the maker's "
                                    r"drawing: "]),
    "librarian.kicad_land_differs": ("The footprint {land} does not fit the maker's drawing: {why}.",
                                     "Compare its pads with the datasheet's package drawing. Release it if they fit, or "
                                     "pick another footprint.",
                                     [r"^(?:verify: )?footprint: (?:KiCad's|the standard) (?P<land>\S+) (?:does not fit the maker's drawing"
                                      r"(?: \(datasheet page \d+\))?|could not be compared with the maker's drawing): "
                                      r"(?P<why>.+)$"]),
    "librarian.land_kind_clash": ("The part is filed under {cat}, but its footprint {land} is for another kind of part.",
                                  "Check which part the BOM line is, then fix its value, description or footprint.",
                                  [r"^(?:verify: )?footprint: the part is filed under (?P<cat>\w+) but the land built "
                                   r"is (?P<land>\S+), another kind's land"]),
    "datasheet.tab_stub_drawn": ("The datasheet's drawing places lead {lead}, but the BOM's package and the datasheet's "
                                 "two-lead name say it is the middle lead cut short under the tab, so the "
                                 "footprint {package} has no pad for it.",
                                 "Check on the datasheet's drawing that lead {lead} is cut short under the tab. If it "
                                 "is a full lead, pick a footprint with a pad for it.",
                                 [r"^(?:verify: )?footprint: the drawing places lead (?P<lead>\S+), which "
                                  r"(?P<package>\S+) has no pad for: "]),
    "datasheet.tab_stub_unnamed": ("Lead {lead}, on the tab's net, was taken as the middle lead cut short under the tab "
                                   "from the BOM's package {bom} alone; the datasheet's own words do not name that "
                                   "package.",
                                   "Check on the datasheet's drawing that lead {lead} is cut short under the tab. If it "
                                   "is a full lead, pick a footprint with a pad for it.",
                                   [r"^(?:verify: )?footprint: lead (?P<lead>\S+), on the tab's net, was taken as the "
                                    r"middle lead cut short under the tab on the BOM's '?(?P<bom>[^' ]+)'? and "]),
    "datasheet.land_in_notes": ("The datasheet read gives the maker's recommended footprint only in its notes ({land}), so it "
                                "could not be built from.",
                                "Compare any footprint used here with those sizes, on the datasheet's land pattern page.",
                                [r"^(?:verify: )?footprint: the datasheet read gives the maker's recommended land in its notes only "
                                 r"\(\"(?P<land>.+)\"\); compare"]),
    "datasheet.bridge_land": ("The datasheet prints no hole or pad size for this {case} case, so KiCad's footprint {package} "
                              "was used ({drill} mm holes, {pad} mm pads), with the pins numbered as KiCad numbers "
                              "that case: + first, - last.",
                              "If the maker recommends other holes or pads for this case, change them with "
                              "ecadlib fp-edit; check the + and - pins against the markings on the case.",
                              [r"^(?:verify: )?footprint: the datasheet prints no hole or pad size for its "
                               r"(?P<case>\S+) case, so KiCad's (?P<package>\S+) land was used \((?P<drill>[\d.]+) mm "
                               r"holes, (?P<pad>[\d.]+) mm pads\)"]),
    "datasheet.cut_pads": ("The maker's land cuts a circle of {radius} mm radius out of both pads, and the pads were built that way.",
                           "Nothing to do; compare the pads with the land drawing when you can.",
                           [r"^(?:verify: )?footprint: the maker's land \(page \d+\) cuts a circle of R (?P<radius>[\d.]+) mm about its "
                            r"centre out of both pads"]),
    "datasheet.rule_sized_pads": ("The datasheet prints the holes but no pad size, so the pads were sized by KiCad's "
                                  "connector rule (the hole plus 0.5 mm of copper around it).",
                                  "If the maker recommends other pads, change them with ecadlib fp-edit.",
                                  [r"^(?:verify: )?footprint: the datasheet prints the holes but no pad size, so the "
                                   r"pads were sized by KiCad's connector rule"]),
    "datasheet.tht_copper_unread": ("The datasheet prints the hole but no pad size for {pads}. KiCad's connector rule "
                                    "(the hole plus 0.5 mm of copper) is used only where every pin has one printed hole size, "
                                    "so these pads would be a guess.",
                                    "Draw the pads from the maker's recommended land, or pick a footprint.",
                                    [r"^(?:verify: )?(?:no )?footprint: the datasheet prints the hole but no pad size "
                                     r"for (?P<pads>[^;]+);"]),
    "librarian.value_prefix": ("The Value {value} is spelled like another kind of part, but the part is filed under {cat}.",
                               "Check which part the BOM line is, then fix its value or description.",
                               [r"^(?:verify: )?value: Value (?P<value>.+?) is spelled with a \w+ prefix but the part "
                                r"is filed under (?P<cat>\w+)"]),
    "librarian.value_clash": ("The BOM line's value {value} does not match the value in the {where}.",
                              "Check which value the part is, then fix the BOM's value or description.",
                              [r"^(?:verify: )?value: (?:Value|the BOM description says) (?P<value>.+?) but the (?P<where>BOM description|"
                               r"part search description(?: of the line's LCSC number \S+)?) .* names another value"]),
    "mpn_decode.line_clash": ("The BOM line {refs} contradicts itself: {what}.",
                              "Check which of the two is right, fix the BOM line, then run again.",
                              [r"^(?:verify: )?BOM line (?P<refs>[^:]*): (?P<what>.*(?:name two different parts|the part is worse "
                               r"than the line asks for|one of the two is wrong|the MPN cell lists different parts \(.+\)))(?:[:;]|$)"]),
    "mpn_decode.two_makers": ("The Value {value} and the part number {mpn} are two makers' numbers for a similar part.",
                              "Check that {mpn} is the part you want.",
                              [r"^Value (?P<value>.+?) and the part number (?P<mpn>.+?) are numbers of two makers for a similar part$"]),
    "librarian.value_unchecked": ("Nothing the tool reads says which value {mpn} is, so the Value was not compared with it.",
                                  "Compare the BOM's Value with the part's datasheet.",
                                  [r"^value not checked against the part number: nothing the tool reads says which value "
                                   r"(?P<mpn>.+?) is$"]),
    "librarian.lcsc_unread": ("LCSC number {lcsc} was not compared with the BOM line: no part search said which part it is.",
                              "Open {lcsc} on lcsc.com and compare its value and size with the line, or run again online.",
                              [r"^LCSC number (?P<lcsc>\S+) not compared with the BOM line: no part search said which part it is$"]),
    "librarian.rating_clash": ("The BOM line asks for {ask}, but the part search lists the part as {have}.",
                               "Pick a part that is rated as the line asks, or fix the BOM line.",
                               [r"^(?:verify: )?rating: .+? asks for (?P<ask>.+?) but the part search's part \(.*\) is "
                                r"(?P<have>.+?): the part is worse than the line asks for"]),
    "librarian.asks_more": ("The BOM line asks for {ask}, but its part number is a part for {have}.",
                            "Pick a part that is rated as the line asks, or fix the BOM line.",
                            [r"^(?:verify: )?rating: the BOM line asks for (?P<ask>\S+ [VA]) but the .+ says (?P<have>\S+ [VA]): the part is worse than the line asks for"]),
    "librarian.size_power": ("The BOM line asks for {ask}, but the best chip resistor of size {size} is {have}.",
                             "Check the size and the power of the resistor, then fix the BOM line or give its part number.",
                             [r"^(?:verify: )?rating: .+? asks for (?P<ask>.+?) but the best chip resistor of its size (?P<size>\d+) is "
                              r"(?P<have>.+?): the part is worse than the line asks for"]),
    "librarian.kind_word_clash": ("The part is filed under {cat}, but the {where} calls it a {said}.",
                                  "Check which part the BOM line is, then fix its value or description.",
                                  [r"^(?:verify: )?part kind: filed under (?P<cat>\w+) but the (?P<where>BOM description|part "
                                   r"search description of the line's LCSC number \S+) .* "
                                   r"names an? (?P<said>\w+): check which part the BOM line is"]),
    "librarian.symbol_kind_clash": ("The symbol drawn is {drawn}'s, but the {where} calls the part {said}.",
                                    "Check which part the BOM line is, then fix its designator, value, description or part "
                                    "number.",
                                    [r"^(?:verify: )?part kind: the symbol drawn is (?P<drawn>.+?)'s but the (?P<where>part "
                                     r"search|BOM) description .* names (?P<said>an? .+?): check which part the BOM line is"]),
    "librarian.words_clash": ("The BOM line says {said}, but the {where} says {other}.",
                              "Check the part number: one of the two is a slip. Fix the BOM line, then run again.",
                              [r"^(?:verify: )?part kind: the BOM line says (?P<said>.+?) but the (?P<where>(?:part search|text of) .+) "
                               r"says (?P<other>.+?): check the part number",
                               r"^(?:verify: )?part kind: the BOM's value is (?P<said>.+?) but the (?P<where>(?:part search|text of) .+) "
                               r"says (?P<other>.+?): check the part number"]),
    "librarian.chip_other_package": ("The footprint built is {have}, but the BOM's {where} says {said}.",
                                     "Check which package the part has, then fix the BOM line's footprint or part number.",
                                     [r"^(?:verify: )?footprint: the land built is (?P<have>\S+) but the BOM (?P<where>footprint|column '[^']*') says "
                                      r"(?P<said>.+?): check which package the part has"]),
    "librarian.check_failed": ("The {name} check could not read this BOM line, so the part is held.",
                               "Check the part by hand, then release it or fix the BOM line.",
                               [r"^(?:verify: )?check: the (?P<name>[a-z ]+) check could not read this line"]),
    "datasheet.no_bom_line": ("This plan does not keep the part's BOM line (an older ecadlib made it, or the part number was "
                              "changed since), so the checks against it were not run and the part is held.",
                              "Run the BOM again, with the right part number. A datasheet read of the same part is kept, so it costs nothing.",
                              [r"^(?:verify: )?check: this plan does not keep the part's BOM line"]),
    "librarian.edits_unreadable": ("The footprint edits made by hand for this library cannot be read, so the part is "
                                   "held rather than built without them.",
                                   "Put back a good copy of footprint_edits.json, or move it away and make the edits "
                                   "again (ecadlib fp-edit), then run again.",
                                   [r"^(?:verify: )?check: .*footprint_edits\.json cannot be read"]),
    "librarian.edit_other_read": ("A footprint edit saved by hand for this part belongs to another read of its datasheet "
                                  "({why}), so it was not used.",
                                  "Compare the footprint with the datasheet, then make the edit again (ecadlib fp-edit) or drop "
                                  "it (ecadlib fp-edit ... undo), and run the BOM again.",
                                  [r"^(?:verify: )?footprint edit: the one saved by hand \(.+?\) was made on another read of the "
                                   r"datasheet \((?P<why>.+)\), so it is not used"]),
    "librarian.maker_clash": ("The BOM names the maker {bom}, but {said}.",
                              "Check whose part it is, then fix the BOM's maker or part number.",
                              [r"^(?:verify: )?maker: the BOM names (?P<bom>.+?) but (?P<said>the part (?:number|search) "
                               r".+?): check whose part it is"]),
    "librarian.whose_part": ("It is not clear whose part this is: {said}.",
                             "Write its maker in the BOM line and compare the package and the pins with that maker's datasheet, then run again.",
                             [r"^(?:verify: )?maker: (?P<said>the part search lists .+?): check whose part it is"]),
    "librarian.thermistor_type": ("ecadlib takes this part for a thermistor, from its designator or a word on the BOM line, but "
                                  "nothing says whether it is NTC or PTC, so no symbol was chosen.",
                                  "Write NTC or PTC in the BOM line's description (or add the part number), then run again. If it "
                                  "is no thermistor, change that designator or word instead.",
                                  [r"^(?:verify: )?thermistor: NTC or PTC is not said"]),
    "librarian.sensor_kind": ("It is not clear which kind of thermistor or varistor this is: {detail}.",
                              "Check which part it is in the datasheet, then fix the BOM line's description or part number.",
                              [r"^(?:verify: )?part kind: (?P<detail>.+?): check which part it is"]),
    # a two-pin polarized part: which end is which (footprint_rules.positive_pin, librarian.polarity_unmarked)
    "footprint.polarity": ("The polarity of this part is not safe: {detail}.",
                           "Compare the anode / cathode (+ / -) pins and the footprint's polarity mark with the datasheet, "
                           "then fix the symbol or the footprint.",
                           [r"^footprint: pinmap: (?P<detail>.+)", r"^footprint: polarity: (?P<detail>.+)",
                            r"^(?:verify: )?polarity: (?P<detail>.+)"]),
    "footprint.other": ("The footprint check found a problem: {detail}.",
                        "Compare the footprint with the datasheet, then fix it or release anyway.",
                        [r"^footprint: (?P<detail>.+)"]),
    # height (rule `height`)
    "height.missing": ("There is no 3D height (no 3D model and no height value).",
                       "Attach a 3D model, or set the height from the datasheet.",
                       [r"^height: no 3D height"]),
    "height.out_of_range": ("The 3D height is {h} mm, outside the usual {lo}-{hi} mm for this package.",
                            "Check the height in the datasheet; fix the 3D model, or release anyway if it is right.",
                            [r"^height: 3D height (?P<h>[\d.]+) mm outside (?P<lo>[\d.]+)-(?P<hi>[\d.]+) mm"]),
    # a BOM line to correct: the part is right only once the line is, so the next step is never "release it anyway"
    # (audit 2026-12-21, U9: 2,335 held parts of real BOMs were told so). bom_triage and altium_export write them as
    # `verify: BOM line REFS: ...`, the release check as `fields: ...`; bom.fix_line, further down, takes the rest
    "bom.default_not_written": ("The rules' default {what} was not written into this part, because {why} names another value.",
                                "Nothing to do. To have the field filled, add its value to the BOM line.",
                                [r"^default not written: (?P<what>.+?) \(\[parameters\.defaults\]\), because (?P<why>.+) names another value"]),
    "bom.unread_column": ("{line} no part number, but {its} column {col} holds {cell}, which looks like one. ecadlib does not "
                          "read that column.",
                          "If it is the part number, copy it into the MPN column; if the BOM has none, rename that column to "
                          "MPN. If it is not, give the line its part number or empty the cell. Then run again.",
                          [_LINE + r": the line has no part number, and the column (?P<col>" + _CELL + r") holds (?P<cell>"
                           + _CELL + r")"]),
    "bom.header_one_cell": ("The header of the BOM is one cell, but its rows have {n}: the header is not separated like the rows.",
                            "Put the same separator (a tab, comma or semicolon) between the names in the header, then run "
                            "again.",
                            [_LINE + r": row \d+ has (?P<n>\d+) cells but the header has 1\b"]),
    "bom.row_shifted": ("Row {row} of the BOM[ ({refs})] has {n} cells but the header has {h}, so its cells are in the wrong "
                        "columns.",
                        "Correct that row (a comma inside a cell needs quotes around the cell), then run again.",
                        [_LINE + r": row (?P<row>\d+) has (?P<n>\d+) cells but the header has (?P<h>\d+)"]),
    "bom.described_differently": ("The BOM lines[ {refs}] have no part number and the same value and footprint, so they "
                                  "became one part, but the lines say different things: {differ}.",
                                  "If they are two parts, give each its part number. If they are one, write the same on "
                                  "both lines. Then run again.",
                                  [_LINE + r" have no part number and are built as one part .*?, but are described "
                                   r"differently(?: in other columns)? \((?P<differ>.+?)(?:\): give them.*)?$"]),
    "bom.lines_differ": ("The BOM lines[ {refs}] are the same part, {mpn}, but {differ}.",
                         "Make the lines agree, or give each its own part number. Then run again.",
                         [_LINE + r" are one part (?P<mpn>.+?) (?:but differ \((?P<cells>.+)\): fix the BOM|on two "
                          r"footprints \((?P<lands>.+)\): give the lines)"]),
    "bom.word_unread": ("{line} no part number, and {its} {where} says {word}, so it may not be a plain chip {kind}.",
                        "Add the part number to the BOM line[, or take {out} out if it is a plain chip][, or write its value "
                        "({value}) if it is a plain chip]. Then run again.",
                        [_NO_NUMBER + r"the BOM line's (?P<where>[^'\"]+?) (?P<cell>" + _CELL + r") says (?P<word>" + _CELL
                         + r"), which is not read as part of a plain two-pad chip (?P<kind>\w+).*?"
                         r"(?P<out>, or take the word out|$)"]),
    "bom.two_ratings": ("{line} two ratings for one part: {a} in {where} and {b} in {there}.",
                        "Correct one of the two (or add the part number, which then decides), then run again.",
                        [_NO_NUMBER + r"the BOM line says (?P<a>.+?) in (?P<where>its Value|its description|the column " + _CELL + r") and (?P<b>.+?) in "
                         r"(?P<there>its Value|its description|the column " + _CELL + r"): with no part number"]),
    "bom.not_plain_chip": ("{line} no part number. Only a plain chip resistor or capacitor can do "
                           "without one, and {why}.",
                           "Add the part number to the BOM line, then run again.",
                           [_NO_NUMBER + r"(?P<why>.+?)(?:: not a plain two-pad chip \w+)?[:;] (?:with no part number|give "
                            r"its part number)"]),
    # fields (rule `fields`)
    "fields.no_part_number": ("There is no manufacturer part number, so nothing says which part this is.",
                              "Add it to the BOM line, in a column named MPN, then run again.",
                              [r"^fields: (?:Manufacturer Part Number|MPN) is empty(?:$|;)"]),
    "fields.no_value": ("{field} is empty, so the placed part would show no value.",
                        "Fill in the {field} on the BOM line (add a {field} column if there is none), then run again.",
                        [r"^fields: (?P<field>.+?) is empty: the part's Comment shows it"]),
    "fields.fix_value": ("{what}.", "{do}, then run again[ ({chip})].",
                         [r"^fields: (?P<what>(?:Value|Manufacturer Part Number) .+?): (?:.*; )?(?P<do>write the value in "
                          r"the BOM.*|fix the BOM (?:line|cell))$"]),
    "fields.bad_name": ("Altium cannot store the name {name}: it has {chars}.",
                        "Change it on the BOM line, then run again.",
                        [r"^fields: name (?P<name>" + _CELL + r") has (?:characters Altium libraries can't store \((?P<bad>"
                         + _CELL + r")\)|a line break or control character)"]),
    "fields.no_datasheet": ("There is no datasheet link.", "Add the datasheet link to the BOM line or the part.",
                            [r"^fields: no datasheet link"]),
    "fields.no_description": ("The description is empty: the BOM line has none and no part source had one.",
                              "Type the maker's or distributor's description on the BOM line, e.g. \"MOSFET N-CH 30 V 5 A SOT-23\", "
                              "then run again.",
                              [r"^fields: Description is empty"]),
    # a BOM line whose Value or designators are not clear (stdparts.value_hold, header_unit, drop_own_designators,
    # thousands_point; altium_export.to_rows; bom_triage), with a part number (verify) or without one (fields)
    "bom.value_unclear": ("The value of this BOM line is not clear: {detail}.",
                          "Write the part's one value on the BOM line, then run again.",
                          [r"^(?:fields: Manufacturer Part Number is empty|verify: BOM line .+?): (?P<detail>the (?:BOM line's )?"
                           r"(?:Value|Description) .+?(?:is not read as a multiplier|names more than one value|is not decided|"
                           r"(?:only repeats|begins with) (?:the|another) line's designator|cannot be read with the unit of its column|has its unit in a column of its own|"
                           r"reads two ways(?: in a file|, \S+ ohm or )).*)"]),
    "bom.designators": ("The designators of this BOM line do not go together: {detail}.",
                        "Give each kind of part and each value its own line and each designator one line, then run again.",
                        [r"^verify: BOM line .+?: (?P<detail>(?:the designators .+? are of \d+ kinds|designator \S+ is on "
                         r"another line too).*)"]),
    "bom.two_columns": ("Two columns of this BOM line do not say the same: {detail}.",
                        "Keep the right one in the BOM, or name its column under bom.columns in ecadlib.toml, then run again.",
                        [r"^verify: BOM line .+?: the BOM line's (?:Value|Footprint) names more than one (?:value|footprint): "
                         r"(?P<detail>.+?)(?:: leave the right one.*)?$"]),
    "bom.part_number_cell": ("The part number cell of this BOM line holds {typed}, which is not read as a maker's part number.",
                             "Put the part's number in that cell, or empty it for a plain resistor or capacitor, then run "
                             "again. If it is the part's number, check the part and release it yourself.",
                             [r"^fields: [^:]+: the part number cell says (?P<typed>.+?), (?:which is n|but the footprint)"]),
    "bom.number_in_value": ("The part number is empty, and the Value of this BOM line says {typed}.",
                            "If that is the part's number, put it in the part number column, then run again.",
                            [r"^fields: [^:]+ is empty: the Value says (?P<typed>.+?): if that"]),
    "bom.connector_word": ("There is no part number, and {said}.",
                           "Put the connector's part number on the BOM line. Without one it goes out only when the line names KiCad's "
                           "footprint whole and no cell says anything about the connector that this name does not say.",
                           [r"^fields: [^:]+ is empty: (?P<said>(?:the|row|another) .+? says .+, which (?:the footprint's name does not|is not the whole "
                            r"name of KiCad's footprint|nobody has looked up)(?:; \d+ more words like these \(\w+\))?)$"]),
    "bom.number_open": ("The part number is empty, and the Value of this BOM line says {typed}, where the x stands for what is left "
                        "open: another x is another part.",
                        "Put the whole part number in the part number column (STM32G474RBT6, not STM32G474RBTx), then run again.",
                        [r"^fields: [^:]+ is empty: the Value says (?P<typed>.+?): the x stands"]),
    "bom.name_of_several": ("The BOM line gives no part number, and its {col} {mpn} is the name of more than one part: {why}.",
                            "Put the whole part number in the part number column (AMS1117-3.3, not AMS1117), then run again.",
                            [r"^(?:verify: )?part number: the BOM line gives none, and its (?P<col>.+?) (?P<mpn>\S+) is the name of more than "
                             r"one part \((?P<why>.+)\): put the whole"]),
    "librarian.other_part": ("The BOM line's {cell} names {other}, but its part number is {mpn}.",
                             "Check which of the two the line is, fix the BOM line, then run again.",
                             [r"^(?:verify: )?part number: the BOM line's (?P<cell>description|remark) .+ names (?P<other>\S+), another part than its number "
                              r"(?P<mpn>.+?): check which of the two"]),
    "librarian.drawn_other": ("The schematic symbol on the BOM line, {name}, is another part's than the part number {mpn}: {why}.",
                              "Check which of the two the line is. Correct the part number, or the symbol in the schematic, then run again.",
                              [r"^(?:verify: )?part number: the BOM line was drawn with the symbol (?P<name>.+?), another part than its number "
                               r"(?P<mpn>.+?): (?P<why>.+): check which of the two"]),
    "librarian.drawn_kind": ("The schematic symbol on the BOM line, {name}, is {drawn}'s, but the part built is {built}.",
                             "Check which part the line is. Correct its value or part number, or the symbol in the schematic, then run again.",
                             [r"^(?:verify: )?part kind: the BOM line was drawn with the symbol (?P<name>.+?), (?P<drawn>an? .+?)'s, but the part built is "
                              r"(?P<built>an? .+?): check which part"]),
    "librarian.designator_clash": ("{ref} is the designator of {what}, but KiCad has the part number {mpn} in its library {lib}.",
                                   "Check which part belongs there. Correct the designator or the part number on the BOM line, then run again.",
                                   [r"^(?:verify: )?part kind: the designator (?P<ref>\S+) is (?P<what>an? .+?)'s but KiCad has the part number (?P<mpn>.+?) in its "
                                    r"library (?P<lib>\S+): check which part"]),
    "fields.empty": ("{field} is empty.", "Fill in {field} on the BOM line or the part.",
                     [r"^fields: (?P<field>.+?) is empty(?!:)"]),
    "fields.empty_why": ("{field} is empty: {why}.", "Fill in {field} on the BOM line, then run again.",
                         [r"^fields: (?P<field>.+?) is empty: (?P<why>.+?)\.?$"]),
    "fields.other": ("{detail}.", "Correct it on the BOM line, then run again.", [r"^fields: (?P<detail>.+?)\.?$"]),
    # parity (rule `parity`: the KiCad and Altium files of the part read back differently)
    "parity.copper": ("The copper on {layer} differs between the KiCad and the Altium footprint: build the part again (ecadlib "
                      "librarian BOM --refresh PART), approve the change (ecadlib part approve), then sync.",
                      "Older versions wrote a pad with curves or cut corners as a solid rectangle for Altium. Report it if the copper "
                      "still differs in the new build.",
                      [r"^(?:parity: )?(?:export: )?(?P<layer>[FB]\.Cu) copper extent: "]),
    "parity.pad_count": ("The KiCad footprint has {kicad} pads and the Altium one {altium}.",
                         _BUILD_AGAIN,
                         [r"^(?:parity: )?(?:export: )?footprint pad count: KiCad (?P<kicad>\S+) / Altium (?P<altium>\S+)"]),
    "parity.pad_missing": ("Pad {pad} is in the {side} footprint only.",
                           _BUILD_AGAIN,
                           [r"^(?:parity: )?(?:export: )?pad (?P<pad>\S+) missing: KiCad (?P<k>\S+) / Altium (?P<al>\S+)"]),
    "parity.pin_pad": ("Pin {pin} has a pad in one of KiCad and Altium but not in the other.",
                       _BUILD_AGAIN,
                       [r"^(?:parity: )?(?:export: )?pin (?P<pin>\S+) pad: "]),
    "parity.symbol": ("The KiCad and Altium symbols differ: pin {pin} {field} is {kicad} in KiCad and {altium} in Altium.",
                      _BUILD_AGAIN,
                      [r"^(?:parity: )?(?:export: )?pin (?P<pin>\S+) (?P<field>name|electrical type|missing): KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.courtyard": ("The courtyard differs between KiCad ({kicad}) and Altium ({altium}).",
                         _BUILD_AGAIN,
                         [r"^(?:parity: )?(?:export: )?courtyard \w+: KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.model3d": ("The 3D model differs between KiCad ({kicad}) and Altium ({altium}).",
                       "Attach the 3D model to both, or build the part again: ecadlib librarian BOM --refresh PART.",
                       [r"^(?:parity: )?(?:export: )?3D model presence: KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.loose_copper": ("A piece of pad {pad} does not reach the pad's anchor: on an Altium board that copper gets no net.",
                            "Pick another footprint, or enlarge the anchor of pad {pad} in KiCad until it meets the whole shape.",
                            [r"^(?:parity: )?(?:export: )?pad (?P<pad>\S+) copper: KiCad one pad / Altium a piece that meets no pad"]),
    "parity.pad": ("Pad {pad} {field} differs: KiCad {kicad}, Altium {altium}.",
                   _BUILD_AGAIN,
                   [r"^(?:parity: )?(?:export: )?pad (?P<pad>\S+) (?P<field>[A-Za-z /]+?): KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.other": ("KiCad and Altium differ: {what}[ {field}][ (KiCad {kicad}, Altium {altium})].",
                     _BUILD_AGAIN,
                     [r"^(?:parity: )?(?:export: )?(?P<what>.+?) (?P<field>[A-Za-z0-9 /]+): KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)",
                      r"^parity: (?P<what>.+)"]),
    # verify (rule `verify`: a person must look first)
    "verify.datasheet_read": ("The {made} came from a model reading the datasheet, so a person has to check before it is released[ ({flagged})].[ "
                              "To check: {todo}.]",
                              "Compare it with the datasheet, then release it anyway if it matches.",
                              [r"^(?:verify: )?datasheet reader output \((?P<made>[^)]*)\)(?:.*?\((?P<flagged>\d+ items flagged)\))?"
                               r"(?:.*?; to check: (?P<todo>.+?)\.?$)?"]),
    "verify.sim_pin_map": ("The simulation model {model} is attached, but its pin map is a guess ({method}).",
                           "Check the model's pins against the symbol, then release it.",
                           [r"^(?:verify: )?sim model (?P<model>\S+): pin map (?:not verified|to verify) \((?P<method>.+)\)"]),
    # cross-check of a datasheet read (crosscheck)
    "crosscheck.disagree": ("{who} disagree on {field} ({first} vs {second}); nothing was written to the library.",
                            "Check the datasheet[ (page {page})] and pick one, or release anyway.",
                            [r"cross-check (?:disagrees|disagreed)(?:, nothing written)?: (?P<detail>.+)"]),
    "crosscheck.unchecked": ("The datasheet read could not be cross-checked[ ({why})].",
                             "Compare the footprint with the datasheet before you release it.",
                             [r"cross-check unchecked: (?P<why>.+)", r"not checked \((?P<why>[^)]+)\)"]),
    # the pinout drawing read again from pictures and checked in code (pin_drawing) disagrees with the read's symbol
    "crosscheck.drawing_disagree": ("The datasheet's pinout drawing does not match the symbol the datasheet reader drew "
                                    "({why}); it was not released.",
                                    "Compare the symbol's pins with the datasheet's pinout drawing, then fix or release it.",
                                    [r"^pinout drawing: disagreed: (?P<why>.+)"]),
    # the datasheet reader
    "datasheet.no_link": ("No datasheet link is known, so the datasheet could not be read[, and {folder_note}].",
                          "Add the datasheet link to the BOM line, save the PDF as MPN.pdf in your datasheet folder (set "
                          "`folder` under datasheet in ecadlib.toml), or pick a footprint by hand.",
                          # (and why the [datasheet] folder gave nothing: datasheet.folder_problem, a file that is no PDF)
                          [r"no datasheet URL known(?:; | and )?(?P<folder_note>(?:your \[datasheet\] folder \(.*?\) |"
                           r".+?\.pdf in your \[datasheet\] folder )(?:does not exist|is not a folder|is not a PDF|is cut off|cannot "
                           r"be read \(\w+\)))?"]),
    "datasheet.no_key": ("The datasheet reader is not set up (no model API key).",
                         "Add a model API key (ecadlib init shows how), or pick a footprint by hand.",
                         [r"needs datasheet reader \(no API key\)"]),
    # (before the next one, whose words it holds: a part no datasheet was found for, in a run that may search the web)
    "datasheet.awaiting_search": ("No datasheet was found for this part. Searching the web for it and reading it with AI costs money, "
                                  "so ecadlib waits for your OK.",
                                  "Click Read with AI (it shows the model and the cost first), add a link to its datasheet in the "
                                  "BOM, or pick a footprint by hand.",
                                  [r"waiting for your OK to read it with AI \(after a web search for it"]),
    "datasheet.awaiting_ok": ("The datasheet is not read yet: reading it with AI costs money, so ecadlib waits for your OK.",
                              "Click Read with AI (it shows the model and the cost first), or pick a footprint by hand.",
                              [r"waiting for your OK to read it with AI"]),
    "datasheet.not_downloaded": ("The datasheet PDF was not downloaded here, so its content was not checked locally.",
                                 "Open the datasheet and compare the footprint with it.",
                                 [r"PDF was not downloaded here"]),
    "crosscheck.agreeing_reads": ("Released on two agreeing reads by your assistant; no person has checked it yet.",
                                  "Compare the footprint and symbol with the datasheet when you can. To have such parts wait "
                                  "for your look instead, set agreeing_reads = \"hold\" in the datasheet section.",
                                  [r"released on two agreeing reads by your assistant"]),
    "crosscheck.tie_break": ("The cross-check agreed once a difference that changes nothing built was set aside.",
                             "Glance at the drawing for the difference named; the footprint is built from the first read.",
                             [r"cross-check agreed once a difference was set aside"]),
    "datasheet.sibling": ("The datasheet your assistant chose is headed {other}, not {part}: it may be a sibling part's.",
                          "Open it and check it covers this part (one sheet for the whole family is fine) and that the pins and "
                          "package are this part's, then release the part.",
                          [r"check it is this part's datasheet: the PDF's running header names (?P<other>\S+), not (?P<part>[^\s:]+)"]),
    "datasheet.handed_over": ("Your assistant supplied the datasheet {file} itself[ ({url})]; ecadlib did not get it from the "
                              "part's own link or its maker's site.",
                              "Open it and check it is the maker's datasheet for this part, then release the part.",
                              [r"the datasheet (?P<file>.+?) was handed over by your assistant(?: \(from (?P<url>\S+)\))?"]),
    "datasheet.assistant_link": ("The datasheet link[ {url}] came from the BOM your assistant uploaded, and is not on the maker's "
                                 "or a distributor's site.",
                                 "Open it and check it is the maker's datasheet for this part, then release the part.",
                                 [r"the datasheet link came from the BOM your assistant uploaded(?:.*? \((?P<url>https?://\S+) is not on)?"]),
    "datasheet.unnamed": ("The datasheet PDF does not seem to name this part, and no other link gave a PDF.",
                          "Check it is this part's datasheet (a family or catalog sheet is fine) before trusting the footprint.",
                          [r"doesn't mention .*check it is this part's datasheet"]),
    "datasheet.other_maker": ("The datasheet read is another maker's (often the KiCad symbol's link), because no link of "
                              "this part's own maker gave a PDF.",
                              "Compare the footprint with this maker's own datasheet; package sizes differ between makers.",
                              [r"the datasheet read is another maker's"]),
    "datasheet.archived": ("The datasheet came from the Internet Archive's saved copy[ of {when}], because its link gave no PDF.",
                           "The maker may have a newer revision: check the package drawing against the current datasheet.",
                           [r"Internet Archive's copy of .* saved (?P<when>\d{4}-\d\d-\d\d)"]),
    "datasheet.searched": ("The datasheet was found by a web search billed to your API key, because no link gave a PDF.",
                           "Check it is this part's current datasheet. Set web_search = false under datasheet in your library rules to turn the search off.",
                           [r"datasheet found by a web search, billed to your API key"]),
    "datasheet.some_pages": ("Only some datasheet pages were read[ ({pages})].",
                             "Check that the other pages change nothing in the footprint or pinout.",
                             [r"only some pages were sent \((?P<pages>[^)]*)\)"]),
    "datasheet.family_pdf": ("The datasheet came from your datasheet folder, from a file not named exactly for this part ({file}).",
                             "Check the PDF covers this exact part number, package and pinout.",
                             [r"datasheet from your folder: (?P<file>.+?(?i:\.pdf)) in the datasheet folder"]),
    "datasheet.outline_doc": ("The package drawing came from a separate document, {doc} ({src}), added to the datasheet.",
                              "Check the drawing in {doc} is this part's package.",
                              [r"the package drawing came from (?P<doc>.+?) \((?P<src>.+)\), appended from page"]),
    "datasheet.pinout_file": ("The symbol's pins came from the maker's pin-out file ({where}), because the datasheet "
                              "has no ball map.",
                              "Open {url}, check it is this exact device and package and that every pin of the symbol "
                              "is the one its column gives, then release it anyway.",
                              [r"^(?:verify: )?(?:datasheet(?: read)?: )?the pins came from the maker's pin-out file (?P<url>\S+) "
                               r"\((?P<where>.+)\): check it"]),
    "datasheet.pinout_missing": ("The datasheet names few of the package's balls, and no pin-out file of the maker's "
                                 "could be used ({why}).",
                                 "Download the device's pin-out file from the maker's site and check the pins by hand.",
                                 [r"^(?:verify: )?(?:datasheet(?: read)?: )?no pin-out file: the datasheet names few of "
                                  r"the package's balls, and (?P<why>.+)"]),
    "datasheet.outline_missing": ("The datasheet has no drawing of this package, only its document number: {doc}.",
                                  "Download that document, save it under its number (.pdf) in your datasheet folder and run again.",
                                  [r"the datasheet has no drawing of this package, only its document number: (?P<doc>\S+)"]),
    "datasheet.standard_land": ("The datasheet read named the standard package {package} ({why}), so its checked footprint was used "
                                "instead of the pads read from the drawing.",
                                "Check the package code on the datasheet's drawing is {package}.",
                                [r"standard land: the datasheet read identified (?P<package>\S+) \(.*\); (?P<why>.+?), so the checked standard land"]),
    "datasheet.dip_rescue": ("The datasheet prints no hole or footprint for this DIP, so KiCad's plain DIP footprint "
                             "{package} was used for the BOM's DIP.",
                             "Check the part's rows (300 or 600 mil) on the datasheet and that it has no lead-form "
                             "option such as gull-wing leads.",
                             [r"standard land: KiCad's (?P<package>\S+) \(.*\); .*\. Check the part's rows"]),
    "datasheet.maker_land_kept_standard": ("The datasheet prints the maker's own land pattern, but {why}, so the checked standard footprint "
                                           "{package} was used.",
                                           "Nothing to do unless you want the maker's pads: compare the footprint with the "
                                           "datasheet's land pattern.",
                                           [r"maker land: the datasheet prints its own land, but (?P<why>.+); the standard land (?P<package>\S+) is used"]),
    "datasheet.maker_land_waiting": ("The datasheet prints the maker's own land pattern. It replaces the standard footprint {package} "
                                     "once a second read of it agrees pad by pad; that read is still owed.",
                                     "Have your assistant answer the request named here, then run again: {why}.",
                                     [r"maker land: (?P<why>.+); the maker's land replaces the standard land (?P<package>\S+) when that read agrees"]),
    "datasheet.maker_land_pins": ("A second read of the datasheet disagrees with the symbol's pins ({said}), so the part is "
                                  "held and the standard footprint stays.",
                                  "Check the symbol's pins against the datasheet's pin table, then release it anyway if "
                                  "they match.",
                                  [r"maker land: a second read of the datasheet disagrees on the pins \((?P<said>.+)\): check the symbol"]),
    "datasheet.not_this_part": ("The datasheet read may not be this part's ({why}), so a person confirms it before release.",
                                "Open the PDF and check it names this part and its package, then release it anyway if "
                                "it does.",
                                [r"datasheet: a person confirms the PDF read is this part's \((?P<why>.+)\)"]),
    "datasheet.read_doubted": ("The {which} read of the datasheet doubts itself: \u201c{said}\u201d.",
                               "Open the PDF there and check the sheet is this part's and that its package, pins and pads "
                               "are as built. Then release it anyway, or fix the read.",
                               [r'the (?P<which>first|second) datasheet read says of itself: "(?P<said>.+)": check it is this '
                                r"part's package, pins and pads"]),
    "datasheet.land_drawing": ("The datasheet's land drawing prints other pads than the footprint built from the read ({what}).",
                               "Compare the pads with the land drawing, fix them with ecadlib fp-edit, or release the part if they match.",
                               [r"^(?:verify: )?datasheet: the land drawing dimensions another land than the read's: (?P<what>.+)"]),
    "datasheet.assistant_read": ("Your assistant read this datasheet, so its own review cannot release the part: a person "
                                 "compares the read with the PDF.",
                                 "Open the PDF beside the symbol and footprint and compare them, then release it anyway if "
                                 "they match. A read through an API key is checked independently.",
                                 [r"datasheet: a person compares this read with the PDF \(your assistant read it, so its own "
                                  r"review is not an independent check\)"]),
    "datasheet.joined_land": ("The maker's land pattern joins pins {pins} into one pad, so that pad was built instead of the standard "
                              "package's separate pads, and the symbol has one pin for it.",
                              "Check on the datasheet's land pattern that those pins share the pad.",
                              [r"joined_pins: pins (?P<pins>[\w.+-]+(?:,[\w.+-]+)*) and the exposed pad are one pad"]),
    "datasheet.sides_unlike_standard": ("The datasheet's pin figure puts the pins on the sides differently from the standard "
                                        "package {package}, so that footprint would have pads where the part has none.",
                                        "Check the pins on each side against the datasheet's pin figure.",
                                        [r"pin sides: the read's pins per side differ from the standard package (?P<package>\S+?)'s rows"]),
    "datasheet.tab_joined": ("The datasheet numbers the tab {tab}, on pin {lead}'s net. The checked footprint numbers the tab {lead}, so "
                             "the symbol has no pin {tab}.",
                             "Check in the datasheet's pin table that the tab and pin {lead} are the same connection.",
                             [r"tab: the datasheet numbers the tab (?P<tab>\S+), on pin (?P<lead>\S+)'s net"]),
    "datasheet.tab_cut_lead": ("The datasheet numbers the tab {tab} and lead {lead} is cut (N.C.). The checked footprint numbers the "
                               "tab {lead}, so the tab pad was numbered {tab}, as the datasheet does.",
                               "Check in the datasheet's pin table that pin {lead} is N.C. and the tab is pin {tab}.",
                               [r"tab: the datasheet numbers the tab (?P<tab>\S+), and lead (?P<lead>\S+) is cut"]),
    "datasheet.tab_cut_pin": ("Pin {pin} of the datasheet's pin table is N.C. on a cut lead, which has no pad on the footprint, so "
                              "it was left out of the symbol, as KiCad's symbol does.",
                              "Check in the datasheet that pin {pin} is a cut lead and not connected.",
                              [r"symbol: pin (?P<pin>\S+) \(N\.C\., the cut lead\) left out"]),
    "datasheet.fuse_symbol": ("The datasheet numbers no pins for this fuse, so the generic {sym} symbol was used. A fuse has "
                              "no polarity, so pins 1 and 2 on the land's two separate pads are right either way round. The "
                              "BOM's designator and the part search's description both call the part a fuse.",
                              "Check the part is a plain two-terminal fuse (not a holder, a clip or a part with a third "
                              "terminal).",
                              [r"symbol: the generic (?P<sym>Fuse|Polyfuse) symbol \(the datasheet numbers no pins"]),
    "datasheet.fuse_pads_numbered": ("The datasheet numbers neither pad of this two-pad fuse, so they were numbered 1 and 2. A "
                                     "fuse has no polarity, so either way round is the same part. The BOM's designator and "
                                     "the part search's description both call the part a fuse.",
                                     "Check the part is a plain two-terminal fuse.",
                                     [r"pad numbers: the drawing numbers neither pad of this two-pad part"]),
    "symbol.unknown_pin_type": ("The datasheet gives pin types ecadlib does not know ({pins}), so those pins were drawn as "
                                "passive, which KiCad's ERC and Altium's checks treat as anything goes.",
                                "Set each listed pin's electrical type in the symbol (input, output, power ...) from the datasheet.",
                                [r"symbol: pin type not known, drawn passive: (?P<pins>.+)"]),
    "symbol.ball_placeholders": ("The datasheet read gives {n} of the balls only their own ball number as a name (ball {ball} "
                                 "is called '{name}'), which is no pin name, so the symbol has no real names for them.",
                                 "Name those pins from the maker's ball map or pin-out file for this exact package.",
                                 [r"symbol: pins missing .*; (?P<n>\d+) of them named only with their own ball number, as "
                                  r"ball (?P<ball>\S+) '(?P<name>[^']*)'"]),
    "datasheet.dip_holes": ("The datasheet prints no hole size for this DIP, so KiCad's DIP hole and pad (0.8 mm / 1.6 mm) "
                            "were used in place of the sizes the read chose.",
                            "Check the maker's recommended hole if the leads are unusually wide.",
                            [r"DIP holes: the datasheet prints no hole size"]),
    "datasheet.active_low_bar": ("The datasheet prints a bar over pin names {pins}, so those pins were marked active low "
                                 "(the read had copied the letters without the bar).",
                                 "Check those pins are active low in the datasheet's pin table.",
                                 [r"pin names the datasheet prints with a bar over them, marked active low: (?P<pins>.+)"]),
    "datasheet.nc_to_ground": ("The datasheet calls pins {pins} not connected and orders them wired to ground, so the symbol "
                               "names them after both.",
                               "Wire those pins to ground on the schematic.",
                               [r"no-connect pins the datasheet orders connected to ground, named so: (?P<pins>.+)"]),
    # a read that came back but built nothing: it failed its own checks, or left a size the datasheet does not print
    # (ESP32-S3-MINI-1's pad count, R-78E's pads with no size: MCP test 2026-12-15); trying again later changes nothing
    "datasheet.read_held": ("The datasheet read built nothing: {why}.",
                            "Check that against the datasheet: fix the read where the datasheet shows what is missing, "
                            "or pick a footprint by hand where it does not.",
                            [r"datasheet(?: reader)?: failed \(DatasheetError: (?P<why>(?:held|no footprint): .+)\)"]),
    # a link that opens only on the person's own network or with their login: it stays on this computer (datasheet.private_link)
    "datasheet.private_link": ("ecadlib could not download the datasheet, and it does not give this link to an AI service: "
                               "{why}.",
                               "Save the PDF as MPN.pdf in your datasheet folder (set `folder` under datasheet in "
                               "ecadlib.toml) and run again.",
                               [r"datasheet(?: reader)?: failed \(DatasheetError: .*; not given to the AI service to fetch: "
                                r"(?P<why>.+?)(?:; download it by hand into a folder.*)?\)"]),
    "datasheet.failed": ("Reading the datasheet failed[ ({why})].",
                         "Try again later, or pick a footprint by hand.",
                         [r"datasheet(?: reader)?: failed \((?P<why>.+)\)"]),
    # how the librarian found the part (review lines)
    "librarian.lcsc_mismatch": ("The BOM's LCSC number {lcsc} is the {got}, not the {mpn}.",
                                "Fix the LCSC number on the BOM line.",
                                [r"LCSC (?P<lcsc>\S+) is (?P<got>\S+), not (?P<mpn>[^\s:;,]+)"]),
    "librarian.footprint_guess": ("The footprint {fp} was chosen by its name, not from the datasheet: {how}.",
                                  "Compare it with the land pattern in the datasheet, then release it anyway if it matches.",
                                  [r"^(?:verify: )?footprint (?P<fp>\S+) chosen by (?P<how>.+?): compare"]),
    "librarian.assistant_pick": ("Your assistant picked the {kind} {source}; no person has looked at it yet.",
                                 "Compare it with the datasheet, then release the part if it matches, or pick another "
                                 "{kind}.",
                                 [r"^(?:verify: )?your assistant picked the (?P<kind>symbol|footprint) (?P<source>.+), "
                                  r"no person has: compare"]),
    "librarian.other_makers_land": ("The footprint {fp} is the one KiCad drew for {theirs}'s part of this number; {rest}.",
                                    "Check the package in this maker's datasheet is {fp}, then release it anyway if it is.",
                                    [r"^(?:verify: )?footprint (?P<fp>\S+): KiCad's symbol is (?P<theirs>.+?)'s part[;,] "
                                     r"(?P<rest>.+?): compare with the datasheet"]),
    "librarian.diode_series_land": ("The footprint {fp} is the one land KiCad draws for the whole series of {sym}, but "
                                    "makers put such diodes in SMA, SMB or SMC packages, and {rest}.",
                                    "Check the package in this maker's datasheet is {fp}, then release it anyway if it is.",
                                    [r"^(?:verify: )?footprint (?P<fp>\S+): KiCad draws (?P<sym>\S+) and its whole series "
                                     r"on this one land; makers put such diodes in SMA, SMB or SMC packages, and "
                                     r"(?P<rest>.+?): compare with the datasheet"]),
    "librarian.other_series_land": ("The footprint {fp} is made for the {series} series, and {mpn} is not of that "
                                    "series.",
                                    "Compare it with the land pattern in the datasheet, then release it anyway if it "
                                    "matches.",
                                    [r"^(?:verify: )?footprint: the land built is (?P<fp>\S+), made for the (?P<series>.+?) "
                                     r"series, but the part number (?P<mpn>.+?) is not of that series"]),
    "librarian.symbol_match": ("The symbol {sym} {how}.",
                               "Check its pin names and numbers against the datasheet, then release it anyway if they match.",
                               [r"^(?:verify: )?symbol (?P<sym>\S+) matched by (?P<how>.+)"]),
    "librarian.symbol_pins": ("KiCad's symbol {sym} does not match the maker's pin table on page {page} of the datasheet: "
                              "{pins}.",
                              "Open that page. If the datasheet is right, pick another symbol or have the datasheet reader "
                              "draw one; if the symbol is right, release it anyway.",
                              [r"^(?:verify: )?symbol (?P<sym>\S+) differs from the maker's pin table \(page (?P<page>\d+) of "
                               r".*?\): (?P<pins>pin .+): check the pins against the datasheet"]),
    "librarian.symbol_hidden": ("KiCad's symbol {sym} hides {pins} as not connected, but the name says it is a real "
                                "input/output pin, so it could not be wired.",
                                "Check the pin in the datasheet's pin table, then pick another symbol, or release it "
                                "anyway if you do not need that pin.",
                                [r"^(?:verify: )?symbol (?P<sym>\S+) hides (?P<pins>pin .+) as not connected, though its name"]),
    "librarian.variant_alternate": ("{mpn} is a variant's alternate part and has the base part's footprint {fp}.",
                                    "Check that {mpn} comes in that package, or give the alternate its own footprint.",
                                    [r"^(?:verify: )?variant alternate part (?P<mpn>\S+): footprint (?P<fp>\S+) is the "
                                     r"base part's"]),
    "librarian.easyeda": ("The footprint and symbol were converted from EasyEDA ({lcsc}).",
                          "Check the pads and pins against the datasheet, then release it anyway if they match.",
                          [r"EasyEDA (?P<lcsc>\S+) conversion"]),
    "librarian.check_error": ("Built the {what} from {source}, but an error stopped its checks ({error}).",
                              "Check it against the datasheet, then release it anyway if it matches; report the error.",
                              [r"^(?:verify: )?(?P<what>symbol and footprint|symbol|footprint) from (?P<source>.+?): an "
                               r"error stopped its checks \((?P<error>[^)]+)\)"]),
    "librarian.family_pinout": ("The pinout of {sym} comes from the {mpn} family table, not from this part's datasheet.",
                                "Check pins 1-3 against the datasheet, then release it anyway if they match.",
                                [r"symbol pinout (?P<sym>\S+) from the (?P<mpn>.+?) family table"]),
    "librarian.value_two_ways": ("The value {value} reads two ways: {first} with a decimal comma, {second} with a thousands comma.",
                                 "Write the value without the comma on the BOM line, or release it anyway if the part is right.",
                                 [r"^(?:verify: )?value (?P<value>.+?) reads two ways: (?P<first>.+?) or (?P<second>.+?)"
                                  r"(?:; write it without the comma| \(a decimal or a thousands comma\))"]),
    "bom.one_of_lines": ("{line} no part number, and {detail}.", "Correct the BOM line, then run again.",
                         [r"^verify: BOM line (?P<refs>.+?) is one of \d+ lines with no part number built as one part .+?, "
                          r"and (?P<detail>.+?)\.?$"]),
    "bom.fix_line": ("{line} to be corrected: {detail}.", "Correct the BOM line, then run again.",
                     [_LINE + r": (?P<detail>.+?)\.?$", r"^verify: (?P<detail>BOM lines? .+?|.+; (?:fix the BOM|write it "
                      r"in the description).*?)\.?$"]),
    # the shared store, removed on 2026-12-15 (release_check.store_holds; and any note an older ecadlib wrote about it)
    "store.removed": ("This part came from the shared store of checked parts, or was released because a store record "
                      "agreed with it, and ecadlib no longer has the store, so nobody can tell whether that record was "
                      "withdrawn.",
                      "Build the part again (`ecadlib librarian BOM --refresh PART`), or check it against the datasheet "
                      "and release it yourself.",
                      [r"^(?:verify: )?(?:this part (?:came from the shared store|was released because a shared store "
                       r"record agreed with it)|shared store\b|footprint: the BOM names \S+(?: \(\d+ pins\))? but the "
                       r"shared store's record)"]),
    # any other `verify` note, after the specific ones above (some of them come as verify notes too)
    "change.bom_edited": ("The BOM line of this released part changed ({said}), and this run could not build it again.",
                          "Read its datasheet (Read with AI, or run again with a key), or put the BOM line back. The released "
                          "version is the old line's part, so it is not used here.",
                          [r"^(?:verify: )?change: the BOM line changed \((?P<said>.+)\) and this run could not build the "
                           r"part again"]),
    "verify.other": ("A person has to check this part first: {detail}.", "Check it, then release it anyway if it is right.",
                     [r"^verify: (?P<detail>.+)"]),
    # sign-off, duplicates, Altium 365
    "approval.waiting": ("Waiting for sign-off[ ({missing})].",
                         "Ask a reviewer to approve it (Approve in step 2 of the web UI, or `ecadlib approve`).",
                         [r"^awaiting approval(?:: (?P<missing>.+))?"]),
    "approval.changed": ("The part changed after its last check.", "Run the release check again.",
                         [r"changed since the release check"]),
    "change.line_waits": ("The BOM line of this released part changed ({said}), and the part built from the new line waits "
                          "for a person. Released version {rev} is the old line's part, so it is not used here.",
                          "Look at the change (Approve or Reject in the web UI, or ecadlib part show), then approve it, or "
                          "reject it to keep version {rev} for this line. Putting the BOM line back ends it too.",
                          [r"^change control: the BOM line changed \((?P<said>.+)\) and released r(?P<rev>\d+) is the old "
                           r"line's part"]),
    "change.held": ("A change to this released part waits for a person: {detail}.",
                    "Look at it with ecadlib part show, then approve it with ecadlib part approve (release anyway cannot).",
                    [r"^change control: (?P<detail>.+?); a person approves it"]),
    "dedupe.duplicate": ("This part is a duplicate of {of}.", "Use {of} instead, or keep both on purpose.",
                         [r"duplicate of (?P<of>\S+)"]),
    "plan.old_status": ("The plan gives this part the status {status}, which only a removed feature (Altium 365 "
                        "pull, the library agent) wrote.",
                        "Build the part again: ecadlib librarian BOM --refresh PART.",
                        [r"^old status: (?P<status>\S+)"]),
    # the independent visual proof (ecadlib visual-check)
    "proof.doubt": ("The independent check is not sure about this part[: {reason}].",
                    "Compare the part with the datasheet before you approve it.",
                    [r"^proof doubt: ?(?P<reason>.*)"]),
    "proof.skipped": ("The independent check did not run[: {reason}].",
                      "Compare the pictures with the datasheet yourself before you approve it.",
                      [r"^proof skipped: ?(?P<reason>.*)"]),
    "proof.finding": ("The independent check found a problem: {what}.",
                      "Compare that detail with the datasheet before you approve it.",
                      [r"^proof: (?P<what>.+)"]),
    # anything else: shown as written, with a generic next step
    "other": ("{detail}", "Look at the part, then approve it or release anyway.", []),
}

NOTES = {"cannot be overridden": "This one cannot be released anyway.",
         "not covered by --allow": "It is new since the part was released anyway."}
OVERRIDE = re.compile(r"\s*\((cannot be overridden|not covered by --allow)\)\s*$")
# lines that quote a downloaded file's own words (a cell, a sheet's name): their own pattern first, so no other code's
# pattern can match those words (second review of the pin-out finder, 2026-12-08)
FIRST = ("datasheet.pinout_file", "datasheet.pinout_missing")
_COMPILED = [(code, re.compile(p)) for code in sorted(CODES, key=lambda c: c not in FIRST) for p in CODES[code][2]]


def _num(v):
    """0.500 -> 0.5, 2.0 -> 2; other values as written."""
    if isinstance(v, float):
        return f"{v:.3f}".rstrip("0").rstrip(".")
    s = str(v)
    return f"{float(s):.3f}".rstrip("0").rstrip(".") if re.fullmatch(r"-?\d+\.\d+", s) else s


def fill(template, values):
    """Fill {name}s; drop each [optional part] whose values are missing or empty."""
    have = {k: _num(v) for k, v in values.items() if v not in (None, "", [], ())}

    def opt(m):
        names = re.findall(r"{(\w+)}", m.group(1))
        return m.group(1) if all(n in have for n in names) else ""
    t = re.sub(r"\[([^\[\]]*)\]", opt, template)
    return re.sub(r"{(\w+)}", lambda m: have.get(m.group(1), "?"), t)


# files.no_symbol / files.no_footprint when the datasheet reader already tried and built nothing: release_check.with_reader
# puts the reader's reason first and words these two after it (no raw text maps here, so they are not in CODES)
TRIED = {"files.no_symbol": ("There is no symbol for this part yet: the datasheet reader tried and built none (why is "
                             "above).", "Fix what held the datasheet read (above), or pick a symbol from the candidates."),
         "files.no_footprint": ("There is no footprint for this part yet: the datasheet reader tried and built none (why "
                                "is above).",
                                "Fix what held the datasheet read (above), or pick a footprint from the candidates.")}


# files.no_symbol / files.no_footprint / fields.no_description with their cause, when the part's other reasons or its plan
# item know it (explain_all): most parts without a symbol have no part number to look one up with (audit 2026-12-21, U9)
NO_NUMBER = ("fields.no_part_number", "bom.unread_column", "bom.word_unread", "bom.two_ratings", "bom.not_plain_chip")
NO_NUMBER_RAW = ("fields: Manufacturer Part Number is empty", "fields: MPN is empty")
_NAME_IT = "write a standard package (SOT-23, SOIC-8, 0603) or KiCad's name of the footprint on the BOM line"
ROOT = ("bom.header_one_cell", "bom.row_shifted", "bom.unread_column")     # said first: the others may follow from them
CHIP_ROOT = ("fields.no_value", "fields.fix_value")     # and these of a resistor, capacitor or inductor: with its value it
#                                                         needs neither a part number nor a description
ONE_LINE = ("bom.unread_column", "bom.word_unread", "bom.two_ratings", "bom.not_plain_chip", "bom.one_of_lines", "bom.fix_line")   # each is
#                                                                                 written once per BOM line (explain_all)
BECAUSE = {"files.no_symbol": ("There is no symbol yet: without a part number there is nothing to look one up with.",
                               "Add the part number to the BOM line, then run again; or pick a symbol yourself."),
           "fields.no_description": ("The description is empty: without a part number none can be looked up.",
                                     "Add the part number to the BOM line, then run again; or type a description there."),
           "a bare number": ("The Value {value} can mean {value} ohm or, as the code printed on a chip resistor, {code} ohm.",
                             "Write it with its unit in the Value column, {value}R or {written}, then run again."),
           "bom.unread_column": ("{line} no part number and no value, but {its} column {col} holds {cell}. ecadlib does not read "
                                 "that column.",
                                 "If that column holds your values, rename it to Value[ (or put value = {named} under "
                                 "bom.columns in ecadlib.toml)]. If it holds part numbers, rename it to MPN. Then run again."),
           "files.no_footprint": ("There is no footprint yet: the BOM line names none that ecadlib knows.",
                                  f"W{_NAME_IT[1:]}, then run again; or pick a footprint yourself."),
           "footprint named": ("There is no footprint yet: ecadlib does not know {fp}, the one the BOM line names.",
                               f"W{_NAME_IT[1:]}, then run again; or pick a footprint yourself."),
           "footprint of a library": ("There is no footprint yet: {fp}, the one the BOM line names, is in no library "
                                      "ecadlib searched.",
                                      "If the library is your own, name its folder on the setup page (`ecadlib setup`) or with "
                                      f"--lib. If not, {_NAME_IT}. Then run again; or pick a footprint yourself."),
           "footprint of a package": ("There is no footprint yet: the BOM line says {fp}, but that alone does not tell "
                                      "ecadlib which footprint this part needs.",
                                      "Say on the BOM line what the part is (its value or its part number), then run again; "
                                      "or pick a footprint yourself."),
           "fields.no_value": ("The Value on the BOM line is {value}, which says no value.",
                               "Write the value there, then run again.")}
# a missing symbol or footprint of a part that has a number: how its datasheet gets read, by what the run noted on it
# (librarian.tried); the first that fits
HOW_TO_READ = (("datasheet: no datasheet URL known", "Add a link to its datasheet in a BOM column named Datasheet and run again, "
                "so that ecadlib can {make} one from it"),
               ("needs datasheet reader (no API key)", "Set up datasheet reading (`ecadlib setup`: with an AI key, or free with an "
                "AI assistant you already use) and run again, so that ecadlib can {make} one"),
               ("--offline: datasheet not read", "Run again without --offline, so that ecadlib can read its datasheet and {make} one"),
               ("waiting for your OK to read it with AI (after a web search for it", "Press Read with AI (it shows the cost first), so "
                "that ecadlib can search the web for its datasheet and {make} one from it"),
               ("waiting for your OK to read it with AI", "Press Read with AI (it shows the cost first), so that ecadlib can "
                "{make} one from its datasheet"),
               ("", "Have ecadlib read its datasheet and {make} one"))
# the same three when the BOM line has a distributor's order number: the part search is asked by it, so it gave nothing
BY_ORDER = {"fields.no_part_number": ("There is no manufacturer part number, and none was found by the order number (LCSC, "
                                      "DigiKey, Mouser) on the BOM line.",
                                      "Check the order number and run again (the part search may not have answered), or add the "
                                      "maker's part number to the BOM line in a column named MPN."),
            "files.no_symbol": ("There is no symbol yet: nothing was found by the order number on the BOM line.",
                                "Check the order number and run again, or add the part number to the BOM line; or pick a "
                                "symbol yourself."),
            "fields.no_description": ("The description is empty: nothing was found by the order number on the BOM line.",
                                      "Check the order number and run again, or add the part number to the BOM line; or type a "
                                      "description there.")}


def held(code, **values):
    """Reason code + values -> (text, fix). Unknown code: KeyError (every code needs a table entry)."""
    text, fix, _ = CODES[code]
    values = _derive(code, dict(values))
    return fill(text, values), fill(fix, values)


def _one_by_one(text):
    """The designators of a BOM line one by one ("C1,C4" -> C1, C4); words that are no list of them stay whole."""
    refs = [r for r in re.split(r"[\s,;]+", str(text or "")) if r]
    return refs if all(re.fullmatch(r"[A-Za-z_]+\d\S*", r) for r in refs) else [str(text).strip()]


def _refs(text):
    """The designators of a BOM line (or of two, "C1 C2 and C7"), short enough to find it by: "C1, C2, C3 (and 43 more)";
    '' for a line that has none ("?")."""
    out = []
    for line in str(text or "").split(" and "):
        refs = _one_by_one(line)
        line = f"{', '.join(refs[:3])} (and {len(refs) - 3} more)" if len(refs) > 4 else ", ".join(refs)
        out.append(line if len(line) <= 60 else line[:57].rstrip() + "...")
    return "" if set(out) <= {"", "?"} else " and ".join(out)


def _bom_line(code, v):
    """The words of a BOM line's hold (bom.*): short designators, the first two differences, whole phrases for the cases.
    lines: how many BOM lines are held for it (explain_all says it once for all of them)."""
    v["refs"] = _refs(v.get("refs"))
    many = v.get("lines", 1) > 1
    v["line"] = f"The BOM line{'s' if many else ''}{' ' * bool(v['refs'])}{v['refs']} {'have' if many else 'has'}"
    v["its"] = "their" if many else "its"
    if code in ("bom.described_differently", "bom.lines_differ"):
        said = str(v.get("differ") or v.get("cells") or v.get("lands") or "?").replace("Supplier Part Number 1 '", "order number '")
        two = re.findall(r"([^;'\"]*)(" + _CELL + r") vs (" + _CELL + r")", said)
        if two:
            said = " and ".join(f"{k.strip()} {a} vs {b}".strip() for k, a, b in two[:2]) + (" and more" if len(two) > 2 else "")
        v["differ"] = said if code == "bom.described_differently" else (
            f"they name two footprints, {said}" if v.get("lands") else f"the lines differ in {said}")
    elif code == "bom.word_unread":
        whole = v.get("where") == "Value" and v.get("word") == v.get("cell")      # (an empty Value is held too)
        v["out"] = v.get("word") if v.get("out") and not whole else None
        v["value"] = {"resistor": "10k", "capacitor": "100nF", "inductor": "10uH"}.get(v.get("kind")) if whole else None
    elif code == "bom.unread_column":
        v["named"], v["col"] = ("", "without a name") if v.get("col") == "''" else (v.get("col"),) * 2
    elif code == "bom.not_plain_chip":
        why = re.sub(r" \(another symbol, such as [^)]*\)", "", str(v.get("why") or "?"))
        why = re.sub(r"^(the BOM line says " + _CELL + r") \(.*\): a capacitor with a \+ side.*", r"\1, so it has a + side", why)
        v["why"] = re.sub(r"^the BOM line's ", "its ", re.sub(r"^the BOM line says ", "it says ", why))


def _match_words(code, how):
    """How a KiCad symbol or footprint was found, as librarian writes it -> the same in plain words."""
    also = re.search(r"but the MPN also fits (?P<other>\S+), whose pinout differs", how)
    end = re.search(r"suffix (?P<end>'[^']*')", how)
    if code == "librarian.symbol_match":
        return (f"fits this part number, but so does {also['other']}, which has other pins" if also else
                f"was found by the start of the part number. The ending {end['end']} is not in its name and can mean "
                "other pins" if end else "covers several versions of this part" if "x wildcards" in how else f"was matched by {how}")
    short = re.match(r"shortest KiCad name starting with '(?:[^':]*:)?(?P<said>[^']*)'", how)      # (not the BOM's library)
    named = re.match(r"footprint named after (?P<what>.+)", how)
    return (f"it is the shortest KiCad name that starts with '{short['said']}'" if short else
            f"KiCad named it after {named['what'].replace('the MPN', 'the part number')}" if named else f"it was found by {how}")


def _derive(code, v):
    if code.startswith("bom."):
        _bom_line(code, v)
    elif code in ("librarian.symbol_match", "librarian.footprint_guess"):
        v["how"] = _match_words(code, str(v.get("how") or "name"))
    elif code == "librarian.bom_vs_symbol_footprint":
        v["who"] = "the library's symbol names" if "symbol's" in str(v.get("who") or "symbol's") else v["who"]
    elif code == "fields.fix_value":
        v["do"] = str(v.get("do") or "?")[:1].upper() + str(v.get("do") or "?")[1:]
        v["chip"] = "a plain chip with a value needs no part number" if v["do"].startswith("Write the value") else ""
    elif code == "fields.bad_name":
        v["chars"] = f"the character{'s' if len(str(v['bad'])) > 3 else ''} {v['bad']} in it" if v.get("bad") else \
            "a line break or a tab in it"
    if code == "crosscheck.disagree":
        if v.get("detail") and not v.get("field"):
            v.update(_crosscheck_detail(v["detail"]))
        other = str(v.get("other") or "second read")
        v.setdefault("who", "The datasheet read and the standard package table" if "table" in other
                     else "The two datasheet reads")
        unit = "" if v.get("field") in ("pin count", "pin numbers", "pin names", "exposed pad", "package type") else " mm"
        for k in ("first", "second"):
            s = _num(v.get(k, "?"))
            v[k] = s + unit if unit and re.fullmatch(r"-?[\d.]+", s) else s
    elif code in ("pins.pin_without_pad", "pins.pad_without_pin"):
        k = "pins" if code == "pins.pin_without_pad" else "pads"
        one = re.fullmatch(r"[^\s,-]+", str(v.get(k) or "?"))
        v[k + "_have"] = f"{k[:-1] if one else k} {v.get(k) or '?'} {'has' if one else 'have'}"
    elif code == "parity.pad_missing":
        v.setdefault("side", "KiCad" if str(v.get("k")) == "present" else "Altium")
    elif code == "verify.datasheet_read":
        v["made"] = " and ".join(x.strip() for x in str(v.get("made") or "part").split(",") if x.strip()) or "part"
    elif code == "datasheet.no_link" and v.get("folder_note"):
        v["folder_note"] = v["folder_note"].replace("[datasheet] ", "datasheet ")
    elif code in ("files.datasheet_refused", "files.datasheet_not_pdf"):
        _refused_advice(code, v)
    elif code == "footprint.bom_disagrees":      # "X is a 1206 F but the footprint is 0603 (0603)"
        what = re.sub(r" is a (\d+) \w+ but ", r" is a \1 part, but ", str(v.get("what") or "?"))
        v["what"] = re.sub(r"(\S+) \(\1\)$", r"\1", what).replace(" chip land", " chip footprint")
    elif code == "footprint.not_in_altium":      # "B.Cu x2, Edge.Cuts x11"
        v["lost"] = re.sub(r"(?:(\w+) on )?([\w.]+) x(\d+)", lambda m: f"{m[3]} {m[1] or 'shape'}{'s' * (m[3] != '1')} on "
                           f"{m[2]}{ {'B.Cu': ' (the bottom copper)', 'Edge.Cuts': ' (the board outline)'}.get(m[2], '')}",
                           str(v.get("lost") or "?"))
    elif code == "librarian.other_makers_land":
        v["rest"] = str(v.get("rest") or "?").removesuffix(" (no case text confirms it)")
    elif code == "other":
        v["detail"] = str(v.get("detail") or "").rstrip(".") + "."
    return v


def _refused_advice(code, v):
    """The way round a refused datasheet download, as datasheet.refused_line wrote it (each version kept in plans):
    the folder named (or not there, or not set), the name to save the PDF under (from --part in older lines)."""
    from .datasheet import folder_file_name
    if not v.get("file") and v.get("part"):
        v["file"] = folder_file_name(unquote_part(v["part"]))
    if code == "files.datasheet_not_pdf":
        v.setdefault("file", v.get("bad"))
        v["problem"] = (f"cannot be read ({v['err']})" if v.get("err") else
                        "is cut off (the download stopped early)" if v.get("cut") else
                        "is not a PDF (it may be a web page saved as .pdf)")
        return
    url = f" ({v['url']})" if v.get("url") else ""
    file = f" as {v['file']}" if v.get("file") else ""
    if v.get("note"):
        note = v["note"].replace("[datasheet] ", "datasheet ")
        v["advice"] = (f"{note[:1].upper()}{note[1:]}: fix `folder` under datasheet in ecadlib.toml, then download the "
                       f"PDF in a browser{url}, save it there{file} and run again")
    elif v.get("unset"):
        v["advice"] = (f"Download the PDF in a browser{url}, set `folder` under datasheet in ecadlib.toml to a folder, "
                       f"save it there{file} and run again")
    else:
        where = f"({v['folder']})" if v.get("folder") else "(set `folder` under datasheet in ecadlib.toml)"
        v["advice"] = f"Download the PDF in a browser{url}, save it{file} in your datasheet folder {where} and run again"


def _crosscheck_detail(detail):
    """First disagreement of a crosscheck.summary_line: "<against>: pitch read 0.5, table 0.65; ..." -> values. Pin
    names come as "pin names read 2 GND; 4 GND, second read 2 #2; 4 #4": a value may hold "; " itself, so the second
    value has as many "; "-parts as the first (crosscheck lists the same pins on both sides) and the line's other parts
    after it ("; standard:SOIC-8 agrees ...", "; held: ...") stay out (FA-20H, MCP test 2026-12-01: the hold said "the
    numbers (? vs ?)"; review 2026-12-01: a value ran to the end of the line)."""
    m = re.search(r"(?:^|: |; )(?P<field>[a-z ]+?) read (?P<first>[^,:]+), (?P<other>table|second read) (?P<rest>.+)",
                  detail)
    if not m:
        return {"field": "the numbers", "first": "?", "second": "?"}
    v = {k: m.group(k).strip() for k in ("field", "first", "other")}
    v["second"] = "; ".join(m.group("rest").split("; ")[:v["first"].count("; ") + 1]).strip()
    return v


def _read(reason):
    """A raw reason string -> its code, the values its pattern finds, the note, the raw string."""
    raw = str(reason or "").strip()
    note = ""
    m = OVERRIDE.search(raw)
    body = raw
    if m:
        note, body = NOTES[m.group(1)], raw[:m.start()]
    for code, rx in _COMPILED:
        hit = rx.search(body)
        if hit and code == "bom.fix_line" and (own := _OF_LINE.match(body)):
            inner, v = _read(own["said"])[:2]
            if inner.startswith("librarian."):
                return inner, {**v, "refs": own["refs"], "of_line": True}, note, raw
        if hit:
            return code, {k: v for k, v in hit.groupdict().items() if v is not None}, note, raw
    return "other", {"detail": clean(re.sub(r"^[a-z0-9_]+: ", "", body))}, note, raw


def _said(code, values, note, raw):
    text, fix = held(code, **values)
    if values.get("of_line"):
        refs = _refs(values["refs"])
        text = f"BOM line{'s' * (values.get('lines', 1) > 1)}{' ' * bool(refs)}{refs}: {text}"
    return {"code": code, "text": clean(text), "fix": fix, "note": note, "raw": raw}


def explain(reason):
    """A raw reason string (plan.json hold_reasons, librarian review lines, verify notes) -> {code, text, fix, note,
    raw}. Never raises; unmatched text gets code "other" and is shown as written (cleaned)."""
    return _said(*_read(reason))


def _bom_footprint(item):
    """The footprint name the item's BOM line gives and no source knows ('' when it gives none), as the librarian noted
    it; None when the item does not say."""
    for t in ((item or {}).get("librarian") or {}).get("tried") or []:
        m = re.match(r"kicad: no footprint for (?P<fp>" + _CELL + r")", str(t))
        if m:
            fp = m["fp"][1:-1].strip()
            return "" if fp == str(item.get("name") or "").strip() else fp
    return None


def _field(item, name):
    """A plan item's parameter, '' when it has none."""
    return next((str(p.get("value") or "").strip() for p in (item or {}).get("parameters") or []
                 if isinstance(p, dict) and p.get("name") == name), "")


def _how_to_read(item, make):
    tried = " ".join(str(t) for t in ((item or {}).get("librarian") or {}).get("tried") or [])
    return next(how for said, how in HOW_TO_READ if said in tried).replace("{make}", make)


def _package_name(text):
    """Is this footprint text a package's name ecadlib reads (0603, SOT223, SO8)?"""
    from . import stdparts as SP
    return bool(SP.chip_size(text) or any(SP.named_package(text)) or any(SP.ic_package(text, defaults=False)))


# the librarian's line on a KiCad file that did not come, for a reason that passes (kicad_import.fetch): without the symbol's
# file neither half is taken from KiCad, without the footprint's only that one (its checks stopped: librarian.check_error)
_PASSES = r".*: (?:HTTP (?:429|5\d\d)\b|(?:Read|Connect)?Timeout\b|ConnectionError\b|ChunkedEncodingError\b|ReadTimeoutError\b|" \
          r"ProtocolError\b|IncompleteRead\b)"
_NO_LIST = r"^kicad: library index unavailable \("
_NOT_SENT = r"^kicad: (?:failed \(OSError: kicad-%s/|library index unavailable \()" + _PASSES
KICAD_FILE = {"files.no_symbol": re.compile(_NOT_SENT % "symbols"),
              "files.no_footprint": re.compile(_NOT_SENT % "(?:symbols|footprints)"),
              "librarian.check_error": re.compile(r"^kicad: failed \(OSError: kicad-(?:symbols|footprints)/" + _PASSES)}


def kicad_not_sent(code, tried):
    """The line of a part's `tried` that says KiCad's server did not send what this held reason (code) misses, or None."""
    return next((str(t) for t in tried or () if KICAD_FILE[code].match(str(t))), None) if code in KICAD_FILE else None


def _open_number(item):
    """(value, ohms by the chip code) of a resistor whose Value is three or four digits and that has no description ('220':
    220 ohm, or the code for 22 ohm; librarian.mark_plain_ohms); ('', None) for any other part."""
    from .mpn_decode import _eia
    value = _field(item, "Value")
    ohms = _eia(value) if re.fullmatch(r"[1-9]\d{2,3}", value) else None
    return (value, ohms) if ohms and str((item or {}).get("folder") or "").endswith("Resistors") else ("", None)


def _because(e, v, bare, item):
    """An explained reason (v: its values) with the cause that the part's other reasons (bare: it has no part number) or
    its plan item know (BECAUSE, BY_ORDER)."""
    code, values = e["code"], {}
    if code in BY_ORDER and bare and _field(item, "Supplier Part Number 1"):                      # (LCSC C129366)
        return dict(e, text=BY_ORDER[code][0], fix=BY_ORDER[code][1])
    if code == "librarian.bom_vs_symbol_footprint":           # which of the two the part has now
        fp = str(((item or {}).get("source") or {}).get("footprint") or "").split(":", 1)[-1]
        same = "the symbol's" if "symbol" in v["who"] else "that one"
        return _said(code, {**v, "used": same if fp == v["sym"] else fp}, e["note"], e["raw"])
    how = _how_to_read(item, "draw" if code == "files.no_symbol" else "build")
    lost = kicad_not_sent(code, ((item or {}).get("librarian") or {}).get("tried"))
    if lost and (code != "librarian.check_error" or (v.get("source"), v.get("error")) == ("kicad", "OSError")):
        # (gitlab.com is left alone for up to an hour once the list of names did not come: librarian.KiCadLibrary)
        no_list = re.match(_NO_LIST, lost)
        when = "in an hour" if no_list else "in a few minutes"
        why = f"{'the list of KiCad library parts' if no_list else 'a KiCad library file for this part'} did not come. KiCad's server (gitlab.com) was too busy or could not be reached."
        if code == "librarian.check_error":
            return dict(e, text=f"The {v['what']} from KiCad could not be checked: {why}",
                        fix=f"Run again {when}: the part is then built again. Or check it against the datasheet, then release "
                            f"it anyway if it matches.", again=True)
        half = code.rpartition("_")[2]
        return dict(e, text=f"There is no {half} yet: {why}",
                    fix=f"Run again {when}. If it still does not come: " +
                        ("" if bare else f"{how[0].lower()}{how[1:]}, or ") + f"pick a {half} yourself.", again=True)
    if code == "files.no_symbol" and not bare:
        return dict(e, fix=how + ", or pick a symbol yourself.")
    if code == "files.no_footprint":
        fp = _bom_footprint(item)
        if fp is None:
            how = "Add the part number or a link to its datasheet to the BOM line, then run again;" if bare else how + ","
            return dict(e, fix=how + " or pick a footprint yourself.")
        if fp:
            code, values = ("footprint of a library" if ":" in fp else "footprint of a package" if _package_name(fp) else
                            "footprint named"), {"fp": repr(fp)}
    elif code == "bom.unread_column" and "Value" in ((item or {}).get("cleared") or ()):       # (the line has no Value)
        values = _derive(code, dict(v))
    elif code == "fields.no_value" and _field(item, "Value"):       # (TBD: the placed part does not show it)
        values = {"value": repr(_field(item, "Value"))}
    elif code == "fields.no_description" and (n := _open_number(item))[0]:
        n, ohms = n
        k = next((f"{ohms / size:g}{u}" for u, size in (("M", 10 ** 6), ("k", 10 ** 3)) if ohms >= size), "")
        code, values = "a bare number", {"value": n, "code": k or ohms, "written": k or f"{ohms}R"}
    elif code not in ("files.no_symbol", "fields.no_description") or not bare:
        return e
    text, fix = BECAUSE[code]
    if e["code"] == "files.no_footprint" and not bare:      # it has a part number
        fix = f"{how}, or pick a footprint yourself." if code == "footprint of a package" else f"{fix} Or {how[0].lower()}{how[1:]}."
    return dict(e, text=clean(fill(text, values)), fix=fill(fix, values))


def explain_all(reasons, item=None):
    """Several raw reasons -> explained, one per distinct sentence: the same said of several BOM lines is one, with all
    their designators. item: the plan item they are of, for a cause it knows (_because)."""
    got, lines = {}, {}
    for code, v, note, raw in map(_read, reasons or []):
        key = (note, *held(code, **{**v, "refs": ""})) if code in ONE_LINE or v.get("of_line") else raw  # (the sentence without its line)
        got.setdefault(key, (code, v, note, raw))
        lines.setdefault(key, {})[v.get("refs", "")] = _one_by_one(v.get("refs", "").strip("?"))
    for key, refs in lines.items():
        if len(refs) > 1:
            got[key][1].update(lines=len(refs) - ("" in refs), refs=", ".join(dict.fromkeys(sum(refs.values(), []))))
    out, seen = [], set()
    bare = any(code in NO_NUMBER or raw.startswith(NO_NUMBER_RAW) for code, _, _, raw in got.values())
    for code, v, note, raw in got.values():
        e = _because(_said(code, v, note, raw), v, bare, item)
        if (e["text"], e["fix"]) not in seen:
            seen.add((e["text"], e["fix"]))
            out.append(e)
    chip = str((item or {}).get("folder") or "").rsplit("/", 1)[-1] in ("Resistors", "Capacitors", "Inductors")
    root = ROOT + CHIP_ROOT * chip
    out.sort(key=lambda e: e["code"] not in root)
    if len(out) > 1 and out[0]["code"] in root:
        out[0]["fix"] += " Do this first: it may settle the other reasons too."
    return out


# ---------------------------------------------------------------- errors
ERRORS = {
    "file_not_found": ("{what} was not found[: {name}].", "Check the name and the folder, then try again."),
    "not_a_bom": ("{name} does not look like a BOM.", "Use a CSV or XLSX with at least a part number or value column."),
    "no_plan": ("There is no library plan here yet.", "Fill the library from a BOM first (ecadlib librarian BOM.csv)."),
    "no_api_key": ("No model API key is set, so datasheets cannot be read.",
                   "Add a key (ecadlib init shows how), or work with the standard parts and KiCad libraries only."),
    "network": ("{host} could not be reached.", "Check the internet connection or the proxy, or run with --offline."),
    "permission": ("ecadlib is not allowed to write {name}.", "Pick a folder you can write to, or fix its permissions."),
    "locked": ("Someone else is changing this library right now.", "Wait a moment and try again."),
    "bad_value": ("{what} is not valid[: {why}].", "Fix it and try again."),
    "missing_package": ("The Python package {name} is not installed.",
                        "Install it with pip install {name} and try again; `ecadlib doctor` checks every package."),
    "unexpected": ("Something went wrong[ ({what})].", "Run `ecadlib report-bug` to report it (you see the text before anything is sent); --debug shows the traceback."),
}


def error(code, **values):
    text, fix = ERRORS[code]
    return fill(text, values), fill(fix, values)


def friendly_error(exc):
    """Exception -> (text, fix): one line each, no traceback, no absolute path."""
    import errno, os
    name = lambda p: os.path.basename(str(p or "").rstrip("/\\")) or str(p or "")
    if isinstance(exc, FileNotFoundError):
        return error("file_not_found", what="A file", name=name(exc.filename))
    if isinstance(exc, PermissionError):
        return error("permission", name=name(exc.filename) or "that folder")
    if isinstance(exc, (ConnectionError, TimeoutError)) or type(exc).__name__ in ("URLError", "timeout"):
        host = getattr(getattr(exc, "reason", None), "host", None) or "The server"
        return error("network", host=host)
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return error("unexpected", what="the disk is full")
    if isinstance(exc, ModuleNotFoundError) and exc.name and not exc.name.startswith("ecadlib"):   # not installed:
        top = exc.name.split(".")[0]                                                       # the fix, not a bug report
        return error("missing_package", name={"PIL": "pillow", "yaml": "pyyaml", "fitz": "pymupdf"}.get(top, top))
    if isinstance(exc, ValueError):
        return error("bad_value", what="A value", why=clean(str(exc))[:160])
    return error("unexpected", what=clean(f"{type(exc).__name__}: {exc}")[:160])


# ---------------------------------------------------------------- clean text
INTERNAL = ("plan.json", "ds_route", "stdparts", "crosscheck", "release_check", "footprint_check", "kicad_import",
            "symbol_layout", "hold_reasons")
_MOD = r"ecadlib\.(?!(?:toml|xlsx|csv|json|zip|pretty|kicad_sym|kicad_dbl|sqlite)\b)[a-z_]+\b"   # not a library's file
_ROOT_NAMES = (r"home|Users|tmp|var|etc|opt|usr|mnt|srv|private|root|Volumes|media|run|data|workspace|"
               r"workspaces|nix|github|builds?|sessions|proc|dev|sys|lib")
_WSEP = r"(?:\\\\|\\|/)"                         # a Windows separator: \, / (Path.as_posix()) or a repr'd \\
_EXT = r"\.[A-Za-z][A-Za-z0-9_]{0,9}"            # .json, .kicad_sym
_SEG = r"[^\s\\/:'\"]+"                          # a folder name without a space
_WCH = r"[^\s\\/:'\"(),;]"
_WORD = r"(?!" + _WCH + r"*" + _EXT + r"(?!" + _WCH + r"))" + _WCH + r"+"   # a word of a folder name: no file name
_MULTI = _WORD + r"(?: " + _WORD + r")+"         # a folder name with single spaces ("John Smith", "OneDrive - Acme")
_FILE = r"[^\s\\/:'\"]*" + _EXT + r"(?![A-Za-z0-9_])"
_START = r"(?:[A-Za-z]:" + _WSEP + r"|/(?i:" + _ROOT_NAMES + r")/)"
# A quoted path (an OSError's repr'd file name) runs to its closing quote, spaces and all. Unquoted, a folder name
# with spaces only inside a path that ends in a file name with an extension, and only when no word of it is a file
# name or holds ( , ; - so "/home/me/plan.json and/or the cache" stops at plan.json. Else the strict space-free forms.
_ABS = re.compile(r"(?<![\w.:/])(?:(?<=')" + _START + r"[^'\r\n]*[^'\r\n\\/](?=')"
                  r"|(?<=\")" + _START + r"[^\"\r\n]*[^\"\r\n\\/](?=\")"
                  r"|/(?i:" + _ROOT_NAMES + r")/(?:" + _SEG + r"/)*" + _MULTI + r"/(?:(?:" + _MULTI
                  + r"|" + _SEG + r")/)*" + _FILE
                  + r"|[A-Za-z]:" + _WSEP + r"(?:" + _SEG + _WSEP + r")*" + _MULTI + _WSEP + r"(?:(?:" + _MULTI + r"|"
                  + _SEG + r")" + _WSEP + r")*" + _FILE
                  + r"|/(?:[\w.@+-]+/)+[\w.@+-]+"
                  r"|[A-Za-z]:" + _WSEP + r"(?:[^\s\\/]+" + _WSEP + r")+[^\s\\/]+)")
_MODULE = re.compile(r"\s*\((?:see |via |from |by )?" + _MOD + r"[^)]*\)|\b" + _MOD)


_ROOTS = re.compile(r"/(" + _ROOT_NAMES + r")/", re.I)


def _is_path(s):
    """A real absolute path, not an active-low pin name such as "/RESET/EN" or "/CS/SHDN": a Windows drive, a
    known root (/home, /Users, /tmp ...), three or more parts, or a file name with an extension."""
    if not s.startswith("/"):
        return True                                   # C:\...
    parts = s.strip("/").split("/")
    return bool(_ROOTS.match(s + "/")) or len(parts) >= 3 or bool(re.search(r"\.[A-Za-z0-9]{1,5}$", parts[-1]))


def clean(text):
    """Absolute paths -> file name; "(ecadlib.stdparts)"-style module mentions removed."""
    t = _ABS.sub(lambda m: re.split(r"[\\/]", m.group(0))[-1] if _is_path(m.group(0)) else m.group(0), str(text or ""))
    t = re.sub(r"\s*\((?:%s)\)" % "|".join(map(re.escape, INTERNAL)), "", t)        # "(kicad_import)" notes
    return re.sub(r"\s{2,}", " ", _MODULE.sub("", t)).strip()


def leaks(text):
    """Internal names and absolute paths found in user-facing text (for tests): [str]."""
    t = str(text or "")
    out = [n for n in INTERNAL if n in t]
    out += re.findall(r"\b" + _MOD, t) + [p for p in _ABS.findall(t) if _is_path(p)]
    return out
