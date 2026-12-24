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
_USB = re.compile(r"(?:kicad:Connector|standard):(?:(USB_C_Receptacle|USB_C_Plug)(?:_[\w.]+)?|(USB3?_[AB])|USB_B_(Micro|Mini)|USB_(Micro)-B_Receptacle(?:_Shell6(?:_SH)?)?)")
_COAX = re.compile(r"kicad:Connector:Conn_Coaxial(?:_Small)?")


def _land(source):
    """('Connector_JST', 'JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical') of KiCad's own footprint of a connector, else None."""
    parts = str(source or "").split(":")
    return (parts[1], parts[2]) if len(parts) == 3 and parts[0] == "kicad" and re.match(r"Connector|TerminalBlock", parts[1]) else None


def no_number(cell):
    """True when a part number cell is empty or holds a dash only, as some lists write 'none'."""
    return not str(cell or "").strip("- ~\u2013\u2014")


def named_land(cell):
    """(library, name) of KiCad's footprint of a connector that a Footprint cell names whole, its library with it or not; else None."""
    from .stdparts import kicad_names
    lib, _, name = str(cell or "").strip().rpartition(":")
    have = kicad_names().get(name, "")
    return (have, name) if re.match(r"Connector|TerminalBlock", have) and lib in ("", have) else None


# what stands on the board for a cable's plug has pins, though its name does not say so
_FOR_A_CABLE = re.compile(r"JST_|Molex_(?:KK-|Micro-Fit|Mini-Fit|Nano-Fit|Micro-Latch|MicroClasp|PicoBlade|SPOX|SL_)|PhoenixContact_(?:MC|G?MSTB)")


def pair(symbol, footprint, attr=""):
    """What a pair of KiCad's symbol and footprint (their sources, 'kicad:Library:Name') says of a connector that is complete without a
    part number, or None: as many contacts in the symbol as in the footprint's name, no socket on a header's land and a screw terminal only
    on a terminal block's; a USB symbol on a land of that very kind; one contact and its shield on a maker's coaxial one. The release check
    compares the symbol's pins with the pads besides. attr: the footprint file's own '(attr smd ...)'; a land that KiCad leaves out of
    parts lists is copper for another board's connector (the edge of a card, Samtec's '_Mate')."""
    symbol, land = str(symbol or ""), _land(footprint)
    if not land or "exclude_from_bom" in attr or re.search(r"_(?:Mate|Edge)(?=_|$)", land[1]):
        return None
    lib, name = land
    rows, pitch, drawn = _ROWS.search(name), _PITCH.search(name), symbol.split(":")[-1]
    f = SimpleNamespace(lib=lib, name=name, symbol=drawn, rows=None, count=None, pitch=float(pitch[1]) if pitch else None, idc=lib == "Connector_IDC",
                        header="PinHeader" in lib, socket="PinSocket" in lib, block=lib.startswith("TerminalBlock"), coax=lib == "Connector_Coaxial",
                        flat=lib == "Connector_FFC-FPC", usb=lib == "Connector_USB", smd="SMD" in name or "smd" in attr, lies=bool(re.search(r"Horizontal|Angled", name)),
                        stands="Vertical" in name, cable=bool(_FOR_A_CABLE.match(name)))
    f.male = f.cable or bool(re.search(r"PinHeader|IDC-Header|Male|Plug|-M(?=[_-])", name))
    f.female = f.flat or bool(re.search(r"PinSocket|Female|Receptacle|-FB?(?=[_-])", name))                 # (a flat cable is put into it)
    f.holes = "THT" in name or not f.smd and ("through_hole" in attr or f.header or f.idc or f.socket or f.block)
    counts, usb = _COUNTS.fullmatch(symbol), _USB.fullmatch(symbol)
    if counts and rows and _LIBRARY.fullmatch(lib):
        f.rows, sex = (int(rows[1]), int(rows[2])), re.search(r"_(?:(Pin|Male)|(Socket|Female))(?![a-z])", drawn)
        f.count, other = f.rows[0] * f.rows[1], drawn.startswith("Screw") and not f.block or sex and (f.female if sex[1] else f.male)
        return None if other or f.rows != (int(counts[1]), int(counts[2])) else f
    if usb and f.usb:                                              # ('..._USB2.0_16P' on '..._GCT_USB4125-xx-x_6P_...')
        kind, sizes = usb[1] or usb[2] or f"USB_{usb[3] or usb[4]}-B", {m[1] for n in (drawn, name) for m in re.finditer(r"_(\d+)P(?=_|$)", n)}
        f.count = int((re.search(r"_(\d+)P(?=_|$)", name) or [0, 0])[1]) or None
        return f if name.startswith(kind + "_") and "Stacked" not in name and len(sizes) < 2 else None
    return f if f.coax and _COAX.fullmatch(symbol) and re.search(r"\d", name) and "Switch" not in name else None        # ('SMB_Jack_Vertical': whose?)


# words that say what a connector is for, never which one it is; a counter may stand behind them ('Motor 2', 'UART1')
_FOR = """power supply psu pwr vcc vdd vss vee vin vout vbat vbus vsys vmot gnd agnd dgnd pgnd ground in out input output inputs outputs
    battery bat batt uart usart serial tx rx txd rxd rts cts dtr console swo swclk swdio boot bootloader reset rst nrst en enable
    i2c twi sda scl smbus spi qspi mosi miso sck cs ss can canh canl lin rs232 rs485 rs422 modbus dmx midi i2s adc dac pwm analog digital
    dc ac lipo dio signal signals sig data clk clock trigger trig sync interrupt int irq motor motors mot stepper servo servos fan fans pump
    heater heat valve solenoid audio line temp temperature hall endstop limit stop ext external expansion extension exp aux auxiliary spare
    main ctrl control test tp measure monitor mon bootmode boot0 mode select sel bus link comm comms com charge charger charging solar load"""
# ... and those that are parts of their own as well: with a number of contacts beside them they may mean that part ('Relay 4 pin')
_THINGS = """relay relays buzzer speaker spk spkr mic microphone led leds rgb lamp light button buttons btn switch switches sw key keys encoder
    enc joystick pot probe sensor sensors sens"""
_SIDES = "left right up down top bottom upper lower front back"      # ('Motor left'; beside a word for the connector: which side of it?)
# the names of single contacts: more of them than the connector has are another one's ('GND VCC SCL SDA' on a 1x03)
_PINS = """vcc vdd vss vee vin vout vbat vbus vsys gnd agnd dgnd pgnd tx rx txd rxd rts cts dtr swo swclk swdio rst nrst en sda scl mosi miso sck
    cs ss canh canl int irq boot0"""
_POWER = "power supply psu pwr vcc vdd vin vbus vsys gnd ground dc in input charge charger charging battery bat batt load solar"    # (a USB-C land with 6 contacts)
_RADIO = "gps gnss lora lorawan lte gsm wifi wi-fi bluetooth ble bt zigbee"              # what an antenna's plug is for
_COUNTED = "swd jtag icsp isp debug dbg updi prog program programming programmer"              # (a figure behind these counts contacts)
_word = lambda words: "(?:" + "|".join(sorted(words.split(), key=len, reverse=True)) + ")"
_FOR, _THINGS, _SIDES, _COUNTED, _PINS, _POWER, _RADIO = map(_word, (_FOR, _THINGS, _SIDES, _COUNTED, _PINS, _POWER, _RADIO))
_PIN = re.compile(rf"(?:{_PINS}|gpio\d{{1,2}}|io\d{{1,2}}|\d{{1,2}}(?:\.\d)?v\d?)", re.I)
_BETWEEN = re.compile(r"[\s_\-/,;:()\[\]&.|\"'#=]+")
_DEGREES = r"[ -]?(?:\u00b0|deg(?:rees?)?)"
# KiCad's own description of such a symbol
_GENERIC = re.compile(r"(?i)Generic (?:(?:connectable )?(shielded )?(mounting pin )?connector|(screw terminal)), (single|double) row, (\d\d)x(\d\d)"
                      r"(?:, (?:odd/even|counter clockwise|top/bottom|row letter first|row letter last) pin numbering scheme[^,]*(?:, [^,]*?numbers\))?)?"
                      r"(?:, script generated(?: \(kicad-library-utils/schlib/autogen/connector/\))?)?")
_USB_TEXT = re.compile(r"(?i)USB (?:(2\.0-only)|(Power-Only))(?: (\d+)P)? Type-C (Receptacle|Plug) connector")
_SEXES = r"(?:fe)?male(?:[ -]?(?:pin[ -]?)?headers?)?|receptacles?|plugs?|(?:pin[ -]?)?(?:sockets?|headers?)(?:[ ,-]*female)?"          # (in a title: at_odds)
_ONCE = {"rows", "count", "pitch", "mils", "inch", "lies", "stands"}              # said twice, a cell speaks of two connectors ('1x4 + 1x4')


def _said_by_name(f):
    """Patterns of what the footprint's name says, whole and piece by piece, and the symbol's name whole. An x in a maker's number stands for
    any letter or figure when no other footprint of KiCad's has that number; a long number may have other marks between its figures ('MKDS
    1,5/2-5,08', '0430450200') or be cut short behind the series ('XT60', 'USB4105') and its contacts ('DF13-4P'), and JST's '-S(LF)(SN)' may
    follow. A number that goes on behind a hyphen is another one: 'DF3EA-04P-2V' is no DF3EA with 4 pins and 2 volts on it."""
    from .stdparts import kicad_names
    others = [n.split("_") for n, lib in kicad_names().items() if lib == f.lib and n != f.name and (not f.rows or _ROWS.search(n) and _ROWS.search(f.name)[0] in n)]
    figures = lambda p: "".join(("" if not i else r"[-./, ]*") + g if not re.match(r"0+[1-9]", g) else rf"(?:[-./, ]*{g}|[-./, ]+{g.lstrip('0')})"
                                for i, g in enumerate(re.findall(r"[A-Za-z]+|\d+", p)))
    any_letter = lambda p: re.search(r"x[x-]|-x", p) and not any(p in o for o in others)
    body = lambda p: "".join("[A-Z0-9]" if c == "x" and any_letter(p) else re.escape(c) for c in p).replace(r"U\.FL", r"U\.?FL")
    pieces = sorted({p for p in f.name.split("_") if len(p) > 1 and not re.fullmatch(r"\d+x\d+.*|\d+P|P[\d.]+mm|Vertical|Horizontal|SMD|THT|Terminal", p)}, key=len, reverse=True)
    usb, jst = re.match(r"USB_(?:(Micro|Mini)-)?([ABC])_", f.name), "JST" in f.lib
    return [re.escape(f.name), "Conn_Coaxial(?:_Small)?" if f.coax else re.escape(f.symbol),
            *([r"USB[ _-]?2(?:\.0)?|2\.0"] if f.usb and "USB3" not in f.name and f.count != 6 else []),
            *([rf"USB[ _-]?{usb[1]}(?:[ _-]?(?:Type[ _-]?)?B)?|{usb[1]}[ _-]?(?:USB[ _-]?B|USB|B)|USB[ _-]B[ _-]{usb[1]}" if usb[1] else rf"(?:USB[ _-]?(?:Type[ _-]?)?|Type[ _-]?){usb[2]}"] if usb else []),
            *(rf"{'(?:' + _series(f) + ')?' if jst else ''}{body(p)}(?:-S)?(?: ?\(LF\) ?\(SN\))?" + (r"(?!-\w)" if re.search(r"\d", p) else "") for p in pieces),
            *("0?" + figures(p) + r"(?![-,./]\w)" for p in pieces if re.search(r"\d", p) and "x" not in p and len(re.sub(r"[\W_]", "", p)) > 6),
            *(re.escape(h) + (rf"(?:-0*{f.count}P?)?" if f.count else "") + r"(?![-,./]\w)" for h in {re.split(r"[-,]", p)[0] for p in pieces} if re.fullmatch(r"(?=.*\d)\w{4,}", h))]


def _elsewhere(f):
    """What KiCad calls other footprints of the same library by, and not this one: '132134' on the land of a 132134-10, 'B10P-VH' on a B10P-VH-B."""
    from .stdparts import kicad_names
    pieces = lambda name: {p.lower() for p in name.split("_") if re.search(r"\d", p) and not re.fullmatch(r"\d+x\d+.*|P[\d.]+mm|\d+P", p)}
    return set().union(*(pieces(n) for n, lib in kicad_names().items() if lib == f.lib)) - pieces(f.name)


def _series(f):
    """'XH' of 'JST_XH_B4B-XH-A_1x04_...': the series, that a list glues to a number or to the pitch ('SHBM04B-SRSS-TB', 'XH2.54')."""
    return "|".join(p for p in f.name.split("_") if re.fullmatch(r"[A-Z]{2}", p)) or "-"


def _rules(f):
    """[(pattern, does the word fit the footprint, what it is)] in the order they are tried."""
    near = lambda mm, by=0.006: f.pitch is not None and abs(float(mm.replace(",", ".")) - f.pitch) < by
    yes, row = lambda m: True, lambda n: lambda m: bool(f.rows) and f.rows[0] == n
    size = lambda m: bool(f.rows) and (f.rows == (int(m[1]), int(m[2])) or f.count > 2 and f.rows == (int(m[2]), int(m[1])))     # ('4x1'; a 2x1 is another part)
    lies, stands = lambda m: f.lies, lambda m: f.stands
    rules = [*((p, yes, "name") for p in _said_by_name(f)),
             (r"Screw_Terminal_(\d\d)x(\d\d)", lambda m: f.block and size(m), "rows"),
             (r"Jumper_(?:(\d)_(?:Open|Bridged\d*)|N[OC](?:_Small)?)", lambda m: f.header and f.count == int(m[1] or 2), "count"),        # (KiCad's symbols)
             *([(rf"(?:{_series(f)})(\d\.\d{{1,2}})", lambda m: near(m[1], 0.05), "pitch")] if "JST" in f.lib else []),                  # ('XH2.54': so it is called)
             (r"(\d{1,2})\s?[x\u00d7*]\s?(\d{1,3})P?(?!\.|\s?mm)", size, "rows"),
             (r"(\d{1,3})[ -]?(?:pins?|pos|positions?|ways?|contacts?|circuits?|poles?|p)", lambda m: int(m[1]) == f.count, "count"),
             (r"(\d)[ -]?rows?", lambda m: bool(f.rows) and int(m[1]) == f.rows[0], "row"),
             (r"(?:P|pitch[ :=]*)?(\d{1,2}(?:[.,]\d{1,3})?)\s?mm(?:[ -]?pitch)?|(?:P|pitch[ :=]*)?(\d{1,2}[.,]\d{1,3})(?!\d|\s?(?:\"|''|in))(?:[ -]?pitch)?",
              lambda m: near(m[1] or m[2]), "pitch"),
             (r"0?\.(\d{1,3})\s?(?:\"|''|in(?:ch)?)(?:\s?pitch)?", lambda m: near(str(round(float("0." + m[1]) * 25.4, 2))), "inch"),
             (r"(\d{2,3})\s?mils?(?:\s?pitch)?", lambda m: near(str(round(int(m[1]) * 0.0254, 2))), "mils"),
             (r"(\d{1,2}(?:[.,]\d{1,2})?)\s?v(?:dc)?|\d{1,2}v\d{1,2}",                                             # what it carries; Hirose's '-1.25V' is
              lambda m: not m[1] or not f.name.startswith("Hirose_") or m[1] in ("3.3", "5", "9", "12", "24"), "volt"),      # the pitch of one that stands
             (rf"right[ -]?angled?|angled|horizontal|side[ -]entry|90{_DEGREES}|R/?A", lies, "lies"),
             (rf"vert(?:ical)?|straight|top[ -]entry|180{_DEGREES}", stands, "stands"),
             (r"SMD|SMT|surface[ -]mount(?:ed)?", lambda m: f.smd, "mount"), (r"P?TH|THT|thr(?:ough|u)[ -]?hole", lambda m: f.holes, "mount"),
             (r"single[ -]row", row(1), "row"), (r"(?:double|dual)[ -]row", row(2), "row"), (r"odd[ _/]even", row(2), "row"),
             (r"female[ -]?(?:pin[ -]?)?headers?|(?:pin[ -]?)?headers?[ ,-]*female", lambda m: f.socket, "name"),
             (r"female|receptacles?", lambda m: f.female, "name"), (r"(?:pin[ -]?)?sockets?", lambda m: f.socket or f.flat, "name"),
             (r"male", lambda m: f.male, "name"), (r"pin[ -]?headers?", lambda m: f.header, "name"), (r"pins?", lambda m: f.header or f.cable, "name"), (r"plugs?", lambda m: "Plug" in f.name, "name"),
             (r"headers?", lambda m: f.header or f.idc, "name"), (r"(?:box|boxed|shrouded)(?=[ -]?header)|IDC", lambda m: f.idc, "name"),
             (r"terminals?|blocks?", lambda m: f.block, "name"), (r"mounting[ _]?pins?", lambda m: bool(re.search(r"\dMP(?=_|$)", f.name)), "name"),
             (r"FPC|FFC", lambda m: f.flat, "name"), (r"https?://(?:www\.)?usb\.org/\S*", lambda m: f.usb, "name"),       # (KiCad's symbols point there)
             (rf"antenna|ant|rf|coax(?:ial)?|{_RADIO}", lambda m: f.coax, "name"), (r"jumpers?|jmp", lambda m: f.header, "name"),
             (r"(?:gpio|io|ios|gpios)\d{0,2}", yes, "for"), (r"ports?\d?", lambda m: "Plug" not in f.name, "for"), (r"(?:led|rgb|light)s?[ _-]?strips?\d?", yes, "for"),
             (rf"{_FOR}\d?", yes, "for"), (rf"{_THINGS}\d?", lambda m: bool(f.rows), "thing"),
             (rf"{_SIDES}\d?", lambda m: not f.flat and "Pin1" not in f.name, "side"),
             (rf"{_COUNTED}(\d{{0,2}})", lambda m: not m[1] or int(m[1]) == f.count, "name"), (r"conn|connectors?|con|generic", yes, "plain")]
    return [(re.compile(rf"(?:{rx})(?![^\W_]|[.,]\d)", re.I), fits, kind) for rx, fits, kind in rules]


def strangers(text, f, letters=True):
    """The words of a cell that neither the footprint's name (f: pair) nor the lists above vouch for. A bare figure is the number of contacts
    behind a word for the connector, and any behind a word for its use. letters: the line's designators are those of connectors; under any
    other ('K1') a 'Relay' is the relay."""
    from .bom_triage import DITTO
    text = unicodedata.normalize("NFKC", str(text or "")).strip()
    if text in ("~", "\u2013", "\u2014") or not text.strip("- "):
        return []
    g, u = _GENERIC.fullmatch(text), _USB_TEXT.fullmatch(text) if f.usb else None
    if g:
        has = lambda piece: bool(re.search(rf"\d{piece}(?=_|$)", f.name))
        fits = f.rows == (int(g[5]), int(g[6])) and (g[4].lower() == "single") == (f.rows[0] == 1) and (not g[1] or has("SH")) and (not g[2] or has("MP")) and (not g[3] or f.block)
    elif u:
        fits = f.name.startswith(f"USB_C_{u[4].capitalize()}_") and bool(u[2]) == (f.count == 6) and int(u[3] or f.count or 0) == (f.count or 0)
    if g or u or DITTO.fullmatch(text) or not re.search(r"[^\W_]", text):     # ('"' or '-//-' under a cell points at the line above)
        return [] if (g or u) and fits else [text[:60]]
    if not hasattr(f, "rules"):
        f.rules, f.elsewhere = _rules(f), _elsewhere(f)
    at, last, before, heard, out, pins = 0, "", "", {}, [], []
    while at < len(text):
        gap = _BETWEEN.match(text, at)
        if gap:
            at = gap.end()
            continue
        m, fits, kind = next(((m, fits, kind) for m, fits, kind in ((rx.match(text, at), fits, kind) for rx, fits, kind in f.rules) if m), (None, None, None))
        if not m:
            m = re.compile(r"\d{1,2}(?![^\W_]|[.,]\d)").match(text, at)
            counter = last in ("for", "thing", "side")
            fits, kind = (lambda m: int(m[0]) < 10, "counter") if counter else (lambda m: last == "name" and int(m[0]) == f.count, "count")
        said = (m or re.compile(r"[^\s,;]+").match(text, at))[0][:60]
        at += len(m[0]) if m else len(re.compile(r"[^\s,;]+").match(text, at)[0])
        if (not m or not fits(m) or said.lower() in f.elsewhere or kind in _ONCE and kind in heard
                or kind == "pitch" and last in ("for", "thing", "side") and not re.search(r"(?i)p", said)             # ('Audio out 3.5mm' is a plug's size)
                or f.usb and f.count == 6 and kind in ("for", "thing", "side") and not re.fullmatch(rf"{_POWER}\d?", said, re.I)    # (it has no data)
                or re.fullmatch(r"(?i)sockets?", said) and re.fullmatch(r"(?i)(?:relay|lamp|leds?|light|key|switch|sw)s?", before)):       # a relay's own socket
            out.append(said)
            last = before = ""
            continue
        heard.setdefault(kind, said)
        if _PIN.fullmatch(said):
            pins.append(said)
        last, before = kind, said
    if len(pins) > (f.count or 99):
        out.append(" ".join(pins)[:60])
    if "side" in heard and set(heard) - {"side", "for", "thing", "counter", "volt"}:
        out.append(heard["side"])
    if "thing" in heard and (not letters or {"rows", "count"} & set(heard)):
        out.append(heard["thing"])
    return out


def at_odds(title, f):
    """The words of a column's title that name another connector than this one ('Value (all sockets)' over a header's). A title may be about
    anything else, so its other words say nothing, and one that lists what there is ('Male/Female') names this one too."""
    if not hasattr(f, "rules"):
        f.rules, f.elsewhere = _rules(f), _elsewhere(f)
    heard, at = {}, 0
    while at < len(title) and not _CONTACTS.fullmatch(title.strip().lower()):
        m, fits, kind = next(((m, fits, kind) for m, fits, kind in ((rx.match(title, at), fits, kind) for rx, fits, kind in f.rules) if m), (None, None, None))
        if m and (kind in ("rows", "count", "pitch", "row") or kind == "name" and re.fullmatch(_SEXES, m[0], re.I)):
            heard.setdefault(kind, []).append((bool(fits(m)), m[0]))
        at = m.end() if m else re.compile(r"[^\W_]+|[\W_]").match(title, at).end()
    return [word for said in heard.values() if not any(fits for fits, _ in said) for _, word in said]


def unknown(text, f, letters=True):
    """The first of them (strangers), '' when every word is known."""
    return next(iter(strangers(text, f, letters)), "")


# what the reader puts on a line beside its cells, and what says that a cell was not read as it stands
_ASIDE = ("designator", "qty", "dnp", "footprint", "row", "other_cells", "other_lines", "altium_item_guid", "altium_revision_guid")
_NUMBERS = {"mpn": "part number", "mpn_cell": "part number", "lcsc": "LCSC number", "lcsc_invalid": "LCSC number", "digikey": "DigiKey number",
            "altium_supplier_pn": "supplier's number"}
NUMBERS = frozenset(_NUMBERS.values()) - {"part number"}          # (what doubt() calls a number that a part search would look up)
_TITLES = {"libref": "LibRef", "altium_design_item_id": "Design Item ID"}
# titles over figures that count, price, date or place the sheet's rows ('Unit Price', 'Mid X (mm)'): every word is one of these. A figure
# under any other title is asked with it ('Angle: 90'), the number of contacts as that ('Pin count: 6')
_OF_THE_SHEET = re.compile(r"(?:(?:{0}|{1}) )*(?:{0})(?: (?:{0}|{1}))*".format(*(_word(x) for x in (
    "qty quantity qnty count pieces pcs price prices cost costs total subtotal amount stock moq item items id no nr line index lp x y rot rotation date",
    r"\d+ unit units per board boards pcb order ordered in on hand usd eur gbp cny rmb inr ext extended each min minimum max mid center centre ref pos mm mil "
    "checked needed required used buy for of the all jlc jlcpcb lcsc format number reference references design lot pc rs"))))
_ROW_NUMBER = re.compile(r"(?<![^\W_])(?:items?|id|no|nr|number|line|index|lp|ref|references?)(?![^\W_])")
_AMOUNT = re.compile(r"[-+]?(?:\d{1,3}(?:[,.' ]\d{2,3})+|\d{1,7})?(?:[.,]\d*)?")
_DAY = re.compile(r"(\d{4}([-/.])\d\d?\2\d\d?)(?:[ T][\d:.]+)?")
_DATED = re.compile(r"(?<![^\W_])(?:date|day|time|datum|fecha|created|added|modified|updated|changed|revised|revision)(?![^\W_])")
_CONTACTS = re.compile(r"(?:(?:(?:total )?(?:number|no|nr|num) )?of )?(?:total )?(?:pins?|positions?|contacts?|poles?|ways?)(?: (?:count|total|number|no|nr|qty))?|"
                       r"(?:(?:(?:total )?(?:number|no|nr|num) )?of |total )pos|pos (?:count|total|qty)")
_NAMES_IT = re.compile(r"(?<![^\W_])(?:ref(?:erence|s|des)*|desig(?:nators?|nations?)?|des|value|name|parts?|components?|top|bottom|s)(?![^\W_])")     # what a designator stands under
# ... and what a designator itself says of the kind ('5V_ScrewTerm1', '1X3SERVO1', 'JST_XH2'): these words only, it may be called anything
_IN_DESIGNATOR = re.compile(r"(?i)\d{1,2}x\d{1,2}|jst|molex|phoenix|usb|screw|term(?:inal)?|header|hdr|socket|skt|(?:fe)?male|plug|receptacle|jack|sma|u\.?fl|fpc|ffc|idc|xt\d0")
_FIGURE = re.compile(r"[-+]?\d+(?:[.,]\d+)*\s?(?:mm|mil|\u00b0)?|yes|no|true|false|x", re.I)
# the letters of a connector's designator ('J2', 'CN_1'); under others ('K1', 'SW3') a word for a part of its own means that part
_LETTERS = re.compile(r"(?:J|P|X|CN|CON|CONN|JP|H|HD|HDR|TB|XS|XP|PL|SK)(?![A-Za-z])", re.I)


def refs(line):
    """The designators of a line, {'J1', 'J2'}, those of a range too; not what else its cell says ('J2 6-pin', 'J3, socket', 'J4*')."""
    from .bom_triage import ref_keys
    out = set()
    for item in re.split(r"[,;\n]+", str(line.get("designator") or "")):
        words = [m[0] if m else "" for m in (re.match(r"[\w.+-]*\w", w.strip("():")) for w in item.split())]
        first = re.match(r"[^\d\W]*", words[0])[0] if words else ""
        out |= {w for n, w in enumerate(words) if re.search(r"\d", w) and (not n or first and re.match(r"[^\d\W]*", w)[0] == first)}
    return out | ref_keys(" ".join(out), limit=999)


def _without(text, own):
    """The text without these designators: 'J2: black' says black. One that names none of them stays as it is."""
    words = re.split(r"[\s,;]+", text)
    rest = [w for w in words if w.strip("():") not in own]
    return " ".join(rest) if len(rest) < len(words) else text


def about(line):
    """[[title, text]] of all that a line says of its designators, for the other lines of one of them (bom_triage._tell_connectors)."""
    from .bom_triage import other_cells
    cells = line.get("row") or [[_TITLES.get(k, k.removeprefix("altium_").capitalize()), v] for k, v in line.items()
                                if v and k not in ("dnp", "other_cells", "bom_hold", "bom_note")] + list(other_cells(line).items())
    own = refs(line)
    return [[h, t] for h, t in ((h, _without(" ".join(str(t).split()), own)) for h, t in cells) if t]


def _of_the_sheet(title, said):
    """A figure that only counts, prices, places or numbers the row. A maker's number can be figures alone ('61300411821', '43045-0200') and
    stand under 'Item': no row has more than four of them, no amount a hyphen between them."""
    if re.search(r"[^\W\d_]", said) or not _OF_THE_SHEET.fullmatch(title):
        return False
    if _ROW_NUMBER.search(title):
        return len(re.sub(r"\D", "", said)) < 5
    return all(_AMOUNT.fullmatch(re.sub(r"[^\d.,'+-]", "", x)) for x in re.split(r"\s*[/;|]\s*|(?<=\d)\s+(?=\d+[.,])", said))


def _said(head, text, line):
    """What a cell under this title says of the part: its text without the line's own designators, a bare figure with its title; '' for the
    footprint's own cell and for one that only counts, dates, prices or places the row."""
    from . import bom_triage as T
    title, said = T._hnorm(head), " ".join(str(text).split())
    if _CONTACTS.fullmatch(title) and _FIGURE.fullmatch(said):
        return f"{said} pins"
    if title in ("count", "amount") and said.isdigit() and str(line.get("qty") or said) != said:         # (a second one beside 'Qty: 1')
        return f"{said} {head}"
    if said == " ".join(str(line.get("footprint")).split()) or _of_the_sheet(title, said):
        return ""
    if day := _DAY.fullmatch(said):                                                          # (Excel makes the 6th of January of '1-6')
        return "" if _DATED.search(title) else day[1]
    if title in ("layer", "side") and re.fullmatch(r"(?i)(?:top|bottom)(?: ?(?:layer|side))?|[TBF]|[FB]\.Cu", said):
        return ""
    if (title in T.FIELDS["dnp"] or title in T.FIELDS["fitted"]) and T.only_a_mark(text):
        return ""
    rest = _without(said, refs(line))
    if not rest:                                                                             # (J1 in the column 'Female': that is what it is)
        return _NAMES_IT.sub("", title)
    return f"{rest} {head}" if _FIGURE.fullmatch(rest) and not _OF_THE_SHEET.fullmatch(title) else rest


def told(line):
    """[(title, text)] of all that a line without a part number says: two lines of one part that differ in it are both asked (librarian._other_lines)."""
    return [(f"row {h}", _said(h, t, line)) for h, t in line.get("row") or ()] + [("row", "" if line.get("row") else "none"),
                                                                                ("note", line.get("bom_hold") or line.get("bom_note"))]


def doubts(line, f):
    """[(column, word)] of all that keeps a line without a part number from going out on the footprint it names. Its Footprint cell must name
    the footprint whole, and every other cell of its row, whatever its column, and every row beside it that speaks of it hold known words
    only (strangers). All of them, so that a person who lets the part go all the same has read them all and a later word asks again.
    [("", "")] for a line that the reader holds, has a note on or gave no row."""
    if line.get("bom_hold") or line.get("bom_note"):
        return [("", "")]
    out, cell = {}, str(line.get("footprint") or "").strip()
    lib, _, name = cell.rpartition(":")
    if name != f.name or lib not in ("", f.lib):
        out[cell[:60]] = "Footprint"
    for k, head in _NUMBERS.items():
        if not no_number(line.get(k)):
            out.setdefault(str(line[k])[:60], head)
    if not line.get("row"):
        return [(head, word) for word, head in out.items()] or [("", "")]
    letters = all(map(_LETTERS.match, refs(line)))
    cells = [(_TITLES.get(k, k.removeprefix("altium_").capitalize()), v) for k, v in line.items() if v and k not in (*_ASIDE, *_NUMBERS)]
    for m in _IN_DESIGNATOR.finditer(" ".join(sorted(refs(line)))):
        kind = {"hdr": "header", "skt": "socket", "screw": "terminal", "term": "terminal"}.get(m[0].lower(), m[0])
        if strangers(kind, f):
            out.setdefault(m[0], "Designator")
    for head, text in [*cells, *line["row"]]:
        for word in strangers(_said(head, text, line), f, letters):
            out.setdefault(word, str(head)[:40])
    for head in dict.fromkeys(str(h) for h, _ in line["row"]):
        for word in at_odds(head, f):
            if word.lower() not in map(str.lower, out):
                out[word] = f"the title {head[:40]!r}"
    return [(head, word) for word, head in out.items()]


def doubt(line, f):
    """The first of them (doubts), None when the line may go."""
    return next(iter(doubts(line, f)), None)


def words(footprint):
    """The footprint's name as a description: 'Connector JST XH B4B-XH-A, 1x04, 2.5 mm pitch, vertical'."""
    land = _land(footprint)
    if not land:
        return ""
    name = re.sub(r"_Pad[\d.x]+mm\w*|_HandSolder\w*", "", land[1])
    name = re.sub(r"(_\d+x\d+)-(\d?)MP(?=_|$)", lambda m: f"{m[1]}_{m[2] + ' ' if m[2] > '1' else ''}mounting pins", name)
    name = re.sub(r"_Pin1(Left|Right)(?=_|$)", lambda m: f"_pin 1 {m[1].lower()}", name)
    name = re.sub(r"_P(\d+)(?:\.(\d*?)0*)?mm(?=_|$)", lambda m: f"_{m[1]}{'.' + m[2] if m[2] else ''} mm pitch", name)
    head, tail = [], []
    for w in name.split("_"):
        if re.fullmatch(r"\d+x\d+|[\d.]+ mm pitch|\d+P|(?:\d )?mounting pins|pin 1 \w+", w):
            tail.append(w)
        elif re.fullmatch(r"(?i)vertical|horizontal|\d+-degree|angled|straight|SMD|THT|TopMnt|EdgeMount|TopEntry|SideEntry", w):
            tail.append({"topmnt": "top mounted", "edgemount": "edge mount"}.get(w.lower(), w if w.isupper() else w.lower()))
        elif w:
            head.append({"PinHeader": "Pin header", "PinSocket": "Pin socket", "TerminalBlock": "Terminal block"}.get(w, w))
    first = " ".join(head)
    if not re.match(r"Pin header|Pin socket|Terminal block|USB|IDC", first):
        first = "Connector " + first
    return ", ".join([first.replace("USB C Receptacle", "USB-C receptacle"), *tail])
