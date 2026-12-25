"""Standard parts without Claude: when the package is fully set by standard data, build the footprint (and, for the
part kinds whose pinout is standard, the symbol) offline and deterministically. The librarian's `standard` source.

    ecadlib stdparts resolve "SOIC-8 3.9x4.9mm" | "0603" --kind R | --mpn GRM188R71H104KA93D --kind C   what would be built, and why
    ecadlib stdparts list [PATTERN]                    the packages the table knows
    ecadlib stdparts bench [--kicad DIR] [--fixture F] every table entry against KiCad's official footprint
    ecadlib stdparts coverage BOM [BOM ...]            how many BOM lines this source resolves (no network)

Footprints come only from package_specs/standard.json.gz: 664 packages, each with its KiCad name and library. Their
dimensions are the KiCad footprint generator's size definitions (JEDEC / IPC-SM-782 / manufacturer package drawings,
built here with footprint_gen's IPC-7351B equations) or, for the packages KiCad draws by hand (SOD, SMA/SMB/SMC, MELF,
SOT-223, SOT-89, SC-82AB, SOD-882, PowerDI-123, DO-15, DO-34, DO-35, DO-41, DO-201AD, DPAK/D2PAK, TO-220, TO-92), the published recommended land as a pad table. Every entry was built and
compared with kicad-footprints (pads and courtyard within footprint_bench tolerances) before it went into the table;
`bench` repeats that check. The plain DIP (2.54 mm pitch; 7.62, 10.16 and 15.24 mm rows), SOT-553, SOT-23-8 / TSOT-23-8
and the 44-lead 400 mil TSOP-II are pad tables of KiCad's own land too (its generator draws them from sizes
footprint_gen has no family for).

What resolves (first match wins; footprint text = the BOM footprint, the KiCad footprint name, a KiCad symbol's
Footprint property; then the description and value; then the MPN):
  exact KiCad name     "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "SOT-23-5", "R_0603_1608Metric" (library prefix optional)
  chip passives        R / C / L / LED / D / fuse by the part's kind and a size code: imperial 01005..2512 ("0603",
                       "C0805", "0603 (1608)"), metric with a marker ("1608Metric", "1608M"), IPC names (RESC1608X55N),
                       or the MPN (Yageo RC/CC, Murata GRM/GCM/GJM/LQG/LQM/LQW/BLM, Samsung CL, KEMET C....C, TDK C<metric>,
                       Panasonic ERJ-, Vishay CRCW/TNPW, Stackpole RMCF, Bourns CR, KOA RK73, Uni-Royal). Two different
                       sizes from two places (footprint 0603, MPN GRM21 = 0805) is a conflict: nothing is built.
  named packages       SOT-23/-5/-6, SOT-323/353/363, SOT-523, SOT-89, SOD-123(F)/323(F)/523/923/128, SMA/SMB/SMC/SMF
                       (DO-214), SOD-882, PowerDI-123, MicroMELF/MiniMELF/MELF, DO-15/DO-34/DO-35/DO-41/DO-201AD (axial), SC-82AB, DPAK/D2PAK (TO-252/263), TO-220 (vertical), TO-92 (inline), and
                       SOIC/SO/TSSOP/MSOP/SSOP/QSOP/QFN/DFN/SON/QFP families from the name (pins, body, pitch, exposed pad,
                       KiCad or LCSC style "QFN-32_L5.0-W5.0-P0.50-EP3.5"). The name must give the body: a bare
                       family name (SOIC-8, SO-14, TSSOP-20, SOIC-16W) never resolves, because several bodies share it;
                       write e.g. "SOIC-8 3.9x4.9mm" or "SO-8 150mil". MSOP-8 (3x3 mm, 0.65 mm, JEDEC MO-187-AA) is the
                       one exception. SOIC/SO without a pitch is 1.27 mm; QFP without "EP" has no exposed pad.
  another KiCad land  a KiCad footprint name the table does not hold (package_specs/kicad_footprint_names.txt.gz:
                       'R_Array_Convex_4x0603', 'TO-92_Wide', 'SO-8_3.9x4.9mm_P1.27mm') builds nothing, and so does a
                       footprint field whose size code sits inside a part number ('SRR1210A', '43045-1210') or that
                       names a multi-pad part ('LED RGB 1210'): its land is not the table's for that size or package.
  ambiguous -> nothing: a name that fits two different footprints (QFN-16 without a body size, LQFP-64 without body and
                       pitch, "SOT-23-3", which KiCad uses for the 1.6 mm MO-178 body and distributors for TO-236,
                       bare "SOT-223" / TSOT-23 / SC-70 / SC-75 / SOT-26 (tab numbering or body differ by vendor),
                       power packages (PowerPAK, LFPAK, SO-8FL ...), TO-220 marked horizontal, a diode in a TO/DPAK
                       package, "SMA" on a part that is not a diode); the next source tries. Uniqueness is judged
                       against every generic name in KiCad's library, not only this table. A description is weaker
                       evidence than a footprint field: there no defaults apply (not even MSOP-8 or the SOIC pitch),
                       and a bare family (SOT-23, TO-220 ...) only counts for transistors and diodes.

Symbols (only when the pinout is standard for the part): R, C, C_Polarized, L, LED and diodes (2-pin packages: pin 1
cathode, as KiCad's footprints), and these MPN families: SOT-23 BJTs (MMBT39xx/2222/2907/4401/4403/5401/5551/A42/A92,
BC807/817/846-860, S8050/S8550: 1=B 2=E 3=C), SOT-23 MOSFETs (2N7002, BSS138/123/84, AO34xx, SI230x, DMG230x,
IRLML: 1=G 2=S 3=D), TO-92 2N39xx/2N2222A/2N440x/2N5401/5551 (E B C), BC327/337/546-558 (C B E), 2N7000 (S G D),
BS170 (D G S), 1117-type LDOs (AMS1117, LM1117, LD1117S ...) in SOT-223-3_TabPin2 (1=GND/ADJ 2=VOUT 3=VIN,
tab = 2), 78xx/79xx and LM317 in TO-220, 78Lxx in TO-92/SOT-89. Other parts get the footprint only and the symbol comes from the next source.
The librarian records `source: standard:<Lib>:<Name>` (footprint) and `standard:<symbol kind>`; it tries this
source after kicad and easyeda and before datasheet, and never replaces a symbol or footprint an earlier source or
the user's own library already filled."""
import argparse, functools, gzip, json, math, os, re, sys, unicodedata
from pathlib import Path

from . import footprint_gen as F
from .part_words import REMARKS

TABLE = Path(__file__).with_name("package_specs") / "standard.json.gz"
KICAD_NAMES = Path(__file__).with_name("package_specs") / "kicad_footprint_names.txt.gz"   # every kicad-footprints name
IMPERIAL = ("01005", "0201", "0402", "0603", "0805", "1008", "1206", "1210", "1806", "1812", "1825", "2010", "2220",
            "2225", "2512", "2816", "2920", "3640", "4020")
METRIC = {"0402": "01005", "0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805", "2520": "1008", "3216": "1206",
          "3225": "1210", "4516": "1806", "4532": "1812", "4564": "1825", "5025": "2010", "5750": "2220", "5763": "2225",
          "6332": "2512", "7142": "2816", "7451": "2920", "9116": "3640", "9110": "3640", "10251": "4020"}
# 3640: KiCad's C_3640_9110Metric (9.1 x 10 mm); '9116' kept as read before. IMP2MET names it 9110 (the later key)
IMP2MET = {v: k for k, v in METRIC.items()}
CHIP_PREFIX = {"R": "R", "C": "C", "L": "L", "LED": "LED", "D": "D", "F": "Fuse"}
# named packages: normalised text (upper case, no spaces / dashes / underscores) -> table name; diode-only ones need a diode
ALIASES = {
    "SOT23": "SOT-23", "TO236": "SOT-23", "TO236AB": "SOT-23",
    "SOT235": "SOT-23-5", "SOT25": "SOT-23-5", "SOT753": "SOT-23-5",
    "SOT236": "SOT-23-6", "SOT26": None,          # SOT-26 is also sold as SC-74 (1.5 mm body)
    "TSOT235": "TSOT-23-5", "TSOT236": "TSOT-23-6", "TSOT23": None,
    "SOT238": "SOT-23-8", "TSOT238": "TSOT-23-8",    # JEDEC MO-178 BA / MO-193 BA: KiCad draws both with the same copper
    "SOT553": "SOT-553",                              # JEDEC MO-293 (TI DRL-5). SOT-563 / SOT-666 are not in the table
    "SOT323": "SOT-323_SC-70", "SC70": None, "SC703": "SOT-323_SC-70",
    "SOT353": "SOT-353_SC-70-5", "SC705": "SOT-353_SC-70-5", "SC88A": "SOT-353_SC-70-5",
    "SOT363": "SOT-363_SC-70-6", "SC706": "SOT-363_SC-70-6", "SC88": "SOT-363_SC-70-6",
    "SOT523": "SOT-523", "SC75": None, "SOT883": "SOT-883",                # SC-75 is SOT-416 or SOT-523
    "SOT223": None, "SOT2233": None, "TO261": None, "TO261AA": None,      # tab = pin 2 or pin 4: the part decides
    "SOT89": "SOT-89-3", "SOT893": "SOT-89-3", "TO243": "SOT-89-3", "TO243AA": "SOT-89-3",
    "DPAK": "TO-252-2", "TO252": "TO-252-2", "TO252AA": "TO-252-2", "TO2522": "TO-252-2", "TO2525": None,
    "D2PAK": "TO-263-2", "TO263": "TO-263-2", "TO263AB": "TO-263-2", "TO2632": "TO-263-2", "TO2635": None,     # 5-lead: KiCad counts 4 or 5
    "TO220": "TO-220-3_Vertical", "TO2203": "TO-220-3_Vertical", "TO220AB": "TO-220-3_Vertical",
    "TO92": "TO-92_Inline", "TO923": "TO-92_Inline", "TO92A": None,
    "SC82AB": "SC-82AB",                          # 4 leads, 2 x 2.1 mm body (SOT-343 is a different land)
    "SC74": "SC-74-6_1.55x2.9mm_P0.95mm", "SC746": "SC-74-6_1.55x2.9mm_P0.95mm",   # JEITA SC-74 = Nexperia SOT457
    "SOT457": "SC-74-6_1.55x2.9mm_P0.95mm",
    "SOT669": "LFPAK56",                          # Nexperia's outline code: one land (KiCad's LFPAK56 is drawn from it).
}                                                 # The word LFPAK itself stays a family of several lands (POWER_PKG)
DIODE_ALIASES = {
    # JEITA SC-90 is the flat-lead SOD-323F (SC-76 is the gull-wing SOD-323)
    "SOD123": "D_SOD-123", "SOD123F": "D_SOD-123F", "SOD323": "D_SOD-323", "SC76": "D_SOD-323", "SC90": "D_SOD-323F",
    "SOD323F": "D_SOD-323F", "SOD523": "D_SOD-523", "SC79": "D_SOD-523", "SOD923": "D_SOD-923", "SOD128": "D_SOD-128",
    "SMA": "D_SMA", "DO214AC": "D_SMA", "SMB": "D_SMB", "DO214AA": "D_SMB", "SMC": "D_SMC", "DO214AB": "D_SMC",
    "SMF": "D_SMF", "DO219AB": "D_SMF", "MINIMELF": "D_MiniMELF", "SOD80": "D_MiniMELF", "LL34": "D_MiniMELF",
    "MELF": "D_MELF", "DO213AB": "D_MELF", "LL41": "D_MELF",
    "DO41": "D_DO-41_SOD81_P10.16mm_Horizontal", "DO204AL": "D_DO-41_SOD81_P10.16mm_Horizontal",
    "SOD81": "D_DO-41_SOD81_P10.16mm_Horizontal",       # axial, laid flat with KiCad's 10.16 mm lead bend
    "DO201AD": "D_DO-201AD_P15.24mm_Horizontal", "DO201": "D_DO-201AD_P15.24mm_Horizontal",   # 15.24 mm bend
    # DO-27 / DO-201AA: the DO-201AD body (9.5 x 5.3 mm) and its 1.2 - 1.3 mm lead (onsemi case 267-05). KiCad's own
    # D_DO-27 land has a 1.2 mm hole, which that lead does not enter, so its DO-201AD land (1.6 mm hole) is built
    "DO27": "D_DO-201AD_P15.24mm_Horizontal", "DO201AA": "D_DO-201AD_P15.24mm_Horizontal",
    "DO34": "D_DO-34_SOD68_P7.62mm_Horizontal", "DO204AG": "D_DO-34_SOD68_P7.62mm_Horizontal",   # axial glass, laid
    "SOD68": "D_DO-34_SOD68_P7.62mm_Horizontal",        # flat with KiCad's 7.62 mm bend (KTY83 2026-10-25: NXP prints
    "DO35": "D_DO-35_SOD27_P7.62mm_Horizontal", "DO204AH": "D_DO-35_SOD27_P7.62mm_Horizontal",   # no hole or bend)
    "SOD27": "D_DO-35_SOD27_P7.62mm_Horizontal",
    # DO-15 (JEDEC DO-204AC, 7.6 x 3.6 mm body): laid flat at KiCad's 12.70 mm bend, the same ~2.5 mm of straight lead
    # each side of the body as DO-41 at 10.16 mm (P6KE6.8A, 2026-11-19)
    "DO15": "D_DO-15_P12.70mm_Horizontal", "DO204AC": "D_DO-15_P12.70mm_Horizontal",
    "SOD882": "D_SOD-882",                              # Nexperia's SOD882 (DFN1006-2): KiCad's land drawn from it
    "MICROMELF": "D_MicroMELF",
}
# Diodes Incorporated's PowerDI-123 (written 'PowerDI®123', 'POWERDI 123'): one outline, two pads, the big one the
# cathode (KiCad's D_PowerDI-123, pad 1, drawn from Diodes' suggested pad layout). Other PowerDI cases are other lands.
POWERDI123 = re.compile(r"(?i)(?<![A-Z0-9])Power[ -]?DI\W{0,2}123(?![0-9])")
AMBIGUOUS = {"SOT233": "KiCad's SOT-23-3 is the 1.6 mm MO-178 body; distributors use SOT-23-3 for TO-236 SOT-23",
             "SOT223": "SOT-223: tab numbered 2 (SOT-223-3_TabPin2, regulators) or 4 (KiCad's SOT-223)",
             "SOT2233": "SOT-223: tab numbered 2 or 4", "TO261": "SOT-223: tab numbered 2 or 4", "TO261AA": "SOT-223: tab numbered 2 or 4",
             "TSOT23": "TSOT-23 without a pin count", "TO92A": "TO-92 variant", "SOT23W": "wide SOT-23",
             **{k: "KiCad has TO-252-2 and TO-252-2_TabPin1 (tab numbered 2 or 1): the part decides"
                for k in ("TO2522", "TO252", "TO252AA", "DPAK")},
             **{k: "KiCad has TO-263-2 and TO-263-2_TabPin1 (tab numbered 2 or 1): the part decides"
                for k in ("TO2632", "TO263", "TO263AB", "D2PAK")}}
# IC families from the name: generic table entries are '<FAM>-<n>[W][-1EP]_<a>x<b>mm_P<p>mm[_EP<x>x<y>mm]'
NAME_RE = re.compile(r"^(?P<fam>[A-Z]+)-(?P<pins>\d+)(?P<w>W)?(?:-(?P<ep>\d)EP)?_(?P<a>[\d.]+)x(?P<b>[\d.]+)mm"
                     r"_P(?P<p>[\d.]+)mm(?:_EP(?P<ea>[\d.]*\d)x(?P<eb>[\d.]*\d)mm)?(?P<rest>_.+)?$")
FAMILIES = ("SOIC", "SO", "SOP", "TSSOP", "HTSSOP", "MSOP", "VSSOP", "SSOP", "QSOP", "TSOP", "QFN", "VQFN", "WQFN", "UQFN",
            "TQFN", "HVQFN", "LQFN", "DFN", "TDFN", "WDFN", "UDFN", "SON", "VSON", "WSON", "USON", "LQFP", "TQFP", "QFP",
            "PQFP", "LFCSP")
NO_LEAD = {"QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN", "LQFN", "DFN", "TDFN", "WDFN", "UDFN", "SON", "VSON", "WSON", "USON", "LFCSP"}
QUAD_LEADED = {"LQFP", "TQFP", "QFP", "PQFP"}
FREE_RE = re.compile(r"(?<![A-Z0-9])(?P<fam>" + "|".join(sorted(FAMILIES, key=len, reverse=True)) +
                     r")[-_ ]?(?P<pins>\d{1,3})(?P<w>W)?(?:-(?P<ep>\d)EP)?(?![0-9A-Z])", re.I)
POWER_PKG = re.compile(r"Power ?PAK|PowerDI|PowerSO|PowerFLAT|LFPAK|DirectFET|PQFN|\bSO-?8FL|\bWDFN\d|TSDSON|SuperSO|TOLL|\bPDFN", re.I)
MIL_BODY = {"150": 3.9, "208": 5.3, "209": 5.3, "300": 7.5}
# words between underscores count too ('TO-220-3_Horizontal_TabDown': \b sees no edge at '_')
NO_GO = re.compile(r"(?<![A-Za-z])(horizontal|lying|right[- ]angle|bent)(?![a-z])", re.I)
NO_GO_TO92 = re.compile(r"(?<![A-Za-z])(wide|stagger\w*)(?![a-z])|(?<![A-Za-z0-9])W\d+(?:\.\d+)?mm", re.I)   # not inline 1.27 mm
STANDING = re.compile(r"(?<![A-Za-z])(vertical|standing|upright)(?![a-z])", re.I)   # an axial part on end: not laid flat
BEND = re.compile(r"(?<![\d.])P?(\d{1,2}(?:\.\d{1,2})?)\s?mm\b|(?<![A-Z0-9])P(\d{1,2}(?:\.\d{1,2})?)(?![\d.])", re.I)
EP_WORD = re.compile(r"exposed[ _-]?pad|thermal[ _-]?pad|(?<![A-Z0-9])\d?EP(?![A-Z])|PowerPAD|"
                     r"(?<![A-Za-z])E[ _-]?PAD(?![A-Za-z])|(?<![A-Za-z0-9])(?:PP|TP)(?![A-Za-z0-9])", re.I)
# words beside a package name that say it is another land than the plain package of that name (full review
# 2026-11-10: 'SMA FLAT' gave the standard SMA, 'TO-92 Formed Leads' the 1.27 mm inline holes): flat leads
# (SMAF, SOD-123FL), a smaller namesake (Mini SMA), leads formed or kinked to another hole pattern
OTHER_LAND = re.compile(r"(?<![A-Za-z])(flat(?:[ _-]?leads?)?|FL|mini|micro|sub|(?:pre[ -]?)?formed|kinked|"
                        r"lead[ _-]?form\w*|gull[ _-]?wing|full[ _-]?pac?k)(?![A-Za-z])", re.I)
# a lead count given beside the name: 'SOT-23 (5)', 'SOT-323 5 pins', '6 leads', '5L', '5-pin'
LEAD_COUNT = re.compile(r"\(\s*(\d{1,2})\s*\)|(?<![\d.A-Za-z])(\d{1,2})[ -]?(?:pins?|leads?|ld|L)(?![A-Za-z])", re.I)
# words in a footprint field that name a part with more pads, or another land, on a chip size code
NOT_CHIP = re.compile(r"(?<![A-Za-z])(RGB|arrays?|reverse[ _-]?mount|mouse[ _-]?bite|shunt|kelvin|common[ _-]?mode|"
                      r"choke|crystal|balun|filter|transformer|speaker|buzzer|connector|jack|header|modified)(?![a-z])", re.I)
# words in a DESCRIPTION (free text, so narrower than NOT_CHIP: 'RF choke', 'current sense' and 'EMI filter' bead are
# two-pad chips) that say the part has more than two terminals, whatever chip size its footprint column gives
_COLOUR = r"(?:red|rd|green|gr?n|blue?|yellow|ylw|yel|amber|amb|orange|org|orn|white|wht|[RGBYW])"
_HUE = r"(?:red|green|blue|yellow|amber|orange|white|emerald)"
MULTI_WORD = re.compile(
    r"(?<![A-Za-z])(RGB[WA]?|(?<!Beads, Chips & )arrays?|arr|networks?|res[ _-]?nets?|r[ _-]?(?:nets?|packs?)|common[ _-]?mode|CMC|kelvin|"
    r"balun|transformer|feed[ _-]?thr(?:ough|u)|coupled|bifilar|X2Y|quad|dual|triple|pairs?|bussed|isolated|convex|"
    r"concave|dividers?|trimmers?|trim[ _-]?pots?|potentiometers?|pot(?=[ ]\d)|addressable|common[ _-]?(?:cathode|anode)|"
    r"(?:T|pi|LC|RC|line)[ _-]?filters?|"
    r"(?:bi|tri|dual|two|three|multi|full|[2-9])[ _-]?colou?rs?(?:ed)?)(?![a-z])"
    r"|(?<![\d.A-Za-z])(?:[3-9]|three|four|five|six|eight)[ _-]?"
    r"(?:terminals?|term|pins?|pads?|leads?|elements?|res(?:istors?)?|caps?|ch(?:annels?)?|wires?)(?![a-z0-9])"
    r"|(?<![\d.A-Za-z])(?<![ -]3/)4[ _-]?T(?![a-z0-9])"   # a 4-terminal sense resistor ('5T' is an air coil's turns),
    #                                                      not the lamp size 'T-1 3/4 T/H' ('4T/SMD', '1206/4T' are)
    r"|(?<![\d.A-Za-z])[2-9][ _-]?(?:lines?|LN|circuits?|windings?|in[ _-]?1)(?![a-z0-9])"
    # 8P4R / 4R8P (pins and resistors of an array), 'x4', '4x10k', '4x100nF', '4x0603': a count of elements, where a
    # body size ('2x1.25mm') is two lengths
    r"|(?<![\dA-Za-z.])\d{1,2}[PR]\d{1,2}[RP](?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9.])x[2-9](?![\d.A-Za-z])"
    r"|(?<![\d.A-Za-z])[2-9][ ]?x[ ]?(?=\d+(?:\.\d+)?[ ]?(?:[kMR]|ohm|\u03a9|[pnu\u00b5\u03bc]F|[nu\u00b5\u03bcm]H)(?![a-z])|0[1-9]\d\d(?!\d))"
    r"|(?<![\d.])(?:0201|0402|0603|0805|1206|1210)x[2-9](?![\d.A-Za-z])"        # the count behind it, glued on: '0603X4', 'RN0402x4'
    r"|(?<![\d.A-Za-z-])[3-9]-?(?:SMD|PLCC)(?![a-z0-9])"       # DigiKey's pad count: 'LED RGB DIFFUSED 4SMD', '4PLCC'
    # two colours on one LED: 'red/green', 'GRN/RED', 'R+G', 'R/G/B' ('YLW-GRN' is one colour, yellow-green)
    rf"|(?<![A-Za-z0-9]){_COLOUR}[ ]?[/+&][ ]?{_COLOUR}(?![A-Za-z0-9])"
    # a list of them (DigiKey's 'Green, Red 572nm Green, 631nm Red LED', LCSC's 'Emerald,Red'), and red beside green or
    # blue ('LED Red Green 2V'), which is no one colour's name as 'Emerald Green' and 'orange red' are
    rf"|(?<![A-Za-z0-9])(?P<hue>{_HUE})(?:[ ]?,[ ]?|[ ]and[ ])(?!(?P=hue)){_HUE}(?![A-Za-z0-9])"
    r"|(?<![A-Za-z0-9])(?:red[ -](?:green|blue)|(?:green|blue)[ -]red)(?![A-Za-z0-9])", re.I)
# words in a description that name another land than the plain chip of the size code: an LED mounted through a hole
# in the board or shining sideways sits on its own land
DESC_LAND = re.compile(r"(?<![A-Za-z])(rev(?:erse)?[ ._-]*(?:mount\w*|mnt|gull\w*)|side[ _-]?(?:view\w*|emit\w*|look\w*|fir\w*)|"
                       r"right[ _-]?angled?|R/A)(?![a-z])", re.I)
# words that say a capacitor has a + side (tantalum, polymer, aluminium, niobium, electrolytic), in any maker's or
# distributor's wording ('CAP TANT', 'CAP ALUM POLY'); 'non-polarized' / 'unpolarized' / 'bipolar' say the opposite
# (review 2026-11-23: 'CAP TAN', '15uF/16V/TAN', 'POL', 'C-POL', EAGLE's device 'CPOL-EUC1206'; not 'tan δ', the loss)
POLAR_WORD = re.compile(r"(?<![A-Za-z])(tant(?:al\w*|cap)?|tan(?![ ]?(?:δ|d(?![a-z])|delta))|ta[ _-]?caps?|Ta|c[ _-]?pol|pol|gepolt|gold[ _-]?caps?|"
                        r"chimique|ele[ct]trol[iy]t\w*|elektrolyt\w*|elect?|elko|lytic|e[ _-]?cap|"
                        r"polymer|poly|alum(?:inum|inium)?|alu|niobium|poscap|os[ _-]?con|sp[ _-]?cap|hybrid|mno2|"
                        r"super[ _-]?cap\w*|ultra[ _-]?cap\w*|EDLC|double[ _-]?layer|polari[sz]ed|polarity)(?![a-z])"
                        r"|(?<![\d.])(?:3216|3528|6032|7343)-(?:1[0258]|2[018]|3[018]|4[03])(?![\d.])"        # a tantalum's EIA case
                        r"|\u94bd|\u7535\u89e3|\u805a\u5408\u7269", re.I)   # tantalum, electrolytic, polymer in Chinese
NOT_POLAR = re.compile(r"(?<![A-Za-z])(?:(non|un|bi)[ _-]?polar|(?:no|without)[ _-]polarity)", re.I)
_NOT_POLAR_TOKEN = re.compile(r"(?<![A-Za-z])(?:(?:non|un|bi)[ _-]?polar\w*|(?:no|without)[ _-]polarity)", re.I)   # the word whole


def multi_terminal(*texts, plain=False):
    """The words in a description that say the part has more than two terminals ('RES ARRAY 4 RES', 'common mode',
    '4-terminal', 'RGB'), or None. Such a part is never a two-pad chip land or a generic two-pin symbol. plain: the texts are
    of a resistor without a part number or with a plain chip resistor's, whose 'feedback divider top' says where it sits (a chip divider has a
    number of its own)."""
    for t in texts:
        m = MULTI_WORD.search(_no_divider(str(t or "")) if plain else str(t or ""))
        if m:
            return m.group(0).strip()
    return None


def says_polarized(*texts):
    """A capacitor's description says it has a + side. The MPN prefix list (POLAR_CAP) is only extra evidence: a
    series it does not know is still caught by what the BOM says the part is.
    Review 2026-11-23 round 3 (A4): 'non-polarized' / 'unpolarized' / 'bipolar' takes out only itself, never another
    word of the line ('Tantalum capacitor for bipolar supply' is a tantalum; a 'bipolar electrolytic' is still an
    electrolytic, no plain chip)."""
    return bool(polar_word(" ".join(str(t or "") for t in texts)))


def polar_word(text):
    """The word with which a text says the capacitor has a + side ('tantalum', 'électrolytique'), or ''."""
    m = POLAR_WORD.search(_NOT_POLAR_TOKEN.sub(" ", _no_accents(text)))
    return m.group(0).strip() if m else ""


def _no_accents(text):
    """'électrolytique', 'potenciómetro' as the word lists have them, letter for letter."""
    return "".join(c for c in unicodedata.normalize("NFD", str(text or "")) if not unicodedata.combining(c))


# words that say a capacitor is ceramic (no + side): the dielectric code or the word, in any distributor's wording
CERAMIC_WORD = re.compile(r"(?<![A-Za-z0-9])(ceramic\w*|cer|cerm|mlcc|keramik\w*|c[eé]ramique|X[5-8][RSTUVL]|Y5[UV]|Z5U|"
                          r"C0G|COG|NP0|NPO|U2J)(?![A-Za-z])", re.I)


# a film capacitor has no + side either ('CAP FILM 0.1UF', 'Polyester film capacitor', 'polypropylene', 'PPS')
FILM_WORD = re.compile(r"(?<![A-Za-z])(film|polyester|polypropylene|PPS|PET|PEN|mylar)(?![A-Za-z])", re.I)


def says_unpolarized(*texts):
    """Something positive says the capacitor has no + side: a ceramic dielectric, a film, or the words 'non-polar' /
    'unpolarized'. The evidence an unpolarized chip needs when no MLCC part-number code reads its number (review
    2026-11-23, 1.12): the absence of 'tantalum' is not evidence."""
    said = " ".join(str(t or "") for t in texts)
    return bool(CERAMIC_WORD.search(said) or FILM_WORD.search(said) or NOT_POLAR.search(said))


def cap_words(text):
    """The words of a part search's description that say what a capacitor is made of ('CER X7R', 'TANT'): the line's
    evidence for or against a + side. Its other words (a size code of the listing) are not passed on."""
    t = str(text or "")
    return " ".join(m.group(0).strip() for rx in (CERAMIC_WORD, FILM_WORD, NOT_POLAR, POLAR_WORD) for m in rx.finditer(t))


# ---- every word understood (review 2026-11-23, 1.1 / 1.3): a list of words to refuse always misses a spelling ('TAN',
# 'x4', '8P4R', 'CMC', 'bicolor'), so the test is turned round: what is left of a text once the value, tolerance,
# ratings, dielectric, size and the plain words of the kind are taken out must be nothing, or the part is held
_NUM = r"\d+(?:[.,]\d+)?"
_OHM = "ΩΩ"
_UNDERSTOOD = re.compile(
    r"(?:[+\-±~<>]*" + _NUM +                                                 # a bare number, an EIA code
    r"|[+\-±~<>]*" + _NUM + r"%"                                              # tolerance
    r"|" + _NUM + r"(?:[kmgre]|meg|[kmgµμu]?(?:ohms?|om|[" + _OHM + r"]|r))|\d*[rkme]\d+(?:ohms?|[" + _OHM + r"])?"   # resistance: 10k, 4k7, 0R1, 10kΩ, 4k7Ω
    r"|" + _NUM + r"(?:[pnuµμm]fd?|[pnuµμ]|f)|\d+[pnuµμ]\d+"                      # capacitance: 100nF, 4u7, 10u
    r"|" + _NUM + r"[pnuµμm]?h"                                                    # inductance
    r"|[+\-±≥>]*" + _NUM + r"[mk]?v(?:dc|ac|rms|olts?)?|\d+v\d+"                # voltage rating: 50V, 6V3
    r"|" + _NUM + r"[mk]?w(?:atts?)?"                                              # power rating: 100mW, 1/10W
    r"|[+\-±]*" + _NUM + r"°c?|°c|[+\-±]*\d{2,3}c"            # temperature
    r"|[+\-±]*(?:" + _NUM + r")?ppm(?:°?[ck])?"                          # temperature coefficient
    r"|X[5-8][RSTUVL]|Y5[UV]|Z5U|C0G|COG|NP0|NPO|U2J"                             # dielectric
    # body 1.6x0.8, 2x1.25mm: lengths (a decimal point or 'mm'); '0603x4', '4x10k' are counts, never understood
    r"|(?=[^.]*(?:\.|mm))" + _NUM + r"(?:mm)?[x×*]" + _NUM + r"(?:mm)?(?:[x×*]" + _NUM + r"(?:mm)?)?"
    r"|[hltwp]?=?" + _NUM + r"(?:mm|mil)"
    r"|(?:RES|CAP|IND|LED|DIO|FUS)C\d{4}X\d+[A-Z]?)", re.I)                        # IPC-7351 name
_UNDERSTOOD_RATED = re.compile(_NUM + r"(?:[mµμu]?a|[kmg]?hz)", re.I)             # a bead's / fuse's / LED's rating
_SIZE_TOKEN = re.compile(r"(R|C|CP|L|D|F|FB|LED|RES|CAP|IND|FUSE|SMD|SMT|SM|RC|CC|CR|MLCC|CHIP|EIA)?(\d{4,5})(?:M|Metric)?",
                         re.I)                                                     # (the chip words chip_size reads glued)
# review 2026-11-23 round 3 (A1): the prefix glued to a size code names a kind of part ('CP1206' a polarized capacitor,
# 'LED1206', 'R0603'). On a line of another kind the code is not understood: the line contradicts itself
_PREFIX_KIND = {"R": "R", "RES": "R", "RC": "R", "CR": "R", "C": "C", "CAP": "C", "CC": "C", "MLCC": "C", "CP": "CP",
                "L": "L", "IND": "L", "FB": "L", "D": "D", "LED": "LED", "F": "F", "FUSE": "F"}
_PREFIX_OK = {"R": {"R"}, "C": {"C"}, "CP": {"C", "CP"}, "L": {"L"}, "LED": {"LED", "D"}, "D": {"D"}, "F": {"F"}}


def size_prefix_clash(tok, kind):
    """A size code with a kind prefix glued on ('CP1206', 'LED0603', 'C0603') on a line of another kind -> the
    prefix's kind, else None. 'CP' is always a polarized capacitor: never the plain C."""
    m = _SIZE_TOKEN.fullmatch(str(tok or ""))
    if not m or not (m.group(2) in IMPERIAL or m.group(2) in METRIC):
        return None
    pk = _PREFIX_KIND.get((m.group(1) or "").upper())
    return pk if pk and kind in _PREFIX_OK and pk not in _PREFIX_OK[kind] else None


def polar_size_prefix(*texts):
    """A text carries a chip size with the polarized capacitor's prefix glued on ('CP1206', 'Capacitors:CP0805',
    'cp1206') or KiCad's 'CP_' name: the BOM itself says the capacitor has a + side (round 3, A1)."""
    for t in texts:
        n = _strip_lib(str(t or "")).strip()
        if n.upper().startswith("CP_") or any(size_prefix_clash(x.strip(".,"), "C") == "CP" for x in _SPLIT.split(n)):
            return True
    return False


_PLAIN = set("smd smt chip surface mount mounted generic general purpose standard std gp rohs pb free lead leadfree "
             "halogen aec q200 automotive grade commercial precision high low power voltage rated rating tol "
             "tolerance value val type class size case package pkg footprint metric imperial inch eia code passive "
             "device small us eu and at to mm t&r tape reel tr temp temperature coefficient tc tcr max min typ "
             "nom nominal dc ac symbol semiconductor sim model ipc iec din jis sml med hd hi density".split())   # (KiCad's 'Resistor, US symbol',
#                                                                         Altium's 'Capacitor (Semiconductor SIM Model)')
# review 2026-11-23 round 2 (C5): no single letter is a plain word ('10uF/16V/A', '1206_A', '1206 L': a tantalum's case
# letter), and the kind's own letter is none beside these words ('case C', 'D-case', 'type C', 'size A')
_CASE_WORD = set("case size type pkg package style code".split())
_NOT_SAID = re.compile(r"(?i)(?<![A-Za-z0-9])n\s?/\s?a(?![A-Za-z0-9])")       # 'N/A': nothing said, no word of the part
_PLUS_MARK = re.compile(r"\+(?!\s?[\d.]|\s?/?\s?[-−–])")              # a '+' that is no sign of a number or of '+/-'
_PLAIN_KIND = {
    "R": "r res resistor resistors resistance resistive ohm ohms thick thin film metal jumper zero pullup pulldown "
         "pull up down anti sulfur sulphur antisulfur resistant moisture widerstand résistance resistencia",
    "C": "c cap caps capacitor capacitors capacitance ceramic cer cerm mlcc multilayer multi layer monolithic soft "
         "termination flex flexible decoupling bypass ii i kondensator keramik condensateur céramique condensador",
    "L": "l ind inductor inductors inductance fb ferrite bead beads multilayer ceramic",
    "LED": "led leds d diode indicator light emitting clear diffused red green blue yellow amber orange white "
           "polarized polarised",                         # (an LED and a diode are: '0603 (1608 metric), polarized')
    "D": "d diode diodes polarized polarised",
    "F": "f fuse fuses fast slow blow acting ptc pptc resettable polyfuse",
}
_PLAIN_KIND = {k: set(v.split()) for k, v in _PLAIN_KIND.items()}
_PLAIN_KIND["CP"] = _PLAIN_KIND["C"]
_GLUE_UNIT = re.compile(r"(?<=\d)[ ]+(?=(?:[kmg]?ohms?|[kM]?[" + _OHM + r"]|kR|[kM]?Om|Meg|[pnuµμ]F|[nuµμm]H|V(?:DC|AC)?|m?W|%|ppm|mm|[kKMR])"
                        r"(?![A-Za-z]))", re.I)
_SPLIT = re.compile(r"[\s;/|()\[\]{}_:=\"'+~@\-]+|,(?!\d)|(?<!\d),")


def with_units(text):
    """The text without the space between a number and its unit ('10 kOhm' -> '10kOhm', '50 V' -> '50V'). A chip size is the number of nothing, so it is never
    joined with the word beside it: '0603 R100' is no 603.1 ohm, '100 R0603' no 100.06 ohm (2026-12-24)."""
    from .kicad_index import NO_NUMBER, R_AND_SIZE

    def one(m):
        number = re.search(r"[\d.,]*$", text[max(m.start() - 8, 0):m.start()]).group(0)
        size = (number in IMPERIAL or number in METRIC) and (NO_NUMBER.fullmatch(number) or re.match(r"[A-Za-z]\d|[pnuµμm][FH]", text[m.end():m.end() + 2]))
        return m.group(0) if size or R_AND_SIZE.match(text, m.end()) else ""
    return _GLUE_UNIT.sub(one, text)


# ---- review 2026-11-23 round 3: which words hold a resistor or capacitor. The round-1 rule (every word understood or
# the part is held) lost 18 % of the correct plain parts of 1,449 real BOMs to words that say nothing about how the
# part is built ('CAPACITOR, European symbol', 'Resistor Fixed - ANSI', 'Yageo', 'decoupling', 'Verified.'). The rule's
# purpose is to catch a word that could mean more than two pads, a + side, another technology or a body that is no
# chip. So a word is judged by what kind of word it is:
#   - an ordinary written word (letters only, four or more) holds only when it is a word of a part's build
#     (_BUILD_WORD: stems, so inflections, compounds and misspellings are caught: 'Tantalkondensator', 'electrolitic');
#   - a short word, a code, a lone letter or anything with a digit ('TAN', 'POL', 'CMC', 'A', '8P4R', 'x4') is where a
#     list of words to refuse always missed a spelling: it must be understood (a value, rating, size, plain word, a
#     grammar word, a designator, an order number, a part number of the same kind) or it holds, as before.
# The words of a grammar (articles, prepositions, auxiliaries: a closed class) and of not fitting a part say nothing
_NO_BUILD = set("an the of for to in on at by as is be or and if it its was are were per via vs see with from this "
                "that than then when not no all any each both use used into onto over out off but so do does has "
                "have had may must will been also only etc end top new old tbd tba na nil dnp dnf dni dnm nc nf nm "
                "np pop nop opt fit".split())             # (.. and of fitting: 'DNP', 'NO POP', 'OPT', 'not fitted')
# where a resistor or capacitor sits: a supply, a pin or a net of the chip beside it ('U9 VDD', '2=GND', 'I2C_SDA', 'USB VBUS')
_NET = re.compile(r"(?i)(?<![a-z0-9])(?:vdda?|vcc|gnd|n?rst|gpio\d{0,2}|boot\d?|(?:usb|i2[cs]|spi|uart|can|adc|dac|pwm|mcu)(?:_[a-z0-9]+)+|"
                  r"usb ?d[+\-pmn]|usb(?= ?(?:vbus|5 ?v)))(?![a-z0-9])")
# .. and a bus or the chip itself, where the text also says what the passive is or does there ('USB-C configuration resistor', 'LDO
# output'): alone ('LDO', 'USB', 'I2C EEPROM') it is the name of another part, so the line contradicts itself (stress test 2026-12-23).
# A lone 'can' is an electrolytic's, and an LED is named beside the resistor that limits its current
_CIRCUIT = re.compile(r"(?i)(?<![a-z0-9])(?:usb(?:[ -]?(?:type[ -]?)?c)?|i2[cs]|spi|uart|ldo|mcu|cpu|adc|dac|pwm|"
                      r"can[ -]?(?:bus|fd)|can(?= (?:term|transceiver)))(?![a-z0-9])")
_JOB = re.compile(r"(?i)resist|r[\u00e9e]sist|widerst|ohm|[\u03a9\u2126]|capac|condensa|kondens|mlcc|(?<![a-z])(?:res|caps?)(?![a-z])|\u7535[\u963b\u5bb9]|\u96fb[\u963b\u5bb9]|"
                  r"pull|strap|terminat|divid|bias|discharg|bleed|snubb|damp|settling|bypass|de-?coupl|coupling|abblock|entkoppl|bulk|reservoir|smooth|compensati|"
                  r"(?<![a-z])ldo[ /-]+(?:in|out)put|w[ey]j[s\u015b]cie ldo")
# .. or names nothing but the pin it is at ('LDO enable', 'MCU reset'). A chip has these too ('LDO with reset', 'I2C address expander', 'USB load
# switch'), so they count only when they are all that is left, and what stands behind 'with' is the chip's
_AT_A_PIN = re.compile(r"(?i)\W*(?:(?:reset|enable|en|addr(?:ess)?|config(?:uration)?|feedback|support|series|load|input|output|in|out|top|bottom|upper|lower)(?![a-z])\W*)+")
_OF_ITS_OWN = re.compile(r"(?i)(?<![a-z])(?:modules?|ratios?)(?![a-z])")          # ('divider module', 'divider ratio 10')
_ITS_FEATURES = re.compile(r"(?i)(?<![a-z])(?:with|w/|mit|avec|con|incl\w*)(?![a-z])")


def _where_it_sits(text):
    """The text without the nets, the bus and the chip that say where a resistor or capacitor sits; a chip that stands there by itself is left."""
    text = _NET.sub(" ", text)
    bare = _CIRCUIT.sub(" ", text)
    return bare if not _OF_ITS_OWN.search(text) and (_JOB.search(_ITS_FEATURES.split(text)[0]) or _AT_A_PIN.fullmatch(bare)) else text


# a resistor of a divider ('feedback divider top') is a plain one; a divider in one body says two values or a ratio
_DIVIDER = re.compile(r"(?i)(?<![a-z])(?:(?:voltage |pot(?:ential)? )?sens(?:e|ing) )?(?:(?:voltage|pot(?:ential)?)[ -])?dividers?(?![a-z])")
_TWO_IN_ONE = re.compile(r"(?i)\d\s*(?:[kmgr\u03a9\u2126]|k?ohms?)?\s*[/:+&x\u00d7]\s*\d")


def _no_divider(text):
    return text if _TWO_IN_ONE.search(text) or _OF_ITS_OWN.search(text) else _DIVIDER.sub(" ", text)


_LED_RESISTOR = re.compile(r"(?i)(?<![a-z0-9])leds?(?=[^.;]*(?<![a-z])(?:resist|current|limit))|(?<=resistor)(?:, | for )leds?(?![a-z0-9])")
_WORD = re.compile(r"[A-Za-zÀ-ɏ]{4,}")                                  # an ordinary written word (Latin letters)
_CJK = re.compile(r"[㐀-鿿豈-﫿぀-ヿ]")
_BUILD_WORD = {
    # more than two terminals, a part that is set by hand, a body that is no chip, another kind of part
    None: re.compile(
        r"arra[iy]|arry|netw|netz|^(?:r|res|c|cap|chip)?pac?ks?$|ladder|divid|^dual|^twin|^quad|tripl|^pairs?$|isolat|"
        r"buss|convex|concav|gang|matched|tapp?ed$|^taps$|bridg|kelvin|feedth|coupled|bifilar|"
        r"trim|vari|adjust|tunab|tuning|potent|^poti?s?$|rheost|slide|rotar|encoder|wiper|"
        r"melf|axial|radial|leaded|through|thru|hole|snap|screw|stud|chassis|panel|^dis[ck]s?$|^cans?$|solder|^pads?$|"
        r"castell|wide(?!rst)|"                                                   # ('Dickschichtwiderstand' is a plain one)
        r"induct|ferrit|bead|choke|coil|^fus|therm|varis|diod|zener|schottk|resonat|sens|shunt|heater|connector|"
        # 'temperature / voltage / light dependent resistor' (KiCad's own texts), 'heating resistor', 'varactor'
        r"(?<!in)depend|(?<!un)abh(?:ä|ae|a)ng|heating|^heiz|termist|(?:hei(?:ß|ss)|kalt)leiter|varact|"
        # German, French, Spanish and Italian (accents off: build_word)
        r"poten[cz]io?m|multi ?turn|mehrgang|multitour|multigir|ajust|regolab|(?:einstell|regel|verstell)bar|sicherung|bobin|spule|drossel|"
        r"indutt|reseau|^rete$|arregl"),
    # a + side, another capacitor technology
    "C": re.compile(
        r"tant|electrol|elektrol|elettrol|lytic|litic|elko|elco|elyt|^elect?$|pol|alum|niob|oscon|poscap|spcap|hybrid|solid|"
        r"mou?ld|anod|cathod|kathod|katod|positiv|negativ|^plus$|^minus$|stripe|supercap|ultracap|goldcap|doublelayer|"
        r"film|foil|mica|glass|paper|mylar|styr|teflon|silicon|trench|vacuum|safety|suppress|chimi|jumper|pelicul|pellicol"),
    # another resistor technology or body
    "R": re.compile(r"wound|^wire|carbon|oxide|cement|foil|fusib|photo|foto|strain|gau?ge|draht|gewickel|magnetores"),
}
_BUILD_WORD["CP"] = _BUILD_WORD["C"]
# 'negative temperature coefficient' is a thermistor; '100 ppm temperature coefficient' is a rating of any resistor
_PTC_NTC = re.compile(r"(?i)(?<![a-z])(?:posi|nega)tiv\w*\s+(?:temp\w*\.?[\s-]+)?(?:temp\w*?)?[ck]oeff?\w*")
# tantalum, electrolytic, polymer, solid, aluminium, niobium, polarity, + / - pole, array (resistor, capacitor),
# network, thermistor, varistor, light-dependent, adjustable, variable, potentiometer, trimmer, through-hole,
# leaded, axial, radial, wire-wound, cement, fuse, bead, inductor, coil, diode, film capacitor, mica, safety, super,
# farad, sampling (sense), Kelvin, four- / three-terminal; tantalum, electrolytic, aluminium in Japanese
_CJK_BUILD = re.compile("钽|电解|電解|聚合物|高分子|固态|固態|铝|鋁|铌|极性|極性|正极|负极|排阻|排容|排|网络|網絡|阵列|陣列|热敏|熱敏|压敏|壓敏|"
                        "光敏|可调|可調|可变|可變|电位器|電位器|微调|插件|直插|引线|轴向|径向|绕线|线绕|水泥|保险|熔|磁珠|电感|電感|线圈|二极管|"
                        "二極管|薄膜电容|云母|安规|超级|法拉|采样|取样|检流|开尔文|四端|三端|タンタル|アルミ|[぀-ヿ]")
_REF_DES = re.compile(r"(?:R|C|L|D|Q|U|J|JP|IC|SW|FB)\d{1,3}", re.I)              # 'R4', 'C11', 'U2' in a note
_ORDER_CODE = re.compile(r"C\d{4,7}", re.I)                                       # LCSC's order number
_URL = re.compile(r"(?i)(?<![A-Za-z0-9])(?:https?://|www\.)[^\s,;)\]]+")
_STANDARD = re.compile(r"(?i)(?<![A-Za-z0-9])(?:IPC|JEDEC|IEC|JIS|MIL|ISO|DIN|ANSI)(?:[-_ ][A-Z]{1,4})?[-_ ]?\d+[A-Z]?(?![A-Za-z0-9])")
_PART_CHUNK = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9][A-Za-z0-9\-/.]{5,}[A-Za-z0-9](?![A-Za-z0-9])")


def build_word(tok, kind):
    """An ordinary word that is a word of a part's build for this kind of line ('tantalum', 'Elektrolytkondensator',
    'array', 'wirewound', 'MELF', 'thermistor'): the stem anywhere in the word."""
    t = _no_accents(tok).lower()
    return bool(_BUILD_WORD[None].search(t) or (kind in _BUILD_WORD and _BUILD_WORD[kind].search(t)))


def embedded_parts(text, kind):
    """The part numbers written inside a Value or Description that a maker's code reads whole ('RC0603FR-071K5L',
    '10k - RC0805FR-0710KL', '0603 1uF 50V X5R (Murata GRM188R61H105KAALD)') -> ([(chunk, kind, size, value)], the
    text without them). A number of the line's own kind says nothing against a plain chip (generic_passive_hold then
    checks its size and value against the line's); a tantalum's number stays in the text and holds."""
    from . import mpn_decode as MD
    t, found = str(text or ""), []
    for m in list(_PART_CHUNK.finditer(t)):
        whole = m.group(0).strip(".-/")
        for chunk in [whole] + [whole[j + 1:] for j, ch in enumerate(whole) if ch in "-/"]:
            if len(chunk) < 7 or not (re.search(r"\d", chunk) and re.search(r"[A-Za-z]", chunk)):
                continue
            d = MD.decode(chunk)
            k, size = (d["kind"], d.get("size")) if d else mpn_size(chunk)
            if k in ("R", "C") and size and (k == kind or (k == "C" and kind == "CP")):
                found.append((chunk, k, size, d["value"] if d else None))
                break
    for chunk, *_ in found:
        t = t.replace(chunk, " ")
    return found, t


# the resistance of a thermistor is the one at 25 °C; a plain resistor's temperature is that of its power ('0.1W @ 70C')
_AT_25 = re.compile(r"(?i)\d\s*(?:[kM]|[kM]?(?:ohms?|[" + _OHM + r"R]))\d*\s*(?:(?:±|\+/?-)?\s*\d+(?:\.\d+)?\s*%\s*)?((?:@|(?<![a-z])at(?![a-z]))\s*\+?25\s*(?:°|º|deg\.?)?\s*C)(?![a-z0-9])")


def unread_words(text, kind=None, footprint=False, strict=False):
    """The words of a BOM text that are NOT understood as part of a plain two-pad chip of this kind. [] = nothing in
    the text speaks against the plain chip. footprint: the text is a footprint name (its library prefix and path are
    no words). strict: the text is a symbol's name, where every word names the symbol: all of it must be understood.
    Understood: a value, tolerance, voltage / power rating, dielectric or temperature code, a chip size (with no
    prefix of another kind: size_prefix_clash) and the plain words of the kind (resistor, capacitor, ceramic, chip,
    SMD ...). Round 3, for a resistor's or capacitor's text that is no symbol name: also an ordinary written word
    that is no word of a part's build (build_word), the words of a grammar, a designator, an order number, a standard
    ('IPC-7351'), a web address and a part number of the line's own kind (embedded_parts). A short word, a code and a
    lone letter must still be understood."""
    from .kicad_index import short_units
    if footprint and (named := other_size_name(text, kind)):     # 'RESC1608N' says all there is to say; '0603C' on a
        return [_strip_lib(text).strip()] if named[0] and named[0] not in _PREFIX_OK.get(kind, named[0]) else []    # resistor
    t = _strip_lib(text) if footprint else str(text or "")
    free = kind in ("R", "C", "CP") and not strict        # (inductors, LEDs, diodes, fuses: every word, as before)
    if free and not footprint:                            # '10 ohn', '47 komh': the unit as split_value reads it
        t = short_units(t)
    if footprint:                                         # 'MC_S6/SM/R_0603_IPC', 'My lib-import:0603-NO': the folders
        for sep in (":", "/", "\\"):                      # and the library before the name are no words of the land.
            head, _, tail = t.rpartition(sep)             # A folder's name is read all the same ('TANT/C_1206',
            if head and re.search(r"[A-Za-z]", head) and chip_size(tail, strict=True) and not chip_size(head):   # 'ARV/R_0603',
                parts = [x for x in re.split(r"[\s_/\\:.,;()\-]+", head) if x]                                  # 'lib/CP/1206'):
                first = _SIZE_TOKEN.fullmatch(re.split(r"[\s_\-]+", tail.strip())[0])     # only its two-character codes
                own = _PREFIX_KIND.get(re.split(r"[\s_\-]+", tail.strip())[0].upper()) == kind or bool(   # are let be, and
                    first and _PREFIX_KIND.get((first.group(1) or "").upper()) == kind)     # only before a name that says
                if sep == ":" and free or sep != ":" and own and not (unread_words(" ".join(x for x in parts if len(x) != 2), kind)   # the kind
                                              or any(x.upper() in _PREFIX_KIND and x.upper() != kind for x in parts)):   # ('R_0603')
                    t = tail
    if free:
        t = _STANDARD.sub(" ", _URL.sub(" ", t))
        t = embedded_parts(t, kind)[1]
        if not footprint:
            t = _where_it_sits(t)
        if kind == "R":
            t = _LED_RESISTOR.sub(" ", _no_divider(t))
        t = re.sub(r"(?<=\d)(mm)?\s+[xX×]\s+(?=\d+\.\d|\d+\s?mm)", r"\1x", t)   # a body '0.6 x 0.3', '2 x 1.25mm'
    if kind in ("C", "CP"):                               # KiCad's own 'Unpolarized capacitor', 'non-polarized': no + side
        t = re.sub(r"(?i)(?<![A-Za-z])(?:non|un)[ _-]?polar(?:i[sz]ed)?(?![a-z])", " ", t)
    words = _PLAIN | _PLAIN_KIND.get(kind, set())
    out = []
    t = _NOT_SAID.sub(" ", t)
    if free and _PTC_NTC.search(t):                       # 'negative temperature coefficient': a thermistor
        out.append(_PTC_NTC.search(t).group(0))
    if free and kind == "R" and (m := _AT_25.search(t)):  # '10k @ 25C': as a thermistor's value is given
        out.append(m.group(1))
    if kind in ("C", "CP") and _PLUS_MARK.search(t):      # '10uF +', '1206 (+)': the + side of a polarized capacitor,
        out.append("+")                                   # never part of a plain chip's text (round 2, C5)
    toks = [x for x in (tok.strip(".,").rstrip("*?!") if free else tok.strip(".,")
                        for tok in _SPLIT.split(with_units(t))) if x]
    for i, tok in enumerate(toks):
        if i and kind == "R" and free and re.fullmatch(r"[2-5]\d{3}[kK]", tok) and any(re.search(r"(?i)\d", x) for x in toks[:i]):
            out.append(tok)                                          # '10k 3950K': a thermistor's B constant
            continue
        if footprint and re.fullmatch(r"[2-9][A-Za-z]|\d{1,3}", tok):   # (and '0603_4', '0603 4': a count)      # '0603 4R' in a footprint cell: four resistors
            out.append(tok)                                          # in one body, not a 4 ohm value
            continue
        if len(tok) == 1 and tok.isalpha() and {x.lower() for x in toks[max(i - 1, 0):i + 2]} & _CASE_WORD:
            out.append(tok)                                          # 'case C', 'D-case': a case letter, not 'C' the
            continue                                                 # capacitor
        if i and re.fullmatch(r"[2-9]", tok) and toks[i - 1].lower() not in ("class", "grade") and not (
                i + 1 < len(toks) and re.fullmatch(r"(?i)\d+m?w(?:atts?)?", toks[i + 1])):
            out.append(tok)                                          # '10k 4', 'Resistor 4': a count of elements, where
            continue                                                 # 'Class 2' and '3/4W' are a class and a rating
        if size_prefix_clash(tok, kind):                             # 'CP1206' on a capacitor, 'LED0603' on a resistor,
            out.append(tok)                                          # 'R1206' on a capacitor (no 0.1206 ohm value)
            continue
        if not re.search(r"\w", tok) or tok.lower() in words or _UNDERSTOOD.fullmatch(tok):
            continue
        m = _SIZE_TOKEN.fullmatch(tok)
        if m and (m.group(2) in IMPERIAL or m.group(2) in METRIC):
            continue
        if kind in ("L", "F", "LED", "D") and _UNDERSTOOD_RATED.fullmatch(tok):
            continue
        if free and _free_word(tok, toks, i, kind):
            continue
        out.append(tok)
    return out


@functools.lru_cache(maxsize=1)
def _maker_words():
    """The words of the names of the resistor and capacitor makers whose part numbers are read ('avx', 'tdk', 'koa',
    'uni', 'royal'): a maker's name in a description says nothing about how the part is built."""
    return frozenset(w for names in MAKER_NAMES.values() for n in names for w in re.split(r"[ -]", n) if w.isascii())


def ordinary_word(word):
    """A plain word of a resistor's, capacitor's or inductor's text, or a maker's name ('metal', 'max', 'pull', 'KOA'):
    a number before it is a number, and its first letter no multiplier (kicad_index.unread_multiplier)."""
    w = str(word or "").lower()
    return w in _PLAIN or w in _NO_BUILD or w in _maker_words() or any(w in v for v in _PLAIN_KIND.values())


def _free_word(tok, toks, i, kind):
    """Round 3: a word of a resistor's or capacitor's text that says nothing about how the part is built (see
    _NO_BUILD above)."""
    low = tok.lower()
    if _CJK.search(tok):                                  # Chinese / Japanese: no spaces between words, so the words
        return not _CJK_BUILD.search(tok)                 # of a build are looked for anywhere in it
    if _WORD.fullmatch(tok):
        return not build_word(tok, kind)
    if low in _NO_BUILD or low in _maker_words():
        return True
    if tok == "a" and i + 1 < len(toks) and re.fullmatch(r"[A-Za-z]{3,}", toks[i + 1]):
        return True                                       # the article ('for a button'); 'A' and '16V a' are a letter
    if kind in ("C", "CP") and POLAR_CAP.match(_norm(tok)) and len(tok) >= 4:
        return False                                      # a tantalum / polymer / aluminium series ('T491', 'TAJA106..')
    if _REF_DES.fullmatch(tok):
        return True
    return bool(_ORDER_CODE.fullmatch(tok)) and tok[1:] not in EIA_HEIGHTS    # ('C7343' is a tantalum's size)


_VALUE_TOKEN = re.compile(_NUM + r"(?:[kmgre]|[kmg]?(?:ohms?|[" + _OHM + r"]|r)|[pnuµμm]f?|f|[pnuµμm]?h)|\d*[rkmpnuµμ]\d+", re.I)


def value_names_size(value, kind=None):
    """The Value cell may name the chip size only when it also carries a value ('10k 0603', '100nF 0402'): alone, a
    number in it is the value ('1210' is 1.21 kOhm, never the 1210 land; review 2026-11-23, a4 M1). For a kind with no
    numeric value (an LED's 'red 0603') another word does."""
    from .kicad_index import unglue
    toks = [x.strip(".,") for x in _SPLIT.split(with_units(unglue(str(value or "")))) if x.strip(".,")]
    rest = [x for x in toks if not re.fullmatch(r"[RCL]?\d{4,5}(?:M|Metric)?", x, re.I)]
    if len(rest) == len(toks):
        return False                                      # no size code in it at all
    if kind in ("R", "C", "CP", "L", "NTC", "PTC", "VAR", "TH"):
        return any(_VALUE_TOKEN.fullmatch(x) and not x.isdigit() for x in rest)
    return any(re.search(r"[A-Za-z]", x) for x in rest)


def _value_words(text):
    """The words of a Value cell without the dots and commas around them; the point of '.1uF' is no such dot ('0.1uF')."""
    words = (re.sub(r"^\.(?=\d)", "0.", x.strip(",").rstrip(".,")) for x in _SPLIT.split(with_units(text)))
    return [w for w in (x.lstrip(".,") for x in words) if w]


_TOL_VALUE = re.compile(r"(?:±|\+\s?/?\s?[-−–])\s*" + _NUM + r"\s?[pnuµμmkM]?(?:F|H|ohms?|[" + _OHM + r"R])?(?![A-Za-z0-9%])", re.I)
_WATTS = re.compile(r"(?<!\d)\d+\s?/\s?\d+\s?m?W(?:atts?)?(?![A-Za-z])|(?<![\w.,/])1\s?/\s?(?:2|4|8|10|16|20)(?![\w.,/])", re.I)   # '1/10W', '1/4'
_TOL_PLAIN = re.compile(r"^(\s*(?:\d(?:[.,]\d+)?|10(?:[.,]0+)?)\s?(pF|nH))(?:\s+|\s*,?\s*\()0?[.,](?:05|1|2|25|3|5)0*\s?\2(?![A-Za-z0-9])", re.I)   # '4.7pF 0.25pF'
_BARE = re.compile(_NUM)
_BETWEEN = re.compile(r"\.{2,}|[^\w\s.,%±+/\-]")             # '10k..22k', '10k→22k', '100n(1u)': no part of a number
_LIST = r"\s*(?:,\s+|[;&|]|(?<![A-Za-z])(?:or|and|to|was|now)(?![A-Za-z])|[-=]+>|→|/)\s*"   # what stands between two values
_BARE_PAIR = re.compile(r"(?<![\w.,/])(" + _NUM + r"(?:(?:[kKMRΩ]|ohms?)(?=\s*,)|(?:[kKMRΩ]|ohms?)?(?=" + _LIST + r")))(\s*,\s*|" + _LIST +
                        r")(" + _NUM + r")(?=\s*(?:$|[;&|/)]|,(?!\d)))")
# a number behind a value that is its tolerance or its watts ('100/5', '1k/0.25'), or a capacitor's volts ('47/50')
_TOL_OR_WATTS = {.01, .02, .05, .063, .0625, .1, .125, .2, .25, .33, .4, .5, .75, 1, 2, 3, 5, 10, 20}
_VOLTS = {4, 6.3, 10, 16, 20, 25, 35, 50, 63, 80, 100, 160, 200, 250, 400, 450, 500, 600, 630, 1000, 2000}


def several_values(cat, value):
    """The first two values of a resistor's, capacitor's or inductor's Value cell that are not the same one ('10nF,
    1uF, 100nF' -> ('10nF', '1uF'), '10k/12k 1%', '5pF-100pF', '10k was 22k', '100 220'), or None. A tolerance ('4.7pF
    ±0.25pF'), a rating, a chip size, a count ('3 x 22uF'), the same value written twice ('100nF (0.1uF)', '104
    100nF'), a designator in a note, a part number, a bead's resistance and a thermistor's B constant are no second
    value."""
    from .kicad_index import short_units, split_value, two_readings
    from .librarian import passive_value
    from .mpn_decode import _eia
    kind = {"Resistors": "R", "Capacitors": "C", "Inductors": "L"}[cat]
    t = _WATTS.sub(" ", _TOL_VALUE.sub(" ", _TOL_PLAIN.sub(r"\1", " ".join(short_units(value).split()))))
    t = re.sub(r"[@/\s]\s*" + _NUM + r"\s*M(?:Hz)?(?![A-Za-z])", " ", t) if kind == "L" else embedded_parts(t, kind)[1]   # '@ 100M', '600R/100M'

    def read(tok, c=cat):
        v = passive_value(tok, c)
        return passive_value(tok.lower(), c) if v is None and c != "Resistors" else v      # '100N', '10U'

    def bare(tok):                                        # what a number with no unit can be: ohms or a code ('103');
        n = float(tok.replace(",", "."))                  # farads, microfarads, picofarads or a code ('0.1', '104')
        code = _eia(tok) if re.fullmatch(r"\d{2,3}[1-9]", tok) else None      # ('100' is 100 ohm, not the code for 10)
        return [n] + ([code] if code is not None else []) if kind == "R" else \
            [n, n * 1e-6, n * 1e-12] + ([code * 1e-12] if code is not None else [])

    def same(xs, ys):
        return any(abs(a - b) <= 1e-6 * max(abs(a), abs(b), 1e-15) for a in xs for b in ys)
    size = lambda tok: tok in IMPERIAL or tok in METRIC or "0" + tok in IMPERIAL
    toks = _value_words(_BETWEEN.sub(" ", with_units(t)))
    m = re.search(r"(?<![\w.,])(\d+),(\d+)(?![\d.,])", t)     # '120,10k': no value has four digits, so no decimal comma
    if m and len((m.group(1) + m.group(2)).strip("0")) > 3 and not two_readings(t[m.start():]):
        return m.group(1), re.split(r"[\s;,/(]", t[m.start(2):])[0]
    r47 = bool(re.match(r"R\d", t))                       # 'R47' is a value when the cell starts with one, else a designator
    vals = [(x, read(x)) for i, x in enumerate(toks) if (r47 or not re.fullmatch(r"R\d+", x))
            and not (i and re.fullmatch(r"[2-5]\d{3}[kK]", x))]                       # 'NTC 10k 3950K'
    vals = [(x, v) for x, v in vals if v is not None]
    if kind == "L" and not vals:                          # a bead's impedance; its resistance is under 5 ohm
        vals = [(x, v) for x, v in ((x, read(x, "Resistors")) for x in toks) if v is not None and v >= 5]
    for x, v in vals[1:]:
        if not same([v], [vals[0][1]]) or re.search(re.escape(vals[0][0]) + r"\s*\+\s*" + re.escape(x), with_units(t)):      # ('10k + 10k' is two)
            return vals[0][0], x
    if kind == "L" or not toks or re.match(r"\s*" + _NUM + r"\s*[x×*]", t):          # ('3 x 22uF': a count)
        return None
    if vals and _BARE.fullmatch(toks[0]) and not size(toks[0]):          # '120, 10k', '4 7uF', '5-100pF': the number
        x, v = vals[0]                                                   # before the value is one more ('10-10k' is not)
        if not same(bare(toks[0]), [v]) and split_value(toks[0])[0] != split_value(re.sub(r"[^\d.,].*", "", x))[0]:
            return toks[0], x
    pairs = [(m.group(1), m.group(3), "/" in m.group(2)) for m in _BARE_PAIR.finditer(t)]            # '100, 220', '10k or 22'
    if re.fullmatch(r"\s*" + _NUM + r"(?:[\s\-+]+" + _NUM + r")+\s*", _BETWEEN.sub(" ", t)):         # '100 220', '4 7', '100-220'
        pairs += [(toks[0], x, True) for x in toks[1:]]
    for a, b, rating in pairs:
        n, mine = float(b.replace(",", ".")), bare(a) if _BARE.fullmatch(a) else [v for v in [read(a)] if v is not None]      # ('10k, 22' at C1)
        codes = all(re.fullmatch(r"\d\d[1-7]", x) for x in (a, b))                     # '104/103'
        if size(a) or size(b) or same(mine, bare(b)) or vals and (kind == "C" or same(bare(b), [vals[0][1]])) or \
                rating and n in (_TOL_OR_WATTS if kind == "R" else _VOLTS) and not codes:
            continue
        return a, b
    return None


def drop_own_designators(lines):
    """A resistor's, capacitor's or inductor's Value that only repeats the line's own designators is a field nobody
    filled: 'R2' on R2 is not 0.2 ohm (audit 2026-12-21; the part number cell has the same rule). It is emptied and the
    line held, in place; 'R2 1%' on R2 can be either, so it is held as typed, and so is 'R2' on R3 when another line is
    R2 (of the public BOMs' 190,000 lines six, none a value). 'R47' on R5 of a board with no R47 is a value (47 or 0.47
    ohm: generic_passive_hold)."""
    from .bom_triage import _part_kinds, ref_keys
    from .kicad_index import parse_value
    from .mpn_decode import decode
    rcl, every = {"Resistors", "Capacitors", "Inductors"}, None
    for ln in lines:
        value, refs = (re.split(r"[\s,;/|]+", str(ln.get(f) or "").strip().upper()) for f in ("value", "designator"))
        if not set(_part_kinds(value[0])) & rcl:
            continue
        own = {*refs, *ref_keys(ln.get("designator"))}
        every = {r.upper() for x in lines for r in ref_keys(x.get("designator"))} if every is None else every
        said = decode(str(ln.get("mpn") or ""))                       # ('R47' beside a part number of 0.47 ohm is a value)
        if value[0] in own or value[0] in every and set(_part_kinds(ln.get("designator"))) & rcl and not (
                said and abs(said["value"] - (parse_value(value[0]) or 0)) <= 1e-6 * said["value"]):
            alone = set(value) <= own
            ln["bom_hold"] = "; ".join(x for x in (ln.get("bom_hold"), (
                f"the Value {str(ln['value'])[:40]!r} {'only repeats' if alone or len(value) == 1 else 'begins with'} "
                f"{'the' if value[0] in own else 'another'} line's designator, so it "
                "is not clear as a value: write the part's value in the BOM")) if x)
            if alone:
                ln["value"] = ""
    return lines


# ---- the unit in the header of the Value column ('Value (kOhm)' 10) or in a column beside it ('Value' 10 | 'Unit' k)
_LEADING = re.compile(r"(" + _NUM + r"|[.,]\d+)(?=$|[\s;,/|_(±+\-])")
# what may stand behind the number: a rating with its unit, a dielectric (and a chip size, _only_ratings)
_RATING = re.compile(_NUM + r"(?:%|[mk]?V(?:DC|AC)?|m?W(?:atts?)?|m?A|ppm)|\d+V\d+|X[5-8][RSTUVL]|Y5[UV]|Z5U|C0G|COG|NP0|NPO|U2J", re.I)
# a word of a header that has to do with a unit, whether the tool can read it or not ('kohmios', 'KO', 'mfd', '10^3', 'кОм')
_UNIT_LIKE = re.compile(r"(?i:(?<!r)ohm|[ΩΩ欧歐法亨^³⁶⁹⁻]|farad|henr|ом$|ф$|гн$|^(?:[kmg][or]|[munpµμ]{1,2}f|[munpµμ]h|[munpµμ]{0,2}fd|[kmgµμu]?oms?)$|"
                        r"^(?:kilo|mega|giga|milli|mi[ck]ro|nano|pi[ck]o|thousand)s?$|^[x×*]?1(?:000)+$|^1e[+-]?\d+$)|^[kKMGmuµμnp]$")
UNIT_COLUMN = re.compile(r"(?:(?:val(?:ue)?|si) )?(?:units?|multiplier|mult|prefix|uom|u m|unit of (?:measure|value)|einheit(?:en)?|unites?|"
                         r"unidad(?:es)?|unidade|unita|单位|單位|単位)(?: value)?")         # (bom_triage._fold of a header)


@functools.lru_cache(maxsize=256)
def _header_units(header):
    """The units a Value column's header names -> {kind letter: {unit as a cell writes it}}: 'Value (kOhm / uF)' ->
    {'R': {'k'}, 'C': {'uF'}}. A lone multiplier only in brackets ('Value [k]', '(u)'). '?': the words that have to do with
    a unit and are not read ('kohmios'), or read two ways ('MOHM' and 'MF' are milli or mega or micro, 'M' and 'm' more)."""
    from .kicad_index import read_value
    h, out = str(header or ""), {}
    h = re.sub(r"(?i)(?<![A-Za-z])(k|m|u|µ|μ|n|p|kilo|mega?|milli|micro|nano|pico)[\s\-]+(?=(?:ohms?|[" + _OHM + r"]|f|h|farads?|henr(?:y|ys|ies))"
               r"(?![A-Za-z]))", r"\1", h)                                    # 'k Ohm', 'micro-farad'
    for m in re.finditer(r"[^\s()\[\]{}/,;:|_\-]+", h):
        word = m.group(0)
        _, pre, unit, rest = read_value("1" + word)
        lone = not unit and pre in tuple("kKuµμnp") and re.search(r"[(\[{]\s*$", h[:m.start()]) and re.match(r"\s*[)\]}]", h[m.end():])
        if rest or word[0].isdigit() or word == "R" or unit not in ("R", "F", "H") and not lone or re.fullmatch(r"MOHMS?|[mM][fF]|MH", word):
            if _UNIT_LIKE.search(word):
                out.setdefault("?", set()).add(word)
            continue
        for kind in {"R": "R", "F": "C", "H": "L"}.get(unit) or ("R" if pre in "kK" else "CL"):
            out.setdefault(kind, set()).add(pre + ({"R": "Ω" if pre in ("", "m") else "", "F": "F", "H": "H"}.get(unit, "")))
    return out


def _only_ratings(text, kind):
    """What stands behind a number is nothing but ratings with their units, a dielectric and a chip size: no other
    number, no other unit, no word."""
    toks = _SPLIT.split(with_units(_WATTS.sub(" ", _TOL_VALUE.sub(" ", text))))
    return all(_RATING.fullmatch(t) or (m := _SIZE_TOKEN.fullmatch(t)) and (m.group(2) in IMPERIAL or m.group(2) in METRIC)
               and not size_prefix_clash(t, kind) for t in (x.strip(".,±") for x in toks) if t)


def _is_code(n, kind):
    """A number under a header with a unit that is no number of that unit: a chip size, or a code ('104', '472',
    '1002'), three or more digits that are no usual value (an E24 / E96 resistance; two digits and zeros for a C or L)."""
    from .librarian import _e_series
    return bool(re.match(r"0\d", n)) or n in IMPERIAL or bool(re.fullmatch(r"\d{3,}", n)) and (
        not _e_series(n) if kind == "R" else len(n.rstrip("0")) > 2)


def coded_values(header, cells):
    """The kinds (R, C, L) whose numbers of three and more digits under a header with a unit are codes; cells: the
    column's (value, designator) pairs. '100' beside '104' under 'Value (pF)' is 10 pF. '102' under 'Value (kOhm)' is 102
    or 1 kohm: a number only when others of the column can be nothing else ('10', '4.7'). With no unit in the header 'u'
    when its capacitors are numbers that are no farads ('0.1', '22')."""
    cells, seen = [(str(v).strip(), ref) for v, ref in cells], {}
    if not _header_units(header):
        return {"u"} if any(_BARE.fullmatch(v) and float(v.replace(",", ".")) >= .001 and _kinds_of(ref) == {"C"} for v, ref in cells) else set()
    for value, ref in cells:
        m = _LEADING.match(value)
        for k in _kinds_of(ref) if m else ():
            seen.setdefault(k, set()).add(m.group(1))
    return {k for k, ns in seen.items() if any(_is_code(n, k) for n in ns) or k == "R" and any(re.fullmatch(r"\d\d[1-6]", n) for n in ns)
            and all(re.fullmatch(r"\d{3,}", n) for n in ns)}


def _kinds_of(designator):
    """The kinds a Value may be of by the line's designators: 'R', 'C', 'L'. All three when they say nothing ('', 'RN1',
    'X1'), none when they name parts of other kinds only ('U1')."""
    from .bom_triage import _part_kinds
    cats = set(_part_kinds(designator))
    mine = {k for k, c in (("R", "Resistors"), ("C", "Capacitors"), ("L", "Inductors")) if c in cats}
    return mine if cats else {"R", "C", "L"}


def _own_unit(text, kinds):
    """The cell says itself what its number is: a unit or multiplier of one of the kinds ('4k7', '100 pF', '10U'), or a
    bead's impedance ('600R@100MHz'; '4R7' and 'R47' on an inductor are microhenries or ohms)."""
    from .kicad_index import read_value
    from .librarian import OWN_UNIT
    for k, cat in (("R", "Resistors"), ("C", "Capacitors"), ("L", "Inductors")):
        for t in (text, text.lower()) if k in kinds and k != "R" else (text,) if k in kinds else ():
            v, used, unit, _ = read_value(t)
            if v is not None and (unit == OWN_UNIT[cat][0] or not unit and used and used in OWN_UNIT[cat][1]
                                  or k == "L" and unit == "R" and not re.match(r"(?i)\d*R\d", t)):
                return True
    return False


def _unit_beside(line, kinds):
    """The unit of a line's Value in a column of its own ('' when there is none); line: its (header, cell) pairs. Any cell
    under a header that says so ('Unit', 'UOM', 'Einheit'); under another one a cell that is nothing but a unit of the
    line's kind ('kOhm')."""
    from .bom_triage import _fold
    from .kicad_index import read_value
    for head, cell in line:
        if not cell or len(cell) > 20 or re.search(r"\d", cell):
            continue
        if UNIT_COLUMN.fullmatch(_fold(head)):
            if _header_units(f"({cell})"):                                         # ('pcs' is a count's)
                return cell
        elif len(cell) > 1 and any(k in kinds and u == read_value("1" + cell)[2:] for k, u in (("R", ("R", "")), ("C", ("F", "")), ("L", ("H", "")))):
            return cell
    return ""


def header_unit(value, header, designator, line=(), coded=(), workbook=False):
    """A bare number in a Value column whose header names the unit ('Value (kOhm)' 10, 'Value [uF]' 0.1; audit
    2026-12-21, BOM-6) -> (the value with it, a note, a hold). The unit was dropped and 10 built as 10 ohm. Read only
    when the header names one unit of the line's kind and the cell is a usual number with nothing but ratings behind it
    ('0.1/50V', '10 1%'); every other number is held as typed: a code ('104'), another unit ('100 (nF)'), a range, or
    its unit in another column (line: the line's (header, cell) pairs, _unit_beside). coded: coded_values of the
    column. A cell that says its own unit ('4k7') and one with no number in it stay as they are. workbook: '10u' is
    how bom_triage writes a workbook's 0.00001 (farads), which is 10 pF in a column of microfarads: held too."""
    from .bom_triage import _EXP
    from .kicad_index import read_value
    text = str(value or "").strip()
    small = bool(workbook and re.fullmatch(r"\d+(?:\.\d+)?[pnu]", text))
    if not (small or _LEADING.match(text) or _EXP.fullmatch(text) or _header_units(header)):
        return value, "", ""                              # ('10k' under 'Value': every ordinary line)
    kinds = _kinds_of(designator)
    if not kinds or not re.search(r"\d", text) or read_value(text)[0] == 0 or not small and _own_unit(text, kinds):
        return value, "", ""
    beside = _unit_beside(line, kinds) if small or _LEADING.match(text) else ""
    units = _header_units(f"{header} ({beside})")
    if not units and "u" in coded and kinds == {"C"} and (small or _EXP.fullmatch(text)) and \
            1e-6 <= (read_value(text)[0] if small else float(text)) < 1e-3:
        return value, "", (f"the Value {text[:40]!r} is a number below 0.001 in the file, which cannot be read with the unit of its column: "
                           "farads by itself, but the column's other capacitors are numbers of a smaller unit; write it with its unit in the cell")
    if not units or read_value(text)[0] is None and not _EXP.fullmatch(text) and not any(
            _BARE.fullmatch(t) and t not in IMPERIAL and t not in METRIC for t in _SPLIT.split(text)):
        return value, "", ""                              # no unit anywhere, or no number ('RC0603FR-0710KL')
    mine = set().union(*(units.get(k, set()) for k in kinds))
    m, one = _LEADING.match(text), next(iter(mine), "")
    kind = next((k for k in "RCL" if k in kinds and one in units.get(k, ())), "")
    if str(designator or "").strip() and len(kinds) != 1 or "?" in units or len(mine) != 1 or one in ("F", "H") or beside and one != "Ω" or \
            not m or _WATTS.match(text) or _is_code(m.group(1), kind) or kind in coded and re.fullmatch(r"\d{3,}", m.group(1)) or \
            not _only_ratings(text[m.end():], kind):
        return value, "", (f"the Value {text[:40]!r} has its unit in a column of its own ({str(beside)[:20]!r}): write the two "
                           "together in the Value cell" if beside else
                           f"the Value {text[:40]!r} cannot be read with the unit of its column ({str(header)[:40]!r}): write it "
                           "with its unit in the cell")
    new = text if one == "Ω" else m.group(1) + one + text[m.end():]
    return new, "" if one == "Ω" else f"Value {text} read as {new}: its unit is the column's ({str(header)[:40]!r})", ""


_THOUSANDS = re.compile(r"\s*[1-9]\d{0,2}(?:(?:[ \u00a0\u2009\u202f]000)+|(?:['\u2019]\d{3})+)(?![\d.,'\u2019])")


def one_number(value, designator):
    """'10 000 ohm' and "4'700" on a resistor's, capacitor's or inductor's line -> '10000 ohm', '4700': a thousands space or
    apostrophe. '4 700' can be two numbers ('100 220') and stays, so it is held (several_values)."""
    m = _THOUSANDS.match(str(value or "")) if _kinds_of(designator) else None
    return re.sub(r"[^\d]", "", m.group(0)) + value[m.end():] if m else value


def thousands_point(value, designator):
    """Why a Value like '4.700' or '1.500 pF' in a file separated by ';' is held, or '': a spreadsheet with a decimal
    comma writes such a file, and there a point before three digits is a thousands separator, so like '4,700' it reads
    two ways (kicad_index.two_readings). Not on a line of another kind ('32.768' is a crystal)."""
    from .bom_triage import _part_kinds
    from .kicad_index import two_readings
    v = str(value or "").strip()
    both = two_readings(v.replace(".", ",", 1)) if re.match(r"\d{1,3}\.\d{3}(?!\d)", v) and not re.search(r"(?i)hz", v) else None
    if not both or str(designator or "").strip() and not set(_part_kinds(designator)) & {"Resistors", "Capacitors", "Inductors"}:
        return ""
    return (f"the Value {v[:40]!r} reads two ways in a file separated by ';', {both[0]} or {both[1]}: a point there can be a "
            "decimal or a thousands point; write it without the point")


# a line that says itself that its value or part is still open: 'TBD', 'VALUE TO BE DETERMINED', 'select on test'. (No
# mark: '; to be selected', a value whose maker is still open)
_UNDECIDED = re.compile(r"(?i)(?<![A-Za-z0-9])(?:T\.?B\.?[ACD]|to be (?:determined|decided|defined|confirmed|specified|calculated)|"
                        r"select(?:ed)?[ -](?:on|at|in|by|during)[ -]test(?:ing)?|not (?:yet )?(?:determined|decided|defined)|"
                        r"undecided|undetermined|(?:provisional|preliminary|tentative) value|(?:value|part) (?:is |still )*open|still open)(?![A-Za-z0-9])")


def undecided(text):
    """The mark in a Value or description that says it is still open ('TBD', 'to be determined'), else ''."""
    m = _UNDECIDED.search(str(text or ""))
    return m.group(0) if m else ""


def value_hold(cat, value, description=""):
    """Why a BOM line's Value cell was not read whole (audit 2026-12-21), or None. Asked of every line, with a part
    number (altium_export.to_rows) or without (generic_passive_hold). Any line: a Value or description that says it is
    not decided. A resistor, capacitor or inductor: a number with a word after it that begins like a multiplier
    nothing read ('10 kFoo', '0.1 uF50V'), or more than one value (several_values): only the first was ever read."""
    from .kicad_index import no_number, parse_value, short_units, unread_multiplier
    rcl = cat in ("Resistors", "Capacitors", "Inductors")
    for name, text in (("Value", value), ("Description", description)):
        open_ = re.search(r"\?+|(?i:provisional)", str(text)) if rcl and name == "Value" else None        # (bom_triage.clean_marks: a lost ohm sign)
        mark = undecided(text) or open_ and open_.group(0)
        if mark:
            return (f"the BOM line's {name} {str(text).strip()[:60]!r} says {mark!r}: the value or the part is not "
                    "decided; write the one it has")
    if not rcl:
        return None
    text = short_units(value).strip()
    said = f"the BOM line's Value {str(value).strip()[:60]!r}"
    if cat != "Resistors" and re.match(r"0+(?:[.,]0+)?\s*[pnuµμm]?[FH](?![A-Za-z0-9])", text, re.I):     # '0pF'
        return f"{said} is zero, which no {cat[:-1].lower()} has: the value is not decided; write the one it has"
    number = no_number(text)
    if number:                                                                            # '0603R', '1206 ohm', '047uF'
        return (f"{said} has {number!r} where the number of its value would be, " + ("which is a chip size" if number in IMPERIAL or number in METRIC else
                "a number that begins with a zero") + ": the value is not known; write it like 10k, 4k7 or 100nF")
    word = unread_multiplier(text) or (unread_multiplier(text.lower()) if cat != "Resistors" else "")   # '100 NFOO'
    if word and parse_value(text) is None:
        return (f"{said} has {word[:20]!r} after its number, which is not read as a multiplier and a unit: the value is "
                "not known; write it like 10k, 4k7 or 100nF")
    two = several_values(cat, value)
    if two:
        return (f"{said} names more than one value ({two[0]!r} and {two[1]!r}): one part has one value; write the one it "
                "has, or give each value its own line" + ("; if it is one number, write it without the space or comma"
                                                          if re.search(r"(?<!\d)\d{1,3}(?:\s\d{3}(?!\d)|,\d+)", text) else ""))
    return None


# capitals only: DigiKey's 'MOHM' and 'MF' are milli ('RES SMD 180 MOHM 1%'), an old list's 'MF' micro, others' 'MOHM' mega
CAPITAL_M = re.compile(r"\d\s*(M(?:OHMS?|F))(?![A-Za-z0-9])")


def generic_passive_hold(cat, value="", description="", other=(), cells=()):
    """Why a resistor or capacitor line with NO part number is not released as a generic chip of its value and size
    (review 2026-11-23, 1.1), or None. Its Value and Description are read whole (unread_words): a word that names
    another build, or a code that is not understood ('tantalum', 'x4', 'array', 'TAN'), holds it, and the hold names
    the word. other: texts written for other reasons (the item's own footprint texts, a description from another
    source): there only words that say polarized or more than two terminals count. cells: the line's other cells,
    each with what its column is (bom_triage.line_cells: role, header, cell), read by cell_hold.
    Round 3: a part number written in the Value or Description that a maker's code reads (embedded_parts) must be of
    the size the line's footprint names and of the line's value, or the line contradicts itself."""
    kind = {"Resistors": "R", "Capacitors": "C"}.get(str(cat or "").replace("\\", "/").split("/")[-1])
    if not kind:
        return None
    what = "resistor" if kind == "R" else "capacitor"
    tail = "with no part number the part is not released as a generic one; give its part number"
    from .kicad_index import two_readings
    why = value_hold(cat, value, description)
    if why:
        return why
    if kind == "C" and re.fullmatch(r"\s*0+(?:[.,]0+)?\s*", str(value)):
        return (f"the BOM line's Value {str(value).strip()[:60]!r} is zero, which no capacitor has: the value is not decided; write "
                "the one it has")
    if kind == "R":
        from .altium_export import description_value
        from .kicad_index import two_ohms
        said = str(value).strip() or description_value(description, "Resistors")     # (a list without a Value: the one the description names)
        ohms = two_ohms(said) or not str(value).strip() and next((o for w in str(description).split() if re.search(r"\d/\d", w) and (o := two_ohms(w))), None)
        if ohms:
            where = f"Value {said[:60]!r}" if str(value).strip() else f"Description {str(description).strip()[:60]!r} says {said!r}, which"
            return (f"the BOM line's {where} reads two ways, {ohms[0]} ohm or {ohms[1]} ohm, and with no part number nothing says which: write "
                    f"{ohms[0]}R or {ohms[1]}R, or give its part number")
    else:
        both = two_readings(str(value).strip().replace(".", ",", 1)) if re.match(r"\s*[1-9]\d{0,2}\.\d\d0(?!\d)", str(value)) else None
        if both:                                                             # '4.700 pF', as a German list writes 4700 pF
            return (f"the BOM line's Value {str(value).strip()[:60]!r} reads two ways, {both[0]} or {both[1]}: a point there can be a decimal or a thousands "
                    "point, and with no part number nothing says which; write it without the point")
    if kind == "C" and re.search(r"\d\s*mF(?![A-Za-z0-9])", str(value)):
        return (f"the BOM line's Value {str(value).strip()[:60]!r} has 'mF' after its number, which is not read as a multiplier and a unit (milli or micro): "
                "the value is not known; write it like 100nF or 4.7uF")
    big = CAPITAL_M.search(str(value))
    if big:
        return (f"the BOM line's Value {str(value).strip()[:60]!r} has {big.group(1)!r} after its number, which is not read as a "
                "multiplier and a unit (milli or mega): the value is not known; write it like 5mΩ, 1M, 4k7 or 100nF")
    for name, text in (("Value", value), ("Description", description)):
        left = unread_words(text, kind)
        if left:
            return (f"the BOM line's {name} {str(text).strip()[:60]!r} says {left[0]!r}, which is not read as part of a "
                    f"plain two-pad chip {what} (value, tolerance, rating, dielectric, size): with no part number the "
                    "part is not released as a generic one; give its part number, or take the word out if it is a "
                    "plain chip")
    lands = [t for t in other] + [c for role, _, c in cells if role == "footprint"]
    sizes = {z for z in (chip_size(t, strict=True, kind=kind) for t in lands) if z and not str(z).startswith("conflict")}
    if "1210" in sizes and re.search(r"(?i)(?<![\d.])1210\s*(?:[km]?(?:R|ohms?|[" + _OHM + r"])|[km])(?![a-z0-9])", str(value)):   # (the one size that is a
        return (f"the BOM line's Value {str(value).strip()[:60]!r} reads two ways, 1210 as the size of its footprint or as the number of its value, and with no "     # value
                "part number nothing says which: write it like 1k21 or 10k")                                                      # too: E96)
    for name, text in (("Value", value), ("Description", description)):
        for chunk, _, size, v in embedded_parts(text, kind)[0]:
            if sizes and size not in sizes:
                return (f"the BOM line's {name} names the part number {chunk}, a {size} chip, but its footprint is "
                        f"{'/'.join(sorted(sizes))}: the line names two sizes; {tail}")
            mine = _line_value(value if name == "Description" else str(value).replace(chunk, " "), kind)
            if v is not None and mine is not None and abs(v - mine) > 0.011 * max(abs(v), abs(mine)):
                return (f"the BOM line's {name} names the part number {chunk}, whose code reads another value than "
                        f"the line's Value {str(value).strip()[:40]!r}: the line names two parts; {tail}")
    for text in other:
        t = str(text or "")
        word = multi_terminal(t, plain=kind == "R") or (polar_word(t) if kind == "C" else None)
        if word:
            return f"the BOM line says {word!r} ({t.strip()[:60]!r}): not a plain two-pad chip {what}; {tail}"
    for role, header, cell in cells:
        why = cell_hold(kind, role, header, cell, lands, value)
        if why:
            return f"{why}; {tail}"
    return None


def stated_value(text, kind):
    """The word of a resistor's or capacitor's Value cell that is its value, as read_value reads it: '0.1uf' of 'CAP CER 0.1UF 50V X7R 0805', '10K' of
    'R_10K_0603', '4u7' of '4U7'. '' when the cell names none, more than one, or one that reads two ways ('CAP 4,700pF'); a number without a unit is none
    ('CAP 104', 'Resistor 4'), nor is one behind an R ('RES R100'). Whether the other words are a plain part's is another question (unread_words)."""
    from .kicad_index import short_units, two_readings
    from .librarian import passive_value
    cat, found = {"R": "Resistors", "C": "Capacitors"}[kind], {}
    for tok in _value_words(short_units(text)):
        if not re.match(r"\d{1,4}(?!\d)", tok) or tok.isdigit() or not _VALUE_TOKEN.fullmatch(tok) or kind == "C" and re.fullmatch(r"\d+[A-Za-z]\d{3,}", tok):
            continue                                                  # (2N7002 is no 2.7 nF, 8890345R no resistance)
        for spelt in (tok, tok.lower()) if kind == "C" else (tok,):
            v = passive_value(spelt, cat)
            if v is not None:
                found.setdefault(f"{v:.6g}", spelt)
                break
    said = next(iter(found.values()), "")
    return said if len(found) == 1 and not two_readings(said) and not (kind == "C" and "0" in found) and not several_values(cat, text) else ""


def _line_value(text, kind):
    """The value a Value cell states, in base units, or None: the first value word of it ('10k' of '10k 1% 0603')."""
    from .kicad_index import parse_value, short_units
    for tok in _value_words(short_units(text)):
        if (_VALUE_TOKEN.fullmatch(tok) or re.fullmatch(r"\d+(?:[.,]\d+)?", tok)):
            v, unit = parse_value(tok, with_unit=True)
            if v is not None and unit in ("", "R" if kind == "R" else "F"):
                return v
    return None


# what the header of an unmapped column says its cells are (round 3, A2 / A3). An attribute of the part itself: its
# cells are read whole, like the Description
_ATTR_HEADER = re.compile(r"(?<![a-z])(?:type|kind|case|size|package|pack|pkg|style|mount\w*|tech\w*|dielectric|"
                          r"material|construction|polar\w*|categor\w*|class|family|comments?|desc\w*|details?|"
                          r"designation|name|part|value|val)(?![a-z])")
# a count of what is inside one body: a number above two there is a part with more than two terminals
_COUNT_HEADER = re.compile(r"(?<![a-z])(?:pins?|pads?|leads?(?! ?(?:time|free))|terminals?|terminations?|contacts?|elements?|"
                           r"resistors?|capacitors?|channels?|circuits?|ways?|poles?|sides?|"
                           r"(?:res|caps?|parts?|pcs|pieces|qty|quantity|units?|devices?) per (?:package|pkg|pack|part|body|case|device|chip))(?![a-z])")
_UNIT_HEADER = re.compile(r"(?<![a-z])(?:gangs?|units?|sections?|elements?|channels?|circuits?|poles?)(?![a-z])")
_CLEAR_NO = re.compile(r"(?i)\s*(?:|no|n|false|f|nein|non|none|0+(?:[.,]0+)?|-+|—|n\s?/\s?a|not?[ _-]polari[sz]ed|"
                       r"(?:non|un)[ _-]?polar\w*|np)\s*")


# a column of numbers, links or names that identify the part somewhere (an order number, a link, a library): no words
# of the part ('Mouser Part Number', 'Supplier Part', 'Footprint Name', 'LCSC Part #'; 'Case Code' is a case)
_ID_HEADER = re.compile(r"(?<![a-z])(?:number|no|nr|num|pn|sku|id|ref|reference|link|url|datasheet|footprint|library|lib|"
                        r"supplier|vendor|distributor|seller|digi ?key|mouser|lcsc|jlc\w*|farnell|newark|rs|tme|arrow|"
                        r"(?:order|part|stock|item|catalog|product) code)(?![a-z])")


def _hdr(text):
    return re.sub(r"[^a-z0-9]", "", str(text or "").lower())


def _camel(text):
    """'ResChip' -> 'Res Chip', 'CapCer' -> 'Cap Cer': the words of a name written in camel case."""
    return re.sub(r"(?<=[A-Za-z][a-z])(?=[A-Z])", " ", str(text or ""))        # (not the unit of '22uF')


def header_words(header, lower=True):
    """A header as words: 'PinCount' -> 'pin count', '# Pins' -> 'number pins', 'Res_per_pkg' -> 'res per pkg'; '\u7c7b\u578b' (type) as
    the English header it means."""
    from .bom_triage import FOREIGN_HEADERS, _fold
    header = FOREIGN_HEADERS.get(_fold(header), header)
    h = re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", str(header or "").replace("#", " number "))
    return " ".join(re.sub(r"(?i)^num(?=pins?|pads?|leads?|term|elem|res|cap)", "num ", w)
                    for w in re.split(r"[\W_]+", h.lower() if lower else h) if w)


# A note that says the part itself is no plain resistor: 'NTC, 10k at 25C', 'Contrast trimmer', 'Thermistor near U3'.
# Not one that speaks of such a part beside it, as real notes do: 'NTC pullups' (another noun follows), 'near the
# varistor', '**no thermistor**', 'Pull-up NTC' (_BESIDE before it), 'NTC on the cell' (it is on something else).
_OTHER_R = (r"(?:[np]tcs?|thermistors?|varistors?|movs?|vdrs?|ldrs?|trimmers?|trim[ -]?pots?|poten[tcz]io?met\w+|pots?|potis?|"
            r"rheostats?|arrays?|networks?|r-?packs?|(?:widerstands)?netzwerke?)(?![\w-]*[^\W\d])")
_NOTE_HEADER = re.compile(rf"(?<![a-z])(?:{REMARKS}|info\w*|function|purpose|usage|used|role)(?![a-z])")
_NOTE_PART = re.compile(
    rf"(?i)(?P<before>.*?)(?<![\w-])(?P<part>{_OTHER_R}(?:[\s/]+{_OTHER_R})*)(?P<after>(?:\s+(?:resistors?|sensors?|fuses?|type|"
    r"temp\w*|sm[dt]|chip|ohms?|beta|b=?\d\S*|[@~±+]*\d\S*|[@~±+]+))*[\s.!?*]*"
    r"(?:$|\s(?:for|near|at|to|or|with|by|close|next|beside|under|across)\s))?")
_BESIDE = re.compile(r"(?i)(?<![a-z])(?:no|not|non|see|like|as|use|do|without|instead|replac\w*|for|to|of|the|near|by|beside|next|close|with|from|via|"
                     r"across|between|against|on|in|and|than|if|when|match\w*|sets?|gate|base|pull\w*|bias|series|parallel|divider)(?![a-z])")


# 'RC network', 'LED array', 'WiFi / Network' name the circuit or another part, 'resistor array', '9-pin SIP network' this one: the
# word right before tells
_GROUP = re.compile(r"(?i)(?:arrays?|networks?|netzwerke?)$")
_OWN_GROUP = re.compile(r"(?i)res(?:istors?|istances?|istive)?|cap(?:acitor)?s?|rn?|chips?|sm[dt]|thick|thin|films?|isolated|buss?ed|bus|ohms?|\d.*|"
                        r"[kmx]\d*|pins?|pads?|[sd]i[lp]|elements?|quad|dual|octal|concave|convex")


def note_part(text, use=False):
    """The other kind of resistor a note says the part is ('NTC', 'trimmer'), or None (see _NOTE_PART). The first piece
    of the note that names one decides. use: the column says what the part is for ('Function: Network' is the circuit)."""
    for piece in re.split(r"[,;:|()\n]|\s-\s|\.\s", _URL.sub(" ", str(text or ""))):
        m = _NOTE_PART.match(piece.strip(" *_\"'"))
        if m:
            before = re.sub(r"(?i)\bat\s+[-+]?\d\S*", " ", m.group("before"))
            if _GROUP.search(m.group("part")):
                word = (re.findall(r"[^\W_]+", before) or [""])[-1]
                if word and not _OWN_GROUP.fullmatch(word) or use and _GROUP.fullmatch(str(text).strip(" *_.!?")):
                    return None
            return m.group("part") if m.group("after") is not None and not _BESIDE.search(before) else None
    return None


def cell_hold(kind, role, header, cell, lands=(), value=""):
    """Why one cell of a no-part-number resistor's or capacitor's line, beside its Value and Description, holds the
    line, or None (review 2026-11-23 round 3, A2 / A3 / B3). role says what the column is (bom_triage.line_cells):
      footprint: the words that say polarized or more than two terminals (the land itself is read by footprint_for);
      symbol:    the cell names the schematic symbol the row was drawn with (LibRef, KiCad's LibPart, EAGLE's Device):
                 it must be the plain symbol of the kind and nothing more, once the row's own footprint name is taken
                 out of it (EAGLE's 'C-EUC0603' is symbol C-EU on package C0603). 'Device:CP', 'Res Adj1', 'Cap Var',
                 'Device:Thermistor_NTC' are other parts;
      number:    what was typed as the part number and is none (bom_triage.drop_non_part_number): the plain name of
                 the kind ('RES', 'Capacitor'), 'any ...' or the line's own size and value, and nothing more;
      maker:     the Manufacturer cell: a word or a series that says polarized ('AVX TAJ series');
      admin:     a column on how the part is bought or used (Function, Notes, Supplier): only the words of a
                 capacitor's + side and of another technology, not counts of elements ('RC filter', '4 pin header'),
                 and a note that says the part is a thermistor, a varistor or a trimmer (note_part);
      said:      any other column: its header is read with every cell that is not a clear no ('Polarized: Yes.',
                 'Total Pins: 8', 'Case: A'); a column on what the part is (Type, Case, Mounting, Comment) is read
                 whole like the Description, another one for the words that say polarized or more than two terminals."""
    from .bom_triage import package_header
    from .mpn_decode import _CIRCUIT_HEADER, decode
    what = "resistor" if kind == "R" else "capacitor"
    c = str(cell or "").strip()
    if not c:
        return None
    where = f"the BOM line's {header} {c[:60]!r}"
    polar = lambda t: (polar_word(t) or ("+" if _PLUS_MARK.search(t) or t.strip() == "+" else None)) if kind == "C" else None
    tech = lambda t: next((w for w in re.findall(r"[A-Za-zÀ-ɏ]{4,}", t) if _BUILD_WORD[kind].search(_no_accents(w).lower())), None)
    if role == "footprint":
        word = multi_terminal(c) or polar(c) or ("CP" if kind == "C" and polar_size_prefix(c) else None)
        return f"the BOM line says {word!r} ({c[:60]!r}): not a plain two-pad chip {what}" if word else None
    if role == "number":
        from .bom_triage import DITTO
        if DITTO.fullmatch(c):
            return f"the part number cell says {c[:60]!r}: the part number of a line above, which is not read: write it out"
        if polar(c):                                         # '3216-18', a tantalum's case: no letter in it
            return f"the part number cell says {c[:60]!r}, which is no part number and more than the name of a plain {what}"
        size, sizes = chip_size(c, strict=True, kind=kind), {chip_size(x, strict=True, kind=kind) for x in lands} & set(IMPERIAL)
        if size in IMPERIAL and sizes and size not in sizes:
            return f"the part number cell says {c[:60]!r}, but the footprint is {'/'.join(sorted(sizes))}: the line names two sizes"
        said, mine = _line_value(stated_value(c, kind), kind), _line_value(value, kind)                  # 'R_0603_10k' beside 22k
        if said is not None and mine is not None and abs(said - mine) > 0.011 * max(said, mine):
            return f"the part number cell says {c[:60]!r}, but the Value is {str(value).strip()[:40]!r}: the line names two values"
        rest = re.sub(r"(?i)^\W*(?:any|generic|various|standard|std)(?![a-z])", " ", c)    # 'ANY (within parameters)'
        if rest != c and not unread_words(rest, kind) or not cell_hold(kind, "symbol", header, c, lands):
            return None
        return f"the part number cell says {c[:60]!r}, which is no part number and more than the name of a plain {what}"
    if role == "symbol":
        from .altium_project import is_vault_id
        c0 = _not_rescued(c)
        names = [c0]
        for land in sorted({_strip_lib(str(x or "")).strip() for x in lands} - {""}, key=len, reverse=True):
            if len(land) >= 4 and land.lower() in c0.lower():        # EAGLE: the device's name ends in its package's
                j = c0.lower().index(land.lower())
                names.append(c0[:j] + " " + c0[j + len(land):])
                break
            pre = os.path.commonprefix([land.lower(), c0.lower()])   # .. both under the library's name ('LIB_RR0402' is
            pre = pre[:max(pre.rfind("_"), pre.rfind("-")) + 1]      # device R on package R0402 of 'LIB_')
            if len(pre) >= 4 and len(land) - len(pre) >= 4 and c0.lower().endswith(land.lower()[len(pre):]):
                names.append(c0[len(pre):len(c0) - (len(land) - len(pre))])
                break
        if re.fullmatch(r"(?i)C\d{5,8}", c0.strip()):                # LCSC's order number in the column: no symbol's name
            return None
        found, rest = embedded_parts(c0, kind)                       # '10NF-C0603C103K5RACTU': a symbol named after a
        if found and (not re.search(r"[A-Za-z]", rest) or not unread_words(rest, kind, strict=True)):   # chip of the kind
            return None
        # a size code with letters before it that are no prefix of this kind ('R-EU_M0805': EAGLE's MELF) is a land
        # the symbol's name carries, and letters with a number after them ('R2', 'CP1') another drawing: never a value
        odd = lambda n: any(g and (len(g.group(2)) < 3 or (g.group(2) in IMPERIAL or g.group(2) in METRIC) and not (
            _SIZE_TOKEN.fullmatch(x) and not size_prefix_clash(x, kind)))
            for x in _SPLIT.split(n) for g in [re.fullmatch(r"([A-Za-z]+)(\d{1,5})", x.strip(".,"))])
        if is_vault_id(c) or _hdr(c) in ("", "libref", "symbol", "device", "none", "na") or any(
                plain_symbol_name(n, kind) or not re.search(r"[A-Za-z]", n)
                or not (odd(n) or unread_words(_camel(n), kind, strict=True)) for n in names):
            return None                                   # (an Altium vault id or the column's own name names no symbol)
        return (f"{where} is not the plain {what} symbol (another symbol, such as a polarized, adjustable, tapped or "
                f"array part, has other pins): not a plain two-pad chip {what}")
    if role == "maker" or kind == "C" and re.search(r"(?<![a-z])(?:series|serie|family|range)(?![a-z])", header_words(header)) and \
            POLAR_CAP.match(_norm(c)):                    # a series code ('TAJ', 'T491') or a part number, not a name
        word = polar(c) or (next((w for w in re.split(r"[\s,;/()]+", c) if POLAR_CAP.match(_norm(w)) and len(w) >= 3
                                  and (len(w) <= 4 or re.search(r"\d", w))), None) if kind == "C" else None)
        return f"{where} says {word!r}: a capacitor with a + side, not a plain two-pad chip {what}" if word else None
    use = bool(re.search(r"(?<![a-z])(?:function|purpose|usage|used|role)(?![a-z])", header_words(header)))
    if (_NOTE_HEADER.search(header_words(header)) or not _CIRCUIT_HEADER.search(header_words(header))) and (word := note_part(_no_accents(c), use)):
        return f"{where} says {word!r}: not a plain two-pad chip {what}"
    if kind == "C" and POLAR_CAP.match(_norm(c)) and (re.fullmatch(r"(?=(?:\D*\d){3})[A-Za-z0-9]{9,}", c) or (decode(c) or {}).get("kind") == "CP"):
        return f"{where} is the part number of a capacitor with a + side: not a plain two-pad chip {what}"      # (under any title)
    if role == "admin":
        word = polar(c) or tech(c)
        return f"{where} says {word!r}: not a plain two-pad chip {what}" if word else None
    hw = header_words(header)                             # ---- any other column
    if _CLEAR_NO.fullmatch(c):
        if re.search(r"(?<![a-z])(?:non|un) ?polar", hw) and kind == "C" and re.fullmatch(r"(?i)\s*(?:no|n|false|f|nein|non|0)\s*", c):
            return f"{where}: polarized, not a plain two-pad chip {what}"       # 'Non-polarized: no'
        return None
    said = polar(hw) or (kind == "C" and re.search(r"polar", hw) and "polar") or multi_terminal(hw) or \
        (kind == "C" and tech(hw)) or None
    if said:                                              # 'Polarized: Yes.', 'Polar: 1', 'Array: x', 'Tantalum: P'
        return f"{where}: the column says {said!r} and the cell is no clear no: not a plain two-pad chip {what}"
    num = re.fullmatch(r"\s*(\d+)(?:[.,]0+)?\s*(?:pcs?|pins?|x)?\s*", c, re.I)
    if num and (_COUNT_HEADER.search(hw) and int(num.group(1)) > 2 or
                (_UNIT_HEADER.search(hw) or " per " in f" {hw} ") and int(num.group(1)) >= 2
                and not re.search(r"(?<![a-z])(?:price|cost|board|pcb|order|reel|unit price)(?![a-z])", hw)):
        return (f"the BOM line says '{num.group(1)} {header_words(header, lower=False)}', a count of what is in one "
                f"part: more than a plain two-pad chip {what}")
    if _ATTR_HEADER.search(hw) and not _ID_HEADER.search(hw) and not (
            re.search(r"(?<![a-z])name(?![a-z])", hw) and hw not in ("name", "part name", "component name")):   # 'Type: MELF', 'Case: A', 'Mounting: THT', 'Comment: array'
        glue = " ".join(w for w in hw.split() if w in _CASE_WORD)       # 'Case: C' is a case letter, not 'C'
        left = unread_words(f"{glue} {c}" if glue and re.search(r"(?<![A-Za-z0-9])[A-Za-z](?![A-Za-z0-9])", c) else c, kind)
        if left and package_header(header) and chip_size(c, strict=True, kind=kind) in IMPERIAL:      # 'C_0402_1005Metric', 'C0603K': a name of the
            left = unread_words(c, kind, footprint=True)                                              # land, read as the footprint cell is
        if left:
            return (f"{where} says {left[0]!r}, which is not read as part of a plain two-pad chip {what} (value, "
                    "tolerance, rating, dielectric, size)")
    text = _URL.sub(" ", c)                               # (the words of a web address are no words of the part)
    word = multi_terminal(text, plain=kind == "R") or polar(text)
    return f"the BOM line says {word!r} ({header}: {c[:60]!r}): not a plain two-pad chip {what}" if word else None


def _not_rescued(name):
    """KiCad's rescued symbols ('proj-cache:R-RESCUE-proj', 'C-proj-rescue') by the symbol's own name: R, C."""
    if not re.search(r"(?i)-rescue", str(name or "")):
        return name
    return re.sub(r"(?i)-RESCUE-.*$|^(.{1,12}?)-.+-rescue$", r"\1", _strip_lib(name))


_SYMBOL_WORD = {"R": "r res resistor resc", "C": "c cap capacitor capc", "L": "l ind inductor"}   # (IPC's RESC / CAPC)
_SYMBOL_PLAIN = set("small us eu device generic smd chip np semi ceramic nooutline".split())   # (Altium's 'Cap Semi',
#                                                                         EAGLE's 'CAP_CERAMIC0805-NOOUTLINE')


def plain_symbol_name(text, kind):
    """A cell names the plain schematic symbol of the kind and nothing more ('Device:R', 'R_Small', 'R_US', Altium's
    'Res1' / 'Res2' / 'Res3' / 'RES', 'Cap', 'R-EU_R0603'): two lines drawn with two such symbols are one part (review
    2026-11-23 round 2, I3). Any other word ('Res Pack4', 'C_Polarized', 'Cap Pol1') is not plain.
    Round 3: a digit at the end is part of the name. Only Altium's numbered resistors are the same two-pin part
    ('Res1', 'Res2', 'Res3'); 'Cap2' is another drawing (used for electrolytics), 'C2' / 'CP1' / 'R2' are not known."""
    own = set(_SYMBOL_WORD.get(kind, "").split())
    toks = [x for x in re.split(r"[\s_\-/.,;()]+", _camel(_strip_lib(_not_rescued(text)))) if x]
    if not own or not toks:
        return False
    word = lambda tok: re.sub(r"(?i)^(res)[1-3]$", r"\1", tok).lower() if kind == "R" else tok.lower()
    named = False
    for tok in toks:
        m = _SIZE_TOKEN.fullmatch(tok)
        if m and (m.group(2) in IMPERIAL or m.group(2) in METRIC):
            if size_prefix_clash(tok, kind):
                return False
            named |= _PREFIX_KIND.get((m.group(1) or "").upper()) == kind      # 'CAP0603': the kind and its size
            continue
        g = re.fullmatch(r"([A-Za-z]+)(\d{4,5})", tok)               # EAGLE: 'RESISTOR0603', 'C-EUC0603' (C-EU on C0603)
        if g and (g.group(2) in IMPERIAL or g.group(2) in METRIC) and (
                g.group(1).lower() in own or re.fullmatch(r"(?i)(?:eu|us)" + re.escape(kind or ""), g.group(1))):
            named = True
            continue
        if g and (g.group(2) in IMPERIAL or g.group(2) in METRIC) and g.group(1).lower() in _SYMBOL_PLAIN:
            continue                                                 # (EAGLE: CERAMIC0805, SMD0603)

        if re.fullmatch(r"(?i)(?:eu|us)" + re.escape(kind or "-"), tok):
            named = True
            continue
        if word(tok) not in own | _SYMBOL_PLAIN:
            return False
        named |= word(tok) in own
    return named


# a land named KiCad's way after a maker or series (L_Wuerth_WE-PD-Typ-LS_1210, R_Shunt_..): its own land, whatever
# chip code it ends in; 'R_0603', 'RES_0603', 'R_SMD_0603' name the size
MAKER_LAND = re.compile(r"^(?:R|C|CP|L|LED|D|FB|Fuse)_(?!(?:SMD|Chip|Small)_)[A-Za-z][^_]*_")
# a KiCad chip name with more after its metric code ('L_0603_1608Metric_Kelvin', '.._1608Metric_typo'): a land KiCad
# names otherwise (the hand-solder / castellated variants) or one it does not have, never the plain chip
CHIP_SUFFIX = re.compile(r"^(?:R|C|CP|L|LED|D|FB|Fuse)_\d{4,5}_\d{4,5}Metric_.", re.I)


def own_land_name(text):
    """A footprint field that names a land of its own rather than a bare chip size, whatever chip code it carries
    (R-FX10-1): a maker's / series land named KiCad's way (L_Bourns_SRR1210, R_Shnt_Vishay_WSK2512, even misspelt), a
    multi-pad or other part (NOT_CHIP), a land variant, or a KiCad chip name with a suffix. Not in the index, such a
    land is held, never built as the chip its code names."""
    n = _strip_lib(text).strip()
    return bool(n and (MAKER_LAND.match(n) or CHIP_SUFFIX.match(n) or NOT_CHIP.search(n) or LAND_VARIANT.search(n)))
# a diode package name (SMA, SMB ...) in an RF connector's or a variant's name: not the diode land
NOT_DIODE = re.compile(r"(?<![A-Za-z])(jack|plug|edge[ _-]?mount|coax\w*|connector|receptacle|vertical|horizontal|"
                       r"modified|bulkhead)(?![a-z])", re.I)
# KiCad land variants (bigger hand-solder pads, vias in the exposed pad, other mask / pull-back): never the plain land
LAND_VARIANT = re.compile(r"(?<![A-Za-z])(Hand[_ -]?Solder(?:ing)?|ThermalVias|PullBack|TopTented|(?:\d+x)?Mask\d[\d.]*x[\d.]+(?:mm)?)(?![A-Za-z])", re.I)


# ---------------------------------------------------------------- the table
@functools.lru_cache(maxsize=1)
def table():
    with gzip.open(TABLE, "rt", encoding="utf-8") as f:
        return json.load(f)


def packages():
    return table()["packages"]


@functools.lru_cache(maxsize=1)
def kicad_names():
    """Every footprint name in kicad-footprints (package_specs/kicad_footprint_names.txt.gz, names only) -> {name:
    library}. A text that is one of them names that footprint's own land (footprint_for). Empty when the file is
    missing."""
    try:
        with gzip.open(KICAD_NAMES, "rt", encoding="utf-8") as f:
            return dict(reversed(ln.strip().split(":", 1)) for ln in f if ":" in ln and not ln.startswith("#"))
    except OSError:
        return {}


def _entry(name):
    """The table's entry `name`, KiCad's plain DIP land for a DIP-<n>_W7.62mm / _W15.24mm name the table does not
    hold (dip_entry) or one of KiCad's in-line bridge lands (bridge_entry): those two are built only by their rescues,
    never searched by identify. KeyError for any other name."""
    e = packages().get(name) or dip_entry(name) or bridge_entry(name)
    if e is None:
        raise KeyError(name)
    return e


def spec(name):
    """Table entry -> footprint_gen spec (a fresh copy with its name)."""
    e = _entry(name)
    s = {k: v for k, v in json.loads(json.dumps(e)).items() if k != "lib"}
    s["name"] = name
    return s


def kicad_ref(name):
    return f"{_entry(name)['lib']}:{name}"


# ---------------------------------------------------------------- plain DIP (KiCad's Package_DIP lands)
# KiCad draws every plain DIP the same way: round 1.6 mm pads on 0.8 mm holes (datasheet.standard_dip_holes uses the
# same), 2.54 mm apart, pin 1 marked, two rows. Its row spacing is the one fact a name like "DIP-40" leaves open
# (KiCad has DIP-40_W15.24mm and DIP-40_W25.4mm), so these lands are never in the table identify searches (_generic
# has none) and a bare "DIP-40" names none. The table holds KiCad's generated DIP-<n>_W7.62 / 10.16 / 15.24mm lands
# (pin 1 roundrect, as KiCad's generator now draws it) under their full names, which give the rows: a BOM's KiCad
# name, or a part search's case '16-DIP (0.300", 7.62mm)' (dip_case, dip_plain). dip_entry draws the other names
# KiCad has (pin 1 square, as in KiCad's hand-drawn DIP-32_W7.62mm). The DIP rescue takes the rows from the body
# the datasheet prints (dip_rescue).
DIP_ROWS = ((6.0, 7.4, 7.62), (12.3, 15.3, 15.24))     # JEDEC body width E1 (MS-001 300 mil, MS-011 600 mil) -> rows
DIP_NAME = re.compile(r"^DIP-(\d{1,2})_W(7\.62|15\.24)mm$")
PLAIN_DIP = re.compile(r"^(?:P|C|CER)?DIP[-_ ]?(\d{1,2})$", re.I)
# KiCad's way of writing a DIP's sizes behind its name, as the reads do (16550: "PDIP-40_13.97x52.58mm", 27C256:
# "DIP-28_W15.24mm"): the same plain DIP, with sizes that must be this one's (_name_sizes)
DIP_SIZED = re.compile(r"^(?P<dip>[A-Z]*DIP[-_ ]?\d{1,2})(?:_(?P<a>\d+(?:\.\d+)?)x(?P<b>\d+(?:\.\d+)?)mm|_P(?P<p>\d+(?:\.\d+)?)mm|"
                       r"_W(?P<w>\d+(?:\.\d+)?)mm){1,3}$", re.I)
# a DIP the datasheet does draw, but with no hole or land: the row spacing by its lead span at the shoulders (JEDEC E:
# 0.300-0.325 in on MS-001, 0.600-0.625 in on MS-011; a gull-wing or a 10.16 mm lead form spans far more)
DIP_SPANS = {7.62: (7.36, 8.3), 15.24: (14.98, 15.9)}
DIP_DRAWN_SIZES = {"lead_span", "terminal_width"}      # the lead sizes a through-hole DIP's outline gives
DIP_NO_COPPER = re.compile(r"\s*(?:drill|holes?|land(?:[_ ](?:diameter|pattern))?|pad[_ ]?(?:table|sizes?|diameter)|height(?:_max)?)\b", re.I)
# words that say the part is another lead form of a DIP body (gull-wing, shrink) or a kind of part sold in lead-form
# options its own datasheet draws (optocouplers: 7.62, 10.16 mm or gull-wing leads on one body), DIP switches, sockets
DIP_FORM = re.compile(r"(?i)gull[\s-]*wing|(?<![a-z])sm[dt](?![a-z])|surface[\s-]*mount|shrink|(?<![a-z])s{1,2}dip(?![a-z])|"
                      r"(?<![a-z])smdip|opto|photo|coupler|isolat|relay|bridge|rectifier|dip[\s-]*switch|socket|"
                      r"400[\s-]*mil|0?\.400\s*(?:\"|in)|10\.16\s*mm|wide[\s-]*(?:lead|row|body)")
# another package in a part search's own words for this part (case as written: "so" is also an English word)
LISTED_SO = re.compile(r"(?<![A-Z])(?:[HTVQM]?T?SSOP|MSOP|TSOP|QSOP|SOIC|SOP|SOJ|SO|[UVWTX]?[DQ]FN|[UVWTX]?SON|"
                       r"[LTVHMP]?QFP|C?QFP|LFCSP|WLCSP|CSP|PLCC|LCCC?|C?FP|BGA|SOT|SMD|SMT)(?=[-\s(]?\d|\b)")
# what a read gives only from a drawing of the leads or lands: then what it read decides, not the rescue
DIP_READ_GEOMETRY = ("lead_span", "lead_span_y", "inner_span", "pitch_y", "terminal_length", "terminal_width", "drill",
                     "land_diameter", "ball_diameter", "exposed_pad", "tab", "cols", "rows", "joined_pins")


def dip_entry(name):
    """KiCad's Package_DIP:DIP-<n>_W7.62mm / DIP-<n>_W15.24mm as a table entry (a pad table with KiCad's pads and the
    body its fab layer draws), or None for any other name, an odd pin count or a name KiCad does not have."""
    m = DIP_NAME.match(str(name or ""))
    if not m or int(m.group(1)) < 4 or int(m.group(1)) % 2 or kicad_names().get(name) != "Package_DIP":
        return None
    n, row = int(m.group(1)), float(m.group(2))
    half = n // 2
    pad = lambda num, x, y: {"number": str(num), "x": x, "y": round(y, 4), "w": 1.6, "h": 1.6, "type": "tht",
                             "drill": 0.8, "shape": "rect" if num == 1 else "circle"}
    pads = [pad(i + 1, 0.0, i * 2.54) for i in range(half)] + \
        [pad(half + i + 1, row, (half - 1 - i) * 2.54) for i in range(half)]
    inset = 0.635 if row < 10 else 0.255            # KiCad's fab body: 6.35 mm wide on 7.62 rows, 14.73 on 15.24
    return {"lib": "Package_DIP", "package_type": "custom", "pin_count": n, "courtyard_excess": 0.25,
            "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1", "footprint_origin": "pin1", "pads": pads,
                          "body": {"x1": inset, "y1": -1.27, "x2": round(row - inset, 4),
                                   "y2": round((half - 1) * 2.54 + 1.27, 4)}},
            "source": {"drawing": f"KiCad's Package_DIP:{name} (plain DIP, 2.54 mm pitch, {row:g} mm rows)"}}


def dip_rescue(read, package, pins, bodies, said=(), listed=None):
    """A plain DIP the datasheet draws nowhere (16550: TI's PC16550D sheet prints "PDIP (40) 52.58 mm x 13.97 mm" in
    its device table and only the PLCC's outline) -> (KiCad's DIP-<n>_W<row>mm, how) or (None, why). Every one of:
    the read found no drawing (no land, no pad table, no pin places, no lead or land sizes: DIP_READ_GEOMETRY) and
    names no other package type, the BOM's package is a plain DIP of n >= 8 pins (DIP-40, PDIP40, CDIP-20; fewer pins
    are mostly optocouplers and bridges, drawn in their own datasheets with lead-form and pitch options) and the read's
    own name is that or nothing, no lead-form or part-kind word (DIP_FORM) in the read's description, drawing or
    source or in what the part search says (said, which names no other package either: LISTED_SO; listed: the land its
    case names, which must be this one), the read's pin table numbers exactly 1..n, the PDF prints exactly one body
    for this package (bodies: dip_bodies), its width is a JEDEC DIP body's (6.0-7.4 mm: 7.62 rows; 12.3-15.3 mm: 15.24;
    nothing is inferred for 10.16, 22.86 or 25.4 mm rows), its length holds n/2 pins at 2.54 mm (a shrink DIP's
    1.778 mm pitch does not fit), any pitch or body the read gives is that DIP's too, and KiCad has the land. A
    lead-form option (an optocoupler's 10.16 mm rows) is drawn in its datasheet, so the read's drawing decides there,
    never this rescue (review 2026-12-08: a gull-wing read, a 1.778 mm pitch and a 600 mil body read against a 300 mil
    printed one all came out ready before these)."""
    n, why = _dip_plain(read, package, pins, said)
    return _dip_rows(read, n, bodies, listed) if n else (None, why)


def _dip_plain(read, package, pins, said=()):
    """dip_rescue's checks that need no page text -> (n, None) or (None, why)."""
    if read.get("land") or read.get("pad_table") or read.get("pin_positions"):
        return None, "the read found a drawing: its rows decide"
    if read.get("package_type") not in (None, "", "custom"):
        return None, f"the read names a {read.get('package_type')} package"
    if read.get("mount") not in (None, "", "tht"):
        return None, f"the read says {read.get('mount')} mount"
    m = PLAIN_DIP.match(str(package or "").strip())
    if not m:
        return None, "the BOM's package is no plain DIP-N"
    n = int(m.group(1))
    own = str(read.get("name") or "").strip()
    sized = DIP_SIZED.match(own)
    mo = PLAIN_DIP.match(sized.group("dip") if sized else own)
    if own and not (mo and int(mo.group(1)) == n):
        return None, f"the read names the package {own!r}, not a plain DIP-{n}"
    for text, src in ((" ".join(str(read.get(k) or "") for k in ("description", "drawing", "source")), "the read"),
                      (" ".join(str(x or "") for x in said or ()), "the part search")):
        hit = DIP_FORM.search(text) or (src == "the part search" and LISTED_SO.search(text))
        if hit:
            return None, f"{src} says {hit.group(0)!r}: a lead form or a kind of part a plain DIP land may not fit"
    geo = [k for k in DIP_READ_GEOMETRY if read.get(k) not in (None, "", [], {})]
    if geo and not (set(geo) == DIP_DRAWN_SIZES and _dip_drawn(read, n)):
        return None, f"the read gives {', '.join(geo)}: what it read decides, not this rescue"
    if n % 2 or n < 8 or read.get("pin_count") not in (None, n):
        return None, f"a DIP-{n} the read counts {read.get('pin_count')} pins" if n >= 8 and not n % 2 else \
            f"a DIP-{n}: below 8 pins (optocouplers, bridges) its own drawing decides"
    if sorted(map(str, pins or []), key=lambda v: (len(v), v)) != [str(i) for i in range(1, n + 1)]:
        return None, f"the read's pin table does not number exactly 1..{n}"
    return n, None


def _mm(read, k):
    """A read's dimension as (min, nom, max), or None when it gives none that can be measured."""
    try:
        return tuple(float(v) for v in F.dim(read[k])) if read.get(k) is not None else None
    except (KeyError, TypeError, ValueError, AttributeError, IndexError):
        return None


def _dip_drawn(read, n):
    """(width, length, rows) of a through-hole DIP whose outline the read gives in full while its datasheet prints no
    hole and no land (AM26LS31CN, TI's N package: body 6.10-6.60 x 18.92-19.69, lead span 7.62-8.26, lead 0.38-0.53,
    pitch 2.54; 110-part stand-in 2026-12-21: the read gave no pad table, as the drawing prints no nominal row spacing, and
    the part was held with nothing to build), else None. The rows are JEDEC's for that body and that lead span both
    (DIP_ROWS, DIP_SPANS), the lead fits KiCad's 0.8 mm hole, the body stays inside the one KiCad draws, and the read
    calls nothing unread but the hole, the pads and the height."""
    span, lead, pitch = (_mm(read, k) for k in ("lead_span", "terminal_width", "pitch"))
    body = [_mm(read, k) for k in ("body_width", "body_length")]
    if not (span and lead and pitch and all(body)) or abs(pitch[1] - 2.54) > 0.02 or not 0.2 <= lead[1] or lead[2] > 0.7:
        return None
    unread = [str(u) for u in read.get("unresolved") or []]
    if not any(re.match(r"\s*(?:drill|holes?)\b", u, re.I) for u in unread) or \
            not all(DIP_NO_COPPER.match(u) for u in unread):
        return None                                   # (the read must say the hole is not printed)
    w, ln = sorted(body, key=lambda d: d[1])
    for lo, hi, row in DIP_ROWS:
        s = DIP_SPANS[row]
        if lo <= w[0] and w[2] <= hi and s[0] <= span[0] and span[2] <= s[1] and \
                (n / 2 - 1) * 2.54 + 0.5 <= ln[0] and ln[2] <= n / 2 * 2.54 + 0.5:
            return w[1], ln[1], row
    return None


def _name_sizes(read, w, ln, row):
    """False when the sizes the read's own name carries (DIP_SIZED) are not this DIP's: its body within 0.6 mm, its
    pitch 2.54 mm, its rows."""
    m = DIP_SIZED.match(str(read.get("name") or "").strip())
    if not m:
        return True
    near = lambda v, x, tol: v is None or abs(float(v) - x) <= tol
    a, b = sorted((m.group("a"), m.group("b")), key=float) if m.group("a") else (None, None)
    return near(a, w, 0.6) and near(b, ln, 0.6) and near(m.group("p"), 2.54, 0.005) and near(m.group("w"), row, 0.005)


def _dip_rows(read, n, bodies, listed=None):
    """dip_rescue's rows from the one printed body -> (name, how) or (None, why)."""
    if len(bodies or []) != 1 or len(bodies[0] or []) != 2:
        return None, "the PDF prints no single body size for this package"
    try:
        w, ln = sorted(float(v) for v in bodies[0])
    except (TypeError, ValueError):
        return None, "the PDF's body size is no pair of numbers"
    row = next(((lo, hi, r) for lo, hi, r in DIP_ROWS if lo <= w <= hi), None)
    if not row:
        return None, f"a {w:g} mm wide body is no JEDEC 300 or 600 mil DIP"
    holds = lambda v: (n / 2 - 1) * 2.54 + 0.5 <= v <= n / 2 * 2.54 + 3
    if not holds(ln):
        return None, f"a {ln:g} mm long body does not hold {n // 2} pins at 2.54 mm"
    try:                                              # the read's own pitch and body, when it gives them, agree
        p, bw, bl = (F.dim(read[k]) if read.get(k) is not None else None for k in ("pitch", "body_width", "body_length"))
        if bw and bl and float(bw[1]) > float(bl[1]):   # a custom read gives X, Y (16550: 13.97 across, 52.58 along)
            bw, bl = bl, bw
        if p and abs(float(p[1]) - 2.54) > 0.05:
            return None, f"the read's pitch {p[1]:g} mm is no plain DIP's 2.54 mm"
        if bw and not all(row[0] <= float(v) <= row[1] for v in bw):
            return None, f"the read's body width {bw[1]:g} mm is not the printed {w:g} mm body's rows"
        if bl and not all(holds(float(v)) for v in bl):
            return None, f"the read's body length {bl[1]:g} mm does not hold {n // 2} pins at 2.54 mm"
    except (KeyError, TypeError, ValueError, AttributeError):
        return None, "the read gives a pitch or body the rescue cannot read"
    if not _name_sizes(read, w, ln, row[2]):
        return None, f"the read's own name {read.get('name')!r} gives other sizes than the printed {w:g} x {ln:g} mm body"
    name = f"DIP-{n}_W{row[2]:g}mm"
    if not dip_entry(name):
        return None, f"KiCad has no {name}"
    if listed and listed != name:
        return None, f"the part search's case names {listed}, not {name}"
    return name, f"plain DIP-{n}, pins 1..{n}, body {w:g} x {ln:g} mm printed for it -> {row[2]:g} mm rows"


def dip_bodies(texts, package):
    """The bodies the page texts print on a line that names this DIP package and no other (outline_docs' package
    tokens), each from that line alone: the line after it may be another package's (a CFP's body wrapped under a
    "PDIP (8)" line, review 2026-12-08), which outline_docs.printed_body would take as the same row."""
    from . import ds_route as DR, outline_docs as OD
    own = DR.package_tokens(str(package or ""))
    if not own:
        return []
    keep = []
    for t in texts or ():
        for ln in DR.norm_text(t or "").splitlines():
            toks = OD._pkg_toks(ln)
            if toks and all(OD._same_package(own, {x}) for x in toks) and not LISTED_SO.search(ln.upper()):
                keep.append(ln)                       # (a line that also names a package outline_docs has no token
    return OD._facts_of(keep)["bodies"]           # for, CFP or PLCC, may print that package's body)


def dip_job(read, pins, job, texts):
    """dip_rescue for a datasheet job (librarian.dip_land, crosscheck.held_anyway, crosscheck.standard_possible): the
    body the PDF's page texts print for the BOM's package, and what the part search says of the part (job
    search_description, search_package). texts: the page texts, or a function giving them, called only for a plain
    DIP that passes every check needing no text (a 1000-page PDF's text is not scanned for an LQFP)."""
    n, why = _dip_plain(read, job.get("package"), pins, (job.get("search_description"),))
    if not n:
        return None, why
    texts = texts() if callable(texts) else texts
    drawn = _dip_drawn(read, n) if any(read.get(k) is not None for k in DIP_DRAWN_SIZES) else None
    if drawn:                                         # the outline is drawn: its own body and lead span give the rows
        from . import ds_route as DR
        pages = DR.land_pages(texts, range(1, len(texts or ()) + 1), job.get("part"), job.get("package"))
        if not texts or pages:                        # (a land the PDF prints for this package is the maker's)
            return None, f"the datasheet prints a land for this package (page {pages[0]})" if pages else "no page text"
        name, how = _dip_rows(read, n, [drawn[:2]], job.get("search_package") or None)
        if not name:
            return None, how
        return name, how.replace("printed for it", "and lead span drawn for it, no hole or land printed")
    return _dip_rows(read, n, dip_bodies(texts, job.get("package")), job.get("search_package") or None)


# ---------------------------------------------------------------- in-line bridge rectifiers (KiCad's Diode_THT lands)
# KiCad draws the in-line single- and three-phase bridges by hand from the makers' case drawings: one row of round
# pads, "+" first (pad 1, square, at the case's bevelled end), the AC leads, "-" last, and its Diode_Bridge symbols
# number the leads so. Their datasheets print the case but rarely a hole or pad size and never pin numbers (Vishay
# KBU / GBU, IXYS GUFP: "- ~ ~ +" marked on the case). Like the DIP lands these are not in the table identify
# searches: the standard source would put one under a datasheet read's symbol numbered its own way ("+" on pad 4).
# Only bridge_rescue builds one, and it numbers the read's pins by their roles as KiCad's land does.
# case word: (KiCad name, leads, pitch, pad, drill, fab body x1 y1 x2 y2, leads along x or y); kicad-footprints
# master 2026-12-08, every pad and courtyard compared (tests/test_bridge_land_1208.py)
BRIDGE_CASES = {
    "KBU": ("Diode_Bridge_Vishay_KBU", 4, 5.08, 2.8, 1.4, (-4.0, -2.0, 19.2, 5.2), "x"),
    "KBL": ("Diode_Bridge_Vishay_KBL", 4, 5.08, 2.8, 1.4, (-2.1, -4.15, 17.4, 2.35), "x"),
    "GBU": ("Diode_Bridge_Vishay_GBU", 4, 5.08, 3.2, 1.6, (-3.4, -1.1, 18.7, 2.3), "x"),
    "GBL": ("Diode_Bridge_Vishay_GBL", 4, 5.08, 3.2, 1.6, (-2.85, -2.55, 18.1, 1.05), "x"),
    "GUFP": ("Diode_Bridge_IXYS_GUFP", 5, 7.5, 3.0, 1.39, (-4.5, -2.5, 1.0, 32.5), "y"),
}
BRIDGE_CASE = re.compile(r"(?<![A-Z0-9])(KBU|KBL|GBU|GBL|GUFP)(?![A-Z0-9])")
# ... or as a part number's prefix (GBU4A, KBL406): only to find another case named, never the read's own case (a part
# number is the BOM's word, which the read's name often repeats: review 2026-12-08)
BRIDGE_CASE_PREFIX = re.compile(r"(?<![A-Z0-9])(KBU|KBL|GBU|GBL|GUFP)(?=\d|(?![A-Z0-9]))")
BRIDGE_PLUS = re.compile(r"^(?:\+|DC\+|\+DC|\+VDC)$", re.I)
BRIDGE_MINUS = re.compile(r"^(?:-|\u2212|DC-|-DC|-VDC)$", re.I)
BRIDGE_AC = re.compile(r"^(?:~|AC|~\d|AC\d|AC~|~AC|AC[ _]?IN\d?)$", re.I)
# what a read says it could not find, when that is the copper: no hole, no land (a bridge datasheet draws the case only)
BRIDGE_NO_COPPER = re.compile(r"\s*(drill|holes?|land(\s+pattern)?)\b", re.I)
# ... and the hole among them: a printed land prints its holes, so a read that says the hole is not printed has no
# copper of its own, and any hole or pad size in its pad table is its guess (a note on the land alone is not enough:
# the hole may be printed, and KiCad's would replace it; review 2026-12-08)
BRIDGE_NO_HOLE = re.compile(r"\s*(drill|holes?)\b", re.I)
# other bridge and rectifier cases than BRIDGE_CASES, and surface-mount words: named anywhere in what the BOM, the part
# search or the read say of the part, the part is not one of KiCad's in-line cases (review 2026-12-08: GBJ, D3K)
BRIDGE_OTHER = re.compile(r"(?<![A-Z0-9])(?:KBPC?\w*|KBJ\w*|GBJ\w*|GBPC?\w*|D[23]K\w*|DBS\w*|WO[BG]\w*|MB[SF]\w*|"
                          r"TBS\w*|KMB\w*|ABS\d*|RS-?\d+\w*|MINIDIP|SMD|SMT|SURFACE[\s-]*MOUNT\w*|GULL[\s-]*WING|"
                          # part numbers of other bridge families (review 2026-12-08): MB6S, DB107, DF06M, RBV1506,
                          r"MB\d+[SFM]\w*|DB\d{3}\w*|DF\d{2}[MS]\w*|RBV\d+\w*|D\d+XB\d+\w*|GSIB\d+\w*|TB\d+S\w*|"
                          r"W\d{2}[MG]\w*)"                 # D25XB60, GSIB2560, TB6S, W04M
                          r"(?![A-Z0-9])")
# what a BOM package cell or a part search's case text may hold besides the case word: the lead count, single in-line
# words. Anything else left in it names another package (TO-220-4, i4-Pac, a KiCad land's name)
BRIDGE_CELL_WORDS = re.compile(r"(?<![A-Z0-9])(?:\d+-?SIP|SIP-?\d*|\d+|THROUGH|HOLE|THT|TH|LEADS?|PINS?|SINGLE|IN-?LINE|"
                               r"PACKAGE|CASE)(?![A-Z0-9])")
BRIDGE_BODY_TOL = 0.3       # KiCad's fab body against the read's min..max (KBU: 7.2 mm drawn, Vishay 6.6-7.1)


def bridge_entry(name):
    """One of KiCad's in-line bridge lands (BRIDGE_CASES) as a table entry, or None for any other name."""
    case = next((c for c, v in BRIDGE_CASES.items() if v[0] == name), None)
    if not case:
        return None
    _, n, pitch, size, drill, (x1, y1, x2, y2), along = BRIDGE_CASES[case]
    pads = [{"number": str(i + 1), "x": round(i * pitch, 4) if along == "x" else 0.0,
             "y": round(i * pitch, 4) if along == "y" else 0.0, "w": size, "h": size, "type": "tht", "drill": drill,
             "shape": "rect" if i == 0 else "circle"} for i in range(n)]
    return {"lib": "Diode_THT", "package_type": "custom", "pin_count": n, "courtyard_excess": 0.25,
            "pad_table": {"unit": "mm", "y_axis": "down", "origin": "pin1", "footprint_origin": "pin1", "pads": pads,
                          "body": {"x1": x1, "y1": y1, "x2": x2, "y2": y2}},
            "source": {"drawing": f"KiCad's Diode_THT:{name} ({case} case, {n} leads at {pitch:g} mm, + first and - "
                                  "last)"}}


def bridge_case_of(name):
    """KiCad's bridge land name -> (case, leads, pitch, pad, drill), or None."""
    return next(((c, v[1], v[2], v[3], v[4]) for c, v in BRIDGE_CASES.items() if v[0] == name), None)


def _bridge_case(*texts, prefix=False):
    """The bridge cases (BRIDGE_CASE, or with prefix BRIDGE_CASE_PREFIX: also a part number's) named in texts, upper
    case, as a set."""
    rx = BRIDGE_CASE_PREFIX if prefix else BRIDGE_CASE
    return {m.group(1) for t in texts for m in rx.finditer(str(t or "").upper())}


def _covers(d, v, tol):
    """A read's dimension d (a number or {min, nom, max}) holds v within tol -> True / False, or None when d gives no
    number."""
    try:
        lo, nom, hi = F.dim(d)
    except (AttributeError, KeyError, TypeError, ValueError):
        return None
    if lo is not None and hi is not None:
        return lo - tol <= v <= hi + tol
    if nom is not None:
        return abs(nom - v) <= tol
    return None


def bridge_rescue(read, pins, said=(), cells=()):
    """An in-line bridge rectifier whose datasheet prints its case but no copper -> (KiCad's land for that case, {the
    read's pin number: KiCad's}, how) or (None, {}, why). Every one of: the read's own words (name, description,
    drawing, the drawing code it read) name one case of BRIDGE_CASES and nothing in them or in what the BOM and the
    part search say (said: their descriptions and cells) names another case (BRIDGE_OTHER), an SMD or a DIP package,
    or another package a package table knows; a BOM package cell or a part search case text (cells) holds nothing but
    the case, its lead count and single in-line words (BRIDGE_CELL_WORDS); the read gives no land, no hole of its own
    (drill) and says it could not find the hole (BRIDGE_NO_HOLE: a pad table it gives is then a guess, and goes); its
    pins are the case's leads, one
    "+", one "-" and the rest AC, numbered 1..n with "+" and "-" at the two ends (the row as drawn); its body, both
    sizes, is KiCad's for the case (BRIDGE_BODY_TOL) and so is any pitch it gives. The pins are then numbered as
    KiCad numbers the land: "+" 1, the AC leads in the read's order, "-" last. KiCad's hole and pad are its
    contributor's choice, not the maker's: the librarian says so in a note, and releases the part like any read
    (Oliver 2026-12-08, "Yes, and release them": KBU4A, GBU4A, DNA40U2200GU)."""
    from . import ds_route as DR
    if read.get("package_type") not in (None, "", "custom") or read.get("mount") not in (None, "", "tht"):
        return None, {}, f"the read names a {read.get('package_type') or read.get('mount')} package"
    src = read.get("source") if isinstance(read.get("source"), dict) else {}
    cases = _bridge_case(read.get("name"), read.get("description"), read.get("drawing"), src.get("drawing"))
    if len(cases) != 1:
        return None, {}, "the read names no in-line bridge case" if not cases else \
            f"the read names several bridge cases ({', '.join(sorted(cases))})"
    case = next(iter(cases))
    own = [read.get("name"), read.get("description"), read.get("drawing"), src.get("drawing")]
    if any(BRIDGE_OTHER.search(str(t or "").upper()) or LISTED_SO.search(str(t or "")) for t in own) or \
            _bridge_case(*own, prefix=True) - {case}:
        return None, {}, "the read's own words name a surface-mount form or another case"
    said = [str(t or "") for t in list(said) + list(cells)]
    other = _bridge_case(*said, prefix=True) - {case}
    if other or any(BRIDGE_OTHER.search(t.upper()) or LISTED_SO.search(t) or re.search(r"(?i)(?<![a-z])dip", t) or
                    DR.package_tokens(DR.norm_text(t).upper()) - {f"SIP{k}" for k in range(2, 13)} for t in said):
        return None, {}, f"the BOM or the part search names another package ({', '.join(sorted(other)) or 'not ' + case})"
    for t in cells:                                   # a package cell holds the case and its lead count, nothing more
        left = BRIDGE_CELL_WORDS.sub(" ", re.sub(rf"(?<![A-Z0-9]){case}(?![A-Z0-9])", " ", str(t or "").upper()))
        if re.search(r"[A-Z]{2}", re.sub(r"[^A-Z0-9]+", " ", left)):
            return None, {}, f"the BOM or the part search's package '{t}' is more than the {case} case"
    name, n, pitch, _, _, (x1, y1, x2, y2), along = BRIDGE_CASES[case]
    if read.get("land") or read.get("drill"):
        return None, {}, "the read gives a land or a hole of its own: its numbers decide"
    if not any(BRIDGE_NO_HOLE.match(str(u)) and not re.search(r"(?i)\b(min|max|tol\w*|limits?)\b", str(u))
               for u in read.get("unresolved") or []):
        return None, {}, "the read does not say the datasheet prints no hole"
    if read.get("pin_count") not in (None, n):
        return None, {}, f"the read counts {read.get('pin_count')} pins, the {case} case has {n} leads"
    pins = [(str(num), str(nm or "").strip()) for num, nm in pins or []]
    if sorted(p[0] for p in pins) != sorted(str(i) for i in range(1, n + 1)):
        return None, {}, f"the read's pins are not numbered 1..{n}"
    plus = [p for p in pins if BRIDGE_PLUS.match(p[1])]
    minus = [p for p in pins if BRIDGE_MINUS.match(p[1])]
    ac = [p for p in pins if BRIDGE_AC.match(p[1])]
    if len(plus) != 1 or len(minus) != 1 or len(ac) != n - 2:
        return None, {}, "the read's pins are not one +, one - and the AC leads"
    if {plus[0][0], minus[0][0]} != {"1", str(n)}:
        return None, {}, "the read's + and - are not the two ends of its row"
    along_len, across = (x2 - x1, y2 - y1) if along == "x" else (y2 - y1, x2 - x1)
    if _covers(read.get("body_length"), along_len, BRIDGE_BODY_TOL) is not True or \
            _covers(read.get("body_width"), across, BRIDGE_BODY_TOL) is not True:
        return None, {}, f"the read's body is not KiCad's {case} body ({along_len:g} x {across:g} mm)"
    if _covers(read.get("pitch"), pitch, 0.1) is False:
        return None, {}, f"the read's pitch is not the {case} case's {pitch:g} mm"
    if kicad_names().get(name) != "Diode_THT":
        return None, {}, f"KiCad has no {name}"
    ren = {plus[0][0]: "1", minus[0][0]: str(n)}
    ren.update({num: str(i + 2) for i, (num, _) in enumerate(sorted(ac, key=lambda p: int(p[0])))})
    return name, ren, (f"{case} case, {n} leads, body {along_len:g} x {across:g} mm, no hole or land printed -> "
                       f"{name}; + is pin 1 and - pin {n}, as KiCad numbers the case")


def bridge_job(read, pins, job):
    """bridge_rescue for a datasheet job (librarian.bridge_land): what the BOM and the part search say of the part
    (descriptions: the BOM line's bom_text, the search's search_description; cells: the BOM's package, the search's
    case text search_case and the land it names, search_package). pins: [(number, name)]. The part's number is
    among the words that must name no other case (GBU4A, MB6S). A BOM line with no footprint cell names its footprint
    after the part: that cell is the case its number begins with (KBU4A: KBU), else it stays the part number, which
    is no case (review 2026-12-08)."""
    flat = lambda t: re.sub(r"[^A-Z0-9]", "", str(t or "").upper())
    pkg = job.get("package")
    if flat(pkg) and flat(pkg) in {flat(job.get("name")), flat(job.get("part"))}:
        m = re.match(r"(KBU|KBL|GBU|GBL|GUFP)(?=\d)", flat(pkg))
        pkg = m.group(1) if m else pkg
    return bridge_rescue(read, pins, (job.get("bom_text"), job.get("search_description"), job.get("name"),
                                      job.get("part")), (pkg, job.get("search_case"), job.get("search_package")))


@functools.lru_cache(maxsize=4096)
def build(name, density=None):
    """(kicad_mod text, report) for a table entry."""
    return F.build(spec(name), density)


def as_drawn(name, pads):
    """A read's built pads ({number: {x, y, w, h}}) in the frame of the table land 'name', where KiCad draws that land
    from pad 1 (a through-hole land: DIP, TO-220, TO-92, an axial diode; the entry's footprint_origin): moved so that
    pad 1 sits on the land's pad 1, at the quarter turn (never mirrored) that brings the pads nearest the land's. A
    land's origin and its turn are no copper: a DIP drawn from its middle, or with its rows across the page, is the
    same land, and one with its pins counted the other way round is not. Any other land (drawn from its middle, as a
    read is), or a read with other pad numbers than the land's: the pads as given."""
    if ((packages().get(name) or {}).get("pad_table") or {}).get("footprint_origin") != "pin1":
        return pads
    ref = {str(p["num"]): p for p in build(name)[1].get("pads") or []}
    if "1" not in ref or set(ref) != set(pads):
        return pads
    best = None
    for k in range(4):
        out = {}
        for n, p in pads.items():
            x, y = p["x"] - pads["1"]["x"], p["y"] - pads["1"]["y"]
            for _ in range(k):
                x, y = -y, x
            w, h = (p["h"], p["w"]) if k % 2 else (p["w"], p["h"])
            out[n] = dict(p, x=x + ref["1"]["x"], y=y + ref["1"]["y"], w=w, h=h)
        far = max(max(abs(out[n]["x"] - ref[n]["x"]), abs(out[n]["y"] - ref[n]["y"])) for n in ref)
        if best is None or far < best[0] - 1e-9:
            best = (far, out)
    return best[1]


@functools.lru_cache(maxsize=1)
def _generic():
    """Every generic IC footprint name in KiCad's library (the table's kicad_generic_names, built and checked or
    not), parsed: [(attrs, name)]. Ambiguity is judged against all of them, so a name that fits two KiCad packages
    is ambiguous even when only one of them is in the checked table."""
    out = []
    for n in sorted(set(table().get("kicad_generic_names") or []) | set(packages())):
        m = NAME_RE.match(n)
        if m and m.group("fam") in FAMILIES:
            g = m.groupdict()
            out.append(({"fam": g["fam"], "pins": int(g["pins"]), "w": bool(g["w"]), "ep": bool(g["ep"]),
                         "body": tuple(sorted((float(g["a"]), float(g["b"])))), "pitch": float(g["p"]),
                         "epsize": tuple(sorted((float(g["ea"]), float(g["eb"])))) if g["ea"] else None,
                         "variant": bool(g["rest"])}, n))
    return out


# ---------------------------------------------------------------- name parsing
def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s or "").upper())


def _strip_lib(s):
    s = str(s or "").strip()
    return s.split(":", 1)[1] if re.match(r"^[A-Za-z0-9_.\-]+:[^:]", s) and not re.match(r"^[A-Z]:[\\/]", s) else s


_UNIT_LETTER = r"[VWR]\b|K(?:\b|Ω|ohm)"      # '1206 V', '1210 K', '1210 kΩ': a value; not '0603 Resistor', '0805 Vishay'


CHIP_WORD = {"R", "C", "L", "D", "F", "LED", "CP", "RES", "CAP", "IND", "FUSE", "SMD", "SMT", "RC", "CC", "CR", "MLCC", "CHIP", "EIA"}


# a dash then a value after the code ('RES-0603-10k', 'C0805-10uF', 'R0603-4R7', '0603-1%'): the part's value, not a
# part number's suffix ('FV1206-1', '0603-2Pin')
_VALUE_AFTER = re.compile(r"-\d+(?:[.,]\d+)?\s*(?:[kKMR]\d*|[pnuµ]F|[nuµm]H|%|V|W|ohm|Ω)(?![A-Za-z])")
_CHIP_GLUE = re.compile(r"(?:" + "|".join(sorted(CHIP_WORD, key=len, reverse=True)) + r")-?", re.I)
_GLUE_WINDOW = 80                       # characters before a size code that can be glued to it (the longest chip
#                                         word is far shorter)
_DASH_DIGIT, _LETTER = re.compile(r"-\d"), re.compile(r"[A-Za-z]")
_METRIC_AFTER = re.compile(r"M(?:etric)?(?![A-Za-z])", re.I)
_IPC_NAME_BEFORE = re.compile(r"(?:RES|CAP|IND|LED|DIO|FUS)C$", re.I)
_IPC_CODE = re.compile(r"(?:RES|CAP|IND|LED|DIO|FUS)C(01005|\d{4})(?!\d)", re.I)


def _in_part_number(t, a, b):
    """A size code at t[a:b] that is part of a part number or an array, not a chip size: glued to letters other than
    a chip word ('SRR1210A', 'XxL4020', 'CMR-1206S', '0603USB', 'MAPI-2010', 'ASPIAIG-F4020'), to other digits by a
    dash ('43045-1210', 'FV1206-1', '0603-2Pin'), or a count of chips ('4x0603')."""
    # only the text next to the code is looked at, so the time does not grow with the text's length (a footprint
    # field of 20,000 characters took 20 s when every code searched all the text before it; review 2026-12-06 C4).
    # The answer is the same: a run of glued characters longer than the window is no chip word either
    before = t[max(0, a - _GLUE_WINDOW):a]
    glue = re.search(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*-?$", before)
    if glue and not _CHIP_GLUE.fullmatch(glue.group(0)):
        return True
    if _DASH_DIGIT.match(t, b) and not _VALUE_AFTER.match(t, b) or \
            _LETTER.match(t, b) and not _METRIC_AFTER.match(t, b):
        return True
    return False


# nominal chip body length x width (mm) per imperial size: explicit dimensions in a text decide a size code's reading
CHIP_DIMS = {"01005": (0.4, 0.2), "0201": (0.6, 0.3), "0402": (1.0, 0.5), "0603": (1.6, 0.8), "0805": (2.0, 1.25),
             "1206": (3.2, 1.6), "1210": (3.2, 2.5), "1812": (4.5, 3.2), "2010": (5.0, 2.5), "2512": (6.3, 3.2)}


def _chip_dims(t):
    """The imperial size whose body 'L x W' in mm the text gives ('1.6x0.8', '(1.60mm x 0.80mm)'), or None. The pad of a KiCad
    land for hand soldering ('C_01005_0402Metric_Pad0.57x0.30mm_HandSolder') is no body."""
    for m in re.finditer(r"(?<![\d.])(?<!Pad)(\d+\.\d+|\d)\s*(?:mm)?\s*[xX×*]\s*(\d+\.\d+|\d)(?![\d.])", t):
        a, b = sorted((float(m.group(1)), float(m.group(2))), reverse=True)
        hit = [s for s, (l, w) in CHIP_DIMS.items() if abs(a - l) <= 0.12 and abs(b - w) <= 0.12]
        if len(hit) == 1:
            return hit[0]
    return None


# The most of a text chip_size reads. Every field of a BOM line is capped where it is read (bom_triage.cap_lines:
# 4,000 characters at most, a longer one holds the line), so no reader's text is cut here, joined fields included;
# the bound is for a direct caller: a few of the searches below still grow with the square of the length (80,000
# characters took 5 s), and 16,000 take a quarter of a second
CHIP_TEXT_MAX = 16000


# Other ways to write the size of a plain chip in a FOOTPRINT cell (2026-12-24: about 500 plain parts in 2,141 real lists
# waited for nothing else). What is allowed is listed, and only as the whole cell: a letter more is another land ('C0402S'
# is another maker's, 'M0805' is EAGLE's MELF), and in a Value or a Description 603 is a number like any other.
# inch: the size itself; zero: the size without its leading 0; body: length and width in tenths of a millimetre
_CODES = "01005|0201|0402|0603|0805|1206|1210|1812|1825|2010|2220|2225|2512"
_CELL_SIZES = [re.compile(p, re.I) for p in (
    r"(?:(?P<kind>[RCL])_)?(?P<zero>201|402|603|805)",                           # 603, R_603: a spreadsheet took the 0
    r"(?P<kind>C)(?P<inch>0402|0603|0805|1206|1210|1812|1825|2220|2225)K",       # C0603K: EAGLE's library, KEMET's chips
    r"(?P<kind>RES|CAP|IND)C(?P<body>\d{4})(?:X\d{2,3})?[LMN]?",                  # RESC1608N, RESC2013X65N: IPC-7351
    r"(?P<kind>[RCL])(?P<body>\d{4})_[LMN]",                                     # R1608_N
    rf"(?P<kind>RES|CAP|IND)C(?P<inch>{_CODES})\((?P<body>\d{{4}})\)\d{{0,3}}(?:_[LMN])?",       # CAPC0603(1608)100_N
    rf"C(?P<kind>[CR])(?P<body>\d{{4}})-(?P<inch>{_CODES})",                      # CR1608-0603: Altium's own library
    rf"(?P<inch>{_CODES})(?P<kind>[RCL]|RES|CAP|IND(?:UCTOR)?)",                 # 0603R, 0603CAP
    rf"(?P<kind>RES|CAP|IND)(?P<inch>{_CODES})R",                                # RES0603R, CAP0402R
)]


def _body_size(code, share=1):
    """The imperial size whose body a four-digit code gives in tenths of a millimetre ('1608'), or None: for a code that is an
    inch code as well (0402, 0603: which is meant is not known) and for a body that is no chip's. Makers round their bodies
    differently (2.0 x 1.25 mm is 2012 and 2013, Yageo's 1206 is 3.1 x 1.6 mm): a tenth either way is the same chip. share:
    how much of the chip's length or width that tenth may be."""
    if code in IMPERIAL:
        return None
    if code in METRIC:
        return METRIC[code]
    a, b = int(code[:2]), int(code[2:])
    near = lambda chip, mine: abs(chip - mine) <= min(1, share * chip)
    hit = {i for m, i in METRIC.items() if len(m) == 4 and m not in IMPERIAL and near(int(m[:2]), a) and near(int(m[2:]), b)}
    return hit.pop() if len(hit) == 1 else None


def other_size_name(text, kind=None):
    """(R, C, L or None: the kind of part it names, imperial size) of a footprint cell that is, as a whole, one of the other
    ways to write a plain chip's size (_CELL_SIZES), or None. Two codes in one name must agree. kind: what the line's part
    is, asked for the lost zero alone: a diode's '201' is DO-201."""
    t = re.sub(r"(?i)\.(?:lht|fp|kicad_mod)$", "", _strip_lib(text).strip())         # ('RESC1608N.lht': the land's file)
    for rx in _CELL_SIZES:
        m = rx.fullmatch(t)
        if not m:
            continue
        g = m.groupdict()
        named = {"R": "R", "C": "C", "L": "L", "I": "L"}.get((g.get("kind") or "?")[0].upper())
        if g.get("zero"):
            return (named, "0" + g["zero"]) if kind in ("R", "C", "L") else None
        size, body = g.get("inch"), g.get("body")
        if size and body:                                                       # ('RESC0201(0603)_N': an 0201, whose body is 0603 in millimetres)
            return (named, size) if size in (METRIC.get(body), _body_size(body)) else None
        return (named, size or _body_size(body)) if size or _body_size(body) else None
    return None


# KiCad gave its lands for hand soldering other names whenever it drew their pads anew: 'R_0805_HandSoldering' (KiCad 4) and
# 'R_0805_2012Metric_Pad1.15x1.40mm_HandSolder' (KiCad 5) are 'R_0805_2012Metric_Pad1.20x1.40mm_HandSolder' today
_HAND_BEFORE = re.compile(r"(R|C|L|LED|D|Fuse)_(\d{4,5})(?:_(\d{4,5})Metric_Pad[\d.]+x[\d.]+mm)?_HandSolder(?:ing)?")
_HAND_CASE_BEFORE = re.compile(r"(CP_EIA-\d{4}-\d{2,3}_[A-Za-z]+-[A-Z])_Pad[\d.]+x[\d.]+mm_HandSolder")
# EAGLE's library names a resistor with wires by its body and the distance of its holes: '0207/10' is DIN 0207 on 10.16 mm,
# '0204V' stands upright on 2.54 mm
_EAGLE_AXIAL = re.compile(r"(0204|0207|0309)(?:[/_](\d{1,2})(V)?|(V))", re.I)
_EAGLE_GRID = {"2": "2.54", "5": "5.08", "7": "7.62", "10": "10.16", "12": "12.70", "15": "15.24"}


def kicad_name_now(cell, kind, names):
    """The name KiCad's library (names) has today for the land a footprint cell calls by a name KiCad has given up, or, for
    a resistor, by EAGLE's name for the same body and hole distance. None for any other cell, and when no land or more
    than one fits: 0309 on 10.16 mm is none of KiCad's."""
    n = _strip_lib(cell).strip()
    if not n or n in names:
        return None
    if m := _HAND_BEFORE.fullmatch(n):
        pre, inch, metric = m.groups()
        if metric and (METRIC.get(metric) or _body_size(metric)) != inch:
            return None
        want = rf"{pre}_{inch}_\d{{4,5}}Metric_Pad[\d.]+x[\d.]+mm_HandSolder"
    elif m := _HAND_CASE_BEFORE.fullmatch(n):
        want = re.escape(m.group(1)) + "_HandSolder"
    elif (m := _EAGLE_AXIAL.fullmatch(n)) and kind == "R":
        body, grid, up = m.group(1), _EAGLE_GRID.get(m.group(2) or "2"), m.group(3) or m.group(4)
        want = rf"R_Axial_DIN{body}_L[\d.]+mm_D[\d.]+mm_P{grid}mm_{'Vertical' if up else 'Horizontal'}"
    else:
        return None
    hit = [x for x in names if re.fullmatch(want, x)]
    return hit[0] if len(hit) == 1 else None


# ---- what a footprint cell says when the size is NOT taken from it (2026-12-24): a part number, a Value or a Description names the chip, and the cell is
# 'RF-C0402', 'MELF' or 'SM0603'. chip_size reads no size there, which is not the same as the cell saying nothing
_SIZE_AT = re.compile(r"(?i)((?:\d{1,2}x)?[a-z]*)(\d{4,5})(?!\d)(.*)")
_NO_ZERO = re.compile(r"(?i)(?:[RCL]|RES|CAP|IND)?(201|402|603|805)")
_IPC_HEAD = re.compile(r"(?i)(?:(RES)|(CAP)|(IND|BEAD)|(LED)|(DIO)|(FUS))C")


def _code_sizes(tok, kind):
    """The chip sizes that a word of a footprint's name can mean: a size code behind letters at its start ('C0402', 'SM0603', '0603X4', '4X0402',
    'RESC1609X55'), or 603 without its zero. Digits further back are a part number's ('ERJ3EKF1210V' is 121 ohms)."""
    if kind in ("R", "C", "L") and (m := _NO_ZERO.fullmatch(tok)):
        return {"0" + m.group(1)}
    m = _SIZE_AT.fullmatch(tok)
    if not m:
        return set()
    code = m.group(2)
    if code not in IMPERIAL:
        return {_body_size(code)} - {None} if len(code) == 4 else set()
    metric = code in METRIC and (_IPC_HEAD.fullmatch(m.group(1)) or re.match(r"(?i)M(?:etric)?(?![A-Za-z])", m.group(3)))
    return {code, METRIC[code]} if metric else {code}                          # ('RESC0402_N': IPC-7351 counts tenths of a millimetre, many write inches there)


def _cell_parts(cell, *kinds):
    """({the sizes of the part numbers in a footprint cell}, the cell without them), for numbers of these kinds of part: 'FP-C0603C105K3PACTU-MFG' is
    a KEMET number between two dashes, 'RC0805FR-0710K(L)' Yageo's own way to write one."""
    sizes, rest = set(), _strip_lib(cell)[:CHIP_TEXT_MAX].replace("(L)", "L")
    for kind in kinds:
        for piece in [rest, *(x for x in re.split(r"[^A-Za-z0-9.]+", rest) if len(x) >= 7)]:
            for chunk, _, size, _ in embedded_parts(piece, kind)[0]:
                sizes.add(size)
                rest = rest.replace(chunk, " ")
    return sizes, rest


def cell_sizes(cell, kind=None):
    """Every chip size a footprint cell names, however it is written into the land's name: {'0402'} for 'RF-C0402', {'0603'} for 'RES_1608-0603' and
    'FP-C0603C105K3PACTU-MFG' (a part number in it says its own). Empty: it names none ('SMD', 'Observed_R6')."""
    sizes, rest = _cell_parts(cell, "R", "C")
    for tok in re.split(r"[^A-Za-z0-9.]+", rest):
        sizes |= _code_sizes(tok.strip("."), kind)
    return (sizes | {_chip_dims(rest)}) - {None}


def cell_left(cell, size, kind):
    """The words of a footprint cell that are not understood of the plain chip of that size, which another cell of the line names. [] for 'RES_1608-0603',
    'CAPC0603_M' and 'RES1206W' (one letter behind the right size is some library's variant of that land); 'RN0603' (a network), 'M0805' (EAGLE's MELF),
    'A' or 'HC49' is left."""
    left = []

    def plain(m):
        tok = m.group(0)
        s = _SIZE_AT.fullmatch(tok)
        if size not in _code_sizes(tok, kind) or not s and not _NO_ZERO.fullmatch(tok):
            return tok
        pre, end = (s.group(1).upper(), s.group(3).upper()) if s else ("", "")
        ipc = _IPC_HEAD.fullmatch(pre)
        own = not pre or pre in CHIP_WORD | {"SM"} and _PREFIX_KIND.get(pre, kind) in _PREFIX_OK.get(kind, ()) or ipc and ipc.group(0)[0] == kind
        if own and re.fullmatch(r"[A-Z]?", end) and end not in {"R", "C"} - {kind}:
            return size
        if own and ipc and re.fullmatch(r"X\d+\w*", end):
            return size                                                        # ('RESC1609X55X30ML15T15': the height, the leads)
        left.append(tok)
        return " "
    t = re.sub(r"(?<![A-Za-z0-9.])[A-Za-z0-9]+(?![A-Za-z0-9])", plain, _cell_parts(cell, kind)[1])
    t = re.sub(r"(?i)(?<![A-Za-z0-9])(?:FP|MFG|[LMN])(?![A-Za-z0-9])", " ", t)  # (footprint, the maker's own; IPC's most, nominal and least copper)
    return left + unread_words(t, kind, footprint=True)


# a part with two ends that is no chip, as a footprint cell calls it: with wires, standing or lying, a cylinder. IPC-7351 and IPC-7251 write it between the
# kind and the numbers ('RESC' is the chip): 'RESAD1060W68L540D220' has axial wires, 'CAPMP3216X180N' is molded, with a + side
_OTHER_BODY = re.compile(r"(?i)(?<![A-Z0-9])(?:(?:axial|radial|dis[ck]|leaded|vert(?:ical)?|upright|horiz(?:ontal)?|(?:mini|micro)?-?melf|HC-?\d\d\w*)(?![A-Z])|"
                         r"(?:p?th|tht|thr(?:u|ough)[ _-]?hole)(?![A-Z0-9])|(?:0204|0207|0309)(?:/\d{1,2}V?|V)(?![A-Z0-9])|"
                         r"(?:RES|CAP|IND|BEAD|DIO|LED|FUS)(?:A[DR]V?|R[DRB]|MP?|AE|MELF|CA[VF]|CAX[ES]|CP|SC)\d{3,})")


def other_body(cell):
    """The words of a footprint cell that name a body which is no chip ('AXIAL', 'MELF', 'RESAD1060'), or ''."""
    m = _OTHER_BODY.search(_strip_lib(cell)[:CHIP_TEXT_MAX].replace("_", " "))
    return m.group(0) if m else ""


def chip_size(text, strict=False, kind=None):
    """Imperial size code from a footprint / description text, or None. Bare 4-digit codes are imperial (the
    industry default); metric needs a marker (1608Metric, 1608M, '0603 (1608)' gives both and they must agree).
    A code inside a part number is no size (_in_part_number). strict (a footprint field): such a code anywhere in the
    text means the text names that part's own land, so no size at all ('L_Coilcraft_0805HQ_2012Metric',
    'R_Shunt_Vishay_WSK2512_6332Metric', 'Anaren_0805_2012Metric-6'); a description keeps its other codes. A footprint
    field may also write the size in one of the other ways (other_size_name; kind: what the line's part is)."""
    t = str(text or "")
    if strict and (named := other_size_name(t[:CHIP_TEXT_MAX], kind)):
        return named[1]
    if not strict:
        from .kicad_index import unglue
        t = unglue(t)                               # '100p0603', '10k1%0603'
    if len(t) > CHIP_TEXT_MAX:                      # a direct caller's text longer than any field a reader passes
        cut = max((m.end() for m in re.finditer(r"[^A-Za-z0-9.]", t[CHIP_TEXT_MAX - 200:CHIP_TEXT_MAX])), default=0)
        t = t[:CHIP_TEXT_MAX - 200 + cut] if cut else ""            # cut between words, never inside a code
    found, glued = set(), False
    ipc = [m.group(1) for m in _IPC_CODE.finditer(t)]
    m = re.search(r"(?:RES|CAP|IND|LED|DIO|FUS)C(\d{4})X\d+", t, re.I)       # IPC-7351 names: RESC1608X55N
    if m and m.group(1) in METRIC:
        found.add(METRIC[m.group(1)])
    dims = _chip_dims(t)                                            # once: the body 'L x W' the text gives
    for m in re.finditer(r"(?<![0-9])(\d{4,5})\s*(?:_?Metric|M)(?![A-Za-z0-9])", t, re.I):
        if re.match(r"[\s:,(\[-]*\d{4,5}(?![0-9.])", t[m.end():]):
            continue                                                # '0603 Metric 1608': read below
        if m.group(1) in METRIC:
            found.add(METRIC[m.group(1)])
            if dims and dims != METRIC[m.group(1)]:                # '0603 Metric (1.6 x 0.8 mm)': the body
                found.add(f"conflict:{m.group(1)} metric, body {dims}")   # disagrees: held
            glued |= bool(re.match(r"-\d", t[m.end():]))           # 'Metric-6': a 6-pad part on that size
    # a metric / mm word next to the code, not glued to it: '0603 (metric)', 'Metric 0603', 'mm: 0603', '0603 [mm]'.
    # 'mm' counts only in brackets or before a colon ('0603, mm' and 'mm 0603' are unclear); a word between two codes
    # belongs to the one after it ('0603 [Metric 1608]', '0603 size, metric 1608': 1608 is the metric code); body
    # dimensions in the text ('1.6x0.8') that fit the imperial reading decide for it
    # an imperial / inch word names its code imperial ('1608 Metric - 0603 Imperial', 'Imperial 0603'): the word right
    # after a code is that code's, else the code right after it takes it (R-FX9-5)
    imp = {}
    for w in re.finditer(r"(?<![A-Za-z])(imperial|inch(?:es)?|EIA)(?![A-Za-z])", t, re.I):
        b = re.search(r"(?<![0-9A-Za-z.])(\d{4,5})[\s(\[:,-]*$", t[:w.start()])
        a = re.match(r"[\s:)\],-]*(\d{4,5})(?![0-9.])", t[w.end():])
        if b and not (a and (re.match(r"\s*:", t[w.end():]) or b.group(1) not in IMPERIAL)):   # 'Imperial: 0603'
            imp[b.start(1)] = b.group(1)
        elif a:
            imp[w.end() + a.start(1)] = a.group(1)
    for at, code in imp.items():
        found.add(code if code in IMPERIAL else f"conflict:{code} imperial?")

    def owner_is_before(m):
        """A metric word between two codes ('1608 Metric, 0603'): it is the code before's when the code after is
        named imperial, or the code before is the only one that can only be metric; else the code after's."""
        b = re.search(r"(?<![0-9A-Za-z.])(\d{4,5})(?:\s*(?:size|code))?[\s(\[:,-]*$", t[:m.start(1)])
        if not b or b.start(1) in imp:
            return False
        if m.start(2) in imp:
            return True
        only = lambda c: c in METRIC and c not in IMPERIAL
        return only(b.group(1)) and not only(m.group(2))
    after = {m.start(1): m for m in re.finditer(
        r"(?<![A-Za-z])(metric|mm)(?:\s*(?:size|code))?[\s:)\],-]*(\d{4,5})(?![0-9.])", t, re.I)
        if (m.group(1).lower() == "metric" or re.match(r"mm\s*:", m.group(0), re.I)) and m.start(2) not in imp
        and not owner_is_before(m)}
    given = {m.start(1) for m in after.values()}                  # metric words a later code took
    before = [m for m in re.finditer(r"(?<![0-9A-Za-z.])(\d{4,5})[\s(\[:,]*(?:size|code)?[\s(\[:,]*(metric|mm)(?![A-Za-z])",
                                     t, re.I)
              if m.start(2) not in after and (m.group(2).lower() == "metric" or (
                  re.search(r"[(\[]\s*$", t[:m.start(2)]) and re.match(r"mm\s*[)\]]", t[m.start(2):], re.I)))]
    near, marks = set(), set()
    for code, at, span in [(m.group(1), m.start(1), m.span(2)) for m in before] + \
            [(m.group(2), m.start(2), m.span(1)) for m in after.values()]:
        marks.add(span)
        if code == dims:                                            # '0603 [mm] 1.6x0.8': the body says imperial
            continue
        if dims and code in METRIC and METRIC[code] != dims:        # '0402 [mm] 1.6x0.8': the body is neither
            found.add(f"conflict:{code} metric, body {dims}")       # reading of the code (R-FX14-5): held
            near.add(at)
            continue
        size = METRIC.get(code) or _body_size(code, 0.1)             # '2512 (6432 Metric)': the same body rounded another way,
        found.add(size if code in METRIC or size and re.search(rf"(?<!\d){size}(?!\d)", t) else f"conflict:{code} metric?")   # with its inch code beside it
        near.add(at)
    free = [m.span() for m in re.finditer(r"(?<![A-Za-z])(metric|mm)(?![A-Za-z])", t, re.I)     # a marker no code
            if m.span() not in marks and not re.search(r"(?:\d|_)\s*$", t[:m.start()])]   # takes, not a dimension
    for m in re.finditer(rf"(?<![0-9.])(\d{{4,5}})(?![0-9.])(?!\s*(?:mil|{_UNIT_LETTER}|nF|pF|uF|µF|Ω|ohm|%))", t, re.I):
        code = m.group(1)
        if m.start(1) in near or m.start(1) in imp:
            continue
        w = re.match(r"\s*(?:_?(Metric)|M\b|mm)", t[m.end():], re.I)
        if w and not (w.group(1) and m.end() + w.start(1) in given):
            continue                                                # its own metric marker (read above)
        # unclear: a free marker with no value between it and the code ('10k 0603 1% 100mW metric': not its marker)
        unclear = [w for w in free if not re.search(r"\d", t[min(m.end(), w[1]):max(m.start(), w[0])])]
        if code in IMPERIAL and unclear and code != dims and not _in_part_number(t, m.start(), m.end()):
            found.add(f"conflict:{code} imperial or metric?")
            continue
        if code in IMPERIAL and not _IPC_NAME_BEFORE.search(t[max(0, m.start() - 4):m.start()]):
            if _in_part_number(t, m.start(), m.end()):
                glued = True
            else:
                found.add(code)
    if strict and glued:
        return None
    # a bare metric-only code next to an imperial one ('0603 (1005)', '0402 / 1608') must agree with it; alone it
    # is not read (bare codes are imperial), so it can only turn a size into a conflict, never pick one
    bare_metric = {METRIC[m.group(1)] for m in re.finditer(
        rf"(?<![0-9A-Za-z.])(\d{{4,5}})(?![0-9A-Za-z.])(?!\s*(?:mm|mil|{_UNIT_LETTER}|nF|pF|uF|µF|Ω|ohm|%))", t, re.I)
        if m.group(1) in METRIC and m.group(1) not in IMPERIAL}
    if found and bare_metric - found:
        found |= bare_metric
    # both ways to count in one text: 0603 and 0402 are codes of both, so the other one says which is meant. 'RESC0201(0603)_N' and
    # '0603 (0.6x0.3mm)' are an 0201 (2026-12-24: built as an 0603); two that do not fit each other are no size
    for means in [{c for c in (code if code in IMPERIAL else None, METRIC.get(code), _body_size(code)) if c} for code in ipc] + [{dims}] * bool(dims):
        found = {METRIC[f] if f not in means and METRIC.get(f) in means else f for f in found}
        if found - means and not any(f.startswith("conflict") for f in found):
            found |= means
    return found.pop() if len(found) == 1 else ("conflict:" + "/".join(sorted(found)) if found else None)


# MPN -> (kind, imperial size). Review 2026-11-23 (1.2): the rules matched only the START of a part number, so another
# maker's number that began the same way was read by the wrong code (Venkel's imperial C0603X7R500-104KNE fitted TDK's
# metric 'C0603X7R' and was built as an 0201). Now a size comes from a part number only when one rule reads the WHOLE
# number: mpn_decode's value rules first, then these size-only rules (anchored at both ends) for the forms and series
# mpn_decode has no value rule for. Each rule names its maker: a line that names another maker does not use it.
def _mpn_rules():
    m3 = {"03": "0201", "15": "0402", "18": "0603", "21": "0805", "31": "1206", "32": "1210", "43": "1812", "55": "2220"}
    erj = {"XG": "01005", "1G": "0201", "2": "0402", "3": "0603", "6": "0805", "8": "1206", "14": "1210", "12Z": "2010",
           "12": "1812", "1T": "2512", "P03": "0603", "P06": "0805", "P08": "1206", "PA2": "0402", "PA3": "0603", "PA6": "0805",
           "PA8": "1206"}
    koa = {"1H": "0201", "1E": "0402", "1J": "0603", "2A": "0805", "2B": "1206", "2E": "1210", "2H": "2010", "3A": "2512"}
    imp = "(01005|0201|0402|0603|0805|1206|1210|1812|2010|2512)"
    # Samsung RC series: RC<metric size><tolerance><resistance digits>CS (RC0603F103CS is a 0201)
    src = {"0402": "01005", "0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206", "3225": "1210",
           "5025": "2010", "6432": "2512"}
    c = re.compile
    return [
        ("samsung", c(r"RC(0402|0603|1005|1608|2012|3216|3225|5025|6432)[BDFGJK][0-9R]{3,4}CS"), "R", src),
        # Yageo resistors: <series><imperial size><tolerance><packing><-|TCR><taping 2><resistance>L (RC0603FR-0710KL,
        # RT0603BRD0710KL, AT0603BRD0710KL); 'AC0603KRX7R9BB104' is Yageo's automotive MLCC (mpn_decode reads it)
        ("yageo", c(r"(?:RC|RT|RL|AC|AF|AT|PE|PT|RV)" + imp + r"[A-Z][A-Z][A-Z-][0-9A-Z]{2}[0-9RKM]{2,5}L"), "R", None),
        ("murata", c(r"(?:LQG|LQM|LQW|LQP)(\d\d)[A-Z]{2}[0-9A-Z]{3}[A-Z][0-9A-Z]{2,3}[A-Z]?"), "L", m3),   # LQG15HS4N7S02D
        ("murata", c(r"BLM(\d\d)[A-Z]{2}\d{3}[A-Z]{2}\d[A-Z]?"), "L", m3),                     # beads: BLM18AG601SN1D
        # KEMET MLCC: C<imperial><C standard | X flexible | F ...><capacitance><tolerance><voltage><dielectric>A<C|L>
        # [-]TU: C0603X563K1RACTU is an imperial 0603 (X then digits is KEMET's capacitance, not TDK's dielectric)
        ("kemet", c(r"C" + imp + r"[CXF](?:\d{3}|\dR\d)[A-Z][0-9A-Z][A-Z][AE][CL](?:-?TU|AUTO|\d{4})?"), "C", None),
        # TDK MLCC: C<metric size><dielectric><voltage code><capacitance><tolerance>, then the thickness and packing
        # codes of the current form (C1608X7R1H104K080AA, read by mpn_decode) or none / T of the older one
        ("tdk", c(r"C(0402|0603|1005|1608|2012|3216|3225|4532|5750)(?:C0G|NP0|X[5-8][RSTPVL]|JB|CH)\d[A-Z](?:\d{3}|\dR\d)"
                  r"[BCDFGJKMZ](?:T|\d{3}[A-Z]{2}[A-Z]?)?"), "C", "metric"),
        ("panasonic", c(r"ERJ-?(XG|1G|1T|12Z|12|14|PA[2368]|P0[368]|[2368])[A-Z]{1,4}[0-9R]{3,4}[A-Z]"), "R", erj),
        ("vishay", c(r"(?:CRCW|TNPW|RCG|RCS)" + imp + r"[0-9RKM]{4}[A-Z][A-Z0-9]{1,6}"), "R", None),
        ("stackpole", c(r"RMC[FP]" + imp + r"[A-Z][TG][0-9RKM]{3,5}"), "R", None),
        ("bourns", c(r"CR" + imp + r"-[A-Z][A-Z/]-[0-9R]{3,4}[EG]?LF"), "R", None),
        ("koa", c(r"RK73[HBZ](1H|1E|1J|2A|2B|2E|2H|3A)TT[A-Z]{1,2}(?:[0-9R]{3,4}[A-Z])?"), "R", koa),
        ("uni-royal", c(imp + r"W[A-Z0-9][A-Z][0-9]{3}[0-9JKLMR]T[0-9A-Z]E"), "R", None),        # 0603WAF1002T5E
        # review 2026-11-23 round 3 (Part 2): three more chip series seen in the real BOMs, whose code names the size.
        # Stackpole's thin film RNCF / RNCS / RNCP (RNCF0805DTE23K2), TE's thin film CPF (CPF0603B10KE1: size,
        # tolerance, value, TCR, packing digit; Vishay's leaded CPF1 / CPF2 end otherwise) and Fenghua's MLCC
        # (0603B104K500NT, the form Walsin writes too: size, dielectric CG / N / B / X / F, capacitance, tolerance,
        # voltage, N or C, T)
        ("stackpole", c(r"RNC[FSP]" + imp + r"[A-Z][TK][A-Z][0-9RKM]{3,6}"), "R", None),
        ("te", c(r"CPF" + imp + r"[A-Z][0-9RKM]{2,5}[A-Z]\d"), "R", None),
        ("fenghua", c(imp + r"(?:CG|N|B|X|F)(?:\d{3}|\dR\d)[BCDFGJKMZ]\d{3}[NC]T"), "C", None),
        # Wurth WCAP-CSGP MLCC: 88501 2, dielectric digit, size code, serial (885012206046: an 0603). The size codes are
        # the ones real BOMs confirmed (2026-11-24: 05 on 0402, 06 on 0603, 07 on 0805, 09 on 1210 lands); the value
        # is a serial, not a code
        ("wurth", c(r"885012[0-2](05|06|07|09)\d{3}"), "C", {"05": "0402", "06": "0603", "07": "0805", "09": "1210"}),
        # built-wrong hunt 2026-12-06: chip series whose code names the size, so a part search listing another size
        # holds (release_check.chip_size_problem) instead of building its land. Panasonic ERA thin film (ERA-3AEB102V:
        # the ERJ size digit), Bourns CRA / CRM / CRF current sense (CRA2512-FZ-R020ELF), TDK MPZ / MMZ ferrite beads
        # (metric: MPZ1608S221ATA00 is an 0603), Kingbright APT / APTD chip LEDs (metric: APT1608SGC), Lite-On LTST-C19x
        # / C17x / C15x chip LEDs (0603 / 0805 / 1206), Wurth WL-SMCW chip LEDs (150060RS75000: 060 is an 0603) and
        # Littelfuse 467 (0603) chip fuses
        ("panasonic", c(r"ERA-?([12368])A[A-Z]{2}[0-9R]{3,4}[A-Z]"), "R", {"1": "0201", "2": "0402", "3": "0603", "6": "0805",
                                                                          "8": "1206"}),
        ("bourns", c(r"CR[AMF]" + imp + r"-[A-Z]{2}-[0-9R]{3,5}E?LF"), "R", None),
        ("tdk", c(r"M[MP]Z(0603|1005|1608|2012|3216)[A-Z]\d{3}[A-Z]{1,2}[A-Z0-9]{2,6}"), "L", "metric"),
        ("kingbright", c(r"APTD?(1005|1608|2012|3216)[A-Z0-9/-]{2,12}"), "LED", "metric"),
        ("lite-on", c(r"LTST-C(19|17|15)[0-4][A-Z0-9-]{2,10}"), "LED", {"19": "0603", "17": "0805", "15": "1206"}),
        ("wurth", c(r"150(040|060|080|120)[A-Z]{2}\d{5}"), "LED", {"040": "0402", "060": "0603", "080": "0805",
                                                                    "120": "1206"}),
        # Littelfuse thin-film chip fuses (real BOM sweep 2026-12-06: 0468003.NR, a 1206, released on a BOM's 0603
        # land): 466 very fast 1206, 467 very fast 0603, 468 SlimLine Slo-Blo 1206, 469 Slo-Blo 1206
        ("littelfuse", c(r"(046[6-9])(?:\.\d{3}|\d{3}\.|\.\d{2}\d?)[A-Z]{2}[A-Z0-9]{0,3}"), "F",
         {"0466": "1206", "0467": "0603", "0468": "1206", "0469": "1206"}),
    ]


MPN_RULES = _mpn_rules()
# the names a BOM or a part search writes each rule's maker with (lower case; KEMET is a Yageo company, EPCOS TDK's)
MAKER_NAMES = {"yageo": ("yageo", "phycomp", "kemet"), "samsung": ("samsung", "semco"), "murata": ("murata",),
               "kemet": ("kemet", "yageo"), "panasonic": ("panasonic", "matsushita"),
               "vishay": ("vishay", "dale", "beyschlag", "draloric"), "stackpole": ("stackpole", "sei"),
               "bourns": ("bourns",), "koa": ("koa",), "tdk": ("tdk", "epcos"),
               "uni-royal": ("uni-royal", "uniroyal", "uni royal", "uniohm", "royalohm", "royal ohm", "厚声"),
               "kyocera": ("kyocera", "avx"), "te": ("te", "te connectivity", "tyco", "neohm", "holsworthy"),
               "fenghua": ("fenghua", "fh", "风华", "walsin", "华新科"),
               "wurth": ("wurth", "würth", "we", "wurth elektronik", "würth elektronik"),
               "taiyo": ("taiyo", "tayo yuden"), "kingbright": ("kingbright",), "lite-on": ("lite-on", "liteon", "lite on"),
               "littelfuse": ("littelfuse", "littlefuse")}
NO_MAKER = re.compile(r"(?i)\s*(?:|-+|n/?a|none|tbd|any|generic|various|multiple|standard|unknown|\?+)\s*")


def maker_is(rule_maker, maker):
    """May a rule of `rule_maker` read a line whose maker cell or part search says `maker`? Yes when no maker is
    named, or the name is one of that maker's; another maker's number that fits the code is not that maker's code."""
    m = str(maker or "").lower()
    if NO_MAKER.fullmatch(m):
        return True
    if any(re.search(r"(?<![a-z])" + re.escape(n) + r"(?![a-z])", m) for n in MAKER_NAMES.get(rule_maker, (rule_maker,))):
        return True
    from .providers import same_maker               # 2026-11-24: a name the maker check takes as this maker's ('Yaego')
    return same_maker(rule_maker, maker)            # must give the size too, or the size check is silent where the
                                                    # maker check no longer holds (0603 part on an 0402 land released)


def mpn_size(mpn, maker=""):
    """-> (kind, imperial size) or (None, None). Only a part number one rule reads whole, and only a rule of the
    line's own maker when one is named (maker: the BOM's maker cell or the part search's)."""
    from . import mpn_decode as MD
    s = str(mpn or "")
    m = re.fullmatch(r"\s*\(\s*([^()]+?)\s*\)\s*|\s*([^()]+?)\s*\(\s*([A-Za-z][\w .&-]*?)\s*\)\s*", s)
    if m:                                                 # round 3: '(CL05B104KO5NNNC)', 'CL10C100JB8NNNC (Samsung)':
        s = m.group(1) or m.group(2)                      # the number in brackets, or its maker in brackets after it
        maker = maker if m.group(1) or not NO_MAKER.fullmatch(str(maker or "").lower()) else m.group(3)
    s = re.sub(r"\s+", "", s.upper())
    d = MD.decode(s)                                      # the value decoder: whole number, size included
    if d and d["kind"] in ("R", "C") and d.get("size"):
        return (d["kind"], d["size"]) if maker_is(d["series"].split()[0].lower(), maker) else (None, None)
    for who, rx, kind, conv in MPN_RULES:
        m = rx.fullmatch(s)
        if m:
            size = METRIC.get(m.group(1)) if conv == "metric" else conv.get(m.group(1)) if isinstance(conv, dict) else m.group(1)
            if size and maker_is(who, maker) and not mpn_maker_doubt(s, maker):
                return kind, size
            return None, None
    return None, None


# series whose part number says the part is leaded (through-hole): its land is never a chip / SMD land. Real BOM sweep
# 2026-12-06: Bourns MF-R300 (radial PTC) released on a BOM's 1812 land. Bourns MF-R / MF-RX / MF-RG / MF-RHT are the
# radial-leaded PolyFuse series (the SMD ones are MF-SM, MF-MSMF, MF-NSMF, MF-PSMF, MF-USMF, MF-LSMF ...)
THT_RULES = [
    ("bourns", re.compile(r"MF-R(?:X|G|HT)?\d{3}(?:[-/][0-9A-Z-]{1,8})?")),
]


def mpn_mount(mpn, maker=""):
    """'THT' when the part number is one of a leaded-only series (THT_RULES) of the line's maker (or no maker named),
    else None."""
    s = re.sub(r"\s+", "", str(mpn or "").upper())
    for who, rx in THT_RULES:
        if rx.fullmatch(s) and maker_is(who, maker):
            return "THT"
    return None


def mpn_maker_doubt(mpn, maker=""):
    """Why a part number that fits a size-only rule gives no size without its maker, or None. Review 2026-11-23 round
    2: 'C0603X7R1H104K' with no maker named was read by TDK's size-only rule as a metric 0603 (an inch 0201); other
    makers write an inch 0603 the same way. A size-only rule that reads its code as metric where the same digits are
    an inch size too (0402, 0603) is used only when the line names that maker; else the part is held for the maker."""
    s = re.sub(r"\s+", "", str(mpn or "").upper())
    if not NO_MAKER.fullmatch(str(maker or "").lower()):
        return None
    for who, rx, kind, conv in MPN_RULES:
        m = rx.fullmatch(s)
        if m:
            if conv == "metric" and m.group(1) in IMPERIAL:
                return (f"MPN {s} reads as {who.upper()}'s metric {m.group(1)} (an inch {METRIC[m.group(1)]}) only if the "
                        f"part is {who.upper()}'s; another maker's number of this form is an inch {m.group(1)}, and the "
                        "line names no maker: name the manufacturer")
            return None
    return None


def _free_attrs(text):
    """IC family attributes from free text (BOM footprint, LCSC package, description)."""
    t = str(text or "")
    dk = re.match(r"\s*(\d{1,3})-(" + "|".join(sorted(FAMILIES, key=len, reverse=True)) + r")\b(.*)$", t, re.I)
    if dk:                                            # a distributor's '8-SOIC (0.154", 3.90mm Width)': pins first,
        leads = re.search(r"(?i)\b(\d{1,3})\s*Leads?\b", dk.group(3))     # the body width in words; '..., 7 Leads':
        if leads and int(leads.group(1)) != int(dk.group(1)):            # a pin removed, not the full land
            return None
        t = f"{dk.group(2)}-{dk.group(1)}{dk.group(3)}"
    m = FREE_RE.search(t)
    if not m:
        return None
    a = {"fam": m.group("fam").upper(), "pins": int(m.group("pins")), "w": bool(m.group("w")), "ep": True if m.group("ep") else None,
         "body": None, "pitch": None, "epsize": None}
    rest = t[m.end():] + " " + t[:m.start()]
    v = re.match(r"-(N?\d+)(?![\d.]|\s*(?:[xX×*]|mm|mil|EP))", t[m.end():], re.I)   # SOIC-8-N7, SOIC-14-16: pins removed
    if v:
        a["variant"] = v.group(0)
    b = (re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*[xX×*]\s*(\d+(?:\.\d+)?)\s*(?:x\s*[\d.]+\s*)?(?:mm)?", rest)
         or re.search(r"(?<![A-Z])L(\d+(?:\.\d+)?)-W(\d+(?:\.\d+)?)", rest))                    # LCSC L5.0-W5.0
    if b:
        a["body"] = tuple(sorted((float(b.group(1)), float(b.group(2)))))
    p = re.search(r"(?<![A-Z])P\s?(\d+(?:\.\d+)?)\s*(?:mm)?(?![\d.])", rest) or re.search(r"(\d\.\d+)\s*mm\s*pitch|pitch\s*(\d\.\d+)", rest, re.I)
    if p:
        a["pitch"] = float(next(g for g in p.groups() if g))
    e = re.search(r"(?<![A-Z])EP\s?(\d+(?:\.\d+)?)(?:\s*[xX×]\s*(\d+(?:\.\d+)?))?", rest)
    if e:
        a["ep"] = True
        a["epsize"] = tuple(sorted((float(e.group(1)), float(e.group(2) or e.group(1)))))
    elif re.search(r"exposed pad|thermal pad|\bEP\b|-EP\b|_EP\b|PowerPAD", rest, re.I) or EP_WORD.search(rest):
        a["ep"] = True                                # ('MSOP-8 (EPAD)', 'MSOP8-PP', 'MSOP-8-TP' too)
    mil = re.search(r"(150|208|209|300)\s*mil", t, re.I)
    if mil and not a["body"]:
        a["body_w"] = MIL_BODY[mil.group(1)]
    wide = re.search(r"(?<![\d.])(\d+(?:\.\d+)?)\s*mm\s*Width\b", t, re.I)
    if wide and not a["body"] and "body_w" not in a:
        a["body_w"] = a["body_w_words"] = float(wide.group(1))   # the body's width: the first size in KiCad's name too
    return a


def _defaults(a):
    """JEDEC defaults where the name leaves one package (ic_package already refused names without a body size)."""
    fam, n = a["fam"], a["pins"]
    if fam == "SO" or (fam == "SOP" and n in (8, 14, 16) and (a.get("body_w") == 3.9 or (a["body"] or (0,))[0] == 3.9)):
        a["fam"] = fam = "SOIC"                           # SO-8, and SOP-8 150 mil (LCSC), are JEDEC SOIC
    if fam == "SOIC" and a["pitch"] is None:
        a["pitch"] = 1.27
    if fam == "MSOP" and not a["body"] and n == 8 and a["pitch"] in (None, 0.65):
        a["body"], a["pitch"] = (3.0, 3.0), 0.65
    if fam not in NO_LEAD and a["ep"] is None:            # leaded packages with a pad name it (HTSSOP, -1EP, PowerPAD)
        a["ep"] = False
    return a


def _close(x, y, tol=0.051):
    return abs(x - y) <= tol


# Bodies JEDEC registers by their width, one outline for each pin count: the 4.4 mm TSSOP (MO-153) and the 5.3 mm SSOP
# (MO-150). Only for these may a distributor's width in words be the body's longer side (ic_package). A maker's own
# short wide body is not one land: the 7.5 mm SOIC-8 is sold with 10.3 and with 11.5 mm between its lead tips, and a
# four-lead SO body at 1.27 and at 2.54 mm pitch, under one width.
JEDEC_WIDTH = {("TSSOP", 4.4), ("SSOP", 5.3)}


def _candidates(a):
    out = []
    for g, n in _generic():
        if g["fam"] != a["fam"] or g["pins"] != a["pins"]:
            continue
        # a SOIC named without its 'W' is the narrow one, unless its width in words is the wide body's: a distributor's
        # '16-SOIC (0.295", 7.50mm Width)' (or '300 mil') is KiCad's SOIC-16W_7.5x..., the width below picks the entry
        if a["fam"] == "SOIC" and g["w"] != a["w"] and not a["body"] and not (a.get("body_w") or 0) >= 7.0:
            continue
        if a["w"] and not g["w"] and g["body"][0] < 4.0:   # 'SOIC-8W 3.9x4.9': W and a narrow body contradict
            continue
        if a["body"] and not all(_close(x, y) for x, y in zip(g["body"], a["body"])):
            continue
        if a.get("body_w") and _close(g["body"][0], a["body_w"]) == bool(a.get("long_side")):
            continue                                      # (long_side: the width is the body's LONGER side, see ic_package)
        named = re.search(r"_(\d+(?:\.\d+)?)x(\d+(?:\.\d+)?)mm", n)       # '(3.00mm Width)' is the width, not the
        if a.get("body_w_words") and not (named and _close(float(named.group(1)), a["body_w_words"])):   # shorter
            continue                                                         # side: SSOP-8_5.3x3mm is 5.3 mm wide
        if a["pitch"] is not None and not _close(g["pitch"], a["pitch"], 0.011):
            continue
        if a["ep"] is not None and g["ep"] != a["ep"]:
            continue
        if a["epsize"] and not (g["epsize"] and all(_close(x, y) for x, y in zip(g["epsize"], a["epsize"]))):
            continue
        if g["variant"] and n not in packages():      # _Mask / _PullBack ... variants: count only when we can build them
            continue
        out.append(n)
    return out


def _same_land(names):
    """True when every candidate gives the same pads (then the name is not really ambiguous)."""
    from . import footprint_bench as B
    ref = None
    for n in names:
        pads = sorted((p[0], p[1], p[2], p[3], p[4]) for p in B.numbers(build(n)[0])["pads"])
        if ref is None:
            ref = pads
        elif len(pads) != len(ref) or any(p[0] != q[0] or max(abs(x - y) for x, y in zip(p[1:], q[1:])) > 0.01 for p, q in zip(pads, ref)):
            return False
    return True


def ic_package(text, defaults=True):
    """IC package name from free text -> (table name, how) / (None, why) / (None, None) when no family is named.
    defaults=False (descriptions): no JEDEC default body / pitch; the text alone must pick one package."""
    if POWER_PKG.search(str(text or "")):
        return None, f"power package ({POWER_PKG.search(str(text)).group(0)}): not a standard JEDEC outline"
    a = _free_attrs(text)
    if not a:
        return None, None
    if a.get("variant"):
        return None, f"{a['fam']}-{a['pins']}{'W' if a['w'] else ''}{a['variant']}: a variant with pins removed, not the standard package"
    if not defaults and not a["body"]:
        return None, f"{a['fam']}-{a['pins']} in the description without a body size"
    label = f"{a['fam']}-{a['pins']}" + ("W" if a["w"] else "")
    # Never a guess: a wrong footprint skips the datasheet reader. The name must give the body (SO-14 is 3.9 or 5.3 mm,
    # SOIC-16W 10.3 or 12.8 mm long, TDFN-12 3x3 at 0.4 or 0.5 mm) and, with an exposed pad, its size. MSOP-8 is the
    # one family name JEDEC (MO-187-AA) gives a single body.
    if not a["body"] and not a.get("body_w") and not (a["fam"] == "MSOP" and a["pins"] == 8 and not a["ep"]):
        return None, f"{label}: no body size in the name (several bodies share it)"
    if (a["ep"] or a["fam"] in NO_LEAD) and not a["epsize"]:
        return None, f"{label}: no exposed-pad size in the name; give e.g. _EP2.1x2.1mm"
    pitch = a["pitch"]
    a = _defaults(a) if defaults else dict(a, fam="SOIC" if a["fam"] == "SO" else a["fam"])
    c = _candidates(a)
    if not c and (a["fam"], a.get("body_w_words")) in JEDEC_WIDTH:
        # '8-TSSOP (0.173", 4.40mm Width)': a width in words is the body ACROSS the leads, and on a short package that
        # is the longer side (JEDEC MO-153 AA is 4.4 x 3.0: KiCad's TSSOP-8_4.4x3mm). Tried only when no package of
        # that family and pin count has the width as its shorter side, and without the family's default pitch: every
        # KiCad package with that width counts, so two pitches stay ambiguous.
        c = _candidates(dict(a, pitch=pitch, long_side=True))
    if not c and a["fam"] in NO_LEAD:                     # VQFN/WQFN/...: same land as QFN, height differs
        for fam in ("QFN", "DFN") if a["fam"] not in ("QFN", "DFN") else ():
            c = _candidates(dict(a, fam=fam))
            if c:
                break
    if not c:
        return None, f"{label}: no standard package with those dimensions in the table"
    if len(c) > 1 and not (all(n in packages() for n in c) and _same_land(c)):
        rx = {"body": r"_(\d[\d.]*x\d[\d.]*(?:x\d[\d.]*)?)mm", "pitch": r"_P(\d[\d.]*)mm", "epsize": r"_EP(\d[\d.]*x\d[\d.]*)mm"}
        miss = [k for k, r_ in rx.items()                  # what tells the fitting packages apart, by their names
                if len({(re.search(r_, n) or [None, ""])[1] for n in c}) > 1]
        miss = miss or [k for k in ("body", "pitch", "epsize") if not a.get(k) and not (k == "body" and a.get("body_w"))]
        return None, f"{label}: ambiguous ({len(c)} KiCad packages fit, e.g. {', '.join(sorted(c)[:3])}; give the {'/'.join(miss) or 'full name'})"
    best = sorted(c, key=lambda n: (n not in packages(), len(n)))[0]
    if best not in packages():
        return None, f"{label} -> {best}: not in the checked table (ecadlib's IPC build differs from KiCad's)"
    return best, f"{label} -> {best}"


READ_FAMILIES = {"gullwing": set(FAMILIES) - NO_LEAD - QUAD_LEADED, "qfp": QUAD_LEADED, "qfn": NO_LEAD}


# ds_route's package families (an ordering key's or ordering table's "QFP144") -> the KiCad family names they cover
ROUTE_FAMILIES = {"QFP": QUAD_LEADED, "QFN": {"QFN", "VQFN", "WQFN", "UQFN", "TQFN", "HVQFN", "LQFN"},
                  "SON": {"DFN", "TDFN", "WDFN", "UDFN", "SON", "VSON", "WSON", "USON"}, "SO": {"SOIC", "SO", "SOP"},
                  "SSOP": {"SSOP", "QSOP"}, "TSSOP": {"TSSOP", "HTSSOP"}, "MSOP": {"MSOP", "VSSOP"}, "TSOP": {"TSOP"}}


def _identify_known(read, c, known, miss):
    """identify() for a read that left pitch or body blank, when the PDF's own ordering key or ordering table named
    the package (ds_route: "QFP144"): the KiCad generic names of that family and pin count that fit everything the
    read does give (pitch, body, exposed pad, the family its drawing is titled with) -> (name, how) when exactly one
    land is left and it is in the checked table, else (None, why). The known package only narrows; it never stands
    in for a number the read gives."""
    from . import crosscheck as CC
    m = re.fullmatch(r"([A-Z]+?)(\d+)(?: ([\d.]+)x([\d.]+)mm)?", str(known or ""))
    if not m or m.group(1) not in ROUTE_FAMILIES:
        return None, f"the read has no {', '.join(miss)}"
    fams, pins = ROUTE_FAMILIES[m.group(1)] & READ_FAMILIES.get(read.get("package_type"), set()), int(m.group(2))
    if not fams or (c["pin_count"] is not None and c["pin_count"] != pins):
        return None, f"the read has no {', '.join(miss)}; the PDF's ordering information names {known}, which does not fit the read"
    fam = next((a["fam"] for a in map(_free_attrs, (read.get("name"), read.get("description"))) if a), None)
    if fam in fams:
        fams = {fam}
    fits = lambda k, a, x: CC._close(k, a, (x, x, x), True)
    body = sorted((c["body_length"], c["body_width"]), key=lambda v: v[0]) \
        if c["body_length"] is not None and c["body_width"] is not None else None
    ep = sorted((c["ep_length"], c["ep_width"]), key=lambda v: v[0]) if c["has_ep"] else None
    printed = tuple(sorted((float(m.group(3)), float(m.group(4))))) if m.group(3) else None   # "LK = 80 LQFP (12 mm x 12 mm)"
    if printed and body and not all(fits("body_width", a, x) for a, x in zip(body, printed)):
        return None, f"the read has no {', '.join(miss)}; the PDF's ordering information names {known}, not the read's body"
    names = []
    for g, n in _generic():
        if g["fam"] not in fams or g["pins"] != pins or g["ep"] != c["has_ep"] or g["variant"] and n not in packages():
            continue
        if c["pitch"] is not None and not fits("pitch", c["pitch"], g["pitch"]):
            continue
        if body and not all(fits("body_width", a, x) for a, x in zip(body, g["body"])):
            continue
        if printed and not all(abs(a - x) <= 0.05 for a, x in zip(printed, g["body"])):
            continue
        if ep and not (g["epsize"] and all(fits("ep_width", a, x) for a, x in zip(ep, g["epsize"]))):
            continue
        names.append(n)
    label = f"the read has no {', '.join(miss)}, the PDF's ordering information names {known}"
    if not names:
        return None, f"{label}: no standard package fits"
    if any(n not in packages() for n in names) or len(names) > 1 and not _same_land(names):
        return None, f"{label}: ambiguous ({', '.join(sorted(names)[:3])})"
    c2 = dict(c, pin_count=pins)
    if any(CC.compare(c2, CC.critical(spec(n)), "table")["disagreed"] for n in names):
        return None, f"{label}: fits {', '.join(sorted(names)[:3])}, but the read's other numbers disagree"
    best = sorted(names, key=len)[0]
    return best, f"{label} -> {best}"


def _maker_land(names, maker, c):
    """The table's maker outline of the one generic package the read fits (Analog_LFCSP-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm
    for LFCSP-16-1EP_4x4mm_P0.65mm_EP2.1x2.1mm), when the part's maker is that outline's (its first word: Analog for
    Analog Devices) and the outline agrees with the whole read; else None. Held-out test 2026-11-13: AD8231's datasheet
    prints no land, KiCad's footprint is ADI's land, and IPC pads from the body missed it by 0.1-0.2 mm."""
    from . import crosscheck as CC
    word = re.split(r"[\s,.]+", str(maker or "").strip())[0].lower()
    if len(names) != 1 or len(word) < 2:
        return None
    hits = [m for m in packages() if m.lower() == f"{word}_{names[0].lower()}"
            and CC.compare(c, CC.critical(spec(m)), "table")["status"] == "agreed"]
    return hits[0] if len(hits) == 1 else None


UNCHECKED_FIT = re.compile(r"but the read's other numbers disagree")   # identify(): a standard
# package fits the read, but not one the table vouches for: KiCad's land for it may be a maker's (librarian holds a
# read with no land of its own then)


def identify(read, known=None, maker=None):
    """A datasheet read's package (a footprint_gen spec) -> (table name, how) when its own numbers name exactly one
    checked package, else (None, why). Pin count, pitch, body and exposed pad pick the KiCad generic names that fit, in
    the family the drawing is titled with when it names one; a fit that is not in the checked table makes it ambiguous
    (as in ic_package). Each table entry left must agree with the whole read, lead span included (crosscheck.compare
    against the table), and so must no other entry with other pads: a maker's own outline the read names (a slightly
    other exposed pad) makes it ambiguous. The read's terminal and land numbers never pick: a misread there cannot
    pick wrong. known: the package the PDF's own ordering key or ordering table names for this part (ds_route,
    "QFP144" or "QFP80 12x12mm"), for a read that left the pitch or body blank (_identify_known)."""
    from . import crosscheck as CC
    fams = READ_FAMILIES.get(read.get("package_type"))
    if not fams:
        return None, f"package type {read.get('package_type')}: no JEDEC family in the table"
    c = CC.critical(read)
    miss = [k for k in ("pin_count", "pitch", "body_length", "body_width") if c.get(k) is None]
    if c["has_ep"] and (c["ep_length"] is None or c["ep_width"] is None):
        miss.append("exposed pad size")
    if miss:
        return _identify_known(read, c, known, miss) if known and set(miss) <= {"pin_count", "pitch", "body_length",
                                                                               "body_width"} \
            else (None, f"the read has no {', '.join(miss)}")
    fits = lambda k, a, x: CC._close(k, a, (x, x, x), True)
    body = sorted((c["body_length"], c["body_width"]), key=lambda v: v[0])
    ep = sorted((c["ep_length"], c["ep_width"]), key=lambda v: v[0]) if c["has_ep"] else None

    def fitting(fs):
        out = []
        for g, n in _generic():
            if g["fam"] not in fs or g["pins"] != c["pin_count"] or g["ep"] != c["has_ep"]:
                continue
            if g["variant"] and n not in packages():
                continue
            if not fits("pitch", c["pitch"], g["pitch"]) or not all(fits("body_width", a, x) for a, x in zip(body, g["body"])):
                continue
            if ep and not (g["epsize"] and all(fits("ep_width", a, x) for a, x in zip(ep, g["epsize"]))):
                continue
            out.append(n)
        return out
    # the family the drawing is titled with (SOIC, TSSOP, VQFN ...) narrows the rivals, as a BOM name does in
    # ic_package; its size never comes from the name. SO and 150 mil SOP may be JEDEC SOIC or KiCad's own SO / SOP
    # land (both stay rivals); a no-lead family the table lacks (VQFN, WSON) has the QFN / DFN land.
    fam = next((a["fam"] for a in map(_free_attrs, (read.get("name"), read.get("description"))) if a), None)
    first = {fam, "SOIC"} if fam == "SO" or (fam == "SOP" and c["pin_count"] in (8, 14, 16) and _close(body[0][0], 3.9, 0.1)) \
        else {fam}
    tries = ([first] + ([{"QFN"}, {"DFN"}] if fam in NO_LEAD else [])) if fam in fams else [fams]
    names = next((r for r in map(fitting, tries) if r), [])
    label = f"{c['pin_count']} pins, pitch {c['pitch'][0]:g}, body {body[0][0]:g} x {body[1][0]:g}" + \
        (f", exposed pad {ep[0][0]:g} x {ep[1][0]:g}" if ep else "")
    if not names:
        return None, f"{label}: no standard package fits"
    if any(n not in packages() for n in names):
        own = _maker_land(names, maker, c)
        if own:                                       # KiCad lands this maker's package its own way, and the table
            return own, f"{label} -> {own} (the maker's own outline of {names[0]})"   # carries it (AD8231: ADI's
        return None, f"{label}: fits a KiCad package that is not in the checked table ({', '.join(sorted(names)[:3])})"
    agree = [n for n in names if CC.compare(c, CC.critical(spec(n)), "table")["status"] == "agreed"]
    if not agree:
        return None, f"{label}: fits {', '.join(sorted(names)[:3])}, but the read's other numbers disagree"
    said = " ".join(str(read.get(k) or "") for k in ("name", "description", "drawing")).upper()
    generic = {n for _, n in _generic()}
    for n, e in packages().items():                   # a maker's or JEITA's own outline (Texas_RHA0040B_VQFN-40,
        tags = [t for t in n.split("_")[:2] if not FREE_RE.fullmatch(t)]                    # JEITA_SOIC-8) is a rival
        if n in names or n in generic or not any(re.search(rf"(?<![A-Z0-9]){re.escape(t.upper())}(?![A-Z0-9])", said)
                                                 for t in tags):                         # when the read names it
            continue
        if e.get("package_type") == read.get("package_type") and e.get("pin_count") == c["pin_count"] \
                and CC.compare(c, CC.critical(spec(n)), "table")["status"] == "agreed":
            agree.append(n)
    if len(agree) > 1 and not _same_land(agree):
        return None, f"{label}: ambiguous ({', '.join(sorted(agree)[:3])})"
    best = sorted(agree, key=len)[0]
    return best, f"{label} -> {best}"


# power packages with a tab that KiCad draws by hand (the table's pad tables): the drawing's family name (or Nexperia's
# SOT outline code) -> table prefix
TAB_FAMILY = re.compile(r"(?<![A-Z0-9])(TO-?252|D-?PAK|SOT-?428|TO-?263|D[2\u00b2]-?PAK|DDPAK|SOT-?404|SOT-?223|TO-?261|"
                        r"LFPAK-?56|LFPAK-?33|SOT-?669|SOT-?1210|SOT-?89|TO-?243(?:AA)?|SC-?62)"
                        r"(?:[-_ ]?(\d)(?!\d))?")
TAB_PREFIX = {"TO252": "TO-252", "DPAK": "TO-252", "SOT428": "TO-252", "TO263": "TO-263", "D2PAK": "TO-263",
              "DDPAK": "TO-263", "SOT404": "TO-263", "SOT223": "SOT-223",
              "TO261": "SOT-223", "LFPAK56": "LFPAK56", "SOT669": "LFPAK56", "LFPAK33": "LFPAK33", "SOT1210": "LFPAK33",
              "SOT89": "SOT-89", "TO243": "SOT-89", "TO243AA": "SOT-89", "SC62": "SOT-89"}
TO263_2L = re.compile(r"(?<![A-Z0-9])TO-?263[- ]?AB(?![A-Z0-9])")   # JEDEC's D2PAK of two leads and the tab, the
TO263_3L = re.compile(r"(?<![A-Z0-9])TO-?263[- ]?AA(?![A-Z0-9])")   # middle lead cut short; AA: three full leads
LEADS_TAB = re.compile(r"(?i)(?<!\d)(\d)\s*-?\s*LEADS?\s*(?:\+|AND|&|PLUS)\s*(?:THE\s+)?TAB")   # "2 Leads + Tab"
# a lead count in a read's own words ("3-lead", "three leads", "(3L)", "5 pins", TI's R-PSFM-G3): with the tab or
# without it, any count but the BOM's stops the BOM's count (review 2026-12-08: a regulator read missing its middle lead)
TAB_LEAD_WORDS = re.compile(r"(?i)(?<![\w.])(\d|two|three|four|five|six|seven)[\s-]*(?:leads?|pins?|terminals?|l)(?![a-z])|"
                            r"R-PSFM-G(\d)")
_NUM_WORD = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7}
TAB_POS_TOL = 0.06          # a lead's place along the row: TO-252's 2.28 mm is printed 2.3 (e1) on many drawings
TAB_BODY_TOL = 0.3          # the table's body length (KiCad's fab outline) against the read's min..max


def _tab_entry(name):
    """A pad-table entry with one tab -> (tab number, {lead number: y}, lead side sign, body length) or None. The tab
    is the largest pad; the leads are every other pad, all on the other side."""
    e = packages()[name]
    pads = []
    for p in (e.get("pad_table") or {}).get("pads") or []:
        if p.get("number") and p.get("polygon"):        # LFPAK's mounting base: its box
            xs, ys = [q["x"] for q in p["polygon"]], [q["y"] for q in p["polygon"]]
            p = dict(p, x=(min(xs) + max(xs)) / 2, y=(min(ys) + max(ys)) / 2, w=max(xs) - min(xs), h=max(ys) - min(ys))
        if p.get("number") and "w" in p:
            pads.append(p)
    body = (e.get("pad_table") or {}).get("body")
    if len(pads) < 3 or not body:
        return None
    tab = max(pads, key=lambda p: p["w"] * p["h"])
    leads = [p for p in pads if p is not tab]
    xs = [q["x"] for q in tab.get("polygon") or []]
    if xs and leads and all((p["x"] < 0) == (leads[0]["x"] < 0) for p in leads) and \
            (min(xs) <= leads[0]["x"] if leads[0]["x"] < 0 else max(xs) >= leads[0]["x"]):
        # one pad that is a lead and the tab (KiCad's SOT-89-3: the middle lead runs on into the tab under the body):
        # the lead at its place along the row, the tab on the far side
        far = max(xs) if leads[0]["x"] < 0 else min(xs)
        leads.append(dict(tab, x=leads[0]["x"]))
        tab = dict(tab, x=far)
    if not all((p["x"] < 0) == (leads[0]["x"] < 0) for p in leads) or (tab["x"] < 0) == (leads[0]["x"] < 0):
        return None
    return str(tab["number"]), {str(p["number"]): p["y"] for p in leads}, body["y2"] - body["y1"]


def tab_joins(read, pins):
    """The lead number a read's tab takes when the tab has a number of its own but the pin table puts it on exactly one
    lead's net (C3D08060G: 1 CATHODE, 2 ANODE, 3 CATHODE the tab; KiCad's TO-263-2_TabPin1 numbers that tab 1, as
    KiCad's _TabPinN lands do), else None. pins: [(number, name)] from the same read."""
    from .eval.score import norm_name
    tab = read.get("tab") if isinstance(read.get("tab"), dict) else {}
    leads = {str(p.get("number")) for p in read.get("pin_positions") or [] if isinstance(p, dict)}
    names = {str(n): norm_name(s) for n, s in pins or []}
    t = str(tab.get("number"))
    if not tab or t in leads or not names.get(t):
        return None
    same = [n for n in leads if names.get(n) == names[t]]
    return same[0] if len(same) == 1 else None


CUT_NC = re.compile(r"^(?:n\.?\s*c\.?|n/c|no\s*connect(?:ion)?)$", re.I)


def _cut_lead(read, pins, t, ys):
    """The table land's tab number t is a lead the read's part has cut: the read places no lead t, its pin table lists
    t as N.C. and the tab under a number of its own with a net, which is no pad of the land (BD33FC0FP: ROHM TO252-3
    "2 N.C.", FIN GND numbered 4; KiCad's TO-252-2 numbers the tab 2). The land is the same copper, the tab under the
    read's number."""
    tab = read.get("tab") if isinstance(read.get("tab"), dict) else {}
    leads = {str(p.get("number")) for p in read.get("pin_positions") or [] if isinstance(p, dict)}
    names = {str(n): str(s or "").strip() for n, s in pins or []}
    no = str(tab.get("number"))
    return bool(tab) and t != no and t not in ys and t not in leads and no not in ys and no not in leads \
        and bool(CUT_NC.match(names.get(t, "-"))) and bool(names.get(no)) and not CUT_NC.match(names[no])


def tab_renumber(read, name, pins=None):
    """{the land's tab number: the read's} when the checked tab land `name` numbers the tab as a lead the read's part
    has cut (_cut_lead), else {}."""
    e = _tab_entry(name) if name in packages() else None
    if not e or not isinstance(read.get("tab"), dict):
        return {}
    return {e[0]: str(read["tab"]["number"])} if _cut_lead(read, pins, e[0], e[1]) else {}


def sides_fit(read, name):
    """True unless the read lists its pins per side (pin_sides) and the table entry lays its pads out otherwise: a
    QFN-16 read 5/3/5/3 and a same-size 4/4/4/4 land have the same pin numbers, so only the sides tell the pads
    apart (identify compares counts and sizes, not sides)."""
    if not F.listed_sides(read):
        return True
    t = spec(name)
    if t.get("package_type") != "qfn":
        return False
    try:
        return F.side_lists(read) == F.side_lists(t)
    except (KeyError, TypeError, ValueError):
        return False


def spec_renumbered(name, renumber):
    """spec(name) with its pads renumbered ({old: new}, tab_renumber)."""
    s = spec(name)
    for p in (s.get("pad_table") or {}).get("pads") or []:
        if str(p.get("number")) in renumber:
            p["number"] = renumber[str(p["number"])]
    return s


def build_renumbered(name, renumber, density=None):
    """build(name) with its pads renumbered ({old: new}, tab_renumber)."""
    return F.build(spec_renumbered(name, renumber), density) if renumber else build(name, density)


def identify_tab(read, pins=None, bom=None):
    """_identify_tab -> (table name, how), see there."""
    name, how, _ = _identify_tab(read, pins, bom)
    return name, how


def _tab_words(read, hint=None):
    """A read's own words for its package: name, description, drawing and the drawing code it read (source.drawing,
    where datasheet.to_spec keeps it), upper case. hint: the BOM's package, which the reader is given as a hint: a word
    of the read's that only repeats it (all of it found in the hint) is left out (review 2026-12-08: a read named
    "TO-263-2 (TO-263AB)" after a BOM's hint names nothing the datasheet said)."""
    src = read.get("source") if isinstance(read.get("source"), dict) else {}
    flat = lambda t: re.sub(r"[^A-Z0-9]", "", str(t or "").upper())
    words = (read.get("name"), read.get("description"), read.get("drawing"), src.get("drawing"))
    return " ".join(str(x or "") for x in words if not (hint and flat(x) and flat(x) in flat(hint))).upper()


def _two_leads_said(words, prefix):
    """The read's own words name the two-lead package: JEDEC's TO-263AB (D2PAK, the middle lead cut short) or "2 Leads
    + Tab"."""
    return bool(prefix == "TO-263" and TO263_2L.search(words) or any(x.group(1) == "2" for x in LEADS_TAB.finditer(words)))


def stub_unconfirmed(read, name, pins=None, bom=None):
    """Why a person must look at the tab land `name` before it is released, or None: identify_tab took it on the BOM's
    lead count, its tab number a lead on the tab's net that the count leaves out (the middle lead cut short under the
    tab), and either the drawing places that lead or the read's own words do not name the two-lead package (TO-263AB,
    "2 Leads + Tab"). Nothing in a read tells a cut stub from a full lead it missed or drew short, so the land is built
    (KiCad's, for the package the BOM names) but not released on the BOM's word (review 2026-12-08)."""
    got, _, info = _identify_tab(read, pins, bom)
    if got != name or not info.get("stub"):
        return None
    t = info["stub"]
    if info["placed"]:
        return (f"footprint: the drawing places lead {t}, which {name} has no pad for: the BOM's {bom!r} and the "
                f"datasheet's two-lead name say it is the middle lead cut short under the tab; check the part has no "
                f"full middle lead (else its land needs a pad for lead {t})")
    if not info["said"]:
        return (f"footprint: lead {t}, on the tab's net, was taken as the middle lead cut short under the tab on the "
                f"BOM's {bom!r} and the drawing's {info['leads']} leads alone (the datasheet's own words, apart from "
                f"any that repeat the BOM's package, do not name that package, as TO-263AB or \"2 Leads + Tab\" would); "
                f"check the part has no full middle lead (else its land needs a pad for lead {t})")
    return None


def _identify_tab(read, pins=None, bom=None):
    """A datasheet read of a power package with a tab (DPAK / D2PAK / SOT-223 / LFPAK: gullwing with a tab and pin_positions)
    -> (table name, how) when exactly one of the table's hand-drawn tab lands fits it, else (None, why). It fits when
    the drawing's family name (TO-252, D2PAK, SOT-223 ...) names the entry's family, the tab carries the entry's tab
    number, every lead the read places is one of the entry's leads at its place along the row (TAB_POS_TOL), on the
    side away from the tab, and the body length (along the leads) fits the entry's. A lead the read leaves out is
    only allowed when it carries the tab's number and the name counts it (TO-252-5_TabPin3: five leads by its name,
    the read gives 1 2 4 5 and tab 3). The builder's tab is the exposed tab only (IPC from the lead span); a tab land
    runs under the body, so the checked land of the package the read names is the footprint. pins (the read's pin
    table): a tab numbered on its own but on one lead's net may take that lead's number (tab_joins); a tab numbered
    past a cut N.C. lead fits the land that numbers the tab as that lead, built with the read's number (_cut_lead,
    tab_renumber). bom: the BOM's package; when the drawing names the family without a lead count ("D2Pak
    (TO-263AB)"), or the read's name counts as the BOM does (a name taken from the BOM's package hint), and the BOM
    counts the same family's leads (TO-263-2), the BOM's count is the land's, but only where
    the drawing agrees with it: it places exactly that many leads, or it is JEDEC's TO-263AB, two leads and the tab
    (a BOM's word alone never drops a lead the drawing places: review 2026-12-08, a regulator's full middle lead).
    Then the land's tab number may be a lead of the read on the tab's net that the count leaves out: the middle lead
    cut short under the tab (IRFS4115, benchmark 2026-12-08: IR's "D2Pak (TO-263AB)" lead assignments 1 G, 2 and 4 D,
    3 S, the middle lead drawn cut short; KiCad's TO-263-2 numbers the tab 2)."""
    if read.get("package_type") != "gullwing" or not isinstance(read.get("tab"), dict):
        return None, "not a gullwing read with a tab", {}
    said = " ".join(str(read.get(k) or "") for k in ("name", "description", "drawing")).upper()
    m = TAB_FAMILY.search(said)
    if not m:
        return None, "the read's package name is no DPAK / D2PAK / SOT-223 family", {}
    prefix, counted = TAB_PREFIX[_norm(m.group(1).replace("\u00b2", "2"))], int(m.group(2)) if m.group(2) else None
    by_bom = None
    if bom:                                           # the BOM counts the leads: the drawing names the family only, or
        mb = TAB_FAMILY.search(str(bom).upper())      # the read's name counts as the BOM does (it can be the BOM's
        if mb and mb.group(2) and TAB_PREFIX[_norm(mb.group(1).replace("\u00b2", "2"))] == prefix and \
                counted in (None, int(mb.group(2))):  # package hint: IRFS4115 "TO-263-2", 2026-12-08), never where it
            by_bom = int(mb.group(2))                 # counts otherwise
    pos = read.get("pin_positions") or []
    try:
        tab_no = str(read["tab"]["number"])
        sides = {p["side"] for p in pos}
        leads = {str(p["number"]): float(p["offset"]) for p in pos}
        body = F.dim(read["body_length"])
    except (KeyError, TypeError, ValueError):
        return None, "the read gives no tab number, lead places or body length", {}
    # the BOM's count is the stub lands' only (below), where the drawing agrees: it places that many leads, or the read's
    # own words name the two-lead package; never where they count otherwise (another family name with a count, "3
    # Leads + Tab", "three-lead", TO-263AA, R-PSFM-G3: review 2026-12-08, a regulator read missing its middle lead)
    words = _tab_words(read)
    others = {int(x.group(2)) for x in TAB_FAMILY.finditer(words) if x.group(2) and
              TAB_PREFIX[_norm(x.group(1).replace("\u00b2", "2"))] == prefix} | \
        {int(x.group(1)) for x in LEADS_TAB.finditer(words)} | \
        {int(_NUM_WORD.get(x.group(1).lower(), x.group(1)) if x.group(1) else x.group(2))
         for x in TAB_LEAD_WORDS.finditer(words)} | ({3} if prefix == "TO-263" and TO263_3L.search(words) else set())
    two = by_bom == 2 and _two_leads_said(_tab_words(read, bom), prefix)   # the datasheet's words, not the BOM's hint
    if by_bom is None or others - {by_bom} or not (len(leads) == by_bom or two) or prefix not in ("TO-263", "TO-252"):
        by_bom = None                                 # (a cut middle lead: D2PAK and DPAK only, never SOT-223's)
    if not leads or len(sides) != 1 or sides == {read["tab"].get("side", "R")}:
        return None, "the read's leads are not all on the side away from the tab", {}
    join = tab_joins(read, pins)
    from . import crosscheck as CC
    from .eval.score import norm_name
    net = {str(n): norm_name(v) for n, v in pins or [] if not CUT_NC.match(str(v or "").strip())}   # N.C. is no net
    on_tab = lambda n: bool(net.get(n)) and str(n) != tab_no and net.get(n) == net.get(tab_no)
    fits, stubs = [], {}
    for name in packages():
        if not name.startswith(prefix):
            continue
        e = _tab_entry(name)
        if not e:
            continue
        t, ys, length = e
        if t == tab_no and t in ys and t not in leads and CC.own_tab_land(read):
            continue                                  # the maker's whole land, middle lead cut: the table's tab runs into
            #                                           that lead's place, a pad the maker does not draw (BTS6143D)
        cut = t not in (tab_no, join) and _cut_lead(read, pins, t, ys)
        # the BOM's count leaves out the land's tab number, a lead on the tab's net: the middle lead cut under the tab
        stub = by_bom is not None and t != tab_no and not cut and t not in ys and on_tab(t) and \
            len(set(leads) - {t}) == by_bom
        n_leads = by_bom if stub else counted if counted is not None else len(leads)
        have = {n: y for n, y in leads.items() if not (stub and n == t)}
        counts = {n_leads, n_leads - 1} if cut and counted is not None else {n_leads}   # TO252-3: ROHM counts the cut lead
        if counted is not None and tab_no not in have and len(have) == counted - 1:
            counts.add(len(have))                     # the lead the name counts and the read leaves out may be cut: the
        #                                               land without it fits too (TO-263-4, below)
        if t not in (tab_no, join) and not cut and not stub or len(ys) not in counts or not set(have) <= set(ys) or \
                set(ys) - set(have) - {t}:
            continue
        if any(abs(have[n] - ys[n]) > TAB_POS_TOL for n in have):
            continue
        if not body[0] - TAB_BODY_TOL <= length <= body[2] + TAB_BODY_TOL:
            continue
        fits.append(name)
        if stub:
            stubs[name] = t
    label = f"{m.group(0)}: tab {tab_no}, leads {' '.join(sorted(leads, key=lambda n: (len(n), n)))}"
    if stubs:                                         # the BOM's count, where it stands, is the land's
        fits = [f for f in fits if f in stubs]
    exact = [f for f in fits if set(_tab_entry(f)[1]) == set(leads)]
    if len(fits) > 1 and len(exact) == 1:           # a land with exactly the leads drawn: no pad where no lead is
        fits = exact                                  # (AUIPS7081S, held-out test 2026-11-13: D2PAK-5L drawn with lead 3
        #                                               cut, the tab numbered 3; KiCad's TO-263-4, not TO-263-5_TabPin3's
        #                                               middle-lead pad. A family with no such land keeps the counted one)
    own = [f for f in fits if _tab_entry(f)[0] == tab_no]
    if len(fits) > 1 and len(own) == 1 and join and {_tab_entry(f)[0] for f in fits if f not in own} == {join} and \
            tab_no in {str(n) for n, _ in pins or []} and all(_tab_entry(f)[1:] == _tab_entry(own[0])[1:] for f in fits):
        fits = own                                    # the same leads and tab, the tab numbered as the drawing and the pin
        #                                               list number it (4: LM317DCY, STN1NF20) or as the lead on its net (2)
    if len(fits) != 1:
        return None, f"{label}: {'no' if not fits else 'more than one'} checked tab land fits" + \
            (f" ({', '.join(sorted(fits))})" if fits else ""), {}
    t = _tab_entry(fits[0])[0]
    info = {}
    if fits[0] in stubs:
        info = {"stub": t, "placed": t in leads, "said": two, "leads": len(leads)}
        label += (f" ({bom} counts {by_bom} leads" + (", as the datasheet's own two-lead name does" if two else
                                                     f" and the drawing places {len(leads)}") +
                  f": lead {t}, on the tab's net, is the middle lead cut under the tab, which the land numbers {t})")
    elif t == join and t != tab_no:
        label += f" (on lead {join}'s net, so numbered {join})"
    elif t != tab_no:
        label += f" (the land's tab {t} is the cut lead {t}, N.C. in the pin table: the tab is numbered {tab_no})"
    return fits[0], f"{label} -> {fits[0]}", info


def _other_bend(text, name):
    """Why an axial table land (laid flat at KiCad's bend, 'D_DO-41_SOD81_P10.16mm_Horizontal') is not the one the
    text names: it says the part stands up, or names another lead bend pitch. None when it fits."""
    if STANDING.search(text):
        return f"mounted {STANDING.search(text).group(0).lower()}: the table land is laid flat at one lead bend"
    pitch = float(re.search(r"_P([\d.]+)mm_", name).group(1))
    for m in BEND.finditer(text):
        v = float(m.group(1) or m.group(2))
        if abs(v - pitch) > 0.01:
            return f"a {v:g} mm lead bend: the table land is laid flat at the {pitch:g} mm bend"
    return None


BARE_FAMILY = {"SOT23", "TO220", "TO220AB", "TO263", "TO252", "DPAK", "D2PAK", "TO92"}   # in a description: often the family


# words beside a package name that leave it the plain land of that name; any other word left over (review 2026-11-23,
# a4 M2: 'SMB Gull Wing', 'TO-220 Full Pack', 'SOT-23 Thin') may name another land, so it holds
PKG_HARMLESS = set("smd smt package pkg case footprint diode diodes d led q u ic transistor mosfet bjt fet jedec jeita "
                   "eiaj pin pins lead leads ld l std standard plastic".split())
_PKG_TOKEN = re.compile(r"(?<![A-Z0-9])(SOT|TSOT|SOD|SC|DO|TO|SM[ABCF]|D2PAK|DPAK|MICROMELF|MINIMELF|MELF|LL)[-_ ]?(\d{0,3}[A-Z]{0,2})"
                        r"(?:[-_ ]?(\d)L?)?(?![A-Z0-9]|[-_ ]?\d)")


def _outline_of(name, outline):
    """Is `outline` (a family and its number: 'SOT23', 'SC70', 'TO236') an outline of the table land `name`: a name
    the tables give that land, or a package word of its own name (SOT-363_SC-70-6: SOT363, SC70)? A lead count
    written after an outline number is no part of it: 'SOT-32-3' (NXP's SOT32, the TO-126, with three leads) read
    as one word is SOT323, which is not that outline (review 2026-12-09: BD139's DigiKey device package)."""
    o = _norm(outline)
    return ALIASES.get(o) == name or DIODE_ALIASES.get(o) == name or \
        any(_norm(t.group(1) + t.group(2)) == o for t in _PKG_TOKEN.finditer(str(name).upper()))


def _beside_package(text, name, span):
    """The first word beside a package name (text[span]) that is not known to leave it the plain land `name`: another
    name of the same land ('DO-214AC, SMA'), a lead count (checked by the caller), 'SMD', 'package', a number, and
    for the lands that are mounted one way ('TO-220 vertical', an axial 'DO-41 P10.16mm horizontal') that way."""
    rest = text[:span[0]] + " " + text[span[1]:]
    rest = LEAD_COUNT.sub(" ", _strip_lib(rest) if re.match(r"^[A-Za-z0-9_.\-]+:", text[:span[0]]) else rest)
    for m in _PKG_TOKEN.finditer(rest.upper()):           # another name: of the same land, or it is not this land
        key = _norm(m.group(0))
        key = re.sub(r"L$", "", key) if re.fullmatch(r"(SOT|TSOT)\d+\dL", key) else key
        same = ALIASES.get(key) == name or DIODE_ALIASES.get(key) == name or \
            (name == "SOT-23" and key in ("SOT233", "TO2363"))            # the 3 leads of SOT-23 said with the name
        if not same:
            return m.group(0).strip()
    rest = _PKG_TOKEN.sub(" ", rest.upper())
    ok = set(PKG_HARMLESS)
    if name.startswith("TO-220"):
        ok |= {"vertical", "standing", "upright"}
    if name.startswith("TO-92"):
        ok |= {"inline", "straight"}
    if name.endswith("_Horizontal"):
        ok |= {"axial", "horizontal", "laid", "lying", "tht", "through", "hole", "mm", "pitch", "bend"}
    for tok in _SPLIT.split(rest):
        tok = tok.strip(".,")
        if not tok or not re.search(r"\w", tok) or tok.lower() in ok or re.fullmatch(r"\d{1,2}", tok) or \
                (name.endswith("_Horizontal") and re.fullmatch(r"P?\d{1,2}(?:\.\d{1,2})?(?:MM)?", tok)):   # its bend (_other_bend)
            continue
        return tok
    return None


def _count_first(text, start, ok):
    """The lead count a distributor writes before a package name (text[start:]), '8-SOT-23' like '8-SOIC', when it
    is none the land may be written with (ok: _counts_ok): eight leads are not the three-lead SOT-23. -> the count,
    or None (none written, or a land that cannot be judged: ok empty)."""
    first = re.search(r"(?<![\w.])(\d{1,2})-\s*$", text[:start])
    return int(first.group(1)) if first and ok and int(first.group(1)) not in ok else None


def _counts_ok(name):
    """The lead counts a distributor may write before the name of the table land `name` -> a set: its pin count
    ('6-SOT-553' is not the five-lead SOT-553, review 2026-12-09; '4-SOT-23' not the three-lead SOT-23); on a land with
    an exposed pad that count or one more (the pad counted as a pin); on a land with a tab its leads or one more (the
    tab counted: '4-SOT-89' is SOT-89-3's three leads and tab, '3-DPAK' TO-252-2's two). Never one fewer (stdtable
    review 2026-12-09: '4-DPAK', three leads and a tab, took the two-lead TO-252-2, and '2-SOT-89' SOT-89-3). A land
    with no pin count: none (nothing to judge by); one whose tab cannot be judged: its pin count alone."""
    e = packages().get(name) or {}
    have = e.get("pin_count")
    if not have:
        return set()
    try:
        tab = _tab_entry(name)
    except Exception:                                 # no pad table to judge a tab by: the exact count
        return {have}
    if tab:
        return {len(tab[1]), len(tab[1]) + 1}
    return {have, have + 1} if e.get("exposed_pad") else {have}


# a part search's case counting its leads beside the tab, in DigiKey's brackets: 'D2PAK (5 Leads + Tab)'. Not
# LEADS_TAB (a read's own words, any wording, one digit: _two_leads_said, _identify_tab)
CASE_LEADS_TAB = re.compile(r"\s*\(\s*(\d{1,2})\s*(?:straight\s*)?leads?\s*\+\s*tab\s*\)", re.I)


# a case text's words for leads or a body that are not the plain outline's: '(Formed Leads)' puts a TO-92's holes 2.54 mm
# apart (KiCad: TO-92_Inline_Wide), 'Long Body' and 'Flat Leads' are other outlines under the same family name
OTHER_FORM = re.compile(r"(?i)\b(?:pre-?)?(?:formed|bent|kinked|staggered|offset|cropped)\b|\blead[- ]?form(?:ing)?\b|"
                        r"\blong\s*body\b|\bflat[- ]?leads?\b")


# ... and in a sentence, where 'offset' is a voltage: 'NPN TO-92 formed lead ammo pack' (audit 2026-12-21, REL-13)
FORMED = re.compile(r"(?i)\b(?:pre-?)?(?:formed|bent|kinked)[- ]+leads?\b|\bleads?[- ]+form(?:ed|ing)?\b")


def other_form(text):
    """The words of a part search's case that say the leads or the body are not the plain outline's, or None ('TO-226-3,
    TO-92-3 (TO-226AA) (Formed Leads)' -> 'Formed'). Such a listing neither names nor confirms the plain land."""
    m = OTHER_FORM.search(str(text or ""))
    return m.group(0) if m else None


def case_said(text):
    """A part search's case text that says the part is not its family's plain outline (other_form) or counts its leads
    beside the tab, in full, else '': case_text drops such a text, so what it says is kept for not_plain_land."""
    t = str(text or "").strip()
    return t[:80] if other_form(t) or CASE_LEADS_TAB.search(t) else ""


def not_plain_land(text, name):
    """What a listing's own case text says against the checked table's land `name`, or None: its leads are formed or its
    body another one (every land of the table is the plain outline), or it counts more leads beside the tab than the
    land has (a lead with no pad). Fewer is no clash: KiCad draws some two-lead DPAKs on the land with the cut middle
    lead's pad."""
    if name not in packages():
        return None
    form = other_form(text)
    if form:
        return form.lower()
    n = leads_tab_clash(text, name)
    return f"{n} leads beside the tab" if n and n > len(_tab_entry(name)[1]) else None


_TO92 = re.compile(r"(?i)\bTO-?(?:92|226)")
_LONG_NAME = re.compile(r"(?i)long\s*body|\bTO-?92\s*-?(?:MOD|LM?|S?TM)\b|\bLSTM\b")
_FORM_NAME = re.compile(r"(?i)\b(?:pre-?)?(?:formed|bent|kinked|staggered|offset|cropped)\b|\blead[- ]?form(?:ed|ing)?\b")


def not_the_form_read(text, name, pads):
    """not_plain_land() for a land built from a datasheet read, whose sheet may draw a part's straight and its formed leads:
    what the listing's own case text says that neither the land's pads ([(number, x, y ...)], librarian.land_holes) nor the
    name the read gave its package show, or None. Formed leads stand in two rows, or 2.5 mm apart on a TO-92 whose straight
    ones stand 1.27; a TO-92's pads settle it whatever its name says, another package's name may say it too. Flat leads are
    a package of their own. Every form named has to be answered ('TO-92-3 Long Body (Formed Leads)')."""
    t, name = str(text or ""), str(name or "").replace("_", " ")
    if re.search(r"(?i)long\s*body", t) and not _LONG_NAME.search(name):
        return "long body"
    formed = _FORM_NAME.search(t)
    if formed:
        at = [sorted({round(p[k], 2) for p in pads}) for k in (1, 2)]
        rows = [[v for i, v in enumerate(a) if not i or v - a[i - 1] > 0.3] for a in at]
        line = max(rows, key=len)
        wide = _TO92.search(t) and len(line) > 1 and min(b - a for a, b in zip(line, line[1:])) >= 2.2
        said = not _TO92.search(t) and _FORM_NAME.search(name) and not re.search(r"(?i)\bstraight\b", name)
        if not (min(map(len, rows)) > 1 or wide or said):
            return formed.group(0).lower()
    m = CASE_LEADS_TAB.search(t)
    return f"{m.group(1)} leads beside the tab" if m and pads and abs(int(m.group(1)) - _lead_places(pads)) > 1 else None    # (one may be cut)


def _lead_places(pads):
    """How many pads stand in the row of leads beside a tab, whatever their numbers (seven leads read as three nets), the
    tab's own pieces and thermal vias left out."""
    size = lambda p: (round(p[3], 2), round(p[4], 2))
    tab = size(max(pads, key=lambda p: p[3] * p[4]))
    leads = [p for p in pads if size(p) != tab and not p[6]]
    return max((sum(abs(q[k] - p[k]) < 0.6 for q in leads) for k in (1, 2) for p in leads), default=len(pads))


def leads_tab_clash(text, name):
    """The lead count a part search's case states beside its tab ('TO-263-6, D2PAK (5 Leads + Tab), TO-263BA': 5) when
    the tab land 'name' has another number of leads (TO-263-2: two) -> that count, else None. The family word alone
    (D2PAK, DPAK) names the two-lead land; the case's own count says which member of the family the part is."""
    m = CASE_LEADS_TAB.search(str(text or ""))
    try:
        e = _tab_entry(name) if m else None
    except Exception:                                 # no pad table to count: nothing to compare
        e = None
    return int(m.group(1)) if e and len(e[1]) != int(m.group(1)) else None


def count_first_clash(text, name):
    """_count_first for any package word of a part search's case text against the table land `name` the text is taken
    to name -> the count that is not the land's, or None."""
    ok = _counts_ok(name)
    for m in PKG_WORD.finditer(str(text or "")):
        n = _count_first(str(text), m.start(), ok)
        if n:
            return n
    return None


def named_package(text, diode=False, weak=False, kind=None, strict=False):
    """SOT/SOD/DO-214/TO names -> (table name, how) / (None, why) / (None, None). weak (a description): a bare family
    name (SOT-23, TO-220 ...) counts only for a transistor or diode, where it means the 3-lead package. strict (a
    footprint text, a part search's case): every word beside the name must be understood (_beside_package)."""
    pdi = POWERDI123.search(str(text or ""))
    if pdi and diode and not POWER_PKG.search(POWERDI123.sub(" ", str(text))) and not EP_WORD.search(str(text)) \
            and not OTHER_LAND.search(POWERDI123.sub(" ", str(text))):
        return "D_PowerDI-123", f"{pdi.group(0).strip()} -> D_PowerDI-123 (Diodes Inc. outline, pad 1 = cathode tab)"
    if POWER_PKG.search(str(text or "")):
        return None, f"power package ({POWER_PKG.search(str(text)).group(0)}): not a standard JEDEC outline"
    t = str(text or "").upper()
    for m in re.finditer(r"(?<![A-Z0-9])(SOT|TSOT|SOD|SC|DO|TO|SM[ABCF]|D2PAK|DPAK|MICROMELF|MINIMELF|MELF|LL)[-_ ]?(\d{0,3}[A-Z]{0,2})(?:[-_ ]?(\d)L?)?(?![A-Z0-9]|[-_ ]?\d)", t):
        key = _norm(m.group(0))
        key = re.sub(r"L$", "", key) if re.fullmatch(r"(SOT|TSOT)\d+\dL", key) else key
        if key in AMBIGUOUS:
            return None, f"{m.group(0).strip()}: ambiguous ({AMBIGUOUS[key]})"
        if diode and re.match(r"(TO2[256]|D2?PAK)", key):
            return None, f"{m.group(0).strip()}: a diode in a TO / DPAK package has 2 or 3 leads"
        if weak and key in BARE_FAMILY and kind not in ("Q", "D", "LED"):
            return None, f"{m.group(0).strip()} in the description: the package family, pin count not given"
        name = ALIASES.get(key, "") if key in ALIASES else DIODE_ALIASES.get(key) if diode else None
        if key in ALIASES and name is None:
            return None, f"{m.group(0).strip()}: ambiguous"
        if name and m.group(3) and not _outline_of(name, m.group(1) + m.group(2)):
            return None, (f"{m.group(0).strip()}: the {m.group(1)}-{m.group(2)} outline with {m.group(3)} leads, not "
                          f"{name}")
        if key in DIODE_ALIASES and not diode and key not in ALIASES:
            return None, f"{m.group(0).strip()}: a diode package name on a part that is not a diode"
        if key in DIODE_ALIASES and key not in ALIASES and not DIODE_ALIASES[key].endswith("_Horizontal") and \
                NOT_DIODE.search(str(text)):                       # (axial names: _other_bend below)
            return None, f"{m.group(0).strip()}: {NOT_DIODE.search(str(text)).group(0).lower()} in the name: not the diode package"
        if name and name.startswith(("TO-220", "TO-92")) and NO_GO.search(str(text)):
            return None, f"{m.group(0).strip()}: horizontal mounting is not the standard footprint"
        if name and name.startswith("TO-92") and NO_GO_TO92.search(str(text)):
            return None, f"{m.group(0).strip()}: a wide or staggered lead form is not the standard 1.27 mm inline footprint"
        if name and name.endswith("_Horizontal") and _other_bend(str(text), name):
            return None, f"{m.group(0).strip()}: {_other_bend(str(text), name)}"
        if name and EP_WORD.search(str(text)):         # 'SOT-23-5-EP': the table's package has no exposed pad
            return None, f"{m.group(0).strip()} with an exposed pad: not the standard package (no pad under the body)"
        rest = str(text)[:m.start()] + " " + str(text)[m.end():]   # the words beside the name
        other = OTHER_LAND.search(rest)
        if name and other:
            return None, f"{m.group(0).strip()} {other.group(0).strip()}: not the plain {name} land (another lead form or size)"
        said = [int(x) for c in LEAD_COUNT.finditer(rest) for x in c.groups() if x]
        have = (packages().get(name) or {}).get("pin_count") if name else None
        first = _count_first(str(text), m.start(), _counts_ok(name)) if name else None
        said = said or ([first] if first else [])
        if name and have and said and have not in said:
            return None, (f"{m.group(0).strip()} with {said[0]} leads: {name} has {have}; name the package with its "
                          "lead count (SOT-23-5, SOT-353)")
        left = _beside_package(str(text), name, m.span()) if strict and name and name in packages() else None
        if left:
            return None, (f"{m.group(0).strip()}: {left!r} beside the package name is not understood, so it may name "
                          f"another land than the plain {name} (a lead form, a variant); name the package alone")
        if name and name in packages():
            return name, f"{m.group(0).strip()} -> {name}"
    return None, None


def not_plain_chip(texts):
    """(text, word) for the first text of a line that names a part with more than two terminals or another land than
    the plain chip of its size code, or None. One check for every text of the line: the footprint column, a KiCad
    name, the value, the part search's case text and the description (review 2026-11-23, 1.3: the long word list was
    only run over the description, so '0603 x4' or 'Resistor Network 0603' in the footprint column built a chip)."""
    for t in texts:
        t = str(t or "")
        w = MULTI_WORD.search(t) or DESC_LAND.search(t)
        if w:
            return t.strip(), w.group(0).strip()
    return None


def unread_beside_size(texts, kind):
    """(text, word) for the first footprint text that carries a chip size code and a word beside it that is not
    understood, or None. A footprint text gives the chip's size only when the rest of it is understood: any other word
    ('0603 frobnic', a variant no list knows) may name another land (review 2026-11-23, 1.3)."""
    for t in texts:
        left = unread_words(t, kind, footprint=True) if chip_size(t, strict=True, kind=kind) else None
        if left:
            return _strip_lib(t).strip(), left[0]
    return None


def footprint_for(texts, kind=None, mpn="", weak=(), maker=""):
    """texts: footprint-like strings in priority order (BOM footprint, KiCad footprint names); weak: descriptions and
    values, trusted less (no JEDEC default sizes for IC families). kind: R C L LED D F or None. maker: the line's
    maker (mpn_size: a part-number rule of another maker is not used).
    -> (table name, how) or (None, why)."""
    pk = packages()
    texts = [str(t) for t in texts if str(t or "").strip()]
    weak = [str(t) for t in weak if str(t or "").strip()]
    low = {n.lower(): n for n in pk}
    for t in texts:                                       # exact KiCad name, library prefix optional
        n = low.get(_strip_lib(t).strip().lower())
        if n and _norm(n) in AMBIGUOUS and _strip_lib(t) == t.strip():
            return None, f"{n}: ambiguous without a library prefix ({AMBIGUOUS[_norm(n)]})"
        if n:
            if NAME_RE.match(n) or not n.startswith(("R_", "C_", "L_", "LED_", "D_", "Fuse_")) or _chip_kind_ok(n, kind):
                return n, f"KiCad name {n}"
    for t in texts:                                       # 'R_0603_1608Metric_Pad0.98x0.95mm_HandSolder', '..._ThermalVias':
        v = LAND_VARIANT.search(t)                        # a land the table does not have; the plain one has other pads
        if v:
            return None, f"{_strip_lib(t).strip()}: the {v.group(1)} land variant is not in the standard table"
    for t in texts:                                       # another KiCad footprint ('R_Array_Convex_4x0603', 'TO-92_Wide',
        n = _strip_lib(t).strip()                         # 'SO-8_3.9x4.9mm_P1.27mm'): its own land, not the chip size
        if n in kicad_names() and n not in pk and (_kicad_own(t) or _norm(n) not in ALIASES and _norm(n) not in DIODE_ALIASES):
            return None, (f"{n}: KiCad's {kicad_names()[n]}:{n} is not in the checked standard table (its land is not "
                          "the table's land for the size or package in its name)")   # (bare 'TO-92' is the package)
    if kind in CHIP_PREFIX:                              # chip passives: size from the texts, then the MPN
        sizes = {}
        multi = not_plain_chip(texts + weak)              # any text of the line, before any size is read
        if multi:
            return None, (f"{_strip_lib(multi[0])[:60]!r} says {multi[1]!r}: more than two terminals or another land, "
                          "not the plain two-pad chip of that size")
        for t in texts:                                   # a footprint field naming a multi-pad part or another
            w = NOT_CHIP.search(t)                        # land on a chip size ('LED_RGB_1210', '4x0603 array')
            if w:
                return None, f"{_strip_lib(t).strip()}: names a {w.group(0).lower()}, not a two-pad chip land"
            n = _strip_lib(t).strip()                     # 'L_Wuerth_WE-PD-Typ-LS_1210': a maker's own land named
            if MAKER_LAND.match(n) or CHIP_SUFFIX.match(n):     # KiCad's way (a 12x12 mm inductor), with or without
                size = str(chip_size(t, strict=True) or chip_size(t) or "")   # a chip code it reads (R-FX10-1), not the chip
                size = "" if size.startswith("conflict") else " " + size if size else ""
                return None, f"{n}: names a maker's own land, not the{size} chip"
        for t in texts + weak:
            s = chip_size(t, strict=t in texts, kind=kind)
            if s:
                sizes.setdefault(s, t)
        left = unread_beside_size(texts, kind)
        clash = left and (size_prefix_clash(left[1], kind) or (other_size_name(left[1], kind) or (None,))[0])
        if clash:                                         # round 3 (A1): 'CP1206' on a capacitor, 'LED0603' on a resistor
            return None, (f"{left[0][:60]!r}: the size code {left[1]!r} carries the prefix of another kind of part "
                          f"({'a polarized capacitor' if clash == 'CP' else clash}"
                          f") than this {kind}: the line contradicts itself, so no chip land is built; fix the "
                          "footprint or the designator")
        if left:
            return None, (f"{left[0][:60]!r}: {left[1]!r} beside the size code is not understood, so it may name "
                          "another land than the plain chip; write the size alone or the footprint's KiCad name")
        doubt = mpn_maker_doubt(mpn, maker)               # 'C0603X7R1H104K' and no maker: metric or inch is not known
        if doubt:
            return None, doubt
        mk, ms = mpn_size(mpn, maker)
        if ms and (mk == kind or (mk == "C" and kind == "C") or (mk == "L" and kind == "L")):
            sizes.setdefault(ms, f"MPN {mpn}")
        elif ms and mk == "LED" and kind == "D":           # a chip LED filed as a diode: its size is still checked
            pass                                          # against the land (release_check.chip_size_problem)
        elif ms and mk != kind:
            return None, f"MPN {mpn} looks like a {mk} ({ms}) but the part is a {kind}"
        real = {s for s in sizes if not s.startswith("conflict")}
        if real and all(w.startswith("MPN ") for w in sizes.values()):    # the size is the MPN's alone: a footprint
            for t in texts:                                               # name the reader can't place that still
                seen = set(re.findall(r"(?<![0-9])(0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![0-9])",
                                      _strip_lib(t)))                     # names another chip code ('RF-C0402' on a
                if seen and not seen & real:                              # GRM033 0201 part): which is right is unknown
                    return None, ("size codes disagree: " + ", ".join(f"{s} ({w})" for s, w in sizes.items())
                                  + f", {'/'.join(sorted(seen))} in the footprint name {_strip_lib(t).strip()}")
        if any(s.startswith("conflict") for s in sizes) or len(real) > 1:
            return None, "size codes disagree: " + ", ".join(f"{s} ({w})" for s, w in sizes.items())
        if real:
            s = real.pop()
            n = f"{CHIP_PREFIX[kind]}_{s}_{IMP2MET[s]}Metric"
            if n in pk:
                return n, f"{kind} chip {s} from {sizes[s]}"
            return None, f"{kind} chip {s}: not a standard KiCad size"
    why = None
    for t in texts + weak:
        n, how = named_package(t, diode=kind in ("D", "LED"), weak=t not in texts, kind=kind, strict=t in texts)
        if n or how:
            return n, how
        n, how = ic_package(t, defaults=t in texts)
        if n or (how and t in texts):
            return n, how + ("" if t in texts else " (from the description)") if how else how
        why = why or how
    return None, why or "no standard package named"


def _chip_kind_ok(name, kind):
    pre = name.split("_")[0]
    return kind is None or CHIP_PREFIX.get(kind) == pre or (kind == "D" and pre == "D")


# ---------------------------------------------------------------- symbols (KiCad .kicad_sym text)
def _pin(num, name, typ, x, y, ang, ln=2.54, hide_name=True, hidden=False):
    return (f'(pin {typ} line (at {x:g} {y:g} {ang}) (length {ln:g}){" hide" if hidden else ""} '
            f'(name "{name}" (effects (font (size 1.27 1.27))))'
            f' (number "{num}" (effects (font (size 1.27 1.27)))))')


def _poly(pts, fill="none", w=0.254):
    return (f"(polyline (pts {' '.join(f'(xy {x:g} {y:g})' for x, y in pts)}) (stroke (width {w:g}) (type default))"
            f" (fill (type {fill})))")


def _rect(x1, y1, x2, y2, fill="none", w=0.254):
    return f"(rectangle (start {x1:g} {y1:g}) (end {x2:g} {y2:g}) (stroke (width {w:g}) (type default)) (fill (type {fill})))"


def _circle(x, y, r, w=0.254):
    return f"(circle (center {x:g} {y:g}) (radius {r:g}) (stroke (width {w:g}) (type default)) (fill (type none)))"


def _arc(s, m, e, w=0.254):
    return f"(arc (start {s[0]:g} {s[1]:g}) (mid {m[0]:g} {m[1]:g}) (end {e[0]:g} {e[1]:g}) (stroke (width {w:g}) (type default)) (fill (type none)))"


def _diode_body(kind):
    """Anode right, cathode (bar) left at x = -1.27: pin 1 K must be the left pin (as KiCad's Device:D)."""
    g = [_poly([(1.27, 1.27), (1.27, -1.27), (-1.27, 0), (1.27, 1.27)], "none"), _poly([(-1.27, 0), (1.27, 0)])]
    bar = {"D": [(-1.27, 1.27), (-1.27, -1.27)],
           "D_Schottky": [(-0.635, 0.762), (-0.635, 1.27), (-1.27, 1.27), (-1.27, -1.27), (-1.905, -1.27), (-1.905, -0.762)],
           "D_Zener": [(-0.762, 1.27), (-1.27, 1.27), (-1.27, -1.27), (-1.778, -1.27)],
           "D_TVS": [(-0.762, 1.27), (-1.27, 1.27), (-1.27, -1.27), (-1.778, -1.27)]}
    g.append(_poly(bar.get(kind, bar["D"])))
    if kind == "LED":
        g += [_poly([(-0.508, -1.524), (0.762, -2.794)]), _poly([(0.762, -2.794), (0.0, -2.794)]), _poly([(0.762, -2.794), (0.762, -2.032)]),
              _poly([(0.762, -1.524), (2.032, -2.794)]), _poly([(2.032, -2.794), (1.27, -2.794)]), _poly([(2.032, -2.794), (2.032, -2.032)])]
    return g


SYMBOLS = {   # kind -> (KiCad-style name, reference, description, graphics, pins [(num, name, type, x, y, angle, length)])
              # pin ends on the 100 mil grid (±5.08 mm), so wires snap to them on Altium's default grid
    "R": ("R", "R", "Resistor", [_rect(-1.016, -2.54, 1.016, 2.54)],
          [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)]),
    "R_US": ("R_US", "R", "Resistor, US symbol", [_poly([(0, 2.54), (0, 2.286), (1.016, 1.905), (-1.016, 1.143), (1.016, 0.381), (-1.016, -0.381),
                                                       (1.016, -1.143), (-1.016, -1.905), (0, -2.286), (0, -2.54)])],
             [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)]),
    "C": ("C", "C", "Unpolarized capacitor", [_poly([(-2.032, 0.762), (2.032, 0.762)], w=0.508), _poly([(-2.032, -0.762), (2.032, -0.762)], w=0.508)],
          [("1", "~", "passive", 0, 5.08, 270, 4.318), ("2", "~", "passive", 0, -5.08, 90, 4.318)]),
    "CP": ("C_Polarized", "C", "Polarized capacitor", [_rect(-2.286, 0.508, 2.286, 1.016), _rect(-2.286, -0.508, 2.286, -1.016, "outline"),
                                                        _poly([(-1.778, 2.286), (-0.762, 2.286)]), _poly([(-1.27, 2.794), (-1.27, 1.778)])],
           [("1", "~", "passive", 0, 5.08, 270, 4.064), ("2", "~", "passive", 0, -5.08, 90, 4.064)]),
    "L": ("L", "L", "Inductor", [_arc((0, 2.54), (0.635, 1.905), (0, 1.27)), _arc((0, 1.27), (0.635, 0.635), (0, 0)),
                                 _arc((0, 0), (0.635, -0.635), (0, -1.27)), _arc((0, -1.27), (0.635, -1.905), (0, -2.54))],
          [("1", "1", "passive", 0, 5.08, 270, 2.54), ("2", "2", "passive", 0, -5.08, 90, 2.54)]),
    "LED": ("LED", "D", "Light emitting diode (pin 1 = cathode)", _diode_body("LED"),
            [("1", "K", "passive", -5.08, 0, 0, 3.81), ("2", "A", "passive", 5.08, 0, 180, 3.81)]),
}
SYMBOLS["FerriteBead"] = ("FerriteBead", "FB", "Ferrite bead",
                          [_poly([(-0.508, 2.286), (2.286, -0.508), (0.508, -2.286), (-2.286, 0.508), (-0.508, 2.286)]),
                           _poly([(0, 2.54), (0, 1.778)]), _poly([(0, -2.54), (0, -1.778)])],
                          [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)])
# a ferrite bead: designator FB, its description, or a bead series' part number (Murata BLM / BLE, TDK MPZ / MMZ,
# Taiyo Yuden BK / FBMH, Laird / Wurth HZ / HI / MI / 742792 / 7427927, Bourns MH / MZ, Vishay ILBB)
# the letters of each reference in a designator cell (R in R1, FB in FB12). (?<!...): one try per run of letters, so
# the search is linear in the cell's length (a cell of 20,000 letters took seconds without it; review 2026-12-06 C4)
_REF_LETTERS = re.compile(r"(?<![A-Za-z])[A-Za-z]+(?=\d)")
FERRITE_MPN = re.compile(r"^(BLM\d|BLE\d|BLA\d|MPZ\d|MMZ\d|MAF\d|BK[PM]?\d{4}|FBMH|HZ\d{4}|HI\d{4}|MI\d{4}|7427\d|"
                         r"74279\d|MH\d{4}|MZ\d{4}|ILBB|FBMJ|BKH)")
BEAD_WORD = re.compile(r"(?i)\bbeads?\b|ferrite[- ]chip|chip[- ]ferrite")
# ... and the series that are coils, most of them with no chip size in the number (review 2026-12-23: 'ferrite bead 600R' beside SRR1260-100M):
# Murata LQ. / DFE / FDSD, Bourns SRN / SRP / SRR / SRU / SDR, Sumida CDRH / CDEP, Vishay IHLP / IHLM / IFSC, Coilcraft XAL / XEL / XFL / XGL / MSS /
# LPS / DO, TDK VLS / VLF / VLCF / SLF / CLF / SPM, Taiyo Yuden NR, Sunlord SWPA / MWSA / SWRB, Changjiang FNR, Cenker CKCS, Wurth 744
COIL_MPN = re.compile(r"LQ[BGHMPSW]\d\d|DFE\d{6}|(?:SR[NPRU]|SDR|X[AEFG]L|MSS|LPS|DO|VL[SF]|VLCF|[SC]LF|IHL[MP]|IFSC|FDSD|SWPA|MWSA|SWRB|FNR|CKCS)\d{4}|"
                      r"CDRH\d|CDEP\d|(?:SPM|NR[HSV]?)\d{4}T|744\d{4,}$")


def is_ferrite(designator="", description="", mpn=""):
    """A ferrite bead (not an inductor): its part number is of a bead's series or, when it is of no coil's (two real lists call Murata's
    coil LQM18FN4R7M00D a '4.7uH Ferrite Bead Inductor'), its description says so, or every designator is FB and the
    words name no inductor in henry ('FIXED IND 4.7UH' on FB1: a coil in a bead's place)."""
    refs, d = {r.upper() for r in re.findall(_REF_LETTERS, str(designator or ""))}, str(description or "")
    if FERRITE_MPN.match(_norm(mpn)):
        return True
    if mpn_size(mpn)[0] == "L" or COIL_MPN.match(_norm(mpn)):
        return False
    return bool(BEAD_WORD.search(d) or
                refs and refs <= {"FB"} and not re.search(r"(?i)\bIND(?:UCTORS?)?\b.*\d\s*[nuµμ]H\b", d))


# fuses, test points and plated mounting holes: KiCad's Device:Fuse / Polyfuse, Connector:TestPoint, Mechanical:MountingHole_Pad
# drawn the same way; only used on a land whose pads are exactly these pins (mechanical_symbol)
SYMBOLS["Fuse"] = ("Fuse", "F", "Fuse", [_rect(-0.762, -2.54, 0.762, 2.54), _poly([(0, 2.54), (0, -2.54)])],
                   [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)])
SYMBOLS["Polyfuse"] = ("Polyfuse", "F", "Resettable fuse, polymeric positive temperature coefficient (PTC)",
                       [_rect(-0.762, -2.54, 0.762, 2.54), _poly([(0, 2.54), (0, -2.54)]),
                        _poly([(-1.524, -2.032), (-1.524, -1.524), (1.524, 1.524)])],
                       [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)])
# thermistors and varistors: two-pin parts on a chip land like a resistor's, but never a resistor (their own symbol and
# part number; a 10k NTC must not become the library's plain 10k resistor). KiCad's Device:Thermistor_NTC / _PTC /
# Varistor, drawn the same way: a resistor body crossed by a bent line
_TH_BODY = [_rect(-1.016, -2.54, 1.016, 2.54), _poly([(-1.905, -3.175), (-1.905, -1.905), (1.905, 1.905)])]
_TWO_V = [("1", "~", "passive", 0, 5.08, 270, 2.54), ("2", "~", "passive", 0, -5.08, 90, 2.54)]
SYMBOLS["Thermistor_NTC"] = ("Thermistor_NTC", "TH", "Temperature dependent resistor, negative temperature coefficient",
                             _TH_BODY, _TWO_V)
SYMBOLS["Thermistor_PTC"] = ("Thermistor_PTC", "TH", "Temperature dependent resistor, positive temperature coefficient",
                             _TH_BODY, _TWO_V)
SYMBOLS["Varistor"] = ("Varistor", "RV", "Voltage dependent resistor", _TH_BODY, _TWO_V)
SENSOR_SYMBOL = {"NTC": "Thermistor_NTC", "PTC": "Thermistor_PTC", "VAR": "Varistor"}
SENSOR_FOLDER = {"NTC": "Thermistors", "PTC": "Thermistors", "TH": "Thermistors", "VAR": "Varistors"}
SYMBOLS["TestPoint"] = ("TestPoint", "TP", "Test point", [_circle(0, 3.302, 0.762)], [("1", "1", "passive", 0, 0, 90, 2.54)])
SYMBOLS["MountingHole_Pad"] = ("MountingHole_Pad", "H", "Mounting hole with a plated pad (pin 1)", [_circle(0, 1.27, 1.27, 0.508)],
                               [("1", "1", "passive", 0, -2.54, 90, 2.54)])
PTC = re.compile(r"(?i)\bPTC\b|poly ?fuse|polyswitch|(?<!non-)(?<!non )(?<!not )(?<!\bnon)resettable|\bPPTC\b|multifuse|"
                 r"\bhold\b.{0,30}\btrip\b|\btrip\b.{0,30}\bhold\b|"        # '6V Fuse 3A Hold 5A Trip': the two currents of a resettable one
                 r"\bMF-(?:[A-Z]*SM|R|USM|LSMF)|\b(?:nano|micro|mini)SMD|\b0ZC[A-Z]|"
                 r"\b(?:0402|0603|0805|1206|1210|1812|2016|2920)L\d{3}")     # Littelfuse PolySwitch chip PTCs: 1206L050
SYMBOLS["Crystal"] = ("Crystal", "Y", "Two pin crystal", [_rect(-1.143, 1.905, 1.143, -1.905), _poly([(-1.905, 1.27), (-1.905, -1.27)]),
                                                         _poly([(1.905, 1.27), (1.905, -1.27)])],
                      [("1", "~", "passive", -5.08, 0, 0, 3.175), ("2", "~", "passive", 5.08, 0, 180, 3.175)])
# fiducials and unplated mounting holes: KiCad's Mechanical:Fiducial / Mechanical:MountingHole have no pins (nothing
# connects to them); only used on a KiCad Fiducial / MountingHole land with no numbered pad (mechanical_symbol)
SYMBOLS["Fiducial"] = ("Fiducial", "FID", "Fiducial marker", [_circle(0, 0, 1.27, 0.508)], [])
SYMBOLS["MountingHole"] = ("MountingHole", "H", "Mounting hole, not connected", [_circle(0, 0, 1.27, 0.508)], [])
PINLESS = ("Fiducial", "MountingHole")          # symbol keys with no pins: the release check takes them without a pin
MECHANICAL = {"TestPoint": ("TP",), "MountingHole": ("H", "MH"), "Fuse": ("F",), "Crystal": ("Y", "X", "XTAL", "XT"),   # KiCad
              "Fiducial": ("FID", "FD", "FM")}
                                                                                                    # library -> designators


def _micro_b_shell_six(land):
    """KiCad's older USB Micro-B lands number the shell's tabs under the housing 6, as its USB_B_Micro symbol does
    (10103594-0001LF). land: [[number, x, y, w, h, ...]] (librarian.land_holes) -> True when 1-5 are the five contacts, one row
    of equal surface pads 0.65 mm apart in order, and every pad 6 is a large one well out of that row: no sixth contact."""
    row = {str(p[0]): p for p in land or () if str(p[0]) in "12345" and str(p[0])}
    six = [p for p in land or () if str(p[0]) == "6"]
    if len(row) != 5 or sum(str(p[0]) in row for p in land) != 5 or not six or any(p[5] for p in row.values()):
        return False
    pins = [row[str(i)] for i in range(1, 6)]
    a, b = (1, 2) if abs(pins[4][1] - pins[0][1]) > abs(pins[4][2] - pins[0][2]) else (2, 1)     # along the row, across it
    steps = [pins[i + 1][a] - pins[i][a] for i in range(4)]
    if any(abs(p[b] - pins[0][b]) > 0.02 or abs(p[3] - pins[0][3]) > 0.02 or abs(p[4] - pins[0][4]) > 0.02 for p in pins) or \
            not (all(abs(d - 0.65) <= 0.02 for d in steps) or all(abs(d + 0.65) <= 0.02 for d in steps)):
        return False
    return all(p[3] * p[4] >= 2 * pins[0][3] * pins[0][4] and
               abs(p[b] - pins[0][b]) >= (p[2 + b] + pins[0][2 + b]) / 2 + 0.5 for p in six)


def mechanical_symbol(fp_source, designator, pads, text="", land=None):
    """(symbol key, why) for a fuse, test point, mounting hole or 2-pad crystal built on one of KiCad's own lands of that library
    (fp_source 'kicad:TestPoint:TestPoint_Pad_D1.0mm', 'standard:Fuse:Fuse_1206_3216Metric'), or (None, why). Every
    designator of the line must be of that kind (TP, H / MH, F, FID) and the land's numbered copper pads (pads: their set)
    must be exactly the symbol's pins: a test point one pad 1; a plated mounting hole pad 1; a fuse 1 and 2; an
    unplated mounting hole and a fiducial none (their symbols have no pins, as KiCad's Mechanical: ones).
    text: the line's value, description and MPN: a PTC / resettable fuse gets the Polyfuse symbol.
    land: the land's pads with their places (librarian.land_holes), for a USB Micro-B land with a pad 6."""
    parts = str(fp_source or "").split(":")
    if len(parts) != 3 or parts[0] not in ("kicad", "standard"):
        return None, "the land is not one of KiCad's own (no library to tell its kind)"
    lib = parts[1]
    row = re.search(r"_1x(\d{2})(?:-1MP)?(?:_|$)", parts[2])
    conn_refs = {"J", "P", "X", "CN", "CON", "XS", "XP", "TB", "USB"}
    refs = {re.match(r"[A-Z]+", r).group(0) for r in re.findall(_REF_LETTERS, str(designator or "").upper())}
    if lib == "Connector_USB" and re.match(r"USB_Micro-B_", parts[2]):
        if not refs or not refs <= conn_refs:
            return None, f"no standard symbol: designator {designator or '(none)'} on a {lib} land"
        if set(pads) - {"SH"} == {"1", "2", "3", "4", "5", "6"} and _micro_b_shell_six(land):
            both = "SH" in pads
            return "USB_Micro-B_Receptacle_Shell6" + ("_SH" if both else ""), ("USB Micro-B receptacle, contacts 1-5 as the USB "
                "specification numbers them, the shell's tabs under the housing 6" + (", its other tabs SH" if both else ""))
        if set(pads) != {"1", "2", "3", "4", "5", "SH"}:
            return None, f"USB Micro-B land with pads {sorted(pads)}"
        return "USB_Micro-B_Receptacle", "USB Micro-B receptacle, contacts 1-5 as the USB specification numbers them, shell SH"
    if lib.startswith(("Connector", "TerminalBlock")) and row and not re.search(r"(?i)MountingPin|_MP|Shield", parts[2]):
        n = int(row.group(1))                             # one row of n pins, KiCad's own land numbered 1..n: the
        mp = bool(re.search(r"-1MP(?:_|$)", parts[2]))    # generic single-row connector symbol (and the land's
        if not refs or not refs <= conn_refs:             # mounting pads as one MP pin)
            return None, f"no standard symbol: designator {designator or '(none)'} on a {lib} land"
        if set(pads) != {str(i) for i in range(1, n + 1)} | ({"MP"} if mp else set()) or not 1 <= n <= 40:
            return None, f"connector land 1x{n:02d} with pads {sorted(pads)}"
        return (f"Conn_01x{n:02d}" + ("_MountingPin" if mp else ""),
                f"single-row connector, pins 1-{n} as the land numbers them" + (", mounting pads MP" if mp else ""))
    want = MECHANICAL.get(lib)
    if lib == "TestPoint":                            # a test point a BOM counts among its connectors (J69): one pad
        want += tuple(conn_refs)                      # is one pin whatever its designator's letter
    refs = {re.match(r"[A-Z]+", r).group(0) for r in re.findall(_REF_LETTERS, str(designator or "").upper())}
    if not want or not refs or not refs <= set(want):
        return None, f"no standard symbol: designator {designator or '(none)'} on a {lib} land"
    pads = set(pads)
    if lib == "Crystal":                              # KiCad's 2-pad crystal lands (4-pad ones have other pins)
        return ("Crystal", "crystal, 2 pins") if pads == {"1", "2"} else (None, f"crystal land with pads {sorted(pads)}")
    if lib == "Fiducial":                             # KiCad's fiducials: one copper dot with no pad number
        return ("Fiducial", "fiducial, no pad number: a symbol with no pins") if not pads else \
            (None, f"fiducial land with numbered pads {sorted(pads)}")
    if lib == "TestPoint":
        return ("TestPoint", "test point, one pad") if pads == {"1"} else (None, f"test point land with pads {sorted(pads)}")
    if lib == "MountingHole":
        if not pads:                                      # an unplated hole: nothing connects, so KiCad's pinless
            return "MountingHole", "mounting hole, no pad: a symbol with no pins"   # Mechanical:MountingHole
        return ("MountingHole_Pad", "mounting hole, plated pad 1") if pads == {"1"} else \
            (None, f"mounting hole land with pads {sorted(pads)}")
    if pads != {"1", "2"}:
        return None, f"fuse land with pads {sorted(pads)}"
    return ("Polyfuse", "resettable (PTC) fuse, 2 pins") if PTC.search(str(text)) else ("Fuse", "fuse, 2 pins")


# A fuse whose land is built from its own datasheet (librarian.put_datasheet). A fuse has no pin list: the datasheet
# numbers neither terminal, and either way round is the same part. What makes a part a fuse is never the read: every
# designator of its BOM line is an F AND the part search's own description says fuse (DigiKey 'FUSE BRD MNT 2A
# 125VAC/VDC 2SMD', 'PTC RESET FUSE 6V 500MA 1206'; Mouser 'Surface Mount Fuses OMF 125V 1.25A') ...
FUSE_SAID = re.compile(r"(?i)\bfuses?\b")
# ... and nothing says it is one of the things sold beside a fuse. Review 2026-12-06: 'FUSE HLDR CART ...' and 'FUSE
# CLIP ...' were taken for fuses. A clip is ONE terminal on joined pads (a fuse symbol across them shorts the fuse
# out), a holder or block can have more pads than two, and its land is the holder's. Asked of the part search's
# description and of the BOM line's own words
BESIDE_A_FUSE = re.compile(r"(?i)hold(?:er|ers|r|rs)\b|hld(?:r|rs|er|ers)?\b|\bclips?\b|\bblocks?\b|\bbloks?\b|\bblks?\b|"
                           r"\bcovers?\b|\bcaps?\b|\bkits?\b|accessor|\bcarriers?\b|\bsockets?\b|\bpullers?\b|\bbases?\b|"
                           r"\bboots?\b|\badapt[eo]rs?\b|\binsulat|\bretain|\bspares?\b|\breplacement|\bassortments?\b|"
                           r"\bsamples?\b|\btaps?\b|\bbox(?:es)?\b|\bpanels?\b|\bhousings?\b|\bshrouds?\b|\bcontacts?\b|"
                           r"\btesters?\b|\btools?\b|\bextract|\blabels?\b|\bmarkers?\b")
# ... written as one word with it or not ('FUSEHOLDER', 'FUSEHLDR', 'fuseclip', 'fused'): a word that holds 'fuse' is a
# fuse only as these (Polyfuse and Multifuse are makers' names for a resettable one)
PLAIN_FUSE_WORDS = frozenset("fuse fuses polyfuse polyfuses multifuse multifuses".split())
# ... nor that it is another part with the word in its name (an eFuse or hot-swap IC, a fusible resistor, a diode,
# varistor or connector 'with fuse'). Asked of the part search's description only: its words are a distributor's own
# few, where a BOM's free text says what the fuse is for ('input fuse of the LED driver'). Any doubt holds the part
FUSE_IN_NAME_ONLY = re.compile(
    r"(?i)\bwith\b|\bw/|e-?fuse|electronic|hot[ -]?swap|\bICs?\b|\bctrl|controller|driver|regulator|(?<!poly)switch|\bSW\b|"
    r"monitor|supervisor|protector|resist|\bRES\b|fusible|diode|\bTVS\b|zener|\bLEDs?\b|thyristor|sidac|varistor|"
    r"\bMOVs?\b|\bGDTs?\b|gas discharge|arrest|suppress|capacitor|\bCAP\b|inductor|\bIND\b|ferrite|\bbeads?\b|\bchokes?\b|"
    r"thermistor|crystal|oscillator|\bXTAL\b|transistor|mosfet|\bFETs?\b|relay|transformer|sensor|module|\bconn\b|"
    r"connector|header|\bjacks?\b|\bplugs?\b|receptacle|terminal|\bterm\b|indicat|\balarm|\blamps?\b|battery|antenna|"
    r"filter|\barrays?\b|\bnetworks?\b|\bdual\b|\btriple\b|\bquad\b|protect|\bprot\b|\bheater")
# the part search's package, where 'Square End Block' is a fuse's own shape: a holder's, clip's or cover's is none ...
FUSE_PACKAGE_NOT = re.compile(r"(?i)hold(?:er|ers|r|rs)\b|\bhldrs?\b|\bclips?\b|\bcovers?\b|\bcaps?\b|\bkits?\b|accessor|"
                              r"\bcarriers?\b|\bsockets?\b")
# ... but for a fuse sold fitted in its holder, as its package says it ('2-SMD, Square End Block with Holder', Littelfuse
# 154): the land is then the assembly's own, and it counts only when the text also says it has two terminals
WITH_HOLDER = re.compile(r"(?i)\bwith\s+holder\b")
# how many terminals the text gives the part: '2SMD', '2-SMD', '3 terminal', '4 pin' (never a size: '0603 SMD'), and a
# package named with its lead count ('8-SOIC', 'SOT-23-3')
FUSE_TERMINALS = re.compile(r"(?i)(?<![\w.])(\d{1,2})\s*(?:-\s*)?(?:SMD|SMT|pins?|pos(?:itions?)?|leads?|term(?:inal)?s?|pads?|"
                            r"poles?|contacts?)\b")
FUSE_PACKAGE_LEADS = (re.compile(r"(?<![\w.])(\d{1,3})\s*-\s*[A-Za-z]"), re.compile(r"(?i)\b(?:T?SOT|TO|SC)-?\d+[A-Z]*-(\d+)\b"))
# ... a transistor's or IC's package named with no lead count ('SOT-23', 'TO-220') has more than two
MANY_LEAD_PACKAGE = re.compile(r"(?i)\b(?:T?SOT|TO)-?\d+[A-Z]*\b(?!\s*-\s*\d)")
# ... and no text says it is a fuse whose land is not two pads of its own (review 2026-12-07): a thermal cut-off, a
# leaded fuse (axial, radial, TR5 / TE5, through-hole), a cartridge (5 x 20 mm, 6.3 x 32 mm, 3AG / 3AB) or blade fuse
# that sits in clips or a holder, a fuse link or a bolt-down fuse. Asked of the part search's description and package
# and of the BOM line's words, after DigiKey's long description of every board-mount fuse says what it is not:
# 'Fuse Board Mount (Cartridge Style Excluded) Surface Mount 1206'
NOT_A_TWO_PAD_FUSE = re.compile(
    r"(?i)\bthermal|\bcut-?\s?offs?\b|\bTCOs?\b|\baxial|\bradial|\bthr(?:ough|u)[\s-]*holes?\b|\bTHT\b|\bPTH\b|\bleaded\b|"
    r"\bT[RE]\s?5\b|\bcart(?:ridge)?s?\b|\bcrtrdge\b|\b[1-8]A[BG]\b|1/4\s*(?:(?:\"|in\b|inch)\s*)?[x×]\s*1-?1/4|"
    r"(?<![\w.])(?:5|6\.3|6\.35|10|14|22)\s*(?:mm\s*)?[x×]\s*(?:15|20|25|30|31\.75|31\.8|32|38|51|58)\s*(?:mm)?(?![\w.])|"
    r"\bblades?\b|\bbolt|\blinks?\b")
CARTRIDGE_EXCLUDED = re.compile(r"(?i)(?:\(|(?<!\s))\s*cartridge\s+style\s+excluded\s*\)?")


def fuse_part(designator, said, package="", line=(), mpn=""):
    """(symbol key, why) for a part that is a plain two-terminal fuse by what the BOM and the part search say of it,
    or (None, why not): 'Fuse', or 'Polyfuse' for a resettable (PTC) one. designator: the BOM line's designators (all
    must be F). said: the part search's description, which must call it a fuse and nothing else (FUSE_SAID,
    BESIDE_A_FUSE, FUSE_IN_NAME_ONLY). package: the part search's package. line: the BOM line's own description and
    value (they may not call it a holder either). mpn: a resettable fuse's series (PTC).
    The datasheet read is never asked: a read can call anything a fuse. No text may call it a thermal cut-off or a
    leaded, cartridge or blade fuse (NOT_A_TWO_PAD_FUSE). A terminal count the text gives must be two, and a package
    of a transistor's with no count is more (MANY_LEAD_PACKAGE); a fuse sold in its holder counts only when the text
    gives that count (WITH_HOLDER). Unsure is None: the part is then held for its pin list as before."""
    refs = {re.match(r"[A-Z]+", r).group(0) for r in re.findall(r"[A-Za-z]+(?=\d)", str(designator or "").upper())}
    said, package = str(said or ""), str(package or "")
    line = [str(t or "") for t in (line or ())]
    if refs != {"F"}:
        return None, f"designator {designator or '(none)'} is not a fuse's"
    if not FUSE_SAID.search(said):
        return None, "the part search does not call the part a fuse"
    for t in [said] + line:
        m = BESIDE_A_FUSE.search(t)
        odd = m.group(0) if m else next((w for w in re.findall(r"[A-Za-z]+", t) if "fuse" in w.lower()
                                         and w.lower() not in PLAIN_FUSE_WORDS), None)
        if odd:
            return None, f"'{t.strip()[:60]}' says {odd.lower()}: a fuse's holder, clip, cover or kit is no fuse"
    m = FUSE_IN_NAME_ONLY.search(said)
    if m:
        return None, f"the part search's '{said.strip()[:60]}' says {m.group(0).lower()}: not known to be a plain fuse"
    for t in [said, package] + line:
        m = NOT_A_TWO_PAD_FUSE.search(CARTRIDGE_EXCLUDED.sub(" ", t))
        if m:
            return None, (f"'{t.strip()[:60]}' says {m.group(0).strip().lower()}: a thermal cut-off, leaded, cartridge or "
                          "blade fuse has no land of two pads of its own")
    bare = WITH_HOLDER.sub(" ", package)
    m = FUSE_PACKAGE_NOT.search(bare)
    if m:
        return None, f"the part search's package '{package.strip()[:60]}' is a {m.group(0).lower()}'s"
    counts = {int(n) for t in [said, package] + line for n in FUSE_TERMINALS.findall(t)}
    counts |= {int(n) for rx in FUSE_PACKAGE_LEADS for n in rx.findall(package)}
    if counts - {2}:
        return None, f"the part search gives the part {sorted(counts - {2})[0]} terminals, not two"
    if not counts and MANY_LEAD_PACKAGE.search(package):
        return None, f"the part search's package '{package.strip()[:60]}' has more than two leads"
    if bare != package and counts != {2}:
        return None, "sold in its holder, and nothing says the part has two terminals"
    if PTC.search(" ".join([said] + line + [str(mpn or "")])):
        return "Polyfuse", "a resettable (PTC) fuse by the BOM's designator and the part search's description"
    return "Fuse", "a fuse by the BOM's designator and the part search's description"


for _k, _d in (("D", "Diode"), ("D_Schottky", "Schottky diode"), ("D_Zener", "Zener diode"), ("D_TVS", "TVS diode (unidirectional)")):
    SYMBOLS[_k] = (_k, "D", f"{_d} (pin 1 = cathode)", _diode_body(_k), [("1", "K", "passive", -5.08, 0, 0, 3.81), ("2", "A", "passive", 5.08, 0, 180, 3.81)])

# a TVS diode that conducts both ways (SMBJ24CA): two triangles tip to tip on one bar with bent ends, no cathode; pins
# A1 / A2 like KiCad's Device:D_TVS, either way round on the land
SYMBOLS["D_TVS_Bidirectional"] = (
    "D_TVS_Bidirectional", "D", "TVS diode, bidirectional (pins A1 / A2)",
    [_poly([(-2.54, 1.27), (-2.54, -1.27), (0, 0), (-2.54, 1.27)], "none"),
     _poly([(2.54, 1.27), (2.54, -1.27), (0, 0), (2.54, 1.27)], "none"),
     _poly([(0.508, 1.27), (0, 1.27), (0, -1.27), (-0.508, -1.27)]), _poly([(-2.54, 0), (2.54, 0)])],
    [("1", "A1", "passive", -5.08, 0, 0, 2.54), ("2", "A2", "passive", 5.08, 0, 180, 2.54)])

BJT = lambda pnp: [_circle(1.27, 0, 2.8194), _poly([(0.635, 1.905), (0.635, -1.905)], w=0.508), _poly([(0.635, 0.635), (2.54, 2.54)]),
                   _poly([(0.635, -0.635), (2.54, -2.54)]), _poly([(-2.54, 0), (0.635, 0)])] + (
    [_poly([(2.286, -1.778), (1.778, -2.286), (1.27, -1.27), (2.286, -1.778)], "outline")] if pnp else
    [_poly([(1.524, -2.286), (2.286, -1.524), (2.54, -2.54), (1.524, -2.286)], "outline")])
FET = lambda pch: [_circle(1.27, 0, 2.8194), _poly([(0.254, 1.905), (0.254, -1.905)]), _poly([(0.762, 2.286), (0.762, 1.27)], w=0.508),
                   _poly([(0.762, 0.508), (0.762, -0.508)], w=0.508), _poly([(0.762, -1.27), (0.762, -2.286)], w=0.508),
                   _poly([(0.762, 1.778), (2.54, 1.778), (2.54, 2.54)]), _poly([(0.762, -1.778), (2.54, -1.778), (2.54, -2.54)]),
                   _poly([(0.762, 0), (2.54, 0), (2.54, -1.778)]), _poly([(-2.54, 0), (0.254, 0)])] + (
    [_poly([(2.286, 0), (1.27, 0.381), (1.27, -0.381), (2.286, 0)], "outline")] if pch else
    [_poly([(1.016, 0), (2.032, 0.381), (2.032, -0.381), (1.016, 0)], "outline")])


def _three(kind, order):
    """3-pin discrete: order = pin names for pins 1, 2, 3 (B/E/C or G/S/D)."""
    pos = {"B": (-5.08, 0, 0), "G": (-5.08, 0, 0), "C": (2.54, 5.08, 270), "D": (2.54, 5.08, 270), "E": (2.54, -5.08, 90),
           "S": (2.54, -5.08, 90)}
    pins = [(str(i + 1), nm, "input" if nm in "BG" else "passive", *pos[nm], 2.54) for i, nm in enumerate(order)]
    g = BJT(kind == "PNP") if kind in ("NPN", "PNP") else FET(kind == "PMOS")
    desc = {"NPN": "NPN transistor", "PNP": "PNP transistor", "NMOS": "N-channel MOSFET", "PMOS": "P-channel MOSFET"}[kind]
    ref = "Q"
    return (f"Q_{kind}_{''.join(order)}", ref, f"{desc}, pins {', '.join(f'{i + 1}={n}' for i, n in enumerate(order))}", g, pins)


SO8_FET = "SSSGDDDD"      # a single MOSFET in an SO-8: pins 1-3 source, 4 gate, 5-8 drain (the industry's one order)


def so8_fet_orders():
    """The one order a single SO-8 MOSFET is built with, and the others a datasheet could print instead (the gate on
    another of pins 1-4, or drain and source sides swapped): a pin check must agree with the first and none of these."""
    alts = []
    for g in range(4):
        side = ["S"] * 4
        side[g] = "G"
        alts += ["".join(side) + "DDDD", "DDDD" + "".join(side)]
    return SO8_FET, [o for o in alts if o != SO8_FET]


def _eight(kind, order):
    """A single MOSFET with its terminals on several pins (SO-8: 'SSSGDDDD'): the 3-pin MOSFET drawing, each terminal's
    first pin drawn and the others stacked on it, hidden (as KiCad's own Q_NMOS_SSSGDDDD-style symbols)."""
    pos = {"G": (-5.08, 0, 0), "D": (2.54, 5.08, 270), "S": (2.54, -5.08, 90)}
    seen, pins = set(), []
    for i, nm in enumerate(order):
        pins.append((str(i + 1), nm, "input" if nm == "G" else "passive", *pos[nm], 2.54, True, nm in seen))
        seen.add(nm)
    desc = {"NMOS": "N-channel MOSFET", "PMOS": "P-channel MOSFET"}[kind]
    return (f"Q_{kind}_{order}", "Q", f"{desc}, pins {', '.join(f'{i + 1}={n}' for i, n in enumerate(order))}",
            FET(kind == "PMOS"), pins)


def _diode3(kind, order):
    """A single diode in a three-lead package (SOT-23, SC-70): order = the roles of pins 1, 2, 3, 'A' anode, 'K'
    cathode, 'N' not connected ('ANK': BAS16, BAT54). The diode as the 2-pin symbol draws it (cathode left), and the
    lead with no connection as a no-connect pin below the body, so every pad of the land has its pin."""
    if sorted(order) != ["A", "K", "N"]:
        raise KeyError(f"not a single diode's pin order: {order}")
    g = _diode_body(kind if kind in ("D", "D_Schottky", "D_Zener") else "D")
    at = {"K": ("K", "passive", -5.08, 0, 0, 3.81), "A": ("A", "passive", 5.08, 0, 180, 3.81),
          "N": ("NC", "no_connect", 0, -5.08, 90, 2.54)}
    pins = [(str(i + 1), *at[r]) for i, r in enumerate(order)]
    what = {"D": "Diode", "D_Schottky": "Schottky diode", "D_Zener": "Zener diode"}.get(kind, "Diode")
    roles = {"A": "anode", "K": "cathode", "N": "not connected"}
    return (f"{kind if kind in ('D', 'D_Schottky', 'D_Zener') else 'D'}_{order}", "D",
            f"{what}, three leads: {', '.join(f'{i + 1} = {roles[r]}' for i, r in enumerate(order))}", g, pins)


def _regulator(order, adj_names):
    """3-pin linear regulator box; order = names for pins 1..3 (VI, VO, GND or ADJ); tab = the VO pin's number."""
    side = {"VI": (-7.62, 0, 0), "VO": (7.62, 0, 180), "GND": (0, -7.62, 90), "ADJ": (0, -7.62, 90)}
    typ = {"VI": "power_in", "VO": "power_out", "GND": "power_in", "ADJ": "input"}
    pins = [(str(i + 1), nm, typ[nm], *side[nm], 2.54) for i, nm in enumerate(order)]
    return (f"Regulator_Linear_{'_'.join(order)}", "U", f"Linear regulator, pins {', '.join(f'{i + 1}={n}' for i, n in enumerate(order))}",
            [_rect(-5.08, 2.54, 5.08, -5.08, "background")], pins)


# MPN family -> (allowed packages (table names), symbol builder args)
FAMILY = [
    (r"^(MMBT(3904|2222A?|4401|5551|A42|A06|A05|2369)|BC8(17|18|46|47|48|49|50)|BCW3[123]|S8050|MMBT8050)", ("SOT-23",), ("NPN", "BEC")),
    (r"^(MMBT(3906|2907A?|4403|5401|A92|A56|A55)|BC8(07|08|56|57|58|59|60)|S8550|MMBT8550)", ("SOT-23",), ("PNP", "BEC")),
    (r"^(2N7002|BSS138|BSS123|AO340[0246]|AO341[68]|AO3422|SI230[24]|SI2312|DMG230[2]|IRLML(2502|6344|6346|0030|0040|0060|2030|2060|6244))", ("SOT-23",), ("NMOS", "GSD")),
    (r"^(BSS84|AO340[17]|AO341[359]|AO3423|SI230[15]|SI2307|DMG230[57]|IRLML(6402|6401|2244|2246|5103|5203|9301|9303))", ("SOT-23",), ("PMOS", "GSD")),
    (r"^(2N3904|2N3906|2N2222A?|2N2907A?|2N440[13]|2N5401|2N5551)", ("TO-92_Inline",), ("NPN|PNP", "EBC")),
    (r"^(BC3[23]7|BC54[6-9]|BC55[6-9]|BC550|BC560)", ("TO-92_Inline",), ("NPN|PNP", "CBE")),
    (r"^2N7000", ("TO-92_Inline",), ("NMOS", "SGD")),
    (r"^BS170", ("TO-92_Inline",), ("NMOS", "DGS")),
    (r"^(AMS1117|LM1117|LD1117S|NCP1117ST|TLV1117|SPX1117M3|HT1117|CJT1117)", ("SOT-223-3_TabPin2",), ("REG", "1117")),
    (r"^(L|LM|MC|UA|KA)?78\d\d", ("TO-220-3_Vertical",), ("REG", "78")),
    (r"^(L|LM|MC|UA|KA)?79\d\d", ("TO-220-3_Vertical",), ("REG", "79")),
    (r"^LM317T", ("TO-220-3_Vertical",), ("REG", "317")),
    (r"^(L|LM|MC|UA|KA)?78L\d\d", ("TO-92_Inline", "SOT-89-3"), ("REG", "78L")),
]
# anchored at the token end: 'SOT-23W', 'TO-92Mini-2', 'TO-92_Wide', 'SOT-223-5' are other lands, not the family's
# (lead-count suffixes of the family's own land: SOT-223-3L, TO-220AB-3, SOT-23_3L, TO-261-4; TO-92A / TO-92AP are
# makers' names for the inline TO-92)
FAMILY_PKG = {"SOT-23": r"\bSOT-?23(?:_3L?)?(?:_TR)?(?![-\w])", "TO-92_Inline": r"\bTO-?92(?:AP?)?(?![-\w])",
              "SOT-223-3_TabPin2": r"\bSOT-?223(?:-[34]L?)?(?![-\w])|\bTO-?261(?:AA)?(?:-[34])?(?![-\w])",
              "TO-220-3_Vertical": r"\bTO-?220(?:AB)?(?:-3L?)?(?![-\w])", "SOT-89-3": r"\bSOT-?89(?:-3L?)?(?![-\w])"}
PNP_RE = re.compile(r"^(2N3906|2N2907|2N4403|2N5401|BC3[2]7|BC55[6-9]|BC560)")


# The TVS series whose part numbers end in A for one direction and CA (or C) for both (Littelfuse, Vishay, Bourns,
# onsemi, ST all number SMAJ/SMBJ/SMCJ/P6KE/1.5KE this way): SMBJ5.0A is unidirectional, SMBJ5.0CA bidirectional
TVS_SERIES = re.compile(r"^(?:SMAJ|SMBJ|SMCJ|SMDJ|SMLJ|P4SMA|P6SMB|1SMB|SMF|P4KE|P6KE|1\.5KE|1\.5SMC|5KP|3KP|15KP)"
                        r"(\d{1,3}(?:\.\d)?)(C?)A(?:[-_].*|\b.*)?$", re.I)


# The package these series' own names carry (Littelfuse / Vishay / Bourns / onsemi / ST datasheets: SMAJ = DO-214AC
# (SMA), SMBJ and P6SMB = DO-214AA (SMB), SMCJ and 1.5SMC = DO-214AB (SMC), P4SMA = SMA; onsemi 1SMA / 1SMB / 1SMC
# zeners and TVS). Review 2026-12-06 (B2): 'SMBJ5.0A' on a footprint cell 'SMA' was released on the SMA land.
SERIES_PACKAGE = re.compile(r"^(?:(?:SM|P4SM|1SM)(A)J?|(?:SM|P6SM|1SM)(B)J?|(?:SM|1\.5SM|1SM)(C)J?)(?=\d)", re.I)


def series_package(mpn):
    """'SMA' / 'SMB' / 'SMC' when a diode's part number starts with a series name that carries its package (SMAJ5.0A,
    SMBJ24CA, SMCJ33A, P4SMA6.8A, P6SMB15CA, 1.5SMC33A, 1SMA5918BT3G, 1SMB5.0AT3G), else None. Used to hold a land
    another source names (librarian.package_clash) and to confirm KiCad's own for that symbol (diode_pair_doubt): never
    to pick one."""
    s = re.sub(r"\s+", "", str(mpn or "")).upper()
    m = SERIES_PACKAGE.match(s)
    if not m or re.match(r"^SM[ABC]\d", s):              # 'SMA6J5.0A' / 'SMB10...' are other makers' forms: not read
        return None
    return "SM" + next(g for g in m.groups() if g).upper()


def tvs_bidirectional(mpn, description=""):
    """True when the MPN is one of the A / CA numbered TVS series with CA or C (SMBJ24CA) and the description does not
    say unidirectional, or (no such MPN) the description says bidirectional and not unidirectional (a part search's
    'Bidirectional Channels: 1', PESD5V0S1BL). Anything else is not known to be bidirectional."""
    d = str(description or "")
    bi = re.search(r"(?i)\bbi-?directional|\bbidir|\bBI\b", d)
    uni = re.search(r"(?i)\buni-?directional|\bunidir|\bUNI\b", d)
    m = TVS_SERIES.match(str(mpn or "").strip())
    if m:
        return bool(m.group(2)) and not uni
    return bool(bi) and not uni


def tvs_unidirectional(mpn, description=""):
    """True when the MPN is one of the A / CA numbered TVS series with A alone (SMBJ5.0A, P6KE6.8A-E3/54) and the
    description does not say bidirectional, or (no such MPN) the description says unidirectional. A CA number, or a
    description and number that disagree, is never unidirectional (the part is held for its symbol)."""
    d = str(description or "")
    bi = re.search(r"(?i)\bbi-?directional|\bbidir|\bBI\b", d)
    uni = re.search(r"(?i)\buni-?directional|\bunidir|\bUNI\b", d)
    m = TVS_SERIES.match(str(mpn or "").strip())
    if m:
        return not m.group(2) and not bi
    return bool(uni) and not bi


# two-pin parts filed as diodes that the table draws no symbol for: never the plain diode
UNDRAWN_DIODE = re.compile(r"(?i)\b(?:varactors?|varicaps?|var(?:iable)?[ -]?cap(?:acitance)?|tuning|lasers?|emitters?|"
                           r"photo[ -]?(?:diodes?|trans\w*|detectors?)|gas[ -]discharge|GDTs?|sidacs?|diacs?|thyristors?|"
                           r"varistors?)\b")


# a plain diode, as a listing names it ('DIODE STANDARD 200V 1A', 'DIODE STD', 'DIODE GEN PURP'), and the words that a
# plain and a Schottky diode share ('Rectifiers 1A 40V', 'Switching Diode')
PLAIN_DIODE_WORD = re.compile(r"(?i)\bstandard\b|\bstd\b|\bgen(?:eral|\.)?[\s-]*purp(?:ose|\.)?\b")
RECTIFIER_WORD = re.compile(r"(?i)\brectif\w*|\bswitching\b|\brecovery\b|\bsmall[\s-]*signal\b")
DIODE_NAMES = {"D": "plain diode", "D_Schottky": "Schottky", "D_Zener": "Zener", "D_TVS": "TVS"}


def diode_words(text):
    """The diode kinds a text names, as symbol keys: a Zener, a Schottky or a TVS by its word; with none of the three a
    'DIODE STANDARD' is the plain diode, and a rectifier or switching diode the plain one or a Schottky."""
    t = str(text or "")
    named = {k for k, rx in (("D_Zener", ZENER_WORD), ("D_Schottky", SCHOTTKY_WORD), ("D_TVS", TVS_WORD)) if rx.search(t)}
    if named or not re.search(r"(?i)\bdiodes?\b|\brectif", t):
        return named
    return {"D"} if PLAIN_DIODE_WORD.search(t) else {"D", "D_Schottky"} if RECTIFIER_WORD.search(t) else set()


def _diode_names(kinds):
    return "/".join(DIODE_NAMES[k] for k in sorted(kinds))


def symbol_differs(key, text):
    """(what the symbol `key` shows, what the text names instead) when a text names another member of that symbol's family:
    a Zener drawn for 'DIODE STANDARD 200V', a plain fuse for 'PTC RESET FUSE 30V'. None when it names this one, or none."""
    key = {"D_TVS_Bidirectional": "D_TVS"}.get(key, key)
    if key in DIODE_NAMES:
        said = diode_words(text)
        return (DIODE_NAMES[key], _diode_names(said)) if said and key not in said else None
    if key in ("Fuse", "Polyfuse") and FUSE_WORDS.search(str(text or "")):
        ptc = bool(PTC.search(str(text)))
        return {("Fuse", True): ("plain fuse", "resettable fuse"), ("Polyfuse", False): ("resettable fuse", "plain fuse")}.get((key, ptc))
    return None


def symbol_kind(kind, mpn, fp_name, description="", search=""):
    """-> (symbol key, why) for a standard symbol, or (None, why). search: the part search's description of the part; a
    diode kind only it names ('DIODE SCHOTTKY' for a BOM line with no description) counts like the line's own."""
    if kind in ("R", "C", "CP", "L", "LED"):
        return kind, "generic symbol"
    two_pin = fp_name and (fp_name.startswith(("D_", "LED_")) or (spec_pins(fp_name) == 2))
    if kind == "D":
        if not two_pin:
            return None, "diode in a package with more than 2 pins: pinout not standard"
        bom, listed = diode_words(description), diode_words(search)
        if bom and listed and not bom & listed:
            return None, (f"diode: the BOM says {_diode_names(bom)}, the part search {_diode_names(listed)} "
                          f"({str(search)[:60]!r}): which symbol is right is not known")
        description = f"{description or ''} {search or ''}".strip()
        other = MULTI_WORD.search(search or "") or not tvs_bidirectional(mpn, description) and UNDRAWN_DIODE.search(description)
        if other:
            return None, f"the description says {other.group(0).strip()!r}: not one plain diode, and the standard table has no symbol for it"
        d = description + " " + str(mpn or "")
        if re.match(r"^D_\d{4}", fp_name) and not re.search(r"diode|rectifier|zener|schottky|\bTVS\b|\bESD\b", d, re.I):
            return None, "chip-size D part: LED or diode is not stated (footprint is the same)"
        # the direction is asked first (review 2026-11-23, a4 M3): a part of an A / CA numbered TVS series (the same
        # list as tvs_bidirectional: P6SMB6.8CA, 1.5SMC33CA) or one the text calls bidirectional has no cathode, so it
        # never gets a symbol that draws one, whatever else its words say ('TVS zener bidirectional', 'Diode')
        series = TVS_SERIES.match(str(mpn or "").strip())
        if tvs_bidirectional(mpn, description):           # both ways: no cathode, pins A1 / A2 as KiCad's D_TVS
            return "D_TVS_Bidirectional", "2-pin bidirectional TVS diode, pins A1 / A2"
        if re.search(r"(?i)\bbi-?directional|\bbidir", d):  # said both ways, but its number or text also says one way
            return None, "TVS diode: uni- or bidirectional is not certain from the MPN; symbol left to the other sources"
        sub = "D_TVS" if series else "D_Zener" if ZENER_WORD.search(d) or re.search(r"BZX|BZT|MMSZ|\bZD", d, re.I) else "D_TVS" if re.search(r"\bTVS\b|transient|SMAJ|SMBJ|SMCJ|P6KE|ESD", d, re.I) \
            else "D_Schottky" if SCHOTTKY_WORD.search(d) or re.search(r"\bBAT\d|\bSS\d|\bB5\d|\bMBR|\bSK\d|\bSB\d|1N58[1-9]", d, re.I) else "D"
        if sub == "D_TVS" and not tvs_unidirectional(mpn, description):  # KiCad's D_TVS is bidirectional (A1/A2)
            return None, "TVS diode: uni- or bidirectional is not certain from the MPN; symbol left to the other sources"
        return sub, "2-pin diode, pin 1 = cathode"
    m = re.sub(r"[^A-Z0-9]", "", str(mpn or "").upper())
    for rx, pk, (what, pins) in FAMILY:
        if re.match(rx, m):
            if fp_name not in pk:
                return None, f"{mpn}: standard pinout known for {'/'.join(pk)}, not {fp_name}"
            return f"{what}:{pins}", f"{mpn}: {what} family pinout {pins}"
    return None, "no standard pinout for this part"


NOT_ONE_DIODE = re.compile(r"(?i)\b(?:ARR(?:AY|\.)?|DUAL|PAIRS?|COMMON|SERIES|BRIDGE|QUAD|\d\s*(?:ELEMENTS?|INDEPENDENT)|"
                           r"TVS|ESD|TRANSIENT|SUPPRESS\w*|LED|PHOTO\w*|VARACTOR|PIN\s+DIODE)\b")


def single_diode_kind(description, mpn=""):
    """The 2-pin symbol kind ('D', 'D_Schottky', 'D_Zener') for a part search's description of ONE plain diode
    ('DIODE SCHOTTKY 30V 200MA SOT23-3', 'DIODE STANDARD 100V 200MA SOT23', 'DIODE ZENER 5.1V'); an array, a pair
    (common anode / cathode, series), a bridge, a TVS / ESD part (its direction), an LED or photo diode: None."""
    d = str(description or "")
    if not re.search(r"(?i)\bDIODES?\b|\bRECTIFIER\b", d) or NOT_ONE_DIODE.search(d):
        return None
    return "D_Zener" if ZENER_WORD.search(d) else "D_Schottky" if SCHOTTKY_WORD.search(d) else "D"


SINGLE_TRANSISTOR = re.compile(r"(?i)\b(?:MOSFETs?\s+(N|P)-CH(?:ANNEL)?\b|TRANS(?:ISTOR)?\s+(NPN|PNP)\b)")
NOT_SINGLE = re.compile(r"(?i)\b(?:PRE-?BIAS(?:ED)?|DIGITAL|DARL(?:INGTON)?|DUAL|ARRAY|JFET|IGBT|N/P|2\s*[NP])")


def transistor_type(description):
    """'NMOS' / 'PMOS' / 'NPN' / 'PNP' for a part search's description of one plain transistor ('MOSFET N-CH 30V
    500MA SOT23-3', 'TRANS PNP 60V 0.6A'); a pair, a pre-biased or Darlington one, a JFET: None."""
    d = str(description or "")
    m = SINGLE_TRANSISTOR.search(d)
    if not m or NOT_SINGLE.search(d):
        return None
    return f"{m.group(1).upper()}MOS" if m.group(1) else m.group(2).upper()


def spec_pins(name):
    try:
        return spec(name).get("pin_count")
    except KeyError:
        return None


CASE_EXTRA = re.compile(r"(?i)\bPC\s*Pads?\b|\bconvex\b|\bconcave\b|long\s+side|\barray\b|\bnetwork\b|"
                        r"\bterminals?\b|\bmodule\b|\bstack(?:ed)?\b|\bradial\b|\baxial\b|full\s*pack|long\s*body|"
                        r"\bvariant\b|\bformed\b|\bbent\b|non-?standard|\bisolated\b|\bwide\s*body\b|\btab\b")


# JEDEC / Philips axial diode outlines: a case text naming one may also say 'Axial' (DigiKey: 'DO-204AL, DO-41, Axial')
AXIAL_OUTLINE = re.compile(r"(?i)(?<![A-Z0-9])(?:DO-?(?:15|27|34|35|41|201\w{0,2}|204\w{2})|SOD-?(?:27|57|64|68|81))(?![A-Z0-9])")
CASE_SHAPE = re.compile(r"(?i)\s*,\s*(?:concave|convex)\s*$")       # the end caps' shape: '1206 (3216 Metric), Concave'
ONE_ELEMENT = re.compile(r"(?i)\bPTC\b|\bPOLYFUSE\b|\bRESETTABLE\b|\bFUSE\b|\bTHERMISTOR\b|\bVARISTOR\b")
MANY_ELEMENTS = re.compile(r"(?i)\barr(?:ays?|\.)?\b|\bnetworks?\b|\bbussed\b|\bisolated\b|\bquad\b|\bdual\b|\b\d+\s*R\b|"
                           r"\b\d+\s*(?:RES|RESISTORS?|CAPS?|CAPACITORS?|ELEMENTS?|LINES?|CH(?:ANNELS?)?|BITS?)\b|\d\s*x\s*\d|\bR\d+P\b")
PLAIN_CHIP_CASE = re.compile(r"(?i)\d{4,5}\s*\(\d{4,5}\s*Metric\)")
# the size written the other way round beside it ('1206 (3216 Metric), 0612', '0805 (2012 Metric), 0508'): the terminals
# are on the long sides, another land
TURNED_CHIP = re.compile(r"(?<![\d.])(\d\d)(?!\1)(\d\d)(?![\d.]).*(?<![\d.])\2\1(?![\d.])")
CASE_MAX = 200                  # a longer text is no case (DigiKey's longest is under 100), and TURNED_CHIP is slow on one
# what a part search's description says of a part that is more than one element between two end terminals: an array or
# network, a dual, 4 RES, 2LN (a choke's two lines), a feed-through, 4-terminal / Kelvin, two colours in one LED, a bridge
_MANY_COLOUR = r"(?:red|green|grn|blue|blu|yellow|yel|ylw|amber|orange|org|white|wht)"
MORE_THAN_TWO_ENDS = re.compile(
    r"(?i)(?<!beads, chips & )\barr(?:ays?|\.)?\b|\bnetworks?\b|\bbussed\b|(?<!non-)\bisolated\b|\bquad\b|\bdual\b|\bbridge\b|(?<!\d\s)\bkelvin\b|"
    r"\bfeed[\s-]*th(?:ru|rough)\b|\bcommon[\s-]*(?:mode|cathode|anode)\b|\bCMC\b|\brgbw?\b|\b(?:bi|tri|two|multi)-?colou?r\b|"
    r"\blong[\s-]*side\b|\bwide[\s-]*term|\bwide\s+\d{4}\b|\b\d{4}\s+wide\b|\b\d{4}\s*x\s*[2-9]\b|\b[2-9]\s*x\s*\d{4}\b|"
    r"(?<![\w./-])(?:[2-9]|1[0-6])\s*-?\s*(?:res|resistors?|caps?|capacitors?|elements?|lines?|ln|circuits?)\b|"
    r"(?<![\w./-])(?:[3-9]|1[0-6]|three|four|five|six|eight)[\s-]*(?:term(?:inal|ination)?s?|leads?|pins?|(?:pc\s*)?pads?)\b|"
    + _MANY_COLOUR + r"\s*[/&]\s*" + _MANY_COLOUR + r"\b")
TANTALUM_WORD = re.compile(r"(?i)\btant(?:alum)?\b|\bniobium\b|\bpolymer\b")


PKG_WORD = re.compile(r"(?i)(?<![A-Z0-9])(?:SOT|SC|TO|SOD|SOIC|SO|SOP|SSOP|TSSOP|MSOP|QFN|DFN|LQFP|TQFP|DO|DPAK|D2PAK|"
                      r"SMA|SMB|SMC|MELF)(?:-?\d+[A-Z]{0,2})?(?:-\d+)?(?![A-Z0-9])")


def names_only(text, land, group=False):
    """Does the text name a package, and is every package it names the land 'land' (a table name such as 'SOT-23')?
    -> (names one, all are it). group: a distributor's case group ('TO-236-3, SC-59, SOT-23-3', DigiKey's one value for
    the SOT-23 family): it must name the land, and no name it lists may be another land or an ambiguous one of the
    tables; a name the tables do not know (SC-59) is part of the group. An outline with its lead count after it is
    the land only when the outline is the land's ('SOT-32-3' is not SOT-323: _outline_of)."""
    ok = {k for k, v in ALIASES.items() if v == land} | {_norm(land)}
    ok |= {k + "3" for k in ok if land in ("SOT-23",)}                  # 'SOT-23-3' / 'TO-236-3': the 3 leads of SOT-23
    words = []
    for m in PKG_WORD.finditer(str(text or "")):
        w, cut = _norm(m.group(0)), re.sub(r"(?<=\d)([A-Za-z]{0,2})-\d+$", r"\1", m.group(0))
        words.append("#" + w if w in ok and cut != m.group(0) and not _outline_of(land, cut) else w)
    if not group:
        return bool(words), bool(words) and all(w in ok for w in words)
    known = set(ALIASES) | set(DIODE_ALIASES) | set(AMBIGUOUS)
    return bool(words), any(w in ok for w in words) and not any(w in known and w not in ok for w in words)


def case_text(text, desc="", bare=False):
    """A part search's case text ('8-SOIC (0.154\", 3.90mm Width)', '1812 (4532 Metric)') when it names only the case:
    one that adds pads or leads ('0603, 3 PC Pad', '1206, 4 Leads', 'Convex') or a lead count other than its own pin
    count is not the plain land of that name -> '' (not used). 'Concave'/'Convex' alone is the end caps' shape: with the
    same source's description of a one-element part ('PTC RESET FUSE 6V 500MA 1206': a fuse, PTC or thermistor) and
    nothing else in the text ('1206 (3216 Metric), Concave' only) it is that chip's plain land; an array's ('RES ARRAY
    4 RES'), another kind's or no description keeps it unused. bare (triage): 'SMA', 'SMB' or 'SMC' alone is kept, to be
    compared with the land built; who takes a land from the text asks without it."""
    t = " ".join(str(text or "").split())
    if len(t) > CASE_MAX:
        return ""
    if AXIAL_OUTLINE.search(t):                           # 'DO-204AL, DO-41, Axial': the outline is axial by its name;
        t = re.sub(r"(?i),?\s*\baxial\b", "", t).strip(" ,")   # the word says nothing more ('Axial' alone still names none)
    plain = CASE_SHAPE.sub("", t)
    if plain != t and PLAIN_CHIP_CASE.fullmatch(plain) and ONE_ELEMENT.search(str(desc or "")) \
            and not MANY_ELEMENTS.search(str(desc or "")):
        t = plain                                         # a fuse / PTC / thermistor chip: one element, two caps
    if not t or CASE_EXTRA.search(t) or not re.search(r"\d", t) or TURNED_CHIP.search(t):   # '-', 'Nonstandard': names no
        return t if bare and re.fullmatch(r"(?i)SM[ABC]", t) else ""                     # case; '1206, 0612': another land
    leads = re.search(r"(?i)\b(\d{1,3})\s*Leads?\b", t)
    if leads:
        first = re.match(r"\s*(\d{1,3})-", t)
        if not first or first.group(1) != leads.group(1):
            return ""
    return t


def case_refused(text, desc=""):
    """The case text of a listing that says the part is not the plain land its size names ('1206 (3216 Metric), Convex,
    Long Side Terminals', '1206 (3216 Metric), 4 PC Pad', 'Nonstandard'): what case_text refuses for its words, or ''
    for a text that names a case or says nothing ('', '-', 'SMD', a bare 'SMB'). A refusal is an answer: it must never
    arrive as "no case text", or the size in the same listing's description confirms the plain land it refuses (audit
    2026-12-21, P15). A tab package's '(2 Leads + Tab)' says what the tables know."""
    t = " ".join(str(text or "").split())
    if len(t) > CASE_MAX:
        return t[:CASE_MAX]
    if not (CASE_EXTRA.search(t) or TURNED_CHIP.search(t)) or case_text(t, desc) or case_text(CASE_LEADS_TAB.sub("", t), desc):
        return ""
    return t


def two_ends(land):
    """True for the land of a two-terminal part: a chip size, or a standard package of two pads."""
    size = chip_size(land, strict=True)
    return bool(size and not str(size).startswith("conflict") or spec_pins(land) == 2)


def not_two_ends(description, land):
    """True when a part search's description says the part is not the plain two-terminal part the land is for: several
    elements or terminals (MORE_THAN_TWO_ENDS), a tantalum on a ceramic chip's land. False for a land of more pads."""
    d = str(description or "")
    return two_ends(land) and bool(MORE_THAN_TWO_ENDS.search(d) or str(land).startswith("C_") and TANTALUM_WORD.search(d))


# chip series no part of which is the plain two-pad one, whatever size a listing gives (audit 2026-12-21, P15: the shop's
# text for Vishay's WSK1206R0500FEA can be '1206' alone): (how the part number begins, what the part is). A series is
# here only when every part of it is such. Not here, for theirs are two pads: Vishay's WSL / WSLP, ROHM's PMR, Ohmite's LVT,
# Bourns' CSS2H (its four-terminal one is CSS4) and CRA2512-, Susumu's KRL1220 (DigiKey lists it as a plain 0805); of
# Vishay's RCWE only the sizes that are wide. Other makers' numbers begin alike: CAT24C32 (EEPROM), LTR-303 (light sensor),
# TC2185 (regulator): so the patterns go on past the letters.
NOT_TWO_PAD = [(re.compile(rx), what) for rx, what in (
    (r"WSKW?\d{4}|LVK\d\d|CSS4[A-Z]-", "a four-terminal resistor"),
    (r"LTR(?:10|18|50|100)[A-Z]|PRL\d{4}|RCL\d{4}|RCWE(?:0508|0612|1020|1225)|WK73[RS]|ERJ-?(?:A1|B[123]|D[12])[A-Z]", "a resistor with its terminals on the long sides"),
    (r"CA[TY]1[0-9]A?-|CRA\d\d[SEP]\d|EXB-?[0-9A-Z]{3}|[TY]C\d{3}-[A-Z]R|74\d[CX]\d{3}|MNR\d\d|RA[CV]F\d{3}|4D0\d[A-Z]|CNK?\d[EJ]\d|WA0\d[XY]\d|RP1[06][24]P",
     "a resistor array"),
    (r"NFM\d\d|YFF\d\d|CKD\d{3}", "a feed-through capacitor"),
    (r"LL[LAMR]\d{3}[A-Z]\d|C(?:0510|0816|1220|1632)X\d[RST]", "a capacitor with its terminals on the long sides"),
    (r"CKC[ALM]\d\d|CA0(?:508|612)[A-Z]", "a capacitor array"),
    (r"BLA\d\w[A-Z]|MZA\d{4}", "a bead array"),
    (r"ACM\d{4}|DL[WPM]\d\w[A-Z]|PLT\d\d|TCM\d{4}[A-Z]?-|SRF\d{4}[A-Z]?-\d|SDCW\d{4}", "a common-mode filter"))]


def not_two_pad(mpn, land):
    """'a four-terminal resistor' when the part number's series is never the plain two-pad part the land is for
    (NOT_TWO_PAD); '' for any other number, for a land of more pads, and for a long-side part on a long-side land."""
    n = re.sub(r"\s+", "", str(mpn or "")).upper()
    what = next((w for rx, w in NOT_TWO_PAD if rx.match(n)), "") if two_ends(land) else ""
    return "" if "long sides" in what and re.search(r"_(?:0306|0508|0612|0815|1020|1218|1225)(?:_|$)", str(land)) else what


# ---- the plain DIP, by a part search's case. A DIP's land is its pin count and row spacing (2.54 mm pitch, KiCad's
# 0.8 mm hole in a 1.6 mm pad, pins numbered down one row and back up the other), so DigiKey's '16-DIP (0.300", 7.62mm)'
# names KiCad's DIP-16_W7.62mm. Only the plain moulded DIP: a shrink DIP (SDIP, 1.778 mm pitch), a ceramic or bridge
# body (CDIP, EDIP), a module, formed leads or a lead count ('14-DIP ..., 8 Leads') is another text and never matches.
DIP_CASE = re.compile(r'\s*(\d{1,2})-P?DIP\s*\(0?\.(300|400|600)",\s*(7\.62|10\.16|15\.24)mm\)\s*', re.I)
DIP_ROW = {"300": "7.62", "400": "10.16", "600": "15.24"}
# the device package beside it, when one is given: the same count as a plain, skinny or moulded DIP ('16-PDIP',
# '28-SPDIP', '8-MDIP', 'PDIP-8'). Anything else (SDIP, PSDIP, CERDIP, a module, an SMD form) is not the plain DIP
DIP_DEVICE = re.compile(r"\s*(?:(\d{1,2})-(?:P|SP|M)?DIP|(?:P|SP|M)?DIP-?(\d{1,2}))\s*", re.I)
# a description that names a part whose body is not the moulded DIP between its rows (a display's face, a bridge, a
# switch, an oscillator can ...), unless it also says the part is an IC, a driver of such a thing, or an optocoupler
# ('IC DRVR 7 SEGMENT 8 DIGIT 24DIP', '8-Digit LED Display Driver'); a relay only when it is a solid-state one
DIP_NOT_PLAIN = re.compile(r"(?i)display|dsply|\d\s*-?\s*seg\b|segment|\bdigits?\b|bar\s*-?\s*graph|light\s*bar|dot\s*matrix|"
                           r"alpha-?numeric|bridge|rectif|\bswitch|\bSW\b|oscillat|\bOSC\b|\bXTAL\b|\bXO\b|crystal|resonat|"
                           r"transformer|\bXFMR\b|\bXFRMR\b|sensor|buzzer")
DIP_IC = re.compile(r"(?i)\bICs?\b|\bdriver|\bdrvr\b|\bdecoder|\bcontroller|\bctrlr?\b|\binterface|\btransceiver|\bMCU\b|"
                    r"microcontroller|\bopto")
# ...and what is never the plain DIP: the shrink DIP's 1.778 mm pitch, a module, a socket
DIP_NEVER = re.compile(r"(?i)shrink|\bS-?DIP\b|\bPS-?DIP\b|1\.778|0\.07\s*\"|\bmodule|\bsocket")
DIP_RELAY_OK = re.compile(r"(?i)\bSSR\b|solid[\s-]*state|photo\s*-?\s*(?:mos|relay|voltaic)|\bopto|mosfet")


def dip_case(case):
    """KiCad's plain DIP land a part search's case names: '28-DIP (0.300", 7.62mm)' -> 'DIP-28_W7.62mm' (also PDIP,
    and the 400 / 600 mil rows), whether or not the checked table holds that row; any other wording -> None."""
    m = DIP_CASE.fullmatch(str(case or ""))
    if not m or DIP_ROW[m.group(2)] != m.group(3):
        return None
    return f"DIP-{int(m.group(1))}_W{m.group(3)}mm"


def dip_plain(case, device="", kind=None, desc=""):
    """May the DIP land a case names (dip_case) be BUILT for this part with no drawing read? -> (True, '') or (False,
    why). The part's kind is an IC, a transistor array or unknown (never a diode or LED: a bridge or a display is not
    the moulded DIP body; never a resistor, capacitor or inductor: those kinds get the generic two-pin symbol); its
    device package, when the search gives one, is a plain DIP of the same count; and its description names no other
    body or pitch."""
    name = dip_case(case)
    if not name:
        return False, "the case is not a plain DIP with its row spacing"
    if name not in packages():
        return False, f"{name} is not in the checked standard table"
    if kind not in (None, "", "U", "Q"):
        return False, f"a DIP case on a part of kind {kind}: not built from the case alone"
    dev = str(device or "").strip()
    if dev:
        d = DIP_DEVICE.fullmatch(dev)
        if not d or int(d.group(1) or d.group(2)) != spec_pins(name):
            return False, f"the device package {dev!r} is not a plain DIP of that pin count"
    desc = str(desc or "")
    word = DIP_NEVER.search(desc) or (None if DIP_IC.search(desc) else DIP_NOT_PLAIN.search(desc))
    if word:
        return False, f"{word.group(0).strip()!r} in the description: the body or pitch may not be the plain DIP's"
    if re.search(r"(?i)\brelays?\b", desc) and not DIP_RELAY_OK.search(desc):
        return False, "a relay that is not a solid-state one: its body may not be the plain DIP's"
    return True, ""


# ---- the 400 mil TSOP type II, by a part search's case and device package together. DigiKey's case '44-TSOP (0.400",
# 10.16mm Width)' gives the count and the body width; that it is the type II outline (leads on the two long sides,
# 0.8 mm pitch at 44 leads: JEDEC's memory TSOP) is said by the device package, '44-TSOP II'. Both, with one count.
TSOP2_CASE = re.compile(r'\s*(\d{2})-TSOP\s*\(0?\.400",\s*10\.16mm Width\)\s*', re.I)
TSOP2_DEVICE = re.compile(r"\s*(?:(\d{2})-TSOP[- ]?(?:II|2)|TSOP[- ]?(?:II|2)-(\d{2}))\s*", re.I)


def tsop2_land(case, device):
    """The checked table's 400 mil TSOP-II land for a part search's case and device package ('44-TSOP (0.400",
    10.16mm Width)' + '44-TSOP II' -> TSOP-II-44_10.16x18.41mm_P0.8mm), or None: the case alone (no type), another
    count on either side, a lead count beside it ('..., 40 Leads'), or a count the table has no land for."""
    c, d = TSOP2_CASE.fullmatch(str(case or "")), TSOP2_DEVICE.fullmatch(str(device or ""))
    if not c or not d or int(c.group(1)) != int(d.group(1) or d.group(2)):
        return None
    hits = [n for n in packages() if re.fullmatch(rf"TSOP-II-{int(c.group(1))}_10\.16x[\d.]+mm_P[\d.]+mm", n)]
    return hits[0] if len(hits) == 1 else None


HEADER_NOT_PLAIN = re.compile(r"(?i)RCPT|RECEPT|SOCKET|FEMALE|SHROUD|\bBOX|R/A|RIGHT\s*ANGLE|\bSMD\b|\bSMT\b|SURFACE|"
                              r"LOCK|\bKEY|POLARI|\bDUAL\b|DOUBLE|\b[2-9]\s*ROWS?\b|WIRE|IDC|BREAKAWAY|FRICTION|PRESS|"
                              r"SHUNT|JUMPER|SOLDER\s*CUP|\bPOSTS?\b|\bPIN\s*STRIP\b|SWISS|MACHINED")


def header_land(text):
    """KiCad's plain pin header land for a part-search description of a straight one ('CONN HEADER VERT 2POS 2.54MM'
    -> 'PinHeader_1x02_P2.54mm_Vertical'), or None. Two positions have one land whatever the rows; more need the text
    to say one row. Sockets, shrouded / boxed / latching, right-angle and SMD headers are other lands."""
    t = str(text or "")
    pos = re.search(r"(?i)\b(\d{1,2})\s*POS(?:ITIONS?)?\b", t)
    if not (re.search(r"(?i)\bHEADER\b", t) and re.search(r"(?i)\bVERT(?:ICAL)?\b", t) and pos
            and re.search(r"(?i)\b2\.54\s*MM\b|(?<![\d.])0?\.100?\s*(?:\"|IN)", t)) or HEADER_NOT_PLAIN.search(t):
        return None
    n = int(pos.group(1))
    if not 1 <= n <= 40 or (n > 2 and not re.search(r"(?i)\b(?:1|SINGLE)\s*ROW\b", t)):
        return None
    return f"PinHeader_1x{n:02d}_P2.54mm_Vertical"


CONN_KEY = re.compile(r"^Conn_01x(\d\d)(_MountingPin)?$")


def _conn_row(n, mp=False):
    """KiCad's Connector_Generic:Conn_01xNN: one row of n pins on the left, pin 1 at the top, numbered 1..n; mp: and
    its mounting pads as one pin MP at the bottom (Conn_01xNN_MountingPin, for KiCad's '..._1x04-1MP_...' lands)."""
    top = round((n // 2) * 2.54, 3)                       # pin 1's y: every pin on the 2.54 mm grid
    bottom = round(top - (n - 1) * 2.54 - 1.27, 3)
    pins = [(str(i + 1), "~", "passive", -5.08, round(top - i * 2.54, 3), 0, 3.81) for i in range(n)]
    g = [_rect(-1.27, top + 1.27, 1.27, bottom, "background")]
    if mp:
        pins.append(("MP", "MountPin", "passive", 0, round(bottom - 2.54, 3), 90, 2.54))
        return (f"Conn_01x{n:02d}_MountingPin", "J", f"Generic connector, single row, 01x{n:02d}, mounting pin", g, pins)
    return (f"Conn_01x{n:02d}", "J", f"Generic connector, single row, 01x{n:02d}", g, pins)


# USB Micro-B receptacle: the USB specification numbers its contacts (1 VBUS, 2 D-, 3 D+, 4 ID, 5 GND) and KiCad's
# USB_Micro-B lands number their pads the same, with the shell's pads SH. Power on top, ground and shield at the bottom
SYMBOLS_USB = {"USB_Micro-B_Receptacle": ("USB_Micro-B_Receptacle", "J", "USB Micro Type B connector",
                               [_rect(-5.08, 5.08, 5.08, -5.08, "background")],
                               [("1", "VBUS", "passive", 0, 7.62, 270, 2.54), ("2", "D-", "passive", 7.62, 0, 180, 2.54),
                                ("3", "D+", "passive", 7.62, 2.54, 180, 2.54), ("4", "ID", "passive", 7.62, -2.54, 180, 2.54),
                                ("5", "GND", "passive", 0, -7.62, 90, 2.54), ("SH", "Shield", "passive", -2.54, -7.62, 90, 2.54)])}

_usb = SYMBOLS_USB["USB_Micro-B_Receptacle"]
SYMBOLS_USB["USB_Micro-B_Receptacle_Shell6"] = (_usb[0] + "_Shell6", *_usb[1:4],   # (its pads 6: _micro_b_shell_six)
                                                _usb[4][:5] + [("6", "Shield", "passive", -2.54, -7.62, 90, 2.54)])
SYMBOLS_USB["USB_Micro-B_Receptacle_Shell6_SH"] = (_usb[0] + "_Shell6_SH", *_usb[1:4], _usb[4] + [
    ("6", "Shield", "passive", 2.54, -7.62, 90, 2.54)])


def symbol_text(key, mpn=""):
    """KiCad .kicad_sym text for a symbol key from symbol_kind; returns (text, symbol name)."""
    if CONN_KEY.match(key):
        name, ref, desc, g, pins = _conn_row(int(CONN_KEY.match(key).group(1)), bool(CONN_KEY.match(key).group(2)))
    elif key in SYMBOLS_USB:
        name, ref, desc, g, pins = SYMBOLS_USB[key]
    elif key.startswith("DIODE3:"):
        _, kind, order = key.split(":")
        name, ref, desc, g, pins = _diode3(kind, order)
    elif ":" in key:
        what, order = key.split(":")
        if what == "REG":
            fixed = order != "1117" or bool(re.search(r"-?(\d\.\d|\d{2}|\d-\d)(?![\d.])", re.sub(r"^.*?1117", "", str(mpn).upper())))
            gnd = "GND" if fixed else "ADJ"
            names = {"1117": [gnd, "VO", "VI"], "78": ["VI", "GND", "VO"], "79": ["GND", "VI", "VO"], "317": ["ADJ", "VO", "VI"],
                     "78L": ["VO", "GND", "VI"]}[order]
            name, ref, desc, g, pins = _regulator(names, ())
        elif len(order) > 3:
            name, ref, desc, g, pins = _eight(what, order)
        else:
            kind = what if "|" not in what else ("PNP" if PNP_RE.match(re.sub(r"[^A-Z0-9]", "", str(mpn).upper())) else "NPN")
            name, ref, desc, g, pins = _three(kind, list(order))
    else:
        name, ref, desc, g, pins = SYMBOLS[key]
    body = " ".join(g)
    pin_txt = " ".join(_pin(*p) for p in pins)
    # pin names hidden on 2-pin parts and on transistors (KiCad's Q_*: G / S / D written over the gate and channel lines)
    quiet = all(p[1] in ("~", "1", "2", "K", "A", "A1", "A2", "NC") for p in pins) or ref == "Q"
    hide_names = "(pin_names (offset 0) hide)" if quiet else "(pin_names (offset 0.254))"
    if key in SYMBOLS:                         # 2-pin passives and diodes: no "1"/"2" or K/A text on the body (as KiCad's Device:R)
        hide_names += " (pin_numbers hide)"
    flat = all(p[5] in (0, 180) for p in pins)  # horizontal 2-pin parts (diodes): labels above and below, not on the body
    at_ref, at_val = ("0 2.794", "0 -4.064") if flat else ("2.54 0", "-2.54 0")
    if key in SYMBOLS_USB:                     # labels above VBUS and below GND, off the body and its pin names
        at_ref, at_val = "-2.54 10.16", "2.54 -10.16"
    if CONN_KEY.match(key):                    # a connector's labels above and below its row of pins
        ys = [p[4] for p in pins]
        at_ref, at_val = f"0 {max(ys) + 2.54:g}", f"0 {min(ys) - 2.54:g}"
    text = (f'(kicad_symbol_lib (version 20220914) (generator "ecadlib_stdparts")\n'
            f'  (symbol "{name}" {hide_names} (in_bom {"no" if key in PINLESS else "yes"}) (on_board yes)\n'
            f'    (property "Reference" "{ref}" (at {at_ref} 0) (effects (font (size 1.27 1.27))))\n'
            f'    (property "Value" "{name}" (at {at_val} 0) (effects (font (size 1.27 1.27))))\n'
            f'    (property "Footprint" "" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Datasheet" "~" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (property "Description" "{desc}" (at 0 0 0) (effects (font (size 1.27 1.27)) hide))\n'
            f'    (symbol "{name}_0_1" {body})\n'
            f'    (symbol "{name}_1_1" {pin_txt})))\n')
    return text, name


# ---------------------------------------------------------------- one part
# the diode kinds as distributors and BOMs print them, cut short too: DigiKey's 'DIODE SCHOTTK 40V 2A POWERDI 123' and
# 'DIODE ARR SCHOTT 30V 200MA SOT23', a BOM's 'DIODE-SHOTKEY'
_SCHOTTKY, _ZENER = r"s(?:c?hott?k|chott)", r"zener|(?<![a-z])zen(?![a-z])"
SCHOTTKY_WORD, ZENER_WORD = re.compile(_SCHOTTKY, re.I), re.compile(_ZENER, re.I)
TVS_WORD = re.compile(r"(?i)\bTVS\b|transient|\bESD\b")
# another diode named, or the LED word naming what the part is for ('for LED', 'LED driver', 'LED backlight boost')
_OTHER_DIODE = re.compile(rf"{_SCHOTTKY}|{_ZENER}|\bTVS\b|transient|rectifier|\bESD\b|varactor|varicap|switching diode|"
                          r"signal diode|photo ?diode|suppressor|protector|\bshunt\b|\bdiode\b", re.I)
# a diode / device type named before the LED's clause ('Zener diode for LED protection, white LED string'): it is
# the part unless the LED is its own clause's head noun (R-FX9-4)
_NAMED_OTHER = re.compile(rf"{_SCHOTTKY}|{_ZENER}|\bTVS\b|transient|rectifier|\bESD\b|varactor|varicap|photo ?diode|"
                          r"suppressor|protector|\bshunt\b", re.I)
_LED_HEAD = {"smd", "smt", "tht", "chip", "indicator", "lamp", "emitter", "emitting", "diode", "light", "package", "pcb",
             "through", "surface", "side", "top", "right", "reverse"}
# a word that only an LED has next to it: its colour, wavelength, size or package
_LED_LOOK = re.compile(r"\b(?:red|green|blue|white|yellow|amber|orange|pink|purple|violet|cyan|RGBW?|warm|cool|"
                       r"neutral|IR|infrared|UV|ultraviolet|bi-?colou?r|dual[ -]colou?r|super ?flux)\b|"
                       r"\d{3,4}\s?nm\b|(?<![\d.])\d(?:\.\d)?\s?mm\b|\b(?:3528|5050|2835|3014|5630|5730|PLCC-?\d?)\b", re.I)
_LED_FOR = re.compile(r"\b(?:for|in|of|to|with|drives?|driving|protects?|protecting)\b[^,;()]*$", re.I)
_LED_USE = re.compile(r"^[\s-]*(?:driver|backlight\w*|string|strip|lighting|boost|dimm\w*|protect\w*|surge|bias|supply|"
                      r"shunt|bypass)\b",
                      re.I)


def says_led(description):
    """The description says the part is an LED. Each LED word is read in its clause (up to a comma, semicolon or
    bracket): after 'for / in / with / drives ...' it names what the part is for ('Zener for LED string', 'TVS for
    5050 LED strip'): not this part. A colour, wavelength, size or LED package in the clause ('Zener-protected white
    LED', 'LED backlight white 3528') makes it the part. 'LED driver / backlight / lighting ...' with another diode
    named ('Schottky ..., LED backlight boost', 'LED driver diode') is that diode's use; else the LED is the head
    noun ('ESD protected LED', 'LED protect', 'Status LED')."""
    d = str(description or "")
    for m in re.finditer(r"\bLEDs?\b", d, re.I):
        a = max(d.rfind(c, 0, m.start()) for c in ",;()") + 1
        ends = [k for k in (d.find(c, m.end()) for c in ",;()") if k >= 0]
        pre, post = d[a:m.start()], d[m.end():min(ends) if ends else len(d)]
        if _LED_FOR.search(pre):
            continue
        nxt = re.match(r"[\s-]*([A-Za-z]+)", post)
        head = not nxt or nxt.group(1).lower() in _LED_HEAD or bool(_LED_LOOK.fullmatch(nxt.group(1)))
        if not head and _NAMED_OTHER.search(d[:a]):      # 'Zener ..., white LED string': the Zener's use
            continue
        if _LED_LOOK.search(pre + " " + post):
            return True
        if _LED_USE.search(post) and _OTHER_DIODE.search(d):
            continue
        return True
    return False


def part_kind(category, footprint="", description="", designator=""):
    """R C CP L LED D F Q U or None from the plan folder's last segment, the footprint and the description."""
    cat = str(category or "").split("/")[-1]
    fp, d = str(footprint or ""), str(description or "")
    if cat == "Resistors":
        return "R"
    if cat == "Capacitors":
        return "CP" if fp.startswith("CP_") or says_polarized(d) else "C"
    if cat == "Inductors":
        return "L"
    if cat == "Diodes":
        return "LED" if fp.startswith("LED_") or says_led(d) else "D"
    if re.search(r"\bfuse\b|polyfuse|PTC", d, re.I) and re.match(r"^F\d", str(designator or "")):
        return "F"
    return {"Transistors": "Q", "ICs": "U"}.get(cat)


# polarized capacitors (tantalum, polymer, aluminium) by MPN: their case is not a chip-capacitor land and pin 1 is +
POLAR_CAP = re.compile(r"^(T49[1-9]|T5[2-9]\d|TAJ|TPS[A-Z]|TPM|TRJ|TCJ|TCM|TCN|TCQ|TLJ|TPC|NOJ|NOS|F9[1-8]|293D|593D|298D|"
                       r"T8[36]|TR3|TP3|EEE|EEV|EEH|EEF|EEU|ECA|\d+TP[A-Z]|\d+SVP|\d+SEP|UWT|UWX|UUD|UUX|UCD|PCJ|PCF|PLV|"
                       r"TMCM|T58|CA45)")                 # (round 3, A8: Vishay TMCM / T58, the CA45 tantalums)


def _kicad_own(t):
    """The KiCad footprint a text names as such, or None: an exact KiCad name, except a bare package name that is
    also the package's common name ('SOT-223', 'TO-92': the package, the part decides the land); with a library
    prefix ('Package_TO_SOT_THT:TO-92') it is KiCad's own footprint."""
    n = _strip_lib(t).strip()
    if n not in kicad_names():
        return None
    if n == str(t).strip() and (_norm(n) in ALIASES or _norm(n) in DIODE_ALIASES or _norm(n) in AMBIGUOUS):
        return None
    return n


def _names_other_land(texts, name):
    """A text names a KiCad footprint other than the table land `name` (the family fallback must not override it)."""
    return any(_kicad_own(t) not in (None, name) for t in texts if str(t or "").strip())


# tantalum EIA case (metric size - height) -> the table's land: KiCad's KEMET case lands, which KEMET and AVX share for
# these four cases (same body); other cases (low-profile, AVX-only) are not in the table
TANT_LAND = {"3216-18": "CP_EIA-3216-18_Kemet-A", "3528-21": "CP_EIA-3528-21_Kemet-B",
             "6032-28": "CP_EIA-6032-28_Kemet-C", "7343-31": "CP_EIA-7343-31_Kemet-D"}
# KiCad's tantalum lands of one EIA size are the same copper at every height (Capacitor_Tantalum_SMD, checked
# 2026-11-23: CP_EIA-3216-10/-12/-18, 3528-12/-15/-21, 6032-15/-20/-28, 7343-15/-20/-30/-31/-40/-43 share their size's
# pads); the generator sizes the land from the body's length and width, not its height. A height the table has no name
# for (KEMET T520B 3528-19, T495X 7343-43) takes its size's table land, only when it is one of EIA_HEIGHTS written as a
# case code ('3528-19', never '3528 16V') of a part something says is a tantalum; the 3D body keeps the part's own height
# (librarian.src_standard reads it from the reason).
TANT_SIZE_LAND = {c.split("-")[0]: n for c, n in TANT_LAND.items()}
EIA_CASE = re.compile(r"(?<![\d.])(3216|3528|6032|7343|2012|1608|7260|7132)[-_ ](\d{2})(?![\d.])")
CASE_LETTER = re.compile(r"(?i)(?<![A-Za-z0-9])case[-_ ]?([A-E])(?![A-Za-z0-9])")


# not a solid tantalum: an aluminium can (Panasonic / Nichicon / Chemi-Con also letter their cans 'case B/C/D', a
# round body), a polymer or niobium part. Description words and the aluminium MPN series of POLAR_CAP.
NOT_TANTALUM = re.compile(r"(?i)electrolytic|alumin|\bALUM\b|\bAl[- ]?(?:e|elec|cap)\b|polymer|niobium")
ALUMINIUM_CAP = re.compile(r"^(EEE|EEV|EEH|EEF|EEU|ECA|UWT|UWX|UUD|UUX|UCD|PCJ|PCF|PLV|\d+SVP|\d+SEP)")
TANTALUM_CAP = re.compile(r"^(T49[1-9]|T5[2-9]\d|TAJ|TPS[A-Z]|TPM|TRJ|TCJ|TLJ|F9[1-8]|293D|593D|298D|T8[36]|TR3|TP3)")


# the EIA heights (0.1 mm) of each tantalum case size (KEMET / AVX / Vishay case tables): a part search gives the size
# ('1411 (3528 Metric)') and the body's maximum seated height ('0.083" (2.11mm)'), not the case code
EIA_HEIGHTS = {"3216": (10, 12, 16, 18), "3528": (12, 15, 19, 21), "6032": (15, 20, 28), "7343": (12, 15, 19, 20, 28, 31, 40, 43)}


def tantalum_eia(case, height):
    """A part search's case text and maximum height -> the tantalum's EIA case ('3528-21'), or None. The maximum is
    the code's height or up to 0.15 mm over it (293D B: 2.11 mm max, EIA 3528-21); exactly one of the size's heights
    must fit, or none is named. T520B (2.00 mm max) is 3528-19, a height the table has no name for (tantalum_land: its
size's land)."""
    size = re.findall(r"(?<!\d)(\d{4}) Metric\b", str(case or ""))
    mm = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", str(height or ""))
    if len(set(size)) != 1 or size[0] not in EIA_HEIGHTS or not mm:
        return None
    h = float(mm.group(1))
    fit = [x for x in EIA_HEIGHTS[size[0]] if -0.005 <= h - x / 10 <= 0.15]
    return f"{size[0]}-{fit[0]}" if len(fit) == 1 else None


def tantalum_search_text(case, height, mpn=""):
    """The part search's case text as the tantalum land reads it: its EIA case from size and height ('3528-21 (1411
    (3528 Metric), height 2.11mm)'); '' when no height names one but the MPN's own case code (AVX TAJB: 3528-21) is
    that size (the code decides); else the text unchanged (it names no case: no land)."""
    from . import mpn_decode as MD
    eia = tantalum_eia(case, height)
    if eia:
        return f"{eia} ({case}, height {height})"
    d = MD.decode(mpn)
    size = re.findall(r"(?<!\d)(\d{4}) Metric\b", str(case or ""))
    if d and d["kind"] == "CP" and d.get("case") and len(set(size)) == 1 and d["case"].split("-")[0] == size[0]:
        return ""
    return case


def tantalum_land(texts, mpn="", description=""):
    """(table land, why) for a tantalum capacitor, or (None, why). Its EIA case comes from the footprint texts ('CP_EIA-
    3528-21_Kemet-B', 'CP_Tantalum_Case-B_EIA-3528-21_Reflow', '3528-21', 'Case B') and the MPN's own code (KEMET
    T491A..., AVX TAJB..., ecadlib.mpn_decode). Every one that names a case must name the same one; a footprint text
    that names another land (C_1206_3216Metric, a hand-solder variant) or no case at all builds nothing."""
    from . import mpn_decode as MD
    from .librarian import passive_value
    m = _norm(mpn)
    if NOT_TANTALUM.search(" ".join([str(description or "")] + [str(t or "") for t in texts])) or ALUMINIUM_CAP.match(m):
        return None, "not a solid tantalum (aluminium, polymer or niobium by its description or part number)"
    d = MD.decode(mpn)
    tantalum = bool(d and d["kind"] == "CP") or bool(TANTALUM_CAP.match(m)) or bool(re.search(
        r"(?i)tantal|\bTANT\b", " ".join([str(description or "")] + [str(t or "") for t in texts])))
    said = []                                             # (case, where)
    for t in texts:
        t = str(t or "").strip()
        if not t or (passive_value(t, "Capacitors") is not None or passive_value(t.lower(), "Capacitors") is not None) \
                and not EIA_CASE.search(t) and not CASE_LETTER.search(t):
            continue                                      # the Value cell ('10uF', '22u') names no land; '1206' does
        if LAND_VARIANT.search(t):
            return None, f"{t!r} is a land variant, not the table's plain tantalum land"
        cases = {f"{m.group(1)}-{m.group(2)}" for m in EIA_CASE.finditer(t)}
        letters = {MD.TANT_CASE.get(m.group(1).upper(), f"case {m.group(1).upper()}") for m in CASE_LETTER.finditer(t)}
        if not cases and not letters:
            return None, f"the footprint text {t!r} names no tantalum case"
        if not cases and not tantalum:                    # 'Case D' alone: aluminium cans use the letters too
            return None, f"{t!r} names a case letter, but nothing says the part is a tantalum (description or part number)"
        said += [(c, t) for c in cases | (letters if not cases else set())]
    if d and d["kind"] == "CP":
        said.append((d["case"], f"{mpn} ({d['series']} code)"))
    found = {c for c, _ in said}
    if not found:
        return None, "no tantalum case named (footprint, case letter or a KEMET T491 / AVX TAJ part number)"
    if len(found) > 1:
        return None, "two tantalum cases named: " + ", ".join(f"{c} ({w})" for c, w in said)
    case = found.pop()
    where = ", ".join(dict.fromkeys(w for _, w in said))
    if case in TANT_LAND:
        return TANT_LAND[case], f"tantalum case EIA {case} ({where})"
    size, high = case.split("-")[0], case.split("-")[-1]
    written = re.compile(rf"(?<![\d.]){size}-{high}(?![\d.])")   # a case code, not '3528 16V' or 'LED_3528_10'
    kicad = any(re.search(r"CP_EIA-\d{4}-\d{2}_|Capacitor_Tantalum_SMD|CP_Tantalum_", w) for _, w in said)
    if size in TANT_SIZE_LAND and (tantalum or kicad) and high.isdigit() and int(high) in EIA_HEIGHTS.get(size, ()) and \
            (any(written.search(w) for _, w in said) or bool(d and d.get("case") == case)):
        return TANT_SIZE_LAND[size], (f"tantalum case EIA {case} ({where}): KiCad's EIA {size} lands are the same "
                                      f"copper at every height, so its size's land; the 3D body keeps its own height")
    return None, f"tantalum case {case} is not in the standard table"


TEXT_MAX = 1000                                           # characters of one text resolve() reads


def _no_mpn(mpn):
    from .bom_triage import placeholder_mpn
    return not str(mpn or "").strip() or placeholder_mpn(mpn)


def resolve(texts, kind=None, mpn="", description="", value="", maker="", search=""):
    """What the standard source builds for one part:
    {"footprint": table name | None, "fp_how": str, "kicad_ref": "Lib:Name", "symbol": key | None, "sym_how": str}.
    A polarized capacitor (kind CP, or a C whose MPN is a tantalum / polymer / electrolytic series) gets nothing: the
    table has no polarized case, and a chip-capacitor land would lose the + mark.
    texts: the footprint texts (BOM footprint, KiCad name, the part search's case). value: the BOM's Value cell: its
    words are read like the description's, but it names a chip size only beside a value (value_names_size). maker: the
    line's maker (mpn_size). search: the part search's description of this part number (its words on what a capacitor
    is made of, on more than two terminals or another land, and on the kind of diode count as the line's own)."""
    texts = [t for t in texts]
    held = lambda why, sym=None: {"footprint": None, "fp_how": why, "kicad_ref": None, "symbol": None, "sym_how": sym or why}
    long = next((str(x) for x in (*texts, description, value) if len(str(x or "")) > TEXT_MAX), None)
    if long:                                              # round 2 of the 2026-11-23 review: a 20 000 character cell
        return held(f"a cell of the BOM line is {len(long)} characters long ({long[:40]!r} ...): too long to be a "    # took
                    "footprint name, a value or a description, so nothing is built from it; shorten the cell")   # 30 s
    said = [str(x) for x in (description, value, "" if kind in ("D", "F") else search) if str(x or "").strip()]   # the
    # line's free words and the listing's (a diode's is read by symbol_kind: 'DIODE ARR SCHOTT' in a SOT-23 has its land)
    weak = [description] + ([value] if value_names_size(value, kind) else [])
    if kind in ("NTC", "PTC", "VAR", "TH"):                # a thermistor / varistor: a resistor's chip land by size
        multi = not_plain_chip(said)                       # (the same checks as a chip resistor: review 2026-11-23)
        if multi:
            return held(f"{multi[0][:60]!r} says {multi[1]!r}: more than two terminals or another land, not a two-pad chip")
        name, how = footprint_for(list(texts), "R", "", weak=weak)     # (not the resistor MPN codes)
        size = sensor_size(mpn)
        if not name and size:
            name, how = footprint_for([size], "R")[0], f"{mpn}: the series' size code says {size}"
        sym = SENSOR_SYMBOL.get(kind) if name else None
        return {"footprint": name, "fp_how": how, "kicad_ref": kicad_ref(name) if name else None, "symbol": sym,
                "sym_how": f"{SYMBOLS[sym][2].lower()}, 2 pins" if sym else
                "thermistor: NTC or PTC is not said" if kind == "TH" else "no chip land"}
    from . import mpn_decode as MD
    code = MD.decode(mpn)
    cp_land = next((str(t) for t in texts if polar_size_prefix(t)), None)     # 'CP_EIA-3528-21_Kemet-B', 'CP1206'
    ceramic = not _no_mpn(mpn) and "C" in ((code or {}).get("kind"), mpn_size(mpn, maker)[0])
    if kind in ("C", "CP") and cp_land and ceramic:
        # round 3 (minor): 'CP_EIA-3216-18_Kemet-A' with GRM31CR61C106KA88L was built as a polarized part on a
        # tantalum land although the number is a ceramic chip's: which of the two is wrong is not known
        return held(f"capacitor {mpn}: the part number reads as a ceramic chip capacitor but the footprint "
                    f"{_strip_lib(cp_land).strip()[:60]!r} is a polarized capacitor's: the line contradicts itself; fix "
                    "the footprint or the part number")
    if kind == "C" and (POLAR_CAP.match(_norm(mpn)) or not ceramic and says_polarized(description, value) or says_polarized(cap_words(search)) or
                        (code and code["kind"] == "CP") or cp_land):
        kind = "CP"                                       # a C on a polarized land ('CP_EIA-3528-21_Kemet-B') is one
    if kind == "CP":
        name, how = tantalum_land(texts + ([value] if str(value or "").strip() else []), mpn, description)
        if name:
            return {"footprint": name, "fp_how": how, "kicad_ref": kicad_ref(name), "symbol": "CP",
                    "sym_how": "polarized capacitor, pin 1 = + as the land marks it"}
        return {"footprint": None, "fp_how": f"polarized capacitor: {how}", "kicad_ref": None, "symbol": None,
                "sym_how": "polarized capacitor: pin 1 = + only with a footprint that marks it"}
    multi = multi_terminal(*said, plain=kind == "R" and (_no_mpn(mpn) or mpn_size(mpn)[0] == "R")) if kind in CHIP_PREFIX else None      # (the listing's 'CMC 370MA 2LN': a choke's 4 pads)
    if multi:                                             # 'RES ARRAY 4 RES 10K 1206': the size is the array's body
        return {"footprint": None, "fp_how": f"the description says {multi!r}: more than two terminals, not a two-pad "
                "chip land", "kicad_ref": None, "symbol": None, "sym_how": f"the description says {multi!r}: not a "
                "two-pin part"}
    if kind == "C" and not _no_mpn(mpn) and not ceramic and not says_unpolarized(description, value, cap_words(search), *texts):
        # round 3 (A8, the safe side while the owner is away): KiCad's own chip land name in the footprint cell
        # ('C_1206_3216Metric') no longer counts as the BOM saying unpolarized: a tantalum of a series no list knows
        # (Vishay TMCM / T58, CA45) on that name was released as a ceramic.
        # review 2026-11-23 (1.12): the test is turned round. A list of polarized series always misses one (Vishay
        # TMCM / T58, AVX TACR, ROHM TCA ...), so a capacitor with a part number gets the unpolarized chip only when
        # something says it is ceramic: an MLCC code reads the whole number, or the line or the part search names a
        # ceramic dielectric. POLAR_CAP above only chooses the polarized side; it no longer permits this one
        return held(f"capacitor {mpn}: nothing says it is ceramic (no MLCC part-number code reads the number, and "
                    "neither the line nor the part search names a ceramic dielectric such as X7R or C0G, or a film), so it may "
                    "be a tantalum or polymer part with a + side: not built as an unpolarized chip; write the "
                    "dielectric in the description, or name its footprint",
                    f"capacitor {mpn}: polarized or not is not known (nothing says ceramic)")
    fk = {"Q": None, "U": None}.get(kind, kind)
    other = next((DESC_LAND.search(x) for x in said if DESC_LAND.search(x)), None) if kind in CHIP_PREFIX else None
    if other:                                             # 'LED 0603 reverse mount': the size is the body, not the land
        name, how = None, f"the description says {other.group(0)!r}: another land than the plain chip of that size"
    else:
        name, how = footprint_for(list(texts), fk, mpn, weak=weak if kind in CHIP_PREFIX else [description], maker=maker)
        if not name and kind in CHIP_PREFIX and (not_plain_chip(texts) or unread_beside_size(texts, kind)):
            return held(how)                              # a word in a footprint text says more than two terminals or
            #                                               is not understood: no generic two-pin symbol either
        if name in TANT_LAND.values():                    # a tantalum land: only a polarized capacitor's (pin 1 = +)
            name, how = None, f"{name} is a polarized capacitor's land, but the part is not one (kind {kind or 'unknown'})"
    if not name:                                          # a known MPN family settles a bare family name (SOT-223, TO-220)
        fam = next((pk for rx, pk, _ in FAMILY if re.match(rx, _norm(mpn))), ())
        said = " ".join(map(str, texts)) + " " + str(description)
        hit = [p for p in fam if re.search(FAMILY_PKG[p], said, re.I)]
        if len(hit) == 1 and not POWER_PKG.search(said) and not NO_GO.search(said) and not LAND_VARIANT.search(said) \
                and not EP_WORD.search(said) and not any(NOT_CHIP.search(str(x or "")) for x in texts) \
                and not (hit[0].startswith("TO-92") and NO_GO_TO92.search(said)) and not _names_other_land(texts, hit[0]):
            name, how = hit[0], f"{mpn}: its family comes in {hit[0]} (named as {re.search(FAMILY_PKG[hit[0]], said, re.I).group(0)})"
    sym, sym_how = symbol_kind(kind, mpn, name, description, search) if (name or kind in ("R", "C", "CP", "L", "LED")) else (None, "no standard package")
    return {"footprint": name, "fp_how": how, "kicad_ref": kicad_ref(name) if name else None, "symbol": sym, "sym_how": sym_how}


# ---------------------------------------------------------------- checks and CLI
def bench(reference, names=None):
    """Compare table entries with KiCad. reference(name, lib) -> numbers dict or None.
    -> (rows, summary) like footprint_bench.run."""
    from . import footprint_bench as B
    rows = []
    for n in names or sorted(packages()):
        ref = reference(n, packages()[n]["lib"])
        if ref is None:
            rows.append({"name": n, "error": "no reference"})
            continue
        r = B.compare(B.numbers(build(n)[0]), ref)
        rows.append({"name": n, **{k: r[k] for k in ("pads", "pads_ok", "all_pads_ok", "courtyard_ok", "courtyard_diff", "worst_pos", "worst_size")}})
    done = [r for r in rows if "error" not in r]
    return rows, {"footprints": len(done), "unavailable": len(rows) - len(done), "all_pads_ok": sum(r["all_pads_ok"] for r in done),
                  "courtyards_ok": sum(r["courtyard_ok"] for r in done),
                  "both_ok": sum(r["all_pads_ok"] and r["courtyard_ok"] for r in done)}


def coverage(boms, rules=None):
    """How many BOM lines the standard source resolves offline (footprint; symbol too). Reads the BOMs like triage."""
    from . import altium_export as AE, bom_triage as T, rules as RU
    out = []
    for b in boms:
        lines, _ = T.read_bom(b, RU.bom_columns(RU.resolve(rules, Path(b).parent)))
        for ln in lines:
            if str(ln.get("dnp") or "").strip() or not any(str(ln.get(k) or "").strip() for k in ("mpn", "value", "footprint")):
                continue
            pre = re.match(r"[A-Z]+", str(ln.get("designator") or "").upper())     # the librarian's category (FB1
            cat = AE.CATEGORY.get(pre.group(0) if pre else "U", "Misc")             # "Ferrite bead 0603": Inductors)
            if cat in ("ICs", "Misc"):
                cat = AE.kind_of((ln.get("description"),), (ln.get("footprint"),)) or cat
            kind = part_kind(cat, ln.get("footprint"), ln.get("description"), ln.get("designator"))
            r = resolve([ln.get("footprint")], kind, ln.get("mpn") or "", ln.get("description") or "",
                        value=ln.get("value") or "", maker=ln.get("manufacturer") or "")
            out.append({"bom": str(b), "designator": str(ln.get("designator") or "")[:40], "mpn": ln.get("mpn") or "",
                        "footprint_text": ln.get("footprint") or "", "kind": kind or "", **r})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ecadlib stdparts", description=" ".join(__doc__.split("\n\n")[0].split()))
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("resolve", help="what the standard source would build for one part")
    r.add_argument("text", nargs="*", help="footprint / package text(s), in priority order")
    r.add_argument("--kind", choices=["R", "C", "CP", "L", "LED", "D", "F", "Q", "U"])
    r.add_argument("--mpn", default="")
    r.add_argument("--description", default="")
    r.add_argument("--kicad-mod", help="write the footprint here")
    l_ = sub.add_parser("list", help="the packages in the table")
    l_.add_argument("pattern", nargs="?", default="")
    b = sub.add_parser("bench", help="every table entry against KiCad's official footprint")
    b.add_argument("--kicad", help="a kicad-footprints checkout (default: fetch from GitLab through the HTTP cache)")
    b.add_argument("--fixture", help="numbers-only reference file (.json or .json.gz)")
    from .firstrun import default_cache    # <workspace>/http_cache when a workspace is set up
    b.add_argument("--cache", default=default_cache())
    b.add_argument("--offline", action="store_true")
    c = sub.add_parser("coverage", help="BOM lines the standard source resolves")
    c.add_argument("bom", nargs="+")
    c.add_argument("--rules")
    for p in (r, l_, b, c):
        p.add_argument("--json", action="store_true", help="print JSON")
    a = ap.parse_args(argv)
    if a.cmd == "resolve":
        res = resolve(a.text, a.kind, a.mpn, a.description)
        if a.kicad_mod and res["footprint"]:
            Path(a.kicad_mod).parent.mkdir(parents=True, exist_ok=True)
            Path(a.kicad_mod).write_text(build(res["footprint"])[0], encoding="utf-8", newline="\n")
        print(json.dumps(res, indent=2) if a.json else
              f"footprint: {res['kicad_ref'] or '-'} ({res['fp_how']})\nsymbol:    {res['symbol'] or '-'} ({res['sym_how']})")
        return 0 if res["footprint"] or res["symbol"] else 1
    if a.cmd == "list":
        names = [n for n in sorted(packages()) if a.pattern.lower() in n.lower()]
        print(json.dumps({n: packages()[n]["lib"] for n in names}, indent=2) if a.json else "\n".join(kicad_ref(n) for n in names))
        return 0
    if a.cmd == "bench":
        from . import footprint_bench as B
        if a.fixture:
            op = gzip.open if a.fixture.endswith(".gz") else open
            with op(a.fixture, "rt", encoding="utf-8") as f:
                fx = json.load(f)
            fx = fx.get("footprints", fx)
            ref = lambda n, lib: fx.get(n)
        elif a.kicad:
            ref = lambda n, lib: (B.numbers((Path(a.kicad) / f"{lib}.pretty" / f"{n}.kicad_mod").read_text(encoding="utf-8"))
                                  if (Path(a.kicad) / f"{lib}.pretty" / f"{n}.kicad_mod").exists() else None)
        else:
            from .httpcache import CachedHTTP
            http = CachedHTTP(a.cache, min_interval=0.3, offline=a.offline, ttl_s=30 * 86400)
            ref = lambda n, lib: B.reference(n, lib, http)
        rows, s = bench(ref)
        if a.json:
            print(json.dumps({"summary": s, "rows": rows}, indent=2))
        else:
            for row in rows:
                if "error" in row or not (row["all_pads_ok"] and row["courtyard_ok"]):
                    print(f"  {row['name']}: " + (row.get("error") or f"pads {row['pads_ok']}/{row['pads']}, courtyard diff {row['courtyard_diff']}"))
            print(f"{s['both_ok']}/{s['footprints']} match KiCad (pads and courtyard); {s['unavailable']} without a reference")
        return 0 if s["both_ok"] == s["footprints"] and s["footprints"] else 1
    try:
        rows = coverage(a.bom, a.rules)
    except ValueError as e:                    # an empty BOM, headers not recognised: as triage says it
        from .firstrun import bom_hint
        print(f"ecadlib stdparts: cannot read BOM: {e}" + (bom_hint(e) or "\n  hint: a BOM is a CSV, TSV or XLSX "
              "with a header row (`ecadlib triage BOM` shows what was recognised)"), file=sys.stderr)
        return 2
    if a.json:
        print(json.dumps(rows, indent=2))
    else:
        for row in rows:
            print(f"  {row['designator']:<16} {row['mpn'][:24]:<24} {row['footprint_text'][:28]:<28} -> {row['kicad_ref'] or '-'}"
                  f"  sym {row['symbol'] or '-'}  ({row['fp_how']})")
        fp = sum(bool(r_["footprint"]) for r_ in rows)
        both = sum(bool(r_["footprint"] and r_["symbol"]) for r_ in rows)
        print(f"{len(rows)} lines: footprint for {fp}, footprint and symbol for {both}")
    return 0


if __name__ == "__main__":
    sys.exit(main())


# ---------------------------------------------------------------- thermistors and varistors
# what the line's words say: 'NTC thermistor 10k 3380K', 'Varistor 18V 0805', 'MOV 275VAC'. A PTC said with fuse
# words ('PTC resettable fuse', 'Polyfuse') is a fuse (part_kind 'F'), not a thermistor
VARISTOR_WORDS = re.compile(r"(?i)\bvaristors?\b|\bMOVs?\b|\bVDRs?\b|\bMLVs?\b|\bZNR\b|surge absorber")
THERMISTOR_WORDS = re.compile(r"(?i)thermistors?\b|\bposistors?\b|\btherm(?=[ -]+[NP]TC\b)")
NTC_WORD, PTC_WORD = re.compile(r"(?i)(?<![A-Za-z])NTC(?![A-Za-z])"), re.compile(r"(?i)(?<![A-Za-z])PTC(?![A-Za-z])")
# (DigiKey cuts 'PTC RESETTABLE' to 'PTC RESTTBLE 2.6A 16V' and 'PTC RESET 6V LO RHO 1206')
FUSE_WORDS = re.compile(r"(?i)\bfuses?\b|poly ?fuse|polyswitch|resettable|\bPPTC\b|\bPTC[ -]+res(?:et|t?tble)\b")
# makers' thermistor / varistor series (the MPN, upper case without punctuation): Murata NCP / NCU (NTC), PRF (PTC);
# TDK NTCG, EPCOS B57 (NTC), B59 (PTC), B72 (SIOV varistors), AVR-M; Vishay NTCS / NTCLE / NTHS / NTCALUG (NTC),
# PTCSL / PTCEL (PTC); Panasonic ERT-J (NTC), ERZ / EZJ (varistors); Littelfuse V..MLA / V..LA / V..ZA; Bourns MOV-,
# CG....MLC
# (Murata's code is series + size + 2 letters + 3 value digits: NCP18XH103, PRF18BB471; onsemi's NCP1117 is a regulator)
SENSOR_MPN = (("NTC", re.compile(r"^(?:NC[PU](?:03|15|18|21|31)[A-Z]{2}\d{3}|NTCG\d|NTCS\d|NTCLE|NTCALUG|NTHS\d|B57\d|ERTJ[Z0-9])")),
              ("PTC", re.compile(r"^(?:PRF(?:03|15|18|21|31)[A-Z]{2}\d{3}|B59\d|PTCSL|PTCEL)")),
              ("VAR", re.compile(r"^(?:B72\d|AVRM\d|ERZ[A-Z0-9]|EZJ[A-Z0-9]|V\d+MLA|V\d+(?:LA|ZA)\d|MOV\d|CG\d{4}MLC)")))
SENSOR_REFS = {"TH": "TH", "RT": "TH", "NTC": "NTC", "PTC": "PTC", "VDR": "VAR", "MOV": "VAR"}


def sensors_said(texts=(), mpn="", designator=""):
    """{'NTC', 'PTC', 'VAR', 'TH' (a thermistor of no said type)}: every kind of thermistor or varistor a line names, by
    its words (value, description, the part search's text), its part number's series (SENSOR_MPN) and its designators
    (TH / RT / NTC / PTC / VDR / MOV; RV is also a potentiometer's, so it says nothing). A bare 'PTC' says nothing
    either: with fuse words it is a resettable fuse (part_kind 'F'), with 'thermistor' a thermistor. The number of a plain resistor, capacitor
    or coil goes before the words: '1% thermistor pull-up' is no thermistor, and 'NTC' beside it is a slip (librarian.called_clash)."""
    if mpn_size(mpn)[0]:
        return set()
    t = " ".join(str(x or "") for x in texts)
    th = bool(THERMISTOR_WORDS.search(t))
    if FUSE_WORDS.search(t) and not th:             # 'PTC resettable fuse' on PTC1 / F1: a fuse, whatever its letters
        return set()
    said = {"VAR"} if VARISTOR_WORDS.search(t) else set()
    if NTC_WORD.search(t):
        said.add("NTC")
    if PTC_WORD.search(t) and th:
        said.add("PTC")
    if th and not said & {"NTC", "PTC"}:
        said.add("TH")
    m = _norm(mpn)
    said |= {k for k, rx in SENSOR_MPN if m and rx.match(m)}
    refs = {re.match(r"[A-Z]+", r).group(0) for r in re.findall(_REF_LETTERS, str(designator or "").upper())}
    if refs and refs <= set(SENSOR_REFS):
        said |= {SENSOR_REFS[r] for r in refs}
    return said


def sensor_kind(texts=(), mpn="", designator=""):
    """'NTC' / 'PTC' (thermistors), 'VAR' (varistor), 'TH' (a thermistor whose type nothing says, or that is called both:
    no symbol is chosen), 'conflict' (one source says thermistor, another varistor: held, built as neither) or None (not
    one), from what sensors_said reads."""
    said = sensors_said(texts, mpn, designator)
    if not said:
        return None
    if "VAR" in said:
        return "VAR" if said == {"VAR"} else "conflict"
    typed = said & {"NTC", "PTC"}
    return typed.pop() if len(typed) == 1 else "TH"


def sensor_size(mpn):
    """The imperial chip size a thermistor's or varistor's part number states, or None. Only the series whose size
    code is printed in the maker's part-number table: Murata NCP / NCU / PRF (03 0201, 15 0402, 18 0603, 21 0805, as
    GRM), TDK NTCG (063 0201, 103 0402, 163 0603: metric 0603 / 1005 / 1608), Panasonic ERT-J (Z 0201, 0 0402,
    1 0603), and the ones that print it (Vishay NTCS0603, Littelfuse V18MLA0805, Bourns CG0603MLC, TDK AVR-M1005)."""
    m = _norm(mpn)
    imp = r"(0201|0402|0603|0805|1206|1210)"
    rules = ((r"^(?:NCP|NCU|PRF)(03|15|18|21|31)", {"03": "0201", "15": "0402", "18": "0603", "21": "0805", "31": "1206"}),
             (r"^NTCG(06|10|16)3", {"06": "0201", "10": "0402", "16": "0603"}),
             (r"^ERTJ([Z01])", {"Z": "0201", "0": "0402", "1": "0603"}),
             (r"^NTCS" + imp, None), (r"^V\d+MLA" + imp, None), (r"^CG" + imp + "MLC", None),
             (r"^AVRM(0603|1005|1608|2012)", {"0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805"}))
    for rx, conv in rules:
        g = re.match(rx, m)
        if g:
            return conv[g.group(1)] if conv else g.group(1)
    return None
