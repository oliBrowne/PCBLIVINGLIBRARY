"""A plug, socket or pin header that a parts list gives without a part number.

Such a line still names KiCad's footprint, and the footprint's name says which connector it was drawn for
('JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical'): the part is complete but for its number, as a plain resistor is (12-23: 808 parts on 254 of
589 real public lists were held for nothing else). What may go out that way is a list of what is allowed, not of what is forbidden:
plain() names the pairs of symbol and footprint, fits() asks that every line of the part names that very footprint, says nothing against
it (clash) and holds no number but the footprint's own (other_number). words() is the footprint's name as a description.
"""
import re

# KiCad's symbols that claim nothing but the numbers of the contacts, and the two kinds whose contacts a standard names: on every
# footprint of these two libraries pad 1 is the centre contact of a coaxial plug, and the pads of a USB one are numbered as its standard
# numbers them (all 112 looked at, 12-23)
_NUMBERED = re.compile(r"kicad:Connector_Generic(?:_MountingPin|_Shielded)?:Conn_|"
                       r"(?:kicad:Connector|standard):(?:Conn_\d\dx\d\d|Screw_Terminal_01x\d\d)(?!\d)")
_BY_STANDARD = ((re.compile(r"kicad:Connector:USB_|standard:USB_Micro-B_Receptacle$"), "Connector_USB"),
                (re.compile(r"kicad:Connector:Conn_Coaxial(?:_Small)?$"), "Connector_Coaxial"))

_ROWS = re.compile(r"_(\d{1,2})x(\d{1,3})(?=[-_]|$)")            # '_1x04', '_2x05-1MP'
_PITCH = re.compile(r"_P(\d+(?:\.\d+)?)mm")
_LIES = re.compile(r"(?i)horizontal|right[ _-]?angle|(?<![a-z\d])R/?A(?![a-z\d])|90 ?\u00b0|90[ _-]?deg|angled|side[ _-]entry")
_STANDS = re.compile(r"(?i)vertical|(?<![a-z])straight|top[ _-]entry|180 ?\u00b0")
_PITCHES = {0.3, 0.4, 0.5, 0.635, 0.8, 1.0, 1.25, 1.27, 1.5, 2.0, 2.5, 2.54, 3.0, 3.5, 3.81, 3.96, 4.2, 5.0, 5.08, 6.35, 7.5, 7.62, 10.16}
_JST = {"XH", "PH", "GH", "SH", "ZH", "VH", "EH", "XA", "ZE", "PUD", "PHD", "SUR", "SHL", "SHD", "ACH", "JWPF", "NV", "AUH"}
_MAKERS = re.compile(r"(?i)(?<![a-z])(JST|Molex|Hirose|Samtec|Harwin|Amphenol|Phoenix(?:[ _-]?Contact)?|Wago|Harting|Stocko|AMASS|Lumberg|"
                     r"Dinkle|Degson|GCT|Kycon|Palconn|XKB|JAE|Neutrik|W(?:\u00fc|ue?)rth|Stewart|Tensility|CUI|Metz(?:[ _-]?Connect)?)(?![a-z])")

# a kind of connector: the words that name it in a line, and how the footprint's 'library:name' shows it
_KINDS = tuple((re.compile(w, re.I), re.compile(f, re.I)) for w, f in (
    (r"(?<![a-z\d])JST(?![a-z\d]*\d{3})|(?<![a-z\d])XH(?![a-z])|(?<![a-z])(?:PH|GH|SH|ZH|EH) ?-?\d\.\d", r"JST"),
    (r"(?<![a-z])micro[ _-]?(?:USB|B)(?![a-z])|USB[ _-]?(?:B[ _-])?micro", r"USB\w*Micro"),
    (r"(?<![a-z])mini[ _-]?(?:USB|B)(?![a-z])|USB[ _-]?(?:B[ _-])?mini", r"USB\w*Mini"),
    (r"USB[ _-]?(?:type[ _-]?)?C(?![a-z])|(?<![a-z])type[ _-]?C(?![a-z])", r":USB_C_"),
    (r"USB[ _-]?(?:type[ _-]?)?A(?![a-z\d])", r":USB\d?_A_"), (r"USB[ _-]?(?:type[ _-]?)?B(?![a-z\d]|[ _-]?(?:micro|mini))", r":USB\d?_B_"),
    (r"USB", r"Connector_USB:"), (r"HDMI", r":HDMI"), (r"display ?port|(?<![a-z])DVI(?![a-z])|(?<![a-z])SATA|PCI ?e", r"DisplayPort|DVI|SATA|PCI"),
    (r"(?<![a-z\d])RJ-?\d\d|8P8C|ethernet jack", r"Connector_RJ:"), (r"(?<![a-z\d])U\.?FL(?![a-z])|IPE?X(?![a-z])|MHF", r"U\.FL|IPEX|MHF"),
    (r"(?<![a-z])(?:RP-?)?SMA(?![a-z])", r":SMA_"), (r"(?<![a-z])SMB(?![a-z])", r":SMB_"), (r"(?<![a-z])BNC(?![a-z])", r":BNC"),
    (r"(?<![a-z])MMCX", r"MMCX"), (r"(?<![a-z])MCX", r":MCX"), (r"(?<![a-z])XT30", r"XT30"), (r"(?<![a-z])XT60", r"XT60"),
    (r"(?<![a-z])(?:XT[4579]\d|MR30|MT\d\d)", r"XT[4579]\d|MR30|MT\d\d"), (r"barrel|DC[ _-]?jack|power[ _-]?jack", r"BarrelJack"),
    (r"(?<![a-z])banana", r"Banana"), (r"(?<![a-z])XLR", r"XLR"), (r"(?<![a-z])RCA(?![a-z])", r"RCA"), (r"DIN[ -]?41612|mini[ _-]?DIN", r"DIN"),
    (r"audio[ _-]?jack|phone jack|headphone|(?<![\d.])(?:3[.,]5|6[.,]35) ?mm jack", r"Jack_|Connector_Audio"),
    (r"terminal|(?<![a-z])screw", r"TerminalBlock|Phoenix|WAGO"), (r"(?<![a-z])F[FP]C(?![a-z])", r"FFC-FPC|_FH\d|FFC|FPC"),
    (r"micro[ _-]?SD|SD[ _-]?card|TF[ _-]?card|SIM[ _-]?card", r"SD|SIM"),
    (r"D-?SUB|(?<![a-z])D[BE]-?\d\d?(?!\d)|(?<![a-z])VGA", r"Dsub"), (r"(?<![a-z])(?:IDC|box header)(?![a-z])", r"IDC|PinHeader_2x"),
    (r"molex|picoblade|pico[ _-]?(?:clasp|lock)|(?:micro|mini|nano|mega)[ _-]?fit|(?<![a-z])KK[ _-]?\d{3}", r"Molex"),
    (r"qwiic|stemma[ _-]?qt", r"JST_SH_.*_1x04"), (r"(?<![a-z])(?:DF|FH)\d\d?[A-Z]?(?![a-z\d])", r"Hirose"),
    (r"tag[ _-]?connect|(?<![a-z])TC20[357]0", r"Tag-Connect"), (r"card[ _-]?edge|edge connector", r"PCBEdge|Edge"),
    (r"pin[ _-]?headers?|(?<![a-z])berg(?![a-z])", r"PinHeader|IDC"), (r"pin[ _-]?socket|female[ _-]header|header[ _-]?\(?female", r"PinSocket"),
    (r"dupont", r"PinHeader|PinSocket"), (r"(?<![a-z])grove(?![a-z])|HY2\.0", r"(?!)")))          # (Seeed's own, on no footprint of KiCad's)
_GENDER = re.compile(r"(?i)(?P<f>female|socket|receptacle|HDR-F)|(?P<m>male|_pin(?![a-z])|pin[ _-]?headers?|plug|HDR-M)")

# a number that no maker's word stands beside: '1987096', '43650-0500', '22-23-2041', '614 004 190 021'
_FIGURES = re.compile(r"(?<![\w.,-])(?:\d{5,}|\d{2,}(?:-\d{2,}){1,3}|\d{3}(?: \d{3}){2,3})(?![\w-]|[.,]\d)")


def _land(source):
    """('Connector_JST', 'JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical') of KiCad's own footprint of a connector, else None."""
    parts = str(source or "").split(":")
    return (parts[1], parts[2]) if len(parts) == 3 and parts[0] == "kicad" and re.match(r"Connector|TerminalBlock", parts[1]) else None


def plain(symbol, footprint):
    """True for a pair of KiCad's symbol and footprint (their sources, 'kicad:Library:Name') that is a complete connector without a part
    number: a symbol that only numbers the contacts, on any connector's footprint; a USB symbol on a USB one; one contact and its
    shield on a coaxial one. A card holder, a jack with switches or magnetics is none: there each maker numbers the contacts his way."""
    land = _land(footprint)
    return bool(land) and (bool(_NUMBERED.match(str(symbol or ""))) or
                           any(s.match(str(symbol or "")) and land[0] == lib for s, lib in _BY_STANDARD))


def _pitches(text):
    """The pitches a text names, in mm: '2.54mm', 'P1.25', 'XH2.54', '100 mil', '3.81'."""
    got = {float(x) for x in re.findall(r"(?i)(?<![\d.a-z])(\d{1,2}(?:\.\d{1,3})?)\s?mm(?![a-z])|(?<![\d.])(\d\.\d{2})(?![\d.]|\s?[a-z])", text) for x in x if x}
    got |= {float(x) for x in re.findall(r"(?i)(?<![a-z])(?:P|XH|PH|GH|SH|ZH|VH|EH)[ -]?(\d\.\d{1,2}(?!\d)|\d{1,2}(?=\s?mm))", text)}
    got |= {round(int(x) * 0.0254, 2) for x in re.findall(r"(?i)(?<![\d.])(\d{2,3})\s?mils?(?![a-z])", text)}
    return {x for x in got if x in _PITCHES}


def _counts(text):
    """(pairs of rows and columns, plain counts of contacts) that a text names: 'Conn_02x05' ({(2, 5)}, {}), '4 pin', '4P', 'Header 4'."""
    pairs = {tuple(sorted((int(a), int(b)))) for a, _, b in re.findall(r"(?i)(?<![\d.])(\d{1,2})(\s?)[x\u00d7*]\2(\d{1,3})(?!\d|\.\d|\s?mm)", text)
             if int(a) and int(b)}
    bare = re.sub(r"(?i)\d+\s?[x\u00d7*]\s?\d+", " ", text)
    said = re.findall(r"(?i)(?<![\d.a-z])(\d{1,3})[ -]?(?:pos(?:itions?)?|ways?|contacts?|pins?|poles?|p|circuits?|ckt)(?![a-z\d])", bare)
    said += re.findall(r"(?i)(?<![a-z])(?:headers?|hdr|conn?(?:ector)?|XH|PH|GH|SH|ZH|VH|EH|JST)[ _-]?(\d{1,2})(?![\d.]|[ _-]?[a-z])", bare)
    return pairs, {int(x) for x in said}


def clash(cells, symbol, footprint):
    """Why the footprint contradicts the line, or None. cells: [(name of the cell, its text)]."""
    land = _land(footprint)
    if not land:
        return None
    lib, name = land
    full, rows, pitch = f"{lib}:{name}", _ROWS.search(name), _PITCH.search(name)
    rows = tuple(sorted((int(rows[1]), int(rows[2])))) if rows else None
    say = lambda cell, text, what: f"the {cell} says {what} ({text.strip()[:60]!r}), the footprint is {name}: check which connector it is"
    drawn = str(symbol or "").split(":")[-1]
    count = re.search(r"_(\d\d)x(\d\d)", drawn)
    if count and rows and tuple(sorted((int(count[1]), int(count[2])))) != rows:
        return say("symbol", drawn, f"{int(count[1])}x{int(count[2])}")
    for cell, text in ([("symbol", drawn)] if drawn.startswith("USB_") else []) + list(cells):
        text = str(text or "")
        named = [(w.search(text)[0], f) for w, f in _KINDS if w.search(text)]
        wrong = [w for w, f in named if not f.search(full) and not re.search(rf"(?i)(?<![a-z\d]){re.escape(w)}(?![a-z\d])", name.replace("_", " "))]
        if wrong and not (lib != "Connector_USB" and any(f.search(full) for _, f in named)):
            return say(cell, text, wrong[0].strip(" _-"))
        makers, own = ({re.sub(r"ue|\u00fc", "u", m.lower())[:5] for m in _MAKERS.findall(t)} for t in (text, full))
        if makers and own and not makers & own:
            return say(cell, text, _MAKERS.search(text)[0])
        series = _JST & set(re.findall(r"(?<![A-Z])[A-Z]{2,4}(?![A-Z])", text.upper().replace("_", " ")))
        mine = re.match(r"JST_([A-Z]+)", name)
        if mine and series and mine[1] not in series:
            return say(cell, text, " / ".join(sorted(series)))
        female = "PinSocket" in name or lib == "Connector_USB" and "Plug" not in name
        said = {k: m[k] for m in _GENDER.finditer(text) for k in "fm" if m[k]}
        if len(said) == 1 and re.match(r"Connector_(?:PinHeader|PinSocket|USB)", lib) and female != ("f" in said):
            return say(cell, text, next(iter(said.values())).strip(" _-"))
        pairs, counts = _counts(text)
        if rows and pairs and rows not in pairs:
            return say(cell, text, "%dx%d" % sorted(pairs)[0])
        if rows and counts and rows[0] * rows[1] not in counts:
            return say(cell, text, f"{min(counts)} contacts")
        said = _pitches(text)
        if pitch and said and not any(abs(x - float(pitch[1])) < 0.006 or {x, float(pitch[1])} == {2.5, 2.54} for x in said):
            return say(cell, text, f"{min(said):g} mm")
        lies, stands = _LIES.search(text), _STANDS.search(text)
        if bool(lies) != bool(stands) and re.search(r"(?i)horizontal|angled" if stands else r"(?i)vertical|straight", name):
            return say(cell, text, (lies or stands)[0])
    return None


def other_number(text, footprint):
    """A word of the text that reads like a maker's part number (or figures alone: '1987096') and is not the one the footprint is named
    after, or None. 'B4B-XH-A(LF)(SN)', 'USB4105-GF-A' and 'FH12-24S-0.5SH(55)' are their footprint's; 'BMP280' on a pin socket is not."""
    from .bom_triage import value_number
    land = _land(footprint)
    if not land:
        return None
    key = lambda s: re.sub(r"[^A-Z0-9]", "", str(s).upper())
    text = re.sub(r"\((?:LF|SN|TB|\d\d)\)", " ", str(text or ""))
    found = [value_number(w)[0] for w in re.split(r"[\s;]+|,(?!\d)|/(?=[A-Za-z]{3})", text)] + _FIGURES.findall(text)
    own = {key(p) for p in land[1].split("_")}
    pieces = [_piece(p) for p in land[1].split("_") if len(key(p)) >= 5 and re.search(r"\d", p)]
    for n in filter(None, found):                     # the footprint's name holds it, or it starts with a piece of that name
        if not (key(n) in own or len(key(n)) >= 5 and key(n) in key(land[1]) or any(p.match(key(n)) for p in pieces)):
            return n
    return None


def _piece(text):
    """A piece of a footprint's name as the start of a part number: 'USB4105-xx-A' is 'USB4105GFA' and what follows it, an x being
    any letter or figure; a figure at its end is the number's last one ('USB4085' does not start 'USB40851')."""
    body = "".join("[A-Z0-9]" if c == "x" else c.upper() for c in re.sub(r"[^A-Za-z0-9]", "", text))
    return re.compile(body + (r"(?!\d)" if text[-1].isdigit() else ""))


def fits(lines, symbol, footprint):
    """May the part go out without a number: a pair plain() allows, and every line of it ([[(name of the cell, its text)], ...], the
    footprint cell among them as 'footprint') names that very footprint, does not contradict it and holds no other number."""
    land = _land(footprint)
    if not land or not lines or not plain(symbol, footprint):
        return False
    same = lambda t: re.sub(r"[\W_]", "", str(t).split(":")[-1]).lower() == re.sub(r"[\W_]", "", land[1]).lower()
    for cells in lines:
        if not any(c == "footprint" and same(t) for c, t in cells):
            return False
        rest = [(c, t) for c, t in cells if c != "footprint"]
        if clash(rest, symbol, footprint) or any(other_number(t, footprint) for _, t in rest):
            return False
    return True


def words(footprint):
    """The footprint's name as a description: 'Connector JST XH B4B-XH-A, 1x04, 2.5 mm pitch, vertical'."""
    land = _land(footprint)
    if not land:
        return ""
    name = re.sub(r"_Pad[\d.x]+mm\w*|_HandSolder\w*|_Pin1(?:Left|Right)|-\d?MP(?=_|$)", "", land[1])
    name = re.sub(r"_P(\d+)(?:\.(\d*?)0*)?mm(?=_|$)", lambda m: f"_{m[1]}{'.' + m[2] if m[2] else ''} mm pitch", name)
    head, tail = [], []
    for w in name.split("_"):
        if re.fullmatch(r"\d+x\d+|[\d.]+ mm pitch|\d+P", w):
            tail.append(w)
        elif re.fullmatch(r"(?i)vertical|horizontal|\d+-degree|angled|straight|SMD|THT|TopMnt|EdgeMount|TopEntry|SideEntry", w):
            tail.append({"topmnt": "top mounted", "edgemount": "edge mount"}.get(w.lower(), w if w.isupper() else w.lower()))
        elif w:
            head.append({"PinHeader": "Pin header", "PinSocket": "Pin socket", "TerminalBlock": "Terminal block"}.get(w, w))
    first = " ".join(head)
    if not re.match(r"Pin header|Pin socket|Terminal block|USB|IDC", first):
        first = "Connector " + first
    return ", ".join([first.replace("USB C Receptacle", "USB-C receptacle"), *tail])
