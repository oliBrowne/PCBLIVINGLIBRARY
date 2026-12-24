"""Whether a description is of another part than the passive, the diode, the plug or the switch on its line: 'IC REG LDO 5V SOT-89-3' beside a
capacitor's number, 'RES 10K 1% 0603' beside a connector's.

A list names other parts beside a passive all the time, for it says what the passive is there for: 'LDO output cap', 'MOSFET gate pull-down', 'crystal
load'. So a word for another part is no reason to hold a line. On 5,964 lines of resistors, capacitors, coils and beads of 1,250 real lists 83 different
descriptions name another part, and all right ones also say what the passive is (its name, dielectric or value) or what it does or where it sits, the last
word behind the other part's name. A text that says neither is the other part's. A chip has facts to compare with (part_kinds.other_kind)."""
import re

from . import part_kinds as PK, stdparts as SP

# not a word for this part in 'no external capacitor', 'switched capacitor', 'low capacitance', 'cap-free'
_CHIPS_OWN = r"(?<!external )(?<!internal )(?<!integrated )(?<!built-in )(?<!switched )(?<!switched-)(?<!no )(?<!low )(?<!junction )(?<!input )(?<!gate )"
# (general symbols, the words that show a text is on such a part whatever other part it names)
_OWN = [(re.compile(symbol), re.compile(f"(?i){_CHIPS_OWN}(?:{words})")) for symbol, words in (
    (r"R(?:_US)?$", r"resist|r[ée]sist|widerst|(?<![a-z])res(?![a-z])|电阻|電阻|(?:metal|thick|thin|carbon)[ -]film|резист"),
    (r"C(?:_Polarized)?$", r"capacit(?!ive)|condens|kondens|mlcc|(?<![a-z])caps?(?![a-z]|[ -](?:free|less))|电容|電容|(?<![a-z\d])(?:x[5678][rstp]|y5v|c0g|np0|cog)(?![a-z\d])|(?<![a-z])elko|puffer|конденс|байпас"),
    (r"L$", r"induct|chokes?(?![a-z])|coils?(?![a-z])|drossel|spule|(?<![a-z])ind(?![a-z])|电感|電感|дросс"),
    (r"FerriteBead", r"bead|ferrit|磁珠|induct|chokes?(?![a-z])"),
    (r"(?:Poly)?[Ff]use", r"fuse|sicherung|предохр|(?<![a-z])ptc|保险|hold|trip|slow|fast|медлен|быстр|breaking"),
    (r"Varistor", r"varist|(?<![a-z])movs?(?![a-z])|surge|esd|clamp|protect|transient|suppress|压敏"),
    (r"Thermistor", r"therm|(?<![a-z])[np]tc(?![a-z])|temp|heat|热敏"),
    (r"Crystal", r"crystal|xtal|quar[tz]z?|resonat|[mk]hz|clock|(?<![a-z])osc|кварц|晶振|(?<![a-z])[hl]se(?![a-z])"),
    (r"LED", r"(?<![a-z])leds?(?![a-z])|light|lamp|indicat|status|leucht|发光|светод|diffus|\d ?nm(?![a-z])|mcd"),
    (r"D_|D$", r"diod|二极管|диод|rectif|schottky|zener|(?<![a-z])tvs|esd|clamp|protect|surge|fly-?back|free-?wheel|reverse|or-?ing|boot|catch|snubb|suppress|стабил|polarity|vari|tuning"))]
# what a passive does ('gate pull-up', 'IMU bulk decoupling') ..
_JOB = re.compile(r"(?i)pull|strap|terminat|divid|bias|discharg|bleed|snubb|damp|settling|bypass|de-?coupl|coupling|abblock|entkoppl|puffer|bulk|reservoir|smooth|compensati|filter|hysteresis|feedback|gate drive|isolat|delay|"
                  r"timing|debounc|jumper|link|matching|(?<![a-z])(?:sens(?:e|ing)|limit\w*|series|shunt|nr|ss|soft-?start|leg|(?<!\dv )(?:in|out)put(?= *$)|load(?= *$)|"
                  r"(?:vcc|vdda?|avdd|vref|vbus|vin|vout|gnd|supply|rail)(?= *(?:$|[=\d+-])))(?![a-z])|(?<![a-z])ldo[ /-]+(?:in|out)put")
# .. the pin it is at or the setting it makes, the last word ('MOSFET gate', 'op amp gain')
_PIN = re.compile(r"(?i)(?<![a-z])(?:gates?|base|source|drain|collector|emitter|anode|cathode|gain|threshold|offset|loop|frequency|current|voltage|set(?:ting|point)?|program\w*|adjust\w*|address|in|out|inputs?|outputs?|contrast|"
                  r"shield|noise|ripple|hold-?up|back-?up|start-?up|tuning|trim|coil|contacts?|pins?|side|bus|line|net|path|leg|top|bottom|upper|lower|"
                  r"n?rst|en|fb|bst|vcp|comp|rbias|iset|ilim|prog|aref|sda|scl|cs|sck|miso|mosi|tx|rx|boot)(?= *(?:[a-z]?\d{1,2})?(?: +(?:high|low))? *$)")
# .. and what no chip's catalogue text says in a phrase without a name ('.., current limit' does)
_JOB_ALONE = re.compile(r"(?i)pull[ -]?(?:up|down)|strap|terminat(?!\w* reg)|snubb|bypass|de-?coupl|coupling|abblock|entkoppl|puffer|bulk|reservoir|smooth|bleed|debounc|damping|divider|jumper|"
                        r"(?<![a-z])(?:rc|emi|esd|noise) filter|(?<![\d.])0 ?(?:ohm|Ω)|boot[ -]?(?:select|mode|config)|feedback(?= (?:buck|boost|ldo|regulator|dc))")
# .. in the languages that name the job first ('sortie régulateur', 'затвор MOSFET', 'LDO输出')
_JOB_ABROAD = re.compile(r"(?i)(?<![^\W\d_])(?:sorties?|entr[eé]es?|salidas?|entradas?|sa[ií]das?|uscit[ae]|ingress[oi]|lissage|filtrage|d[eé]couplage|desacopl\w+|disaccoppiamento|tirage|rappel|grille|"
                         r"(?:вы|в)ход[аеу]?|баз[аыеу]|подтяж\w+|развязк\w+|затвор\w*|обратн\w+ связ\w+|сглажив\w+|нагрузочн\w+|согласован\w+|питани[яе](?= \w))(?![^\W\d_]| *\d)|"
                         r"去耦|退耦|耦合|旁路|滤波|反馈|限流|栅极|基极|负载|上拉|下拉|终端|匹配|补偿|供电|自举|分压|采样|输[出入](?!电[压流])")
_PARTS = PK._THINGS | {"diode", "TVS", "LED", "MOSFET", "transistor", "triac"}                                # (a 'decoupling capacitor', a 'snubber diode')
_STATE = re.compile(r"(?i)(?<![a-z])(?:heart ?beat(?![a-z])|(?:on|off|ok|good|fault|error|ready|fix|lock(?:ed)?|connected|active|alive|activity)(?= *$))")    # what an LED tells ('relay on', 'GPS fix')
_CHIP_FIGURE = re.compile(r"(?i)\d ?(?:[munkµ]?[vaw]|[kmg]?hz|bits?|ch\w*|pins?)(?![a-z])")                        # 'LDO 3 A output current'
_BETWEEN = re.compile(r"(?<![A-Za-z-])(?:in|across|between|into|through|is|are)(?![A-Za-z+-])")                    # ('IN+' is a pin)
# another part's text for sure: a chip's package, the way distributors begin their texts ('IC REG LINEAR', 'RES 10K OHM')
_LEADED = r"T?SOT|SOD|SOIC|SO|H?[TQMV]?S?SOP|[A-Z]{0,2}(?:QFN|DFN|QFP|SON|BGA|LGA)|P?DIP"
_PACKAGE = re.compile(rf"(?i)(?<![a-z\d])(?:(?:{_LEADED}|SC|TO|DO)-?\d+(?:-\d+)?|\d{{1,3}}-(?:{_LEADED}))(?![a-z\d])")                       # 'SOT-23-5', '16-SOIC'
_CATALOGUE = re.compile(r"(?:IC|TRANS|MOSFET|DIODE|RES|CAP|IND|FIXED IND|FERRITE|FUSE|CRYSTAL|LED|SWITCH|RELAY|SENSOR|XTAL|TVS|BRIDGE RECT|OPTOISO\w*|VARISTOR|THERM\w*|INDUCTOR|CONN|IGBT|TRIAC|RF|TRANSFORMER|BUZZER) [A-Z\d]")
_CHIP = re.compile(r"(?:SMD )?(?:IC|Integrated Circuits?)$|IC [A-Z][A-Z/]+ [A-Z\d]")               # ('IC TXRX/ETHERNET 10/100', where no word of it is a kind we know)
_CHIP_SIZE = re.compile(r"(?<![\d.])(?:01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![\d.])")
_UNITS = {"R": "Resistors", "R_US": "Resistors", "C": "Capacitors", "C_Polarized": "Capacitors", "L": "Inductors"}
_VALUE = re.compile(r"(?i)(?<![a-z\d.])\d+(?:[.,]\d+)? ?(?:[munpµ]f|[unpµm]h|[kmg]?(?:ohms?|[ωΩ]))(?![a-z\d])")
# a text of nothing but figures ('100nF 50V 10%', '10k 1% 0603'): the unit of its value says of which passive it is ..
_MEASURED = [(kind, re.compile(rf"(?<![\w.,])\d+(?:[.,]\d+)? ?(?:{unit})(?!\w)")) for kind, unit in (
    ("capacitor", "[nuµμ][fF]|mF"), ("small capacitor", "[pP][fF]"), ("inductor", "[nuµμm]H"), ("resistor", r"[kKM](?:\d{1,2}| ?(?:[oO]hms?|OHMS?|[ωΩ]))?"))]
# .. and on which parts it is another's ('20pF' may be a crystal's load, '10k' the resistor of an LED, '60 mOhm' a coil's loss)
_NEVER_ITS = [(re.compile(symbol), kinds) for symbol, kinds in (
    (r"R(?:_US)?$", ("capacitor", "small capacitor", "inductor")), (r"C(?:_Polarized)?$", ("resistor", "inductor")), ("L$|FerriteBead", ("capacitor", "small capacitor")),
    ("LED|D_|D$|(?:Poly)?[Ff]use|Crystal|Conn|USB|SW_|Q_", ("capacitor", "inductor")))]
# .. KiCad's libraries of parts that may be bought by one; a chip or a transistor of any other has none
_BY_VALUE = re.compile(r"kicad:(?:Device|Filter|RF_Filter|RF|Transformer|Potentiometer_Digital|Simulation_SPICE|pspice|Jumper|Mechanical|Graphic|power):")
_DIELECTRIC = re.compile(r"(?i)(?<!\w)(?:x[5-8][rstu]|[yz]5[uvp]|c0g|cog|np[0o])(?!\w)")
# a capacitor's own code with its tolerance ('104K 50V': 100 nF, K = 10 %, M = 20 %), and what makes such a text ohms ('475K 1%')
_ITS_CODE = re.compile(r"(?i)(?<![\w.,])(?:\d\d[1-9]|\d\d0(?=.*\dk?v))[km](?!\w)")
_NO_CODE = re.compile(r"(?i)ohm|[ωΩ]|\d ?m?w(?![a-z])|(?<![\d.])(?!(?:10|20) ?%)\d[\d.]* ?%")
# a plug's or a switch's line names what is behind it ('Hall sensor', 'LED power injection', 'FPGA JTAG'), so it takes more to tell: these cannot be there ..
_NEVER_PLUGGED = {kind for kind, *_ in PK.KINDS} - set(
    "LED|sensor|temperature sensor|motion sensor|GNSS receiver|radio|display|microphone|relay|motor driver|battery charger|development board|FPGA|microcontroller|thermistor|potentiometer|photodiode|buzzer|transformer|Ethernet|"
    "CAN|RS-485|RS-232|connector|solder jumper|test point|driver|filter|USB bridge|real-time clock|secure element".split("|"))
# .. and these words are its own: all of them, and those that also clear a catalogue's text ('CONN IC DIP SOCKET 8POS')
_PLUGS = (re.compile(r"(?i)conn|header|headr|socket|jack|plug|recept|terminal|buchse|stecker|klemm|steck|leiste|разъ|клемм|端子|连接器|連接器|插|排针|排母|holder|cable|crimp|(?<![a-z])(?:hdr|wires?|wiring|pitch|mat(?:e|es|ing)|slot|card|edge|"
                     r"modules?|boards?|shields?|probes?|antenn\w*|jst|molex|fpc|ffc|sma|u\.?fl|rj-?\d+|d-?sub|usb|pogo|\d+ ?p(?:os|ins?|ositions?)?|\d+ ?ways?)(?![a-z])"),
          re.compile(r"(?i)conn(?![a-z])|connect|header|headr|socket|jack|plug|recept|terminal|holder|cable|(?<![a-z])hdr"))
_SWITCHES = (re.compile(r"(?i)switch|butt?on|taster|schalter|кнопк|开关|開關|按键|tact|(?<![a-z])(?:[sd]p[sd]t|sp\dt|dip|reed|toggle|slide|rotary|encoder|push|keys?|reset|boot|actuator|joystick|knob)(?![a-z])"),
             re.compile(r"(?i)(?<!load )(?<!load-)(?<!analog )(?<!power )(?<!rf )(?<!side )switch(?!ing|ed)|butt?on|tact|(?<![a-z])(?:toggle|slide|rotary|encoder|joystick|knob)(?![a-z])"))


def _kinds(text):
    return [(m.end(), kind) for kind, says, _ in PK.KINDS for m in says.finditer(text)]


def _phrases(text):
    return re.split(r"[,;:]|\.(?!\d)|(?<!\S)-(?!\S)", text)


def _joined(between):
    """Whether two words are of one phrase by what stands between them: a few words and none like 'for', 'in', 'across'."""
    words = f"x{between}y"
    return len(PK.before_use(words).split()) == len(words.split()) < 6 and not _BETWEEN.search(between)


def _bare(text):
    """A text in English without what stands in brackets."""
    return re.sub(r" +", " ", re.sub(r"\([^()]*\)|\[[^\]]*\]", " ", PK.plain(text))).strip()


def _on_a_passive(symbol, text, values):
    facts = next((f for rx, f in PK._GENERAL if rx.match(symbol)), "")
    own, raw = next((rx for sym, rx in _OWN if sym.match(symbol)), None), text.lower()
    if not facts or not own:
        return ""
    unit = _UNITS.get(symbol)
    if unit == "Resistors":                                     # (the shunt itself; 'current sense amplifier' is a chip)
        text = re.sub(r"(?i)current[ -]sens(?:e|ing)(?![ -]*(?:amp|monitor|ic\b|transduc))", " sense ", text)
    passive = unit or symbol.startswith("FerriteBead")
    if passive:                                                 # ('LT6202 output series isolator')
        text = re.sub(r"(?i)(?<!opto-)(?<!opto)(?<!photo)(?<!photo-)(?<!digital )(?<!channel )isolators?(?![a-z])", " isolation ", text)
    said = _bare(text)
    head, sure = SP._ITS_FEATURES.split(said)[0], bool(_PACKAGE.search(said))
    kind = PK.other_kind(PK.plain(SP._where_it_sits(said)) if unit in ("Resistors", "Capacitors") else said, facts)
    if not kind and symbol.startswith("LED") and (other := PK.diode_kind(said)) in ("Zener", "Schottky", "TVS"):
        kind = f"{other} diode"
    if not kind and (sure or _CATALOGUE.match(text.strip())):   # ('IC GATE OR 1CH 3-INP SC70-6': whatever kind stands anywhere in it)
        named = [k for _, k in _kinds(PK.plain(text))]
        kind = named[0] if named and not {k for _, k in _kinds(facts)} & set(named) else ""
    if not kind and _CHIP.match(text.strip()) and not (_JOB.search(head) or _PIN.search(head)):
        kind = "chip"
    if not kind or own.search(head) or passive and kind == "filter" or unit == "Capacitors" and "puffer" in raw:         # ('Puffer', which is a chip in English)
        return ""
    ohms = kind in ("potentiometer", "thermistor", "bead", "photodiode", "varistor")                       # (these have some as well)
    if any(v in values and (not ohms or v == 0) for v in _values(unit, head)):
        return ""
    if sure:
        return kind
    if kind == "LED" and not (_CATALOGUE.match(text.strip()) or _CHIP_SIZE.search(said) or re.search(r"(?i)\d ?nm(?![a-z])|emitting|mcd", said)):
        return ""                                               # (written beside the resistor that serves it, without a word more)
    for phrase in _phrases(head):
        end, last = max(_kinds(phrase), default=(None, ""))
        if end and (_JOB_ABROAD.search(phrase) or last not in _PARTS and (m := _JOB_ALONE.search(phrase)) and m.end() < end          # ('decoupling MCU')
                    or symbol.startswith("LED") and len(phrase.split()) < 4 and _STATE.search(phrase)):
            return ""
        if end is None:
            if _JOB_ALONE.search(phrase):
                return ""
        elif any(m.start() >= end - 1 and _joined(phrase[end:max(end, m.start())]) for m in _JOB.finditer(phrase)):
            return ""
        elif (m := _PIN.search(phrase)) and m.start() >= end and not _CHIP_FIGURE.search(phrase[end:m.start()]) and _joined(phrase[end:m.start()]):
            return ""
    return kind


def _values(unit, text):
    from .altium_export import description_values
    return {float(v) for c, v in description_values(text, unit, loose=True) if c == unit} if unit else set()


def _on_a_plug(words, text, not_a_kind=()):
    some, clear = words
    said = _bare(text)
    head = SP._ITS_FEATURES.split(said)[0]
    named = [k for _, k in _kinds(said) if k not in not_a_kind]
    if not named:
        return ""
    catalogue = _CATALOGUE.match(text.strip())
    if catalogue and not re.match("CONN|SWITCH|LED", catalogue[0]) or _PACKAGE.search(said) or _CHIP_SIZE.search(said):
        return "" if clear.search(head) else named[0]
    if some.search(head):
        return ""
    if passive := next((k for k in named if k in ("resistor", "capacitor", "inductor", "bead") and _VALUE.search(said)), None):
        return passive                                          # ('Thick Film Resistors 1/16watt 20Kohms 1%')
    phrase = PK.before_use(_phrases(head)[0])                   # nothing but the part, its figures and its package: 'CAN transceiver', 'N-channel MOSFET 30V'
    kinds = [x for x in _kinds(phrase) if x[1] in _NEVER_PLUGGED and x[1] not in not_a_kind]
    if not kinds:
        return ""
    end, kind = max(kinds)
    left = PK._FILLER.sub(" ", PK._BUS.sub(" ", phrase[end:]))
    return kind if all(re.fullmatch(r"[\W\d.%]+", w) or PK._CASE.fullmatch(w) or PK._FIGURE.fullmatch(w) for w in left.split()) else ""


def in_anothers_unit(source, text):
    """The passive a text of nothing but figures is of when the part drawn has no value in that unit: 'capacitor' for '100nF 50V' on a resistor or a plug."""
    name, text = str(source or "").split(":")[-1], str(text or "")
    said = [(kind, rx) for kind, rx in _MEASURED if rx.search(text)]
    chip = str(source or "").startswith("kicad:") and not _BY_VALUE.match(source)
    never = next((kinds for rx, kinds in _NEVER_ITS if rx.match(name)), ("capacitor", "inductor") if chip else ())
    if len(said) != 1 or name in ("C", "C_Polarized") and _ITS_CODE.search(text) and not _NO_CODE.search(text):
        return ""
    kind = said[0][0].split()[-1]
    if said[0][0] not in never and not (kind in never and _DIELECTRIC.search(text)):              # ('22pF C0G' is no transistor's own capacitance)
        return ""
    left = said[0][1].sub(" ", text)
    left = PK._FILLER.sub(" ", PK._BUS.sub(" ", _DIELECTRIC.sub(" ", left) if kind == "capacitor" else left))
    nothing_else = all(re.fullmatch(r"[\W\d.%]+", w) or PK._CASE.fullmatch(w) or PK._FIGURE.fullmatch(w) for w in re.split(r"[\s,;/()]+", left) if w)
    return kind if nothing_else else ""


def of_another(source, text, values=()):
    """The kind of part a description is of when that is another than the one drawn ('linear regulator' for 'IC REG LDO 5V SOT-89-3' on a capacitor), ''
    when it is of this one or does not say. source: the symbol's ('kicad:Device:C'); values: this part's own, in ohms, farads or henries."""
    library, name, text = ([""] + str(source or "").split(":"))[-2], str(source or "").split(":")[-1], str(text or "")[:2000]
    if library.startswith("Connector") or library == "standard" and re.match("Conn|USB", name):
        return _on_a_plug(_PLUGS, text)
    if library == "Switch":
        return _on_a_plug(_SWITCHES, text, ("multiplexer", "connector"))
    return _on_a_passive(name, text, values) if library in ("Device", "standard") else ""
