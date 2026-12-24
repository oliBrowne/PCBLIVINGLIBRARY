"""What kind of part a text says it is, and whether two texts can be about one part: 'op amp' beside a 555 timer, 'Zener' beside a
switching diode, 'NPN' beside a MOSFET. A line of a parts list whose words cannot be true of its part number is held (Oliver 2026-12-23:
"0 should be wrong"); a word that is only unknown holds nothing here (order_codes.unknown_words does that where nobody has looked at a part).

The table is what makers' catalogues call a part, with the KiCad libraries whose parts are called so. It was counted over KiCad's own 22,900
symbols: a library vouches for a kind when at least 3 % of its parts carry the word. Words of other languages are read in English (part_words)."""
import re

from .part_words import REMARKS, english

_word = lambda rx: re.compile(rf"(?i)(?<![a-z])(?:{rx})(?![a-z])")
_INSIDE = r"MCU|CPU|DSP|FPGA|CPLD|GPU|RF (?:Module|Bluetooth|WiFi|ZigBee)|Security"                       # a chip with a bit of everything in it
_GATES = r"74\w*|4xxx\w*|Logic(?! LevelTranslator)"
_END = r"(?= *(?:$|[,;(/]|rohs\b))"                     # the last word of a phrase: the noun ('pressure sensor', not 'sensor supply')
_NOUN = r"(?: (?:sot\S*|\d[\w.,-]*))*" + _END      # (with figures or a package behind it: 'buck 3.3V 1A')
# (the kind, how a line says it (makers' and DigiKey's words), the libraries, by the beginning of their name, whose parts are called so)
KINDS = [(kind, _word(said), re.compile(rf"(?i)(?:{libraries})\b")) for kind, said, libraries in (
    ("diode", r"(?<!ideal[ -])diodes?(?! (?:or|emul|drop|mode))|rectifiers?(?! control)|schottky|zener", "Diode|Reference Voltage|Power Protection|LED|Triac|Sensor Optical|Transistor Power Module"),
    ("bridge rectifier", r"(?:bridge[ -]rect\w*|(?:rect\w*|diode)[ -]bridges?)(?! diodes?)", "Diode Bridge"), ("varicap", "vari-?caps?|varactors?", "Device ; D Cap"),      # ('bridge rectifier diode': one of the four)
    ("TVS", r"tvs|transient[ -](?:voltage[ -])?(?:suppress|protect)\w*|esd[ -](?:suppress\w*|arrays?|clamps?|protect\w*|schutz\w*|diodes?)|transils?|surge (?:prot|suppr)\w*|(?:ch|channel|line)s? esd" + _END, "Diode|Power Protection"),
    ("LED", r"leds?(?! (?:\w+ )?(?:driver|drvr|control\w*|backlight|strip|string|matrix|supply|current|switch))|light[ -]emitting",
     r"LED|Driver (?:LED|Display)|Display|Sensor (?:Proximity|Optical)|Isolator|Switch|Interface Expansion|Transistor Array"),
    ("MOSFET", r"(?:[np][ -]?)?(?:mos)?fets?(?! (?:gate |half-?bridge )?(?:driver|drvr|pre-?driver|control))|[np][ -]?ch(?:an(?:nel)?)?(?! (?:mosfet )?(?:driver|control))|[np][ -]?mos",
     r"Transistor|Driver (?:FET|Motor)|Relay SolidState|Power Management"),
    ("transistor", r"transistors?|trans(?= (?:npn|pnp))|npn|pnp|bjts?|darlingtons?|igbts?(?! (?:gate )?(?:driver|drvr))|j-?fets?(?![ -](?:input|op))", r"Transistor|Isolator|Sensor (?:Optical|Proximity)|Driver"),
    ("triac", r"triacs?(?! (?:driver|output))|thyristors?|scrs?(?= *(?:$|[,;(\d]))", "Triac|Relay SolidState|Isolator"),
    ("fuse", r"(?<!e-)(?<!electronic )(?:poly|pptc |ptc |resettable )?fuses?" + _NOUN + r"|(?<!e-)(?<!electronic )fuses?(?=(?:,? \d[\w.]*)* (?:(?:fast|slow|quick|time)[- ](?:act|blow|delay|lag)))|pptc|ptc resettable", "Device|Power (?:Management|Protection)|Regulator Current"),
    ("gate driver", r"(?:mosfet|fet|gate|igbt|half-?bridge)[ -](?:gate[ -])?(?:drivers?|drvr)", "Driver|Amplifier Audio|Transistor Power Module|Isolator|Regulator Controller"),
    ("driver", r"(?:relay|solenoid|coil|lamp|low[ -]side|high[ -]side|line|segm\w*) (?:drivers?|drvr)|drvr (?=\d* ?segm)|led (?:backlight )?(?:drivers?|drvr)",
     _GATES + "|Driver|Transistor|Interface|Isolator|Power|Regulator|Converter|Display|Relay SolidState|MCU"),
    ("linear regulator", r"ldos?|low[ -]drop-?out|linear (?:voltage )?reg\w*|reg linear", "Regulator Linear|Power Management"),
    ("DC-DC converter", r"(?:buck|boost|cuk|sepic|step-?(?:up|down)|dc[ -/]?(?:to[ -])?dc)(?:[ -/](?:buck|boost))?[ -](?:switching |voltage )?(?:power )?(?:conv\w*|contr\w*|reg\w*|module)|conv dc-?dc|reg (?:buck|boost)|switching (?:voltage )?reg\w*"
                        r"|smps|(?:buck|boost)(?:[ -]boost)?" + _NOUN, "Regulator (?!Linear)|Converter|Driver LED|Battery Management"),
    ("charge pump", r"charge[ -]pumps?|switched[ -]cap\w*|voltage (?:inverter|doubler)s?", "Regulator (?!Linear)|Converter|Driver|Interface|Power|Amplifier|Battery|LED|Display"),
    ("regulator", r"(?<!no )(?<!monitor )(?:voltage |linear |switching )?regulators?|(?:ic|voltage|lin|[\d.]+v) reg|reg linear", r"Regulator|Converter|Driver LED|Battery Management|Reference"),
    ("microcontroller", r"mcus?|mi[ck]ro-?[ck]ontroll?\w+|microprocessors?|cortex(?:-\w+\+?)?", _INSIDE + "|Power Supervisor"),
    ("development board", r"raspberry pi|arduino|nucleo|dev(?:elopment)?[ -]?(?:board|kit)", "MCU|RF Module"), ("FPGA", r"fpgas?|cplds?", "FPGA|CPLD|Logic Programmable"),
    ("EEPROM", "eeproms?", _INSIDE + "|Memory (?:EE?PROM|UniqueID|NVRAM)|RF NFC|Timer RTC|Potentiometer Digital"),
    ("flash memory", r"(?<!photo)(?<!photo )flash(?! (?:led|adc|driver|light|over))|spi[ -]n(?:or|and)", _INSIDE + "|Memory Flash|Audio"),
    ("RAM", r"(?:s|ps|f|nv)ram", _INSIDE + "|Memory (?:RAM|NVRAM)|Timer RTC"), ("DRAM", r"s?dram|ddr\d\w?", "Memory (?:RAM|Controller)|CPU|FPGA|GPU|MCU (?:Module|ST STM32MP|Microchip SAMA)"),
    ("op amp", r"op(?:erational)?[ -]?amp(?:s|lifiers?)?", "Amplifier"),
    ("comparator", r"comparators?|(?:dual|quad|single) comp", "Comparator|Power Supervisor|Amplifier Current"),
    ("amplifier", r"(?<!operational )(?<!op )(?:pre-?)?amplifiers?|pre-?amps?|rf driver|transimpedance|tia", "Amplifier|RF(?! Filter)|Audio|Isolator|Analog|Video|Interface Optical|Comparator|Sensor (?:Current|Temperature)"),
    ("logic gate", r"(?:n?and|x?n?or|logic|buffer|inverter|trigger|function)[ -]gates?|(?:ic|gate) (?:n?and|x?n?or)|ic logic|logic ic|(?:single|dual|triple|quad) (?:\d-?inp?(?:ut)? )?(?:n?and|x?n?or)(?: gates?)?", _GATES + "|Logic|Interface LineDriver|Interface(?= ;)"),
    ("buffer", r"buff(?:er)?s?|line drivers?", _GATES + "|Logic|Amplifier|Analog(?= ;)|Buffer|Interface|Timer|Comparator|Isolator|Oscillator|Memory|Audio|Video"),
    ("shift register", r"shift[ -]reg(?:ister)?s?|ic sr", _GATES), ("flip-flop", r"flip-?flops?", _GATES),
    ("inverter", r"(?<!non-)(?<!non )(?:hex |schmitt )?inverters?|ic inv", _GATES),
    ("multiplexer", r"(?:de)?mux(?:es)?|(?:de)?multiplexers?|(?:analog(?:ue)?|bus|i2c|rf|usb|ic|[sd]p[sd]t) switch(?:es)?|[sd]p[sd]t \S+ switch", _GATES + "|Analog|Interface (?:Expansion|USB)|RF Switch|Video"),
    ("level shifter", r"level[ -](?:shift|translat)\w*|voltage[ -](?:level )?translat\w*|xltr", _GATES + "|Logic|Isolator|Interface"),
    ("transceiver", r"transceivers?|txrx|trx", r"Interface|RF(?! Filter)|Logic LevelTranslator|MCU (?:Nordic|Espressif|Dialog|SiliconLabs|Texas SimpleLink|ST STM32W)"),
    ("RS-485", "rs-?4(?:85|22)", "Interface UART|Interface(?= ;)"), ("RS-232", "rs-?232", "Interface (?:UART|USB)"),
    ("CAN transceiver", r"can(?:[ -]?(?:bus|fd))?[ -](?:transceiver|trx)", "Interface CAN LIN"), ("CAN", r"can(?=[ -](?:bus|transceiver|controller|fd|2\.0))|fdcan", "Interface CAN LIN|MCU"),
    ("Ethernet", r"ethernet(?! (?:jack|port|conn))|100(?:base\S*)? phy", _INSIDE + "|Interface (?:Ethernet|Optical)|Transformer|Isolator"),
    ("USB hub", r"usb\b[^,;]{0,12} hubs?|hub (?:controllers?|usb)", "Interface USB"),
    ("USB bridge", r"usb[ -](?:to[ -]|[fh]s )?(?:dual )?(?:uart|serial|rs-?232|ttl)\w*|uart bridge", _INSIDE + "|Interface USB"),
    ("USB-C controller", r"usb[ -]?(?:type[ -]?c|c|pd)(?: \w+)? contr\w*", _INSIDE + "|Interface USB|Battery Management|Power"),
    ("port expander", r"expanders?|xpndr", "Interface Expansion|Driver LED|Logic LevelTranslator"),
    ("optocoupler", r"(?:opto|photo)-?(?:coupl\w+|isolators?)|isolators?|isoltr", "Isolator|Relay SolidState"),
    ("ADC", "adc|analog(?:ue)?[ -]to[ -]digital", _INSIDE + "|Analog|Audio|Sensor (?:Energy|Temperature)|Amplifier Difference"),
    ("DAC", "dac|digital[ -]to[ -]analog(?:ue)?", _INSIDE + r"|Analog|Audio|Video"), ("audio codec", r"(?:audio |stereo )?codecs?", "Audio"),
    ("voltage reference", r"(?:voltage|shunt|precision) (?:\S+ )?references?|ic vref|vref (?:series|shunt|prec\w*)", "Reference"), ("potentiometer", r"potentiometers?|digi-?pot|trimmers?(?! cap)|trimpots?|rheostats?", "Potentiometer|Device"),
    ("temperature sensor", r"temp(?:erature)?[ -](?:sensors?|probe)|thermometer|thermocouple", "Sensor(?: Temperature| Humidity| Pressure|(?= ;))|Analog ADC|MCU"),
    ("motion sensor", r"accel(?:erometer)?s?|gyro(?:scope)?s?|imu|magnetometers?", "Sensor (?:Motion|Magnetic)|MCU Module"),
    ("sensor", r"^sensors?|(?:environmental|pressure|humidity|gas|light|proximity|distance|magnetic|hall|air quality)[ -]sensors?" + _END + "|sensors?(?= *$)", "Sensor|MCU|Amplifier Current|Analog ADC|Driver Motor|Interface Optical"),
    ("microphone", "microphones?(?! (?:pre-?)?amp)|mic mems|mems mic",
      "Sensor Audio|Audio|Amplifier Audio"),
    ("photodiode", r"photo-?(?:diodes?|transistors?|resistors?|cells?)(?! (?:\w+ )?(?:amp\w*|tia|receiver|front))|ldr", "Sensor (?:Optical|Proximity)|Isolator|Interface Optical|Device"),
    ("timer", r"(?:precision )?(?<!safety )timers?(?! (?:capture|input|output|channel))|555", _INSIDE + "|Timer|Battery Management|Power Supervisor"),
    ("real-time clock", "rtc|real[ -]?time clock", _INSIDE + "|Timer RTC"), ("PLL", "pll|vco|clock multiplier|jitter attenuator", _INSIDE + "|Timer|RF|Audio|Analog|Interface"),
    ("oscillator", r"oscillators?|osc xo|tcxo|clock generators?", _INSIDE + "|Oscillator|Timer|Audio|RF"),
    ("motor driver", r"motor[ -](?:drivers?|drvr)|h-?bridge", "Driver"),
    ("battery charger", r"(?:battery|batt|li-?ion|lipo)(?: \w+)?[ -](?:charg\w*|chg|cntrl)|chargers?(?: ic)?" + _END, "Battery Management|Power Management"),
    ("relay", r"relays?(?! (?:\S+ )?(?:driver|coil|control|contact|output))", "Relay|Transistor Array|Driver"),
    ("GNSS receiver", "gps|gnss", "RF(?! Filter)|MCU Module"),
    ("radio", r"lora\w*|(?:wi-?fi|bluetooth|ble|zigbee)(?: \w+)? (?:modules?|soc|mcu|chip|transceiver)|rf (?:module|amplifier|switch|transceiver)", "MCU|RF(?! Filter)"),
    ("filter", r"(?:rf|saw|emi|lc|(?:low|high|band)[ -]?pass) filters?", "Filter|RF|Power Protection|Audio|Analog"), ("transformer", "transformers?", "Transformer|Converter"),
    ("display", r"oled|lcd|displays?", "Display|Driver (?:LED|Display)|LED|MCU"), ("secure element", r"crypto \w*|secure element", "Security|MCU"),
    ("connector", r"^(?:smd |smt )?conn|(?:connectors?|headers?|receptacles?|terminal[ -]blocks?)" + _END, "Connector|Interface Optical"),
    ("solder jumper", r"solder[ -]jumpers?|jumpers?" + _END, "Jumper|Connector"), ("test point", r"^test ?points?" + _END, "Connector"), ("buzzer", r"buzzers?(?= *(?:$|[,;(\d]))", "Device"),
    ("capacitor", r"^(?:smd |smt )?cap(?:acitors?)?|(?:ceramic|tantalum|electrolytic|film|polymer|decoupling|bypass|bulk)[ -]cap(?:acitor)?s?|mlcc|capacitors?" + _NOUN, "Device"),
    ("resistor", r"^(?:smd |smt )?res(?:istors?)?|(?:chip|film|current sense|shunt)[ -]resistors?|resistors?(?: (?:arrays?|networks?|packs?))?" + _NOUN, "Device"),
    ("inductor", r"^(?:smd |smt )?(?:fixed ind|inductors?)|power inductors?|(?:inductors?|chokes?)" + _NOUN, "Device"),
    ("crystal", r"^(?:smd |smt |quartz )?(?:crystal|xtal|quartz)(?! osc)|crystals?" + _NOUN, "Device|Oscillator"), ("bead", r"ferrite beads?|^(?:smd |smt )?ferrites?", "Device"),
    ("varistor", r"varistors?|movs?(?= *(?:$|[,;(\d]))", "Device|Power Protection"), ("thermistor", r"thermistors?|ntc(?= *(?:$|[,;(\d]))", "Device|Sensor Temperature"),
    ("supervisor", r"supervisors?|(?:reset|voltage) (?:ic|monitor|detector|generator)s?", "Power|MCU|Battery Management|Timer|Sensor"),
    ("current monitor", r"(?:curr(?:ent)?|power|energy)(?:(?:[ -]and[ -]|/)(?:power|voltage))?[ -]monitors?|current[ -]sens\w+(?: amp\w*)?", "Sensor (?:Current|Energy)|Amplifier (?:Current|Difference)|Power|Battery Management"),
    ("load switch", r"load[ -]switch(?:es)?|(?:e-?|electronic )fuses?|hot[ -]swap|high[ -]side (?:switch|fet)", r"Power|Interface USB|Regulator Current|Transistor"))]
# a kind that says no more than a family: a part's library is enough to vouch for it; and the kinds beside which it says nothing of its own
_BROAD = {"diode": {"photodiode", "bridge rectifier", "varicap"}, "transistor": set(), "driver": set(), "regulator": {"linear regulator", "DC-DC converter", "charge pump"}, "amplifier": set(), "buffer": set(), "logic gate": set(),
          "sensor": {"temperature sensor", "motion sensor", "current monitor"}, "transceiver": {kind for kind, *_ in KINDS} - {"transceiver"}}
# (the kind a line says, the kind the part's text does): one part to many. Of 1,043 cells of real lists with a kind 70 stood on the library alone; these are the pairs with a kind of their own
_CLOSE = {tuple(p.split(">")) for p in (
    "load switch>TVS|load switch>gate driver|solder jumper>connector|supervisor>current monitor|supervisor>timer|timer>supervisor|DRAM>RAM|op amp>current monitor|crystal>oscillator|oscillator>PLL|PLL>oscillator|oscillator>timer|"
    "oscillator>real-time clock|DC-DC converter>charge pump|DC-DC converter>battery charger|DC-DC converter>transformer|fuse>load switch|photodiode>optocoupler|triac>optocoupler|relay>optocoupler|LED>display|"
    "display>LED|TVS>filter|filter>TVS|gate driver>motor driver|gate driver>optocoupler|battery charger>load switch|ADC>audio codec|DAC>audio codec|audio codec>DAC|audio codec>ADC|RS-485>RS-232|RS-232>RS-485|"
    "CAN>CAN transceiver|Ethernet>transformer|USB bridge>RS-232|level shifter>RS-232").split("|")}
# what no use turns into another part: a transistor may be there to switch or to shift levels, a 'gate resistor' is none
_THINGS = {"resistor", "capacitor", "inductor", "bead", "crystal", "fuse", "connector", "varistor", "thermistor", "potentiometer", "shift register", "bridge rectifier"}
# what a list says a part is there for, in the libraries whose parts are used so: 'K1 relay driver' is a transistor, 'Hall sensor ESD clamp' a diode
_USES = [(re.compile(library), _word(words)) for library, words in (
    ("Diode|Power Protection", r"clamp\w*|protect\w*|\w*schutz|esd|surge|fly-?back|free-?wheel\w*|reverse|polarity|verpol\w*|block\w*|or-?ing|boot(?:strap)?|rectif\w*|snubber|transient|"
                               r"suppress\w*|steering|catch|back-?feed"),
    ("Transistor", r"switch\w*|driv\w+|pass|gate|level|shift\w*|inver\w+|(?:low|high)[ -]side|reverse|polarity|cut-?off|disconnect|pull-?(?:up|down)|discharge|inrush|soft-?start|array|"
                   r"current[ -]sens\w*|sync\w* rectif\w*|or-?ing"),
    ("Amplifier|Comparator", r"buffer|filter|follower|gain|stage|integrator|summing|adder|preamp\w*|current[ -]sens\w*|(?:voltage|battery|supply) monitor\w*|detect\w*|level[ -]shift\w*"),
    ("Sensor Current|Sensor Energy|Amplifier Current", r"current|monitor|shunt|sens(?:e|ing)"), ("Battery", r"protect\w*|charg\w*|cell|battery|li-?(?:ion|po)|lithium"),
    ("Reference", r"feedback|error[ -]amp\w*|constant[ -]current|cut-?off|(?:over|under)-?voltage|voltage monitor\w*|clamp\w*"),
    (_GATES, r"buffer|driver|inver\w+|gate|level[ -]\w+|expand\w*"))]
# a noun behind the kind that is no kind: what the part works with ('FPGA core supply', 'LCD backpack', 'RS485 enable'). A regulator makes a supply ('LDO power supply')
_WITH_IT = re.compile(r"(?i)(?:[ -][\w-]+)?[ -](?:(?P<supply>supply|supplies|rails?|power|pwr)|enable|select|config\w*|boot|strap\w*|reset|auto-?reset|backpack|adapter|shield|flasher|blinker|dimmer|backlight|string|bypass|"
                      r"isolation|termination|node|storage|replacement|programming|control|use|usage)" + _NOUN)
# what stands behind one of these is what the part works with, not what it is ('CAN transceiver for the RS485 board')
_WORKS_WITH = re.compile(r"(?i)(?<![\w-])(?:for|(?<!usb )(?<!analog )(?<!digital )(?<!dc )to(?! ?[+-]?\d)|from|of|with|(?<!gate )and(?! gate| (?:power|voltage) monitor)|(?<!gate )or(?! gate)|at|(?:drive|feed|power|enable|disable|control|protect|reset|wake)s|supplies|via|on|near|by|"
                         r"follow(?:s|ing)|after|before|behind|turns(?= (?:on|off|the))|switches(?= (?:the|an?|(?:\w+ )?[a-z]{1,3}\d+)\b))(?![\w-])[^,;]*"
                         r"|\bw/[^,;]*|\([^()]*\)|\[[^]]*\]")
_MAKER_DIODES = re.compile(r"(?i)^diodes(?= (?:inc|incorporated|zetex|\d?[a-z]+\d))")                       # 'Diodes 2N7002K-7': the maker
_PLAIN = str.maketrans({**dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"), **dict.fromkeys("\u200b\ufeff\u2060\u00ad"), "_": " "})


_URL = re.compile(r"(?i)https?://\S+|\bwww\.\S+")


def plain(text):
    """A text in English (part_words) with one kind of dash, single spaces, no underscore and no link."""
    return re.sub(r"\s+", " ", english(_URL.sub(" ", str(text or "")).translate(_PLAIN)))


def before_use(line):
    """What a line calls the part, without what the part works with: 'LDO for ESP32-S3' -> 'LDO'."""
    return _WORKS_WITH.sub(" ", plain(line))


def other_kind(line, facts):
    """The kind of part `line` names when `facts`, a part's own text (its KiCad library first), are those of another kind: 'op amp' beside a CAN
    transceiver; '' otherwise. A line that also names a kind the part is, or a use it has, is right; facts that name no kind contradict none.
    What the text says goes before what the library holds: a 'D flip-flop' stands beside the AND gates, a 'temperature sensor' beside a current monitor."""
    facts, line = plain(facts), _MAKER_DIODES.sub(" ", plain(line))
    text, said = before_use(line), []
    for kind, says, _ in KINDS:
        behind = [_WITH_IT.match(text, m.end()) for m in says.finditer(text)]
        if any(not m or m["supply"] and kind in ("regulator", *_BROAD["regulator"]) for m in behind):
            said.append(kind)
    vague = {k for k in said if _BROAD.get(k, set()) & set(said)}                     # ('sensor' in 'temperature sensor')
    said = [k for k in said if k not in vague]
    if not said or not _THINGS & set(said) and any(library.match(facts) and words.search(line) for library, words in _USES):
        return ""
    own = {kind for kind, says, _ in KINDS if says.search(facts)}
    alone = not own - (_BROAD.keys() - {"logic gate"}) or re.match(rf"{_INSIDE}|Device", facts)
    known = own | {kind for kind, _, libraries in KINDS if libraries.match(facts) and (alone or kind in _BROAD or any((kind, k) in _CLOSE for k in own))}
    named = {*said, *(kind for kind, says, _ in KINDS if says.search(line) and kind != "transceiver" and kind not in vague)}
    return said[0] if known and not known & named else ""


# words that cannot both be true of one part
ONE_OF = tuple(tuple((w, _word(rx)) for w, rx in group) for group in (
    [(f"{c}-channel", rf"{c}(?: ?(?:[/+&,]|and) ?\d?[NP])?[- ]?(?:ch(?:an(?:n?els?)?)?|mos(?:fets?)?|fets?)(?! (?:gate|driver))|"     # 'N/P-CH'
                      rf"mos(?:fets?)?[-_ ](?:type[- ])?{c}|{c}[- ]?type(?= (?:power )?(?:mos|j?fet|transistor))") for c in "NP"],    # 'MOSFET-P', 'P-type FET'
    [("NPN", "NPN"), ("PNP", "PNP")],
    [("bipolar", "NPN|PNP|BJT|darlingtons?"), ("MOSFET", r"[NP]?[- ]?(?:hexfet|mos(?:fets?)?)(?! (?:gate |half-?bridge )?(?:driver|drvr|pre-?driver|control))"), ("JFET", r"[NP]?[- ]?j-?fets?(?![ -]?(?:input|op))"),
     ("IGBT", r"igbts?(?! (?:gate )?(?:driver|drvr))"), ("triac", r"triacs?(?! (?:driver|output))"), ("thyristor", r"thyristors?|scrs?")],
    [("bipolar", "NPN|PNP|BJT|darlingtons?"), ("field-effect", r"[NP]?[- ]?mos(?:fets?)?|[NP][- ]?ch(?:an(?:n?els?)?)?|j?fets?")],
    [("unidirectional", r"uni-?dir(?:ectional)?"), ("bidirectional", r"bi-?dir(?:ectional)?")],
    [(f"common {w}", rf"common[- ]?{w}s?") for w in ("anode", "cathode")],
    [(f"normally {w}", rf"normally[- ]?{w}") for w in ("open", "closed")],
    [("adjustable", r"adj(?:ustable)?|variable"), ("fixed", "fixed")],
    [("negative", r"neg(?:ative)?(?![ -](?:and|nand|or|nor|logic))"), ("positive", r"pos(?:itive)?")],
    [("step-down", r"buck|step-?down"), ("step-up", r"boost|step-?up")],
    [("NAND gate", r"nand\d*"), ("AND gate", r"and\d+|and(?= gates?)|(?<=gate )and"), ("NOR gate", r"nor\d*"), ("OR gate", r"or\d+|or(?= gates?)|(?<=gate )or"), ("XOR gate", r"x-?or\d*|exclusive[ -]or"),
     ("three-state buffer", r"(?:tri|3|three)[- ]?state"), ("inverter", r"(?<!non-)(?<!non )inverters?")],
    [("USB hub", r"hubs?"), ("USB bridge", r"(?:to|usb) (?:serial|uart)\w*|uart bridge")]))
_MINUS = re.compile(r"(?i)(?<![\w.)])(?<!\dv )-\d+(?:[.,]\d+)? ?v(?! ?(?:to|~|\.\.|\+|-))(?![a-z])")                   # '-3.3V LDO', not '3-5V' nor '-5V to 5V'
# the kinds of diode, the more telling first: a 'Schottky barrier rectifier' is a Schottky, a 'Zener TVS' clamps
_DIODES = (("Schottky", _word("schottky")), ("TVS", _word(r"tvs|transils?|transient(?:[ -]voltage)?[ -]suppress\w*|esd (?:protect\w*|suppress\w*|arrays?|diodes?)")), ("Zener", _word(r"zeners?")),
           ("LED", next(says for kind, says, _ in KINDS if kind == "LED")), ("switching diode", _word(r"(?:switching|signal|rectifier|rectifying|recovery|standard|general purpose) (?:rectifier )?diodes?|rectifiers?")))


def diode_kind(text):
    """The one kind of diode a text names ('Schottky', 'TVS', 'Zener', 'LED', 'switching diode'), '' for none or for two that exclude each other."""
    named = [kind for kind, rx in _DIODES if rx.search(text)]
    named = [k for k in named if k != "switching diode"] or named
    return named[0] if len(named) == 1 or named == ["TVS", "Zener"] else ""


_DARLINGTON = _word("darl(?:ingtons?)?")


def apart(said, known, groups=ONE_OF):
    """(word, word): what a line says and what a text that knows the part says, when both cannot be true ('NPN' / 'PNP', 'Zener' / 'Schottky');
    else None. A text that names both of a pair settles nothing, a Zener diode is also what a TVS is called, and any diode a rectifier."""
    said, known = before_use(said), plain(known)
    if groups is ONE_OF and _MINUS.search(said) and re.search(r"(?i)\bpositive\b", known) and not re.search(r"(?i)\bnegative\b", known):
        return "a negative voltage", "a positive one"
    for group in groups:
        a, b = ([w for w, rx in group if rx.search(t)] for t in (said, known))
        if len(a) == len(b) == 1 and a != b:
            return a[0], b[0]
    if groups is ONE_OF and _DARLINGTON.search(said) and known.startswith("Transistor BJT") and not _DARLINGTON.search(known):      # (each of KiCad's 56 says it)
        return "Darlington", "a single transistor"
    a, b = (diode_kind(t) if groups is ONE_OF else "" for t in (said, known))
    return (a, b) if a and b and a != b and {a, b} != {"TVS", "Zener"} and (a != "switching diode" or b != "Schottky") else None


def asks_more(line, facts):
    """('60 V', '30 V') when a line asks for more than the part stands by its own text: the volts of a transistor, a diode or a fuse, the amperes of
    a regulator; None else. Not a small transistor's amperes (its peak, or another maker's way to measure) and not the volts of a Zener diode or a
    TVS, which are no limit. 149 lines of 589 real lists have both figures: two ask for more, a 1N4002W called 1000 V and a 3 A TPS62160 (1 A)."""
    from .mpn_decode import _AMPS_ASKED, _VOLTS_ASKED
    said, known = (re.sub(r"(?i)(?<=\dV)[AD]C(?![a-z])/?", " ", t) for t in (before_use(line), plain(facts)))                    # ('32VAC/63VDC')
    own = {kind for kind, says, _ in KINDS if says.search(known)} or ({"fuse"} if re.match(r"(?i)fuse (?!hold|clip|block|draw)", known) else set())
    for kinds, figure, small, unit in (({"MOSFET", "transistor", "diode", "fuse"}, _VOLTS_ASKED, 1e3, "V"), ({"regulator", *_BROAD["regulator"]}, _AMPS_ASKED, 1e-3, "A")):
        if not own or not own <= kinds or diode_kind(known) in ("Zener", "TVS"):
            continue
        asked, has = ([float(n.replace(",", ".")) * (small if prefix else 1) for n, prefix in figure.findall(re.sub(r"(?<!\w)-(?=\d)", "", text))] for text in (said, known))
        if asked and has and 1.4 * max(has) < max(asked) <= 20 * max(has) and not any(abs(v - max(has)) <= 0.1 * max(has) for v in asked):
            return f"{max(asked):g} {unit}", f"{max(has):g} {unit}"
    return None


# a column that says what the part is, by its title; any other says what it is for as often ('Subsystem: GPS', 'Populate FPGA spin', 'Role')
_WHAT_IT_IS = re.compile(r"(?<![a-z])(?:desc\w*|types?|categor\w*|class\w*|kinds?|famil(?:y|ies)|components?|parts?|devices?|details?|items?|products?|articles?|topolog(?:y|ies)|what it is|"
                         r"beschr\w*|bezeichn\w*|design\w+|descri\w+|opis|omschr\w*|beskr\w*|описание|наименование|тип|说明|描述|类型|名称|品名|规格)(?![a-z])")
# .. but these sort the list, by kinds of part or by the blocks of the board ('Category: Sensors' on a pull-up; 1 real list of 11): there only what no block is called by tells
_IT_SORTS, _NO_BLOCK = re.compile(r"(?<![a-z])(?:categor\w*|class\w*)(?![a-z])"), {"resistor", "capacitor", "inductor", "bead"}
_ITS_TYPE = re.compile(r"(?i)(?<![a-z])(?:npn|pnp|[np][- ]?ch(?:an(?:nel)?)?|[np][- ]?mos(?:fets?)?|zeners?|schottky|resettable)(?![a-z])")


def symbol_words(name, own=""):
    """What the name of a schematic symbol says the part is: 'Device:D_Zener' -> 'D Zener', 'Q_NPN_BEC' -> 'Q NPN BEC'; '' for one that holds a part's
    number (LM358; MOTO_GPS_LIS2MDL of the line's own number LIS2MDLTR): its other words are the list's, and Run.drawn_as compares that part's pins."""
    from .mpn_decode import _part_code
    words, own = re.split(r"[_\s]+", str(name or "").split(":")[-1]), re.sub(r"\W", "", str(own or "")).upper()
    return "" if any(_part_code(w) or len(w) > 3 and re.search(r"\d", w) and own.startswith(re.sub(r"\W", "", w).upper()) for w in words) else " ".join(words)


# the passive, diode or transistor a schematic symbol's name shows: KiCad's R_US and C_Small, Eagle's R-EU_0603, 'Res3', a library's own 'MY_CAPACITOR'
_SHOWS = [(kind, re.compile(rf"(?i)^(?:{short})(?![a-z\d])|(?<![a-z])(?:{word})(?![a-z])")) for kind, short, word in (
    ("a potentiometer", r"pot\d?|r_trim\w*|r_var\w*", "potentiometers?|trimpot|trimmer(?!_?c)"), ("a thermistor", "ntc|r_ntc", "thermistors?"), ("a varistor", "mov", "varistors?"),
    ("a fuse", "f|ptc_fuse", "(?:poly|resettable_?)?fuses?"), ("a relay", "k", "relays?"),
    ("a resistor", r"r|res\d?", "resistors?"), ("a capacitor", r"cp?\d?|cap\d?|cpol", "capacitors?"), ("an inductor", r"l|ind\d?", "inductors?"),
    ("an LED", r"led\d?", "leds?"), ("a diode", "d", "diodes?"), ("a transistor", "q", "mosfets?|transistors?"), ("a crystal", "xtal", "crystal"),
    ("a ferrite bead", "fb", "ferrite[ _]?bead"))]


# the letters such a part's designator has, and the KiCad library its general symbol would be in
_KIND_OF = {"a resistor": ("R", "Resistor"), "a capacitor": ("C", "Capacitor"), "an inductor": ("L", ""), "an LED": ("LED", "LED"), "a diode": ("D", "Diode"), "a transistor": ("Q", "Transistor_BJT"),
            "a crystal": ("Y", "Oscillator"), "a ferrite bead": ("FB", ""), "a fuse": ("F", "Fuse"), "a potentiometer": ("R", ""), "a thermistor": ("R", ""), "a varistor": ("R", ""), "a relay": ("K", "")}


def shows(symbol):
    """The kind of part the name of a general schematic symbol shows: 'a capacitor' for C_Polarized; '' for none."""
    return next((kind for kind, rx in _SHOWS if rx.search(str(symbol or "").split(":")[-1])), "")


def generic_library(source):
    """The KiCad library a diode, LED, transistor or crystal built with a general symbol (standard:D_TVS, kicad:Device:LED) would be in, a
    resistor's, capacitor's or fuse's own word (_LETTERS knows it); '' for any other."""
    return _KIND_OF.get(shows(source), ("", ""))[1] if re.match(r"standard:|kicad:Device:", str(source or "")) else ""


_PLUS_SIDE = re.compile(r"(?i)^cp\d?(?![a-z\d])|(?<!non)(?<!un)(?<!bi)(?<!non[-_ ])(?:^c|(?<![a-z]))pol(?:ar\w*|\d)?(?![a-z])")            # KiCad's CP and C_Polarized, 'Cap Pol1', CPOL


def drawn_apart(name, built):
    """(what a schematic symbol's name shows, what the symbol built (its source) shows) when they are two kinds of part: ('a capacitor', 'a resistor')
    for C and R_US, ('a resistor', 'a part of KiCad's library Transistor_FET') for R and BSS138, ('a polarized capacitor', ...) for CP and C; None for
    one kind, a name that shows none, an LED drawn as a plain diode, a ferrite bead drawn as an inductor, a thermistor or varistor drawn as a resistor."""
    a, b, library = shows(name), shows(built), re.match(r"kicad:(?!Device:)([^:]+):", str(built or ""))
    if a and not b and library and not next(known for letters, _, known in _LETTERS if re.fullmatch(letters, _KIND_OF[a][0])).match(library[1]):
        return a, f"a part of KiCad's library {library[1]}"
    if a == b == "a capacitor" and _PLUS_SIDE.search(str(name).split(":")[-1]) and re.search(r"(?:^|:)C$", str(built)):       # (a tantalum's symbol, a ceramic's number)
        return "a polarized capacitor", "a capacitor without a + side"
    like = (a, b) == ("a diode", "an LED") and not re.search("(?i)zener|schottky|tvs", name) or b == "a ferrite bead" and a in ("an inductor", "a resistor") \
        or a == "a resistor" and b in ("a thermistor", "a varistor")
    return (a, b) if a and b and a != b and not like else None


def what_cells(line, kinds=False):
    """The texts of a parts list's line that say what the part is: its Value, its description, the name of the symbol it was drawn with and the
    columns titled so (Type, Category, Detail), one that sorts the list (_IT_SORTS) for a passive's name or the type of a diode or transistor alone.
    kinds: only the cells from which to take what kind of part it is, so not 'Category: NPN' (a base resistor's block)."""
    from .bom_triage import _ALTERNATE_HEADER, _camel_header, _fold, admin_header, line_cells
    cells = [str(line.get(k) or "") for k in ("value", "description")]
    for role, head, cell in line_cells(line):
        title = _fold(_camel_header(head))
        if role == "symbol":
            cells.append(symbol_words(cell, line.get("mpn") or line.get("value")))
        elif role == "said" and _WHAT_IT_IS.search(title) and not _ALTERNATE_HEADER.search(title) and not admin_header(head):
            if not _IT_SORTS.search(title) or any(kind in _NO_BLOCK and says.search(plain(cell)) for kind, says, _ in KINDS) or not kinds and _ITS_TYPE.search(plain(cell)):
                cells.append(cell)
    return [c for c in cells if c.strip()]


# the letters of a designator, what they stand for, and the KiCad libraries (beside the general ones) whose parts real lists put there: of 3,343
# lines on 476 lists 3 do otherwise, each a single transistor on U. Diode_TVS is no library: KiCad has the TVS and ESD diodes in Diode, and lists put them on U too
_LETTERS = [(letters, what, re.compile(rf"(?:Device|power|Connector|Mechanical|Simulation|{libraries})")) for letters, what, libraries in (
    ("R", "a resistor", "Sensor|Potentiometer|Resistor"), ("C", "a capacitor", "Battery$|Capacitor"), ("L", "an inductor", "RF|Transformer|Filter|Resistor"), ("FB", "a ferrite bead", "Filter|Resistor"),
    ("D|VD|CR|ZD|DZ|LED|TVS", "a diode", "Diode|LED|Power_(?:Protection|Management)|Reference|Triac|Sensor_(?:Optical|Proximity)|Display|Filter|Resistor"),
    ("Q|VT", "a transistor", "Transistor|Triac|Reference|Power_Management|Relay_Solid|Oscillator|Sensor_(?:Optical|Proximity)"),     # (Q: a quartz too)
    ("T|TR", "a transistor or transformer", "Transistor|Transformer|Triac|Reference|Power_Management|Relay|Sensor|Filter"),
    ("U|IC|DA|DD", "a chip", r"(?!Diode$|Transistor_(?:BJT|FET|IGBT)$|Triac|Resistor$|Capacitor$|Fuse$)"), ("Y|XTAL|OSC", "a crystal", "Oscillator|Timer"), ("F|FU", "a fuse", "Fuse|Power_|Filter|RF_Filter|Resistor"),
    ("K|RL|RLY", "a relay", "Relay"), ("SW|BTN", "a switch", "Switch|Sensor|Relay|Jumper"), ("JP|SJ|TP", "a jumper or test point", "Jumper"),
    ("J|P|CN|CON|XS|XP", "a connector", "Jumper|RF|MCU_Module|Sensor|Audio|Switch|Converter|Battery|Relay|Display|Motor|Power_Protection"))]


def other_letters(designators, libraries, several=False):
    """(designator, what its letters stand for) of the first designator on which a part of these KiCad libraries is another kind of part: ('Q1', 'a
    transistor') for an LM393; None when each may be right. several: more than one transistor in one package, a chip to some."""
    for d, letters in re.findall(r"(?<![A-Za-z\d])(([A-Za-z]+)_?\d+[A-Za-z]?)(?![A-Za-z\d])", str(designators or "")):
        what, known = next(((w, k) for rx, w, k in _LETTERS if re.fullmatch(rx, letters.upper())), ("", None))
        if known and libraries and not any(known.match(library) for library in libraries) and not (several and what == "a chip"):
            return d, what
    return None


# --------------------------------------------------------------------------------------------- a remark that says what the part is
_SAY = r"use|using|used|fit(?:ted)?|mount(?:ed)?|take|order|buy|get|need(?:s|ed)?|populated?|install(?:ed)?|assembled?|replaced?|chang(?:e|ed)|swap(?:ped)?|switch(?:ed)?|now|new|must be|should be|shall be|is|was|" \
       r"correct(?:ed)?|wrong|incorrect|mistaken?|instead|actually|really|only|part|type|version|variant|ver|model|package|pkg|case|the|a|an|it|this|by|with|to|as|in|please|pls|" \
       r"falsch\w*|verwende[nt]?|nehmen|einsetzen|ersetzen|ersetzt|durch|ist|jetzt|bestücken|typ|ausführung|variante|gehäuse|utiliser|remplacer|remplacé|par|monter|boîtier|modèle|usar|reemplazar|sustituir|por|usare|sostituire|con|" \
       r"неправильн\w*|неверн\w*|нужн\w*|错误?|需要?|应为|" \
       r"使用|改用|换成|替换为|替换|改为|用|版本|型号|封装|版"
# words of which only one of a pair can be true, and which no list writes for what a part is there for ('LED' and 'ESD' it does)
_ONLY = r"[np][- ]?ch(?:an(?:nel)?)?(?:[- ]mos(?:fet)?)?|[np][- ]?mos(?:fet)?|mosfet[- ][np]|npn|pnp|zener(?: diode)?|schottky(?: diode)?|tvs(?: diode)?|(?:dual )?common[- ](?:anode|cathode)|adj(?:ustable)?|fixed|" \
        r"(?:single|dual|triple|quad|hex|octal)(?= *(?:$|[,;.!]|version|type|part))|(?:n?and|x?n?or) gates?|nand|nor|xor|" \
        r"uni-?directional|bi-?directional|\d+(?:[.,]\d+)? ?v(?= (?:version|variante?|type|typ|model|fixed|output|ausführung)|版)|(?<=output )\d+(?:[.,]\d+)? ?v|gemeinsame (?:anode|kathode)|(?:anode|cathode) commune"
_STATES = re.compile(rf"(?i)(?<![\w-])(?:{_SAY}|output)(?![\w-])|(?<![\w-])(?P<kind>{_ONLY})(?![\w-])|\s+|[()\"'*]+|(?<!\S)[-→=>:.!]+|[-→=>:.!]+(?!\S)")
# a package's name, known to the tables or not ('SOT-666')
_CASE = re.compile(r"(?i)(?!epson)(?:\d{1,3}-?)?(?:T?SOT|SOD|SOIC|SOP|SO|H?[TQMV]?S?SOP|[A-Z]{0,2}(?:QFN|DFN|QFP|SON|BGA|LGA|CSP)|P?DIP|SIP|SOJ|PLCC|TO|DO|SC|I?D2?PAK|SM[ABC]F?|(?:mini|micro)?-?melf|HC-?49\S*)(?:-?\d+(?:[a-z]{1,2})?)*")
_ORDER = re.compile(r"(?i)(?<![\w-])(?:use|fit|(?<!surface )(?<!surface-)mount|populate|order|buy|install|take|replaced? (?:by|with)|substituted? (?:by|with)|chang(?:e|ed) to|swap(?:ped)? (?:for|to|with)|switch(?:ed)? to|"
                    r"now|should be|must be|corrected to|verwende[nt]?|ersetzen durch|ersetzt durch|utiliser|remplacer par|remplacé par|usar|reemplazar por|usare|sostituire con|改用|换成|替换为|改为|使用|用)"
                    r"[\s:→=]*(?:(?:a|an|the|only|new|part|type|ein(?:en)?|un|une)\s+)*([A-Za-z\d][\w./-]*[A-Za-z\d])")
_PERHAPS = re.compile(r"(?i)(?<![\w-])(?:if|when|unless|where|or|either|not|don'?t|do not|never|can|could|may|might|also|alternativ\w*|optional\w*|works?|wenn|falls|oder|nicht|kein\w*|kann|si|ou|pas|sinon|peut|non|puede|或|也可|可用|可以)(?![\w-])|或|也可|可用|可以")


def asks_for(text):
    """The part number a remark tells to use ('use BSS84', 'replaced by AO3400A in rev B'); '' for one that does so on a condition, as a
    second choice or not at all ('AO3400A if out of stock', 'works only with a 2N7002')."""
    from .mpn_decode import _part_code
    for clause in re.split(r"[;\n|]|[.,](?=\s|$)", plain(text)):
        m = None if _PERHAPS.search(clause) else _ORDER.search(clause)
        if m and _part_code(m[1]):
            return m[1]
    return ""


# a figure of a part: volts, a capacitance, ohms, an inductance ('must be 50V', 'use 1uF'), an LED's colour. It stands, as does a chip's size, in many a column
# ('Stock: 5.2K', 'Case Code (Metric): 0603' of an 0201), so it is a remark on the part only under a title for remarks or after a word that tells to
_FIGURE = re.compile(r"(?i)red|green|blue|white|yellow|amber|orange|[-+]?\d+(?:[.,]\d+)?(?:k?v(?:dc)?|[munpµμ]f|[unpµμm]h|[kmg]?(?:ohms?|[ωΩ])|[kr]\d*|m?a|[km]hz|(?:pin|way)s?|pos|%)|\d+v\d+")
_STANDARD = re.compile(r"(?i)(?:AEC-?Q\d|UL-?94|MIL-|IEC-?\d|JESD|RoHS)\S*")                  # (no part's number: 'Thick Film Resistors 1% AEC-Q200')


_REMARK_TITLE = re.compile(rf"(?i)(?<![a-z])(?:{REMARKS}|comments?|kommentar\w*|commentaires?|comentarios?|комментари\w+|colou?rs?|farbe|couleur|цвет|颜色)(?![a-z])")


_TOLD = re.compile(r"(?i)(?<![\w-])(?:use|(?:must|should|shall) be|need(?:s|ed)?|chang(?:e|ed)|replaced?|swap(?:ped)?|instead|fit|mount|take|order|buy|correct(?:ed)?|wrong|incorrect|now|actually|really)(?![\w-])")


def statement(text, title=""):
    """What a remark says of the part when it says nothing else: (its words, the part number it names or '') for 'P-channel', '5V version',
    'must be 50V', 'TSSOP-16', 'BAT54C'; None for any other ('A 2N7002 works only with JP4 fitted'). title: its column's."""
    from . import stdparts as SP
    from .mpn_decode import _part_code
    said, left, codes, figures, known, at = plain(text).strip(), [], [], [], False, 0
    if not said or len(said) > 60:
        return None
    for m in _STATES.finditer(said):
        left.append(said[at:m.start()])
        at, known = m.end(), known or bool(m["kind"])
    for piece in re.split(r"[\s,;/]+", re.sub(r"(?<=\d) (?=(?:k?v|[munpµ]?[fh]|[kmg]?(?:ohms?|Ω)|m?a|[km]hz|(?:pin|way)s?|pos)(?![\w-]))", "", " ".join([*left, said[at:]]), flags=re.I)):
        if _FIGURE.fullmatch(piece) or piece and SP.chip_size(piece):
            figures.append(piece)
        elif piece and (_CASE.fullmatch(piece) or any(SP.named_package(piece)) or any(SP.ic_package(piece, defaults=False))):
            known = True
        elif _STANDARD.fullmatch(piece):
            continue
        elif _part_code(piece):
            codes.append(piece)
        elif piece:
            return None
    known = known or bool(figures and (_REMARK_TITLE.search(title) or _TOLD.search(said)))
    return (said, "".join(codes)) if len(codes) < 2 and (codes or known) else None


_BUS = re.compile(r"(?i)(?<![\w-])(?:i[2²]c|spi|qspi|uart|usart|usb(?: ?[123](?:\.\d)?)?|can(?:[ -]?(?:fd|bus))?|lin|rs-?(?:232|422|485)|smbus|1-wire|\d+[- ]?(?:bit|ch|channel|pin|lead)s?|single|dual|quad|ic|chip|smd|smt|tht|"
                  r"[±+-]?\d+(?:[.,]\d+)? ?(?:[munpkMG]?(?:V|A|W|Hz|F|H|bit|b|B|Ω|ohms?)|%|°C|mm|mil))(?![\w-])")


# what a passive, a diode or an LED built with a general symbol ('Device:R') is, in the words of a text on it (other_kind), and what lists call such parts too
_GENERAL = [(re.compile(rx), facts) for rx, facts in (
    ("R(?:_US)?$", "Resistor ; solder jumper"), ("C(?:_Polarized)?$", "Capacitor"), ("L$", "Inductor"), ("FerriteBead$", "Ferrite bead ; inductor"), ("Fuse$", "Fuse"), ("Polyfuse$", "Resettable fuse ; PTC thermistor"),
    ("Varistor$", "Varistor ; ESD suppressor"), ("Thermistor_NTC$", "NTC thermistor ; temperature sensor"), ("Thermistor_PTC$", "PTC thermistor ; resettable fuse"), ("Crystal", "Crystal ; oscillator"), ("LED$", "LED"),
    ("D_Bridge", "Bridge rectifier ; diode"), ("D_Cap", "Varicap diode"), ("D(?:_.*)?$", "Diode ; TVS ESD protection"), ("Conn_0", "Connector"))]
# what else a text on such a part says that is no other part of the circuit: how it is built, mounted or packed, and what for
_FILLER = _word(r"red|green|blue|white|yellow|amber|orange|infrared|ir|uv|clear|diffused|generic|standard|general|purpose|fast|slow|blow|power|mount(?:ed|ing)?|surface|through|hole|common|mode|fixed|variable|adjustable|small|signal|ntc|"
                r"axial|radial|ultra|super|high|low|speed|noise|instrumentation|audio|quartz|passive|module|component|part|array|network|ceramic|tantalum|electrolytic|film|metal|thick|thin|precision|memory|header|receptacle|vert(?:ical)?|r/a|angle|male|female|"
                r"plug|socket|pos|way|rows?|\d+ ?nm|usb-?[abc]|type-?[abc]|holder|terminals?|screw|block|reset|[np]-?ch\w*")


_NTC_OR_PTC = ((("NTC", _word("ntc")), ("PTC", _word("ptc"))),)


def not_a(symbol, text):
    """The kind of part a text names, and nothing else, when a part built with this general symbol is another: 'varistor', 'crystal 16MHz' beside a
    resistor; '' for one that says what the passive is there for ('LDO input', 'crystal load')."""
    from .stdparts import _where_it_sits
    facts = next((facts for rx, facts in _GENERAL if rx.match(str(symbol))), "")
    said, left = plain(_where_it_sits(text) if facts.startswith(("Resistor ;", "Capacitor")) else text), plain(text)
    if "TC " in facts and (pair := apart(said, facts, _NTC_OR_PTC)):                              # ('NTC thermistor' beside a PTC fuse)
        return pair[0]
    kind = other_kind(said, facts) if facts else ""
    if facts == "LED" and diode_kind(said) in ("Zener", "Schottky"):                     # (an LED is a diode, but not one of these)
        kind = f"{diode_kind(said)} diode"
    if not kind or facts == "Connector" and kind not in ("resistor", "capacitor", "inductor", "crystal", "bead", "varistor"):    # (J3 'Thermistor': for one)
        return ""
    for _ in range(2):                                                               # ('NTC thermistor': the first word stands alone only now)
        for _, says, _ in KINDS:
            left = says.sub(" ", left)
    left = _FILLER.sub(" ", _STATES.sub(" ", _BUS.sub(" ", left)))
    return "" if any(not re.fullmatch(r"[\W\d.%]+", w) and not _CASE.fullmatch(w) and not _FIGURE.fullmatch(w) for w in re.split(r"[\s,;/()]+", left) if w) else kind


def circuit(text):
    """Whether a text names the switching converter a coil, a diode or a capacitor is in: 'boost 5V', 'buck', 'SMPS 24 V 2 A'. A chip's text says more
    ('buck converter', 'synchronous buck 3A')."""
    words = [w for w in re.split(r"[\s,;/()-]+", re.sub(r"(?i)(?<=\d) (?=m?[va](?![a-z]))", "", before_use(text))) if w]
    return any(re.fullmatch("(?i)smps|buck|boost", w) for w in words) and all(re.fullmatch("(?i)smps|buck|boost", w) or _FIGURE.fullmatch(w) for w in words)


def names_only(text):
    """The part number a description gives when all else it holds is what kind of part that is: 'GD32F103C8T6 MCU', '25LC256 SPI EEPROM'; '' for
    any other ('MP2359 freewheeling Schottky diode' beside an SS34: the chip it works with)."""
    said, words, noun = plain(text), [], False
    if re.search(r"(?i)module|board|(?<![a-z])kit(?![a-z])", said):                  # ('5GHz WiFi Module RTL8812EU': the chip in it)
        return ""
    for _, says, _ in KINDS:
        said = says.sub(" \0 ", said)
    for word in reversed(_BUS.sub(" ", said).split()):                               # ('low noise LDO TPS7A20', but not 'ESP32 power')
        noun = word == "\0" or noun and not _FILLER.sub("", word).strip("-")
        words += [] if noun else [word]
    said = statement(" ".join(reversed(words)))
    return said[1] if said else ""


def works_with(text, libraries):
    """Whether the chip a text names cannot be what the text calls the part, so what that works with: 'LED ESP32', 'capacitor AMS1117', 'flash STM32F103'
    (a processor has flash, but nobody calls it one). An 'op amp LM393' is a slip, though. libraries: the KiCad libraries of the chip named."""
    facts, kinds = [str(x).replace("_", " ") for x in libraries], {kind for kind, says, _ in KINDS if says.search(plain(text))}
    if not facts or not kinds:
        return False
    if all(re.match(_INSIDE, x) for x in facts):
        return not kinds & {"microcontroller", "FPGA", "radio", "GNSS receiver", "secure element"}
    return kinds <= {"resistor", "capacitor", "inductor", "bead", "crystal", "fuse", "connector", "varistor", "thermistor", "LED"} and all(other_kind(text, x) for x in facts)


# what texts call a kind of connector, and the KiCad libraries with such lands (a land's own name may say it too: 'JAE_SIM_Card')
_CONNECTORS = [(kind, re.compile(rf"(?:{libraries})"), _word(said)) for kind, libraries, said in (
    ("a USB connector", "Connector_USB", r"(?:micro|mini)[- ]?usb(?:[- ]?[ab])?|usb[- ]?(?:\d(?:\.\d)? )?(?:type[- ]?)?[abc]|usb (?:conn\w*|receptacle|port|jack|socket|plug)|type[- ]c"),
    ("a terminal block", "TerminalBlock|Connector_(?:Phoenix|Wire)", "terminal[- ](?:block|strip)s?|screw[- ]terminals?"),
    ("a pin header", "Connector_(?!PinSocket|USB|Coaxial|Barrel|RJ|Audio|Card|Video|Dsub)", "(?:pin|male) headers?"),
    ("a plug", "TerminalBlock|Connector(?!_PinSocket)", "male"), ("a socket", "TerminalBlock|Connector(?!_PinHeader)", "female|sockets?|receptacles?"),
    ("a coaxial connector", "Connector_(?:Coaxial|Audio)", r"sma|u\.?fl|i-?pe?x|mhf\d?|bnc|mm?cx|coax\w*(?![ _]power)|(?:rf|antenna) conn\w*"),
    ("a card socket", "Connector_(?:Card|Hirose)", r"(?:micro|mini|nano)?[- ]?(?:sd|sim|tf)[- ]?cards?|micro-?sd|card (?:socket|conn\w*|slot|holder|reader)"),
    ("a barrel jack", "Connector_BarrelJack", r"barrel(?: ?jack)?|(?:dc|power) (?:power )?jack|coax\w*[ _]power"), ("a modular jack", "Connector_RJ", r"rj[- ]?\d\d|magjack|modular jack"),
    ("a flat cable's connector", "Connector_(?:FFC|Hirose|Molex|JST|TE|Amphenol|JAE|Wuerth)", "ffc|fpc|zif"), ("a video connector", "Connector_Video", "hdmi|displayport|dvi"),
    ("an audio jack", "Connector_Audio", r"(?:audio|headphone|phone|stereo) (?:jack|conn\w*|plug|socket)|jack 3[.,]5|3[.,]5 ?mm (?:audio |stereo )?jack"),
    ("a D-sub", "Connector_Dsub", r"d-?sub\w*|d[be]-?(?:9|15|25)|hd-?15"), ("a JST connector", "Connector_JST", "jst"),
    ("a battery holder", "Battery", r"battery holders?|coin cell\w*"), ("a fuse holder", "Fuse", r"fuse ?holders?|fuse clips?"))]
# the series of a maker whose lands carry its name: JST's two letters behind the maker's name or before the pitch, Molex's and AMASS's own words
_SERIES = re.compile(r"(?i)(?<![a-z\d])(?:jst[ _-]*(?P<a>PH|XH|SH|GH|ZH|EH|VH|XA|PA|ACH|SUR|PHD|ZE|PUD|VL)(?![a-z])|(?P<b>PH|XH|SH|GH|ZH|EH|VH|XA|ZE)[ -]?(?=\d[.,]\d| ?series(?![a-z]))|"
                     r"(?P<c>pico-?blade|kk[- ]?(?:254|396)|micro-?fit|mini-?fit|spox|nano-?fit|pico-?clasp|pico-?lock|pico-?ezmate|dura-?clik|slimstack|xt-?(?:30|60|90))(?![a-z]))")
_USB_TYPE = [(kind, _word(said)) for kind, said in (("USB_C", r"(?:usb[- ]?\d?(?:\.\d)?[- ]?)?type[- ]?c|usb[- ]?c"), ("USB_Micro", "micro[- ]?usb|usb[- ]?micro"), ("USB_Mini", "mini[- ]?usb|usb[- ]?mini"),
                                                    ("USB_A", r"(?:usb[- ]?\d?(?:\.\d)?[- ]?)?type[- ]?a|usb[- ]?a"), ("USB_B", r"(?<!micro[- ])(?<!mini[- ])(?:type[- ]?b|usb[- ]?b)"))]
_PITCHES = (0.3, 0.35, 0.4, 0.5, 0.635, 0.65, 0.8, 1, 1.2, 1.25, 1.27, 1.5, 2, 2.2, 2.5, 2.54, 3, 3.3, 3.5, 3.81, 3.96, 4.2, 5, 5.08, 6.35, 7.5, 7.62, 10, 10.16)
_IN_MM = re.compile(r"(?i)(?<![\w.,x*×/])(\d{1,2}(?:[.,]\d{1,3})?) ?mm(?![\w²^]|[ -]*(?:wires?|cables?|high|height|tall|long|length|wide|width|stack\w*|jack|x\b))")


def other_connector(source, text):
    """What a text says a connector is when the land built (its source, 'kicad:Connector_JST:JST_PH_...') is another's: 'a USB connector' beside a JST
    land, 'of the XH series' beside JST_PH, 'of 5.08 mm pitch' beside P5.00mm; '' when the two agree or the text names none. Of 1,160 texts on
    connectors of real lists none that fits is taken for another."""
    library, _, land = str(source or "").removeprefix("kicad:").partition(":")
    if not re.match("Connector|TerminalBlock", library):
        return ""
    text, name, bare = english(str(text or "")), re.sub("[_-]", " ", land), lambda t: re.sub(r"[\W_]", "", t).upper()
    said = [(kind, libraries, says) for kind, libraries, says in _CONNECTORS if says.search(text)]
    said = [s for s in said if s[0] not in ("a plug", "a socket")] or said                   # ('microSD socket')
    if said and not any(libraries.match(library) or says.search(name) for _, libraries, says in said):
        return said[0][0]
    series = [next(filter(None, m.groups())) for m in _SERIES.finditer(text)]
    if series and _SERIES.search(land) and not any(bare(x) in (bare(land) if len(x) > 3 else land.split("_")) for x in series):
        return f"of the {series[0]} series"
    types = [kind for kind, says in _USB_TYPE if says.search(text)] if library == "Connector_USB" else []
    if types and not any(land.replace("USB3", "USB").startswith(kind) for kind in types):
        return f"a {types[0].replace('_', ' ')}"
    own = re.search(r"_P(\d+(?:\.\d+)?)mm", land)
    mm = [(float(x.replace(",", ".")), 0.055 if re.search("[.,]", x) else 0.1) for x in _IN_MM.findall(text)] if own else []          # ('5mm' is 5.08, too)
    usual = [x for x, _ in mm if any(abs(x - p) < 0.005 for p in _PITCHES)]
    return f"of {usual[0]:g} mm pitch" if usual and not any(abs(x - float(own[1])) < near for x, near in mm) else ""
