"""What kind of part a text says it is, and whether two texts can be about one part: 'op amp' beside a 555 timer, 'Zener' beside a
switching diode, 'NPN' beside a MOSFET. A line of a parts list whose words cannot be true of its part number is held (Oliver 2026-12-23:
"0 should be wrong"); a word that is only unknown holds nothing here (order_codes.unknown_words does that where nobody has looked at a part).

The table is what makers' catalogues call a part, with the KiCad libraries whose parts are called so. It was counted over KiCad's own 22,900
symbols: a library vouches for a kind when at least 3 % of its parts carry the word."""
import re

_word = lambda rx: re.compile(rf"(?i)(?<![a-z])(?:{rx})(?![a-z])")
_INSIDE = r"MCU|CPU|DSP|FPGA|CPLD|GPU|RF (?:Module|Bluetooth|WiFi|ZigBee)|Security"                       # a chip with a bit of everything in it
_GATES = r"74\w*|4xxx\w*|Logic(?! LevelTranslator)"
_END = r"(?= *(?:$|[,;(/]))"                       # the last word of a phrase: the noun ('pressure sensor', not 'sensor supply')
# (the kind, how a line says it (makers', DigiKey's and other languages' words), the libraries, by the beginning of their name, whose parts are called so)
KINDS = [(kind, _word(said), re.compile(rf"(?i)(?:{libraries})\b")) for kind, said, libraries in (
    ("diode", r"diod[eo]?s?(?! (?:or|emul|drop|mode))|rectifiers?(?! control)|schottky|zener|диод|стабилитрон|二极管", "Diode|Reference Voltage|Power Protection|LED|Triac|Sensor Optical|Transistor Power Module"),
    ("TVS", r"tvs|transient[ -](?:voltage[ -])?(?:suppress|protect)\w*|esd[ -](?:suppress\w*|arrays?|clamps?|protect\w*|schutz\w*|diodes?)|surge prot\w*|(?:ch|channel|line)s? esd" + _END, "Diode|Power Protection"),
    ("LED", r"leds?(?! (?:\w+ )?(?:driver|drvr|control\w*|backlight|strip|matrix|supply|current|switch))|light[ -]emitting|leuchtdioden?|светодиод|发光二极管",
     r"LED|Driver (?:LED|Display)|Display|Sensor (?:Proximity|Optical)|Isolator|Switch|Interface Expansion|Transistor Array"),
    ("MOSFET", r"(?:[np][ -]?)?(?:mos)?fets?(?! (?:gate |half-?bridge )?(?:driver|drvr|pre-?driver|control))|[np][ -]?ch(?:an(?:nel)?)?(?! (?:mosfet )?(?:driver|control))|[np][ -]?mos|mos管|场效应管",
     r"Transistor|Driver (?:FET|Motor)|Relay SolidState|Power Management"),
    ("transistor", r"transistor(?:s|en|e)?|trans(?= (?:npn|pnp))|npn|pnp|bjts?|darlingtons?|igbts?|jfets?(?![ -]input)|транзистор|三极管|晶体管", r"Transistor|Isolator|Sensor (?:Optical|Proximity)|Driver"),
    ("gate driver", r"(?:mosfet|fet|gate|igbt|half-?bridge)[ -](?:gate[ -])?(?:drivers?|drvr)", "Driver|Amplifier Audio|Transistor Power Module|Isolator|Regulator Controller"),
    ("driver", r"(?:relay|solenoid|coil|lamp|low[ -]side|high[ -]side|line|segm\w*) (?:drivers?|drvr)|drvr (?=\d* ?segm)|led (?:backlight )?(?:drivers?|drvr)",
     _GATES + "|Driver|Transistor|Interface|Isolator|Power|Regulator|Converter|Display|Relay SolidState|MCU"),
    ("LDO", r"ldos?|low[ -]drop-?out", "Regulator Linear|Power Management"),
    ("DC-DC converter", r"(?:buck|boost|step-?(?:up|down)|dc[ -/]?(?:to[ -])?dc)(?:[ -/](?:buck|boost))?[ -](?:switching |voltage )?(?:power )?(?:conv\w*|contr\w*|reg\w*|module)|conv dc-?dc|reg (?:buck|boost)"
                        r"|(?:buck|boost)(?: sot\S*)?" + _END + "|(?<=降)压|(?<=升)压", "Regulator (?!Linear)|Converter|Driver LED|Battery Management"),
    ("regulator", r"(?<!no )(?<!monitor )(?:voltage |linear |switching )?regulators?|ic reg|reg linear|spannungsregler|r[eé]gulateur|regulador|regolatore|стабилизатор|稳压器|稳压芯片", r"Regulator|Converter|Driver LED|Battery Management|Reference"),
    ("microcontroller", r"mcus?|mi[ck]ro-?[ck]ontroll?\w+|microprocessors?|cortex(?:-\w+\+?)?|单片机|микроконтроллер", _INSIDE + "|Power Supervisor"),
    ("development board", r"raspberry pi|arduino|nucleo|dev(?:elopment)?[ -]?(?:board|kit)", "MCU|RF Module"), ("FPGA", r"fpgas?|cplds?", "FPGA|CPLD|Logic Programmable"),
    ("EEPROM", "eeproms?", _INSIDE + "|Memory (?:EE?PROM|UniqueID|NVRAM)|RF NFC|Timer RTC|Potentiometer Digital"),
    ("flash memory", r"(?<!photo)(?<!photo )flash(?! (?:led|adc|driver|light|over))|spi[ -]n(?:or|and)", _INSIDE + "|Memory Flash|Audio"),
    ("RAM", r"(?:s|ps|f|nv)ram", _INSIDE + "|Memory (?:RAM|NVRAM)|Timer RTC"), ("DRAM", r"s?dram|ddr\d\w?", "Memory (?:RAM|Controller)|CPU|FPGA|GPU|MCU (?:Module|ST STM32MP|Microchip SAMA)"),
    ("op amp", r"op(?:erational)?[ -]?amp(?:s|lifiers?)?|operationsverst\w+|ampli\w* op[eé]ra\w+|运放|运算放大器|операционный усилитель", "Amplifier"),
    ("comparator", r"[ck]omparat(?:or|eur|ore)s?|comparador|(?:dual|quad|single) comp|比较器|компаратор", "Comparator|Power Supervisor|Amplifier Current"),
    ("amplifier", r"(?<!operational )(?<!op )(?:pre-?)?amplifiers?|pre-?amps?|rf driver", "Amplifier|RF(?! Filter)|Audio|Isolator|Analog|Video|Interface Optical|Comparator|Sensor (?:Current|Temperature)"),
    ("logic gate", r"(?:n?and|x?n?or|logic|buffer|inverter|trigger|function)[ -]gates?|(?:ic|gate) (?:n?and|x?n?or)|ic logic|logic ic", _GATES + "|Logic|Interface LineDriver|Interface(?= ;)"),
    ("buffer", r"buff(?:er)?s?|line drivers?", _GATES + "|Logic|Amplifier|Analog(?= ;)|Buffer|Interface|Timer|Comparator|Isolator|Oscillator|Memory|Audio|Video"),
    ("shift register", r"shift[ -]reg(?:ister)?s?|ic sr", _GATES), ("flip-flop", r"flip-?flops?", _GATES),
    ("inverter", r"(?<!non-)(?<!non )(?:hex |schmitt )?inverters?|ic inv", _GATES),
    ("multiplexer", r"(?:de)?mux(?:es)?|(?:de)?multiplexers?|(?:analog(?:ue)?|bus|i2c|rf|usb|ic|[sd]p[sd]t) switch(?:es)?|[sd]p[sd]t \S+ switch", _GATES + "|Analog|Interface (?:Expansion|USB)|RF Switch|Video"),
    ("level shifter", r"level[ -](?:shift|translat)\w*|voltage[ -](?:level )?translat\w*|xltr|pegelwandler|电平转换", _GATES + "|Logic|Isolator|Interface"),
    ("transceiver", r"transceivers?|txrx|trx", r"Interface|RF(?! Filter)|Logic LevelTranslator|MCU (?:Nordic|Espressif|Dialog|SiliconLabs|Texas SimpleLink|ST STM32W)"),
    ("RS-485", "rs-?4(?:85|22)", "Interface (?:UART|USB)|Interface(?= ;)"), ("RS-232", "rs-?232", "Interface (?:UART|USB)"),
    ("CAN transceiver", r"can(?:[ -]?(?:bus|fd))?[ -](?:transceiver|trx)", "Interface CAN LIN"), ("CAN", r"can(?=[ -](?:bus|transceiver|controller|fd|2\.0))|fdcan", "Interface CAN LIN|MCU"),
    ("Ethernet", r"ethernet(?! (?:jack|port|conn))|100(?:base\S*)? phy", _INSIDE + "|Interface (?:Ethernet|Optical)|Transformer|Isolator"),
    ("USB hub", r"usb\b[^,;]{0,12} hubs?|hub (?:controllers?|usb)", "Interface USB"),
    ("USB bridge", r"usb[ -](?:to[ -]|[fh]s )?(?:dual )?(?:uart|serial|rs-?232|ttl)\w*|uart bridge", _INSIDE + "|Interface USB"),
    ("USB-C controller", r"usb[ -]?(?:type[ -]?c|c|pd)(?: \w+)? contr\w*", _INSIDE + "|Interface USB|Battery Management|Power"),
    ("port expander", r"expanders?|xpndr", "Interface Expansion|Driver LED|Logic LevelTranslator"),
    ("optocoupler", r"(?:opto|photo)-?(?:[ck]oupl\w+|kopplern?|isolators?)|isolators?|isoltr|光耦|оптопара", "Isolator|Relay SolidState"),
    ("ADC", "adc|analog(?:ue)?[ -]to[ -]digital", _INSIDE + "|Analog|Audio|Sensor (?:Energy|Temperature)|Amplifier Difference"),
    ("DAC", "dac|digital[ -]to[ -]analog(?:ue)?", _INSIDE + r"|Analog|Audio|Video"),
    ("voltage reference", r"(?:voltage|shunt|precision) (?:\S+ )?references?|ic vref|vref (?:series|shunt|prec\w*)", "Reference"), ("potentiometer", r"potentiometers?|digi-?pot", "Potentiometer|Device"),
    ("temperature sensor", r"temp(?:erature)?[ -](?:sensors?|probe)|thermometer|thermocouple", "Sensor (?:Temperature|Humidity|Pressure)|Analog ADC|MCU"),
    ("motion sensor", r"accel(?:erometer)?s?|gyro(?:scope)?s?|imu|magnetometers?", "Sensor (?:Motion|Magnetic)|MCU Module"),
    ("sensor", r"^sensors?|(?:environmental|pressure|humidity|gas|light|proximity|distance|magnetic|hall|air quality)[ -]sensors?" + _END + "|sensors?(?= *$)", "Sensor|MCU|Amplifier Current|Analog ADC|Driver Motor|Interface Optical"),
    ("microphone", "microphones?|mic mems|mems mic", "Sensor Audio|Audio|Amplifier Audio"),
    ("timer", r"(?:precision )?timers?(?! (?:capture|input|output|channel))|555", _INSIDE + "|Timer|Battery Management|Power Supervisor"),
    ("real-time clock", "rtc|real[ -]?time clock", _INSIDE + "|Timer RTC"), ("PLL", "pll|vco|clock multiplier|jitter attenuator", _INSIDE + "|Timer|RF|Audio|Analog|Interface"),
    ("oscillator", r"oscillators?|osc xo|tcxo|clock generators?", _INSIDE + "|Oscillator|Timer|Audio|RF"),
    ("motor driver", r"motor[ -](?:drivers?|drvr)|h-?bridge", "Driver"),
    ("battery charger", r"(?:battery|batt|li-?ion|lipo)(?: \w+)?[ -](?:charg\w*|chg|cntrl)|chargers?(?: ic)?" + _END, "Battery Management|Power Management"),
    ("relay", r"relays?(?! (?:\S+ )?(?:driver|coil|control|contact|output))|继电器|реле", "Relay|Transistor Array|Driver"),
    ("GNSS receiver", "gps|gnss", "RF(?! Filter)|MCU Module"),
    ("radio", r"lora\w*|(?:wi-?fi|bluetooth|ble|zigbee)(?: \w+)? (?:modules?|soc|mcu|chip|transceiver)|rf (?:module|amplifier|switch|transceiver)", "MCU|RF(?! Filter)"),
    ("filter", r"(?:rf|saw|emi|lc|(?:low|high|band)[ -]?pass) filters?", "Filter|RF|Power Protection|Audio|Analog"), ("transformer", "transformers?", "Transformer|Converter"),
    ("display", r"oled|lcd|displays?", "Display|Driver (?:LED|Display)|LED|MCU"), ("secure element", r"crypto \w*|secure element", "Security|MCU"),
    ("connector", r"^(?:smd |smt )?conn|(?:connectors?|headers?|receptacles?|terminal[ -]blocks?|steckverbinder|stiftleiste|buchsenleiste|connecteur|conector|connettore|разъ[её]м|连接器|排针|排母)" + _END, "Connector|Interface Optical"),
    ("solder jumper", r"solder[ -]jumpers?|jumpers?" + _END, "Jumper|Connector"), ("test point", r"^test ?points?" + _END, "Connector"), ("buzzer", r"buzzers?(?= *(?:$|[,;(\d]))", "Device"),
    ("capacitor", r"^(?:smd |smt )?cap|(?:ceramic|tantalum|electrolytic|film|polymer)[ -]cap(?:acitor)?s?|mlcc|kondensator(?:en)?|condensateur|condensador|condensatore|电容|конденсатор", "Device"),
    ("resistor", r"^(?:smd |smt )?res|(?:chip|film|current sense|shunt)[ -]resistors?|widerst[aä]nde?|résistance|resistencia|resistenza|电阻|резистор", "Device"),
    ("inductor", r"^(?:smd |smt )?fixed ind|power inductors?|induktivität|spule|induttore|电感|дроссель", "Device"),
    ("crystal", r"^(?:smd |smt )?(?:crystal|xtal)(?! osc)|quarz|晶振|кварц", "Device|Oscillator"), ("bead", r"^(?:smd |smt )?ferrite bead", "Device"),
    ("supervisor", r"supervisors?|(?:reset|voltage) (?:ic|monitor|detector|generator)s?", "Power|MCU|Battery Management|Timer|Sensor"),
    ("current monitor", r"(?:curr(?:ent)?|power|energy)(?:[ -]and[ -]power)?[ -]monitors?|current[ -]sens\w+(?: amp\w*)?", "Sensor|Amplifier (?:Current|Difference)|Power|Battery Management"),
    ("load switch", r"load[ -]switch(?:es)?|e-?fuses?|hot[ -]swap|high[ -]side (?:switch|fet)", r"Power|Interface USB|Regulator Current|Transistor"))]
_GATE_KINDS = {"shift register", "flip-flop", "inverter", "multiplexer", "level shifter"}
# what a list says a part is there for, in the libraries whose parts are used so: 'K1 relay driver' is a transistor, 'Hall sensor ESD clamp' a diode
_USES = [(re.compile(library), _word(words)) for library, words in (
    ("Diode|Power Protection", r"clamp\w*|protect\w*|\w*schutz|esd|surge|fly-?back|free-?wheel\w*|reverse|polarity|verpol\w*|block\w*|or-?ing|boot(?:strap)?|rectif\w*|snubber|transient|"
                               r"suppress\w*|steering|catch|back-?feed"),
    ("Transistor", r"switch\w*|driv\w+|pass|gate|level|shift\w*|inver\w+|(?:low|high)[ -]side|reverse|polarity|cut-?off|disconnect|pull-?(?:up|down)|discharge|\w*wandler|inrush|soft-?start|array"),
    ("Amplifier|Comparator", r"buffer|filter|follower|gain|stage|integrator|summing|adder|preamp\w*"),
    ("Sensor Current|Sensor Energy|Amplifier Current", r"current|monitor|shunt|sens\w+"), ("Battery", r"protect\w*|charg\w*|cell|battery|li-?(?:ion|po)|lithium"),
    ("74|Logic|4xxx", r"buffer|driver|inver\w+|gate"))]
# what stands behind one of these is what the part works with, not what it is ('CAN transceiver for the RS485 board')
_WORKS_WITH = re.compile(r"(?i)(?<![\w-])(?:for|(?<!usb )(?<!analog )(?<!digital )(?<!dc )to(?! ?\d)|from|of|with|and(?! gate)|or(?! gate)|at|(?:drive|feed|power)s|supplies|via|on|near|by)(?![\w-])[^,;]*"
                         r"|\bw/[^,;]*|\([^()]*\)|\[[^]]*\]")
_MAKER_DIODES = re.compile(r"(?i)^diodes(?= (?:inc|incorporated|zetex|\d?[a-z]+\d))")                       # 'Diodes 2N7002K-7': the maker
_PLAIN = str.maketrans({**dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"), **dict.fromkeys("\u200b\ufeff\u2060\u00ad"), "_": " "})


_URL = re.compile(r"(?i)https?://\S+|\bwww\.\S+")


def plain(text):
    """A text with one kind of dash, single spaces, no underscore and no link."""
    return re.sub(r"\s+", " ", _URL.sub(" ", str(text or "")).translate(_PLAIN))


def before_use(line):
    """What a line calls the part, without what the part works with: 'LDO for ESP32-S3' -> 'LDO'."""
    return _WORKS_WITH.sub(" ", plain(line))


def other_kind(line, facts):
    """The kind of part `line` names when `facts`, a part's own text (its KiCad library first), are those of another kind: 'op amp' beside a CAN
    transceiver; '' otherwise. A line that also names a kind the part is, or a use it has, is right; facts that name no kind contradict none.
    A logic library holds every kind of gate: there the part's own text says which."""
    facts, line = plain(facts), _MAKER_DIODES.sub(" ", plain(line))
    said = [kind for kind, says, _ in KINDS if says.search(before_use(line))]
    said = [k for k in said if k != "transceiver"] or said                                  # (an RS485 transceiver is no CAN transceiver)
    if not said or any(library.match(facts) and words.search(line) for library, words in _USES):
        return ""
    own = {kind for kind, says, _ in KINDS if says.search(facts)}
    known = own | {kind for kind, _, libraries in KINDS if libraries.match(facts) and not (kind in _GATE_KINDS and own & _GATE_KINDS)}
    named = {*said, *(kind for kind, says, _ in KINDS if says.search(line) and kind != "transceiver")}
    return said[0] if known and not known & named else ""


# words that cannot both be true of one part
ONE_OF = tuple(tuple((w, _word(rx)) for w, rx in group) for group in (
    [(f"{c}-channel", rf"{c}(?: ?(?:[/+&,]|and) ?\d?[NP])?[- ]?(?:ch(?:an(?:n?els?)?)?|mos(?:fets?)?|fets?)(?! (?:gate|driver))|"     # 'N/P-CH'
                      rf"mos(?:fets?)?[-_ ]{c}") for c in "NP"],                                                        # 'MOSFET-P'
    [("NPN", "NPN"), ("PNP", "PNP")],
    [("bipolar", "NPN|PNP|BJT"), ("field-effect", r"[NP]?[- ]?mos(?:fets?)?|[NP][- ]?ch(?:an(?:n?els?)?)?|j?fets?")],
    [("unidirectional", r"uni-?dir(?:ectional)?"), ("bidirectional", r"bi-?dir(?:ectional)?")],
    [(f"common {w}", rf"common[- ]?{w}s?") for w in ("anode", "cathode")],
    [(f"normally {w}", rf"normally[- ]?{w}") for w in ("open", "closed")],
    [("adjustable", r"adj(?:ustable)?|variable"), ("fixed", "fixed")],
    [("negative", r"neg(?:ative)?(?![ -](?:and|nand|or|nor|logic))"), ("positive", r"pos(?:itive)?")],
    [("step-down", r"buck|step-?down"), ("step-up", r"boost|step-?up")],
    [("NAND gate", r"nand\d*"), ("AND gate", r"and\d+|and(?= gates?)|(?<=gate )and"), ("NOR gate", r"nor\d*"), ("OR gate", r"or\d+|or(?= gates?)|(?<=gate )or"), ("XOR gate", r"x-?or\d*|exclusive[ -]or")],
    [("USB hub", r"hubs?"), ("USB bridge", r"(?:to|usb) (?:serial|uart)\w*|uart bridge")]))
# the kinds of diode, the more telling first: a 'Schottky barrier rectifier' is a Schottky, a 'Zener TVS' clamps
_DIODES = (("Schottky", _word("schottky")), ("TVS", _word(r"tvs|transils?|transient(?: voltage)? suppress\w*|esd (?:protect\w*|suppress\w*|arrays?|diodes?)")), ("Zener", _word(r"zeners?")),
           ("LED", _word(r"leds?|light[ -]emitting")), ("switching diode", _word(r"(?:switching|signal|rectifier|rectifying|recovery|standard|general purpose) (?:rectifier )?diodes?|rectifiers?")))


def diode_kind(text):
    """The one kind of diode a text names ('Schottky', 'TVS', 'Zener', 'LED', 'switching diode'), '' for none or for two that exclude each other."""
    named = [kind for kind, rx in _DIODES if rx.search(text)]
    named = [k for k in named if k != "switching diode"] or named
    return named[0] if len(named) == 1 or named == ["TVS", "Zener"] else ""


def apart(said, known, groups=ONE_OF):
    """(word, word): what a line says and what a text that knows the part says, when both cannot be true ('NPN' / 'PNP', 'Zener' / 'Schottky');
    else None. A text that names both of a pair settles nothing, a Zener diode is also what a TVS is called, and any diode a rectifier."""
    said, known = before_use(said), plain(known)
    for group in groups:
        a, b = ([w for w, rx in group if rx.search(t)] for t in (said, known))
        if len(a) == len(b) == 1 and a != b:
            return a[0], b[0]
    a, b = (diode_kind(t) if groups is ONE_OF else "" for t in (said, known))
    return (a, b) if a and b and a != b and {a, b} != {"TVS", "Zener"} and (a != "switching diode" or b != "Schottky") else None


# a column that says what the part is, by its title; any other says what it is for as often ('Subsystem: GPS', 'Populate FPGA spin', 'Role')
_WHAT_IT_IS = re.compile(r"(?<![a-z])(?:desc\w*|types?|categor\w*|class\w*|kinds?|famil(?:y|ies)|components?|parts?|devices?|details?|items?|products?|articles?|what it is|"
                         r"beschr\w*|bezeichn\w*|design\w+|descri\w+|opis|omschr\w*|beskr\w*|описание|наименование|тип|说明|描述|类型|名称|品名|规格)(?![a-z])")


def symbol_words(name, own=""):
    """What the name of a schematic symbol says the part is: 'Device:D_Zener' -> 'D Zener', 'Q_NPN_BEC' -> 'Q NPN BEC'; '' for one that holds a part's
    number (LM358; MOTO_GPS_LIS2MDL of the line's own number LIS2MDLTR): its other words are the list's, and Run.drawn_symbol compares that part's pins."""
    from .mpn_decode import _part_code
    words, own = re.split(r"[_\s]+", str(name or "").split(":")[-1]), re.sub(r"\W", "", str(own or "")).upper()
    return "" if any(_part_code(w) or len(w) > 3 and re.search(r"\d", w) and own.startswith(re.sub(r"\W", "", w).upper()) for w in words) else " ".join(words)


def what_cells(line):
    """The texts of a parts list's line that say what the part is: its Value, its description, the name of the symbol it was drawn with and the
    columns titled so (Type, Category, Detail)."""
    from .bom_triage import _ALTERNATE_HEADER, _camel_header, _fold, admin_header, line_cells
    cells = [str(line.get(k) or "") for k in ("value", "description")]
    for role, head, cell in line_cells(line):
        title = _fold(_camel_header(head))
        if role == "symbol":
            cells.append(symbol_words(cell, line.get("mpn") or line.get("value")))
        elif role == "said" and _WHAT_IT_IS.search(title) and not _ALTERNATE_HEADER.search(title) and not admin_header(head):
            cells.append(cell)
    return [c for c in cells if c.strip()]
