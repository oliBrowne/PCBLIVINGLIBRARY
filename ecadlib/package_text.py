"""Does a part's own datasheet say, in its text, that the part comes in the package its land was built for?

librarian.package_unconfirmed holds a part whose package only the BOM names (Oliver 12-06: the BOM may be wrong about its
own part). The maker's datasheet is a source of its own: "NCP662SQ15T1G ... SC-82AB" in the ordering table says what the
BOM says without having read it. confirms() reads that, in code, with no model.

One rule: what is not plainly said is open, and open stays held.

  land      what a text must say for a land (want): a package's own name ('SC-82AB', 'SOT23-5'), or an outline family with
            its lead count, body and exposed pad. Of a KiCad land the pitch and the pad's size count too.
  mention   what one line says beside one package name (_read_line): lead count, body, the maker's code, a pad, and whether a
            word stands there that no list here knows ('SMA, flat leads', 'SOIC-8 EIAJ').
  judge     'yes' only when the mention says every one of these. What it leaves out is taken from another mention of the same
            family word and the same maker's code ('SOP (NS) | 16' and 'NS (SOP, 16) 10.2 mm x 7.8 mm'), or need not be
            said because KiCad has a single land of that family and lead count. Nothing is taken from elsewhere when the line
            holds a width word or a number of its own that was not read ('SOIC (D) wide', 'SOIC (D) - 14').
  cells     text that comes out one cell to a line: which cell is this row's is not certain, so one unexplained word in any cell around
            the number does the same (_strange_cell), before it or behind it, under a heading or none.
  strange   a row of this part's own with one word that nothing explains (_strange, _ROW_SAYS: its number, marking, quantity, packing,
            status, temperature) takes nothing from elsewhere: no size or lead count, no sibling's row, no document's one package.
            The word may be its package's name ('MMBT2907AMC-7 ZF VML0806 3000'); lists of such names are never complete.
  row       a line that prints this part number and a package. Every such line must name the land's package and no other, and
            one must say it plainly. The part's own lines count alone: a line of the number without its packing code, or of a
            sibling with another one, is read only when the sheet prints this very number nowhere (PN2222ATA is not PN2222ABU:
            one is taped, on formed leads). A line that prints another part's number, or speaks of replacements, confirms nothing;
            nor does a sentence ('ABC123 drives a MOSFET in a SOT-23-6 package'): every word of a row is a row's (_ROW_WORDS).
  document  no line does, but the sheet is this part's (its number is in the title, or on an ordering page) and names one
            package only, plainly, the land's. A package-like word no table knows is another package, and so is a package told in
            other words ('6-ball chip scale package', 'bare die': _hidden). It must be named as this part's: by a label or a
            feature ('Case: SOD-123', 'Tiny 6-Pin SOT-23 Package') or a sentence that says the part comes in it (_about_this).
            Any other sentence may be about another component ('an external MOSFET in a SOT-23-6 package').

Chip sizes are never read here: '0603' is a number like any other in a text. Package names come from the tables the rest of
ecadlib reads: stdparts.ALIASES / DIODE_ALIASES (JEDEC, JEITA and maker names -> land), librarian._FAMILY_KIND (IC families),
pin_text._package_spans (how a text prints them)."""
import functools
import re
from collections import defaultdict, namedtuple

PAGES = 80             # pages read. A longer PDF's other pages may name other packages: only a row counts there
MIN_TEXT = 200         # characters: less is a scan or a cover page, which says nothing
WHERE = 60             # characters of a line kept for the note
LINE = 600             # characters: a longer line is a table run together, in which nothing says what belongs to what
TITLE = 12             # printed lines at the top of a page that may be its title

_DASH = {ord(c): "-" for c in "\u2010\u2011\u2012\u2013\u2014\u2212\ufffe\x02"}
# package names pin_text's reader leaves out, because a pin table's heading does not need them. One alternative each;
# what no table knows is still a package's name, another one than the land's
_MORE = re.compile(
    r"(?<![A-Za-z0-9])(?:"
    r"(?P<tsot>(?i:TSOT)[- ]?(?:23|25|26)(?:[- ]?\d{1,2})?(?![A-Za-z0-9]))"
    r"|(?P<melf>(?i:(?:mini|micro|quadro)?[- ]?melf)(?![A-Za-z]))"
    r"|(?P<ll>LL-?(?:34|41)(?![A-Za-z0-9]))"
    r"|(?P<pdi>(?i:Power[ -]?DI)\W{0,3}\d{3,4}(?:-\d)?)"
    r"|(?P<sm>SM[ABCF](?!LL)(?:[A-Z]{1,2}|[- ](?:FL|F|G|W|Flat))?(?![A-Za-z0-9]))"
    r"|(?P<fam>(?:(?P<n1>\d{1,3})-)?(?P<f>[A-Za-z]{0,3}?(?i:TSSOP|VSSOP|SSOP|MSOP|QSOP|SOIC|TSOP|SOP|QFP))(?:-?(?P<n2>\d{1,3}))?"
    r"(?P<tail>[A-Za-z]{0,3}|-E?P|-J\d*)(?![A-Za-z0-9]))"
    r"|(?P<so>(?:\d{1,2}-)?(?:SOW-?\d{0,2}|SO-?\d{1,2}[EL]|SOJ(?:-?\d{1,2})?)(?![A-Za-z0-9]))"
    r"|(?P<son>SO-?(?P<n3>\d{1,2})(?:[NW]B?)?(?![A-Za-z0-9.\-]))"
    r"|(?P<other>(?:\d{1,3}-)?(?:[A-Z]{0,4}(?:QFN|DFN|BGA|LGA|LCC|QFPN)|[UVWX]?SON|X[12]SON|CSP|[WD]?LCSP|WCSP|WLP|MLP|MLF|MLPD|"
    r"LFCSP|TSOT|DIP|SIP|ZIP|US8|CLCC|TO-?LL|DIPAK|D3PAK|I2PAK|IPAK|CERDIP|CerDIP|P-DIP|ChipFET|SuperSOT|TSST|"
    r"[ES]?MINI\d|(?:[STEUV]|TU|WE)MT\d|VS-?\d|[EU]S[6V]|UF[6MV]|SUPERSOT|S{1,2}-?Mini\d?|CFP|[HT]{0,2}SON|TD?SON|TSDSON|HSOF|"
    r"PMD[STU]|T?UMD\d|PMCP|CPAK|HSON|CST|DSN|CanPAK|ThinPAK|PowerMite|MicroFET|ITO-?220\w*|e?SM[PX])(?:-?\d{1,4}[A-Z]{0,3}(?:-\d{1,3})?)?(?![A-Za-z0-9])))")
# what every name above and pin_text's has in it: most lines of a datasheet have none, and are not read further
_HINT = re.compile(r"(?i)SO[TDIPJWN]|S[CO]\W?\d|TO\W|TO\d|DO\W|DO\d|SM[ABCFPX]|MELF|LL|DI|PAK|QF|DFN|[BL]GA|LCC|CSP|WLP|ML[PF]|[DSZ]IP|US\d|"
                   r"FET|TSST|MINI|MT\d|MD\d|VS|[EU]S[6V]|U[FS]|SPT|LINE|SST|CFP|FL|SON|HSOF|PMD|PMCP|DSN|CST|ESC|MITE|package|\bcase|outline|\bin\s")
_X_IS_COUNT = re.compile(r"(?<![\w-])SOT-([59])X(3)(\s+\(?[A-Z]{3}\)?)([\s|]+)([5-8])(?![\w.,/-])")      # TI's 'SOT-5X3 DRL 6': SOT-563
_PAD_WORDS = re.compile(r"(?i)exposed[ -](?:[a-z]+[ -]){0,3}?(?:pad|paddle|die|tab)|power ?pad|thermal(?:ly)?[ -]enhanced|"
                        r"(?:thermal|heat|bottom|backside|die)[ -]?(?:[a-z]+[ -])?(?:pad(?:dle)?|tab|slug|sink|spreader|attach)(?![a-z])|"
                        r"(?<![A-Z])E-?PAD(?![A-Z])|(?<![A-Z0-9])EP(?![A-Z0-9])")
_IN_WORDS = {"three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8}
_N = r"(\d{1,3}|three|four|five|six|seven|eight)"
_LEADS = re.compile(rf"(?i)(?<![\w.\-]){_N}[ -]?(?:pins?|leads?|leaded|terminals?)(?![a-z])")
_FORMED = re.compile(r"(?i)(?<![a-z])(?:ammo\w*|fan[ -]?fold|bent|formed|form(?:ing)?|kink\w*|radial|tape|reel|taping|t&r)(?![a-z])")   # TO-92: other holes
_BULK = re.compile(r"(?i)(?<![a-z])(?:bulk|bags?|boxe?s?|straight|tubes?|trays?)(?![a-z])")
_BENT = re.compile(r"(?i)(?<![a-z])(?:bent|formed|(?:lead|leg)s?[ -]?form\w*|LF|kink\w*|stagger\w*|offset|spread|horizontal|gull|surface|smd|smt)(?![a-z])")
_HOLES = {"TO92-3": _FORMED, "TO220-3": _BENT}         # lands of straight leads in their holes -> what says that they are not
# words for a body's width. Read (_width) where they stand on a small outline, never passed over: 'WB', 'Large' and 'Wide Body' are
# another land, and so is what 'narrow' leaves
_WIDE_WORD = re.compile(r"(?i)(?<![a-z])(wide(?:[ -]?body)?(?![ -]*(?:input|output|supply|temp|range|band|operating|variety|voltage|bandwidth|common|dynamic|"
                        r"selection))|(?-i:W-?B)|large(?!\s*(?:T&R|T/R|tape|reel|qty|quantit)))(?![a-z])")
_NARROW_WORD = re.compile(r"(?i)(?<![a-z])(narrow(?:[ -]?body)?(?![ -]*(?:pulse|band|range))|(?-i:N-?B))(?![a-z])")
_SO_TAIL = re.compile(r"[ _-]?(NB|N|WB|W)(?![A-Za-z0-9-])")     # 'SOIC_N', 'SOICW', 'SO8N', 'SOIC-16W'
_ANY_WIDTH = re.compile(r"(?i)(?<![\w.])(?:\d{1,2}(?:\.\d+)?\s*mm(?![a-z])|0?\.[1-6]\d{0,2}\s*(?:\"|in(?:ch)?\b|\u201d)|\d{3}[ -]?mils?(?![a-z]))|(?<![\w-])M[SO]-?\d{3}(?!\d)")
# a bare number on a row that may be its lead count: no temperature, quantity, voltage or longer number's part
_BARE_NUMBER = re.compile(r"(?i)(?<![\w.,+\-\u00b1\u00b0#&])(?<!\w/)(\d{1,3})(?![\w/#&%\u00b0]|[.,-]\w|\s*(?:\u00b0|\u00ba|to\b|~|units?|pcs|pieces|k\b|per\b|/|[mu\u00b5k]?[VAW]\b|[kMG]?Hz|%|"
                          r"tubes?|trays?|bags?|reels?|bulk|tape))")
# a word beside the name that makes it another land (stdparts.OTHER_LAND: flat leads, a smaller namesake, formed leads)
_OTHER = r"mini|micro|sub|power|flat(?:[ -]?leads?)?|FL|super|ultra|thin|thk|slim|full[ -]?pac?k|formed|gull[ -]?wing|modified|mod|W|wide"
_BEFORE = re.compile(rf"(?i)(?<![a-z])({_OTHER})[ -]*\Z")
_AFTER = re.compile(rf"(?i)\A[ -]*({_OTHER})(?![A-Za-z])")
# The words that may stand beside a name and say nothing of its shape. Any other word there may be what makes it another land
# ('EIAJ', 'compact', 'low profile'), so that mention is open (review 2026-12-22, E: lists of such words are never complete)
_PLAIN = frozenset("""package packages packaged pkg case cases outline type style code name plastic epoxy smd smt surface mount
    mounted mounting small signal standard jedec jeita industry in a an the of for is are and or as at on by from only also
    available encapsulated housed offered body unit units pcs pieces per qty quantity tape reel reels tube tray bulk box ammo
    active production obsolete nrnd preview device devices product part parts series diode diodes rectifier rectifiers
    transistor transistors mosfet schottky molded moulded dimensions dimension drawing mechanical data information ordering
    order marking number top bottom view pin pins lead leads leaded ld l terminals configuration pinout simplified symbol see
    note notes figure fig table page single dual version tin matte green rohs pb lf free halogen compliant yes no na max typ min
    npn pnp n p channel x to""".split())
# ... and beside an outline family's name, whose lead count, body and pad are read by themselves
_PLAIN_IC = _PLAIN | frozenset("""low profile low-profile quad flat thin shrink very fine pitch fine-pitch frame chip scale narrow ball
    grid array no-lead leadless exposed thermal pad integrated circuit ic wide body mm mil sop soic""".split())
_WORD_AFTER = re.compile(r"\A[\s,;:()\[\]/|*\"\u201d-]{0,4}([A-Za-z][A-Za-z&'-]*)(?![A-Za-z0-9])")
_WORD_BEFORE = re.compile(r"(?<![\w-])([A-Za-z][A-Za-z&'-]*?)[-\s(\[,:/|\"\u201c]{0,3}\Z")
# 'SOT-23 (DBV) | 5', 'TSSOP PW 14 2000', 'SOT-23 (6)', 'SOT-23, 6 pin', 'SOT-23 3L', 'SO8 plastic ...; 8 leads'
_COUNT_AFTER = re.compile(r"\A\s*(?:\((?-i:[A-Z][A-Z0-9]{0,3})\)\s*\|\s*(\d{1,3})(?![\d.])|(?-i:(?:[A-Z]{1,4}|\([A-Z][A-Z0-9]{0,3}\)))\s+(\d{1,3})\s+\d|\(\s*(\d{1,3})\s*\)|"
                          rf"(?:\([A-Z]{{1,4}}\))?[\s,(/-]*(?:with )?{_N}[ -]?(?:pins?|leads?|leaded|terminals?|ld|L)(?![A-Za-z]))", re.I)
_COUNT_BEFORE = re.compile(rf"(?<![\w.]){_N}[ -]*(?:pins?|leads?|leaded|ld|L|balls?|pads?|bumps?|terminals?)\)?,?\s+"
                           r"(?:(?:plastic|thin|low|profile|small|outline|quad|flat|package|"
                           r"shrink|narrow|body|surface|mount|molded|low-profile|fine|pitch|ball|grid|array|\([^()]{3,30}\)|"
                           r"\d{1,2}(?:\.\d+)?\s*mm\s*[x\u00d7]\s*\d{1,2}(?:\.\d+)?\s*mm)[ ,-]*){0,7}[(\[]?\Z", re.I)
_CODE_COUNT = re.compile(r"\A,\s*(\d{1,3})\)")                 # 'D (SOIC, 14) 8.65mm x 6mm'
# the maker's own code for the package: 'SOP (NS)', 'TSSOP PW 14 2000', 'D (SOIC, 14)'
_CODE_AFTER = re.compile(r"\A\s*(?:\(([A-Z][A-Z0-9]{0,3})\)|([A-Z]{1,4})\s+\d{1,3}\s+\d)")
_CODE_BEFORE = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9]{0,3})\s*\(\Z")
# TI's Device Information cells, which the text layer breaks over lines: 'YKA / (DSBGA, 6) / 0.80mm x / 1.05mm x / 0.40mm'
_CODE_CELL = re.compile(r"(?<![A-Za-z0-9-])([A-Z][A-Z0-9]{0,3})\s*\(\s*([A-Z]{2,8})\s*,\s*(\d{1,3})\s*\)\s*"
                        r"(\d{1,2}(?:\.\d+)?)\s*(?:mm)?\s*[x\u00d7]\s*(\d{1,2}(?:\.\d+)?)\s*mm")
# a word that stands where a package's name does, for the names no table knows
_TOK = r"(?<![\w.\-/])([A-Z][A-Za-z]*-?\d{1,4}[A-Z]{0,2}|[A-Z]{4,8}|USC|ESC|[SEU]SM|UFM)(?![\w\-/])"
_UNKNOWN = (re.compile(r"(?i:\b(?:packages?|case|outline|housed|encapsulated|packaged)\b)(?i:\s*(?:type|name|style|code|in|:|=|-|is|an?|the|small|"
                       r"plastic|miniature|new|ultra|thin|tiny)(?![a-z]))*\s*" + _TOK),
            re.compile(_TOK + r"\s*(?i:(?:plastic|smd|surface[- ]mount)\s+)?(?i:packages?|case|outline)\b"),
            re.compile(r"\b[A-Z]{1,6}\d{2,}\S*\s+(?i:is\s+|comes\s+)?in\s+(?:an?\s+|the\s+)?" + _TOK))
_NO_NAME = frozenset("""PLASTIC SMALL OUTLINE JEDEC EIAJ JEITA ROHS SMD SMT TOP BOTTOM CASE STYLE ISSUE THIS WITH FROM PACKAGE PACKAGES
    EACH TYPE NOTE NOTES ORDER VIEW LEAD LEADS FREE GREEN DEVICE MARKING DATE FIGURE TABLE""".split())
# a line that sets this part beside others: what it names may be theirs
_CROSS = re.compile(r"(?i)\breplac|\bsimilar|equivalent|cross[ -]?ref|\bcompatib|\bcompar|\binstead|\balternativ|\bsubstitut|second[ -]source|"
                    r"\bcompetit|recommended|as good|smaller than|larger than|\bversus\b|\bvs\.")
_SAYS = re.compile(r"(?i)\b(?:packag|case|outline|housed|encaps|mechanical|available|offered)|\bin\s+(?:an?|the)\b")
# Sentences (review 2026-12-22). A list of verbs is never complete, so it is the words that a row, a label and a feature may have
# that are listed; one more word, and the line says something else.
_ARTICLES = frozenset("a an the for is are and or as at on by from only also".split())
_PARTS = frozenset("""diode diodes rectifier rectifiers transistor transistors mosfet mosfets schottky fet fets jfet igbt bjt pmos nmos
    npn pnp zener tvs led leds inductor inductors capacitor capacitors resistor resistors""".split())     # another component, on an IC's sheet
_SHY = frozenset("""no not non never without except excluding unlike former formerly discontinued instead cannot isn't aren't external
    refer externally companion recommended optional drives drive uses use using with""".split())
_ROW_WORDS = (_PLAIN_IC | frozenset("""level call ti year years large small base emitter collector gate drain source anode cathode null
    push pull push-pull open-drain reset width height max commercial industrial extended automotive temperature deg c mounted case
    units unit/reel pack dry straight ld ends new released full pins/package post plat nom wt mm pcs/reel reel/box moisture sensitivity
    rail stick tj ta sn ni pd au gold finish plating""".split())) - _ARTICLES
_LABEL_WORDS = (_PLAIN_IC - frozenset("the for is are or by from only also".split())) | frozenset("""compact tiny ultra ultra-small
    ultra-thin ultra-tiny space saving space-saving space-efficient miniature popular thermally enhanced thermally-enhanced thermally-efficient carrier orientation millimeters inches millimeter inch mils ref
    reference popular simple easy convenient cost effective low-cost overall size footprint-compatible die paddle multilayer board
    configuration configurations description descriptions options option summary outlines suffix designator family rev pads base emitter
    collector gate drain source anode cathode width height weight about approx approximately c weight mg g ti pb-free
    lead-free pg unit units""".split())
_ANY_WORD = re.compile(r"(?<![\w-])[A-Za-z][A-Za-z'/-]*(?![\w])")
_PACKED = re.compile(r"(?i)\btape\s*(?:and|&|/)\s*(?:reel|ammo|box)\b|\bN/A for pkg type\b|\btape\s*&\s*ammo\b")
_DESIGNATOR = re.compile(r"(?<![\w-])(?:[QDLMU]\d{1,2}|[QDL][1-9][AB])(?![\w-])")
_NUMBER = re.compile(r"(?<![\w-])[A-Z][A-Za-z]{1,4}\d{3,}\w*")          # 'Si3456', which pin_text's reader takes for no number
_ADVICE = re.compile(r"(?i)\b(?:external|companion|suggested|recommended|optional)\b(?!(?:\W+\w+){0,3}?\W+(?:land|pads?|solder\w*|foot\w*|layout|pcb|"
                     r"stencil|mount\w*|operating|reflow|patterns?|for new|dimensions?))")
_BULLET = re.compile(r"\A\s*(?:[^\w\s(\[]+|n(?= [A-Z0-9]))\s*")
_THIS = r"(?:(?:the|this|these|both|all|each)\s+)?(?:devices?|parts?|products?|series|family|ics?|it|they|versions?|models?|types?|packages?)"
_COMES = re.compile(rf"(?i)\A(?:{_THIS}\s+)?(?:(?:is|are)\s+)?(?:(?:now|currently|both|all|also)\s+)?(?:available|offered|housed|supplied|"
                    r"packaged|encapsulated|assembled|provided|delivered|mounted|packed|comes?)\s+(?:in|into)\s+")
_TITLE_IN = re.compile(r"(?i)\s*:?(?:\s+(?!(?:an?|the|to|for|of|by|on|with|and|or|that|which|is|are|one)\b)[a-z0-9.,%/-]*(?:[^s\W]|series|ss)(?<!ed)(?=\s)){1,8}\s+in\s")   # 'buck converter in a': no verb
_GOES_ON = re.compile(r"(?i)(?<![\w-])(?:an?|the|in|into|of|with|for|and|or|to|by|is|are|as|on|from|such|using|external|small|tiny|low|thin|"
                      r"saving|not|no|except|without|than|its|their|space-saving|miniature|compact|standard)\Z|[-,]\Z")
# a package told without a name that a table has
_NAMELESS = re.compile(r"(?i)(?<![a-z])(?:(?:chip|wafer|die)[ -]?(?:scale|size[d]?[ -]pack\w*)|wafer[ -]?level|(?:bare|naked|unpackaged|tested|known[ -]good)[ -]di[ec]e?"
                       r"|(?:die|dice|wafer)[ -](?:form|sales?|package\w*)|flip[ -]?chip(?=\W+(?:\w+\W+){0,3}packag)|(?:in|as)\s+(?:di[ec]e?|wafers?)(?=\s*(?:[.,;)]|\Z)))(?![a-z])")
_MAKERS_NAME = re.compile(r"(?<![\w/.-])(?:[A-Z]{3,5}-?\d{1,2}[A-Z]?|[A-Z]{1,5}-\d{1,2}[A-Z]{0,2}|[A-Z]-[A-Z]{3,5}|[A-Za-z]{4,8}(?<=[a-z])(?:MELF|SMP|SMA|Pak|PAK|SOT|MITE|mite)\d?)(?![\w/-])")
# The strict rule for a row of this part's own (stress test 2026-12-22: 'VML0806', 'PLP1616-5'): every word of it must be one of
# these, a number that can only be a quantity, a temperature or a rating, this part's number or its marking. One other word may be the
# name of a package no list knows, and then nothing is taken for the row from elsewhere (Sheet._strange). No word that tells of a shape
# ('thin', 'flat', 'ball', 'mini') is here
_ROW_SAYS = frozenset("""package packages packaged pkg packing packaging pack smd smt surface mount standard jedec aec industry in to of per and or
    a at available unit units pcs pc pieces ea qty quantity tape reel reels tube tubes tray trays bulk bag bags box boxes ammo rail stick cut dry
    t&r t/r tr small large level call ti active production prod preview obsolete nrnd new released full lifebuy status device devices product
    products part parts number type ordering order marking mark code top bottom pin pins lead leads free pb lf green rohs halogen halide compliant exempt yes no
    na n/a nipdau nipdauag sn sac snagcu matte tin gold ni pd au ag finish plating msl unlim year years hr hour hours temp temperature range
    commercial industrial extended automotive deg max min typ nom
    diode diodes rectifier rectifiers transistor transistors mosfet schottky npn pnp n-channel p-channel n-ch p-ch nmos pmos single dual quad
    regulator converter amplifier switch common anode cathode each on from note notes example e.g ld plastic epoxy ordering information aec-q100 aec-q101""".split())
_TEMPERATURE = re.compile(r"(?i)(?<![\w.])[-+\u00b1]?\s?\d{1,3}\s*(?:\u00b0|\u00ba|deg)?\s*C?\s*(?:to|~|\.\.+|/)\s*[-+]?\s?\d{2,3}\s*(?:(?:\u00b0|\u00ba|deg)\s*C?|C)?(?![\w.-])|"
                          r"(?<![\w.])[-+]\d{2,3}\s*(?:\u00b0|\u00ba)?\s*C?(?![\w.-])")
_LEVEL = re.compile(r"(?i)(?<![\w-])(?:level|msl)[- ]?\d[a-c]?(?:-\d{3}C(?:-[\w ]+?)?)?(?=[\s,;|)]|\Z)(?:-?(?:unlim|\d+ ?(?:year|hour|hr)s?))?")
_RATING = re.compile(r"(?i)(?<![\w.])[-+\u00b1]?\d+(?:\.\d+)?\s?(?:%|(?:[mu\u00b5k]?[VAW]|[kMG]?Hz|m?ohms?|[kM]?\u03a9)(?![\w-]))")
_QUANTITY = re.compile(r"(?<![\w.,/-])(?:\d{1,3}(?:[, ]\d{3})+|\d{2,3}00|\d{2}50|\d{4,}0|\d{1,2}[05]|\d{1,3}(?:\.\d)?\s?k)(?![\w.-])", re.I)
_IN_A_REEL = re.compile(r"(?i)(?<=\d)\s*/?\s*(?=(?:tape|reel|tube|tray|bulk|ammo|box|bag|rail|units?|pcs)(?![a-z]))")
_NOTED = re.compile(r"(?i)\(?(?<![a-z])notes?\s*\d{1,2}(?:\s*,\s*\d{1,2})*\)?")
_MARK, _MARK_BESIDE, _COUNTING = (re.compile(x) for x in (r"[A-Z0-9]{1,4}", r"[A-Z0-9]{1,5}", r"\d[A-Z]"))      # (BESIDE: on a row that names its package)
_MARK_CELL = re.compile(r"[A-Z0-9]{1,2}|(?![A-Z]{2}[A-Z\d]\Z)[A-Z0-9]{3}")      # ... in a cell of its own ('CPH5' under 'Marking' may be the package)
# a package's drawing number beside its name ('TSSOP8 ... SOT505-2', 'CASE 948S', 'MO-187') and the body of those known: (leads, width, length)
_DRAWING = re.compile(r"(?<![\w-])(?:SOT-?\d{2,4}-\d(?!\d)|SOT[1-9]\d{2,3}(?![\d-])|(?i:case)\s*(?:no\.?\s*)?\d{3,4}[A-Z]{0,2}(?![\w])|M[OS]-?\d{3}(?!\d)[A-Z-]*)")
_DRAWN = {"SOT961": (8, 3.9, 4.9), "SOT1081": (14, 3.9, 8.65), "SOT1091": (16, 3.9, 9.9), "SOT1621": (16, 7.5, 10.3), "SOT1631": (20, 7.5, 12.8),
          "SOT1371": (24, 7.5, 15.4), "SOT1361": (28, 7.5, 17.9), "SOT4021": (14, 4.4, 5.0), "SOT4031": (16, 4.4, 5.0), "SOT3601": (20, 4.4, 6.5),
          "SOT3551": (24, 4.4, 7.8), "SOT3611": (28, 4.4, 9.7), "SOT5301": (8, 4.4, 3.0), "SOT5051": (8, 3.0, 3.0), "SOT5521": (10, 3.0, 3.0),
          "SOT3371": (14, 5.3, 6.2), "SOT3381": (16, 5.3, 6.2), "SOT3391": (20, 5.3, 7.2), "SOT3401": (24, 5.3, 8.2), "SOT3411": (28, 5.3, 10.2)}
# what a table's cell runs on to, below a package's name: '-5', 'Thin', '5L'
_RUNS_ON = re.compile(rf"(?i)\s*[(\[]?\s*(?:-\s?\d{{1,2}}[A-Z]?|\d{{1,2}}\s?(?:L|leads?|pins?)|(?:{_OTHER}|large|narrow|EIAJ|flat|thin)(?:[ -](?:body|leads?|type|outline|small outline))?)\s*[)\]]?\s*(?:\Z|\s\d[\d,]{{2,}}\b)")
_NOT_A_NAME = re.compile(r"(?i)MSL|AEC|IEC|ISO|JESD|UL|PCN|REV|IPC|EN-?\d|MIL|CLASS|LEVEL|PIN|FIG|TA|TJ|TC|NOTE|PAGE|USB|GPIO|SPI|I2C|T-")
_BUMPS = re.compile(rf"(?i)(?<![\w.\-]){_N}[ -]?(?:solder[ -])?(?:balls?|bumps?)(?![a-z])")
_COUNTED_PACKAGE = re.compile(rf"(?i)(?<![\w.\-/]){_N}[ -]?(?:pins?|leads?|leaded|terminals?|lands?|pads?)[ ,]+(?:[a-z][\w.-]*[ ,]+){{0,5}}?packages?(?![a-z])")
_ORDERING = re.compile(r"(?i)\border(?:ing|able)|package (?:option|information)|part number|type number")
_RELATED = re.compile(r"(?i)\s*related (?:parts|products|devices)\b")
# a table's heading: a column for the part and one for its package, marking or quantity
_COLUMNS = re.compile(r"(?i)(?=.*\b(?:parts?|devices?|types?|products?|numbers?|order|models?|items?|p/n|mpn)\b)(?=.*\b(?:packages?|case|outline|marking|quantity|qty|packing|shipping|reel)\b)"
                      r"\W*(?:[\w/.#()-]+\W+){1,11}[\w/.#()-]+\W*\Z")
_HEADING_CELL = re.compile(r"(?i)(?:(?:part|device|type|product|order(?:ing|able)?|model|item|package|case|outline|marking|quantity|qty|packing|shipping|reel|"
                           r"p/n|mpn|number|no|code|status|name|top|per|size|pins?|temp(?:erature)?|range|spq|moq)s?[\s.:/()-]*){1,5}")
# where a table ends: a section's title
_SECTION = re.compile(r"(?i)\W*\d{1,2}\.[\d.]*\s+[a-z]{3}|other qualified versions|[\W\d]*(?:(?:general|product|key|main|typical|electrical|absolute|thermal|pin|functional|device)\s+)?(?:features?|descriptions?|applications?|"
                      r"characteristics|ratings|summary|overview|introduction|contents|configurations?|pinout|disclaimer|maximum|symbol|parameter)\b")
_FIGURE = re.compile(r"(?<![A-Za-z])(?:[PADS]?GND[A-Z]?|V(?:CC|DD|SS|IN|OUT|EE|BAT)|V(?:CEO|CBO|EBO|RRM|dc|DC)|(?i:top view|bottom view))(?![A-Za-z])|"
                     r"\d\s?[\u00b5\u03bcunp]F\b|\([munp\u00b5\u03bc]?[FAVW]\)|= (?:Specific )?Device Code|(?<![\w])[A-Za-z][A-Za-z]?\s*=|^\W*[a-z]{2,4}-?\d{3,}")     # what a circuit, a pinout, a curve or a rating is labelled with
_PIN_TABLE = re.compile(r"(?i)\W*(?:pins?\W*(?:descriptions?|functions?|names?|no\.?|numbers?)?(?:\W+(?:name|function|type|description))*|name\W+function.*)\W*\Z")
_REEL_CODE = r"(?<=[A-Z0-9])[HE]\d{4}[A-Z]{2,4}\d?$"        # Infineon's tail (BSS84P + H6327 + XTSA2: datasheet.mentions_part)
_NO_PART = re.compile(r"[HE]\d{4}\Z|DS\d{5,}|SL[A-Z]{2}\d\w+\Z|REV\d")   # ... in a cell of its own; a document's number
_REEL_TAIL = re.compile(r"[RT](?:[EG]\d)?(?:\.[A-Z])?")
_SIZED = re.compile(r"\s*\(\d{1,2}(?:\.\d+)?\s*(?:mm)?\s*[x\u00d7]")       # 'LK = 80 LQFP (12 mm x 12 mm)'
_NUM = r"(\d{1,2}(?:\.\d{1,3})?)"
_BODY = re.compile(rf"(?<![\d.]){_NUM}\s*(?:mm)?\s*[x\u00d7]\s*{_NUM}\s*(?:mm)?(?![\d.])", re.I)
_WIDTH = re.compile(r"(?i)(?<![\d.])0?(\.1[5]\d?|\.20[89]|\.29\d|\.30\d?)\s*(?:\"|in|\u201d)|(?<![\d/])(150|208|209|300)[ -]?mils?(?![a-z])|"
                    r"(?:width|wide|body)[ :=]*(\d\.\d{1,2})\s*mm|(?<![\d.])(\d\.\d{1,2})\s*mm\s*(?:body|wide|width)|MS-?(012|013)(?!\d)")
_NARROW = {"15": 3.9, "150": 3.9, "20": 5.3, "208": 5.3, "209": 5.3, "29": 7.5, "30": 7.5, "300": 7.5, "012": 3.9, "013": 7.5}
# one outline under several names -> (group, lead count that name fixes or None). The names of one group are one body;
# the lead count tells its lands apart. Only what stdparts' tables file under a land is a group here
_COUNTED = {"SOT-23": ("SOT23", 3), "SOT-23-5": ("SOT23", 5), "SOT-23-6": ("SOT23", 6), "TSOT-23-5": ("TSOT23", 5),
            "TSOT-23-6": ("TSOT23", 6), "SOT-323_SC-70": ("SC70", 3), "SOT-353_SC-70-5": ("SC70", 5),
            "SOT-363_SC-70-6": ("SC70", 6), "SOT-89-3": ("SOT89", 3), "TO-252-2": ("TO252", 2), "TO-263-2": ("TO263", 2),
            "TO-220-3_Vertical": ("TO220", 3), "TO-92_Inline": ("TO92", 3)}
_BARE = {"SOT23": "SOT23", "TSOT23": "TSOT23", "SC70": "SC70", "SOT89": "SOT89", "TO252": "TO252", "DPAK": "TO252",
         "TO263": "TO263", "D2PAK": "TO263", "TO220": "TO220", "TO92": "TO92"}   # the family's name alone: no count
_THREE = ("SOT23", "SC70", "SOT89", "TO92", "TO220")     # ... which a transistor or diode has in three leads when no count is given
_SAME_NAME = {"SOD80C": "SOD80", "TO226": "TO92", "TO226AA": "TO92", "SOT54": "TO92", "SOT25": "SOT235", "SC62": "SOT89"}
_TAB = ("SOT-223", "SOT-223-3_TabPin2")     # one outline; which number its tab has is the pin check's (_outline_listed)
_TAB_NAMES = ("SOT223", "TO261", "TO261AA", "SC73")
_LEADED = ("SO", "TSSOP", "MSOP", "SSOP", "QSOP", "TSOP", "QFP")
_BASES = ("TSSOP", "VSSOP", "SSOP", "MSOP", "QSOP", "SOIC", "TSOP", "SOP", "QFP")
_TI_ROW = re.compile(r"\(([A-Z][A-Z0-9]{0,3})\)\s*\|?\s*\d{1,3}(?!\d)|(?<=\s)([A-Z]{1,3})\s+\d{1,3}\s+\d")   # 'HTSSOP (PWP) | 16', 'SOIC D 14 2500'
# the families judge() tells apart -> kind. A no-lead outline has many names (VQFN, WSON, UDFN): lead count and body say
# which it is; a chip-scale package is a ball grid
_WIDE = {**{f: "NL" for f in ("QFN", "DFN", "SON", "LFCSP", "MLP", "MLPD", "MLF", "QFPN", "LCC")},
         **{f: "BGA" for f in ("BGA", "CSP", "LCSP", "WCSP", "WLP")}, "LGA": "LGA", "DIP": "DIP"}
_FAM = re.compile(r"(\d{1,3})?([A-Z]*?(?:TSSOP|VSSOP|SSOP|MSOP|QSOP|SOIC|TSOP|SOP|QFP|QFN|DFN|SON|LFCSP|MLPD|MLP|MLF|QFPN|LCC|BGA|"
                  r"LGA|WCSP|LCSP|CSP|WLP|DIP))(\d{1,3})?(EP|E|P)?")


def norm_line(s):
    s = str(s or "").translate(_DASH).replace("HTTSOP", "HTSSOP")   # (TI's own misprint, bq24004 and others)
    return _X_IS_COUNT.sub(r"SOT-\1\5\2\3\4\5", s) if "X" in s else s


def page_texts(data, limit=PAGES):
    """(the text of each page, whether that is every page) by pdfium (a datasheet in well under a second), else by the
    datasheet reader's pypdf (its first 40 pages); ([], False) for a PDF that cannot be read."""
    try:
        import pypdfium2 as pdfium
        doc = pdfium.PdfDocument(bytes(data))
        try:
            out = []
            for i in range(min(len(doc), limit)):
                page = doc[i]
                tp = page.get_textpage()
                out.append(tp.get_text_range())
                tp.close()
                page.close()
            return out, len(doc) <= limit
        finally:
            doc.close()
    except Exception:                                  # noqa: BLE001 -- not installed, or a PDF it does not open
        from . import ds_route as DR
        n = min(limit, 40)
        got = DR.page_texts(data, n + 1) or []
        return got[:n], 0 < len(got) <= n


# ---------------------------------------------------------------- what package a land is
def land_shape(built):
    """What a text must say for a KiCad land, as read_shape gives it for a read, with its pitch and pad size ("table"); None
    for a land no text settles: a chip size, a tab numbered one way or another (but SOT-223's, whose tab pin is the pin
    check's: _outline_listed), any land the checked table does not have."""
    from . import stdparts as SP
    own = None
    if built in _TAB:
        own = "SOT-223"
    elif re.fullmatch(r"LFPAK\d\d", built):
        own = built
    elif built not in SP.packages() or "TabPin" in built:
        return None
    elif built in _COUNTED:
        own = "-".join(map(str, _COUNTED[built]))
    elif built in SP.DIODE_ALIASES.values() or built == "D_PowerDI-123" or built in {v for v in SP.ALIASES.values() if v}:
        own = built
    if own:
        return {"kind": None, "pins": [], "body": None, "span": None, "ep": False, "own": [own], "name": built, "table": True}
    m = SP.NAME_RE.match(built)
    if not m or m.group("rest") or not (kind := _outline(m.group("fam"), float(m.group("a")))):
        return None
    return {"kind": kind, "pins": [int(m.group("pins"))], "body": [float(m.group("a")), float(m.group("b"))], "span": None,
            "ep": bool(m.group("ep")), "own": [], "name": built, "table": True, "pitch": float(m.group("p"))}


def _outline(fam, width=None):
    """The kind of an outline family's word ('SOIC' -> 'SO', 'WSON' -> 'NL'), or None."""
    from .librarian import _FAMILY_KIND
    base = next((f for f in sorted(_WIDE, key=len, reverse=True) if fam.endswith(f)), None)
    if base:
        return _WIDE[base]
    fam = next((f for f in _BASES if fam.endswith(f)), fam)
    return _kind(fam, width) if fam in _FAMILY_KIND else None


def _kind(fam, width=None):
    from .librarian import _FAMILY_KIND
    k = _FAMILY_KIND.get(str(fam).upper())
    if k == "TSSOP" and width and width <= 3.1:
        return "MSOP"
    return "QSOP" if k == "SSOP" and width and width <= 4.0 else k


def read_shape(spec):
    """The package a datasheet read found, for judge(): {"kind", "pins", "body", "span", "ep", "own", "name"}; pins every
    lead count it may be called by, own the names the read gave it that are no family's (as _own writes them). The read may
    have been told the BOM's package, so it is no witness for it: it only says which of the sheet's packages the land is."""
    from .footprint_gen import dim
    spec = spec if isinstance(spec, dict) else {}

    def mm(k):
        try:
            return round(float(dim(spec[k])[1]), 3) if spec.get(k) else None
        except (KeyError, TypeError, ValueError, IndexError):
            return None
    name = str(spec.get("name") or "")
    text = name.replace("_", " ")
    said = [w for _, _, w in mentions(text, diode=True)]
    l, w = mm("body_length"), mm("body_width")
    kind = {"qfn": "NL", "bga": "BGA", "qfp": "QFP"}.get(spec.get("package_type")) or \
        next((k for k in (_read_kind(x, w) for x in said) if k), None)
    pins = {spec["pin_count"]} if isinstance(spec.get("pin_count"), int) and not isinstance(spec["pin_count"], bool) else set()
    m = re.search(r"(?<=[A-Za-z])-(\d{1,3})(?:-(\d{1,3}))?(?=[ -]|\Z)", text)   # 'SOIC-14-16': 16 places, two left out
    if m and kind:
        pins |= {int(m.group(1))} if not pins or m.group(2) else set()
        pins |= {int(m.group(2))} if m.group(2) else set()
    if pins and spec.get("exposed_pad"):
        pins |= {max(pins) + 1}
    if len(pins) == 1:                                 # a read named 'SOT-23' of five leads
        said = [x[:2] + (x[2] or min(pins),) if x[0] == "count" and x[1] in _THREE else x for x in said]
    return {"kind": kind, "pins": sorted(pins), "body": [w, l] if w and l else None, "span": mm("lead_span"),
            "ep": bool(spec.get("exposed_pad")), "own": sorted({o for o in map(_own, said) if o}), "name": name}


def _own(w):
    """A mention that is no family's as one word: 'SOT23-5', 'SC-82AB', 'LFPAK56'; None for a family or a bare 'SOT-23'."""
    if w[0] == "name":
        return w[1]
    if w[0] == "count":
        return f"{w[1]}-{w[2]}" if w[2] else None
    return w[1] if w[0] == "other" and not _FAM.fullmatch(w[1]) else None


def _read_kind(w, width=None):
    """The outline kind of a mention ('SO', 'TSSOP', 'MSOP', 'QFP', 'NL', 'BGA' ...), or None for a named package."""
    width = min(x for x in w[3] if x) if len(w) > 3 and w[3] else width
    if w[0] == "ic":
        return _kind(w[1], width)
    m = _FAM.fullmatch(w[1]) if w[0] == "other" else None
    if not m:
        return None
    base = next((f for f in sorted(_WIDE, key=len, reverse=True) if m.group(2).endswith(f)), None)
    return _WIDE[base] if base else _kind(next(f for f in _BASES if m.group(2).endswith(f)), width)


def _family(w):
    """The family word of a mention as printed ('SOIC', 'SOP', 'VQFN'), lead count apart; None for a named package."""
    m = _FAM.fullmatch(w[1]) if w[0] == "other" else None
    return w[1] if w[0] == "ic" else m.group(2) if m else None


# ---------------------------------------------------------------- what a line names
# what: as _named gives it, an IC family with its lead count and the body the line gives beside it. code: the maker's. pad: the
# line speaks of a pad under it. odd: a word stands beside it that no list knows. unread: the line holds a width or a number that
# was not read ("beside": a number next to the name), so what the mention leaves out may not be taken from elsewhere. drawn: (leads,
# width, length) of the package drawing whose number the line gives
Mention = namedtuple("Mention", "start end what code pad odd unread drawn", defaults=(False, None))


def _named(key, count, diode):
    """One package name (normalised, 'SOT23', 'TO236AB', 'DO214AC') -> what it is, as land_shape writes it, the lead
    count None where the name fixes none; ('other', name) for any the tables do not give one land."""
    from . import stdparts as SP
    from .librarian import _FAMILY_KIND
    key = _SAME_NAME.get(key, key)
    if key in _TAB_NAMES and count in (None, 3, 4):
        return ("name", "SOT-223")
    if key in _TAB_NAMES:
        return ("other", f"SOT223-{count}")            # TI's 'SOT-223 (NDC) | 5'
    if key in _BARE:
        return ("count", _BARE[key], count)
    land = SP.ALIASES.get(key) or (SP.DIODE_ALIASES.get(key) if key not in SP.ALIASES else None)
    if land in _COUNTED:
        g, n = _COUNTED[land]
        return ("count", g, n) if count in (None, n) else ("other", f"{key}-{count}")
    if land and not (land.startswith("D_") and not diode):
        return ("name", land)
    if key in _FAMILY_KIND and _FAMILY_KIND[key] not in ("QFN", "DFN", "DIP"):
        return ("ic", key, count, None)
    return ("other", key)


def mentions(line, diode=False):
    """Every package a line names: [(start, end, what)]."""
    return [m[:3] for m in _read_line(norm_line(line), diode)]


@functools.lru_cache(maxsize=8192)
def _read_line(line, diode=False):
    """The Mentions of one line (norm_line), left to right."""
    from . import stdparts as SP
    from .librarian import _FAMILY_KIND
    from .pin_text import _package_spans
    if not _HINT.search(line):
        return ()
    if len(line) > LINE:
        return (Mention(0, len(line), ("other", "many packages on one line"), None, False, True),)
    spans = []
    for m in _MORE.finditer(line):
        k = next(g for g in ("tsot", "melf", "ll", "pdi", "sm", "fam", "so", "son", "other") if m.group(g))
        key = SP._norm(m.group())
        if k == "sm" and (not diode or len(key) == 4 and key[3] in "JT"):   # SMB the bus, SMA the connector: a
            continue                                   # package on a diode only; SMBJ and SMBT are series of parts
        if k == "tsot":
            d = re.fullmatch(r"TSOT(23|25|26)(\d{0,2})", key)
            n = {"25": 5, "26": 6}.get(d.group(1)) or (int(d.group(2)) if d.group(2) else None)
            spans.append((m.start(), m.end(), "TSOT23", n, None))
        elif k == "pdi":
            what = ("name", "D_PowerDI-123") if SP.POWERDI123.fullmatch(m.group()) else ("other", key)
            spans.append((m.start(), m.end(), key, None, what))
        elif k == "fam":                               # 'LQFP32', '8-SOIC'; an H is a heat-sink pad under it (HTSSOP),
            fam = m.group("f").upper()                 # any letter run on to it another land (SOIC8E, SOP-J8, SOICW)
            so = fam in ("SOIC", "SO") and _SO_TAIL.match(m.group("tail") + line[m.end():])     # 'SOICN', 'SOIC_W': its width
            ok = fam in _FAMILY_KIND and not fam.startswith("H") and (m.group("tail") in ("", "s") or so)
            n = int(m.group("n1") or m.group("n2") or 0) or None
            spans.append((m.start(), m.end() - (len(m.group("tail")) if so else 0), fam, n, None if ok else ("other", key)))
        elif k == "son":                               # 'SO16', 'SO-8': the plain small outline
            spans.append((m.start(), m.end("n3"), "SO", int(m.group("n3")), None))
        elif k in ("so", "other"):
            spans.append((m.start(), m.end(), key, None, ("other", key)))
        else:
            spans.append((m.start(), m.end(), key, None, None))
    for m in SP.POWER_PKG.finditer(line):
        if re.match(r"[a-z]{2}", line[m.end():]):      # 'PowerDissipation'
            continue
        if not any(a < m.end() and m.start() < b for a, b, *_ in spans):
            key, size = SP._norm(m.group()), re.match(r"\d\d(?![A-Za-z0-9])", line[m.end():])
            known = f"{key}{size.group()}" if size else ""          # 'LFPAK56' ('LFPAK56D' is the dual one)
            spans.append((m.start(), m.end(), key, None, ("name", known) if known in SP.packages() else ("other", key)))
    for a, b, name, n in _package_spans(line):
        if line[a:a + 2] == "to":                      # '4.7V-to-16V'
            continue
        if not any(x < b and a < y for x, y, *_ in spans):
            spans.append((a, b, name, n, None))
    spans.sort(key=lambda s: s[0])
    pads = [m.start() for m in _PAD_WORDS.finditer(line)]
    out = []
    for i, (a, b, name, n, what) in enumerate(spans):
        before, after = line[max(0, a - 90):a], line[b:b + 90]
        left, right = spans[i - 1][1] if i else 0, spans[i + 1][0] if i + 1 < len(spans) else len(line)
        code = _CODE_AFTER.search(after) or _CODE_BEFORE.search(before)
        code = code and next(g for g in code.groups() if g)
        if code and _package_spans(code):              # 'TO252 (DPAK)'
            code = None
        odd = unread = False
        if n is None:
            m = _COUNT_AFTER.search(after) or _CODE_COUNT.search(after) or _COUNT_BEFORE.search(before) or \
                (_SIZED.match(after) and re.search(r"(?<![\d.,-])(\d{1,3}) \Z", before))
            n = _number(next(g for g in m.groups() if g)) if m else None
        elif m := _COUNT_AFTER.search(after):          # 'SO-8 (7 leads)'
            odd = _number(next(g for g in m.groups() if g)) != n
        if len(spans) == 1 and n and {_number(x.group(1)) for x in _LEADS.finditer(line)} - {n}:     # '14-lead ... SOIC-8'
            odd = True
        small = what is None and name in ("SOIC", "SO")
        tail = small and _SO_TAIL.match(line[b:])
        if what is None:
            what = _named(name, n, diode)
            near = _BEFORE.search(before) or _AFTER.search(after)
            word = near.group(1).lower() if near else ""
            if what[0] == "ic":
                if word and word not in ("thin", "flat", "w", "wide"):
                    what = ("other", f"{name} {word}")
            elif word and what[0] != "other":
                what = ("other", f"{name} {word}")
        fam = _FAM.fullmatch(what[1]) if what[0] == "other" else None
        if (what[0] == "ic" and what[3] is None) or fam:
            size, unread = _width(line, a, b, left, right, tail and tail.group(1), small, n, what[0] == "ic")
            odd = odd or unread is None
            count = int(fam.group(1) or fam.group(3) or 0) or n if fam else n
            what = what[:2] + (count, size)
        ic = what[0] == "ic" or bool(fam)
        pad = bool(fam and (re.match(r"[HE](?=[A-Z])", fam.group(2)) or fam.group(4))) or bool(ic and pads)
        if fam and _outline(fam.group(2)) in _LEADED and not re.match(r"[HE]", fam.group(2)):
            odd = odd or fam.group(2) not in _FAMILY_KIND     # 'PSOP-8', 'CTSSOP': no list says which body that is
        if n is None and (ic or what[0] == "count"):   # 'SOIC (D) - 8', '8 | SOIC (D)': which may be its leads
            unread = _bare_number(line[left:a], line[b:right]) or unread
            if what[0] == "count" and re.search(r"[4-9]\Z", code or ""):       # 'TO-220 (T7)'
                unread = "beside"
        after = line[b + (tail.end() if tail else 0):right]
        out.append(Mention(a, b, what, code, pad, odd or _odd(line[max(left, a - 90):a], after, code, ic), unread))
    if len(out) > 1 and any(_family(m.what) for m in out):     # NXP's own outline number beside the package ('SO8 ... SOT96-1'):
        out = [m for m in out if not (m.what[0] == "other" and re.fullmatch(r"SOT\d{2,4}(?:-\d)?", m.what[1]))]   # one more name of it
    if drawn := _drawings(line):
        out = [_as_drawn(m, drawn) if _family(m.what) else m for m in out]
    known = [(m.start, m.end) for m in out]
    for rx in _UNKNOWN:
        for m in rx.finditer(line):
            a, b, t = m.start(1), m.end(1), m.group(1)
            if any(x < b and a < y for x, y in known) or t.upper() in _NO_NAME or t.isalpha() and line.isupper() or \
                    len(re.sub(r"\D", "", t)) > 2 or not re.sub(r"[^A-Z]", "", t)[1:] or _NO_PART.match(t):
                continue                               # (three digits: a part number or a drawing's; 'A4')
            known.append((a, b))
            out.append(Mention(a, b, ("other", t.upper(), None, None), None, False, False))
    return tuple(sorted(out, key=lambda m: m.start))


def _drawings(line):
    return [_flat(m.group()) for m in _DRAWING.finditer(line) if not re.fullmatch(r"SOT-?23-\d", m.group())]


def _as_drawn(m, codes):
    """A Mention of an outline family with the drawing numbers printed beside it: judge() compares the body of the one known here; with an
    unknown one (or two that differ) the mention confirms nothing, unless the line gives the body itself (TSSOP8 is 4.4 mm wide as
    SOT530-1 and 3 mm as SOT505-2)."""
    size = m.what[3] if len(m.what) > 3 else None
    got = {_DRAWN.get(c) for c in codes}
    one = got.pop() if len(got) == 1 else None
    if one:
        return m._replace(drawn=one, odd=m.odd or m.what[2] not in (None, one[0]))
    return m if size and size[1] else m._replace(odd=True)


def _bare_number(before, after):
    """A number of 3 to 999 beside a package's name whose meaning is not known: "beside" for one next to it, else True; False for none."""
    fill = r"[\s|,;:()\[\]/=-]*"
    pre, post = ([x for x in _BARE_NUMBER.finditer(t) if int(x.group(1)) >= 3] for t in (before, after))
    if pre and re.fullmatch(fill, before[pre[-1].end():]) or post and re.fullmatch(rf"{fill}(?:[A-Z]{{1,4}}{fill})?", after[:post[0].start()]):
        return "beside"
    return bool(pre or post)


def _width(line, a, b, left, right, tail, small, n, plain):
    """((width, length or None) or None, what of it was not read: False nothing, True something, None a word that makes it another
    land) for the IC family at line[a:b] (left, right: the names beside it). tail: the letters run on to the name ('SOIC_N').
    small: SOIC or SO, on which 'wide' and 'narrow' are JEDEC's 7.5 and 3.9 mm; a wide one of up to 8 leads is either 5.3 or
    7.5 mm. On any other family they name no size known here."""
    size = _body(line[b:min(right, b + 90)], line[left:a])
    near = line[left:right]
    wide = _WIDE_WORD.search(near) or re.match(r"[ -]*\(?W(?![\w-])", line[b:right])
    words = {w for w, on in (("W", wide), ("N", _NARROW_WORD.search(near)), (tail and tail[0], tail)) if on}
    if not words:
        return size, size is None and bool(_ANY_WIDTH.search(near))
    if not small or len(words) > 1 or re.search(r"(?i)(?<![a-z])large(?![a-z])(?!\s*(?:T&R|T/R|tape|reel))", near):
        return size, None if plain and not (size and size[1]) else True
    said = 3.9 if words == {"N"} else 7.5 if n and n > 8 else None
    if size and said is None:
        return size, None if min(x for x in size if x) < 5 else False
    if size:
        return size, None if abs(min(x for x in size if x) - said) > 0.4 else False
    return ((said, None), None if _ANY_WIDTH.search(near) else False) if said else (None, None)


def _number(t):
    return _IN_WORDS.get(t.lower()) or int(t)


def _odd(before, after, code, ic):
    """Does a word stand right beside a package's name that no list knows for one saying nothing of the shape (_PLAIN)? The word
    before it and the first one after it count, a flat-lead or pad word also behind plain ones ('SMA package, flat leads')."""
    from .stdparts import OTHER_LAND
    plain = _PLAIN_IC if ic else _PLAIN
    if not ic and OTHER_LAND.search(after[:40]) or re.match(r"[+*\u2020]|\s*\d\+\d", after):     # 'SOD-123+', 'SOT-23 3+2'
        return True
    for k in range(3):
        m = _WORD_AFTER.match(after)
        if not m:
            break
        w, rest = m.group(1).rstrip("-'"), after[m.start(1):]
        if w.lower() in ("x", "and", "or") or w.isupper() and re.match(r"-?\d", after[m.end():]) and not OTHER_LAND.match(w):
            break                                      # (ADI's outline number: 'MSOP RM-10')
        if w != code and w.lower() not in plain:
            if ic and _PAD_WORDS.match(rest):          # (read as a pad)
                break
            if not k or _PAD_WORDS.match(rest) or OTHER_LAND.match(rest):
                return True
            break
        after = after[m.end():]
    m = _WORD_BEFORE.search(before)
    w = m.group(1).rstrip("-") if m else ""
    marking = w.isupper() and len(w) <= 4 and not OTHER_LAND.search(w) and w not in ("SLIM", "THIN", "LOW", "WIDE", "US")
    return bool(w) and w.lower() not in plain and w != code and not marking


def _body(after, before=""):
    """(width, length) or (width, None) a text gives beside an IC family's name; None when it gives none."""
    m = _BODY.search(after)
    if m:
        a, b = float(m.group(1)), float(m.group(2))
        if 1.5 <= min(a, b) and max(a, b) <= 45:
            return (a, b)
    if (m := [x for x in _BODY.finditer(before)]):     # '6-Lead (2mm x 3mm) Plastic DFN'
        a, b = float(m[-1].group(1)), float(m[-1].group(2))
        if len(before) - m[-1].end() <= 40 and 0.6 <= min(a, b) and max(a, b) <= 45:
            return (a, b)
    for t in (after, before):
        w = {_mil(x) for x in _WIDTH.finditer(t)} - {None}
        if len(w) == 1:
            return (w.pop(), None)
        if w:
            return None
    return None


def _mil(m):
    if m.group(1):
        return _NARROW.get(m.group(1)[1:3])
    if m.group(2) or m.group(5):
        return _NARROW[m.group(2) or m.group(5)]
    return float(m.group(3) or m.group(4))


# ---------------------------------------------------------------- is a mention the land's package?
def judge(m, want, sheet=None, three=False):
    """'yes', 'no' or 'open' for one Mention against the package a land is (land_shape, read_shape). sheet: the PDF's Sheet, for
    what the mention leaves out (Sheet.also) and for the pads it speaks of. three: a bare 'SOT-23' has three leads."""
    w = m.what
    own = _own(w)
    if own or w[0] == "count":
        if w[0] == "count" and not w[2]:
            n = {x for x, _, _ in sheet.also(m) if x} if sheet else set()
            if m.unread:                               # (a transistor's bare 'SOT-23' has three leads by its name alone)
                n = 3 if three and w[1] in _THREE and m.unread != "beside" and not n - {3} else None
            else:
                n = n.pop() if len(n) == 1 else 3 if three and w[1] in _THREE else None
            if not n:
                return "open" if any(_flat(o).startswith(_flat(w[1])) for o in want["own"]) else "no"
            own = f"{w[1]}-{n}"
        if _flat(own) not in {_flat(o) for o in want["own"]}:
            return "no"
        return "open" if m.odd else "yes"
    also = sheet.also(m) if sheet and not m.unread else []
    n, body = w[2], w[3]
    if n is None:
        ns = {x for x, _, _ in also if x}
        n = ns.pop() if len(ns) == 1 else None
    if body is None:
        sizes = {b for x, b, _ in also if b and x in (None, n)}
        fits = {_fits(b, want) for b in sizes}
    else:
        sizes, fits = {body}, {_fits(body, want)}
    kind = _read_kind(w, min(x for b in sizes for x in b if x) if len(sizes) == 1 else None)
    if not kind or not want["kind"] or kind != want["kind"] and {kind, want["kind"]} != {"SSOP", "QSOP"}:
        return "no"
    if n and want["pins"] and n not in want["pins"] or fits == {False}:
        return "no"
    pad = m.pad or any(p for _, _, p in also)
    if kind in _LEADED and pad and not want["ep"]:     # a pad under a leaded body is another land of the same name
        return "no"
    drawings = {m.drawn} if m.drawn else set(sheet.drawn.get((_family(w), n), ())) if sheet and body is None else set()
    if any(not d or want["body"] and any(abs(x - y) > 0.25 for x, y in zip(sorted(d[1:]), sorted(want["body"]))) for d in drawings):
        return "open"                                  # (its drawing, beside it or elsewhere in the sheet, is another or an unknown one)
    if m.odd or not n or m.unread and body is None or (fits != {True} if fits else kind != want["kind"] or not _only_land(want, _family(w), n)):
        return "open"
    if {_sides(_family(w)), _sides(want["name"])} == {2, 4}:
        return "open"                                  # a DFN-16 and a QFN-16 of 3 x 5 mm
    if want["ep"] and not pad and not (kind == "NL" and sheet and sheet.pads) or \
            not want["ep"] and sheet and (kind == "NL" and sheet.pads or kind in _LEADED and sheet.padded(m)):
        return "open"
    return "open" if want.get("table") and _pad_sizes(want) > 1 else "yes"


_flat = functools.lru_cache(maxsize=4096)(lambda t: re.sub(r"[^A-Z0-9]", "", str(t).upper()))


def _sides(name):
    """The sides a no-lead package's name says its pads stand on: 2 (DFN, SON), 4 (QFN), else None."""
    m = re.search(r"(DFN|SON)|(QFN|QFPN)", name)
    return m and (2 if m.group(1) else 4)


def _fits(body, want):
    """Is a printed body the land's? True, False, or None when it fits another KiCad land of that name as well (or its length
    is not printed and KiCad has several)."""
    have = want["body"]
    if not have:
        return None
    near = lambda p, q, t=0.25: abs(p - q) <= t
    a, b = body
    if want["kind"] == "DIP":                          # its holes follow from the lead count and the row spacing
        return near(min(x for x in body if x), min(have), 1.5)
    if b is None:
        if not any(near(a, h) for h in have):
            return False
        mil = [g for g in _generics(want) if near(g[0], a) and (want["kind"] != "SO" or g[2] == 1.27)]
        if want.get("table") and want["kind"] == "SO" and want["pitch"] != 1.27:    # '150 mil' and 'narrow' are JEDEC's SOIC
            return None
        return True if mil and _nearest(want, mil, lambda g: abs(g[0] - a)) else None
    if not all(near(x, y) for x, y in zip(sorted(body), sorted(have))):
        span = want.get("span")                        # TI prints the length and the span over the leads ('8.65 mm x 6 mm')
        if want["kind"] not in _LEADED or not any(near(p, have[1]) and near(q, span or q, 0.45) for p, q in (body, body[::-1])):
            return False
        return True if span else None
    if not want.get("table"):
        return True
    size = lambda g: abs(min(g[:2]) - min(body)) + abs(max(g[:2]) - max(body))
    return True if _nearest(want, [g for g in _generics(want) if all(near(x, y) for x, y in zip(sorted(g[:2]), sorted(body)))], size) else None


def _nearest(want, lands, far):
    """Is the land the one of these a printed body means? KiCad has lands a hair apart (SOIC-8 of 3.9 x 4.9 mm and SOP-8 of
    3.76 x 4.96): the nearer one. Another pitch or length that fits too is not told apart by a body."""
    (w, l), p = want["body"], want.get("pitch")
    if any(p and abs(g[2] - p) > 0.011 or abs(min(g[:2]) - min(w, l)) > 0.25 or abs(max(g[:2]) - max(w, l)) > 0.25 for g in lands):
        return False
    mine = [far(g) for g in lands if g[:2] == (w, l)]
    return not want.get("table") or bool(mine) and min(mine) <= min(map(far, lands)) + 0.011


def _generics(want):
    """(width, length, pitch, pad size) of every KiCad land of this outline kind and lead count, with a pad under it or without
    as the land has."""
    return [g[3:] for g in _by_kind().get((want["kind"], want["ep"]), ()) if g[0] in want["pins"]]


@functools.lru_cache(maxsize=1)
def _by_kind():
    from . import stdparts as SP
    out = defaultdict(list)
    for g, n in SP._generic():
        m = SP.NAME_RE.match(n)
        w = float(m.group("a"))
        out[_outline(g["fam"], w), g["ep"]].append((g["pins"], n, g["fam"], w, float(m.group("b")), g["pitch"], g["epsize"]))
    return out


def _only_land(want, fam, n):
    """Has KiCad one body (and, for a table land, one pitch) of this outline and lead count, the land's? Then no text need say it."""
    got = [g for g in _generics(dict(want, pins=[n])) if fam != "MSOP" or g[0] > 2.9]    # (the 2.3 x 2 mm VSSOP is no MSOP)
    return bool(got and want["body"]) and all(all(abs(x - y) <= 0.25 for x, y in zip(sorted(g[:2]), sorted(want["body"]))) and
                                              (not want.get("pitch") or abs(g[2] - want["pitch"]) < 0.011) for g in got)


def _pad_sizes(want):
    """How many pad sizes KiCad has for this very body and pitch: a text does not say which."""
    return len({g[3] for g in _generics(want) if all(abs(x - y) <= 0.25 for x, y in zip(sorted(g[:2]), sorted(want["body"]))) and
                abs(g[2] - want["pitch"]) < 0.011}) if want["ep"] else 1


# ---------------------------------------------------------------- is a line about this part?
_TOKEN = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9\-/.,+#]{2,}")


def _forms(mpn):
    """The part number and what is left of it without its packing codes (dedupe.DEFAULT_SUFFIXES, the discretes' reel
    and lead-free marks of librarian._PACK_TOKEN): '2N7002-7-F' -> 2N7002-7-F, 2N7002; 'BC817-40,215' -> .., BC817-40.
    A letter that may be a package or another part (BC847B + W, LM358 + D) is never taken off."""
    from .dedupe import DEFAULT_SUFFIXES
    from .kicad_index import norm_mpn
    from .librarian import _PACK_TOKEN
    s = str(mpn or "").strip().upper().rstrip(".,/-+")
    out, seen = set(), [s]
    while seen:
        t = seen.pop()
        k = norm_mpn(t)
        if len(k) < 4 or not re.search(r"\d", k) or k in out:
            continue
        out.add(k)
        for p in list(DEFAULT_SUFFIXES) + [rf"(?<=[A-Z0-9])(?:{_PACK_TOKEN})$", _REEL_CODE]:
            u = re.sub(p, "", t, flags=re.I)
            if u != t:
                seen.append(u.rstrip(".,/-+"))
    return out


def names_this(line, forms, _cache={}):
    """How a line prints this part number: "alone" (itself, or with a packing code), "beside" when it also prints a
    longer number that begins with it (BC846 and BC846W: the package may be the other's), or None."""
    up = line.upper()
    if not any(f[:3] in up for f in forms):
        return None
    mine = longer = False
    for m in _TOKEN.finditer(line):
        t = m.group()
        if not re.search(r"\d", t):
            continue
        got = _cache.get(t)
        if got is None:
            if len(_cache) > 20000:
                _cache.clear()
            got = _cache[t] = _forms(t)
        if got & forms:
            mine = True
        elif any(k.startswith(f) and k[len(f):len(f) + 1].isalpha() for k in got for f in forms):
            longer = True
    return ("beside" if longer else "alone") if mine else None


def _continues(token, mpn, line):
    """Is a longer number printed on a line this part number with more ordering code after its package's: a reel or
    lead-free code behind the package code the line itself prints ('TPS26600PWPR ... HTSSOP (PWP) | 16'), anything after a
    dash, slash or bracket, ADI's lead-free Z, digits after a letter code ('CY14U256LA-BA' + '35XI')? A bare letter may be
    another package (BC847B + W, LM2576 + T) and never is."""
    t, m = token.upper(), str(mpn or "").strip().upper()
    if len(m) < 5 or not re.search(r"\d", m) or not t.startswith(m) or t == m:
        return False
    rest = t[len(m):]
    if rest[0] in "-/#,.(+":
        return True
    if rest[0].isdigit():
        return m[-1].isalpha() and len(m) >= 8
    if rest[0] == "Z" and re.match(r"AD[A-Z]{0,3}\d", m) and m[-1].isalpha():
        return rest == "Z" or rest[1] in "-#"
    return bool(_REEL_TAIL.fullmatch(rest)) and any(c and m.endswith(c) and not m[:-len(c)].endswith(c[0] * 2)
                                                    for x in _TI_ROW.finditer(line) for c in x.groups())


# ---------------------------------------------------------------- the whole PDF
class Sheet:
    """What a PDF's text says of packages, read once: rows (page, line, Mention, doubt, own, more) of the lines that print this
    part number (doubt: it prints another part's too, or speaks of replacements; own: _printed; more: the lines a table's cell
    runs on to), every (page, line, Mention) but a 'Related parts' table's. exact: some line prints this very number. told: a line
    of this part's says something of its body's width or its leads and names no package. pages: the lines of each page, where: the
    (page, line's place) of each of `every`. bare: (page, own) of this part's lines that name no package, unknown: a word on one that
    may be a maker's name for one, kin: the pages on which another part's row names its package."""

    def __init__(self, texts, mpn, diode=False):
        texts = [norm_line(t) for t in texts or ()]
        self.text = sum(map(len, texts)) >= MIN_TEXT
        self.mpn = re.sub(r"(?<=\w{5})\(.*$", "", str(mpn or "").strip())   # Toshiba's 'TLP291(GB-TP,SE': rank and reel in brackets
        self.forms, self.flat = _forms(self.mpn), _flat(self.mpn)
        self.diode, self.named, self.ordered, self.pads, self.loose = diode, False, False, False, False
        self.pages, self.where, self.bare, self.kin, self.unknown = [t.splitlines() for t in texts], [], [], set(), ""
        self.rows, self.every, self.leads, self.exact, self.told = [], [], set(), False, False
        self.taped = any(_FORMED.search(t) for t in texts)
        self.coded, self.families = defaultdict(list), defaultdict(set)
        self.strange, self.short, self.drawn, self.axial = [], set(), defaultdict(set), False
        self.pins = {_flat(m.group(1)) for t in texts for m in re.finditer(r"(?<![\w-])([A-Z][A-Z0-9/]{0,7})\s*\((?i:pins?)\s+\d", t)}      # 'SW (Pins 9, 10)'
        mine_at, self._often = [], None
        for i, t in enumerate(texts if self.text else (), 1):
            related, ordering = False, bool(_ORDERING.search(t))
            for m in _CODE_CELL.finditer(t):
                self.coded[m.group(2), m.group(1)].append((int(m.group(3)), (float(m.group(4)), float(m.group(5))), False))
            lines = t.splitlines()
            for k, line in enumerate(lines):
                related = related or bool(_RELATED.match(line))
                got = _read_line(line, diode)
                below = lines[k + 1] if got and k + 1 < len(lines) else ""       # the cell runs on: 'SOT-23' / '-5', 'TSSOP8' / 'SOT505-2'
                if _RUNS_ON.match(below):
                    got = got[:-1] + (got[-1]._replace(odd=True),)
                if _DRAWING.match(below.strip()) and len(below.split()) <= 3 and _family(got[-1].what) and (codes := _drawings(below)):
                    got = got[:-1] + (_as_drawn(got[-1], codes),)
                for m in got:
                    if _family(m.what) and len(m.what) > 3 and (m.drawn or _drawings(line)) and not (m.what[3] and m.what[3][1]):
                        self.drawn[_family(m.what), m.what[2]].add(m.drawn)
                mine = self.prints(line)
                if mine:
                    mine_at.append((i, k, line, got, self._printed(line)))
                    self.named |= not _CROSS.search(line)
                    self.ordered |= mine != "doubt" and ordering
                    own = self._printed(line)
                    self.exact |= own == 2 and not _CROSS.search(line)
                    more = self._more(lines[k + 1:k + 4]) if got else ""
                    self.rows += [(i, line, m, mine == "doubt", own, more) for m in got]
                    if not got and own and mine == "row" and (len(line.split()) > 1 or any(_ORDERING.search(x) for x in lines[max(0, k - 40):k])):
                        unknown = next((t for t in _MAKERS_NAME.findall(line) if _flat(t) not in self.flat and _flat(t) not in self._longer(line) and not _flat(t).startswith(self.flat[:4]) and not _NOT_A_NAME.match(t)), "")
                        if not self.speaks(line) or re.search(r"\s\d[\d,]{2,}\b", line) and not _ARTICLES & set(line.split()):
                            self.bare.append((i, own))
                            self.unknown = self.unknown or unknown
                    self.told |= not got and own > 0 and bool(_WIDE_WORD.search(line) or _NARROW_WORD.search(line) or _ANY_WIDTH.search(line) or
                                                              _LEADS.search(line))
                self.every += [(i, line, m) for m in got if not related]
                self.where += [(i, k)] * (0 if related else len(got))
                if got and not related and not (mine and self._printed(line)) and self.others(line) + self._longer(line) and not self.speaks(line):
                    self.kin.add(i)                    # (another part's row that names its package)
                pad = bool(_PAD_WORDS.search(line))
                self.pads |= pad
                self.loose |= pad and not any(_family(m.what) for m in got)
                self.leads |= {_number(m.group(1)) for m in _LEADS.finditer(line)}
                for m in got:
                    fam = _family(m.what) or m.what[0] == "count" and m.what[1]
                    if fam:
                        self.families[fam].add((m.code, m.pad))
                        if m.code:
                            self.coded[fam, m.code].append((m.what[2], m.what[3] if len(m.what) > 3 else None, m.pad))
        for i, k, line, got, own in mine_at:
            if (own or not self.exact) and (word := self._strange(i, k, line, got)):
                self.strange += [] if got else [(own, word)]
                self.short |= {line} if got else set()
        self.title = self._titled(texts) if self.text and self.forms else None

    def _printed(self, line):
        """2: this very number stands on the line. 1: it does with more ordering code behind it. 0: only what is left of it without
        its packing code does, or a sibling with another one."""
        got = [_flat(m.group()) for m in _TOKEN.finditer(line)]
        return 2 if self.flat in got else 1 if any(x.startswith(self.flat) for x in got) else 0

    def _strange(self, page, k, line, got):
        """The first word that nothing here explains on a row of this part's (or, in a table, in the cells its row runs on to), or "";
        also "" for a sentence, which is no row. got: the packages the row names."""
        lines, words = self.pages[page - 1], line.split()
        head = next((j for j in range(k - 1, max(-1, k - 80), -1) if _ORDERING.search(lines[j]) or _COLUMNS.match(lines[j])), None)
        table = head is not None and len(words) <= 12 and any(self._printed(w) for w in words[:3])
        if self.speaks(line) and not (re.search(r"\s\d[\d,]{2,}\b", line) or table and not _SHY & {w.lower() for w in words}) or \
                {"a", "an", "the", "is", "are", "for", "and"} & set(_PACKED.sub(" ", line).split()):
            return ""
        split = None
        if not table and len(words) <= 12:              # a heading's cells below each other: 'Device' / 'Package' / 'Shipping'
            split = next(((i, j) for j in range(k - 1, max(-1, k - 40), -1) if _HEADING_CELL.fullmatch(lines[j].strip()) for i in range(max(0, j - 5), j)
                          if all(_HEADING_CELL.fullmatch(x.strip()) for x in lines[i:j]) and _COLUMNS.match(" ".join(x.strip() for x in lines[i:j + 1]))), None)
            table = split is not None and any(self._printed(w) for w in words[:3])
        top = split[0] if table and split else next((j for j in range(max(0, (head or 0) - 12), head or 0) if _ORDERING.search(lines[j]) or _COLUMNS.match(lines[j])), head)     # (cells below each other)
        above = lines[max(0, k - 40) if top is None else top:k]
        heading = next((j for j, x in enumerate(above) if self.prints(x)), len(above)) if table else 0
        above, columns = " ".join(above), " ".join(x for x in above[:heading] if not re.search(r"(?i)\border(?:ing|able) (?:and )?(?:package )?info", x))
        marks = _MARK_BESIDE if got else _MARK if re.search(r"(?i)\b(?:mark(?:ing|ed)?|brand(?:ing)?)\b", above) else None
        if marks is _MARK and re.search(r"(?i)\b(?:package|case|outline)\b", columns):
            # the one word of a row with both columns may be the package's code. A digit and a letter that change from part to part
            # ('1B', '1E', '1F') are markings; '3L', '5L' are lead counts
            marks = _COUNTING if len({x[1] for y in lines[head:k + 60] for x in y.split() if _COUNTING.fullmatch(x)}) >= 4 else None
        odd = self._unexplained(line, got, above, marks)
        return odd if odd or got else self._strange_cell(page, k, table, above, marks)

    def _strange_cell(self, page, k, table, above, marks):
        """A text layer may print a table one cell to a line, by rows or by columns, the package before the number or behind it, under a
        heading or none: which cell is this row's is not known. So an unexplained word in any cell around the number counts, or "". The
        cells up to the next part number are looked at, all of the block's when numbers stand below each other."""
        lines = self.pages[page - 1]
        if not table and (_FIGURE.search(lines[k]) or any(_flat(w) in self.pins for w in lines[k].split()) or any(_PIN_TABLE.match(x) for x in lines[max(0, k - 4):k])):
            return ""                                  # (in a drawing, over a pin table's column)
        header, cells = self._furniture(lines[k]), []
        for step in (1, -1):
            j, n, column = k + step, 0, False
            while 0 <= j < len(lines) and n < (60 if column else 8):
                x, j = re.sub(r"[\u2020\u2021*]", "", lines[j]).strip(), j + step
                if not re.search(r"\w", x) or self.prints(x) and self._printed(x) and len(x.split()) == 1:
                    continue
                if header != self._furniture(x):       # (a page's header beside its text)
                    if header:
                        break
                    continue
                words = x.split()
                if len(words) > 14 or len(words) > 3 and self.speaks(x) or _SECTION.match(x) or _FIGURE.search(x) or x.endswith(".") and len(x) > 6 or step < 0 and _HEADING_CELL.fullmatch(x):
                    break
                if _HEADING_CELL.fullmatch(x):         # ('Package' above its own column)
                    continue
                if self._longer(x) or self._sister(x):
                    if n and not column:
                        break
                    column = True
                n += 1
                cells.append(x)
        sold = table or any(re.fullmatch(r"\W*\d[\d, ]*(?:00|50)\b.*", x) and not re.search(r"[a-z]{2}", self._text(x)) or _PACKED.search(x) for x in cells)
        marks = marks and (_MARK_CELL if marks is _MARK else marks)
        for x in cells:
            if x == str(page) and x in [y.strip() for y in lines[:TITLE] + lines[-TITLE:]]:
                continue
            got = _read_line(x, self.diode)            # its series' numbers ('SS32 THRU SS36'), the sheet's own ('29421f' of LTC2942-1), a tape's code
            x = " ".join(w for w in re.sub(r"(?i)\btape (?:type|code)\W+\w+", "", x).split() if w.upper() not in ("THRU", "THROUGH") and
                         not re.fullmatch(r"[-+]?\d+\.\d+|(?i:\d* ?ppm(?:/\W*C)?)", w) and
                         not self._sister(w) and not _flat(w).startswith(tuple(self.forms)) and
                         not (re.fullmatch(r"\d{4,}[a-z]{1,3}", w) and re.match(r"\d+", w).group() in self.flat))
            x = _PAD_WORDS.sub(" ", x) if got else x
            if re.search(r"(?i)www|\.com|^(?:rev|page|doc)", x):
                continue
            odd = self._unexplained(x, _read_line(x, self.diode), above, _MARK_CELL if got else marks)
            # (with no sign of a table a word in small letters is a title's; a name has a digit or capitals)
            if odd and (sold and len(x.split()) <= 4 or not self.speaks(x) and re.search(r"\d|[A-Z]{2}", odd)):
                return odd
        return ""

    def _furniture(self, line):
        """Does a line stand on three pages or more: a header or footer?"""
        if self._often is None:
            self._often = defaultdict(int)
            for p in self.pages:
                for x in {y.strip() for y in p[:TITLE] + p[-TITLE:]}:
                    self._often[x] += 1
        return self._often.get(line.strip(), 0) >= 3

    def _sister(self, line):
        """Is a line one number of this part's series alone ('BC846B' for BC847B)?"""
        base, got = self._base(), re.match(r"([A-Z]{2,})(\d{2,})", _flat(line))
        if base and got and len(base.group()) > 3:     # 'BC850' of BC846, 'BAS16' of SBAS16
            letters, digits = re.fullmatch(r"\d{0,2}([A-Z]+)(\d+)", base.group()).groups()
            if len(got.group(2)) == len(digits) and got.group(2)[0] == digits[0] and len(letters) > 1 and \
                    (letters.endswith(got.group(1)) or got.group(1).endswith(letters)):
                return True
        return bool(base and len(base.group()) > 3 and re.fullmatch(rf"[A-Z]{{0,4}}{re.escape(base.group()[:-1])}\d[A-Z0-9]*", _flat(line)))

    def _unexplained(self, text, got, above, marks):
        """The first word of a row (or cell) that is no number of this part's, quantity, packing, status, temperature or rating, nor a pin's
        name or a marking (marks: what one of them may look like here); or ""."""
        base, own = self._base(), self.mpn.upper() + "("
        for m in reversed(got):
            text = f"{text[:m.start]} | {text[m.end:]}"
        if (at := text.upper().find(own)) >= 0 and ")" not in text[at:]:     # Toshiba's 'TLP2361(V4-TPL,E': rank and reel
            text = f"{text[:at]} {re.sub(r'^[^ ]*', '', text[at:])}"
        text = _TOKEN.sub(lambda m: " " if _flat(m.group()).startswith(self.flat) or names_this(m.group(), self.forms) == "alone" else m.group(), text)
        for x in _DRAWING, _NOTED, _PACKED, _TEMPERATURE, _LEVEL, _RATING:
            text = x.sub(" ", text)
        text = _QUANTITY.sub(" ", _IN_A_REEL.sub(" ", text))
        if re.search(r"(?i)\breel (?:size|diameter)|\btape width", above):              # Diodes' columns: 7 or 13 inch, 8 to 24 mm
            text = re.sub(r"(?<![\w.-])(?:7|13)\s*(?:\"|in(?:ch)?)?\s+(?:8|12|16|24)\s*(?:mm)?(?![\w.-])", " ", text)
        codes, leads = {m.code for m in got}, {m.what[2] for m in got if len(m.what) > 2 and m.what[2]}
        if got:                                        # its counts, sizes and codes are read (or found unread) by _read_line
            text = re.sub(r"(?<=\d) Q[1-4]\s*\Z", "", text)                               # the quarter pin 1 has on TI's reels
            text = re.sub(r"(?<![\w-])(?:[A-Z]{1,2}-(\d{1,3})(?:-\d)?|[ML](\d{1,2})\.\d{2,3}[A-Z]?)(?![\w.-])",      # ADI's and Renesas' drawings
                          lambda x: " " if int(x.group(1) or x.group(2)) in leads else x.group(), text)
            text = re.sub(r"(?<![\w.])\d{1,3}(?:\.\d+)?(?:\s*mm)?(?![\w.])", " ", _BODY.sub(" ", text))
        for t in re.split(r"[\s,;:|()\[\]\"*\u2022\u00ae\u2122]+", text):
            t = t.strip("-/.+#=&")
            f = _flat(t)
            if not f or t != "TO" and (t.lower() in _ROW_SAYS or all(x.lower() in _ROW_SAYS for x in re.split(r"[/&-]", t))) or \
                    t in codes or len(f) >= 3 and (f in self.flat or self.flat in f or f in self.forms) or self._longer(t) or f in self.pins or \
                    base and len(base.group()) > 4 and re.fullmatch(rf"{re.escape(base.group()[:-1])}\d[A-Z]*", f):      # (its sisters in a title)
                continue
            if t.lower() == "axial":                   # the shape of a diode on wires: no other land than one of those has it
                self.axial = True
                continue
            if marks and marks.fullmatch(t):
                marks = None
                continue
            return t
        return ""

    def _base(self):
        return re.match(r"\d{0,2}[A-Z]+\d+", self.flat)

    def _longer(self, line):
        """The numbers on a line that share this one's first letters and digits: its siblings' ('MMBT2907A-7' for MMBT2907AMC-7)."""
        base = self._base()
        return [x for x in (_flat(m.group()) for m in _TOKEN.finditer(line)) if base and len(base.group()) > 3 and
                x.startswith(base.group()) and not x.startswith(self.flat)]

    def _text(self, line):
        """A line without the packages it names, its part numbers and any other token with a digit, and how it is packed."""
        for m in reversed(_read_line(line, self.diode)):
            line = f"{line[:m.start]} 0 {line[m.end:]}"
        line = _PACKED.sub(" ", line)
        return re.sub(r"(?<![\w])[A-Za-z]*\d[^\s,;:()|]*|(?<=\w)[&]\w+|(?i:n/a)", " ", _TOKEN.sub(lambda m: " " if re.search(r"\d", m.group()) else m.group(), line))

    def speaks(self, line, three=True):
        """Is a line a sentence, or about another component, and no row of a table? A word in small letters that no row has, or one that
        says no or names something beside the part. three: this part is a transistor or diode itself."""
        three = three or self.diode
        text = self._text(line)
        words = [w for x in _ANY_WORD.findall(text) for w in ([x] if x.lower() in _ROW_WORDS else re.split(r"[/-]", x)) if len(w) > 1]
        low = {w.lower() for w in words}
        if low & ((_SHY - {"no"}) | {"an", "the", "is", "are", "for", "and", "from", "only", "also"}) or not three and low & _PARTS or \
                re.search(r"(?<![\w-])(?:a|IN A)(?![\w-])", text):               # (a marking may be 'A', 'AS' or 'NO')
            return True
        ahead = [line[:m.start] for m in _read_line(line, self.diode)]
        if any(re.search(r"(?i)\bno\W{1,3}\Z", x) or not three and _DESIGNATOR.search(x) for x in ahead):
            return True
        return any(re.search(r"[a-z]{2}", w) and w.lower() not in _ROW_WORDS for w in words)

    def _foreign(self, line):
        """Does a line print another part's number, 'Si3456' included?"""
        bare = line
        for m in reversed(_read_line(line, self.diode)):
            bare = f"{bare[:m.start]} {bare[m.end:]}"
        return bool(self.others(line)) or any(_flat(x)[:4] != self.flat[:4] for x in _NUMBER.findall(bare))

    def about_this(self, k, m, three):
        """Does the text name the package of self.every[k] as this part's: by a label or a feature every word of which is known, or a
        sentence that says this part comes in it? The lines a sentence runs over are read together."""
        three = three or self.diode
        page, at = self.where[k]
        lines = self.pages[page - 1]
        line = lines[at]
        if self._foreign(line) or _CROSS.search(line):
            return False
        before, i = "", at - 1
        while i >= 0 and at - i <= 4 and not _BULLET.match(lines[i + 1]):
            up = lines[i].strip()
            here = lines[i + 1].strip()
            if up and not (_GOES_ON.search(up) or here[:1].islower() and not up.endswith((".", ":")) and not _BULLET.match(here)):
                break
            before, i = f"{up} {before}", i - 1
        start = len(before) + m.start
        text, end = before + line, len(before) + m.end
        for nxt in lines[at + 1:at + 3]:
            if not nxt.strip()[:1].islower() or text.rstrip().endswith((".", ":")) or re.match(r"\s*n [A-Z0-9]", nxt):
                break
            text = f"{text.rstrip()} {nxt.strip()}"
        cut = max((x.end() for x in re.finditer(r"[.;]\s+(?=[A-Z])", text[:start])), default=0)
        stop = re.search(r"[.;](?:\s|\Z)", text[end:])
        said = text[cut:end + stop.start() if stop else len(text)]
        words = [w.lower() for w in _ANY_WORD.findall(self._text(said))]
        words = [y for w in words for y in ([w] if w in _LABEL_WORDS or w in _SHY else re.split(r"[/-]", w)) if len(y) > 1 and y != str(m.code or "").lower()]
        up = lines[max(0, at - 3):at]
        near = [w.lower() for x in up for w in _ANY_WORD.findall(x)]
        head = {w.lower() for x in up if len(x.split()) <= 6 for w in _ANY_WORD.findall(x)}     # a heading or a table's cells
        first, _, rest = said.strip().partition(" ")   # (a title may break before its 'in', or right behind the number)
        title = (len(before.split()) < 2 or line.lstrip().startswith("in ")) and any(f in _flat(first) for f in self.forms) and \
            _TITLE_IN.match(" " + rest)
        if title and not three and set(words[1:]) & _PARTS:            # 'ABC123 pass transistor in a': a figure's
            return False
        shy = set(words) & (_SHY - {"with", "recommended", "non"}) or not (three or title) and set(words) & _PARTS or _DESIGNATOR.search(said)
        if shy or not three and head & _PARTS or any(_ADVICE.search(x) for x in up):
            return False
        if title:
            return "title"
        if all(w in _LABEL_WORDS for w in words):
            return True
        said = _BULLET.sub("", said)
        for f in sorted((self.mpn, *re.findall(r"(?<!\w)[A-Z]{2,}\d\w*", said)), key=len, reverse=True):
            if f and self.flat.startswith(_flat(f)):
                said = re.sub(rf"(?<!\w){re.escape(f)}\S*", "device", said, flags=re.I)
        ahead = set(near) | {w.lower() for w in _ANY_WORD.findall(text[:cut])}      # 'It is available in': what is?
        if ahead & {"external", "companion", "recommended"} or not three and ahead & _PARTS or \
                any(self._foreign(x) for x in (*lines[max(0, at - 2):at], text[:cut])):
            return False
        got = _COMES.match(said)                       # what follows 'in' up to the name: its own words, at most a few
        lead = said[got.end():max(got.end(), len(said) - (len(text[start:]) if not stop else end + stop.start() - start))] if got else ""
        return bool(got) and len(lead.split()) <= 8 and not set(re.findall(r"[a-z]+", lead.lower())) & {"which", "that", "when", "where", "to", "by"}

    def hidden(self, want):
        """A package this sheet tells of in words that no table has, or '': balls, a chip-scale or wafer-level package or a bare die (a
        land of balls is one), and a lead count that is not the land's beside 'package' with no name."""
        pins = set(want["pins"]) | {int(x) for o in want["own"] if o[:3] in ("SOT", "SC7", "TSO") for x in re.findall(r"-(\d)\Z", o)}
        pins |= {n - 1 for n in pins} if want["ep"] else set()
        for lines in self.pages:
            for k, line in enumerate(lines):
                if not re.search(r"(?i)scale|level|di[ec]e?\b|wafer|flip|size|ball|bump|package", line) or len(line) > LINE:
                    continue
                near = [_family(m.what) for x in lines[max(0, k - 1):k + 2] for m in _read_line(x, self.diode)]
                if want["kind"] != "BGA" and not any(f and _outline(f) in ("BGA", "NL") for f in near) and \
                        (x := _NAMELESS.search(line) or _BUMPS.search(line)):
                    return x.group()
                text = line if re.search(r"(?i)packages?\W*\Z", line) else " ".join(lines[k:k + 2])
                for x in _COUNTED_PACKAGE.finditer(text):
                    if x.start() < len(line) and pins and _number(x.group(1)) not in pins and not _read_line(x.group(), self.diode):
                        return x.group()
        return ""

    def _more(self, lines):
        """What the lines below a row add to it: up to the next that prints a part number or names a package."""
        out = []
        for ln in lines:
            if len(ln) > LINE or self.prints(ln) or _read_line(ln, self.diode) or self.others(ln):
                break
            out.append(ln)
        return " ".join(out)

    def also(self, m):
        """[(lead count, body, pad)] the sheet gives for the same family word with the same maker's code; [] without a code."""
        fam = _family(m.what) or m.what[0] == "count" and m.what[1]
        return self.coded.get((fam, m.code), []) if m.code and fam else []

    def padded(self, m):
        """May the package of a mention that says nothing of a pad have one? The same family word has one elsewhere (Linear calls
        its MS and its MSE package both '16-Lead Plastic MSOP'), under no other code than its own; or the sheet speaks of a
        pad and names no other family that has one."""
        fam = _family(m.what)
        if any(p and not (c and m.code and c != m.code) for c, p in self.families[fam]):
            return True
        return self.loose and not any(f != fam and (_outline(f) == "NL" or any(p for _, p in v)) for f, v in self.families.items())

    def prints(self, line):
        """How a line prints this part number: 'row' (itself, or with more ordering code), 'doubt' when another part's number (or
        a longer one that begins with it: BC846 and BC846W) stands on it too or it speaks of replacements, or None."""
        up = line.upper()
        if not any(f[:3] in up for f in self.forms):
            return None
        if len(line) > LINE:
            return "doubt" if self.mpn.upper() in up else None
        got = names_this(line, self.forms)
        if got != "alone" and self.mpn.upper() in up:
            longer = [x for x in (m.group() for m in _TOKEN.finditer(line)) if _flat(x).startswith(self.flat) and _flat(x) != self.flat]
            mine = [_continues(x, self.mpn, line) for x in longer]
            got = "alone" if mine and all(mine) else got or any(mine) and "beside" or None
        if not got:
            return None
        return "doubt" if got == "beside" or _CROSS.search(line) or self.others(line) else "row"

    def others(self, line):
        """The other parts' numbers a line prints. A number that stands in this one is none, its last letters apart: a base number,
        the marking 'MV324I' on LMV324IPWR's row."""
        from .pin_text import _part_numbers
        out, known = [], [m[:2] for m in _read_line(line, self.diode)]
        for a, b, t in _part_numbers(line):
            if any(x < b and a < y for x, y in known):
                continue
            stem = re.sub(r"[A-Z]+\Z", "", t)
            if len(t) >= 4 and not _NO_PART.match(t) and not (len(stem) >= 4 and stem in self.flat) and not _flat(t).startswith(self.flat) \
                    and _flat(t) not in self.forms and not any(_flat(line[a:]).startswith(f) for f in self.forms):
                out.append((a, t))
        return out

    def _titled(self, texts):
        """Is the sheet this part's by its title (the first line with a part number at the top of its first pages)? None when no part
        number stands there. A series ('BAT160', 'SS32 THRU SS36') is this part's when its number differs in the last digit."""
        from .pin_text import _part_numbers
        base = re.match(r"\d{0,2}[A-Z]+\d+", self.flat)
        base = base.group() if base else self.flat
        for t in texts[:3]:
            for line in [x for x in t.splitlines() if x.strip()][:TITLE]:
                if _CROSS.search(line):
                    continue
                kin = [(a, x) for a, x in self.others(line) if len(base) > 3 and re.match(r"\d{0,2}[A-Z]+\d+", x).group()[:-1] == base[:-1]]
                if kin or self.mpn.upper() in line.upper() or base in line.upper() or \
                        any(len(x) >= 4 and self.flat.startswith(x) for _, _, x in _part_numbers(line)):
                    return True
                if self.others(line):
                    return False
        return None


def verdict(sheet, want, whole=True, three=False, facts=None):
    """(True, how) when the PDF's text gives this part number the package `want` (land_shape, read_shape), else (False, why).
    facts: the ordering table's own cells for this part (ds_route.ordering_facts)."""
    if not want or not (want["kind"] or want["own"]):
        return False, "the land's package has no name a text could tell apart from the others of its kind"
    if not sheet.text:
        return False, "the PDF has no text to read"
    three = three and not sheet.leads - {1, 2, 3} and \
        not any(m.what[0] == "count" and m.what[2] not in (None, 3) for _, _, m in sheet.every)
    say = lambda got: ", ".join(sorted({_say(m.what) for m in got})[:4])
    # the lines that print this very number count alone; the lines of a longer one (more ordering code behind it) then only speak
    # against the land. Those of the number without its packing code, or of a sibling, are read when there is no other, and
    # confirm nothing when the sheet prints this number somewhere else
    talk = {ln for _, ln, *_ in sheet.rows if sheet.speaks(ln, three)}
    plain = lambda ln, m: m._replace(unread=m.unread or True) if ln in sheet.short else m       # (nothing is filled in for such a row)
    said = [(*x, judge(plain(x[1], x[2]), want, sheet, three)) for x in sheet.rows]
    odd = max((own for own, _ in sheet.strange), default=-1)
    said = [x for x in said if not (x[1] in talk and x[-1] == "yes")]      # a sentence is no row: it only speaks against the land
    top = max((own for *_, own, _, _ in said), default=0)
    rows = []
    for p, ln, m, doubt, own, more, x in said:
        if own < top and not (own and x == "no"):
            continue
        shaped = x == "yes" and (_formed(want, ln, more, sheet) or not own and want["own"] == ["TO92-3"] and
                                not sheet.flat.endswith("BU"))     # (a sibling's leads; BU: bulk)
        rows.append((p, ln, m._replace(odd=True) if shaped else m, "open" if x == "yes" and (doubt or shaped or own < odd or not own and sheet.exact) else x))
    if facts and facts.get("package"):
        ln = f"{facts.get('part')} {facts['package']} ({facts.get('code') or '-'}) | {facts['pins']}"
        own = sheet._printed(ln)
        if sheet.prints(ln) == "row" and own >= top and (own or not sheet.exact) and not _formed(want, ln, "", sheet):
            rows += [(facts["page"], ln, m, judge(m, want, sheet, three)) for m in _read_line(ln, sheet.diode)]
    if not sheet.named and not rows:
        return False, "the PDF does not print this part number"
    if no := [x[2] for x in rows if x[3] == "no"]:
        return False, f"the PDF names {say(no)} on a line with this part number"
    yes = next((x for x in rows if x[3] == "yes"), None)      # (another line may name the family alone: 'SOT-23' in TI's reel table)
    if yes and not any(x[2].odd for x in rows):
        return True, f"page {yes[0]} lists it with that package ({' '.join(yes[1].split())[:WHERE]!r})"
    if rows:
        return False, f"the PDF's {say(x[2] for x in rows)} on a line with this part number does not say plainly which package or size it is"
    if not whole:
        return False, "only a part of this long PDF was read, and no line of it names the part's package"
    if sheet.title is False or not sheet.title and not sheet.ordered:
        return False, "the PDF prints this part number, but neither its title nor an ordering table says the sheet is this part's"
    every = [(p, ln, m, judge(m, want, sheet, three)) for p, ln, m in sheet.every]
    if not every:
        return False, "the PDF names no package"
    if no := [x[2] for x in every if x[3] == "no"]:
        return False, f"the PDF names {say(no)} and does not say which package this part has"
    if x := sheet.hidden(want):
        return False, f"the PDF also tells of a package in words no list knows ({' '.join(x.split())!r})"
    if sheet.axial and not any("_Horizontal" in o for o in want["own"]):
        return False, "a line with this part number says its leads are axial"
    if sheet.strange:
        return False, f"a line with this part number says {sheet.strange[0][1]!r}, which may be a package no list knows"
    if sheet.unknown and not any(o for *_, o, _ in sheet.rows):
        return False, f"a line with this part number says {sheet.unknown}, which may be a package no list knows"
    own = max((o for _, o in sheet.bare), default=0)
    if any(p in sheet.kin for p, o in sheet.bare if o == own) and not any(o for _, ln, _, _, o, _ in sheet.rows if ln not in talk):
        return False, "the PDF gives other parts' rows a package and this part's none that is known here"
    if sheet.told or want["own"] and want["own"][0] in _HOLES and any(_formed(want, ln, "", sheet) for _, ln, _, x in every if x == "yes"):
        return False, "the PDF says something of this part's body or leads that names no package known here"
    told = [(x, sheet.about_this(k, x[2], three)) for k, x in enumerate(every) if x[3] == "yes" and not _CROSS.search(x[1])]
    short = lambda t: bool(_SAYS.search(t)) or len(re.findall(r"\w+", t)) <= 4
    yes = [x for x, how in told if how == "title" or how and short(x[1])]
    if not yes:
        return False, f"the PDF's {say(x[2] for x in every)} does not say plainly which package or size this part has"
    if yes[0][0] > 1 and len({x[0] for x, how in told if x in yes or short(x[1])}) == 1:
        return False, f"the PDF names {say(x[2] for x in yes)} on page {yes[0][0]} only, which need not be this part's package"
    return True, f"it prints this part number and names this package only (page {yes[0][0]})"


def _formed(want, line, more, sheet):
    """May the leads of a part in a through-hole outline be formed, so that its holes are not the land's? The row (or the lines its
    cells run on to) says so; or of a TO-92 the sheet speaks of tape, the part number has a packing code, and the row does not say
    that this one is sold loose, on straight leads."""
    bent = _HOLES.get(want["own"][0]) if len(want["own"]) == 1 else None
    if not bent:
        return False
    if bent.search(line) or bent.search(more) or _BENT.search(line):
        return True
    return bent is _FORMED and (sheet.taped or len(sheet.forms) > 1) and not _BULK.search(f"{line} {more}")


def confirms(texts, mpn, built, diode=False, whole=True, three=False):
    """verdict() for a KiCad land, on the text of the PDF's pages (whole: all of them). diode: read the diode package names (SMA,
    SMB ...). three: the part is a transistor or diode, where a bare 'SOT-23' is the three-lead package unless the text counts
    other leads."""
    return verdict(Sheet(texts, mpn, diode or built.startswith("D_")), land_shape(built), whole, three)


def confirms_read(texts, mpn, shape, whole=True, facts=None, diode=False, three=False):
    """verdict() for the package a datasheet read found (read_shape)."""
    if not shape or not (shape.get("kind") or shape.get("own")):
        return False, "the read gives its package no name to look for"
    return verdict(Sheet(texts, mpn, diode or any(o.startswith("D_") for o in shape["own"])), shape, whole, three, facts)


def _say(w):
    return f"{_family(w) or w[1]}{f'-{w[2]}' if len(w) > 2 and w[2] else ''}"


def names_read(texts, shape):
    """Do a part search's own package fields (texts), or the package a part number's code stands for, name the package the read
    found? True, False when one names another, None when they do not say. One listing's fields are of one package: a pad that one
    names counts for the others. A name whose size is left open is read as everywhere else (stdparts.ic_package: one land of
    that name and width at its usual pitch)."""
    from . import stdparts as SP
    got, pad = [], any(_PAD_WORDS.search(norm_line(t)) for t in texts)
    for t in texts:
        js = [judge(m._replace(odd=False, pad=m.pad or pad), shape) for m in _read_line(norm_line(t)[:LINE], True)]
        usual = land_shape(SP.ic_package(t)[0] or "") if js == ["open"] else None
        if usual and usual["kind"] == shape["kind"] and usual["ep"] == shape["ep"] and shape["body"] and \
                all(abs(x - y) <= 0.25 for x, y in zip(sorted(usual["body"]), sorted(shape["body"]))):
            js = ["yes"]
        if js:
            got.append("yes" if "yes" in js else "open" if "open" in js else "no")
    return False if "no" in got else True if "yes" in got else None
