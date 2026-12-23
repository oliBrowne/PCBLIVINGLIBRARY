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


SOURCES = {"store": "shared store (removed)", "kicad": "KiCad library", "local": "your library", "easyeda": "EasyEDA", "standard": "standard parts",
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

CODES = {
    # files (release check rule `files`; cannot be released anyway)
    "files.no_symbol": ("There is no symbol for this part yet.",
                        "Pick a symbol from the candidates, or let the datasheet reader draw one.",
                        [r"^files: no symbol model", r"^no symbol found"]),
    "files.no_footprint": ("There is no footprint for this part yet.",
                           "Pick a footprint from the candidates, or let the datasheet reader build one.",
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
    "pins.no_pins": ("The symbol has no pins.", "Pick another symbol.", [r"^pins: symbol has no pins"]),
    "pins.no_pads": ("The footprint has no pads.", "Pick another footprint.", [r"^pins: footprint has no pads"]),
    "pins.pin_without_pad": ("Symbol {pins_have} no pad on the footprint.",
                             "Pick a footprint that matches the symbol's pin numbers, or release anyway if those pins are not connected.",
                             [r"^pins: symbol pins without a pad: (?P<pins>.+)"]),
    "pins.pad_without_pin": ("Footprint {pads_have} no pin on the symbol.",
                             "Pick a symbol that has those pins, or a footprint that matches; mounting pads are fine.",
                             [r"^pins: pads without a symbol pin: (?P<pads>.+)"]),
    "pins.shared_number": ("Symbol pin number {n} carries {k} different signals ({names}), so they would be joined "
                           "on one pad.",
                           "Check the pin table: give each signal its own pin number, then fill the library again.",
                           [r"^pins: pin number (?P<n>\S+) is used by (?P<k>\d+) different signals: (?P<names>.+)"]),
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
    "footprint.no_pin1": ("No pad is numbered 1, so pin 1 cannot be found.",
                          "Number the pads as the datasheet does, or pick another footprint.",
                          [r"no pad numbered 1", r"^footprint: no pin 1 pad"]),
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
                               "Add a courtyard around the pads and body, or pick another footprint.",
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
    "librarian.bom_vs_symbol_footprint": ("The BOM names the footprint {bom}, but the symbol's Footprint property says {sym}.",
                                          "Check which package the part comes in, and fix the BOM or pick the right footprint.",
                                          [r"^(?:verify: )?footprint: the BOM names (?P<bom>\S+) but the symbol's Footprint "
                                           r"property is (?P<sym>\S+): check which package"]),
    "librarian.chip_size_clash": ("The footprint built is a {have} chip, but the BOM's {where} says {said}.",
                                  "Check which size the part is, then fix the BOM's footprint or its {where}.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>\S+) \(\S+\) but the BOM "
                                   r"(?P<where>description|value) says (?P<said>\S+) "]),
    "librarian.size_code_clash": ("The footprint built is a {have} chip, but the part number {mpn} is an {said}.",
                                  "Check which size the part is, then fix the BOM's footprint or its part number.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>\S+) \(\S+\) but the part number "
                                   r"(?P<mpn>\S+) is an (?P<said>\S+):"]),
    "librarian.source_package_clash": ("The footprint built is {have}, but the {where} names {said}.",
                                       "Check which package the part has in its datasheet, then fix the BOM line or "
                                       "pick the right footprint.",
                                       [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but the "
                                        r"(?P<where>BOM footprint|BOM description|BOM value|part search package|"
                                        r"part search description|part number|part number's .+? package code '\w+') (?:names|says) (?P<said>.+?) \("]),
    "librarian.read_land_clash": ("The footprint built is {have}, but this part's datasheet read gives {said}.",
                                  "Check which package the part has in its datasheet, then fix the BOM line or pick "
                                  "the right footprint.",
                                  [r"^(?:verify: )?footprint: the land built is (?P<have>.+?) but this part's datasheet "
                                   r"read gives (?P<said>.+?): check which package"]),
    "librarian.package_unconfirmed_searched": ("Only the BOM says which package {mpn} has (its {said}): {why}.",
                                               "Compare the footprint with the datasheet and release the part "
                                               "yourself, or fix the BOM line.",
                                               [r"^(?:verify: )?package: only this BOM says which package (?P<mpn>.+?) has "
                                                r"\(its (?P<said>.+?); land built: .+?\) and "
                                                r"(?P<why>a do-not-populate line is not looked up in any part search|"
                                                r"the part search lists this number under several makers, so no listing "
                                                r"is this part's|the part search's listing does not name this package "
                                                r"\(.+?\)|the part search found no listing of this part number):"]),
    "librarian.package_unconfirmed": ("Only the BOM says which package {mpn} has (its {said}); no part search has "
                                      "confirmed it.",
                                      "Add a free DigiKey or Mouser key and run again, so the part search can confirm "
                                      "the package. Or compare the footprint with the datasheet and release the part "
                                      "yourself.",
                                      [r"^(?:verify: )?package: only this BOM says which package (?P<mpn>.+?) has "
                                       r"\(its (?P<said>.+?); land built: "]),
    "librarian.package_not_plain": ("The part search's listing of {mpn} says {said}, and the footprint built "
                                    "is another form of it.",
                                    "Compare the footprint with the datasheet, then pick the right one or release the "
                                    "part yourself.",
                                    [r"^(?:verify: )?package: the part search's listing of (?P<mpn>.+?) says (?P<said>.+?) "
                                     r"\(.+\), which is not the land built \(.+?\): compare "]),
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
    "librarian.land_kind_clash": ("The part is filed under {cat}, but its footprint {land} is another kind's land.",
                                  "Check which part the BOM line is, then fix its value, description or footprint.",
                                  [r"^(?:verify: )?footprint: the part is filed under (?P<cat>\w+) but the land built "
                                   r"is (?P<land>\S+), another kind's land"]),
    "datasheet.tab_stub_drawn": ("The datasheet's drawing places lead {lead}, but the BOM's package and the datasheet's "
                                 "two-lead name say it is the middle lead cut short under the tab, so the land "
                                 "{package} has no pad for it.",
                                 "Check on the datasheet's drawing that lead {lead} is cut short under the tab. If it "
                                 "is a full lead, pick a land with a pad for it.",
                                 [r"^(?:verify: )?footprint: the drawing places lead (?P<lead>\S+), which "
                                  r"(?P<package>\S+) has no pad for: "]),
    "datasheet.tab_stub_unnamed": ("Lead {lead}, on the tab's net, was taken as the middle lead cut short under the tab "
                                   "from the BOM's package {bom} alone; the datasheet's own words do not name that "
                                   "package.",
                                   "Check on the datasheet's drawing that lead {lead} is cut short under the tab. If it "
                                   "is a full lead, pick a land with a pad for it.",
                                   [r"^(?:verify: )?footprint: lead (?P<lead>\S+), on the tab's net, was taken as the "
                                    r"middle lead cut short under the tab on the BOM's '?(?P<bom>[^' ]+)'? and "]),
    "datasheet.land_in_notes": ("The datasheet read gives the maker's recommended land only in its notes ({land}), so it "
                                "could not be built from.",
                                "Compare any footprint used here with that land, on the datasheet's land pattern page.",
                                [r"^(?:verify: )?footprint: the datasheet read gives the maker's recommended land in its notes only "
                                 r"\(\"(?P<land>.+)\"\); compare"]),
    "datasheet.bridge_land": ("The datasheet prints no hole or pad size for this {case} case, so KiCad's land {package} "
                              "was used ({drill} mm holes, {pad} mm pads), with the pins numbered as KiCad numbers "
                              "that case: + first, - last.",
                              "If the maker recommends other holes or pads for this case, change them with "
                              "ecadlib fp-edit; check the + and - pins against the markings on the case.",
                              [r"^(?:verify: )?footprint: the datasheet prints no hole or pad size for its "
                               r"(?P<case>\S+) case, so KiCad's (?P<package>\S+) land was used \((?P<drill>[\d.]+) mm "
                               r"holes, (?P<pad>[\d.]+) mm pads\)"]),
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
    "librarian.value_clash": ("The Value {value} does not match the value in the {where}.",
                              "Check which value the part is, then fix the BOM's value or description.",
                              [r"^(?:verify: )?value: Value (?P<value>.+?) but the (?P<where>BOM description|"
                               r"part search description) .* names another value"]),
    "librarian.kind_word_clash": ("The part is filed under {cat}, but the BOM description calls it a {said}.",
                                  "Check which part the BOM line is, then fix its value or description.",
                                  [r"^(?:verify: )?part kind: filed under (?P<cat>\w+) but the BOM description .* "
                                   r"names an? (?P<said>\w+): check which part the BOM line is"]),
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
    "librarian.maker_clash": ("The BOM names the maker {bom}, but {said}.",
                              "Check whose part it is, then fix the BOM's maker or part number.",
                              [r"^(?:verify: )?maker: the BOM names (?P<bom>.+?) but (?P<said>the part (?:number|search) "
                               r".+?): check whose part it is"]),
    "librarian.thermistor_type": ("Nothing says whether this thermistor is NTC or PTC, so no symbol was chosen.",
                                  "Write NTC or PTC in the BOM line's description (or add the part number), then run again.",
                                  [r"^(?:verify: )?thermistor: NTC or PTC is not said"]),
    "librarian.sensor_kind": ("It is not clear whether this is a thermistor or a varistor: {detail}.",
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
    # fields (rule `fields`)
    "fields.no_datasheet": ("There is no datasheet link.", "Add the datasheet link to the BOM line or the part.",
                            [r"^fields: no datasheet link"]),
    "fields.no_description": ("The description is empty: no part source had one (ecadlib does not make one up).",
                              "Type the maker's or distributor's description, e.g. \"MOSFET N-CH 30 V 5 A SOT-23\" "
                              "or \"16MHz 20pF ±10ppm SMD3225-4P crystal\".",
                              [r"^fields: Description is empty"]),
    "fields.empty": ("{field} is empty.", "Fill in {field} on the BOM line or the part.",
                     [r"^fields: (?P<field>.+?) is empty"]),
    # parity (rule `parity`: the KiCad and Altium files of the part read back differently)
    "parity.pad_count": ("The KiCad footprint has {kicad} pads and the Altium one {altium}.",
                         "Fill the library again so both are written from the same footprint; report it if they still differ.",
                         [r"^(?:parity: )?(?:export: )?footprint pad count: KiCad (?P<kicad>\S+) / Altium (?P<altium>\S+)"]),
    "parity.pad_missing": ("Pad {pad} is in the {side} footprint only.",
                           "Fill the library again so both are written from the same footprint; report it if they still differ.",
                           [r"^(?:parity: )?(?:export: )?pad (?P<pad>\S+) missing: KiCad (?P<k>\S+) / Altium (?P<al>\S+)"]),
    "parity.pin_pad": ("Pin {pin} has a pad in one of KiCad and Altium but not in the other.",
                       "Fill the library again; report it if the pin still maps differently.",
                       [r"^(?:parity: )?(?:export: )?pin (?P<pin>\S+) pad: "]),
    "parity.symbol": ("The KiCad and Altium symbols differ: pin {pin} {field} is {kicad} in KiCad and {altium} in Altium.",
                      "Fill the library again; report it if the symbols still differ.",
                      [r"^(?:parity: )?(?:export: )?pin (?P<pin>\S+) (?P<field>name|electrical type|missing): KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.courtyard": ("The courtyard differs between KiCad ({kicad}) and Altium ({altium}).",
                         "Fill the library again; report it if they still differ.",
                         [r"^(?:parity: )?(?:export: )?courtyard \w+: KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.model3d": ("The 3D model differs between KiCad ({kicad}) and Altium ({altium}).",
                       "Attach the 3D model to both, or fill the library again.",
                       [r"^(?:parity: )?(?:export: )?3D model presence: KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.pad": ("Pad {pad} {field} differs: KiCad {kicad}, Altium {altium}.",
                   "Fill the library again so both are written from the same footprint; report it if they still differ.",
                   [r"^(?:parity: )?(?:export: )?pad (?P<pad>\S+) (?P<field>[A-Za-z /]+?): KiCad (?P<kicad>.+?) / Altium (?P<altium>.+?)(?: \(|$)"]),
    "parity.other": ("KiCad and Altium differ: {what}[ {field}][ (KiCad {kicad}, Altium {altium})].",
                     "Fill the library again; report it if they still differ.",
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
    "datasheet.standard_land": ("The datasheet read named the standard package {package} ({why}), so its checked land was used "
                                "instead of the pads read from the drawing.",
                                "Check the package code on the datasheet's drawing is {package}.",
                                [r"standard land: the datasheet read identified (?P<package>\S+) \(.*\); (?P<why>.+?), so the checked standard land"]),
    "datasheet.dip_rescue": ("The datasheet prints no hole or land for this DIP, so KiCad's plain DIP land "
                             "{package} was used for the BOM's DIP.",
                             "Check the part's rows (300 or 600 mil) on the datasheet and that it has no lead-form "
                             "option such as gull-wing leads.",
                             [r"standard land: KiCad's (?P<package>\S+) \(.*\); .*\. Check the part's rows"]),
    "datasheet.maker_land_kept_standard": ("The datasheet prints the maker's own land, but {why}, so the checked standard land "
                                           "{package} was used.",
                                           "Nothing to do unless you want the maker's pads: compare the footprint with the "
                                           "datasheet's land drawing.",
                                           [r"maker land: the datasheet prints its own land, but (?P<why>.+); the standard land (?P<package>\S+) is used"]),
    "datasheet.maker_land_waiting": ("The datasheet prints the maker's own land. It replaces the standard land {package} once "
                                     "a second read of the land drawing agrees with it pad by pad; that read is still owed.",
                                     "Have your assistant answer the request named here, then run again: {why}.",
                                     [r"maker land: (?P<why>.+); the maker's land replaces the standard land (?P<package>\S+) when that read agrees"]),
    "datasheet.maker_land_pins": ("A second read of the datasheet disagrees with the symbol's pins ({said}), so the part is "
                                  "held and the standard land stays.",
                                  "Check the symbol's pins against the datasheet's pin table, then release it anyway if "
                                  "they match.",
                                  [r"maker land: a second read of the datasheet disagrees on the pins \((?P<said>.+)\): check the symbol"]),
    "datasheet.not_this_part": ("The datasheet read may not be this part's ({why}), so a person confirms it before release.",
                                "Open the PDF and check it names this part and its package, then release it anyway if "
                                "it does.",
                                [r"datasheet: a person confirms the PDF read is this part's \((?P<why>.+)\)"]),
    "datasheet.assistant_read": ("Your assistant read this datasheet, so its own review cannot release the part: a person "
                                 "compares the read with the PDF.",
                                 "Open the PDF beside the symbol and footprint and compare them, then release it anyway if "
                                 "they match. A read through an API key is checked independently.",
                                 [r"datasheet: a person compares this read with the PDF \(your assistant read it, so its own "
                                  r"review is not an independent check\)"]),
    "datasheet.joined_land": ("The maker's land joins pins {pins} into one pad, so that pad was built instead of the standard "
                              "package's separate pads, and the symbol has one pin for it.",
                              "Check on the datasheet's land drawing that those pins share the pad.",
                              [r"joined_pins: pins (?P<pins>[\w.+-]+(?:,[\w.+-]+)*) and the exposed pad are one pad"]),
    "datasheet.sides_unlike_standard": ("The datasheet's pin figure puts the pins on the sides differently from the standard "
                                        "package {package}, so its land would put pads where the part has none.",
                                        "Check the pins on each side against the datasheet's pin figure.",
                                        [r"pin sides: the read's pins per side differ from the standard package (?P<package>\S+?)'s rows"]),
    "datasheet.tab_joined": ("The datasheet numbers the tab {tab}, on pin {lead}'s net. The checked land numbers the tab {lead}, so "
                             "the symbol has no pin {tab}.",
                             "Check in the datasheet's pin table that the tab and pin {lead} are the same connection.",
                             [r"tab: the datasheet numbers the tab (?P<tab>\S+), on pin (?P<lead>\S+)'s net"]),
    "datasheet.tab_cut_lead": ("The datasheet numbers the tab {tab} and lead {lead} is cut (N.C.). The checked land numbers the "
                               "tab {lead}, so the tab pad was numbered {tab}, as the datasheet does.",
                               "Check in the datasheet's pin table that pin {lead} is N.C. and the tab is pin {tab}.",
                               [r"tab: the datasheet numbers the tab (?P<tab>\S+), and lead (?P<lead>\S+) is cut"]),
    "datasheet.tab_cut_pin": ("Pin {pin} of the datasheet's pin table is N.C. on a cut lead, which has no pad on the land, so "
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
    # a read that came back but built nothing: it failed its own checks, or left a size the datasheet does not print
    # (ESP32-S3-MINI-1's pad count, R-78E's pads with no size: MCP test 2026-12-15); trying again later changes nothing
    "datasheet.read_held": ("The datasheet read built nothing: {why}.",
                            "Check that against the datasheet: fix the read where the datasheet shows what is missing, "
                            "or pick a footprint by hand where it does not.",
                            [r"datasheet(?: reader)?: failed \(DatasheetError: (?P<why>(?:held|no footprint): .+)\)"]),
    "datasheet.failed": ("Reading the datasheet failed[ ({why})].",
                         "Try again later, or pick a footprint by hand.",
                         [r"datasheet(?: reader)?: failed \((?P<why>.+)\)"]),
    # how the librarian found the part (review lines)
    "librarian.lcsc_mismatch": ("The BOM's LCSC number {lcsc} is the {got}, not the {mpn}.",
                                "Fix the LCSC number on the BOM line.",
                                [r"LCSC (?P<lcsc>\S+) is (?P<got>\S+), not (?P<mpn>[^\s:;,]+)"]),
    "librarian.footprint_guess": ("The footprint {fp} was chosen by {how}, not taken from the datasheet.",
                                  "Compare it with the land pattern in the datasheet, then release it anyway if it matches.",
                                  [r"^(?:verify: )?footprint (?P<fp>\S+) chosen by (?P<how>.+?): compare"]),
    "librarian.assistant_pick": ("Your assistant picked the {kind} {source}; no person has looked at it yet.",
                                 "Compare it with the datasheet, then release the part if it matches, or pick another "
                                 "{kind}.",
                                 [r"^(?:verify: )?your assistant picked the (?P<kind>symbol|footprint) (?P<source>.+), "
                                  r"no person has: compare"]),
    "librarian.other_makers_land": ("The footprint {fp} is the one KiCad drew for {theirs}'s part of this number; {rest}",
                                    "Check the package in this maker's datasheet is {fp}, then release it anyway if it is.",
                                    [r"^(?:verify: )?footprint (?P<fp>\S+): KiCad's symbol is (?P<theirs>.+?)'s part[;,] "
                                     r"(?P<rest>.+?): compare with the datasheet"]),
    "librarian.diode_series_land": ("The footprint {fp} is the one land KiCad draws for the whole series of {sym}, but "
                                    "makers put such diodes in SMA, SMB or SMC packages, and {rest}.",
                                    "Check the package in this maker's datasheet is {fp}, then release it anyway if it is.",
                                    [r"^(?:verify: )?footprint (?P<fp>\S+): KiCad draws (?P<sym>\S+) and its whole series "
                                     r"on this one land; makers put such diodes in SMA, SMB or SMC packages, and "
                                     r"(?P<rest>.+?): compare with the datasheet"]),
    "librarian.symbol_match": ("The symbol {sym} was matched by {how}.",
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
                                [r"symbol pinout (?P<sym>\S+) from the (?P<mpn>\S+) family table"]),
    "librarian.value_two_ways": ("The value {value} reads two ways: {first} with a decimal comma, {second} with a thousands comma.",
                                 "Write the value without the comma on the BOM line, or release it anyway if the part is right.",
                                 [r"^(?:verify: )?value (?P<value>.+?) reads two ways: (?P<first>.+?) or (?P<second>.+?)"
                                  r"(?:; write it without the comma| \(a decimal or a thousands comma\))"]),
    # the shared store, removed on 2026-12-15 (legacy_store.holds; and any note an older ecadlib wrote about it)
    "store.removed": ("This part came from the shared store of checked parts, or was released because a store record "
                      "agreed with it, and ecadlib no longer has the store, so nobody can tell whether that record was "
                      "withdrawn.",
                      "Build the part again (`ecadlib librarian BOM --refresh PART`), or check it against the datasheet "
                      "and release it yourself.",
                      [r"^(?:verify: )?(?:this part (?:came from the shared store|was released because a shared store "
                       r"record agreed with it)|shared store\b|footprint: the BOM names \S+(?: \(\d+ pins\))? but the "
                       r"shared store's record)"]),
    # any other `verify` note, after the specific ones above (some of them come as verify notes too)
    "verify.other": ("A person has to check this part first: {detail}.", "Check it, then release it anyway if it is right.",
                     [r"^verify: (?P<detail>.+)"]),
    # sign-off, duplicates, Altium 365
    "approval.waiting": ("Waiting for sign-off[ ({missing})].",
                         "Ask a reviewer to approve it (Approve in step 2 of the web UI, or `ecadlib approve`).",
                         [r"^awaiting approval(?:: (?P<missing>.+))?"]),
    "approval.changed": ("The part changed after its last check.", "Run the release check again.",
                         [r"changed since the release check"]),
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


def held(code, **values):
    """Reason code + values -> (text, fix). Unknown code: KeyError (every code needs a table entry)."""
    text, fix, _ = CODES[code]
    values = _derive(code, dict(values))
    return fill(text, values), fill(fix, values)


def _derive(code, v):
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


def explain(reason):
    """A raw reason string (plan.json hold_reasons, librarian review lines, verify notes) -> {code, text, fix, note,
    raw}. Never raises; unmatched text gets code "other" and is shown as written (cleaned)."""
    raw = str(reason or "").strip()
    note = ""
    m = OVERRIDE.search(raw)
    body = raw
    if m:
        note, body = NOTES[m.group(1)], raw[:m.start()]
    for code, rx in _COMPILED:
        hit = rx.search(body)
        if hit:
            values = {k: v for k, v in hit.groupdict().items() if v is not None}
            text, fix = held(code, **values)
            return {"code": code, "text": clean(text), "fix": fix, "note": note, "raw": raw}
    detail = re.sub(r"^[a-z0-9_]+: ", "", body)
    text, fix = held("other", detail=clean(detail))
    return {"code": "other", "text": text, "fix": fix, "note": note, "raw": raw}


def explain_all(reasons):
    """Several raw reasons -> explained, one per distinct sentence (same text + fix only once)."""
    out, seen = [], set()
    for r in reasons or []:
        e = explain(r)
        if (e["text"], e["fix"]) not in seen:
            seen.add((e["text"], e["fix"]))
            out.append(e)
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
_MOD = r"ecadlib\.(?!toml\b)[a-z_]+\b"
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
