"""A plug, socket or pin header that a parts list gives without a part number.

Such a line still names KiCad's footprint, and the footprint's name says which connector it was drawn for
('JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical'): the part is complete but for its number, as a plain resistor is. What may go out that way is a
list of what is ALLOWED. pair() names the pairs of symbol and footprint; doubt() asks that no cell of the line holds a word but those the
footprint's name says too and a few that only say what the connector is for ('UART', 'Motor 2', '5V'). A first version listed the words
that contradict a footprint, and 367 of an attacker's 503 wrong lines went through it (12-23). words() is the name as a description.
"""
import re
import unicodedata
from types import SimpleNamespace

# KiCad's libraries whose names say the maker or series, the rows and the contacts; not its wire holes, card holders, jacks and edges
_LIBRARY = re.compile(r"Connector_(?:Pin(?:Header|Socket)_\d\.\d\dmm|IDC|JST|FFC-FPC|AMASS|TE-Connectivity|Wuerth|"
                      r"(?:Molex|Hirose|Harwin|Samtec|Phoenix)(?:_\w+)?)|TerminalBlock(?:_[\w-]+)?")
_ROWS = re.compile(r"_(\d{1,2})x(\d{1,3})(?=[-_]|$)")            # '_1x04', '_2x05-1MP'
_PITCH = re.compile(r"_P(\d+(?:\.\d+)?)mm")
# the symbols that claim nothing but the numbers of the contacts, and those whose contacts a standard names
_COUNTS = re.compile(r"(?:kicad:Connector(?:_Generic(?:_MountingPin|_Shielded)?)?|standard):(?:Conn|Screw_Terminal)_(\d\d)x(\d\d)(?:_\w+)?")
_USB = re.compile(r"(?:kicad:Connector|standard):(?:(USB_C_Receptacle|USB_C_Plug)(?:_[\w.]+)?|(USB3?_[AB])|USB_B_(Micro|Mini)|USB_(Micro)-B_Receptacle)")
_COAX = re.compile(r"kicad:Connector:Conn_Coaxial(?:_Small)?")


def _land(source):
    """('Connector_JST', 'JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical') of KiCad's own footprint of a connector, else None."""
    parts = str(source or "").split(":")
    return (parts[1], parts[2]) if len(parts) == 3 and parts[0] == "kicad" and re.match(r"Connector|TerminalBlock", parts[1]) else None


def pair(symbol, footprint):
    """What a pair of KiCad's symbol and footprint (their sources, 'kicad:Library:Name') says of a connector that is complete without a
    part number, or None: as many contacts in the symbol as in the footprint's name, no socket on a header's land and a screw terminal only
    on a terminal block's; a USB symbol on a land of that very kind; one contact and its shield on a coaxial one. The release check compares the symbol's pins with the pads besides."""
    symbol, land = str(symbol or ""), _land(footprint)
    if not land:
        return None
    lib, name = land
    rows, pitch, drawn = _ROWS.search(name), _PITCH.search(name), symbol.split(":")[-1]
    f = SimpleNamespace(lib=lib, name=name, symbol=drawn, rows=None, count=None, pitch=float(pitch[1]) if pitch else None,
                        header="PinHeader" in lib or lib == "Connector_IDC", socket="PinSocket" in lib, block=lib.startswith("TerminalBlock"),
                        coax=lib == "Connector_Coaxial", smd="SMD" in name, lies=bool(re.search(r"Horizontal|Angled", name)), stands="Vertical" in name)
    f.holes = "THT" in name or not f.smd and (f.header or f.socket or f.block)
    counts, usb = _COUNTS.fullmatch(symbol), _USB.fullmatch(symbol)
    if counts and rows and _LIBRARY.fullmatch(lib):
        f.rows, sex = (int(rows[1]), int(rows[2])), re.search(r"_(?:(Pin|Male)|(Socket|Female))(?![a-z])", drawn)
        f.count, other = f.rows[0] * f.rows[1], drawn.startswith("Screw") and not f.block or sex and (f.socket if sex[1] else f.header)
        return None if other or f.rows != (int(counts[1]), int(counts[2])) else f
    if usb and lib == "Connector_USB":                             # ('..._USB2.0_16P' on '..._GCT_USB4125-xx-x_6P_...')
        kind, sizes = usb[1] or usb[2] or f"USB_{usb[3] or usb[4]}-B", {m[1] for n in (drawn, name) for m in re.finditer(r"_(\d+)P(?=_|$)", n)}
        return f if name.startswith(kind + "_") and "Stacked" not in name and len(sizes) < 2 else None
    return f if f.coax and _COAX.fullmatch(symbol) else None


# words that say what a connector is for, never which one it is; a figure may stand behind them ('Motor 2', 'UART1')
_FOR = """power supply psu pwr vcc vdd vss vee vin vout vbat vbus vsys vmot gnd agnd dgnd pgnd ground in out input output inputs outputs io ios
    gpio gpios battery bat batt uart usart serial tx rx txd rxd rts cts dtr console swo swclk swdio boot bootloader reset rst nrst en enable
    i2c twi sda scl smbus spi qspi mosi miso sck cs ss can canh canl lin rs232 rs485 rs422 modbus dmx midi i2s adc dac pwm analog digital
    dio signal signals sig data clk clock trigger trig sync interrupt int irq motor motors mot stepper servo servos fan fans pump relay
    relays heater heat valve solenoid buzzer speaker spk spkr mic microphone audio line led leds rgb strip light lamp button buttons btn
    switch switches sw key keys encoder enc joystick pot sensor sensors sens temp temperature probe hall endstop limit stop ext external
    expansion extension exp aux auxiliary spare main ctrl control test tp measure monitor mon left right up down top bottom upper lower
    front back jumper jumpers bootmode boot0 mode select sel port ports bus link comm comms com charge charger charging solar panel load"""
_COUNTED = "swd jtag icsp isp debug dbg updi prog program programming programmer"              # (a figure behind these counts contacts)
_PLAIN = "conn connector connectors con generic for to of and or with on pcb board an the"
_word = lambda words: "(?:" + "|".join(sorted(words.split(), key=len, reverse=True)) + ")"
_FOR, _COUNTED, _PLAIN = _word(_FOR), _word(_COUNTED), _word(_PLAIN)
_BETWEEN = re.compile(r"[\s_\-/,;:()\[\]+&.|\"'#=]+")
# KiCad's own description of such a symbol
_GENERIC = re.compile(r"(?i)Generic (?:(?:connectable |shielded )?(?:mounting pin )?connector|screw terminal), (single|double) row, (\d\d)x(\d\d)"
                      r"(?:, (?:odd/even|counter clockwise|top/bottom|row letter first|row letter last) pin numbering scheme[^,]*(?:, [^,]*?numbers\))?)?"
                      r"(?:, script generated(?: \(kicad-library-utils/schlib/autogen/connector/\))?)?")


def _said_by_name(f):
    """Patterns of what the footprint's and the symbol's names say: whole, and piece by piece. An x in a maker's number stands for any
    letter or figure, his '(LF)(SN)' may follow, 'USB_C' is also 'Type C' and 'U.FL' 'UFL'."""
    body = lambda p: "".join("[A-Z0-9]" if c == "x" and re.search(r"x[x-]|-x", p) else re.escape(c) for c in p).replace(r"U\.FL", r"U\.?FL")
    names = [f.name, f.symbol, *sorted({p for n in (f.name, f.symbol) for p in n.split("_") if len(p) > 1}, key=len, reverse=True)]
    usb = re.match(r"USB_(?:(Micro|Mini)-)?([ABC])_", f.name)
    return [*map(re.escape, names[:2]), *([rf"{usb[1]}[ _-]?(?:USB|B)" if usb[1] else rf"(?:USB[ _-]?(?:Type[ _-]?)?|Type[ _-]?){usb[2]}"] if usb else []),
            *(rf"{body(p)}(?:(?:-S)? ?\(LF\) ?\(SN\))?" for p in names[2:])]


def _rules(f, text):
    """[(pattern, does the word fit the footprint, what it is)] in the order they are tried."""
    near = lambda mm: f.pitch is not None and abs(float(mm) - f.pitch) < 0.006
    yes, row = lambda m: True, lambda n: lambda m: bool(f.rows) and f.rows[0] == n
    return [*((p, yes, "name") for p in _said_by_name(f)),
            (r"(\d{1,2})\s?[x\u00d7*]\s?(\d{1,3})(?!\.|\s?mm)", lambda m: bool(f.rows) and sorted(f.rows) == sorted((int(m[1]), int(m[2]))), "size"),
            (r"(\d{1,3})[ -]?(?:pins?|pos|positions?|ways?|contacts?|poles?|p)", lambda m: int(m[1]) == f.count, "size"),
            (r"P?(\d{1,2}(?:[.,]\d{1,3})?)\s?mm(?:\s?pitch)?|(\d{1,2}[.,]\d{1,3})", lambda m: near((m[1] or m[2]).replace(",", ".")), "size"),
            (r"(\d{2,3})\s?mils?(?:\s?pitch)?", lambda m: near(round(int(m[1]) * 0.0254, 2)), "size"),
            (r"\d{1,2}(?:[.,]\d{1,2})?\s?v(?:dc)?|\d{1,2}v\d{1,2}", yes, "size"),                                  # (a voltage: what it carries)
            (r"right[ -]?angled?|horizontal|side[ -]entry|90[ -]?(?:\u00b0|deg(?:rees?)?)|R/?A", lambda m: f.lies, "size"),
            (r"vertical|straight|top[ -]entry|180[ -]?(?:\u00b0|deg(?:rees?)?)", lambda m: f.stands, "size"),
            (r"SMD|SMT|surface[ -]mount", lambda m: f.smd, "size"), (r"P?TH|THT|thr(?:ough|u)[ -]?hole", lambda m: f.holes, "size"),
            (r"single[ -]row", row(1), "size"), (r"(?:double|dual)[ -]row", row(2), "size"),
            (r"female|(?:pin[ -]?)?sockets?|receptacles?", lambda m: f.socket, "name"), (r"male|pin(?:s|[ -]?headers?)?", lambda m: f.header, "name"),
            (r"headers?", lambda m: f.header or f.socket and bool(re.search(r"(?i)female|socket", text)), "name"),     # ('female header')
            (r"terminals?|blocks?", lambda m: f.block, "name"), (r"screw", lambda m: f.block and not re.search(r"WAGO|SPT|PTSM", f.name), "name"),
            (r"antenna|ant|rf|coax(?:ial)?", lambda m: f.coax, "name"), (rf"{_FOR}\d{{0,2}}", yes, "for"),
            (rf"{_COUNTED}(\d{{0,2}})", lambda m: not m[1] or int(m[1]) == f.count, "name"), (_PLAIN, yes, "name")]


def unknown(text, f):
    """The first word of a cell that neither the names of the footprint and the symbol (f: pair) nor the lists above vouch for, '' when
    there is none. A bare figure is the number of contacts behind a word for the connector, and any behind a word for its use."""
    text = unicodedata.normalize("NFKC", str(text or "")).strip()
    if text in ("~", "\u2013", "\u2014") or not text.strip("- "):
        return ""
    generic = _GENERIC.fullmatch(text)
    if generic:
        return "" if f.rows == (int(generic[2]), int(generic[3])) and (generic[1].lower() == "single") == (f.rows[0] == 1) else text[:60]
    rules = [(re.compile(rf"(?:{rx})(?![^\W_]|[.,]\d)", re.I), fits, kind) for rx, fits, kind in _rules(f, text)]
    at, last = 0, ""
    while at < len(text):
        gap = _BETWEEN.match(text, at)
        if gap:
            at = gap.end()
            continue
        m, fits, kind = next(((m, fits, kind) for m, fits, kind in ((rx.match(text, at), fits, kind) for rx, fits, kind in rules) if m), (None, None, None))
        if not m:
            m, kind = re.compile(r"\d{1,2}(?![^\W_]|[.,]\d)").match(text, at), "size"
            fits = lambda m: int(m[0]) < 10 if last == "for" else last == "name" and int(m[0]) == f.count
        if not m or not fits(m):
            return (m or re.compile(r"[^\s,;]+").match(text, at))[0][:60]
        at, last = m.end(), kind
    return ""


# what the reader puts on a line that says nothing of the part, and what says that a cell was not read as it stands
_ASIDE = ("designator", "qty", "dnp", "footprint", "other_cells", "loose_cells", "other_lines", "altium_item_guid", "altium_revision_guid")
_NUMBERS = {"mpn": "part number cell", "mpn_cell": "part number cell", "lcsc": "LCSC number", "lcsc_invalid": "LCSC number",
            "digikey": "DigiKey number", "altium_supplier_pn": "supplier's number"}
_TITLES = {"libref": "LibRef", "altium_design_item_id": "Design Item ID"}
_FIGURE = re.compile(r"[-+]?\d+(?:[.,]\d+)*\s?(?:mm|mil)?|yes|no|true|false|x", re.I)


def doubt(line, f):
    """What keeps a line without a part number from going out on the footprint it names, or None: (column, the cell's first word that nobody
    vouches for: unknown). Its Footprint cell must name the footprint whole, and every other cell, whatever its column, hold known words
    only; ("", "") for a line that the reader holds or has a note on."""
    from .bom_triage import admin_header, other_cells, place_header
    if line.get("bom_hold") or line.get("bom_note"):
        return "", ""
    cell = str(line.get("footprint") or "").strip()
    lib, _, name = cell.rpartition(":")
    if name != f.name or lib not in ("", f.lib):
        return "Footprint", cell[:60]
    for k, head in _NUMBERS.items():
        if str(line.get(k) or "").strip("- ~\u2013\u2014"):              # ('-' says there is none)
            return head, str(line[k])[:60]
    cells = [(_TITLES.get(k, k.removeprefix("altium_").capitalize()), str(v)) for k, v in line.items() if v and k not in (*_ASIDE, *_NUMBERS)]
    for head, text in [c for k in ("other_cells", "loose_cells") for c in other_cells({"other_cells": line.get(k)}).items()]:
        if (admin_header(head) or place_header(head)) and not re.search(r"[^\W\d_]", text):       # (a price, a stock, a place on the board)
            continue
        if _FIGURE.fullmatch(text.strip()):
            text = f"{text} {head}"                               # ('Pins: 6')
        elif place_header(head) and re.fullmatch(r"(?i)(?:top|bottom)(?: ?(?:layer|side))?|[TBF]|[FB]\.Cu", text.strip()):
            continue
        cells.append((head[:40], text))
    return next(((head, word) for head, text in cells for word in [unknown(text, f)] if word), None)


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
