"""What a maker's letters after a chip's name order. Most order the same chip: on a reel, lead-free, for another temperature,
with more flash in the same case. Some order another chip, another package or another order of the pins. KiCad draws the chip
and leaves the letters out, so every such line was held "(check the variant)".

Two lists of what is allowed; letters that are on neither stay a look:
  same_part     KiCad's name holds the package already, and the code after it is on its maker's list
  package_code  the maker's package letters after the name, held against the land KiCad draws for that symbol
Both only for that maker, and unless the line contradicts what is known of the part (unknown_words: an extra caution. The part
number decides, as it does for a part KiCad has in full; words copied from another row are not always noticed).
Each row was read in the maker's ordering table. A new one needs that table, and a part that was held for lack of it."""
import re

from .providers import same_maker

# who sold these numbers besides the maker's present name (providers.same_maker knows the rest)
_ALSO = {"Diodes Incorporated": ("BCD Semiconductor", "BCD Semi", "BCD", "DiodesZetex"), "Nexperia": ("NXP", "NXP Semiconductors"),
         "Trinamic": ("Analog Devices", "Maxim Integrated", "ADI-Trinamic", "Trinamic Motion Control"),
         "KEMET": ("TOKIN", "NEC Tokin", "NEC"), "FTDI": ("Future Technology Devices", "Future Technology Devices International")}

# (maker, KiCad's name as the part number writes it, the code after it, what the code says; {} takes the figures in the brackets).
# Both must fit whole
_SAME = [(maker, re.compile(name), re.compile(code), says) for maker, name, code, says in (
    # Diodes Inc. AP2112 sheet: "TR : Tape & Reel ... G1 : Green"; the letters before the voltage are the package (K = SOT25).
    # AP02007: -7 / -13 and TA / TC are the 7" and 13" reels. AP7361C-33ER is no 33E: its pins stand the other way round
    ("Diodes Incorporated", r"A[PZ]\d{4}[A-Z]{1,2}\d?-(?:\d\.\d+|ADJ)", r"TR-?[GE]1", "tape and reel, lead-free"),
    ("Diodes Incorporated", r"[A-Z0-9][A-Z0-9.\-]{3,}", r"-(?:7|13)-F(?:-N)?", "reel, lead-free"),
    ("Diodes Incorporated", r"(?:A[PHL]|PAM|DGD)\d{4,5}[A-Z0-9.\-]*[A-Z]\d?|DM[CGNPT]H?\d[A-Z0-9]*[A-Z]|DFLS\d+L?", r"-(?:7|13)", "reel"),
    ("Diodes Incorporated", r"(?:ZX[A-Z]{2}|ZV[NP]|FMMT|FZT)[A-Z0-9.]*\d[A-Z]+\d?", r"T[AC]", "reel"),
    # Winbond: I / J / E temperature, Q or M = how quad mode starts, N / G = lead-free. The letters before are the case, and KiCad
    # draws one symbol per case (W25Q128JVS: its 208 mil SOIC)
    ("Winbond", r"W25[QX]\d+[A-Z]{2}(?:S[NSV]?|ZP|P|E)", r"[IJE][GMNQ](?:TR)?", "temperature, quad enable bit, lead-free, reel"),
    # Microchip (Atmel): U / N / F temperature and plating, R reel. Not a digit (ATmega328P-15AZ is the car part) and not H
    # (a mega's 28 lead QFN is -MMH)
    ("Microchip", r"AT(?:X?MEGA\d+[A-Z0-9]*-\d*(?:[A-Z]|CC)|TINY\d+[A-Z0-9]*-\d*[A-Z]{1,2})", r"[UNF]R?", "temperature, plating, reel"),
    ("Microchip", r"AT(?:ECC|SHA)\d+[A-Z]?-[A-Z]{5}", r"-[TSB]", "reel or tube"),
    *(("Microchip", name, rf"I|I?-{case}(?:-TR)?", "temperature, its one package, reel")
      for name, case in (("LAN8710A", "EZ[CK]"), ("LAN8720A", "CP"), ("LAN8742A", "CZ"))),
    # Espressif: F = flash in the chip, N / H = the flash of a module and its temperature. Not R, its RAM: that takes pins of the
    # chip that KiCad's symbol draws as free (IO35 to IO37 of an ESP32-S3-WROOM-1-N16R8), and not U, a plug and a shorter board
    ("Espressif", r"ESP32-(?:S2|S3|C3)", r"F[NH](\d{1,2})", "{}MB flash"),
    ("Espressif", r"ESP32(?:-(?:S2|S3|C2|C3|C6|H2))?-(?:WROOM|MINI)(?:-\d+(?:D|U|E|UE)?)?(?:-I)?", r"-[NH](\d{1,2})", "{}MB flash"),
    # NXP on TJA1051T/3/1 (community.nxp.com): "no technical difference", made in two factories; on its clocks the version sold.
    # /3 and /E are other chips with a pin of their own; a PCF8563's /5 is the same SO8, pin for pin
    ("NXP", r"(?:TJA|TJF|PCF|PCA)\d{4,5}[A-Z]{1,4}(?:/3)?", r"/1(?:J|,\d{3})?", "production site, reel"),
    ("NXP", r"PCF8563TS?", r"/5(?:,\d{3})?", "version of the chip, reel"),
    # 0 and B are the plain grade. A is the one for cars, and the NEO-M8Q-01A has other pins 14 to 16
    ("u-blox", r"(?:NEO|MAX|ZED|SAM|ZOE|LEA)-(?:M\d+|F\d)[A-Z]", r"-0(?:-\d\d)?|-\d\dB(?:-\d\d)?", "hardware and firmware version"),
    ("FTDI", r"FT\d{3,4}[A-Z]{1,3}", r"-[RTU]", "reel, tray or tube"),
    ("Trinamic", r"TMC\d{4}[A-Z]?-[A-Z]{2}", r"-T", "tape and reel"),
    ("Torex", r"XC6\d{3}[A-Z](\d)(\d)\d[A-Z]R", r"-G", "{}.{}V, halogen-free"),
    ("XLSEMI", r"XL\d{4}-(?:\d+(?:\.\d)?|ADJ)", r"(?:TR)?E1", "reel, lead-free"),
    # Toshiba TLP291 sheet: V4 = VDE test, GB ... = gain rank, TP / TL = tape, E / SE = lead-free. The surface mount families only:
    # on others LF and D4 are other leads
    ("Toshiba", r"TLP(?:18|29|23|27)\d{1,2}A?(?:-4)?", r"\((?:V4)?-?(?:GR?B?|GB|GR[LH]?|Y|YH|BLL?)?-?(?:T[PL][LR]?)?(?:,S?E)?\)?",
     "gain rank, tape, lead-free"),
    ("KEMET", r"E[EC]2-[\d.]+[ST]?N[UK][XH]?", r"-L", "tape and reel"),
    ("Panasonic", r"AQ[YWV]\d{3}[A-Z]*[SA]", r"[XZ]", "tape and reel, pin 1 on either side"),       # AQY21xEH sheet, note 2
    ("Allegro MicroSystems", r"ACS\d{3,5}[A-Z]{3,5}-\d+[A-Z]{1,2}(?:-P[FS]F)?", r"-T", "plating of the leads"),
    ("Nordic Semiconductor", r"NRF5\d+-Q[A-Z][A-Z]{2}", r"-(?:R7?|T)", "reel or tray"),
    ("Micron", r"MT4\d[A-Z]{1,2}\d+M\d+(?:A\d)?[A-Z]{1,2}", r"-\d{1,3}[A-Z]?(?: ?(?:A?[IAX]T))?(?::[A-Z])?", "speed, temperature, revision"),
    ("Silicon Labs", r"CP21\d\d[A-Z]?-[A-Z0-9]{3}-G(?:QFN\d\d|M)|SI\d{4}[A-Z]{0,2}-[A-Z]-[GI](?:[MTU]|S\d?)", r"R", "tape and reel"),
    ("Texas Instruments", r"CD74[A-Z]{2,3}\d+(?:SM|PW|M)", r"96(?:[EG]4)?", "tape and reel"),
    ("Texas Instruments", r"L[A-Z]\d+[A-Z0-9]*(?:-[\d.]+|-ADJ)?", r"/NOPB", "lead-free"),
    # onsemi: only where KiCad's name holds the case (ESD5Z = SOD-523, ST = SOT-223, NUP..L = SOT-23) or the number has one
    # (MBR0520 to MBR0540: SOD-123). BAT54T1G is no SOT-23
    ("onsemi", r"ESD5Z\d+(?:\.\d)?|NC[VP]\d{4}[A-Z]?ST|NUP\d{4}L|MBR05[234]0", r"T[1-5]G", "reel, lead-free"),
    ("Sensirion", r"SHT4[0135]", r"-[ABC]D1[BFP]-R[23]", "I2C address, membrane, reel"),
    # gain groups of the BC transistors, every maker's: the number alone is the TO-92 (C B E) or the SOT-23, W before it the
    # SOT-323. A letter after the group is another case (BC847BW, BC817-40W) or bent leads (BC547BTA)
    ("", r"BC(?:32|33)[78]|BC8[01][78]W?", r"-(?:16|25|40)", "gain group"),
    ("", r"BC[58](?:4[6-9]|5[06-9]|60)W?", r"[ABC]", "gain group"),
    ("", r".*-\d{1,2}\.\d{1,2}", r"V", "the unit of the voltage in its name"))]

# ---------------------------------------------------------------------------------------------------- the package letters
_SO, _SOW, _TSSOP = r"SOIC-\d+_3\.9x", r"SOIC-\d+W_7\.5x", r"TSSOP-\d+_4\.4x[\d.]+mm_P0\.65mm"
_DIP, _SC70 = r"DIP-(?:8|14|16|18|20)_W7\.62mm$", r"SOT-353_SC-70-5$|SOT-363_SC-70-6$"      # (24 leads and more: also 15.24 mm)
ONSEMI_CASE = {"LT1G": "SOT-23", "LT3G": "SOT-23", "WT1G": "SOT-323_SC-70"}   # case and reel in one: L before the T = SOT-23 (case 318), W = SC-70
_LANDS = {
    "Texas Instruments": {"D": _SO, "DW": _SOW, "PW": _TSSOP, "DB": r"SSOP-\d+_5\.3x", "N": _DIP, "P": _DIP, "DBV": r"SOT-23-[56]$",
                          "DBZ": r"SOT-23$", "DCK": _SC70, "DDC": r"T?SOT-23-[56]$",
                          "DCT": r"SSOP-8_2\.95x2\.8mm", "DCU": r"VSSOP-8_2\.3x2mm", "DBQ": r"[SQ]SOP-\d+_3\.9x",
                          "DGK": r"[MVT]?S?SOP-8_3x3mm", "DGS": r"[MVT]?S?SOP-10_3x3mm", "RGT": r"VQFN-16-1EP_3x3mm_P0\.5mm",
                          "RGR": r"V?QFN-20-1EP_3\.5x3\.5mm_P0\.5mm", "DPR": r"WSON-10-1EP_4x4mm_P0\.8mm", "DQA": r"USON-10_2\.5x1\.0mm_P0\.5mm",
                          "PAG": r"TQFP-64_10x10mm_P0\.5mm"},
    "Microchip": {"SN": r"SOIC-8_3\.9x", "SL": r"SOIC-1[46]_3\.9x", "SO": _SOW, "ST": _TSSOP, "MS": r"[MT]S?SOP-8_3x3mm", "SS": r"SSOP-\d+_5\.3x",
                  "P": _DIP, "OT": r"SOT-23-[56]$"},
    "Analog Devices": {"R": r"SOIC-(?:8|14)_3\.9x", "RW": _SOW, "RU": _TSSOP, "RM": r"[MT]S?SOP-(?:8|10)_3x3mm"},
    # Maxim: the letter for the case, then the one for the number of its pins
    "Maxim Integrated": {"SA": r"SOIC-8_3\.9x", "SD": r"SOIC-14_3\.9x", "SE": r"SOIC-16_3\.9x", "UA": r"[MT]S?SOP-8_3x3mm", "UB": r"[MT]S?SOP-10_3x3mm",
                         "UD": r"TSSOP-14_4\.4x", "UE": r"TSSOP-16_4\.4x", "UP": r"TSSOP-20_4\.4x", "UR": r"SOT-23$", "UK": r"SOT-23-5$", "UT": r"SOT-23-6$"},
    "onsemi": {code: f"{land}$" for code, land in ONSEMI_CASE.items()},
    # gates (74LVC1G07SE-7, 74LVC1G17GW,125): KiCad draws one symbol for all makers, the pins are the same
    "Diodes Incorporated": {"SE": _SC70, "W5": r"SOT-23-5$"},
    "Nexperia": {"D": _SO, "PW": _TSSOP, "GW": _SC70, "GV": r"SOT-23-5$", "DC": r"VSSOP-8_2\.3x2mm"},
    "Nordic Semiconductor": {"QI": r"Nordic_AQFN-73", "QF": r"QFN-48", "QC": r"QFN-32"}}
# what may stand round the package letters. TI: I the temperature, Q and Q1 the car grade, R / T the reel; an X, B, S, T or L there is
# another chip (LMR51430X switches at another frequency, TLV9001S has a shutdown pin). Microchip: T the reel, B / C a grade
_ROUND = {"Texas Instruments": r"[IQ]?({})[RT]?(?:[GE][34])?(?:-?Q1)?", "Microchip": r"T?-?[BC]?[IEH]/({})",
          "Analog Devices": r"[ABCY]?({})Z", "Maxim Integrated": r"[CEAGM]({})\+?T?", "onsemi": r"({})", "Diodes Incorporated": r"({})-7",
          "Nexperia": r"({})(?:-Q100)?[JH]?", "Nordic Semiconductor": r"-?({})[A-Z][A-Z0-9](?:-R7?|-T)?"}
# TI's D and its DIPs come with no small reel: LM317MDT is a TO-252, LM358PT ST's TSSOP-8
_NO_T = r"[IQ]?({})R?(?:[GE][34])?(?:-?Q1)?"
# (type numbers, the grade letters TI writes before the package), each with one pin table for all in TI's sheet. TL072C, TL072AC, TL494C:
# for 0 to 70 degrees. LM358A, LM358B, NE5532A: a lower offset. INA226A: the only one there is. No others: SN74CBT3253C is another chip
# than the SN74CBT3253, and the LMV321A has other pins in its SOT-23-5 than the LMV321
_GRADES = ((re.compile(r"TL0[5-8]\d|TL[45]94"), re.compile(r"[AB]?C(?=[DNP])")),
           (re.compile(r"LM(?:[123]58|2904|[123]93|2903|[123]39|2901)|[NS][EA]5532"), re.compile(r"(?:BA?|A)(?=[IQ]?[DNP])")),
           (re.compile(r"INA\d+|OPA\d+|PGA\d+|REF\d+|TLC27\d|LMV3(?:24|58)"), re.compile(r"A(?=I)")))
_OWN_FORM = (("onsemi", r"[LW]T1G|LT3G"), ("Diodes Incorporated", r"(?:SE|W5)-7"), ("Nexperia", r"(?:G[WV]|D[CP])(?:-Q100)?[JH]?|(?:D|PW)-Q100[JH]"))


def split(number, how):
    """(the part number as far as KiCad's name goes, the code after it), in capitals, by what KiCadLibrary.find_symbol says of the match:
    ("TJA1051T/3", "/1J"); its reel code (,118) left off. ("", "") for a match of another kind."""
    s, how = str(number or "").strip().upper(), str(how or "").upper()
    reel = re.search(r" \+ PACKING CODE '([^']*)'", how)
    s = s[:len(s) - len(reel[1])] if reel and s.endswith(reel[1]) else s
    code = re.search(r" \+ (?:ORDERING|CASE AND REEL) SUFFIX '([^']+)' \(CHECK THE (?:VARIANT|CASE)\)", how)
    if not code or not s.endswith(code[1]):
        return "", ""
    head = re.sub(r"[\W_]+$", "", s[:len(s) - len(code[1])])
    return head, s[len(head):]


def same_part(name, code):
    """(maker, what the code says) when `code` after `name` orders the very part KiCad's `name` is; else None."""
    for maker, names, codes, says in _SAME:
        n, c = names.fullmatch(name), codes.fullmatch(code)
        if n and c:
            return maker, says.format(*n.groups(), *c.groups())
    return None


def made_by(maker, named):
    """Is `named`, the maker a list or a part search gives, the one whose code this is? ('' = nobody's code in particular.)"""
    return not maker or any(same_maker(named, m) for m in (maker, *_ALSO.get(maker, ())))


def letters_of(number, code):
    """The maker whose letters these are, whoever drew the symbol: onsemi's LT1G, Diodes' SE-7 and Nexperia's GW have a form of their
    own, SN74 and CD74 are TI's numbers, and a 74HC595D or PW with nothing before the 74 is Nexperia's; '' when neither says it."""
    own = next((maker for maker, form in _OWN_FORM if re.fullmatch(form, code)), "")
    return own or ("Texas Instruments" if re.match(r"SN\d|CD74", number) else "Nexperia" if re.match(r"74\D", number) and code in ("D", "PW") else "")


def every_makers(name):
    """Is `name` one part whoever makes it: a registered type (1N4148W, 2N7002), or a TVS whose letters name its case and its number the
    voltage (SMAJ5.0A: the SMA, SMBJ the SMB, SMCJ the SMC)?"""
    return bool(re.fullmatch(r"[1-4]N\d{3,4}[A-Z]{0,2}|SM[ABC]J\d{1,3}(?:\.\d)?C?A", name))


def anybodys(code):
    """Are these package letters with nothing of TI's round them (its R for the reel, its I or Q)? NE5532D is onsemi's too, 16 pins wide,
    and LM358P ST's TSSOP-8."""
    return bool(re.fullmatch(r"[A-C]*(?:DW|DB|PW|D|N|P)", code))


def package_code(maker, name, code, land):
    """The package letters in `code`, the end of a part number after `name`, when they name the KiCad land `land` (its own name, no
    library) and nothing else stands beside them but a grade, a reel or lead-free; else ''. TI's also when they stand in the land's own
    name: RQM in Texas_RQM0029A_VQFN-29."""
    code = next((code[m.end():] for type_, grade in _GRADES if type_.fullmatch(name) for m in [grade.match(code)] if m), code)
    for who, codes in _LANDS.items():
        if maker and land and same_maker(maker, who):
            own = re.match(r"Texas_([A-Z]{3})(?:\d{4}[A-Z]|-\d)", land) if who == "Texas Instruments" else None
            for letters, shape in [*codes.items(), *([(own[1], "Texas_")] if own else [])]:
                form = _NO_T if who == "Texas Instruments" and letters in ("D", "N", "P") else _ROUND[who]
                if re.fullmatch(form.format(letters), code) and re.match(shape, land):
                    return letters
    return ""


def land_of(maker, name, code, lands, leads):
    """The one of KiCad's `lands` with that many leads that the package letters in `code` name (LM358 + DR: its SOIC-8); '' for none, or
    for more than one."""
    def count(land):                                                  # SOIC-8_3.9x.. 8, SOT-353_SC-70-5 5, SOT-23 3
        n = re.search(r"(?:SC-70|SOT-23)-(\d)$", land) or re.match(r"[A-Z]+-(\d+)", land)
        return 3 if re.match(r"SOT-(?:23$|323)", land) else int(n[1]) if n else 0
    fit = [n for n in lands if count(n) == leads and package_code(maker, name, code, n)]
    return fit[0] if len(fit) == 1 else ""


# ------------------------------------------------------------------------------------------- what the line says beside the number
_N = r"(?<![A-Za-z\d_.])(?<!\d,)(\d+(?:[.,]\d+)?)"                                               # (a Chinese word may stand right before it)
_VOLTS = re.compile(rf"(?i){_N}[ -]?V(?:(\d)(?!\d)|olts?|dc|ac|in|out|dd|cc|io|dss?|gs|ceo?|r?wm|r|max|min)?(?![a-z\d_]|/[µμu]s)")     # 3.3V, 3V3
_AMPS = re.compile(rf"(?i){_N}[ -]?(m?)A(?:mps?|mperes?|dc|max)?(?![a-z\d_])")
_BITS = re.compile(_N + r"[ -]?([kKMG])i?[ -]?((?i:bits?|bytes?)|[bB])?(?: ?[x×*] ?(\d{1,2})(?i: ?bits?)?)?(?![A-Za-z\d_+]| ?/ ?(?i:reel|r)\b)")   # 128Mb, 16M x 8
_WORD_BITS = re.compile(r"(?i)(?<![\w.,])(\d{1,2})[ -]?bits?(?![a-z])")
_COUNT = re.compile(r"(?i)(?<![\w.,/-])(\d{1,2})[ -]?(?:ch(?:an(?:nels?)?)?s?|circuits?|elements?|gates?|amplifiers?|op-?amps?|outputs?|"
                    r"[np]-?(?:ch(?:annels?)?|mos(?:fets?)?))(?![a-z])|\b(?:ch(?:annels?)?|circuits?|elements?|outputs?) ?[:=] ?(\d{1,2})(?![\d.])"
                    r"|(?<![\w.])([248])[x×] ?(?=[a-z])")
_NUMERALS = {"single": 1, "dual": 2, "double": 2, "twin": 2, "triple": 3, "quad": 4, "quadruple": 4, "hex": 6, "octal": 8}
_NUMERAL = re.compile(rf"(?i)(?<!spi[/ ])\b({'|'.join(_NUMERALS)})\b(?![ -]?(?:suppl|core|ended|cell|chip|source|wire|phase|pole|rail|edge|mode|band|row|flat|"
                      r"in-?line|spi|i/?o|slope|role|side|footprint|layout|land\b))")     # (a single supply, a dual core: not how many there are)
# parts whose voltage is what they are (a 3.3 V regulator, a 60 V transistor): a line's voltage must be one of theirs. Of any other it is
# a supply, and only must not lie outside the known ones. A diode and a transistor have two (a 1N4148W 75 V and 100 V, a BC847 45 V and 50 V)
_ITS_VOLTS = re.compile(r"Regulator|Reference|Converter|Diode|Transistor|Power Protection|Relay")
_TWO_VOLTS = re.compile(r"(?:Diode|Transistor BJT)(?!.*(?i:zener|tvs|\besd\b))")
_ITS_COUNT = re.compile(r"(?:Transistor (?!Array)|Diode|Amplifier|Comparator|74|Logic)(?!.*\b(?:diodes|pair|series)\b)")     # one, where no number is known
# words that say which of several parts it is: (the word, as a line says it, as the facts may ('' = the same), the KiCad libraries it is
# asked of ('' = all)). Each must be known of the part
_rows = lambda *rows: [(word, re.compile(rf"(?i)(?<![a-z])(?:{said})(?![a-z])"), re.compile(rf"(?i)(?<![a-z])(?:{known or said})(?![a-z])"), re.compile(of))
                       for word, said, known, of in rows]
_TELLING = _rows(
    ("NPN", r"\d?npn", "npn", "Transistor (?!Array)"), ("PNP", r"\d?pnp", "pnp", "Transistor (?!Array)"),
    ("N-channel", r"n[ -]?(?:ch(?:an(?:nel)?)?|mos(?:fet)?|fet)", "", "Transistor"), ("P-channel", r"p[ -]?(?:ch(?:an(?:nel)?)?|mos(?:fet)?|fet)", "", "Transistor"),
    ("adjustable", "adj(?:ustable)?|variable", "", ""), ("negative", r"neg(?:ative)?(?![ -](?:edge|and|nand|or|nor|logic))", "", ""),
    ("common anode", r"common[ -]anode", "", ""), ("common cathode", r"common[ -]cathode", "", ""), ("bidirectional", r"bi-?dir(?:ectional)?", "", "Diode|74|Logic"),
    ("array", "arrays?", "arrays?|diodes|pair", "Transistor|Diode"), ("bridge", r"bridge(?= rect|$)|rectifier bridge|diode bridge", "", ""), ("open drain", r"open[ -](?:drain|collector)", "", "74|Logic|Comparator"),
    ("Schmitt", "schmitt", "", ""), ("inverting", r"(?<!non)(?<!non[ -])invert(?:er|ing)", r"(?<!non)(?<!non[ -])invert(?:er|ing)|configurable", "74|Logic"), ("Zener", "zener", "", ""), ("Schottky", "schottky", "", ""),
    ("Darlington", "darlington", "", ""), ("TVS", "tvs", "tvs|esd|protect(?:ion|or)", ""), ("JFET", "jfet", "", ""), ("IGBT", "igbt", "", ""),
    ("flash", "flash", "", "Memory"), ("EEPROM", "eeprom", "", "Memory"), ("RAM", "(?:s|d|f|sd|ps|nv)?ram", "", "Memory"),
    ("NAND gate", "nand", "", "74|Logic"), ("NOR gate", "nor", "", "74|Logic"), ("XOR gate", r"x-?or|exclusive[ -]or", "", "74|Logic"),
    ("OR gate", r"or(?= gate)|(?<=gate )or", "or", "74|Logic"), ("AND gate", r"and(?= gate)|(?<=gate )and", "and", "74|Logic"))
# another kind of part altogether
_KINDS = _rows(
    ("comparator", "comparators?", "", ""), ("op amp", r"op(?:erational)?[ -]?amp(?:s|lifiers?)?", r"op[ -]?amps?|operational|amplifiers?", ""),
    ("regulator", r"ldo|(?<!no )(?<!monitor )regulators?|(?:buck|boost|step-?(?:up|down)|dc-?(?:to-)?dc) converters?",
     r"regulators?|converters?|ldo|dc-?dc|reference|power (?:management|supply)|battery|chargers?", ""),
    ("microcontroller", "mcu|microcontrollers?", r"mcu|microcontrollers?|soc|rf module|bluetooth", ""), ("optocoupler", "(?:opto|photo)-?couplers?", r"opto\w*|isolators?", ""),
    ("MOSFET", "mosfets?", r"\w*fets?|driver|regulator|power|converter|switch\w*", ""),
    *((word, rf"(?:^(?:smd |smt |ic )?)(?:{form})", rf"{form}|{word}", "") for word, form in (
        ("capacitor", "cap"), ("resistor", "res"), ("inductor", "fixed ind"), ("LED", "led"), ("connector", "conn"), ("crystal", "crystal"), ("bead", "ferrite bead"))),
    ("RS-485", "rs-?4(?:85|22)", "", "Interface"), ("RS-232", "rs-?232", "", "Interface"), ("CAN", "can(?= (?:bus|transceiver|fd))", "can|canbus", "Interface"))
# ... and the kinds of chips that only a contradiction is held for (other_kind): KiCad's text does not name every one of them
_CHIP = r"(?!Transistor|Diode|Power Protection|Isolator|Relay|LED|Switch|Connector|Device)"
_CHIPS = _rows(*((word, said, known, _CHIP) for word, said, known in (
    ("transceiver", "transceivers?", "transceivers?|interface|rf|radio|lora|wi-?fi|bluetooth|soc"), ("EEPROM", "eeproms?", "eeproms?|mcu|microcontrollers?"),
    ("flash memory", r"flash mem\w*|(?:spi|qspi|nor|nand|serial)[ -]flash", "flash|mcu|microcontrollers?"), ("shift register", r"shift[ -]reg(?:ister)?s?", ""),
    ("flip-flop", r"flip-?flops?", r"flip-?flops?|latch(?:es)?|registers?"), ("inverter", r"(?<!non-)(?<!non )(?:hex |schmitt )?inverters?", r"inver\w+|not|configurable|n?and|n?or"),
    ("multiplexer", r"(?:de)?mux(?:es)?|(?:de)?multiplexers?|analog switch(?:es)?", r"(?:de)?mux|(?:de)?multiplexers?|switch(?:es)?|decoders?"),
    ("level shifter", r"level[ -](?:shift|translat)\w*|voltage[ -](?:level )?translat\w*", r"level\w*|translat\w*|transceivers?|shifters?|buffers?"),
    ("ADC", "adc|analog[ -]to[ -]digital", "adc|a/d|analog|mcu|microcontrollers?|codec"), ("DAC", "dac|digital[ -]to[ -]analog", "dac|d/a|analog|mcu|microcontrollers?|codec"),
    ("real-time clock", "rtc|real[ -]time clock", "rtc|real[ -]time|clock|mcu|microcontrollers?"),
    ("temperature sensor", r"temp(?:erature)?[ -]sensors?|thermometer", r"temp\w*|thermo\w*|humidity|pressure"),
    ("motor driver", r"motor[ -]drivers?|h-?bridge", r"motor|(?:h|half)[ -]?bridge|stepper|drivers?"),
    ("battery charger", r"(?:battery |li-?ion |lipo )charg\w*", r"charg\w*|battery|power management"),
    ("diode", r"diodes?(?! (?:or|emul|drop|mode))", r"diodes?|schottky|zener|rectifiers?|tvs|esd|protect\w*|or-?ing|power|regulators?|converters?|charg\w*"),
    ("transistor", r"transistors?|npn|pnp|(?:mos)?fets?", r"transistors?|npn|pnp|\w*fets?|drivers?|darlington|array|switch\w*|amplifiers?"))))
# what stands on a line and says nothing of which part it is: a link, a package that ends in A, "100@10mA,1V" (measured at), "3.8V to 32V
# input", and the title of a column that holds another voltage or current than the part's own
_LITTLE = re.compile(r"(?i)https?://\S+|\bwww\.\S+|\bSC-?\d+A?\b|\S*\s?@\s?\(?[\d.]+ ?[a-zµμ%Ω℃°]+\)?(?:, ?[\d.]+ ?[a-zµμ]+)*"
                     r"|(?:[\d.]+ ?V? ?(?:-|~|to) ?)?[\d.]+ ?V ?in(?:put)?\b")
_OTHER_VALUE = re.compile(r"(?i)^[^:]*\b(?:supply|input|max|min|gate|vgs|drive|threshold|forward|isolation|ripple|test|stock|price)\b[^:]*: ")
_PLAIN = str.maketrans({**dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"), **dict.fromkeys("\u200b\ufeff\u2060")})


def _figures(text):
    """What a text says in figures: {(kind, number): as written}; kinds V, A, bit (a memory's, None: bits or bytes), word (8-bit), n (how many)."""
    num, out = lambda t: float(t.replace(",", ".")), {}
    text = re.sub(r"(?i)(?<![\w.])(\d+(?:\.\d+)?) ?(?:-|~|to|\.\.+|…) ?(?=\d+(?:\.\d+)? ?V)", r"\1V to ", text)      # 2.7-3.6V
    for m in _VOLTS.finditer(text):
        out["V", num(m[1]) + (int(m[2]) / 10 if m[2] else 0)] = m[0]
    for m in _AMPS.finditer(text):
        out["A", num(m[1]) / (1000 if m[2] else 1)] = m[0]
    for m in _BITS.finditer(text):
        size = num(m[1]) * {"k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}[m[2]]
        whole = int(m[4]) if m[4] else 8 if m[3] and (m[3] == "B" or m[3].lower().startswith("byte")) else 1
        out["bit" if m[3] or m[4] else None, size * whole] = m[0]
        if m[3] and m[4]:                                              # (4Gb x16: 4 Gbit in words of 16, or 16 times 4 Gbit)
            out["bit", size] = m[0]
    out.update({("word", float(m[1])): m[0] for m in _WORD_BITS.finditer(text)})
    out.update({("n", float(m[1] or m[2] or m[3])): m[0] for m in _COUNT.finditer(text)})
    out.update({("n", float(_NUMERALS[m[1].lower()])): m[0] for m in _NUMERAL.finditer(text)})
    return out


def _with_unit(cell):
    """'Vout [V]: 1.8' -> 'Vout [V]: 1.8V', a figure whose unit stands in its column's title; any other cell as it is."""
    m = re.fullmatch(r"([^:]*): *(\d+(?:[.,]\d+)?)", cell)
    unit = m and re.search(r"[\[(] ?([kMG]?(?:bit|byte)|m?A|V) ?[\])]", m[1])
    return cell if not m else f"{m[1]}: {m[2]}" + (unit[1] if unit else "V" if "voltage" in m[1].lower() else "A" if "current" in m[1].lower() else "")


def unknown_words(line, facts):
    """The first thing `line`, a parts list's words on a part, says of it that `facts`, all that is known of the part (KiCad's library
    first), do not: a voltage, a current, a memory's size, how many are in it, one of the words above ('5 Volt' beside AP2112K-3.3TRG1,
    'dual' beside 2N7002-7-F); '' when there is none. One figure of a kind that fits is enough: a line may give the supply beside the
    output, and what says little about which part it is does not count (its use, its package, a leakage)."""
    facts = re.sub(r"\bNOT\b", "inverting", re.sub(r"\s+", " ", str(facts or "").translate(_PLAIN)))
    line = _LITTLE.sub(" ", _with_unit(re.sub(r"\s+", " ", str(line or "").translate(_PLAIN))))
    known, said = _figures(facts), _figures(line)
    own, adjustable = _ITS_VOLTS.match(facts), re.search(r"(?i)\badj", facts)
    volts = [k for what, k in known if what == "V"] + [float(f"{a}.{b}") for a, b in re.findall(r"(?<=[A-OQ-Z-])(\d+)[.V](\d+)(?![\d.x]|mm)", facts)]     # (AP2112K-3.3, BZT52C5V1)
    amps, sizes = [k for what, k in known if what == "A"], [(what, k) for what, k in known if what in ("bit", None)]
    many = {n for what, n in known if what in ("n", "word")}
    near = lambda a, b, by=0.01: abs(a - b) <= by * max(a, b)
    two, here = _TWO_VOLTS.match(facts), [n for what, n in said if what == "V"]
    fits = {"V": lambda n: adjustable or not volts or any(near(n, k) or two and k / 1.6 < n < k * 1.6 for k in volts) or
            not own and min(volts) <= max(here) and max(volts) >= min(here),
            "A": lambda n: not amps or n <= 1.01 * max(amps) or bool(re.match("Diode|Transistor", facts)),         # (less than it can do is no contradiction)
            "bit": lambda n: not sizes or any(near(n, k, 0.05) or what is None and near(n, k * 8, 0.05) for what, k in sizes),      # (1 Mbit, 1024 Kbit)
            None: lambda n: not sizes or any(near(n, k, 0.05) or near(n * 8, k, 0.05) for _, k in sizes)}      # ('16M' is 16 Mbit or 16 Mbyte)
    for kinds in (("V",), ("A",), ("bit", None)):
        figures = [(kind, n) for kind, n in said if kind in kinds]
        if figures and not any(fits[kind](n) for kind, n in figures) and not ("bit" not in kinds and _OTHER_VALUE.match(line)):
            return said[figures[0]].strip()
    one, words = _ITS_COUNT.match(facts), any(what == "word" for what, _ in known)
    for kind, n in said:
        if n not in many and (kind == "word" and words or kind == "n" and (n != 1 and (one or many) or one and many)):
            return said[kind, n].strip()
    return next((word for word, form, knows, of in _TELLING + _KINDS if of.match(facts) and form.search(line) and not knows.search(facts)), "")


# what stands behind one of these is what the part works with, not what it is ('CAN transceiver for the RS485 board')
_WORKS_WITH = re.compile(r"(?i)\b(?:for|to|from|of|with|and|or|drives?|feeds?|supplies|powers?|via|on|near|by)\b.*|w/.*|[(\[].*")


def other_kind(line, facts):
    """The word with which `line` calls a part another kind than `facts` do ('op amp' beside a CAN transceiver), or '': what is asked of a number
    that is KiCad's own name, where a word nobody knows of the part is no reason to look (unknown_words), only one that cannot be true. A line
    that names a kind the part is, is right, and facts that name no kind contradict none. Of a transistor and a diode it is how many are in it:
    'dual' beside a BSS138."""
    facts, line = (re.sub(r"\s+", " ", str(t or "").translate(_PLAIN)) for t in (facts, line))
    line = _WORKS_WITH.sub(" ", line)
    if not re.match(_CHIP, facts):
        said, known = ({n: word for (what, n), word in _figures(t).items() if what == "n"} for t in (line, facts))
        many = set(known) or ({1} if _ITS_COUNT.match(facts) else set())
        return next(iter(said.values())).strip() if said and many and not many & set(said) else ""
    kinds = [(word, form, knows.search(facts)) for word, form, knows, of in _KINDS + _CHIPS if of.match(facts)]
    said = [(word, known) for word, form, known in kinds if form.search(line)]
    said = [x for x in said if x[0] != "transceiver"] or said              # (an RS485 transceiver is no CAN transceiver)
    return said[0][0] if said and not any(known for _, known in said) and any(known for _, _, known in kinds) else ""
