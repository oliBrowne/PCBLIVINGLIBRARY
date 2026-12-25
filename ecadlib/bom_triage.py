"""BOM triage: what's already in the local KiCad library, what LCSC/EasyEDA can supply,
and what needs a footprint generated.

    python -m ecadlib.bom_triage examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints \
        -o out/triage [--offline] [--providers easyeda,jlcpcb_search,digikey,...]
"""
import argparse, csv, difflib, functools, json, re, sys, unicodedata
from html.parser import HTMLParser
from pathlib import Path

import pandas as pd

from . import connectors, providers as P, sheetsafe as SS
from .fsutil import report_file
from .httpcache import CachedHTTP
from .kicad_index import KiCadIndex, norm_mpn, package_of, parse_value, r_in_front, two_readings
from .migrate import FOLDERS

FIELDS = {   # canonical field -> header synonyms (normalised: lowercase, punctuation -> space)
    "mpn": ["mpn", "manufacturer part number", "mfr part number", "mfr part", "mfg part number", "mfr pn",
            "manufacturer part", "part number", "mfr no", "manufacturer pn", "pn", "mfr part no", "part"],
    "manufacturer": ["manufacturer", "mfr", "mfr name", "mfg", "maker", "brand", "vendor", "manufacturer name"],
    "lcsc": ["lcsc", "lcsc part", "lcsc part number", "lcsc part no", "lcsc pn", "jlcpcb part", "jlc part", "lcsc id"],
    "qty": ["qty", "quantity", "count", "qnty", "q ty", "amount", "pcs"],     # ('Q-ty', "Q'ty")
    "designator": ["designator", "designators", "reference", "references", "ref", "refdes", "ref des", "parts"],
    "value": ["value", "val", "comment"],
    "footprint": ["footprint", "package", "case", "package case", "pcb footprint",
                  "size", "case size", "chip size", "size code", "metric size", "imperial size"],   # 'Size (inch)': 0603
    "description": ["description", "desc", "notes"],
    "libref": ["libref", "lib ref", "library ref", "library reference", "symbol"],
    "dnp": ["dnp", "dnf", "dni", "do not populate", "do not place", "do not fit", "do not install", "do not mount",
            "do not stuff", "no stuff", "no pop", "nopop", "not fitted", "not populated", "not placed", "not installed",
            "not mounted"],
    "fitted": ["fitted", "fit", "stuff", "stuffed", "populate", "populated", "install", "installed", "mount",
               "mounted", "place", "placed", "assemble", "assembled"],   # positive polarity: 'Stuff = No' is DNP
    "datasheet": ["datasheet", "data sheet", "datasheet url", "datasheet link"],
}
_FIELD_OF = {x: f for f, syns in FIELDS.items() for x in syns}
DELIMS = (",", ";", "\t", "|")
csv.field_size_limit(max(csv.field_size_limit(), 64 * 1024 * 1024))   # a long notes cell (> 128 KiB) is still a BOM


def _norm(h):
    return re.sub(r"[^a-z0-9]+", " ", str(h).lower()).strip()


def _fold(h):
    """Lowercase, accents off ('Gehäuse' -> 'gehause'), punctuation -> space; letters of any script are kept."""
    t = "".join(c for c in unicodedata.normalize("NFKD", str(h)).casefold() if not unicodedata.combining(c))
    return re.sub(r"[\W_]+", " ", t).strip()


# Column names of BOMs written in other languages -> the English header they mean. Whole headers only (after _fold):
# a word inside a longer header is not translated, so an unknown foreign header still fails with the hint to map it in
# [bom.columns]. Left out on purpose: French 'Référence' (a part number there, a designator in English BOMs), Chinese
# 料号 / German 'Artikelnummer' (house numbers), 'Bauteil' / 名称 (a part's name).
FOREIGN_HEADERS = {_fold(k): v for v, ks in {
    "designator": ["Bezeichner", "Referenz", "Bauteilbezeichner", "Bestückungsbezeichner", "Repère", "Repères",
                   "Désignateur", "Designador", "Designadores", "Riferimento", "Designatore", "位号", "元件位号", "标号",
                   "器件位号", "参考位号", "參考位號", "位號", "元件位號", "器件位號", "標號", "指定符", "指示符",
                   "リファレンス", "部品記号"],
    "qty": ["Anzahl", "Menge", "Stück", "Stückzahl", "Quantité", "Qté", "Cantidad", "Cant", "Quantità", "数量", "數量", "用量"],
    "value": ["Wert", "Valeur", "Valor", "Valore", "值", "参数", "標準値", "定数"],
    "footprint": ["Gehäuse", "Bauform", "Boîtier", "Empreinte", "Encapsulado", "Huella", "Contenitore", "封装",
                  "封装形式", "封裝", "封裝形式", "パッケージ", "フットプリント"],
    "manufacturer": ["Hersteller", "Fabricant", "Fabricante", "Produttore", "制造商", "厂家", "厂商", "生产厂家", "製造商",
                     "廠家", "廠商",
                     "品牌", "メーカー", "メーカ"],
    "manufacturer part number": ["Herstellernummer", "Herstellerteilenummer", "Hersteller-Teilenummer",
                                 "Hersteller Teilenummer", "Hersteller Artikelnummer", "Herstellerbezeichnung",
                                 "Référence fabricant", "Réf fabricant", "Numéro de pièce fabricant",
                                 "Número de parte del fabricante", "Número de parte", "Referencia del fabricante",
                                 "Codice produttore", "型号", "规格型号", "制造商型号", "厂家型号", "制造商料号",
                                 "器件型号", "型號", "規格型號", "製造商型號",
                                 "型番", "メーカー型番", "メーカ型番"],
    "description": ["Beschreibung", "Descripción", "Descrizione", "描述", "规格", "说明", "説明", "說明", "規格", "仕様"],
    "notes": ["Bemerkung", "Bemerkungen", "Remarque", "Remarques", "Observaciones", "备注", "備註", "備考", "Примечание", "Примечания"],
    # (read into no field: what the checks look at, and how the part is bought)
    "type": ["类型", "類型", "种类", "種類", "类别", "類別", "分类", "Тип"], "size": ["尺寸", "サイズ", "Корпус", "Размер"],
    "price": ["价格", "单价", "單價", "小计", "总价", "単価", "価格", "Цена"], "stock": ["库存", "庫存", "库存数量", "在庫", "Остаток"],
    "lead time": ["交期", "货期", "納期", "Срок поставки"], "supplier": ["供应商", "供應商", "仕入先", "Поставщик"],
    "dnp": ["Nicht bestückt", "Non monté", "No montar", "Non montato", "不贴", "不焊"],
}.items() for k in ks}


def _hnorm(h):
    """A header normalised for matching: '#' and 'P/N' mean part number ('Mfr. #' is the MPN, not the maker); a header
    in another language is read as the English one it means (FOREIGN_HEADERS)."""
    h = FOREIGN_HEADERS.get(_fold(h), h)
    return _norm(re.sub(r"(?i)\bp\s*/\s*n\b", " pn ", str(h)).replace("#", " no "))


HIDDEN_HEADER = "<hidden>"     # a column the workbook hides, in a CSV copy of it (dedupe --bom): map_headers skips a header
                               # with '<' and the other header rules match whole headers, so it is never read as live


METRIC_HEADER = re.compile(r"\b(mm|metric|millimet(er|re)s?)\b")   # on a normalised header: 'Case Code (mm)'
IMPERIAL_HEADER = re.compile(r"\b(imperial|imp|inch|inches|in|eia|mil|mils|us|ansi)\b")   # 'Case (Metric / Imp.)'


def metric_header(nh):
    """A normalised header that says its case codes are metric ('Case Code (mm)'), not one naming both systems ('Case
    (Imperial/Metric)', 'Case (Metric / Imp.)', 'Size inch / mm'), whose bare 0603 is as likely the inch code."""
    return bool(METRIC_HEADER.search(nh)) and not IMPERIAL_HEADER.search(_in_mm(nh))


def mixed_header(nh):
    """A normalised header naming both systems ('Case (Metric / Imp.)', 'Package (Imp/Metric)', 'Footprint (Inch/MM)'):
    a bare size code under it may be either."""
    return bool(METRIC_HEADER.search(nh)) and bool(IMPERIAL_HEADER.search(_in_mm(nh)))


def _in_mm(nh):
    """'size in mm': that 'in' is a preposition, not inches."""
    return re.sub(r"\bin (?=mm\b|metric\b|millimet)", "", nh)


def _size_code(cell):
    m = re.fullmatch(r"\s*(\d{4,5})\s*", str(cell))
    return m.group(1) if m else ""


_UNIT_WORDS = re.compile(r"\b(?:metric|imperial|imp|inch(?:es)?|in|mm|mil|eia|us)\b\.?", re.I)


def _pair_size(cell, header):
    """A cell holding two chip size codes and nothing else ('0603/0201', '0603 (1608)', '0201 (0603 metric)') -> the
    (footprint text, [note]) it stands for, or None when the cell is not two codes. The codes must be one size in
    both systems (METRIC_TO_IMPERIAL[a] == b, either order): then it is the inch one, whatever the header says (the
    first code is not always the header's first system). Two codes that are no such pair are not used: held."""
    from .kicad_index import METRIC_TO_IMPERIAL
    bare = _UNIT_WORDS.sub(" ", str(cell))
    m = re.fullmatch(r"[\s(]*(\d{4,5})[\s)]*[/,;|(\s-]+[\s(]*(\d{4,5})[\s)]*", bare)
    if not m:
        return None
    a, b = m.groups()
    if a == b:                                        # one code written twice: not two (_one_code reads it)
        return None
    if METRIC_TO_IMPERIAL.get(a) == b:
        return b, []
    if METRIC_TO_IMPERIAL.get(b) == a:
        return a, []
    return "", [f"footprint '{cell}' from the column '{header}' holds two size codes that are not one size in metric "
                "and inch: not used (give the inch size, or the footprint name)"]


def _one_code(cell):
    """'0603 0603', '0805/0805', '1608 (1608)': one size code written twice -> that code, read as a single code is in
    its column; any other cell unchanged."""
    m = re.fullmatch(r"[\s(]*(\d{4,5})[\s)]*[/,;|(\s-]+[\s(]*(\d{4,5})[\s)]*", str(cell))
    return m.group(1) if m and m.group(1) == m.group(2) else cell


def metric_size(cell, header):
    """A footprint cell from a millimetre column ('Case Code (mm)') -> (footprint text, [note]). A bare chip size code
    is metric there: '1608' -> '0603', '0603' -> '0201' (read as an inch code it was the wrong part). A bare code
    that is no metric chip size ('1206') cannot be told apart, so it is not used: the part is held for its footprint
    rather than built on a guess. Anything else ('SOT-23-5', 'R_0603_1608Metric') is kept."""
    from .kicad_index import METRIC_TO_IMPERIAL
    cell = _one_code(cell)
    pair = _pair_size(cell, header)
    if pair is not None:
        return pair
    m = re.fullmatch(r"\s*(\d{4})\s*(?:mm)?\s*", str(cell))
    if not m:
        return cell, []
    if m.group(1) in METRIC_TO_IMPERIAL:
        return METRIC_TO_IMPERIAL[m.group(1)], []
    return "", [f"footprint '{cell}' from the millimetre column '{header}' is no metric chip size: not used "
                "(give the inch size, e.g. 0603, or the footprint name)"]


def _inch_only_codes(df, j):
    """The bare size codes in column j that are inch sizes and no metric one ('1206', '0805'), sorted: in a column
    labelled mm they say the column is not (only) metric, so its 0603 / 0402 cannot be read as metric."""
    from .kicad_index import METRIC_TO_IMPERIAL
    inch = set(METRIC_TO_IMPERIAL.values()) - set(METRIC_TO_IMPERIAL)
    found = set()
    for _, row in df.iterrows():
        if j < len(row):
            m = re.fullmatch(r"\s*(\d{4,5})\s*(?:mm)?\s*", str(row.iloc[j]))
            if m and m.group(1) in inch:
                found.add(m.group(1))
    return sorted(found)


def _metric_only_codes(df, j):
    """The bare size codes in column j that are metric sizes and no inch one ('1608', '2012', '3216'), sorted: in a
    column labelled mm they back the header up, so its 0603 / 0402 (sizes in both systems) are the metric ones."""
    from .kicad_index import METRIC_TO_IMPERIAL
    metric = set(METRIC_TO_IMPERIAL) - set(METRIC_TO_IMPERIAL.values())
    found = set()
    for _, row in df.iterrows():
        if j < len(row):
            m = re.fullmatch(r"\s*(\d{4,5})\s*(?:mm)?\s*", str(row.iloc[j]))
            if m and m.group(1) in metric:
                found.add(m.group(1))
    return sorted(found)


def _others_metric(df, j, refs):
    """The metric chip codes ('1005', '1608', '2012') the resistor and capacitor rows of an unlabelled footprint column
    give, sorted, when no cell of it holds an inch one ('0805', 'C_1206'): its 0603 is then 0.6 x 0.3 mm (inch 0201) as
    likely as not. (A coil's, an LED's or a crystal's size is often metric in a list of inch chips, and a tantalum's
    always is: 3216, its A case, on a capacitor. Not counted.)"""
    from .kicad_index import METRIC_TO_IMPERIAL
    inch = "|".join(sorted(set(METRIC_TO_IMPERIAL.values()) - set(METRIC_TO_IMPERIAL)))
    cells = [str(c).strip() for c in df.iloc[:, j]]
    if any(re.search(rf"(?<!\d)(?:{inch})(?!\d)", c) for c in cells):
        return []
    return sorted({c for c, r in zip(cells, df.iloc[:, refs]) if c in METRIC_TO_IMPERIAL and c not in METRIC_TO_IMPERIAL.values()
                   and _classes(str(r)) and _classes(str(r)) <= ({"R"} if c == "3216" else {"R", "C"})})


# columns that say where a part sits on the board or which row of the sheet it is, not what the part is: never a
# difference between two lines of one part (other_cells)
_PLACE_HEADER = re.compile(r"(?:(?:mid|center|centre|ref|pos|position|pad)\s*)?[xy](?:\s*(?:mm|mil|mils|pos|position))?|"
                           r"rot|rotation|angle|orientation|layer|side|tb|sheet|page|"
                           r"item|line|line item|line no|line number|row|row no|index|pos|position|pos no|pos nr|"
                           r"no|nr|lp|sr no|s no|sl no")       # ('Item Number' may be a house part number: compared)


def _other_columns(df, headers, used):
    """The columns of a BOM the reader maps to no field and that describe the part (Color, Tolerance, Voltage,
    Dielectric, anything else), as indexes: read_bom keeps their cells on the line (other_cells), so that two lines
    with no part number that differ only there are not merged into one part silently (2026-11-23 review, a6
    finding 4). Left out: a column with no header, a hidden one, a second designator / quantity column, where the
    part sits (X, Y, rotation, layer), and a row counter (a header that says so, or cells that count up by one)."""
    out = []
    for j, h in enumerate(headers):
        nh = _hnorm(h)
        if j in used or not (nh or _fold(h)) or "<" in str(h) or place_header(h) or _row_counter(df, j, nh):
            continue                                              # (_hnorm keeps no letter of '\u7c7b\u578b', '\u0422\u0438\u043f')
        out.append(j)
    return out


def place_header(header):
    """The header of a column that says where a part sits, which row it is, how many there are or what they are called."""
    nh = _hnorm(header)
    return nh in FIELDS["designator"] or nh in FIELDS["qty"] or bool(_PLACE_HEADER.fullmatch(nh))


def _row_counter(df, j, nh):
    """True for a column of the sheet's own numbers: 1, 2, 3 ..., or any under 'Id' (nh: its header, normalised)."""
    cells = [str(c).strip() for c in df.iloc[:, j]] if j < df.shape[1] else []
    nums = [int(c) for c in cells if re.fullmatch(r"\d{1,6}", c)]
    return bool(nums) and len(nums) == sum(map(bool, cells)) and (
        nh == "id" or len(nums) >= 3 and all(b - a == 1 for a, b in zip(nums, nums[1:])))


def other_cells(line):
    """{header: cell} of a line's cells in the columns read_bom maps to no field (line['other_cells'], written as
    'Color: red | Tolerance: 1%'); {} for a line from another reader. Two columns under one header ('Type', 'Type')
    keep both cells, joined (review 2026-11-23 round 2, C5: the second overwrote the first's 'tantalum')."""
    out, last = {}, None
    for part in str(line.get("other_cells") or "").split(" | "):
        h, sep, v = part.partition(": ")
        if sep and h.strip():
            last = h.strip()
            out[last] = f"{out[last]} | {v.strip()}" if last in out else v.strip()
        elif last and part:                                       # a cell that holds ' | ' itself
            out[last] += " | " + part
    return out


_FIELD_WORDS = {"designator": "designator", "value": "value", "mpn": "part number", "manufacturer": "maker", "footprint": "footprint",
                "description": "description", "qty": "quantity", "lcsc": "LCSC number", "libref": "library reference",
                "datasheet": "datasheet", "dnp": "not fitted", "fitted": "fitted"}


def columns_note(lines, mapping):
    """One plain line for a person: which column of the BOM was read as what, which of designator, value, part number
    and footprint has no column, and the columns with text in them that are read into no field: the checks look at them (a
    hold may quote one: review 2026-12-22), nothing is taken from them (read_bom's lines and mapping). A BOM's holds
    mostly come from a column that was not taken for what it is (code audit 2026-12-21, U6)."""
    def name(h):
        return re.sub(r"[\x00-\x1f\x7f-\x9f\s]+", " ", str(h)).strip()[:40]
    read = [f"{w} from {name(mapping[f])}" for f, w in _FIELD_WORDS.items() if mapping.get(f)]
    from_value = [ln["mpn_from"] for ln in lines if ln.get("mpn_from")]
    if from_value:
        read.append(f"part number from {name(from_value[0])} on {len(from_value)} line{'s' if len(from_value) > 1 else ''}")
    none = [_FIELD_WORDS[f] for f in ("designator", "value", "mpn", "footprint") if not mapping.get(f) and not (f == "mpn" and from_value)]
    left = sorted(dict.fromkeys(name(h) for ln in lines for h in other_cells(ln)), key=admin_header)   # prices last
    out = "columns read: " + ", ".join(read)
    if none:
        out += "; no " + " or ".join(filter(None, (", ".join(none[:-1]), none[-1]))) + " column"
    if left:
        out += "; used for checks only: " + ", ".join(left[:8]) + (f" and {len(left) - 8} more" if len(left) > 8 else "")
    return out + (" (name one in [bom.columns] of ecadlib.toml to have it read)" if none and left else "")


# review 2026-11-23 round 2 (I3): columns that say how the part is bought or where it is used, not what it is. Two
# lines of one value and footprint that differ only there are one part (a per-row price, stock, supplier name, the
# sheet the row is on, what the resistor is for). A column that carries a number of the part ('Supplier Part Number',
# 'Order Code') is not one of these: two order numbers are two parts.
# Round 3 (A3, B4): 'total' is no such word ('Total Pins', 'Total Elements' count what is in the part; 'Total Price' is
# a price by its other word), nor is a column that names a package or a count; RoHS / lifecycle / status columns and
# notes are ('RoHS: Yes' vs 'Compliant' is one part). stdparts.cell_hold reads such a column only for the words of a
# capacitor's + side and of another technology.
_ADMIN_HEADER = re.compile(
    r"(?<![a-z])(?:price|cost|subtotal|amount|currency|stock|inventory|availab\w*|lead ?time|moq|"
    r"supplier|distributor|vendor|seller|function|purpose|usage|used (?:for|in|on)|net|nets|net ?name|signal|"
    r"sheet ?(?:name|file|path)|schematic|exclude from \w+|in bom|on board|rohs|reach|life ?cycle|status|"
    r"complian\w*|notes?|remarks?)(?![a-z])")
_ADMIN_NOT = re.compile(r"(?<![a-z])(?:part|number|no|nr|pn|sku|code|id|ref|reference|item|package|pkg|case|footprint|"
                        r"size|pins?|pads?|terminals?|elements?|resistors?|capacitors?)(?![a-z])")
# a column that names the schematic symbol the row was drawn with (KiCad's 'LibPart', 'Symbol', 'Lib Ref', 'Device')
_SYMBOL_HEADER = re.compile(r"(?<![a-z])(?:lib\w*|symbol\w*|sym|device|schlib)(?![a-z])")
# round 3 (A2): a column whose cell is the symbol's own name (KiCad's 'LibPart' / 'Cmp name', EAGLE's 'Device', 'Library
# Reference'), not the library it is in ('Library', 'EAGLE Library', 'Symbol Library')
_SYMBOL_NAME_HEADER = re.compile(r"(?<![a-z])(?:lib ?ref\w*|lib ?part|library (?:ref\w*|part)|symbol(?: name)?|sym|"
                                 r"device|cmp ?name|component ?name|schlib ?ref)$")
_BARE_CELL = re.compile(r"(?i)\s*(?:yes|y|true|t|x|ja|j|oui|si|s\u00ed|\u2713|\u2714|\+|\d+(?:[.,]\d+)?)\s*")
_QTY_HEAD = re.compile(r"\s*(\d{1,18})(?!\d)")                  # a Qty cell's count; 19+ digits is none (int()'s limit)
SAID_CELL_MAX = 1000                                              # characters of an unmapped cell kept on the line
# The longest cell that is read, by the field its column maps to (review 2026-12-06, C4 / F5). A longer cell is not
# handed to the pattern searches (several take time that grows with the square of the length: one cell of 300,000
# characters was tens of minutes) and its line is held with the reason. Real cells are far shorter: a part number,
# value, footprint name, maker or description is under a few hundred characters; a datasheet link can be a long
# signed URL; a designator list of a big decoupling group runs to thousands of characters, so it gets the most a
# spreadsheet cell can hold at all (Excel's 32,767), and the designator readers are linear in its length.
CELL_MAX = 1000
CELL_MAX_BY_FIELD = {"designator": 32767, "datasheet": 4000, "description": 4000}   # a generic part's description
#                     runs to 1,500 characters in real BOMs (Flux.ai); none seen is over 2,000
CELL_MAX_ANY = max(CELL_MAX_BY_FIELD.values())                    # any cell at all, before the header is known


def _blank_long_cells(df, caps, long_cells):
    """Empty every cell of df longer than its column's cap ({column position: characters}) and note it in long_cells
    ({row label: [(column position, length, cap)]}), so read_bom holds that line (a row that names no part without
    the cell is left out as before: a long note under the table is not a part). A long cell of blanks is emptied
    and not noted (it says nothing). In place; cells are compared stripped, as they are read."""
    for j, cap in caps.items():
        if j >= df.shape[1]:
            continue
        text = df.iloc[:, j].astype(str)
        over = text.str.len() > cap                              # cheap first pass: most columns have none
        if not over.any():
            continue
        for k in [k for k, o in enumerate(over.tolist()) if o]:
            n = len(text.iloc[k].strip())
            if n > cap:
                long_cells.setdefault(df.index[k], []).append((j, n, cap))
            if n > cap or not n:
                df.iat[k, j] = ""


# what read_bom itself puts on a line (notes, hold reasons, the cells of unmapped columns joined): not a cell
# (and not the designator list: a spreadsheet's cell is capped above; a schematic reader joins the references of
# one part itself, and thousands of test points on one line are an ordinary line; its readers are linear)
_NOT_CELLS = ("bom_note", "bom_hold", "other_cells", "row", "designator")


def cap_lines(lines):
    """The same cap for the lines of EVERY reader (a spreadsheet's cells are emptied before they are searched, above;
    a KiCad schematic's or netlist's fields and an Altium project's parameters come here as they were written): a
    field longer than its cap is emptied and the line held with the reason, so no later search runs on it (one
    Footprint field of 20,000 characters in a .kicad_sch took 23 s, 80,000 over three minutes). In place."""
    for ln in lines:
        for f, v in list(ln.items()):
            if not isinstance(v, str) or f in _NOT_CELLS:
                continue
            cap = CELL_MAX_BY_FIELD.get(f, CELL_MAX)
            if len(v) > cap:
                ln[f] = ""
                ln["bom_hold"] = "; ".join(x for x in (ln.get("bom_hold"), (
                    f"the cell under {f!r} is {len(v)} characters long (the most read there is {cap}) and "
                    "was not read: what it says about the part is not known: shorten the cell")) if x)
    return lines


def admin_header(header):
    """The header of a column that says how a part is bought or where it is used (price, stock, supplier name,
    function, sheet), not what it is: never a difference between two lines of one part."""
    nh = _hnorm(header)
    return bool(_ADMIN_HEADER.search(nh)) and not _ADMIN_NOT.search(nh)


def symbol_header(header):
    """The header of a column that names the schematic symbol of the row ('LibPart', 'Symbol', 'LibRef')."""
    return bool(_SYMBOL_HEADER.search(_hnorm(header)))


def symbol_name_header(header):
    """The header of a column whose cells are the row's schematic symbol by name ('LibPart', 'Symbol', 'Device', 'Cmp
    name'): a no-part-number resistor's or capacitor's cell there must be the plain symbol (stdparts.cell_hold)."""
    return bool(_SYMBOL_NAME_HEADER.search(_hnorm(_camel_header(header))))


def _camel_header(header):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(header or ""))


def line_cells(line):
    """[(role, header, cell)] for every cell of a BOM line beside its Value and Description that may say what the
    part is (review 2026-11-23 round 3, A2 / A3 / B3): the footprint cell ('footprint'), the LibRef and the cells of
    a symbol-name column ('symbol'), the Manufacturer ('maker'), the cells of a column on how the part is bought or
    used ('admin': admin_header) and of every other column the reader maps to no field ('said'). What each role is
    read for: stdparts.cell_hold."""
    typed, lib = (str(line.get(k) or "") for k in ("mpn_cell", "libref"))      # (drop_non_part_number)
    out = [("footprint", "Footprint", str(line.get("footprint") or "")), ("number", "part number cell", typed),
           ("symbol", "LibRef", "" if lib == typed else lib), ("maker", "Manufacturer", str(line.get("manufacturer") or ""))]
    for h, v in other_cells(line).items():
        role = "symbol" if symbol_name_header(h) else "admin" if admin_header(_camel_header(h)) else "said"
        out += [(role, h, cell) for cell in v.split(" | ")]
    return [c for c in out if c[2].strip()]


def said_cells(line, admin=True):
    """Every text of a BOM line beside its Value and Description that may say what the part is, for the words that
    say polarized or more than two terminals (librarian.passive_kind): the footprint cell, the LibRef and the cells
    of the columns the reader maps to no field. A cell that is a bare yes / true / x / + / number says nothing alone:
    it is read with its header ('Polarized: yes' -> 'yes Polarized', 'Pins: 8' -> '8 Pins'; review 2026-11-23 round 2,
    I10). '0', 'no' and an empty cell say nothing; a bare cell of a column that is about buying the part ('Lead Time:
    4') is not read, nor a number under a value column ('Cap (pF): 5', 'Res').
    Round 3 (A3): a header that itself says polarized or more than two terminals is read with every cell that is no
    clear no ('Polarized: Yes.', 'Polarized: P', 'Polar: 1'), and as words ('PinCount: 8' -> '8 Pin Count').
    admin=False (B3): without the columns on how the part is bought or used, for the words that count elements
    ('Function: RC filter', 'pull-up for 4 pin header' are what the part is for)."""
    from . import stdparts as SP
    out = [str(line.get(k) or "") for k in ("footprint", "libref")]
    for h, v in other_cells(line).items():
        hw, adm = SP.header_words(h), admin_header(_camel_header(h))
        if adm and not admin:
            continue
        says = not adm and (bool(re.search(r"polar", hw)) or SP.says_polarized(hw) or bool(SP.multi_terminal(hw)))
        polar_header = bool(re.search(r"polar", hw)) and not re.search(r"(?<![a-z])(?:non|un|not?) ?polar", hw) \
            and not SP.says_polarized(hw)                 # 'Polar', 'Polarity': the header's word is no word of POLAR_WORD
        for cell in v.split(" | "):
            if SP._CLEAR_NO.fullmatch(cell):
                if re.search(r"(?<![a-z])(?:non|un) ?polar", hw) and re.fullmatch(r"(?i)\s*(?:no|n|false|f|nein|non|0)\s*", cell):
                    out.append(f"polarized ({h}: {cell.strip()})")    # 'Non-polarized: no'
            elif _BARE_CELL.fullmatch(cell):
                if not adm and not (re.search(r"\d", cell) and re.match(r"(?:cap|res|ind|c|r|l)\b", _hnorm(h))):
                    out.append(f"{cell.strip()} " + re.sub(r"(?i)^\s*(?:no|nr|num|number|count)\b\s*(?:of\s+)?", "",
                                                           SP.header_words(h, lower=False)))
                elif adm and cell.strip() == "+":
                    out.append("+")
                if says and polar_header:
                    out.append(f"polarized ({h}: {cell.strip()})")    # 'Polar: 1', 'Polarity: yes'
            elif says:
                out.append(f"{cell.strip()} {SP.header_words(h, lower=False)}")
                if polar_header:
                    out.append(f"polarized ({h}: {cell.strip()})")
            elif re.search(r"[^\W\d_]", cell):
                out.append(SP._URL.sub(" ", cell))            # (the words of a web address are no words of the part)
    return out


def mixed_size(cell, header):
    """A footprint cell from a column naming both systems ('Case (Metric / Imp.)') -> (footprint text, [note]). A code
    that is a size in one system only is read in that one ('1608' is the metric 0603, '0805' an inch 0805); one that
    is a size in both ('0603': an inch 0603 or the metric code of an 0201; '0402') cannot be told apart, so it is not
    used and the part is held for its footprint rather than built on a guess. Anything else is kept."""
    from .kicad_index import METRIC_TO_IMPERIAL
    cell = _one_code(cell)
    if re.fullmatch(r"\s*\d{4}\s*mm\s*", str(cell)):                # '1608 mm', '0603mm': the cell says metric
        return metric_size(cell, header)
    pair = _pair_size(cell, header)                               # '0603/0201', '0603 (1608)': the inch one of a pair
    if pair is not None:
        return pair
    code = _size_code(cell)
    if not code:
        return cell, []
    imperial = set(METRIC_TO_IMPERIAL.values())
    if code in METRIC_TO_IMPERIAL and code in imperial:
        return "", [f"footprint '{cell}' from the column '{header}' (metric and inch) is an inch {code} or the metric "
                    f"code of an {METRIC_TO_IMPERIAL[code]}: not used (write 0603/1608 style, the inch size in an inch "
                    "column, or the footprint name)"]
    if code in METRIC_TO_IMPERIAL:
        return METRIC_TO_IMPERIAL[code], []
    return cell, []


# (code audit 2026-12-21, BOM-9) the columns of a second choice or of an earlier part, on a normalised header, the words
# for the maker in it, and what a column of money says
_ALTERNATE_HEADER = re.compile(r"\b(?:alt|alternates?|alternatives?|second|secondary|2nd|substitutes?|substitution|replacements?|equivalents?|backup|"
                               r"old|previous|prev|former|obsolete|superseded|other|original(?! (?:equipment|manufacturer|manuf|manf|mfr|mfg)))\b")
_MAKER_WORD = re.compile(r"\b(?:manufacturers?|manufact|manuf|manf|mnf|mfgr?|mfrs?|makers?|oem)\b")
_MONEY_HEADER = re.compile(r"\b(?:price|cost|costs|insurance|insured|customs|declared|amount|total|subtotal|extended|stock|inventory|order|currency|usd|eur|gbp)\b")
_LAST_RESORT = {("manufacturer", "vendor"), ("description", "notes")}
HEADER_FITS = 0.72                      # the lowest score with which a header is read as a field


@functools.lru_cache(maxsize=65536)
def _alike(header, name):
    """How alike a header and a column name are, 0 to 1. Kept: an Altium project asks again for every set of parameter
    names its components have."""
    return difflib.SequenceMatcher(None, header, name).ratio()


def _header_scores(headers, threshold=HEADER_FITS):
    """[(score, field, header)] for every header and field, best first: a tie goes by the order of the columns."""
    dist = {nj for nj, _ in _supplier_pairs(headers)}            # 'Vendor' beside 'Vendor Part Number': a distributor
    scores = []
    for j, h in enumerate(headers):
        nh = _hnorm(h)
        if len(nh) > 80 or "<" in str(h):          # a sentence or a line of markup is not a column header
            continue
        for f, syns in FIELDS.items():
            best = 0.0
            for s in syns:
                if nh == s:
                    sc = 0.97 if f == "mpn" and s in ("part number", "pn") else 1.0   # DigiKey: 'Part Number' is
                                                                     # its own code, 'Manufacturer Part Number' the MPN
                    sc = 0.9 if (f, s) == ("value", "comment") else sc   # 'Value' wins over Altium's 'Comment'
                                                                     # ('Resistor')
                    sc = threshold if (f, s) == ("mpn", "part") else sc   # any other number column ('Manf PN', 'Part
                                                                     # #') over a purchasing BOM's or KiBoM's 'Part'
                    sc = 0.85 if f == "footprint" and "size" in s.split() else sc   # a 'Footprint' / 'Package'
                                                                     # column wins over a chip 'Size' beside it
                    sc = 0.74 if (f, s) in _LAST_RESORT else sc          # a
                                                                     # fallback: any header naming the maker or the
                                                                     # description ('Mfg Name', 'Part Description',
                                                                     # 0.75 and up) wins over a distributor 'Vendor'
                                                                     # or 'Notes'
                elif f == "fitted" or (f, s) == ("mpn", "part"):
                    continue                                             # one word: exact only ('Mount Side' isn't it,
                                                                         # 'Part Type' is no MPN)
                elif re.search(rf"\b{re.escape(s)}\b", nh):
                    sc = 0.75 + 0.2 * len(s) / max(len(nh), 1)          # containment, longer = better
                elif f == "dnp" or (f == "designator" and nh == "part"):
                    continue                                             # no fuzzy DNP ('Stuff' is not 'No Stuff');
                                                                         # 'Part' is not 'Parts' ('Refs' is 'Ref')
                elif len(nh) <= 5 and not (nh.startswith(s) or s.startswith(nh)):
                    sc = 0.0                                             # a short word is not a typo of another:
                                                                         # 'Mount' (SMD/THT) is not 'Amount'
                else:
                    sc = _alike(nh, s) * 0.95
                best = max(best, sc)
            if f == "qty" and re.search(r"\b(total|build|order|extended|ext|package|pkg|reel|moq|spq|min|minimum|"
                                        r"stock|available|on hand)\b", nh):
                best *= 0.6                                              # 'Total Qty' (all boards), 'Package Qty'
            if f == "qty" and re.search(r"\b(?:country|(?:pin|pad|lead|ball|terminal|accessory) counts?)\b", nh):
                best = 0.0                                               # a quantity 0 there would mean 'not fitted'
            if f == "mpn" and re.search(r"\b(internal|company|our|house|stock|item|erp|sap|customer|cust|in house)\b", nh):
                best *= 0.5                                              # 'Internal PN' is a house number
            if f == "footprint" and (re.search(r"\b(qty|quantity|count|pcs|weight)\b", nh) or re.search(
                    r"\bsize\b", nh) and re.search(r"\b(package|pkg|pack|reel|tape|box|tray|spq|moq|order|lot)\b", nh)):
                best *= 0.5                                              # 'Package Qty', 'Reel Size': a reel size
                                                                         # ('Size (inch)', 'Case Size' are chip sizes)
            if f == "footprint" and re.search(r"\b(price|cost|batch|usd|eur|gbp|total|extended)\b", nh):
                best *= 0.3                                              # Octopart's 'Unit Price (@ Batch Size: 1)':
                                                                         # a price, not a chip size
            if f == "footprint" and (metric_header(nh) or mixed_header(nh)):
                best *= 0.95                                             # 'Case Code (mm)' 0603 is an 0201: the
                                                                         # inch column wins when both are there
            if f != "lcsc" and re.search(r"\b(lcsc|jlc|jlcpcb)\b", nh):
                best *= 0.5                                              # 'LCSC Part Number' is not the MPN
            if f == "lcsc" and not re.search(r"\b(lcsc|jlc|jlcpcb)", nh):
                best *= 0.5                                              # nor is a bare 'Part Number' an LCSC code
            if f == "lcsc" and re.search(r"\b(price|cost|usd|eur|gbp)\b", nh):
                best = 0.0                                               # 'JLCPCB Price' is money
            if f == "mpn" and re.search(r"\b(supplier|distributor|digi ?key|mouser|farnell|newark|arrow|tme|vendor)\b", nh):
                best *= 0.5                                              # nor is a distributor's order code
            if f == "manufacturer" and re.search(r"\b(part|pn|number|no|ref|reference)\b", nh):
                best *= 0.6                                              # 'Mfr Part #' is not the maker
            if f == "manufacturer" and j in dist:
                best = 0.0                                               # nor is Digi-Key, named beside its order code
            if f in ("mpn", "manufacturer", "lcsc") and _ALTERNATE_HEADER.search(nh):
                best = 0.0                                               # 'Alternate Part Number' names another part
            if f == "value" and _MONEY_HEADER.search(nh):
                best = 0.0                                               # 'Insurance Value (pc)' is money
            scores.append((best, f, h))
    return sorted(scores, key=lambda t: -t[0])


def map_headers(headers, threshold=HEADER_FITS):
    """Fuzzy, case-insensitive header -> field mapping. Returns {field: header}."""
    mapping, used = {}, set()
    for sc, f, h in _header_scores(headers, threshold):
        if sc >= threshold and f not in mapping and h not in used:
            mapping[f] = h
            used.add(h)
    return mapping


def utf16_without_bom(data):
    """'utf-16-le' / 'utf-16-be' for UTF-16 text without a byte-order mark (mostly-ASCII text: every other byte is
    zero), else None."""
    head = data[:4096]
    if len(head) < 4 or head[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return None
    n = len(head) // 2 * 2
    even, odd = head[0:n:2], head[1:n:2]
    if odd.count(0) > 0.7 * len(odd) and even.count(0) < 0.1 * len(even):
        return "utf-16-le"
    if even.count(0) > 0.7 * len(even) and odd.count(0) < 0.1 * len(odd):
        return "utf-16-be"
    return None


_SI = ((1e-12, "p"), (1e-9, "n"), (1e-6, "u"), (1e-3, "m"))
_EXP = re.compile(r"[-+]?(\d+(\.\d*)?|\.\d+)[eE][-+]?\d+")


def _plain_number(x):
    """A spreadsheet number as BOM text, never in exponent notation: 1.0 -> '1', 1050170001.0 -> '1050170001',
    0.1 -> '0.1', 1e-07 -> '100n' (a capacitor typed in farads: SI prefix, as engineers write it)."""
    x = float(x)
    if x != x or x in (float("inf"), float("-inf")):
        return ""
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    if 0 < abs(x) < 1e-3:
        for scale, pre in _SI:
            if abs(x) < scale * 1000:
                return f"{x / scale:.6g}{pre}"
    s = format(x, ".15g")                                  # Excel keeps 15 significant digits: 123456.789, not
    if "e" in s:                                           # 123456.789000000004
        s = f"{float(s):.15f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


_EXP_RANGE = {"R": (1e9, "ohm"), "C": (1.0, "F"), "L": (1.0, "H")}   # above this an exponent Value is no real part


def _take_shown(raw):
    """{(row label, column): what the cell shows, '' when not known} for a workbook's cells read with shown=True
    (bom_inputs.shown_cell); the frame keeps the stored number alone, so every column reads as before and read_bom
    takes what is shown only in the Value, footprint and MPN columns, and a percent in the columns no field reads."""
    mark = _BI().SHOWN
    out = {}
    for j in range(raw.shape[1]):
        col = raw.iloc[:, j]
        for i, c in enumerate(col):
            if isinstance(c, str) and mark in c:
                plain, _, text = c.partition(mark)
                out[(raw.index[i], j)] = text.strip()
                raw.iat[i, j] = plain
    return out


# a workbook's date or time cell as _xl_text writes it ('2025-01-02', '2025-01-02T08:30:00', '12:30:00'): no Value,
# footprint or part number (Excel turned '1-2' or '10:00' into a date)
_DATE_CELL = re.compile(r"(?:19|20)\d\d-(?:0[1-9]|1[0-2])-(?:0[1-9]|[12]\d|3[01])(?:[T ]\d\d:\d\d(?::\d\d(?:\.\d+)?)?)?|"
                        r"\d\d:\d\d:\d\d(?:\.\d+)?")


def _exp_value(value, designator):
    """A Value written with an exponent ('1E-07', '4.7E+03', '4E7', '4.00E+07') -> (the value as BOM text, a hold or
    None). Review 2026-12-06 (B4): 'digits E digits' is also how BOMs write an R as the decimal point (4E7 = 4.7 ohm,
    2E2 = 2.2 ohm; mpn_decode.fill_lines reads it so), and every such Value was rewritten as Excel's exponent
    (4E7 -> 40000000) and released. Round 2: Excel itself turns a typed 4E7 into 4.00E+07 (and 1E3 into 1.00E+03),
    so a whole mantissa (no decimals, or only zeros) with an exponent that is not negative reads two ways however it
    is spelled ('4E7', '4E+07', '4.00E+07', '+1E3'): held as typed on a resistor, capacitor or inductor line (and
    on a line whose kind the designator does not say). Only a negative exponent or a mantissa with real decimals
    ('4.7E+03') is one number. On any other line 'digits E digits' is left as typed (a name there, not a number) and
    Excel's spelling is converted. A number above what a part of the kind can be (1 Gohm, 1 F, 1 H: an exponent
    Value is in ohms, farads, henries) is held too."""
    kinds = {k[0] for k in _classes(designator)} if _classes(designator) else set()
    passive = not kinds or bool(kinds & set("RCL")) or "FB" in _classes(designator)
    m = re.fullmatch(r"\+?(\d+)(?:\.0*)?[eE]\+?(\d+)", value.strip())
    if m and (passive or re.fullmatch(r"\d+[eE]\d+", value.strip())):
        if not passive:
            return value, None
        dec = m.group(2) if re.fullmatch(r"\d+[eE]\d+", value.strip()) else str(int(m.group(2)))   # '4E07' as typed
        return value, (f"Value {value} reads two ways: {m.group(1)}.{dec} (the E as the decimal point, as in 4E7 = "
                       f"4.7 ohm; Excel shows a typed 4E7 as 4.00E+07) or {m.group(1)} x 10^{int(m.group(2))}: "
                       f"write it with its unit ({m.group(1)}R{dec}, or the number in full)")
    text = _plain_number(value)
    try:
        x = abs(float(value))
    except ValueError:
        return text, None
    for k in sorted(kinds & set(_EXP_RANGE)):
        top, unit = _EXP_RANGE[k]
        if x > top:
            return text, (f"Value {value} is {text} {unit}: more than a part on a {k} designator can be (the "
                          f"exponent spelling is read in {unit}): check the Value and write it with its unit")
    return text, None


def _xl_text(v):
    if v is None or (isinstance(v, float) and v != v):
        return ""
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return _plain_number(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()[:10] if getattr(v, "hour", 0) == 0 and getattr(v, "minute", 0) == 0 else v.isoformat()
    return str(v)


_XL_ESCAPE = re.compile(r"_x([0-9A-Fa-f]{4})_")


def _xlsx_text(v):
    """_xl_text for a cell of an .xlsx read through openpyxl, which hands back Excel's escape for a character XML
    can't hold as it is: '_x000D_' (a carriage return pasted with a part number), '_x0009_' (a tab), '_x005F_' (the
    underscore of a typed '_x0041_'). Read as Excel shows the cell, and as bom_inputs.xlsx_sheets reads it."""
    return _XL_ESCAPE.sub(lambda m: chr(int(m.group(1), 16)), v) if isinstance(v, str) and "_x" in v else _xl_text(v)


def _decode_line(b):
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return b.decode(enc)
        except UnicodeDecodeError:
            continue
    return b.decode("latin-1")


class _HtmlTables(HTMLParser):
    """Every <table> of an HTML page as rows of cell text. A colspan pads the row with empty cells and a rowspan
    leaves an empty cell in the rows below (to the end of its <thead> / <tbody>, as a browser clips it), as an unmerged
    spreadsheet cell does; <script> / <style> text is dropped; a block tag or <br> inside a cell is a space. A table
    whose cells cannot be read for sure is marked bad and never used: a span over MAX_SPAN, more than MAX_COLS
    columns, a table / form field / struck-out / superscript / hidden element inside a cell (their text would be glued
    to the cell's, or lost)."""
    MAX_SPAN, MAX_COLS = 64, 256
    UNSAFE = {"sup", "sub", "del", "s", "strike", "select", "option", "input", "textarea", "button"}
    BLOCK = {"br", "div", "p", "li", "ul", "ol", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "hr"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.open, self.skip = [], [], 0

    def _span(self, t, attrs, name):
        raw = dict(attrs).get(name)
        if raw is None:
            return 1
        m = re.fullmatch(r"\s*(\d{1,9})\s*", raw)
        if not m or not 1 <= int(m.group(1)) <= self.MAX_SPAN:          # rowspan=0 ('to the end'), a huge span
            t["bad"] = True
            return 1
        return int(m.group(1))

    def _end_cell(self, t):
        if t["cell"] is None:
            return
        text, (cols, rows) = re.sub(r"\s+", " ", "".join(t["cell"])).strip(), t["span"]
        t["cell"] = None
        for k in range(cols):
            if len(t["row"]) > self.MAX_COLS:
                t["bad"] = True
                break
            if rows > 1:
                t["down"][len(t["row"])] = rows - 1
            t["row"].append(text if k == 0 else "")

    def _fill_down(self, t):
        while len(t["row"]) in t["held"] and len(t["row"]) <= self.MAX_COLS:   # a cell above spans into this row
            t["row"].append("")

    def _start_row(self, t):
        self._end_row(t)
        t["row"] = []
        t["held"] = {c for c, n in t["down"].items() if n > 0}          # every span above counts this row, reached
        for c in t["held"]:                                               # by its cells or not
            t["down"][c] -= 1

    def _end_row(self, t):
        self._end_cell(t)
        if t["row"] is not None:
            self._fill_down(t)
            t["rows"].append(t["row"])
            t["row"] = None

    @staticmethod
    def _hidden(attrs):
        a = dict(attrs)
        return "hidden" in a or bool(re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", a.get("style") or "", re.I))

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1
            return
        if tag == "table":
            if self.open and self.open[-1]["cell"] is not None:
                self.open[-1]["bad"] = True                               # a table inside a cell: its text is not the cell's
            self.open.append({"rows": [], "row": None, "cell": None, "span": (1, 1), "down": {}, "held": set(), "bad": False})
            return
        if not self.open:
            return
        t = self.open[-1]
        if tag in ("thead", "tbody", "tfoot"):
            self._end_row(t)
            t["down"] = {}                                                # a rowspan ends with its row group
        elif tag == "tr":
            self._start_row(t)
        elif tag in ("td", "th"):
            self._end_cell(t)
            if t["row"] is None:
                self._start_row(t)
            self._fill_down(t)
            t["cell"], t["span"] = [], (self._span(t, attrs, "colspan"), self._span(t, attrs, "rowspan"))
            if self._hidden(attrs):
                t["bad"] = True
        elif t["cell"] is not None:
            if tag in self.UNSAFE or self._hidden(attrs):
                t["bad"] = True
            elif tag in self.BLOCK:
                t["cell"].append(" ")

    def handle_startendtag(self, tag, attrs):
        if tag not in ("script", "style"):                                # '<script/>' opens nothing
            self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            self.skip = max(self.skip - 1, 0)
        elif self.open:
            t = self.open[-1]
            if tag in ("td", "th"):
                self._end_cell(t)
            elif tag == "tr":
                self._end_row(t)
            elif tag in ("thead", "tbody", "tfoot"):
                self._end_row(t)
                t["down"] = {}
            elif tag == "table":
                self._end_row(t)
                self.tables.append(self.open.pop())
            elif tag in self.BLOCK and t["cell"] is not None:
                t["cell"].append(" ")

    def handle_data(self, data):
        if not self.skip and self.open and self.open[-1]["cell"] is not None:
            self.open[-1]["cell"].append(data)

    def close(self):
        super().close()
        while self.open:                                                  # a page cut off before </table>
            self._end_row(self.open[-1])
            self.tables.append(self.open.pop())


def _html_bom_header(rows):
    """True when one of a table's first HEADER_ROWS rows is a BOM header: a Designator column and at least one of
    MPN / Value / Footprint / Description / Qty beside it (a glossary or a help table that only mentions them is not)."""
    for r in rows[:HEADER_ROWS]:
        got = map_headers([str(c).strip() for c in r]).keys()
        if "designator" in got and got & {"mpn", "value", "footprint", "description", "qty"}:
            return True
    return False


def _html_table_rows(p, text):
    """The rows of the one BOM table of an HTML page (KiCad's bom2grouped_html script, KiBoM's HTML output, Altium's
    HTML BOM export, a web tool's '.xls'). None when the page has no table with a BOM header (an interactive BOM
    keeps its data in a script; a glossary), or when that table cannot be read for sure (see _HtmlTables): the
    caller refuses the file. Two BOM tables on one page (fitted + not fitted, a BOM + a placement list) are refused
    by name: which one is the BOM is not ecadlib's guess to make."""
    parser = _HtmlTables()
    try:
        parser.feed(text)
        parser.close()
    except Exception:                                                     # html.parser on broken markup
        return None
    boms = [t for t in parser.tables if _html_bom_header(t["rows"])]
    if len(boms) > 1:
        raise ValueError(f"{p}: this HTML page holds {len(boms)} tables that look like a BOM; save the one you want "
                         "as CSV or .xlsx and run again")
    if not boms or boms[0]["bad"]:
        return None
    rows = [r for r in boms[0]["rows"] if any(r)]
    return rows if len(rows) > 1 else None


_MARKDOWN_RULE = re.compile(r"\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*|\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*")   # '|---|---|'


def _read_csv(p, widths=None):
    """Tolerant CSV read: Altium ActiveBOM exports put title rows ('Bill of Materials;;;;;', a blank
    row) above a wider header, which pandas' sniffer chokes on. Rows may be ragged; they are padded. widths: a list
    to fill with each row's cell count before padding (not df.attrs: pandas deep-copies attrs into every row
    iterrows() makes, so a per-row list there makes reading a BOM quadratic)."""
    data = Path(p).read_bytes()
    if data.lstrip()[:5] == b"%PDF-":
        raise NotABom(f"{p}: this is a PDF, not a BOM", "export the BOM as CSV or Excel and give that file (a datasheet is "
                      "read with `ecadlib datasheet FILE.pdf --part NAME`)")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):                             # Excel "Unicode Text" is UTF-16 + tabs
        data = data.decode("utf-16").encode("utf-8")
    elif utf16_without_bom(data):                                         # PowerShell / some exporters: no BOM
        data = data.decode(utf16_without_bom(data), errors="replace").encode("utf-8")
    if b"\x00" in data[:4096]:
        raise ValueError(f"{p}: not a text BOM (binary data); save it as CSV or XLSX")
    garbled = False
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:                                            # Excel 'CSV' on Windows is cp1252; decided
        text = "".join(_decode_line(ln) for ln in data.splitlines(keepends=True))   # per line: one cp1252 byte in a
                                                                          # UTF-8 file must not turn 10µF into 10ÂµF
        if re.search(r"[^\x00-\x7f]{3,}", text):                       # runs of accented letters: GBK / Shift-JIS
            print(f"  warning: {Path(p).name} is not UTF-8: read as Windows-1252 (Western) and the text looks garbled "
                  "(a Chinese / Japanese / Cyrillic BOM?): save it as 'CSV UTF-8' and run again", file=sys.stderr)
            garbled = True
    if text.startswith("version https://git-lfs.github.com/spec/"):     # a Git LFS pointer, not the file itself
        raise ValueError(f"{p}: this is a Git LFS pointer, not the BOM: the repository keeps the real file in Git LFS; "
                         "run `git lfs pull` (or download the file from the repository's web page) and try again")
    head = text.lstrip()[:4096].lower()
    if re.match(r"<\?xml.*<eagle\b", head, re.S):
        raise NotABom(f"{p}: this is an EAGLE file, not a BOM", "in EAGLE's schematic run bom.ulp (File > Run ULP), save the "
                      "list as CSV and give that file")
    if re.match(r"(<\?xml[^>]*>\s*)?<(!doctype\s+html|html\b|table\b)", head) or \
            "urn:schemas-microsoft-com:office:spreadsheet" in head:      # '.xls' saved by web tools: HTML / XML 2003
        table = _html_table_rows(p, text) if "<table" in text.lower() else None   # KiCad / KiBoM / Altium HTML BOMs
        if not table:
            raise ValueError(f"{p}: this file is an HTML page or Excel 2003 XML, not a CSV or workbook; open it in "
                             "Excel and save it as .xlsx or CSV")
        width = max(len(r) for r in table)
        df = pd.DataFrame([r + [""] * (width - len(r)) for r in table], dtype=str)
        df.attrs["text"] = False                                          # cells come from the markup: nothing to mend
        df.attrs["unread"] = True                                         # the page may say more round its table (_check_rows)
        if widths is not None:
            widths[:] = [len(r) for r in table]
        return df
    fixed = _fixed_width_rows(text)                                     # EAGLE's Partlist / Values text export
    if fixed:
        width = max(len(r) for r in fixed)
        df = pd.DataFrame([r + [""] * (width - len(r)) for r in fixed], dtype=str)
        df.attrs["text"] = False                                          # cut by position: no stray commas to mend
        if widths is not None:
            widths[:] = [len(r) for r in fixed]
        return df
    # keepends: a quoted cell may span lines. Records end only at \r\n, \n or \r (as for csv / Excel): not at the
    # other Unicode line breaks str.splitlines knows (U+2028, form feed, U+0085 pasted from Word / a PDF)
    lines = [ln for ln in re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+$", text) if ln.strip()]
    if not lines:
        raise ValueError(f"{p}: the BOM file is empty")
    unwrapped = _unwrap_quoted_rows(lines)
    unwrap, lines = unwrapped is not lines, unwrapped

    def score(d):                                                         # the most fields a row names (two or more: the
        rs = [r for r in csv.reader(lines[:HEADER_ROWS], delimiter=d) if len(r) > 1]     # BOM header), then the rows of
        n = max((len({_FIELD_OF.get(_hnorm(c)) for c in r if len(c) <= 80} - {None}) for r in rs), default=0)   # the
        ws = [len(r) for r in rs[:30]]                                    # commonest width above 1: most first lines may
        common = max(set(ws), key=ws.count, default=0)                    # be notes, with commas of their own
        return (n if n > 1 else 0, ws.count(common), common)

    try:
        bar = any(_MARKDOWN_RULE.fullmatch(ln) and len(map_headers(above.strip().split("|"))) > 1   # a BOM header above a
                  for above, ln in zip(lines, lines[1:]))                 # '|---|' rule: the commas are the text's
        delim = "|" if bar else max(DELIMS, key=score)
        rows, starts, rd, prev = [], [], csv.reader(lines, delimiter=delim), 0
        for r in rd:
            starts.append(prev)                                           # first physical line of the row
            prev = rd.line_num
            rows.append(r)
        if rows and ("".join(lines) if unwrap else text).count('"') % 2 and any("\n" in c or "\r" in c for c in rows[-1]):   # a quote never closed:
            k = starts[-1]                                                                  # it ran to EOF
            print(f"  warning: {Path(p).name}: row {k + 1}: a double quote is never closed; the rows after it are read "
                  "line by line (check that row)", file=sys.stderr)
            rows = rows[:-1] + list(csv.reader([lines[k].replace('"', "")], delimiter=delim)) \
                + list(csv.reader(lines[k + 1:], delimiter=delim))
    except csv.Error as e:                                                # not a ValueError: would be an 'internal error'
        raise ValueError(f"{p}: not a readable CSV ({e})") from e
    width = max(len(r) for r in rows)
    if bar:                                                               # '`LM358DR`', '**10k**': Markdown's marks
        rows = [[re.sub(r"`|\*\*", "", c) for c in r] for r in rows]
    rows = [[_one_line(c) for c in r] for r in rows]                                                 # 'RES 10k
    df = pd.DataFrame([r + [""] * (width - len(r)) for r in rows], dtype=str)                         # <newline>0603'
    df.attrs["text"] = True                                               # cells past the header are an unquoted comma
    df.attrs["delimiter"] = delim
    df.attrs["garbled"] = garbled
    df.attrs["unwrapped"] = unwrap                                        # each row's first field lost its quotes
    if widths is not None:
        widths[:] = [len(r) for r in rows]                                # before padding: 'Footprint,' declares a column
    return df


_LINE_BREAKS = re.compile(r"[\r\n\u2028\u2029\x85\x0b\x0c\x1c-\x1e]+")


def _one_line(cell):
    """A cell's line breaks, with the blanks around them, as one space each. What re.sub(r"\\s*[breaks]+\\s*", " ")
    gives, in time that grows with the cell's length and not its square (a cell of 80,000 blanks took a minute)."""
    parts = _LINE_BREAKS.split(cell)
    if len(parts) == 1:
        return cell
    mid = [m for m in (x.strip() for x in parts[1:-1]) if m]
    return " ".join([parts[0].rstrip(), *mid, parts[-1].lstrip()])


_ONE_QUOTED_CELL = re.compile(r'\s*"(?:[^"]|"")*"\s*')


def _unwrap_quoted_rows(lines):
    """A CSV whose every row was saved as one quoted cell ('"Reference,""Qty"",""Value""'): a KiCad BOM pasted into
    one spreadsheet column and saved again (2026-11-25 real BOM). -> the rows inside the cells; any other file is
    returned as it is. Only when every row is one cell that starts with a quote and holds a comma, semicolon or tab."""
    try:
        rows = list(csv.reader(lines))
    except csv.Error:
        return lines
    if len(rows) < 2 or not all(len(r) == 1 and re.search(r"[,;\t]", r[0]) for r in rows) or \
            not all(_ONE_QUOTED_CELL.fullmatch(ln) for ln in lines):   # not '"Reference";"Value"' (a ';' file with
        return lines                                                   # every cell quoted)
    return [r[0] + "\n" for r in rows]


_FIXED_HEADER = re.compile(r"(?:Part|Qty)[ ]+Value[ ]+(?:Device|Package)\b.*")   # EAGLE: 'Part  Value  Device ...'


def _fixed_width_rows(text):
    """Rows of a BOM laid out in space-padded columns with no delimiter (EAGLE's 'Export > Partlist' and 'Export >
    Values' text: 'Part  Value  Device  Package  Library  Sheet' or 'Qty Value Device Package Parts Description'),
    cut at the header words' columns; None for any other text. A cell may hold spaces ('C1, C2, C5', 'Chip
    Capacitor'), so the header's column starts are used, not whitespace. The cut is used only when the rows fit
    it: every column start falls on a space or the row's end in at least 90% of the data rows."""
    lines = text.splitlines()
    k = next((i for i, ln in enumerate(lines[:60]) if _FIXED_HEADER.fullmatch(ln.strip())), None)
    if k is None or any(d in lines[k] for d in (",", ";", "|", "\t")):   # a delimited file (TSV too): not padded
        return None
    lines = [ln.expandtabs(8) for ln in lines]
    head = lines[k]
    starts = [m.start() for m in re.finditer(r"\S+", head)]
    data = [ln for ln in lines[k + 1:] if ln.strip() and not re.fullmatch(r"[\s\-=_]+", ln)]
    if not data:
        return None
    if not all(all(s >= len(ln) or ln[s - 1] == " " for s in starts[1:]) for ln in data):
        return None                                       # one row off the columns: not cut (it would be mis-read)

    def cut(ln):
        return [ln[a:b].strip() for a, b in zip(starts, starts[1:] + [None])]
    top = cut(head)
    if top[0] == "Part":                                  # EAGLE's Partlist: 'Part' is the designator, whatever it
        top[0] = "Designator"                             # holds (R1, but also BATT, +5V, /RST for named parts)
    top = ["EAGLE " + h if h in ("Library", "Sheet") else h for h in top]   # EAGLE's library name is no LibRef
    return [top] + [cut(ln) for ln in data]


def clean_part_number(s):
    """A part number as typed into a datasheet or a web page, made plain: fullwidth letters (ＬＭ358) to ASCII,
    en/em dashes and minus signs to '-', no zero-width marks, no-break spaces as spaces."""
    s = unicodedata.normalize("NFKC", str(s or "")).replace("\u03bc", "\u00b5")    # NFKC turns the micro sign into mu
    s = re.sub("[\u2010-\u2015\u2212\ufe58\ufe63\uff0d]", "-", s)
    s = re.sub("[\u200b-\u200d\u2060\ufeff]", "", s)
    return re.sub(r"\s+", " ", s).strip()


REF_PREFIX = re.compile(r"(?:(?:R|RN|RV|RT|C|CP|L|FB|D|LED|Z|Q|U|IC|OK|J|P|CN|SV|SJ|X|K|Y|F|SW|S|T|TP|BT|B|G|M|H|JP|E|"
                        r"VR|LS|ANT|MP|FID|FRAME)\d{1,4}[A-Z]?|[A-Z]{1,5}\$\d{1,4})")   # EAGLE: U$1 (no prefix set)


def _is_refs(cell):
    """The cell is a list of reference designators ('R1', 'C1, C4')."""
    ts = [t for t in re.split(r"[\s,;]+", str(cell).upper()) if t]
    return bool(ts) and all(REF_PREFIX.fullmatch(t) for t in ts)


def _texts(df, headers, h):
    """The filled cells of the column headed h."""
    return [str(x).strip() for x in df.iloc[:, headers.index(h)] if str(x).strip()]


def _by_contents(df, headers, mapping, columns=None):
    """The mapping with a better column where the headers alone chose a wrong one of two that fit (code audit
    2026-12-21, BOM-7: DigiKey's cart export has 'Customer Reference', empty, before 'Reference Designator'). The
    designator leaves a column with no designator in it for one that fits and holds them, a part number that was only
    guessed from its header ('Part Name') a column most of whose cells are none, every other field an empty column. A
    column headed MPN stays whatever it holds: the BOM says there which maker's numbers are known. So does one whose
    header names the maker ('Mfg PN', 'Maker Part Number') while any cell of it is a part number (review 2026-12-22:
    'MMBT3904LT1G' there lost to the 'MMBT3904' of 'Part Name' because the resistors above had '-'), and one named in
    [bom.columns]; and an empty Manufacturer never becomes the Vendor, nor an empty Description the Notes."""
    looks = {"designator": _is_refs, "mpn": lambda c: not no_part_number(c) and not _not_a_part_number(c)}
    fixed = {_norm(w) for ws in (columns or {}).values() for w in ([ws] if isinstance(ws, str) else ws)}
    second = {headers[j] for j, _ in _alternate_mpns(headers, {f: headers.index(h) for f, h in mapping.items()})}
    fits = {}
    for sc, f, h in _header_scores(headers):
        if sc >= HEADER_FITS and h not in second and (f, _hnorm(h)) not in _LAST_RESORT:   # (second: read by line)
            fits.setdefault(f, []).append(h)

    def good(f, h, least=0.5):                                    # the cells that are what the field holds, if enough are
        cells = _texts(df, headers, h)
        n = sum(map(looks[f], cells)) if f in looks else len(cells)
        return n if n >= least * len(cells) else 0
    out = dict(mapping)
    for f, h in mapping.items():
        if _norm(h) in fixed or good(f, h, 0 if f == "designator" else 0.5) or \
                f == "mpn" and (_hnorm(h) in FIELDS["mpn"] or not _texts(df, headers, h)
                                or _MAKER_WORD.search(_hnorm(h)) and good(f, h, 0)):
            continue
        best = max((x for x in fits.get(f, ()) if x not in out.values()), key=lambda x: good(f, x), default=None)
        if best is not None and good(f, best):
            out[f] = best
    return out


_SIDE = re.compile(r"\b(?:top|bottom|bot|front|back)\b")


def _other_side(headers, h):
    """The index of the column with the designators of the board's other side ('Top Designator' and 'Bottom
    Designator' in JLCPCB's BOM tool, 'topDesignator' / 'bottomDesignator'), else None."""
    name = _hnorm(_camel_header(h))
    if not _SIDE.search(name):
        return None
    return next((j for j, x in enumerate(headers) for n in [_hnorm(_camel_header(x))]
                 if n != name and _SIDE.search(n) and _SIDE.sub("", n) == _SIDE.sub("", name)), None)


def _holds_designators(headers, cells):
    """The cells of a 'Part' column are designators: four of five read so, or the headers are EAGLE's own (Part, Value,
    Device, Package), whose Part is the designator whatever it is called ('JTAG', 'SUPPLY9')."""
    eagle = {"part", "value", "device", "package"} <= {_hnorm(x) for x in headers}
    return bool(cells) and (eagle or sum(map(_is_refs, cells)) >= 0.8 * len(cells))


def _part_is_designators(df, headers, mapping, columns=None):
    """True when the column read as the MPN is headed just 'Part' and holds reference designators (EAGLE's BOM:
    Part / Value / Device / Package, where Part is R1, C1, U1) and nothing else was read as the designator. A 'Part'
    column of real part numbers (LM358, BC847) does not fit: their letters are no designator prefix."""
    h = mapping.get("mpn")
    if not h or "designator" in mapping or _hnorm(h) not in ("part", "parts") or \
            any(_norm(w) == _norm(h) for ws in (columns or {}).values() for w in ([ws] if isinstance(ws, str) else ws)):
        return False
    return _holds_designators(headers, _texts(df, headers, h))


def _part_is_symbols(df, headers, mapping, columns=None):
    """True when the column read as the MPN is headed just 'Part' and holds the names of schematic symbols (KiBoM, the
    KiCad BOM script: C, R, D_Zener, Polyfuse, and AOZ1280CI on a line whose Value is another maker's ME3121AM6G): two
    cells and a quarter of all are the name of a generic symbol (a purchasing list writes 'LED' once), and every other
    column that can be the MPN lost already (map_headers). Such a column is the library reference of every line."""
    h = mapping.get("mpn")
    if not h or _hnorm(h) != "part" or \
            any(_norm(w) == _norm(h) for ws in (columns or {}).values() for w in ([ws] if isinstance(ws, str) else ws)):
        return False
    cells = _texts(df, headers, h)
    return sum(no_part_number(c) == GENERIC_SYMBOL_NAME for c in cells) >= max(2, 0.25 * len(cells))


def _code_fits(number, line):
    """A resistor's or capacitor's order number whose maker's code gives the value of the line and the size of its
    footprint ('RC0603FR-0722KL' on a 22k 0603): the line's part number, not a schematic symbol's name."""
    from . import mpn_decode as MD, stdparts as SP
    code, value = MD.decode(number), str(line.get("value") or "")
    return bool(code) and set(_part_kinds(line.get("designator", "")).values()) == {code["kind"][0]} \
        and parse_value(value) is not None and not _values_differ(value, MD.value_text(code)) \
        and SP.chip_size(str(line.get("footprint") or ""), strict=True) in (None, code["size"])


def _number_in_value(line):
    """In place: the order number that is a resistor's or capacitor's whole Value cell ('CL05B104KO5NNNC') or stands beside
    the value in it ('0.1uF - CC0805KRX7R9BB104') is the part number of a line that has none, when the maker's code gives
    the line's value and size (_code_fits) and the rest of the cell is a plain part's. -> the note to say it with, or ''."""
    from . import mpn_decode as MD, stdparts as SP
    text = str(line.get("value") or "").strip()
    kind = "".join(set(_part_kinds(line.get("designator", "")).values()))
    found = [text] if MD.decode(text) else [p[0] for p in SP.embedded_parts(text, kind)[0]]
    code = MD.decode(found[0]) if len(found) == 1 else None
    if not code:
        return ""
    rest = re.sub(r"\(\s*\)", " ", text.replace(found[0], " ")).strip(" -,;:/|")
    value = rest or MD.value_text(code)
    if SP.unread_words(rest, kind) or not _code_fits(found[0], {**line, "value": value}):
        return ""
    line.update(mpn=found[0], value=value)
    return f"the Value cell holds the part number {found[0]}: used as the part number, the value is {value}"


# Designators whose Value says something else than the part's number: what a resistor or capacitor is worth, what is plugged
# into a connector or a socket ('J5 | BMP280' is a header for that module, XU1), a test point's net, a hole's screw, a holder's battery
_VALUE_NAMES_NO_PART = frozenset("R C J P JP CN CON CONN XP XS XU XIC TP H MH MP FID BT BAT".split())
_JEDEC = re.compile(r"(?i)[1-6]N\d{3,4}[A-Z]{0,3}(?:-[A-Z\d-]+)?")       # '1N4148W-7-F', '2n7002'
_NUMBER_WORD = re.compile(r"[A-Za-z0-9](?:[-A-Za-z0-9./#+]*[A-Za-z0-9+])?(?:,\d{3})?")   # one word ('BAT54S,215' is Nexperia's)
_LEFT_OPEN = re.compile(r"(?<=[^a-z])x+(?![a-z])|xx+|X{3,}|XX$")          # 'STM32G474RBTx', 'XC6206PxxxMR': an x for what is not said
_KIND_PIECE = re.compile(                                                 # a piece that is a word: the cell describes the part
    r"(?i)leds?|diodes?|zener|schottky|tvs|mosfets?|[np]mos|[np]?fet|transistor|npn|pnp|bjt|igbt|triac|crystal|xtal|osc|resonator|"
    r"ldo|buck|boost|opamp|mcu|cpu|flash|eeprom|sensor|module|board|switch|button|relay|fuse|buzzer|antenna|header|hdr|conn|socket|"
    r"jack|plug|display|oled|lcd|tft|motor|servo|pins?|pads?|smd|smt|tht|red|green|blue|white|yellow|orange|amber|rgbw?|[sd]p[sd]t\w*|[a-z]{7,}|"
    r"C\d{5,9}|(?:tp|jp|rj|cn|vr|ls|fb|sw|led|zd|dz|ldo|usb|ic|dip|tvs|key|btn|osc)\d{1,3}|typec\d+p|(?:ntc|ptc|mov)\d+(?:[kmr]\d*|m?[av])?|"
    r"dn[pfi]|(?-i:[A-Z]?[a-z]{3,})")
_WORTH_PIECE = re.compile(                                                # ... or that gives a rating, a frequency or a measurement
    r"(?i)\d+(?:[.,]\d+)?(?:[kMG]?Hz|[mk]?[VW]|[mk]A|\d?A|mA?h|mm|mil|ohm)|\d+(?:[.,]\d+)?(?:x\d+(?:[.,]\d+)?){1,2}(?:mm)?|"
    r"[A-DW]?\d{1,4}[kM]\d{0,2}|\d{1,2}V\d{1,2}")
_VALUE_WITH_UNIT = re.compile(                                            # '100P', '10uF25V', '32kHz768', 'ASDMB-16MHz'
    r"\d+(?:\.\d+)?[A-Za-z]{1,2}|\d[\d.]*(?:mu|[pnu\u00b5m])[FH].*|\d.*[Hh]z.*|.*\d(?:[kMG]?[Hh][Zz]|m[AWVm]|m?Ah|[npu\u00b5m][HF])")


def value_number(text):
    """(number, "") when a Value cell is a part's number written in full: 'STM32F103C8T6', 'AMS1117-3.3', '1N4148W',
    'BAT54S,215'. Else ("", why), why being "open" for a number with an x in the place of what is not said, as KiCad names
    its symbols ('STM32G474RBTx', 'XC6206PxxxMR': another x is another voltage), and "" for every other text. No number: two
    words, a library's name for a symbol (an underscore: 'LM7805_TO220'), a value, a rating, a size, a package, a frequency, a
    word for a kind of part or a colour, and any text with nothing else in it ('RED-0603', 'ZD5V1', 'LDO3V3',
    'DISPLAY-128X64'). What is left must have a letter and two digits, or one digit in a code of capitals ('LIS3DH')."""
    from . import stdparts as SP
    from .altium_project import is_vault_id
    v = clean_part_number(text)
    if _JEDEC.fullmatch(v):
        return v, ""
    if not (4 <= len(v) <= 60 and _NUMBER_WORD.fullmatch(v)) or re.search(r"(?:/[A-Z](?![A-Za-z0-9])){2}", v) \
            or parse_value(v) is not None or _VALUE_WITH_UNIT.fullmatch(v) or no_part_number(v) or is_vault_id(v) \
            or _RAIL_WORD.fullmatch(v) or _not_a_part_number(v) or re.search(r"[a-z]{5}", re.sub(r"(?i)^AT(?:X?MEGA|TINY)", "", v)):
        return "", ""                                         # ('Version1.1', 'ComputeModule5'; but Microchip's 'Atmega32u4')
    if _LEFT_OPEN.search(v):
        return "", "open" if re.search(r"[A-Z]", v) and re.search(r"\d", v) and not re.search(r"\dx\d", v) else ""
    pieces = [x for x in re.split(r"[-/+]+|[.,](?!\d)|(?<!\d)[.,]", v.split("#")[0]) if x]
    if any(_KIND_PIECE.fullmatch(x) for x in pieces):
        return "", ""
    worth = [bool(_WORTH_PIECE.fullmatch(x) or _VALUE_ONLY.fullmatch(x) or _package_word(x) or SP.chip_size(x[:-1])
                  or no_part_number(x) in ("a chip size", "a body size", "the name of a package")) for x in pieces]
    for i in range(1, len(pieces) - 1):                       # Abracon's 'ABL-16.000MHZ-B2': its frequency is part of the number
        if re.fullmatch(r"(?i)\d+\.\d+[kM]Hz", pieces[i]) and not worth[i + 1]:
            worth[i] = False
    rest = "".join(re.sub(r"\d{1,2}V\d{1,2}|(?<=[A-Za-z])\d{1,2}(?:\.\d+)?V$", "", x) for x, w in zip(pieces, worth) if not w)
    digits, letters = (sum(map(f, rest)) for f in (str.isdigit, str.isalpha))
    if digits >= 2 and letters or digits == 1 and letters >= 4 and not rest[-1].isdigit() and not re.search(r"[a-z]{2}", rest) \
            or v.endswith("+") and re.search(r"\d", v):                   # ('AVA-183A+', 'LFCN-160+': Mini-Circuits)
        return v, ""
    return "", ""


# an order number of digits alone (makers of connectors, switches and fuses): '1757242', '5-104068-1', '10029449-111RLF'
_DIGITS_NUMBER = re.compile(r"(?<![\d.,-])(?=(?:-?\d){7})\d[\d-]*(?![,.]?\d)")


def number_in(value, refs=()):
    """Does a Value hold a part's number (value_number), alone or among other words: 'TMP117 0x48', 'LM317_TO-220',
    'TLV431BSN1T1G(SOT23-3)', 'STM32G071GBUx', 'Molex 15-24-4441'? Not 'D3', 'LOGO', '22uF25V', 'Conn_01x04': there is no
    datasheet to look for. refs: the line's designator letters ('1200805' on a resistor is 120 ohm in an 0805)."""
    text = str(value or "")
    return any(n or why == "open" for n, why in map(value_number, [value, *re.split(r"[\s_,;:()\[\]{}]+", text)])) \
        or not {"R", "C"} & set(refs) and bool(_DIGITS_NUMBER.search(text))


def _ref_letters(line):
    """The designator prefixes of a line, a place not numbered yet ('J?') too."""
    return set(re.findall(r"(?:^|[\s,;/&+])([A-Z]+)", str(line.get("designator") or "").upper()))


def _name_in_value(line, named=False):
    """The part number that is the Value of a line which gives none ('U3 | STM32F103C8T6 | LQFP-48'), or '': most lists of
    KiCad and JLCPCB have no other place for it, and no chip, diode or transistor of such a list was ever released (402 of 585
    real lists, code audit 2026-12-22). Not for a designator whose Value says something else (_VALUE_NAMES_NO_PART); a
    resistor's or capacitor's is read too when the rules name that column for the part numbers (named)."""
    refs = _ref_letters(line)
    return "" if refs & _VALUE_NAMES_NO_PART and not (named and refs & {"R", "C"}) else value_number(line.get("value"))[0]


def _value_only(line):
    """Whether the cell of a column that is the Value and the part number at once ([bom.columns] mpn = "Value") is the Value
    alone: on a resistor, a capacitor (_name_in_value reads its number) or a test point, a hole or a fiducial, and a cell
    that is a value, words or a symbol's name, or a number with an open x."""
    v = str(line.get("value") or "").strip()
    digits = re.fullmatch(r"(?=(?:\D*\d){6})\d+(?:[-.]\d+)*", v)       # ('1734261-1', '744043100')
    return bool(_ref_letters(line) & {"R", "C", "TP", "H", "MH", "MP", "FID"} or re.search(r"\s", v) or no_part_number(v)
                or _not_a_part_number(v) or parse_value(v) is not None and not digits or _VALUE_WITH_UNIT.fullmatch(v) or value_number(v)[1])


def _says_no_more(own, other):
    """Whether a number in another column of the line says no more than its own: the same with Mouser's digits before it
    ('863-MBR0520LT1G'), the beginning of it ('AP2204K-5.0' of 'AP2204K-5.0TRG1'), or the same part packed another way."""
    from .mpn_decode import part_relation
    a, b = own.upper(), re.sub(r"^\d{2,3}-(?=[A-Z\d]{4})", "", other.upper())
    return a.startswith(b) and not a[len(b):][:1].isdigit() or part_relation(a, b) == "same"


def _part_designator_column(df, headers, mapping, columns=None):
    """The header of an unread column headed just 'Part' / 'Parts' whose cells are reference designators, when no
    column was read as the designator (EAGLE's CSV BOM puts 'Part' first and the maker part number in its own
    column); None otherwise."""
    used = set(mapping.values())
    if "device" not in {_hnorm(x) for x in headers} or columns:      # EAGLE's own columns: Part, Value, Device
        return None                                                   # (a 'Part' of S8050, MP1584 elsewhere is MPNs)
    for j, h in enumerate(headers):
        if h in used or _hnorm(h) not in ("part", "parts") or headers.index(h) != j:
            continue
        if _holds_designators(headers, _texts(df, headers, h)):
            return h
    return None


def _designation_column(df, headers, mapping):
    """The header 'Designation' when its cells are the parts' values ('100nF', 'STM32F103C8T6'): the PCB editor of KiCad
    writes its BOM so (Id; Designator; Footprint; Quantity; Designation; Supplier and ref). Only with a column of
    designators and no Value or Comment column, and only by its cells: two of three are a value or a name of up to three
    words, and few are designators (in other files a sentence, or where the part sits). Else None. French 'Désignation'
    is a description and is not looked at."""
    if "value" in mapping or "designator" not in mapping:
        return None
    h = next((h for h in headers if _hnorm(h) == "designation" and h not in mapping.values()), None)
    if h is None:
        return None

    vals, des = _texts(df, headers, h), _texts(df, headers, mapping["designator"])
    named = sum(parse_value(c) is not None or len(c.split()) <= 3 for c in vals)
    return h if vals and 3 * named >= 2 * len(vals) and sum(map(_is_refs, vals)) < 0.2 * len(vals) \
        and sum(map(_is_refs, des)) >= 0.5 * len(des) else None


def _description_column(df, headers, mapping, columns=None):
    """The header 'Désignation' of a French list, its description, when another column holds the values ('Valeur') and its cells are
    no designators; it goes before the remarks, which stand in for a missing description. None when there is no such column."""
    if columns or "value" not in mapping or _hnorm(mapping.get("description", "notes")) != "notes":
        return None
    h = next((h for h in headers if _fold(h) == "designation" and h not in mapping.values()), None)
    return h if h and (cells := _texts(df, headers, h)) and sum(map(_is_refs, cells)) < 0.2 * len(cells) else None


def _value_column_by_content(df, headers, mapping, columns=None):
    """The header of an unread column that holds the values of the board's resistors, capacitors and coils, when no header
    said Value or Comment: 'Name' in EasyEDA's own export, 'Resistance', 'Item', 'Type'. Only by its cells: two of three on
    an R, C or L line are a value of that very kind (10k on R1, 100nF on C1). None with [bom] columns set."""
    if columns or "value" in mapping or "designator" not in mapping:
        return None
    dj, best, best_n = headers.index(mapping["designator"]), None, 0
    for j, h in enumerate(headers):
        if h in mapping.values() or headers.index(h) != j or _ALTERNATE_HEADER.search(_fold(_camel_header(h))):
            continue
        rows = [(re.match(r"[A-Z]*", str(df.iloc[i, dj]).strip().upper())[0], str(df.iloc[i, j]).strip()) for i in range(len(df))]
        said = [(d, _value_class(c)) for d, c in rows if c and d in ("R", "C", "L")]
        good = sum(a == b for a, b in said)
        if good > best_n and 3 * good >= 2 * len(said):
            best, best_n = h, good
    return best


# Headers a designator list is found under when no header says 'Designator'. Strong: the header itself means "where on
# the board" (Mouser/Digi-Key 'Customer #' / 'Customer Reference', OrCAD 'Component Name', 'Identifier', 'symbol').
# Weak: 'Part' / 'Name' / 'Item' / a blank header, which just as often hold short part numbers (D882, M7), so their cells
# must also read like a board's designator list (R1 beside R2, or 'C1, C4' in one cell).
_REF_HEADERS_STRONG = {"customer", "customer no", "customer reference", "customer ref", "cust ref", "customer part", "component name",
                       "component", "components", "identifier", "symbol", "symbols", "label", "labels", "position",
                       "positions", "ref no", "ref number", "reference number", "reference designator",
                       "reference designators", "part reference", "part references", "part ref", "location on board",
                       "bauteil", "bauteile", "bauelement", "bauelemente", "composant", "composants", "componente", "componentes",
                       "componenti"}                              # (or the part's name: only its cells tell)
_REF_HEADERS_WEAK = {"", "part", "parts", "name", "names", "item", "items", "id", "loc"}
_VALUE_CLASS = {"R": "R", "F": "C", "H": "L"}


def _value_class(v):
    """'R' / 'C' / 'L' when a Value cell says by its unit what the part is (10k, 4k7, 22R -> R; 100nF, 100n -> C;
    10uH -> L), else None."""
    v = str(v or "").strip()
    if not v:
        return None
    _, unit = parse_value(v, with_unit=True)
    if unit in _VALUE_CLASS:
        return _VALUE_CLASS[unit]
    if re.fullmatch(r"\d+(?:[.,]\d+)?\s*[kKM]\d*", v):
        return "R"
    if re.fullmatch(r"\d+(?:[.,]\d+)?\s*[pnuµ]\d*", v):
        return "C"
    return None


def _designator_column_by_content(df, headers, mapping, columns=None):
    """The header of a column whose cells are reference designators, when no header said 'Designator': Mouser carts
    ('Part'), Digi-Key / Mouser lists ('Customer #'), OrCAD ('Component Name'), home-made sheets ('symbol', 'Name',
    'Identifier'). The designator decides the part's class (R, C, L) downstream, so a look-alike column (a stock
    'Location' C3, a 'Model' of D882 / M7) must not be taken: only a column under a header from the lists above, read as
    nothing or as the LibRef; at least 80% of its cells designator lists, nearly all different (not a revision 'R01' on
    every row), designator-sized numbers (not S8050 / LCSC C2040); and at most one row in ten whose R / C / L designator
    disagrees with the unit of its Value (C3 = 10k). None when nothing fits or [bom] columns are set (the user's mapping wins)."""
    if columns:
        return None
    used = {h for f, h in mapping.items() if f != "libref"}
    vj = headers.index(mapping["value"]) if "value" in mapping else None
    best, best_n = None, 0
    for j, h in enumerate(headers):
        nh = _hnorm(h)
        strong = nh in _REF_HEADERS_STRONG
        if h in used or headers.index(h) != j or not (strong or nh in _REF_HEADERS_WEAK) or \
                REF_PREFIX.fullmatch(str(h).strip().upper()):
            continue
        rows = [(str(df.iloc[i, j]).strip(), str(df.iloc[i, vj]).strip() if vj is not None else "")
                for i in range(len(df)) if str(df.iloc[i, j]).strip()]
        cells = [c for c, _ in rows]
        if len(cells) < 2:
            continue
        split = [[t for t in re.split(r"[\s,;]+", c.upper()) if t] for c in cells]
        refs = [ts for ts in split if ts and all(REF_PREFIX.fullmatch(t) for t in ts)]
        nums = [m.group(1) for ts in split for t in ts for m in [re.search(r"(\d+)[A-Z]?$", t)] if m]
        if len(refs) < 0.8 * len(cells) or len(set(cells)) < 0.8 * len(cells) or not nums:
            continue
        if sum(n.startswith("0") for n in nums) > 0.2 * len(nums) or sum(len(n) >= 4 for n in nums) >= 0.5 * len(nums):
            continue                                                  # R01 / C001 codes, S8050 / C2040 part numbers
        if not strong:                                                # a list in one cell, or R1 near R2
            near = {}
            for ts in refs:
                for t in ts:
                    m = re.fullmatch(r"([A-Z$]+?)(\d{1,18})[A-Z]?", t)
                    if m:
                        near.setdefault(m.group(1), []).append(int(m.group(2)))
            if not (any(len(ts) > 1 for ts in refs) or
                    any(b - a <= 3 for ns in near.values() for a, b in zip(sorted(ns), sorted(ns)[1:]))):
                continue
        kinds = [(first.group(0), want) for c, v in rows for first, want in [(re.match(r"[A-Z]+", c.upper()), _value_class(v))]
                 if want and first and first.group(0) in ("R", "C", "L")]
        if 10 * sum(a != b for a, b in kinds) > len(kinds):               # 'C3' on a 10k line: a shelf label, not C3 (one in
            continue                                                      # ten is a slip in a Value: 'L3 1uF', a04868de17)
        if len(refs) > best_n:
            best, best_n = h, len(refs)
    return best


def apply_columns(mapping, headers, columns):
    """Rules' [bom] columns (field -> your header, or a list of headers: the first one in this BOM is used) win over
    the fuzzy guess; headers not in this BOM are ignored."""
    for f, want in (columns or {}).items():
        wants = [want] if isinstance(want, str) else list(want)
        h = next((h for w in wants for h in headers if _norm(h) == _norm(w)), None)
        if h is not None:                       # (mpn = "Value": that column holds the part numbers too, and stays the Value;
            twin = {"mpn": "value", "value": "mpn"}.get(f)                     # so does one the rules name for both)
            both = mapping.get(twin) == h and (columns.get(twin) == want or f == "mpn" and "value" not in columns)
            mapping = {k: v for k, v in mapping.items() if v != h or both and k == twin}
            mapping[f] = h
    return mapping


class NotABom(ValueError):
    """The file given as a BOM is not one (a plan.json, a file with no BOM header): expected bad input, so the CLI
    prints this line and its hint and exits 2 (cliutil.friendly), not an 'internal error'."""
    plain_error = True

    def __init__(self, msg, hint="give the BOM: a CSV / TSV / XLSX with a header row, a .kicad_sch or an Altium .PrjPcb"):
        super().__init__(msg)
        self.hint = hint


def _json_not_bom(p):
    """A .json given as a BOM: say what it is (an ecadlib library plan names the commands that take one)."""
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if isinstance(data, list) and data and all(isinstance(i, dict) and "name" in i and "status" in i for i in data):
        return NotABom(f"{p}: this is a library plan (plan.json), not a BOM",
                       "this command takes the BOM the plan was made from; the plan itself goes to `ecadlib altium365 "
                       "push`, `release-check`, `kicad-export`, `dblib-sync` or `altium-pkg`")
    return NotABom(f"{p}: a .json file is not a BOM")


def not_the_persons(path):
    """Where the links of the BOM at `path` come from when the person did not choose them, else "": one an assistant
    uploaded (Workspace.save_upload over MCP), or a table ecadlib wrote in its workspace (export-parts: an assistant's
    and a part search's links are in it too). Its table of the person's own Altium project is theirs (project_bom).
    casefold: a Mac opens reports/x.csv as REPORTS/X.CSV too."""
    from . import ds_assistant as DA
    p = Path(path).resolve()
    if DA.assistant_bom(p):                    # (its mark: ds_assistant.mark_bom)
        return DA.BOM_LINK
    ws = next((d for d in p.parents if (d / "uploads").is_dir() and (d / "altium_models").is_dir()), p.parent)
    top, name = p.relative_to(ws).parts[0].casefold(), p.stem.casefold()
    project = top == "reports" and name.startswith("project_")
    return "BOM (a table ecadlib wrote)" if re.fullmatch(FOLDERS, top) and not project else ""


def _whose_links(read):
    """read_bom, every line of a BOM whose links are not the person's own choice saying so in datasheet_from
    (datasheet.datasheet_urls, OWN_LINK)."""
    @functools.wraps(read)
    def lines_of(path, *args, **kw):
        lines, mapping = read(path, *args, **kw)
        whose = not_the_persons(path)
        for ln in lines if whose else ():
            ln["datasheet_from"] = whose
        return lines, mapping
    return lines_of


@_whose_links
def read_bom(path, columns=None, rules=None, root=None):
    """(lines, mapping) of a BOM file, a KiCad schematic / netlist or an Altium project (_read_bom), every line
    checked by the same rules (_check_rows) and its fields within the cell caps (cap_lines) whatever read them, and no
    Value that only repeats a designator."""
    from .stdparts import drop_own_designators
    lines, mapping = _read_bom(path, columns, rules, root)
    return drop_own_designators(clean_marks(cap_lines(lines))), mapping


def _read_bom(path, columns=None, rules=None, root=None):
    """columns: the rules' [bom] columns ({field: header}), applied over the fuzzy header match. rules: for an Altium
    project, the house parameter names to read the MPN / manufacturer from (default: ecadlib.toml found from the project).
    root: a KiCad schematic's sub-sheets and an Altium project's documents must be inside this folder (servers pass
    their workspace); None follows them wherever the project says."""
    p = Path(path)
    if p.suffix.lower() in (".prjpcb", ".schdoc", ".bomdoc"):     # Altium project: BOM straight from the schematics
        import os
        from . import rules as RU
        from .altium_project import bom_lines
        return _reader_rows(p, *bom_lines(p, variant=os.environ.get("ECADLIB_VARIANT") or None,
                                          rules=RU.resolve(rules, p.parent), root=root, columns=columns))
    if p.suffix.lower() == ".kicad_sch" or (p.suffix.lower() in (".xml", ".net") and _BI().is_kicad_netlist(p)) \
            or (p.suffix.lower() == ".sch" and _BI().is_kicad5_sch(p)):      # KiCad 5: its own "save in KiCad 6+" message
        bi = _BI()                                                # KiCad schematic / netlist: no header guessing
        return _reader_rows(p, *(bi.read_kicad_sch(p, columns, root) if p.suffix.lower() in (".kicad_sch", ".sch")
                                 else bi.read_kicad_netlist(p, columns)))
    if p.suffix.lower() in (".kicad_pro", ".kicad_pcb", ".kicad_prl"):   # a KiCad project: its root schematic
        sch = p.with_suffix(".kicad_sch")
        if sch.is_file():
            return _reader_rows(sch, *_BI().read_kicad_sch(sch, columns, root))
        raise ValueError(f"{p}: a KiCad {p.suffix} file is not a BOM and {sch.name} is not next to it; "
                         "give the project's .kicad_sch (or a BOM export)")
    if p.suffix.lower() == ".json":
        raise _json_not_bom(p)
    widths = []                                                   # a CSV's cells per row, before padding
    raw = _read_excel(p, columns, widths, shown=True) if p.suffix.lower() in (".xlsx", ".xlsm", ".xls") else _read_csv(p, widths)
    text_src = bool(raw.attrs.get("text"))
    raw = raw.fillna("")
    shown = {} if text_src else _take_shown(raw)                 # numbers whose Excel format shows a unit (B3)
    long_cells = {}                                               # C4: cells too long to be read, by row
    _blank_long_cells(raw, {j: CELL_MAX_ANY for j in range(raw.shape[1])}, long_cells)
    if raw.empty or not raw.astype(str).apply(lambda c: c.str.strip()).ne("").any().any():
        raise ValueError(f"{p}: the BOM file is empty")
    marked = _markdown_tables(raw, widths)
    hdr_row = next((i for i, k in marked if _gives_parts(raw.iloc[i + 2:k], raw.iloc[i], columns)), None)
    if hdr_row is None:
        hdr_row = header_row(raw, columns)                        # the header may not be row 0
    headers = [str(h).strip() for h in raw.iloc[hdr_row]]
    two = _two_row_header(headers, list(raw.iloc[hdr_row + 1]) if hdr_row + 1 < len(raw) else [], columns)
    if two:                                                       # 'Manufacturer' merged over 'Name | Part Number'
        headers = two
    mapping = apply_columns(map_headers(headers), headers, columns)
    if not {"designator", "mpn", "value"} & mapping.keys():
        raise NotABom(f"{p}: no BOM header found in the first {HEADER_ROWS} rows "
                      "(need a Designator, MPN or Value/Comment column)",
                      ("the file is not UTF-8 and its text looks garbled (Chinese, Japanese or Cyrillic?): save it as "
                       "'CSV UTF-8' and run again; or " if raw.attrs.get("garbled") else "") + "name a column MPN (or Manufacturer Part Number), Designator or Value; or map your headers in "
                      'ecadlib.toml, e.g. [bom.columns] mpn = "Part No"')
    lines, all_fields, tables = [], {}, list(_tables(p, raw, hdr_row, marked, columns))
    aside = [(i, [str(c).strip() for c in raw.iloc[i]]) for i in range(len(raw)) if not any(at <= i < end for at, end in tables)]
    for at, end in tables:
        own = at == hdr_row
        got, fields = _read_table(p, raw, at, end, headers if own else [str(h).strip() for h in raw.iloc[at]], two if own else None,
                                  columns, widths, shown, long_cells, aside=aside)
        lines += got
        all_fields = {**all_fields, **fields} if own else {**fields, **all_fields}   # (the main table's header names)
    _tell_connectors(lines, aside)
    _warn_unmatched_columns(p, headers, columns)
    return lines, all_fields


def _read_table(p, raw, hdr_row, end, headers, two, columns, widths, shown, long_cells, aside=None):
    """(lines, mapping) of one table of a sheet: its header row, its rows up to end, its own columns."""
    df = raw.iloc[hdr_row + (2 if two else 1):end].copy()
    df.columns = headers
    mapping = _by_contents(df, headers, apply_columns(map_headers(headers), headers, columns), columns)
    symbol_part = None                                          # the column of KiBoM's 'Part', when there is one
    if _part_is_designators(df, headers, mapping, columns):
        mapping["designator"] = mapping.pop("mpn")              # EAGLE's 'Part' column: R1, C1, U1
    elif _part_is_symbols(df, headers, mapping, columns):       # KiBoM's 'Part': C, R, D_Zener, AOZ1280CI
        h = mapping.pop("mpn")
        mapping.setdefault("libref", h)
        symbol_part = headers.index(h)
    if "designator" not in mapping:                             # EAGLE's CSV: 'Part' (R1, C1) beside a real MPN column
        part = _part_designator_column(df, headers, mapping, columns)
        if part:
            mapping["designator"] = part
    if "designator" not in mapping:                             # designators under another header ('Customer #')
        found = _designator_column_by_content(df, headers, mapping, columns)
        if found:
            mapping = {f: h for f, h in mapping.items() if h != found}
            mapping["designator"] = found
    named = _designation_column(df, headers, mapping) or _value_column_by_content(df, headers, mapping, columns)
    if named:
        mapping["value"] = named
    says = _description_column(df, headers, mapping, columns)
    if says:
        mapping["description"] = says
    return _check_rows(p, raw, df, headers, mapping, widths, hdr_row, two, shown, long_cells, symbol_part=symbol_part,
                       columns=columns, aside=aside)


# a heading over a table of parts that are not the board's: said of them anywhere in it, or as its subject (outside the
# brackets: 'Locked LCSC (do not substitute without a decision)' is the board's own list)
_NOT_THESE = re.compile(r"(?i)\b(?:reject\w*|(?:do|must|should) ?n[o']t (?:be )?(?:use|order|fit|place|populate|install|mount|buy)\w*|don'?t use|"
                        r"not (?:used|fitted|populated|stuffed|installed|mounted|needed|required|recommended)|not (?:in|on|part of) (?:the |this )?"
                        r"(?:bom|board|pcb)|un(?:used|fitted|populated)|dn[pfi]|do-not-\w+|removed|deleted|discarded|excluded|obsolete)\b")
_OTHER_THAN_THESE = re.compile(r"(?i)\b(?:alternat\w*|alternativ\w*|substitut\w*|replacements?|equivalents?|second[- ]sources?|backup|"
                               r"previous|former|old|superseded|chang(?:es?|ed)|change ?log|history)\b")


MAX_TABLES = 500                        # tables of one file that are read, each by its own header (some 10 ms each)


def _markdown_tables(raw, widths):
    """[(header row, end)] of the tables of a Markdown text: a row above a '|---|' rule, down to the first line without
    a '|'. [] for any other sheet."""
    if raw.attrs.get("delimiter") != "|":
        return []
    rows = [[str(c).strip() for c in r] for r in raw.itertuples(index=False)]
    rule = [w > 1 and any(r) and all(re.fullmatch(r":?-{2,}:?", c) for c in r if c) for r, w in zip(rows, widths)]
    return [(i, next((k for k in range(i + 2, len(rows)) if widths[k] < 2 or k + 1 < len(rows) and rule[k + 1]), len(rows)))
            for i in range(len(rows) - 1) if rule[i + 1] and not rule[i] and widths[i] > 1]


def _tables(p, raw, hdr_row, marked, columns=None):
    """[(header row, end)] of the tables of a sheet that give parts, each to be read by its own header (review
    2026-12-22: the rows of a further table were read under the first one's header, 'R9 | 33k | 2' as Value 2, and the
    table 'Rejected auto-matches' of a Markdown file as parts). marked: a Markdown text's tables; in any other sheet a
    BOM header under the first one starts another table (a repeat of the same header does not). A further table is left
    out, and that is said, when its header or its cells name no parts (_gives_parts) or its heading says they are not
    the board's."""
    rows = [[str(c).strip() for c in r] for r in raw.itertuples(index=False)]
    if hdr_row not in [i for i, _ in marked]:
        marked, top = [], [_norm(c) for c in rows[hdr_row] if c]
    titles = _headings(rows, bool(marked))
    if not marked:
        heads = [hdr_row] + [i for i in range(hdr_row + 1, len(rows)) if _is_header(rows[i])
                             and (titles[i] or [_norm(c) for c in rows[i] if c] != top)]
    tables = marked or list(zip(heads, [*heads[1:], len(rows)]))
    if len(tables) > MAX_TABLES:
        raise ValueError(f"{p}: {len(tables)} tables in one file (more than {MAX_TABLES}): give the BOM's own table alone")
    out, no_parts, not_these = [], [], []
    for i, k in tables:
        title = titles[i] if len(tables) > 1 else ""
        if title:
            not_these.append((i, k, title))
        elif i == hdr_row or _gives_parts(raw.iloc[i + 1 + bool(marked):k], rows[i], columns):
            out.append((i, k))
        else:
            no_parts.append(" | ".join(c for c in rows[i] if c)[:50])
    if not out:                                               # nothing but such a table: it is what was given to read
        return [(i, k) for i, k, _ in not_these if i == hdr_row or _gives_parts(raw.iloc[i + 1 + bool(marked):k], rows[i], columns)]
    for i, k, title in not_these:
        print(f"  note: {p.name}: the table under {title[:60]!r} ({k - i - 1 - bool(marked)} rows) was not read: its heading "
              "says its parts are not the board's", file=sys.stderr)
    if no_parts:
        print(f"  note: {p.name}: {len(no_parts)} more table(s) name no parts and were not read: "
              + "; ".join(map(repr, no_parts[:3])) + (" ..." if len(no_parts) > 3 else ""), file=sys.stderr)
    return out


def _is_header(cells):
    """A row of a sheet is the header of a table: two of its cells (a quarter at least) are fields' own names, one the
    designator or the MPN, and none is a part's designator or a bare number. Real part rows hold such names too: 'RefDes' and
    'Value' as a symbol's blank attributes (212994967d), KiCad's 'REF**' and 'Val**', 'LibRef' (93b18f946a)."""
    cells = [c for c in cells if c]
    found = {_FIELD_OF.get(_hnorm(c)) for c in cells if len(c) <= 40 and not re.search(r"\d|\*\*", c)} - {None}
    return len(found) >= max(2, len(cells) / 4) and bool(found & {"designator", "mpn"}) and \
        not any(c.isdigit() or _is_refs(c) for c in cells)


def _headings(rows, markdown):
    """For every row the title over it that says a table there is not the board's ('Rejected', 'Not fitted',
    'Alternatives'), or '': in Markdown any '#' heading it stands under, else the one-cell row right above it."""
    over, title, out = [], "", []
    for r in rows:
        out.append(title)
        text = " ".join(c for c in r if c)
        m = re.match(r"(#+)\s", text)
        if not markdown:
            over = [(1, text)] if sum(map(bool, r)) == 1 else []
        elif m:
            over = [t for t in over if t[0] < len(m[1])] + [(len(m[1]), text.strip("# "))]
        else:
            continue
        title = next((t for _, t in over if _NOT_THESE.search(t) or _OTHER_THAN_THESE.search(re.sub(r"\([^)]*\)?", " ", t))), "")
    return out


def _gives_parts(df, headers, columns=None):
    """A table names parts of the board: two of its headers are fields' own names (_is_header), or it has a column of
    designators beside a value, part number, footprint or LCSC column, or one of part numbers or LCSC codes beside
    another field."""
    headers = [str(h).strip() for h in headers]
    m = apply_columns(map_headers(headers), headers, columns)
    share = lambda f, looks: (sum(map(looks, c)) / len(c) if (c := _texts(df, headers, m[f])) else 0) if f in m else 0
    numbers = share("mpn", lambda c: len(c) > 3 and not no_part_number(c) and not _not_a_part_number(c)) or \
        share("lcsc", lambda c: bool(_LCSC_CODE.fullmatch(c)))
    return _is_header(headers) or numbers > 0 and len(m) > 1 or \
        share("designator", _is_refs) >= 0.5 and bool(m.keys() & {"mpn", "value", "footprint", "lcsc"})


def _reader_rows(p, lines, mapping):
    """The lines a KiCad or Altium reader made, through the checks a sheet's rows get (_check_rows): each line is one
    row, its fields under the names the reader found them by, and what it read into no field (line['cells'], {field or
    parameter name: text}) the unread columns those would be in a CSV of the same parts. The reader's own keys
    (altium_*, a hold, a note) stay on the line.
    A part number field the checks read otherwise than it is typed ('311-10.0KHRCT-ND', 'A, B', '10uF') holds the
    line: on a sheet the column's other cells show what the column is, a symbol's field is one person's text. So it
    does on a line that is not fitted, whose part is built and released all the same; only the mark that says so
    ('DNP', 'X (DNP)') is no part number read otherwise."""
    import pandas as pd
    from .kicad_index import norm_mpn
    cells, marks = [ln.pop("cells", None) or {} for ln in cap_lines(lines)], [ln.pop("marks", None) or {} for ln in lines]
    fields, names = list(mapping), list(dict.fromkeys(n for c in cells for n in c))
    headers = [mapping[f] for f in fields] + names
    text = lambda f, v: ("yes" if v else "") if f == "dnp" else str(v or "")
    df = pd.DataFrame([[text(f, ln.get(f)) for f in fields] + [c.get(n, "") for n in names]
                       for ln, c in zip(lines, cells)], columns=headers, dtype=object)
    long_cells = {}
    _blank_long_cells(df, {j: CELL_MAX_ANY for j in range(len(fields), len(headers))}, long_cells)
    read, mapping = _check_rows(p, df, df, headers, mapping, long_cells=long_cells, sheet=False)
    out = []
    for d, more in zip(read, marks, strict=True):
        if "row" in d:                               # (what a 'Mount' or 'DNP' field says beside yes and no; the Altium reader
            d["row"] += [[k, v] for k, v in more.items()]                  # drops it, so its connectors wait for a part number)
            if p.suffix.lower() in (".prjpcb", ".schdoc", ".bomdoc"):
                del d["row"]
    _tell_connectors(read, [])
    for ln, d in zip(lines, read, strict=True):
        typed, now = _MPN_DNP.sub("", ln.get("mpn", "")), d.get("mpn", "")
        said = "the MPN cell" in str(d.get("bom_hold"))          # (_check_rows holds this cell: one sentence is enough)
        if (typed and norm_mpn(typed) != norm_mpn(now) and not said
                and not dnp_only(typed)):
            d["bom_hold"] = "; ".join(x for x in (d.get("bom_hold"), (
                f"the part number field holds {typed[:80]!r}, which was read as {now!r}: put the maker's part number "
                "alone in it" if now else
                f"the part number field holds {typed[:80]!r}, which is not read as a maker's part number: put the "
                "maker's part number in it, or empty it")) if x)
        for k in ("bom_hold", "bom_note"):
            d[k] = "; ".join(x for x in (ln.get(k), d.get(k)) if x)
        out.append({**{k: v for k, v in ln.items() if k not in mapping and k not in d},
                    **{k: v for k, v in d.items() if v or k == "dnp"}})
    return out, mapping


def _check_rows(p, raw, df, headers, mapping, widths=(), hdr_row=0, two=None, shown=None, long_cells=None, sheet=True,
                symbol_part=None, columns=None, aside=None):
    """(lines, mapping) of the rows of df: every check a BOM line gets, whatever read it (review 2026-12-21, BOM-13: a
    KiCad or Altium line got none of them). p: the file (for its name); raw: the whole sheet, for how it was read
    (attrs); widths, hdr_row, two, shown, long_cells: what _read_bom found out about the sheet; sheet=False: the rows
    are the lines of a schematic reader (_reader_rows), each a part: none is a totals row, and its designators are
    joined by the reader, so not capped. symbol_part: the column of KiBoM's 'Part' (_part_is_symbols), or None.
    columns: the rules' [bom] columns (a field named there has one column, whatever others are called). aside:
    the list that gets the rows which name no part (_tell_connectors)."""
    from .stdparts import _kinds_of, coded_values, header_unit, one_number, thousands_point
    text_src = bool(raw.attrs.get("text"))
    shown, long_cells = shown or {}, {} if long_cells is None else long_cells
    col = {f: headers.index(h) for f, h in mapping.items()}       # by position: a BOM may repeat a header (a 2nd 'MPN')
    named = "mpn" in col and col["mpn"] == col.get("value")       # [bom.columns] mpn = "Value": one column for both
    side = _other_side(headers, mapping["designator"]) if "designator" in mapping else None   # top and bottom apart:
    if side is not None:                                          # one part's designators are both columns'
        mapping["designator"] = f"{mapping['designator']} + {headers[side]}"
    alt = _alternate_mpns(headers, col)                          # Altium 'Manufacturer Part Number 2' (+ its maker)
    comment = next((j for j, h in enumerate(headers) if _norm(h) == "comment" and j not in col.values()), None) \
        if "value" in col else None                              # Value and Comment both there: Comment backs Value up
    decimal_comma = raw.attrs.get("delimiter") == ";"            # ';' CSVs come from decimal-comma Excel: 1,000 = 1
    hlen = max((j + 1 for j, h in enumerate(headers) if h), default=0)
    hwidth = max(widths[hdr_row:hdr_row + (2 if two else 1)]) if widths else 0   # the header row's own cells: Excel
                                                                  # saves an unnamed notes column as 'Footprint,'
    caps = {j: CELL_MAX for pair in list(alt) + _supplier_pairs(headers) for j in pair if j is not None}
    caps.update({comment: CELL_MAX} if comment is not None else {})
    caps.update({j: CELL_MAX_BY_FIELD.get(f, CELL_MAX) for f, j in col.items() if sheet or f != "designator"})
    _blank_long_cells(df, caps, long_cells)                       # before any column is searched (the scans below too)
    numbers = _lcsc_columns(df, headers, col)
    maker_mpn = "mpn" in col and "manufacturer" not in col and bool(_MAKER_MPN_HEADER.fullmatch(str(headers[col["mpn"]]).strip()))
    metric_fp = "footprint" in col and metric_header(_hnorm(headers[col["footprint"]]))
    mixed_fp = "footprint" in col and mixed_header(_hnorm(headers[col["footprint"]]))   # 'Case (Metric / Imp.)'
    mm_inch = metric_fp and _inch_only_codes(df, col["footprint"])   # a 'Package (mm)' column holding 1206 / 0805
    mm_backed = metric_fp and _metric_only_codes(df, col["footprint"])   # ... holding 1608 / 2012: it is metric
    others_mm = [] if metric_fp or mixed_fp or not {"footprint", "designator"} <= set(col) else \
        _others_metric(df, col["footprint"], col["designator"])
    nxt =_column_shapes(df, col["value"] + 1, hlen) if text_src and "value" in col else set()   # what the column
                                                                  # after Value holds in the rows that fit the header
    left = {j: _column_shapes(df, j, hlen) for f, j in col.items() if f == "qty" and text_src
            and "value" in col and j < col["value"]}            # a Qty before Value, in the rows that fit (a package
                                                                  # only one row has is no evidence of a shift)
    used = {*col.values(), *([side] if side is not None else [])}
    others = _other_columns(df, headers, used)                    # Color / Tolerance / Voltage ...: kept on the line
    twins = {f: _twins(headers, col[f], f) + ([comment] if f == "value" and comment is not None else [])
             for f in ("value", "footprint") if f in col and f not in (columns or {})}
    more = [j for j in others if j not in twins.get("value", ()) and _of_the_part(headers[j])] if "value" in twins else []
    quantity = [(k, j) for j in others if (k := _quantity_of(headers[j]))] if "value" not in (columns or {}) else []
    unread = others + [j for j, h in enumerate(headers) if j not in used and j not in others and h
                       and not _hnorm(h) and "<" not in h]         # a header in another script ('料号'): looked at for
                                                                  # a part number on a line that has none (B1)
    weak = [j for j, h in enumerate(headers) if j not in used and j not in unread and "<" not in str(h)]
    _say_unread_designators(p, df, headers, used, [j for j in (col.get("designator"), side) if j is not None])
    # (round 2) ... and a column with no header, a second designator column, a counter: for a maker's part number only
    shared = _shared_cells(df, unread + weak, col.get("value"))   # a cell lines of 3+ different values share
    elsewhere = _elsewhere(df, col)                               # the Values and MPNs of the BOM's lines
    coded = coded_values(headers[col["value"]], zip(df.iloc[:, col["value"]], df.iloc[:, col["designator"]] if "designator" in col else [""] * len(df))) \
        if "value" in col else ()
    lines, skipped, unseen = [], 0, 0
    aside = [] if aside is None else aside
    for idx, row in df.iterrows():
        cells = [str(x).strip() for x in row]
        as_is = [SS.unquote(shown[(idx, j)] or f"{c} ?" if (idx, j) in shown else c).strip() for j, c in enumerate(cells)]     # (as Excel shows it)
        note, shifted = [], False
        too_long = long_cells.get(idx) or []                      # cells of this row emptied above: the line is held
        n = max((j + 1 for j, c in enumerate(cells) if c), default=0)
        vj = col.get("value")
        split = (vj is not None and vj + 1 < len(cells) and re.fullmatch(r"\d+", cells[vj])
                 and (re.fullmatch(r"\d+\s*[pnuµμmkKMGR]?(?:[FfHh]|Hz|Ω|[Oo]hms?)?", cells[vj + 1])   # a value's own
                      # unit: '100,50V' is 100 and a 50 V rating in the next column, not 100.50 V (R-BF-8);
                      or _rated_value(cells[vj], cells[vj + 1])))     # a zener's '3,3V', a fuse's '1,5A' (R-FX10-4)
        if text_src and (split or raw.attrs.get("unwrapped")) and widths and widths[idx] > max(hwidth, hlen):   # 'R1,1,4,7k,X,0603,': the last
            n = max(n, hlen + widths[idx] - max(hwidth, hlen))     # cell empty, the row still a cell wider than the
                                                                  # header (a bare trailing ',' splits no value)
        if text_src and n > hlen:                                 # more cells than the header: an unquoted '4,7k'
            if n == hlen + 1 and split and _fraction_fits(cells, vj, col, nxt, left):
                cells = cells[:vj] + [f"{cells[vj]},{cells[vj + 1]}"] + cells[vj + 2:] + [""]
                note.append(f"value {cells[vj]} was split by an unquoted {'' if two_readings(cells[vj]) else 'decimal '}"
                            "comma; read as one cell")              # '4,700p' reads two ways: triage says so
            elif not (widths and widths[idx] <= hwidth):          # else a stray comma, unless the header row has that
                                                                  # cell too (Excel's unnamed notes column)
                shifted = True
                note.append(f"row {idx + 1} has {n} cells but the header has {hlen} (an unquoted comma?): its MPN and "
                            "footprint were not used; quote the cell or fix the row")
        unshown = []
        for f in ("value", "footprint", "mpn"):                   # review 2026-12-06 (B3): the cell is a number whose
            j = col.get(f)                                        # Excel format shows a unit or a multiplier with it
            if j is not None and (idx, j) in shown and not (f != "value" and _EXP.fullmatch(shown[(idx, j)])):
                                                                  # (0.0"k": 4.7k): read as shown; when what is shown
                if shown[(idx, j)] and not (f == "value" and shown[(idx, j)].endswith("%")):   # is not known (or is a
                                                                  # percent: no value), the line is held
                    note.append(f"{headers[j]} {cells[j]} is shown as {shown[(idx, j)]} by the cell's number format: "
                                f"read as {shown[(idx, j)]}")
                    cells[j] = shown[(idx, j)]
                else:
                    unshown.append(headers[j])
        d = {f: _linked(f, SS.unquote(cells[j])) for f, j in col.items()}     # "'=X" from our own reports
        if named and _value_only(d):
            d["mpn"] = ""
        if side is not None and cells[side]:
            d["designator"] = ", ".join(x for x in (d["designator"], cells[side]) if x)
        if symbol_part is not None:                               # KiBoM's 'Part' is a part number only where the Value
            sym = SS.unquote(cells[symbol_part]).strip()          # names the same one ('LMR51430' and 'LMR51430 500kHz')
            if sym and (re.match(rf"{re.escape(sym)}(?![\w.+#/-])", d.get("value", "").strip(), re.I) or _code_fits(sym, d)):
                d["mpn"] = sym                                    # or its maker's code gives the line's value
        for f, js in twins.items():                               # 'Old Value' 10k, 'New Value' 47k: which one is it?
            j = next((j for j in js if j < len(cells) and _twin_differs(f, d.get(f, ""), SS.unquote(cells[j]), headers[j])), None)
            if j is not None:
                _names_two(d, note, f, headers[col[f]], headers[j], SS.unquote(cells[j]))
        vh = headers[col["value"]] if "value" in col else ""
        if not d.get("value"):                                    # 'Resistance' | 'Capacitance (uF)': a column for each kind of part
            j = next((j for k, j in quantity if j < len(cells) and cells[j] and _kinds_of(d.get("designator")) == {k}), None)
            if j is not None:
                d["value"], vh = SS.unquote(cells[j]), headers[j]
                mapping["value"] = " + ".join(dict.fromkeys(filter(None, (*str(mapping.get("value") or "").split(" + "), vh))))
        if d.get("value"):                                        # 'Value (kOhm)': the unit of a bare number ('Value' |
            d["value"], said, hold = header_unit(d["value"], vh, d.get("designator", ""), zip(headers, cells), coded if "value" in col and vh == headers[col["value"]] else (), sheet and raw.attrs.get("text") is None)   # 'Unit': held)
            hold = hold or decimal_comma and thousands_point(d["value"], d.get("designator", ""))   # '4.700' there: 4700 too
            whole = d["value"] if hold else one_number(d["value"], d.get("designator", ""))
            if whole != d["value"]:
                said, d["value"] = f"Value {d['value']} read as {whole}: a thousands separator", whole
            note += [x for x in (said, hold) if x]
            if hold:
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
            j = next((j for j in more if j < len(cells) and _another_value(d, SS.unquote(cells[j]), headers[j])), None) if "bom_hold" not in d else None
            if j is not None:                                     # 'Resistance' 100k beside the Value 10k, on R1
                _names_two(d, note, "value", vh, headers[j], SS.unquote(cells[j]))
        dated = [(headers[col[f]], d[f]) for f in ("value", "footprint", "mpn") if f in d and _DATE_CELL.fullmatch(d[f].strip())]
        if not d.get("mpn"):
            for jm, jf in alt:
                if jm < len(cells) and cells[jm]:
                    d["mpn"] = SS.unquote(cells[jm])
                    if jf is not None and jf < len(cells) and cells[jf]:
                        d["manufacturer"] = SS.unquote(cells[jf])
                    break
        typed = "" if _SHEET_ERROR.fullmatch(d.get("mpn") or "") else d.get("mpn") or ""     # what the person wrote there ('TBD?')
        mp = str(d.get("mpn") or "").strip().upper()
        if mp and mp in {t for t in re.split(r"[\s,;]+", str(d.get("designator") or "").upper()) if t}:
            note.append(f"part number {d['mpn']} is the line's own designator, not a part number: left out")
            d["mpn"] = ""                                         # 'R1' copied into the MPN column
        if comment is not None and not d.get("value") and comment < len(cells) and cells[comment]:
            d["value"], vh = SS.unquote(cells[comment]), headers[comment]
        for f in ("mpn", "lcsc"):
            if d.get(f):
                d[f] = clean_part_number(d[f])
        if d.get("footprint"):                                   # '0603 0603': the one code
            d["footprint"] = _one_code(d["footprint"])
        if metric_fp and mm_inch and _size_code(d.get("footprint", "")) in ("0402", "0603"):
            note.append(f"footprint '{d['footprint']}' from the column '{headers[col['footprint']]}': the column mixes "
                        f"inch and mm codes ({', '.join(mm_inch)} is no metric size), so {d['footprint']} may be an "
                        "inch or a metric code: not used (give the inch size in an inch column, or the footprint name)")
            d["footprint"] = ""
        elif others_mm and _size_code(d.get("footprint", "")) in ("0402", "0603"):     # second reader, 2026-12-22
            note.append(f"footprint '{d['footprint']}' from the column '{headers[col['footprint']]}': the other resistors and "
                        f"capacitors there have metric sizes ({', '.join(others_mm)}), so {d['footprint']} may be the metric "
                        "one too: not used (give the inch size, e.g. 0201, or the footprint name)")
            d["footprint"] = ""
        elif metric_fp and d.get("footprint"):                   # 'Case Code (mm)': 1608 is an 0603, 0603 an 0201
            was = d["footprint"]
            d["footprint"], extra = metric_size(d["footprint"], headers[col["footprint"]])
            note += extra
            code = re.fullmatch(r"\s*(0402|0603)\s*(mm)?\s*", str(was))   # a size in both systems, read by the header:
            if code and d["footprint"]:                 # always said (2026-11-23 review: an 0201 was released for a
                head = headers[col["footprint"]]        # 'Package (mm)' 0603 with no note anywhere)
                note.append(f"footprint '{was}' from the column '{head}': {code.group(1)} read as metric = "
                            f"{d['footprint']} because the column says mm")
                if not mm_backed and not code.group(2):  # nothing but the header says metric: a person looks
                    hold = (f"footprint '{was}' from the column '{head}' was read as the metric code of an inch "
                            f"{d['footprint']} on the header alone: {code.group(1)} is an inch size too and no cell of "
                            "the column holds a metric-only size (1608, 2012, 3216 ...) to back the header up: check "
                            "the size (give the inch size in an inch column, or the footprint name)")
                    d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        elif mixed_fp and d.get("footprint"):                    # an 0603 there is an 0603 or an 0201: held
            d["footprint"], extra = mixed_size(d["footprint"], headers[col["footprint"]])
            note += extra
        elif d.get("footprint") and _pair_size(d["footprint"], "") is not None:   # '0603/0201' in any column
            d["footprint"], extra = _pair_size(d["footprint"], headers[col["footprint"]])
            note += extra
        if all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c):       # an empty row, the rule under a Markdown header
            continue
        if not any(d.values()):
            unseen += any(cells[j] for j in unread)
            aside.append((idx, as_is))
            continue
        if shifted:
            for f in ("mpn", "footprint", "lcsc", "manufacturer", "libref", "datasheet"):
                d.pop(f, None)
            d["bom_hold"] = (f"row {idx + 1} has {n} cells but the header has {hlen} (an unquoted comma?): its cells "   # R-BF-7: the
                             "after the comma are in the wrong columns; quote the cell or fix the row")  # value / description
                                                              # left are shifted too: held, never built from them
        if all(_norm(cells[j]) == _norm(headers[j]) for j in col.values()):
            aside.append((idx, [c for c, h in zip(as_is, headers) if _norm(c) != _norm(h)]))
            continue                                              # the header again (BOMs pasted together, page breaks)
        shop = None                                               # the column its LCSC number was read from
        if not d.get("lcsc") and not shifted:                     # Altium: Supplier 1 = LCSC, Supplier Part Number 1
            for pj, nj, sure in numbers:
                who = _norm(cells[nj]) if nj is not None else ""
                if _LCSC_NUMBER.fullmatch(cells[pj]) and (_LCSC_SHOP.fullmatch(who) if who else sure) \
                        and cells[pj].upper() not in re.split(r"[\s,;]+", str(d.get("designator") or "").upper()):
                    d["lcsc"], shop = cells[pj], pj
                    mapping.setdefault("lcsc", headers[pj] + (f" (where {headers[nj]} is LCSC)" if who else ""))
                    break
        if d.get("manufacturer") and (placeholder_mpn(d["manufacturer"]) and not dnp_only(d["manufacturer"]) or _NO_MAKER.fullmatch(d["manufacturer"])):
            d.pop("manufacturer")                                 # 'ANY' / 'Generic' / 'N/A' names no maker
        if d.get("mpn") and maker_mpn:                            # 'Manufacturer/MPN': 'YAGEO RC0402FR-071KL'
            d["mpn"], mk, extra = _maker_and_mpn(d["mpn"])
            if mk and not d.get("manufacturer"):
                d["manufacturer"] = mk
            note += extra
            if not extra and re.search(r"\s", d["mpn"]) and not placeholder_mpn(d["mpn"]):
                hold = (f"the '{headers[col['mpn']]}' cell {d['mpn']!r} could not be read as a maker and a part "   # 'Epson
                        "number: write the maker and the part number in their own columns")   # FC-135 32.768KA-AG0'
                note.append(hold)
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        # ('same as above' is no description: drop_non_part_number keeps it as the cell it is, and the line is held)
        bad = "" if DITTO.fullmatch(d.get("mpn", "")) else _not_a_part_number(d.get("mpn", ""))
        if bad:                                         # left out of the MPN, as an empty cell is: the line is built
            why = {"size_value": "a size and value", "words": "words", "value": "a value"}[bad]   # (or held) from its value and footprint,
            note.append(f"the MPN cell holds {d['mpn']!r}, {why}, not the maker's part number: read as the "   # never
                        "description")                                  # with this as its MPN ('Part' = '0805, 4.7uF'
            d["description"] = f"{d['description']}; {d['mpn']}" if d.get("description") else d["mpn"]   # / 'Blue LED')
            if bad == "value" and _values_differ(d.get("value", ""), d["mpn"]):   # Value 1uF, MPN cell 10uF: one is a
                hold = (f"Value {d['value']} but the MPN cell holds another value, {d['mpn']}: one of the two "   # slip,
                        "is wrong; fix the BOM line")              # even when the description repeats the Value
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
            d["mpn"] = ""
            _second_mpn(d, cells, alt)                  # (a part number in a column no field reads holds the line
                                                        # further on: _unread_part_number)
        if d.get("mpn"):
            d["mpn"], extra, mpn_dnp = _split_mpn(d["mpn"], d.get("manufacturer", ""), count_refs(d.get("designator")))
            note += extra
            if mpn_dnp:
                d["mpn_dnp"] = True                     # 'X (DNP)': read below as a Value '10k (DNF)' is
            hold = next((n for n in extra if n.startswith("the MPN cell lists different parts")), "")
            if hold:
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
            if not d["mpn"]:
                del d["mpn"]
                hold = next((n for n in extra if "or a label, not a part number" in n), "")
                if hold:                                # held, not built as a part with no MPN
                    d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        extra = drop_non_part_number(d)                          # 'D_Zener', '#N/A', '1206': as an empty cell
        if extra:
            note.append(extra)
            _second_mpn(d, cells, alt)
        sku = distributor_sku(d.get("mpn", ""))
        if sku:                                                   # 'WM15144-ND' in the MPN column: DigiKey's order
            msg = (f"the MPN cell holds {d['mpn']}, a {sku} order number, not the maker's part number: left out "   # code,
                   "of the MPN (kept as the DigiKey part number); put the maker's part number in the MPN column")   # never
            note.append(msg)                                      # released as the maker's number
            if d.get("manufacturer"):                             # a maker named beside it: it may be the maker's
                d["bom_hold"] = f"{d['bom_hold']}; {msg}" if d.get("bom_hold") else msg   # own number ending -ND
            d["digikey"] = d.pop("mpn")
        if "?" in str(d.get("mpn") or "") and re.search(r"[A-Za-z0-9]", d["mpn"]):       # second reader, 2026-12-22
            hold = (f"the MPN cell says {d['mpn'][:60]!r}: no part number has a question mark; write the number itself, or "
                    "empty the cell while it is open")
            note.append(hold)
            d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        for h in unshown:                                         # review 2026-12-06 (B3)
            hold = (f"the cell under '{h}' is a number whose Excel number format shows text the file does not store "
                    "(a unit, a multiplier, a percent sign): what the sheet means there is not known; type the cell "
                    "as text")
            note.append(hold)
            d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        for h, v in dated:
            hold = (f"the cell under '{h}' holds {v}, a date or a time, which names no part: Excel turned what was "
                    "typed into a date; type it again as text")
            note.append(hold)
            d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        if not shifted and not d.get("mpn_cell") and (not d.get("mpn") or placeholder_mpn(d["mpn"]) and not dnp_only(d["mpn"])):
            extra = _number_in_value(d)
            if extra:
                note.append(extra)
        own = "" if re.search(r"[^\W_]", typed + (d.get("mpn") or "")) else _name_in_value(d, named)
        if not shifted and (own or not _has_part_number(d)):
            # review 2026-12-06 (B1): the line ends with no part number (never there, a placeholder, the designator, a
            # value that was moved out). A part number in a column no field reads, whatever its header, holds the
            # line: it may be a tantalum or an array, not the plain chip its value and footprint say
            taken = {str(d.get(f) or "").strip().upper() for f in ("lcsc", "digikey", "designator")} | \
                {t for t in re.split(r"[\s,;]+", str(d.get("designator") or "").upper()) if t}
            other = _OtherLines(elsewhere, idx, _classes(str(d.get("designator") or "")))
            mouser = any(re.search(r"(?i)\bmouser\b", c) for c in cells)
            bad_lcsc = str(d.get("lcsc") or "").strip()            # a mapped LCSC cell that holds a part number and
            found = _unread_part_number("", bad_lcsc, taken - {bad_lcsc.upper()}, other, maker_only=True) if bad_lcsc else None
            if found and not (own and _says_no_more(own, found)):   # no LCSC code ('C25804, C25803', 'C25804 (basic)' and
                hold = (f"the line has no part number, and the LCSC cell holds {bad_lcsc[:80]!r}, where {found!r} is no "   # '25804' are read as before)
                        "LCSC code (C and digits) and reads like a part number: if it is the part's number, put it in "
                        "the MPN column")
                note.append(hold)
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
            for j in unread + weak + [j for j in (symbol_part,) if j is not None and not no_part_number(cells[j])]:
                if j >= len(cells) or (j, cells[j]) in shared or own and (j == symbol_part or symbol_name_header(headers[j])):
                    continue                                      # (a symbol may be drawn for another part than the Value names)
                ask = functools.partial(_unread_part_number, headers[j], SS.unquote(cells[j]).strip(), taken, other, mouser, j in weak)
                found = ask()
                while found and own and _says_no_more(own, found):
                    taken.add(found.upper())
                    found = ask()
                if found:
                    hold = (f"the line has no part number, and the column '{headers[j]}' holds "
                            f"{SS.unquote(cells[j]).strip()[:80]!r}, where {found!r} reads like a part number: that "
                            "column is not read; if it is the part's number, put it in the MPN column (or name the "
                            "column in [bom.columns]); if it is not, empty the cell")
                    note.append(hold)
                    d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
                    break
            else:
                if own:
                    d["mpn"], d["mpn_from"] = own, str(vh)
        if note:
            d["bom_note"] = "; ".join(note)
        if lines and d.get("designator") and not any(v for f, v in d.items() if f != "designator") and not too_long:
            prev, q = lines[-1], re.match(_QTY_HEAD, lines[-1].get("qty", ""))
            if q and count_refs(prev["designator"]) < int(q.group(1)) and _same_classes(d["designator"], prev["designator"]) \
                    and count_refs(prev["designator"] + ", " + d["designator"]) <= int(q.group(1)):
                prev["designator"] += ", " + d["designator"]            # designator list wrapped onto the next row
                beside = [(j, c) for j, c in enumerate(as_is) if c and j not in (col["designator"], side)]
                rest = " | ".join(f"{str(headers[j]).strip() or f'column {j + 1}'}: {c[:SAID_CELL_MAX]}" for j, c in beside if j in others)
                if rest:                                          # (audit 2026-12-23: what else that row says was lost)
                    prev["other_cells"] = " | ".join(x for x in (prev.get("other_cells"), rest) if x)
                if "row" in prev:
                    prev["row"] += [[str(headers[j]).strip() or f"column {j + 1}", c] for j, c in beside]
                continue
        if _EXP.fullmatch(d.get("value", "")):                         # a CSV that kept Excel's 1e-07
            d["value"], hold = _exp_value(d["value"], d.get("designator", ""))
            if hold:
                note.append(hold)
                d["bom_note"] = "; ".join(note)
                d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        kinds = set(_part_kinds(d.get("designator", "")).values())   # (round 2: the classes the tool files parts in)
        val = d.get("value", "").strip()
        if len(kinds) > 1 and val and not _has_part_number(d) and not re.fullmatch(r"(?i)0+(?:[.,]0+)?\s*(?:r0*|ohms?|[ΩΩω])(?:\s*\(?±?\d+(?:\.\d+)?\s*%\)?)?", val):
            hold = (f"the designators {d['designator'][:60]} are of {len(kinds)} kinds ({', '.join(sorted(kinds))}) and "   # review
                    + (f"the Value {d['value']} has no unit: whether it is ohms, picofarads or something else is not "  # 2026-12-06
                       "known; give each kind its own line, or write the unit"         # (B5): the first designator decided
                       if re.fullmatch(r"\d+(?:[.,]\d+)?", val) else                  # audit 2026-12-21: 'C1, C2, U3' 100n
                       f"the line has no part number: the Value {val[:40]!r} fits one of them; give each kind its own line"))
            d["bom_note"] = "; ".join(x for x in (d.get("bom_note"), hold) if x)
            d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold
        q = re.fullmatch(r"(\d+)(?:,0{1,2}|\.0+)", d.get("qty", ""))
        if q:                                                            # '1,0' / '2,00' (European Excel), '1.0':
            d["qty"] = q.group(1)                                        # not 10 / 200 pieces ('1,000' stays 1000)
        q = re.fullmatch(r"(\d{1,18}),000", d.get("qty", "")) if decimal_comma else None
        if q and count_refs(d.get("designator", "")) == int(q.group(1)):   # a ';' (decimal-comma) CSV: '1,000' on one
            d["qty"] = q.group(1)                                        # designator is 1,000 = 1 piece
        if sheet and (_is_total(d) or not any(v for f, v in d.items() if f not in ("qty", "dnp", "fitted", "bom_note", "bom_hold")
                                   and not (f == "designator" and not re.search(r"[^\s,;]", v)))):
            aside.append((idx, as_is))
            continue                                                     # 'Total;;;12' footer / a bare sum, not a part;
            # nor a row of empty cells whose Designator is only ',,' (a real export's first row: it became a held
            # part with no name, which the commands that read the plan back then refused)
        if _not_a_part(d):                                               # 'Resistors' heading, 'Notes: ...' row
            skipped += 1
            aside.append((idx, as_is))
            continue
        said = dnp_written(d) or ("MPN" if d.pop("mpn_dnp", False) else "")   # Value 'DNP' / '10k (DNF)', MPN 'DNP' / 'X (DNP)'
        if "dnp" in d or "fitted" in d:
            flag = "the DNP column" if "dnp" in d else "the fitted column"
            blank = not str(d.get("dnp", d.get("fitted", ""))).strip()
            d["dnp"] = dnp_cell(d.get("dnp", "")) or dnp_cell(d.pop("fitted", ""), "fitted")
            if said and not d["dnp"]:                                    # the column left blank (KiCad 8 always
                d["dnp"] = True                                          # exports one): the cell still decides
                warn_dnp_written(d.get("designator", "?"), said, flag + (" is empty" if blank else " says fitted"))
        elif said:
            d["dnp"] = True                                              # no DNP column
        elif re.fullmatch(r"0+([.,]0+)?", d.get("qty", "")):
            d["dnp"] = True                                              # no DNP column, Quantity 0: an Altium variant
                                                                         # BOM's 'not fitted'
        if d.get("dnp"):                                                 # 'J3 | DNP | DNP | DNP | DNP': the mark in
            marks = [f for f in ("mpn", "value", "footprint", "manufacturer", "description", "libref", "lcsc")   # every
                     if dnp_only(d.get(f))]                              # cell
            if marks and not any(d.get(f) for f in ("mpn", "value", "footprint", "manufacturer", "description",
                                                    "libref", "lcsc") if f not in marks):
                for f in marks:                                          # names no part: a not-fitted place, not a
                    d.pop(f)                                             # part called 'DNP' held for its number
                d["bom_note"] = "; ".join(n for n in [d.get("bom_note", "")] if n and "a maker's name or a label" not in n)
                if not d["bom_note"]:
                    d.pop("bom_note")
                kept = [h for h in d.get("bom_hold", "").split("; ") if h and "a maker's name or a label" not in h]
                if kept:
                    d["bom_hold"] = "; ".join(kept)
                else:
                    d.pop("bom_hold", None)
        if d.get("lcsc") and not re.fullmatch(r"C\d+", d["lcsc"], re.I):
            d["lcsc_invalid"] = d.pop("lcsc")
        for j in others:                                          # Excel stores a typed 5% as 0.05
            if str(shown.get((idx, j)) or "").endswith("%"):
                cells[j] = shown[(idx, j)]
        rest = "" if shifted else " | ".join(f"{headers[j]}: {SS.unquote(cells[j])[:SAID_CELL_MAX]}" for j in others
                                             if j < len(cells) and cells[j] and j != shop)
        if rest:                                                  # what the line says in columns no field reads
            d["other_cells"] = rest                               # (altium_export.to_rows compares them)
        if not raw.attrs.get("unread") and connectors.no_number(d.get("mpn")) and connectors.named_land(d.get("footprint")):
            d["row"] = [[str(h).strip() or f"column {j + 1}", c] for j, (h, c) in enumerate(zip(headers, as_is)) if c]    # a connector may go out
                                                                  # without a number, but only when no cell of its row says more of it
                                                                  # (connectors.doubts): every cell, as the sheet has it. None: the list
                                                                  # has text that reached no row
        cut = [] if shifted else [headers[j] for j in others if j < len(cells) and len(SS.unquote(cells[j])) > SAID_CELL_MAX]
        if cut:                                                   # round 2 of the 2026-11-23 review: a word after the
            d["bom_hold"] = "; ".join(x for x in (d.get("bom_hold"), (     # cut ('... tantalum') was lost silently
                f"the cell under {cut[0]!r} is longer than {SAID_CELL_MAX} characters and was not read whole: what it "
                "says about the part past that is not known: shorten the cell")) if x)
        for j, size, cap in too_long:                          # C4: never searched, so never half read
            d["bom_hold"] = "; ".join(x for x in (d.get("bom_hold"), (
                f"the cell under {str(headers[j])[:60]!r} is {size} characters long (the most read there is {cap}) and "
                "was not read: what it says about the part is not known: shorten the cell")) if x)
        lines.append(d)
    if skipped:
        print(f"  note: {p.name}: skipped {skipped} row(s) that name no part (section headings, notes)", file=sys.stderr)
    if unseen:
        print(f"  note: {p.name}: {unseen} row(s) have text only in columns that were not read: left out", file=sys.stderr)
    return lines, mapping


# rows of a sheet that say nothing of one part: a title, what KiCad's and KiBoM's scripts write round their tables, the name of a section
_SHEET_ROWS = re.compile(r"(?i)[\W\d_]*|\W*(?:source|date|tool|generator|component count|sep|project|variant|revision|rev|page|sheet)\s*[:=].*|"
                         r"\W*(?:(?:individual|collated) components|(?:(?:current|export|grouped|total|sum|the|full)\W+)*(?:bill of materials?|bom|parts? list)"
                         r"(?:\W+(?:bom|export|total))*|total|sum)[\W\d]*|"
                         r"\W*(?:(?:resistor|capacitor|inductor|coil|diode|led|transistor|mosfet|ic|integrated circuit|semiconductor|active|passive|component|part|"
                         r"connector|crystal|oscillator|switche?|relay|fuse|module|sensor|mechanical|hardware|mounting hole|test point|misc|miscellaneous|other|and)(?:'?s)?\W*)+")
_ON_CONNECTORS = re.compile(r"(?i)(?<![^\W_])(?:conn(?:ector)?|header|socket|plug|receptacle|terminal|jack|(?:fe)?male|pin|jst|molex)s?(?![^\W_])")


def _parts_line(d, bare):
    """Is this a part's own line, and not a heading or a remark the reader took for one? It has designators, or any name for one ('BOOT',
    'REF**') beside a footprint's name; in a list without designators (bare) the footprint's name will do."""
    refs = [t for t in re.split(r"[\s,;]+", str(d.get("designator") or "")) if t]
    land = bool(re.fullmatch(r"(?=.*[\d_:])\S+", str(d.get("footprint") or "")))
    return land if bare else bool(refs) and (land or all(re.fullmatch(r"[A-Za-z_]+\d+(?:[-.+]?\w+)*", t) for t in refs))


def _tell_connectors(lines, aside):
    """What the other rows of a sheet say of a connector line without a part number goes into its row, whose words connectors.doubts asks:
    every other line of one of its designators, any part's line that names one, and each row that is no part's line and names a connector or
    no part at all ('J1/2: use the long one' under the list, 'Female headers' over three of them, a number without a designator under one)."""
    if not any("row" in d for d in lines):
        return
    named = {id(d): {r.upper() for r in connectors.refs(d)} for d in lines}
    bare = not any(d.get("designator") for d in lines)
    own_line = {id(d): "row" in d or _parts_line(d, bare) for d in lines}
    known, about = set().union(*(named[i] for i, own in own_line.items() if own)), {}
    ours = set().union(*(named[id(d)] for d in lines if "row" in d))

    def tell(d, cells, refs):                                     # about: {designator, None for all: {cell: its line, None: several}}
        for ref in refs:
            at = about.setdefault(ref, {})
            for c in map(tuple, cells):
                at[c] = d if at.get(c, d) is d else None

    def of(text):                                                 # the designators a text names
        found = {t.upper() for rx in (r"[^\w.+-]+", r"[\W_]+") for t in re.split(rx, text)}
        for pre, lo, hi in _ref_spans(text):
            found |= {f"{pre}{k}" for k in range(lo, hi + 1)} if pre and lo < hi < lo + 999 else set()
        return known & found

    def loose(head, text):                                        # a row that is no part's line
        names = of(text)
        if not _SHEET_ROWS.fullmatch(text) and (not names or names & ours or _ON_CONNECTORS.search(text)):
            tell(None, [[head, text]], {None})
    for i, cells in sorted(aside):
        loose(f"row {i + 1}", " ".join(filter(None, cells)))
    for d in lines:
        said = {k: str(v) for k, v in d.items() if v and k not in ("row", "bom_hold", "bom_note", "dnp")}
        own, text = named[id(d)], " ".join(said.values())
        tell(d, connectors.about(d), own & ours)
        if own_line[id(d)]:
            tell(d, [["another line", text]], (of(text) & ours) - own)
        else:
            loose("another line", text)
    for d in lines:
        if "row" in d:
            heard = [about.get(ref, {}) for ref in (*sorted(named[id(d)]), None)]
            if any(len(at) > 99 for at in heard):                 # (no parts list: nobody can say which of them speaks of this line)
                del d["row"]
            else:
                d["row"] += [list(c) for c in dict.fromkeys(c for at in heard for c, x in at.items() if x is not d) if list(c) not in d["row"]]


_COUNT = r"\d{1,18}"            # a quantity or a designator's number: digits a person types. Python refuses int() of
                                # more than 4300 digits (a cell of pasted digits), so longer runs are never counted
HEADER_ROWS = 50                                                 # title blocks and blank rows above the header


def _shape(cell):
    """A cell's shape, its numbers as 9: '50V', '6.3V' -> '9v'; '0603' -> '9'; '1%' -> '9%'."""
    return re.sub(r"\d+(?:[.,]\d+)?", "9", str(cell).strip().lower())


def _column_shapes(df, j, hlen):
    """The shapes of column j's cells (an empty one too) in the rows with no cell past the header's hlen columns."""
    if j >= df.shape[1]:
        return set()
    return {_shape(r[j]) for r in df.to_numpy() if not any(str(c).strip() for c in r[hlen:])}


def _rated_value(whole, frac):
    """'3' | '3V', '0' | '25W': a value in volts, amps or watts split at its decimal comma (a zener's 3,3V, a fuse's
    1,5A, a resistor's 0,5W), not a whole value then a rating column ('100' | '50V', '10' | '16V', '1' | '16V'): one
    digit before the comma and one after it, or 0 before it (0,25W, 0,125W)."""
    return bool(re.fullmatch(r"\d", whole) and re.fullmatch(r"\d\s*[mkK]?[VvAW]", frac) or
                whole == "0" and re.fullmatch(r"\d{1,3}\s*[mkK]?[VvAW]", frac))


def _fraction_fits(cells, vj, col, shapes=(), left=None):
    """cells[vj] | cells[vj + 1] ('4' | '7k', '22' | '1') is one value split at its decimal comma, not Value 100 then
    the next column (Qty 2, Footprint 0603, Voltage 50V, Tolerance 1%) with the stray comma further on. It is not when
    the fraction has a '%' (a tolerance, never a value's decimals); when the column after Value holds cells shaped like
    it in the rows that fit the header (shapes: '50V' among '25V', '16V') and the joined reading's cell there does not;
    when a bare number makes a value of more than 3 significant digits (the E-series: 4,7  22,1  4,99); or when a Qty
    column after Value, read from the joined row, no longer counts the designators. Nor when the stray comma is left of
    Value, so a cell there was shifted into Value ('Cap, X7R' | 0603 | 100n): the whole part has a leading zero
    (0603), a Qty before Value is shaped unlike that column's cells in the rows that fit (left: {column:
    shapes}), or a Qty before Value does not count the designators either."""
    frac = cells[vj + 1]
    if "%" in frac or re.fullmatch(r"0\d+", cells[vj]):
        return False
    if any(sh and _shape(cells[j]) not in sh for j, sh in (left or {}).items()):
        return False
    if _shape(frac) in shapes and _shape(cells[vj + 2] if vj + 2 < len(cells) else "") not in shapes:
        return False
    if not re.search(r"[^\d\s]", frac) and len((cells[vj] + re.sub(r"\D", "", frac)).lstrip("0")) > 3:
        return False
    qj, dj = col.get("qty"), col.get("designator")
    if qj is None:
        return True
    q, ref = cells[qj + (qj > vj)], cells[dj + (dj > vj)] if dj is not None else ""
    if not q and qj < vj:                                # a blank Qty before Value: nothing to check
        return True
    return bool(re.fullmatch(rf"{_COUNT}(?:\.0*)?", q)) and (not ref or count_refs(ref) == int(q.partition(".")[0]))   # '1.0': Excel


def header_row(raw, columns=None):
    """The row of a raw sheet that is the BOM header: the one, among the first HEADER_ROWS, whose cells map to the
    most fields."""
    return max(range(min(HEADER_ROWS, len(raw))), key=lambda i: len(apply_columns(
        map_headers(list(raw.iloc[i])), [str(h).strip() for h in raw.iloc[i]], columns)))


def _alternate_mpns(headers, col):
    """[(MPN column, its manufacturer column or None)] for Altium's 'Manufacturer Part Number 2..N' that read_bom did
    not map, in order: a line whose first MPN is empty takes the first one it has."""
    used, out = set(col.values()), []
    for j, h in enumerate(headers):
        m = re.fullmatch(r"(manufacturer part number|mfr part number|manufacturer pn|mpn) (\d+)", _hnorm(h))
        if m and j not in used:
            mf = next((k for k, g in enumerate(headers) if _hnorm(g) in (f"manufacturer {m.group(2)}", f"mfr {m.group(2)}")
                       and k not in used), None)
            out.append((j, mf))
    return out


def _second_mpn(d, cells, alt):
    """A line whose first MPN cell held no part number (a value, words, a symbol's name: moved out of it) takes the
    first of Altium's 'Manufacturer Part Number 2..N' (alt: _alternate_mpns) that is one, with its own maker (review
    2026-11-25, F1). In place."""
    own = {t for t in re.split(r"[\s,;]+", str(d.get("designator") or "").upper()) if t}
    for jm, jf in alt:
        cand = SS.unquote(cells[jm]).strip() if jm < len(cells) else ""
        if _not_a_part_number(cand) or no_part_number(cand) or cand.upper() in own:
            continue
        d["mpn"] = clean_part_number(cand)
        if jf is not None and jf < len(cells) and cells[jf]:
            d["manufacturer"] = SS.unquote(cells[jf])
        return


def _classes(s):
    return {m.group(1).upper() for m in re.finditer(r"(?<![A-Za-z])([A-Za-z]+)\d", s or "")}


def _same_classes(new, prev):
    """A wrapped designator list continues with the same kinds of parts (R1,R2 then R3), not J5 under a resistor."""
    c = _classes(new)
    return bool(c) and c <= _classes(prev)


def _not_a_part(d):
    """A section heading ('Resistors') or a note row ('Notes: all parts RoHS'): one cell, no designator digits, no
    part number shape."""
    filled = [(f, v) for f, v in d.items() if v and f not in ("dnp", "fitted", "bom_note", "bom_hold", "mpn_cell")]
    if len(filled) != 1:
        return False
    f, v = filled[0]
    if f == "designator":
        return not re.search(r"\d|\?", v)
    return bool(re.search(r"\s", v) and (v.rstrip().endswith(":") or re.match(r"(?i)\s*(notes?|remarks?|comments?|"
                                                                           r"prepared|approved|checked|drawn)\b", v)))


def _BI():
    from . import bom_inputs
    return bom_inputs


def _two_row_header(top, sub, columns=None):
    """Header cells for a two-row header ('Manufacturer' merged over 'Name | Part Number' -> 'Manufacturer Name',
    'Manufacturer Part Number'), or None when the row under the header is not a second header row (data rows carry
    digits: designators, quantities, values)."""
    sub = [str(c).strip() for c in sub] + [""] * max(0, len(top) - len(sub))
    if sum(1 for c in sub if c) < 2 or any(re.search(r"\d", c) for c in sub):
        return None
    out, group = [], ""
    for t, s in zip(top, sub):
        group = t or group                                        # a merged cell holds its text in the first column
        out.append(f"{group} {s}".strip() if s else t)
    score = lambda hs: len(apply_columns(map_headers(hs), hs, columns))
    return out if score(out) > score(list(top)) else None


def _fill_merged(df, full, kept, spans, h, columns=None):
    """Cells merged down over data rows (one column, several rows: a part's value / maker / MPN over the rows of its
    designators) hold their text in the top cell only: it is copied into the rows below, in df and full alike. Not in
    the Qty column nor into the rows under a merged Qty (a merged count is the group's: its rows continue one
    designator list, which read_bom joins), not in the designator column,
    never for a merge across columns (a Description over the MPN column is no part number), and not above or in the
    header row h. kept: the sheet row (0 = row 1) of each frame row. Returns the number of cells filled."""
    pos = {r: k for k, r in enumerate(kept)}
    head = [str(x).strip() for x in df.iloc[h]]
    fmap = apply_columns(map_headers(head), head, columns)
    skip = {head.index(fmap[f]) for f in ("qty", "designator") if f in fmap}
    qj = head.index(fmap["qty"]) if "qty" in fmap else None
    grouped = {r for r0, c0, r1, c1 in spans if c0 == qj == c1 for r in range(r0 + 1, r1 + 1)}   # rows under a
    n = 0                                                        # merged Qty: one line's designators, joined by read_bom
    dj = head.index(fmap["designator"]) if "designator" in fmap else None
    if qj is not None and dj is not None:      # Qty only in the top row and more parts than its designators: the rows
        for r0, c0, r1, c1 in spans:           # below with no Qty continue its designator list (read_bom joins them)
            if c0 != c1 or r1 <= r0 or r0 not in pos:
                continue
            q = re.match(_QTY_HEAD, str(df.iat[pos[r0], qj]))
            if q and count_refs(str(df.iat[pos[r0], dj])) < int(q.group(1)):
                grouped |= {r for r in range(r0 + 1, r1 + 1) if r in pos and not str(df.iat[pos[r], qj]).strip()}
    for r0, c0, r1, c1 in spans:
        if c0 != c1 or r1 <= r0 or r0 not in pos or pos[r0] <= h or c0 in skip or c0 >= df.shape[1]:
            continue
        v, vf = df.iat[pos[r0], c0], full.iat[pos[r0], c0]
        for r in range(r0 + 1, r1 + 1):
            k = pos.get(r)
            if k is None or r in grouped:
                continue
            if str(v).strip() and not str(df.iat[k, c0]).strip():
                df.iat[k, c0] = v
                n += 1
            if str(vf).strip() and not str(full.iat[k, c0]).strip():
                full.iat[k, c0] = vf
    df.attrs["unread"] = full.attrs["unread"] = any(            # a text over rows that got no copy of it (_check_rows)
        re.search(r"[^\W\d_]", str(full.iat[pos[r0], c0])) and not str(full.iat[pos[r], c0]).strip()
        for r0, c0, r1, c1 in spans if r0 in pos and c0 < full.shape[1] for r in range(r0 + 1, r1 + 1) if r in pos)
    return n


def _bom_sheet(p, sheets, columns=None, keep_hidden=False, layout=None):
    """[(sheet name, frame, uncached formula cells)] -> the BOM frame. Hidden sheets and hidden columns are left out (an old BOM kept hidden);
    blank rows are dropped (title blocks); the sheet with the best header wins, then the one with more rows; sheets
    with the very same header (a Top and a Bottom BOM) are read together; any other BOM-like sheet is named.
    keep_hidden: a copy of the BOM to write back (dedupe --bom) keeps the hidden columns' cells; they still take no
    part in choosing the sheet and its header, and attrs['hidden_cols'] lists them. A row with text only in hidden
    columns is still dropped: rows are kept as read_bom sees them, so the copy is the sheet read_bom picks."""
    if layout is not None:                               # an old .xls: read with its cells (_xls_frames)
        hidden, merged = layout
    else:
        try:
            hidden = _BI().xlsx_hidden(p)
        except Exception:                                # not a readable .xlsx zip: nothing is known to be hidden
            hidden = {}
        try:
            merged = _BI().xlsx_merged(p)
        except Exception:                                # as for hidden: nothing is known to be merged
            merged = {}
    frames = []
    unc = {}
    for name, df, u in sheets:
        unc[name] = u
        if name in hidden and hidden[name] is None:
            continue
        sparse = bool(df.attrs.get("sparse"))            # its rows are not the sheet's rows
        df = df.copy()
        pos = {c: k for k, c in enumerate(df.columns)}  # sheet column (0 = A) -> frame column: a sparse frame leaves
        hid = {pos[j] for j in hidden.get(name) or () if j in pos}   # out empty ones
        df.columns = range(df.shape[1])
        full = df.fillna("")                             # the cells as the sheet has them
        for j in hid:
            df.iloc[:, j] = ""
        df = df.fillna("")
        rows = df.astype(str).apply(lambda c: c.str.strip()).ne("").any(axis=1)
        kept = [] if sparse else [int(r) for r in df.index[rows]]   # frame row -> sheet row (0 = row 1)
        frames.append((name, df[rows].reset_index(drop=True), full[rows].reset_index(drop=True), hid, kept))
    if not frames:
        return pd.DataFrame()
    info, filled = [], {}
    for name, df, full, hid, kept in frames:
        h = header_row(df, columns) if len(df) else 0
        if kept and merged.get(name):
            filled[name] = _fill_merged(df, full, kept, merged[name], h, columns)
        score = _header_score(df, columns)
        head = tuple(_norm(x) for x in df.iloc[h]) if len(df) else ()
        info.append((score, len(df) - h - 1, name, full if keep_hidden else df, h, head, hid))
    best = max(info, key=lambda t: (t[0], t[1]))
    same = [t for t in info if t is not best and t[0] == best[0] and t[5] == best[5] and best[0] >= 2]
    other = [t[2] for t in info if t is not best and t not in same and t[0] >= 3]
    for t in [best] + same:                       # a formula with no saved result: values unknown
        if unc.get(t[2]):
            raise ValueError(_uncached_message(p, t[2], unc[t[2]]))
    out = best[3]
    if same:
        out = pd.concat([out] + [t[3].iloc[t[4] + 1:] for t in same], ignore_index=True)
        print(f"  note: {Path(p).name}: read sheets {', '.join(repr(t[2]) for t in [best] + same)} together "
              "(same BOM header)", file=sys.stderr)
    if other:
        print(f"  note: {Path(p).name}: read sheet {best[2]!r}; sheet(s) {', '.join(map(repr, other))} also look like "
              "a BOM and were not read", file=sys.stderr)
    n = sum(filled.get(t[2], 0) for t in [best] + same)
    if n:
        print(f"  note: {Path(p).name}: {n} cell(s) merged down over several rows were read into each of those rows "
              "(one part on several rows)", file=sys.stderr)
    out.attrs["unread"] = any(t[3].attrs.get(k) for t in [best] + same for k in ("unread", "sparse", "broken"))
    if keep_hidden:
        out.attrs["hidden_cols"] = sorted(set().union(*(t[6] for t in [best] + same)))
    return out


def _warn_unmatched_columns(p, headers, columns):
    """The rules' [bom] columns name a header this BOM does not have: say so (else the field is silently missing)."""
    for f, want in (columns or {}).items():
        wants = [want] if isinstance(want, str) else list(want)
        if not any(_norm(h) == _norm(w) for w in wants for h in headers):
            have = ", ".join(h for h in headers if h)[:200]
            print(f"  warning: ecadlib.toml [bom] columns: {f} = {want!r} is not a column of {Path(p).name} "
                  f"(columns: {have})", file=sys.stderr)


def _say_unread_designators(p, df, headers, used, read):
    """Say it when a column that was not read holds designators the lines do not have: a second table beside the first
    one, a second list. (A column that repeats the ones read says nothing new.)"""
    def refs(js):
        return {t for j in js for c in df.iloc[:, j] for t in re.split(r"[\s,;]+", str(c).upper()) if t}
    have = None
    for j, h in enumerate(headers):
        if j in used or "<" in str(h) or _DIST_HEADER.search(_hnorm(h)):      # (LCSC's C1525 is no designator)
            continue
        cells = [str(c).strip() for c in df.iloc[:, j] if str(c).strip()]
        if len(cells) < 2 or sum(map(_is_refs, cells)) < 0.8 * len(cells) or len(set(cells)) < 0.8 * len(cells):
            continue
        have = refs(read) if have is None else have
        new = refs([j]) - have
        if len(new) >= 2:
            print(f"  note: {p.name}: column {j + 1} ({_one_line(h) or 'no header'}) holds {len(new)} designators that no "
                  f"line of the BOM has ({', '.join(sorted(new)[:3])} ...) and was not read: a second table or list?", file=sys.stderr)


_LCSC_NUMBER = re.compile(r"(?i)C\d{2,9}")
_LCSC_SHOP = re.compile(r"(?:(?:lcsc|szlcsc|jlc|jlcpcb|jlpcb)(?: (?:com|electronics|assembly))?(?: |$))+")   # on _norm: 'JLCPCB/LCSC'


def _lcsc_columns(df, headers, col):
    """[(column, the column with its supplier's name or None, True when title and cells alone say so)] of the unread columns
    of LCSC numbers under a title that is none of FIELDS['lcsc'] (audit 2026-12-22, P5: EasyEDA's 'Supplier Part' C25804 beside
    'Supplier' LCSC, 'Distributor code', 'JLCPCB #', 'jlc_pn'). C and digits alone is no LCSC number: C12 is a capacitor of
    the board, C001, C002 a house's own count. So a column of the board's designators is left, and one whose numbers lie close
    together (LCSC's are scattered over millions), unless its title is the shop's or the line names the shop beside it."""
    names, out = {}, []
    for j, h in enumerate(headers):
        m = re.fullmatch(r"(?:supplier|vendor|distributor)(?: name)?\s*(\d*)", _hnorm(h))
        if m:
            names.setdefault(m.group(1), j)
    refs = {t for c in (df.iloc[:, col["designator"]] if "designator" in col else ()) for t in re.split(r"[\s,;]+", str(c).upper())}
    for j, h in enumerate(headers):
        nh = _hnorm(_camel_header(h))
        shop, sold = re.search(r"\b(?:lcsc|szlcsc|jlc|jlcpcb|jlpcb)\b", nh), re.search(r"\b(?:supplier|vendor|distributor)\b", nh)
        cells = [c for c in (str(x).strip().upper() for x in df.iloc[:, j]) if re.search(r"\w", c)] \
            if j not in col.values() and (shop or sold or nh == "id") and not _ALTERNATE_HEADER.search(nh) else []
        codes = [c for c in cells if _LCSC_NUMBER.fullmatch(c)]
        if not codes or 2 * sum(c in refs for c in codes) >= len(codes):
            continue
        n = sorted({int(c[1:]) for c in codes})
        close = len(n) >= 3 and n[-1] - n[0] < 20 * len(n)
        if close and n[-1] < 1000:
            continue
        sure = not close and 10 * sum(len(c) > 4 for c in codes) >= 9 * len(cells)
        if shop or sold or sure and len(n) >= 3:
            out.append((j, None if shop else names.get(re.search(r"\d*$", nh).group()), bool(shop or sure)))
    return out


def _supplier_pairs(headers):
    """[(name column, part number column)] for Altium's 'Supplier 1' / 'Supplier Part Number 1' pairs."""
    names, pns = {}, {}
    for j, h in enumerate(headers):
        nh = _hnorm(h)
        m = re.fullmatch(r"(?:supplier|vendor|distributor)(?: name)?\s*(\d*)", nh)
        if m:
            names.setdefault(m.group(1), j)
        m = re.fullmatch(r"(?:supplier|vendor|distributor)\s*(?:part number|part no|pn|order code|order no|sku|no)\s*(\d*)", nh)
        if m:
            pns.setdefault(m.group(1), j)
    return [(names[k], pns[k]) for k in sorted(names) if k in pns]


_OR_EQ = re.compile(r"\s*[(\[]?\s*(?:or\s+(?:equivalent|equiv\.?|eq\.?|similar|equal)|o\.?\s*e\.?|or\s+eqv\.?)\s*[)\]]?\s*$", re.I)
_PN = re.compile(r"(?=.*\d)[A-Za-z0-9][A-Za-z0-9\-./#()+_]{3,}")
_PN_CELL = re.compile(r"(?=.*\d)[A-Za-z0-9][A-Za-z0-9\-./#()+_,]{3,}")       # Nexperia's 'MMBT3904,215' too


_QUOTES = {'"': '"', "'": "'", "‘": "’", "“": "”", "«": "»", "’": "’"}
_ALT_SEP = r"\s+(?:alt(?:ernate|ernative)?s?|2nd\s+source|second\s+source|sub(?:stitute)?)\s*[:.]\s*"
_MPN_DNP = re.compile(r"\s*(?:[(\[]\s*(?:dnp|dnf|dni|do\s*not\s*(?:populate|place|fit)|not\s*fitted|nf|np)\s*[)\]]|"
                      r"(?<=\s)(?:dnp|dnf|dni))\s*$", re.I)


def _mpn_marks(s):
    """Text around a part number that is not part of it, as typed into a BOM: a wrapping pair of quotes, Excel's
    leading text apostrophe ('0022232021), and a trailing full stop, comma, semicolon, colon or footnote star. A '+',
    '#' or '/' (MAX232ESE+, LT1086CT#PBF, LM358DR/NOPB) belongs to the number and stays. -> (text, what was dropped)."""
    t, gone = s.strip(), []
    while len(t) > 2 and t[0] in _QUOTES and t[-1] == _QUOTES[t[0]]:
        t, gone = t[1:-1].strip(), gone + ["the quotes around it"]
    if len(t) > 1 and t[0] in "'‘’" and t[1:2].isalnum() and t[-1] not in "'’":
        t, gone = t[1:], gone + ["Excel's text apostrophe"]
    end = re.search(r"[.,;:*]+$", t)
    if end and len(t) > len(end.group(0)) and t[:end.start()][-1:].isalnum():
        t, gone = t[:end.start()], gone + [f"the '{end.group(0)}' after it"]
    return t, gone


_MAKER_MPN_HEADER = re.compile(r"(?:manufacturer|mfr|mfg|maker|brand)\.?\s*(?:/|&|\+|\||\band\b)\s*"   # the raw
                               r"(?:mpn|p/?n|part(?:\s*(?:number|no\.?|num|#))?)", re.I)            # header, its '/'
                                                                  # kept: 'Manufacturer Part Number' is the MPN alone
_SKU_ND = re.compile(r"[A-Z0-9][A-Z0-9.#/()+_-]*-ND", re.I)


def distributor_sku(mpn):
    """The distributor whose order code a part number is ('DigiKey' for 'WM15144-ND', '490-3285-1-ND'), else ''.
    Only DigiKey's '-ND' ending is told apart: a Mouser or Farnell code looks like a maker's number."""
    return "DigiKey" if _SKU_ND.fullmatch(str(mpn or "").strip()) else ""


def _maker_words(words, pn=""):
    """True for the words before a part number in a 'Manufacturer/MPN' cell that name a maker ecadlib knows: one of
    its maker table ('3M', 'ON Semi', 'Nexperia'), a short or old name of one ('TI', 'Fairchild'), or the maker whose
    ordering code the part number pn is ('YAGEO' before CC0402KRX7R7BB104). Any other words are not taken as the
    maker (2026-11-23 review, a6 finding 7: 'Capacitor GRM188...', 'SMD LTST-...', 'See note BSS138' gave the makers
    Capacitor, SMD and See note, which went into the part's Manufacturer and steered the part search): the cell
    stays whole and the line is held for a person to write the maker and the part number in their own columns."""
    name = " ".join(words)
    if placeholder_mpn(name) or any(placeholder_mpn(w) for w in words):
        return False
    if any(P.same_maker(name, m) for m in P.MAKER_DOMAINS.values() if m):
        return True
    key = P.maker_key(name)
    if key and (key in P._MAKER_ALIAS or key in P._MAKER_ALIAS.values()):
        return True
    from .mpn_decode import decode
    series = ((decode(pn) or {}).get("series") or "").split()
    return any(P.same_maker(name, " ".join(series[:k])) for k in range(1, len(series) + 1))


def _maker_and_mpn(cell):
    """A 'Manufacturer/MPN' cell -> (part number, maker, [note]). 'YAGEO CC0402KRX7R7BB104' -> the number and YAGEO;
    'MTCONN MCTF-0403, Suntech ST-TF-003A' -> the first maker's part, the second named as an alternate. The part
    number is the last word, and only when it has a digit; a cell with one word is the part number alone; a cell
    that does not read that way is left as it is (and _split_mpn still looks at it)."""
    raw = str(cell or "").strip()
    chunks = [c.strip() for c in re.split(r",\s+", raw) if c.strip()]
    pairs = []
    for c in chunks:
        words = c.split()
        if len(words) == 1 and _PN_CELL.fullmatch(c):
            pairs.append(("", c))
        elif len(words) > 1 and _PN_CELL.fullmatch(words[-1]) and _maker_words(words[:-1], words[-1]) and \
                parse_value(words[-1]) is None and not _size_code(words[-1]):
            pairs.append((" ".join(words[:-1]), words[-1]))   # not 'Epson FC-135 32.768KA-AG0' (a number with a
        else:                                                  # space), 'Generic 10k 0603' (a value and a size)
            return raw, "", []
    if not pairs or all(not m for m, _ in pairs):
        return raw, "", []
    (mk, pn), alts = pairs[0], pairs[1:]
    note = [f"'{raw}': maker {mk} and part number {pn} read from the one cell" if mk else f"'{raw}': part number {pn}"]
    if alts:
        note[-1] += "; alternates " + ", ".join(f"{m} {n}".strip() for m, n in alts)
    return pn, mk, note


def _name_after(s):
    """'PN (NAME)', 'PN [NAME]', 'PN - NAME', 'PN , NAME', 'PN, NAME' -> (PN, NAME), else None: the first place the
    cell splits that way, NAME holding no comma or bracket. One pass over the cell: the pattern this replaces,
    (.+?)\\s*(?:[(\\[]\\s*([^()\\[\\]]+?)\\s*[)\\]]|\\s+[-–,]\\s*([^,()\\[\\]]+?)|,\\s*([^,()\\[\\]]+?)), took time that grew with the
    cube of a run of blanks (2,000 blanks: 12 s; review 2026-12-06 C4)."""
    if not s or "\n" in s:
        return None
    last = max(s.rfind(c) for c in ",()[]")                       # NAME starts after the last comma or bracket
    if s[-1] in ")]":                                             # PN (NAME): the bracket that closes at the end
        o = max(s.rfind(c, 0, len(s) - 1) for c in ",()[]" if c != ",")
        if o < 1 or s[o] not in "([":
            return None
        k, name = o, s[o + 1:-1].strip()
    elif last >= 1 and s[last] == ",":                            # PN, NAME: the last comma
        k, name = last, s[last + 1:].lstrip()
    else:                                                         # PN - NAME: the first dash with a blank before it
        k = next((i for i in range(max(last + 1, 2), len(s) - 1) if s[i] in "-–" and s[i - 1].isspace()), None)
        if k is None:
            return None
        name = s[k + 1:].lstrip()
    pn = s[:k].rstrip()
    return (pn, name) if pn and name else None


def _drop_maker(s, maker):
    """The line's own maker typed into its MPN cell ('Yageo RC0603FR-07470RL', 'C0603C104K5RACTU (KEMET)',
    'RK73H1JTTD1002F - KOA Speer') -> (part number, True). Only a name that is the Manufacturer cell's company
    (providers.same_maker) and only when a part number is left; another maker's name, a package or an ordering note
    in brackets stays (it may be part of the number, B2B-XH-A(LF)(SN), or a question for a person)."""
    if not maker or not str(maker).strip():
        return s, False
    m = _name_after(s)
    if m and P.same_maker(m[1], maker) and _PN_CELL.fullmatch(m[0]):
        return m[0], True
    words = s.split()
    for k in range(1, min(4, len(words))):
        if P.same_maker(" ".join(words[:k]), maker) and _PN_CELL.fullmatch(" ".join(words[k:])):
            return " ".join(words[k:]), True
    return s, False


def _split_mpn(mpn, maker="", places=0):
    """'A / B', 'A, B', 'A or B', 'A alt: B' -> ('A', [note], dnp); 'A or equivalent' -> ('A', [note], dnp); the marks
    around a number (_mpn_marks), the line's maker typed into the cell (_drop_maker) and a DNP mark after it
    ('A (DNP)': dnp True, as a Value '10k (DNF)' is) are dropped and said in the note; else (mpn, [], False)."""
    raw = mpn
    core, gone = _mpn_marks(mpn)
    notes, dnp = [], False
    m = _MPN_DNP.search(core)
    if m and m.start() > 0:
        core, dnp = core[:m.start()].strip(), True
        notes.append(f"'{raw}': the DNP mark after the part number makes the line not fitted")
    stripped = _OR_EQ.sub("", core).strip()
    if stripped != core.strip() and stripped:
        notes.append(f"'{raw}': 'or equivalent' dropped from the MPN")
    core = stripped or core.strip()
    parts = [x.strip() for x in re.split(r"\s+/\s+|\s*;\s*|,\s+|\s+or\s+|" + _ALT_SEP, core, flags=re.I) if x.strip()]
    from .mpn_decode import decode, listed_parts
    tight = [x.strip() for x in core.split(",")]           # 'RC0603FR-0710KL,RC0603FR-07100RL'; not 74HC4051D,653
    parts = tight if len(tight) > 1 and all(decode(x) for x in tight) else parts
    choice = re.search(r"(?i)\s(?:/|or)\s|" + _ALT_SEP, core)              # 'A / B', 'A or B': not one for each place
    if len(parts) > 1 and (differ := listed_parts(parts, 0 if choice else places, bool(choice) and places == 1)):
        core = parts[0]
        notes.append(f"the MPN cell lists different parts ({differ}): " + ("keep the number of the part to build in this cell" if places == 1
                     else "give each part its own BOM line"))
    elif len(parts) > 1 and all(_PN.fullmatch(x) for x in parts):
        core = parts[0]
        notes.append(f"MPN cell lists several part numbers ({raw.strip()}): {parts[0]} used, alternates "
                     f"{', '.join(parts[1:])}")
    core, mk = _drop_maker(core, maker)
    if mk:
        notes.append(f"'{raw}': the maker's name dropped from the MPN cell ({maker})")
    core, more = _mpn_marks(core)                   # 'X (KEMET).' / '"X" (DNP)': the marks left once the rest is gone
    if gone + more:
        notes.append(f"'{raw}': {', '.join(dict.fromkeys(gone + more))} dropped from the MPN")
    if maker_only_mpn(core, maker) or maker_only_mpn(raw, maker):   # 'onsemi:' / 'Texas Instruments': no part number
        notes = [n for n in notes if "dropped from the MPN" not in n]
        notes.append(f"the MPN cell holds {raw.strip()!r}, a maker's name or a label, not a part number: nothing was searched "
                     "or built from it; fill in the part number")
        return "", notes, dnp
    return core, notes, dnp


_SIZE_CODE = r"(?:01005|0201|0402|0603|0805|1206|1210|1812|2010|2512|2220|1005|1608|2012|3216|3225|4532|5025|6332)"
_VALUE_WORD = r"(?:\d+(?:[.,]\d+)?\s*[pnuµμmkKMG]?\s*(?:F|H|Ω|ohms?|R)?|\d*[pnuµμkKMGR]\d+|\d+(?:[.,]\d+)?\s*(?:%|V|W))"
_SIZE_VALUE_ITEM = re.compile(rf"(?:{_SIZE_CODE}|{_VALUE_WORD})", re.I)
_SIZE_VALUE_SEP = re.compile(r"\s*[,/;]?\s*")
SIZE_VALUE_MAX = 80                     # characters: a size-and-value cell ('0805, 4.7uF 10% 50V') is far shorter


def _size_value_cell(s):
    """True for a cell that is two or more chip sizes / values and nothing else, with spaces or one of , / ; between
    them ('0805, 4.7uF', '0603 10 ohm', '1608 330', '4,7uF 0805'). Walked item by item from each place an item can
    start, each place looked at once: as one pattern with a repeat (2026-11-23 review, a6 finding 5) every '0603'
    could be a size or a value, a cell of n of them that did not fit was tried 2^n ways, and 24 took half a minute.
    A cell over SIZE_VALUE_MAX characters is not such a cell."""
    n = len(s)
    if n > SIZE_VALUE_MAX:
        return False
    starts, seen = [(0, 0)], {(0, 0)}                    # (where the next item starts, items before it: 0, 1 or 2+)
    while starts:
        i, k = starts.pop()
        for j in range(i + 1, n + 1):
            if s[j - 1].isspace() or not _SIZE_VALUE_ITEM.fullmatch(s, i, j):   # (an item's own trailing space is
                continue                                                        # the separator's)
            if j == n:
                if k >= 1:
                    return True
                continue
            e = _SIZE_VALUE_SEP.match(s, j).end()
            if e > j and (e, min(k + 1, 2)) not in seen:
                seen.add((e, min(k + 1, 2)))
                starts.append((e, min(k + 1, 2)))
    return False


# --- a part number in a column no field reads (review 2026-12-06, B1) ------------------------------------------------
# a column whose header names a part or order number ('MAN PART NUMBER', 'Vendor Part', 'Order Code', 'Mfg P/N', 'SKU',
# 'Artikelnummer', 'Digi-Key', 'IPN'): a shorter code counts there (an LCSC 'C25804', a Farnell '1759037')
_PN_HEADER = re.compile(r"(?<![a-z])(?:part|parts|number|no|nr|num|pn|p n|mpn|ipn|code|order|sku|item|article|art|"
                        r"\w*nummer|digi ?key|mouser|farnell|newark|element ?14|rs|tme|arrow|avnet|lcsc|jlc|jlcpcb)"
                        r"(?![a-z])")
# a column that says something else about the part than its number: how many, what it costs, where it sits, a link, a
# date, an electrical rating, the value, the land, whether it is fitted, the board, where it is stocked, customs
_NOT_PN_HEADER = re.compile(
    r"(?<![a-z])(?:qty|qnty|quantity|quantities|count|pcs|pieces|menge|anzahl|stuck|stueck|units?|"
    r"price|prices|cost|costs|subtotal|total|amount|currency|usd|eur|gbp|cny|rmb|budget|"
    r"x|y|rot|rotation|angle|orientation|layer|side|"
    r"url|urls|link|links|website|web|datasheet|data sheet|doc|docs|documentation|pdf|"
    r"date|time|created|modified|updated|timestamp|tstamp|uuid|guid|path|sheetpath|"
    r"tolerance|tol|voltage|volt|volts|rating|rated|power|watt|watts|wattage|current|dielectric|tempco|temp|"
    r"temperature|tc|tcr|esr|material|"
    r"value|val|capacitance|resistance|inductance|impedance|frequency|freq|"
    r"footprint|footprints|package|pkg|case|size|pattern|land|decal|outline|gehause|bauform|housing|dimensions?|"
    r"height|length|width|pitch|mount|mounting|"
    r"dnp|dnf|dni|fitted|fit|populate|populated|assembly|assemble|assembled|smd|tht|"
    r"rev|revision|version|variant|board|pcb|project|"
    r"stock|inventory|bin|location|shelf|drawer|box|storage|warehouse|lager|lagerort|"
    r"hs|hts|eccn|tariff|customs|coo|country|origin|rohs|reach|life ?cycle|status|lead ?time|moq|spq|"
    r"net|nets|net ?name|signal|function|purpose|usage|sheet ?(?:name|file|path|number|no)?|page|schematic|weight|"
    r"drawing|dwg|document|serial|lot|batch|po|purchase|invoice|job|work order|quote|rfq|commodity|"
    r"taric|pins?|pads?|author|designer|engineer|(?:checked|approved|drawn|released) by|"
    r"ts|pack|import|imports|imported)"
    r"(?![a-z])")
# round 2: a header that names the part's number outright ('Current Part Number', 'Material No.', 'Temp PN', 'Part
# Number (Rev B)') is looked at though one of its other words is in the list above; a stock, paperwork, status,
# variant, link, quantity or price column is not, whatever number word it carries ('Stock Number', 'RS Stock No.')
_PART_NO_HEADER = re.compile(r"(?<![a-z])(?:(?:part|parts|material|article) ?(?:number|no|nr|num)|pn|mpn|ipn)(?![a-z])")
_NEVER_PN_HEADER = re.compile(r"(?<![a-z])(?:stock|inventory|bin|lot|batch|po|job|status|variant|datasheet|data sheet|"
                              r"link|links|url|urls|serial|qty|qnty|quantity|quantities|count|pcs|price|prices|cost|"
                              r"costs|total|date|invoice|quote|rfq|drawing|dwg|document)(?![a-z])")
# review 2026-12-06, round 2: whether a distributor's order code in an unread column holds a line with no part number
# is the owner's decision (250 of 8,329 real ready parts carry one). False: it does not, as before the review. True:
# it does (it names one part the tool cannot check). An LCSC code (C and digits) never holds.
HOLD_ORDER_CODES = False
# a column of a distributor's order codes by its header ('Digi-Key_PN', 'DK', 'Mouser Part Number', 'Vendorpart',
# 'Supplier Part', 'Order Code', 'JLPCB#'). Only a token of a distributor's own form is an order code there
# (_order_code): a bare maker's part number under such a header is still a part number
_DIST_HEADER = re.compile(r"(?<![a-z])(?:digi ?key\w*|dk|mouser\w*|farnell|newark|element ?14|rs|tme|arrow|avnet|lcsc|jlc|"
                          r"jlcpcb|jlpcb|vendor\w*|supplier\w*|distributor\w*|order)(?![a-z])")
_LCSC_CODE = re.compile(r"(?i)C\d{3,}")
_MD_LINK = re.compile(r"\[([^\[\]]*)\]\(<?(https?://(?:[^\s<>()]|\([^\s<>()]*\))+)>?\)")
_LCSC_LINK = re.compile(r"(?i)https?://(?:[\w-]+\.)*(?:lcsc|szlcsc|jlcpcb|jlc)\.com/(?:(?![,;|/&+]?https?://)\S)*")


def _linked(f, cell):
    """A cell made of links alone, as the field f reads it: the text of a Markdown link ('[RC0603FR-0710KL](https://...)'),
    for the datasheet its address, for the LCSC number the one in a page address of LCSC's or JLCPCB's shop
    ('https://www.lcsc.com/product-detail/C98220.html'). Of several links every one is read, with what stands between them
    ('RC0603FR-0710KL,RC0603FR-071KL'), so the cell is judged like the same list typed. Any other cell comes back as it is."""
    def number(url):
        for part in url.split("?", 1):                            # the page's own name before the search it came from
            codes = re.findall(r"(?i)(?<![A-Z0-9])C\d{3,}(?![A-Z0-9])", part)
            if codes:
                return codes[-1]                                  # '..._TDK-C4532X7R1C226MT000N_C342632.html'
        return ""

    def text(m):
        shown = m.group(1).strip()
        return shown if f != "lcsc" or _LCSC_CODE.fullmatch(shown) or not _LCSC_LINK.fullmatch(m.group(2)) else number(m.group(2)) or shown

    if (first := _MD_LINK.search(cell)) and not re.sub(r"[\s,;|/&+]+", "", _MD_LINK.sub("", cell)):
        return first.group(2) if f == "datasheet" else _MD_LINK.sub(text, re.sub(r"\)(?=\[)", "),", cell)).strip()
    if f == "lcsc" and _LCSC_LINK.search(cell) and not re.sub(r"[\s,;|/&+]+", "", _LCSC_LINK.sub("", cell)):
        return _LCSC_LINK.sub(lambda m: number(m.group()) or m.group(), cell).strip()
    return cell


_FILE_WORD = re.compile(r"(?i).*\.(?:kicad_(?:pcb|sch|mod|sym|pro|wks)|step|stp|wrl|igs|iges|pdf|sch|schdoc|pcbdoc|pcblib|"
                        r"schlib|prjpcb|brd|lbr|dsn|dxf|dwg|csv|tsv|xlsx?|ods|txt|md|png|jpe?g|svg|html?|zip|gbr|json|xml)")
_WEB_WORD = re.compile(r"(?i)\b(?:https?|ftp)://\S+|\bwww\.\S+|\S+\.(?:com|net|org|cn|de)/\S*")


def _order_code(t, dist_header=False, mouser=False):
    """The distributor whose own order-code form the token t has, else '': DigiKey's '-ND' ending under any header;
    under a header that names a distributor, a supplier or an order (_DIST_HEADER) also 5 to 8 digits alone or
    3 digits, a dash and 3 or 4 (Farnell, RS, Newark), Newark's '14M2037' and Farnell's '1773505RL', and, where the header or another cell of the line names
    Mouser, Mouser's two or three digits and a dash before the maker's number ('603-RC0603FR-0710KL'). Anything
    else under such a header ('TAJA106K016RNJ', 12 digits, '581-...' with nothing naming Mouser) is no order code."""
    if distributor_sku(t):
        return "DigiKey"
    if dist_header:
        if re.fullmatch(r"\d{5,8}|\d{7}RL|\d\d[A-Z]\d{4}|\d{3}-\d{3,4}", t):
            return "Farnell / RS"
        if mouser and re.fullmatch(r"\d{2,3}-[A-Za-z0-9][-A-Za-z0-9_./#+]*", t):
            return "Mouser"
    return ""
_PN_SPLIT = re.compile(r"[\s,;:/()\[\]{}|=\"'<>]+")
_SCRIPT_EDGE = re.compile("(?<=[\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])(?=[A-Za-z0-9])|"     # a number written into a sentence
                          "(?<=[A-Za-z0-9])(?=[\u0400-\u04ff\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af])")      # with no spaces ('改用BSS138')
_DIELECTRIC = r"(?:[XYZ]\d[A-Z]|C0G|COG|NP0|NPO|U2J|C0H|CH)"
# one piece of a token that only describes the part: a word, a number, a number with a unit (50V, 100ppm, 1608Metric),
# a value (4k7), a dielectric, a size given as AxB, a KiCad pitch / length (P2.54mm)
_SPEC_PIECE = re.compile(rf"(?i)(?:[a-z]+|[±+~]?\d+(?:[.,]\d+)?|[±+~]?\d+(?:[.,]\d+)?[a-zµμΩ°%]{{1,6}}|{_DIELECTRIC}|"
                         r"\d+(?:\.\d+)?x\d+(?:\.\d+)?(?:x\d+(?:\.\d+)?)?(?:mm)?|[a-z]{1,3}\d+(?:\.\d+)?mm|"
                         r"\d{1,3}[pnuµμrkmv]\d{1,3}[fh]?)")       # 4k7, 1n5, a rail's 3V3
# ... with a unit that is one (round 2): '4816P', '103LF', '0710KL' are pieces of a part number, not 4816 of a unit
_SPEC_UNIT = (r"(?:%|ppm|ppmk|v|vdc|vac|kv|mv|a|ma|ua|µa|w|mw|kw|f|pf|nf|uf|µf|μf|mf|h|nh|uh|µh|μh|mh|r|k|m|g|ohm|ohms|"
              r"kohm|mohm|Ω|kΩ|mΩ|hz|khz|mhz|ghz|mm|cm|um|µm|mil|mils|in|inch|c|°c|°|deg|metric|pin|pins|p|pos|way|pol|"
              r"s|ms|us|ns|db|dbm|mcd|lm|nm|awg|oz|bit|bits|mah|ah|wh|x)")
_SPEC_PIECE_UNITS = re.compile(rf"(?i)(?:[a-z]+|[±+~]?\d+(?:[.,]\d+)?|[±+~]?\d+(?:[.,]\d+)?{_SPEC_UNIT}|{_DIELECTRIC}|"
                               r"\d+(?:\.\d+)?x\d+(?:\.\d+)?(?:x\d+(?:\.\d+)?)?(?:mm)?|[a-z]{1,3}\d+(?:\.\d+)?mm|"
                               r"\d{1,3}[pnuµμrkmv]\d{1,3}[fh]?)")
_REF_LIKE = re.compile(r"[A-Za-z]{1,5}\d{1,4}[A-Za-z]?")          # 'R12', 'U3A', 'AN4545', 'ISO9001', 'SPI1'
_STANDARD_WORD = re.compile(r"(?i)(?:AEC-?Q\d+|UL-?\d+\w*(?:-\w+)?|IPC-?\w+|MIL-\w+(?:-\w+)*|ISO-?\d+\w*|IEC-?\d+\w*(?:-\d+)*|"
                            r"EN-?\d+\w*(?:-\d+)*|JESD-?\w+|EIA-?\w+|RoHS\w*|REACH\w*|USB\d(?:\.\d)?\w?|IP\d\d\w?)")
_DATE_WORD = re.compile(r"(?i)\d{1,2}[-.][a-z]{3,9}[-.]\d{2,4}|[a-z]{3,9}[-.]\d{1,2}[-.]\d{2,4}|\d{4}-\d{2}-\d{2}t[\d.:+-]*z?")
_RAIL_WORD = re.compile(r"(?i)[AD]?V(?:DD|CC|EE|BAT|BUS|SYS|IO|REF|IN|OUT)[A-Z]{0,3}_?\d{1,2}[PV]\d{1,2}[A-Z]{0,3}"
                        r"(?:_[A-Z]+\d?)*")                       # a supply's name with its voltage: 'VDD3P3_RTC'
_UUID_WORD = re.compile(r"(?i)[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{16,}")


def _spec_token(t, refs=False, units=False):
    """True for a token that only describes a part: its pieces between - and _ are all words, numbers, numbers with
    a unit, values, sizes or dielectrics, and not all bare numbers ('X7R-50V', 'RES-0603-10K', 'C_0603_1608Metric',
    'Conn_01x04', 'CAP-CER-100nF-50V'). A maker's part number has a piece that is none of these ('RC0603FR-0710KL').
    refs: a piece shaped like a designator, a pin or a signal (letters, then digits, one letter: 'U12', 'Pad1',
    'SPI1', 'ESP32') describes too ('C12-Pad1', 'U3-pin4', 'ESP32-C3' in a note).
    units (round 2, _unread_part_number): a number's unit must be one ('50V', '100ppm', '1608Metric'): letter-digit
    pieces made '4816P-1-103LF' and '4609X-101-103LF' (resistor arrays) read as a description."""
    from . import stdparts as SP
    pieces = [x for x in re.split(r"[-_]+", t) if x]
    if not pieces or all(re.fullmatch(r"\d+(?:[.,]\d+)?", x) for x in pieces):
        return False
    piece = _SPEC_PIECE_UNITS if units else _SPEC_PIECE
    sized = lambda x: any(x[:k].isalpha() and SP.chip_size(x[k:]) for k in (1, 2, 3))   # EAGLE's 'C-EUC0805': C-EU, C0805
    return all(piece.fullmatch(x) or _VALUE_ONLY.fullmatch(x) or SP.chip_size(x) or units and sized(x)
               or refs and _REF_LIKE.fullmatch(x) for x in pieces)


def _ref_token(t):
    """True for a token whose pieces between - and _ are all words or shaped like a designator, a pin or a signal
    ('U12', 'R1_A1', 'C12-Pad1', 'U3-pin4', 'ESP32-C3', 'AN4545'), with one such piece at least."""
    pieces = [x for x in re.split(r"[-_]+", t) if x]
    return bool(pieces) and all(re.fullmatch(r"[A-Za-z]+", x) or _REF_LIKE.fullmatch(x) for x in pieces) \
        and any(_REF_LIKE.fullmatch(x) for x in pieces)


# what tells two columns of one field apart ('Old Value' and 'New Value', 'Rev A' and 'Rev B', 'Was' and 'Now', 'Value 2')
_WHICH_ONE = re.compile(r"\b(?:old|new|original|orig|previous|prev|former|was|now|before|after|current|updated|latest|final|first|second|"
                        r"1st|2nd|rev(?:ision)?(?: (?:[a-z]|\d+))?|\d)\b")


def _twins(headers, j, field):
    """The columns that give the same field as column j: under the same header, or under that field's own name with an
    'old', 'new', 'Rev B' or a number to tell it apart (for the Value also one that is nothing but that: 'Was'). WEBENCH's
    'Attribute 1 Value' (100nF) and 'Attribute 2 Value' (its 0.28 Ohm) are two fields."""
    words = [re.sub(r"(?<=[a-z])(?=\d+$)", " ", _hnorm(h)) for h in headers]
    bare = [" ".join(_WHICH_ONE.sub(" ", w).split()) for w in words]
    return [i for i, w in enumerate(words) if i != j and w and (
        w == words[j] or bare[i] == bare[j] and _FIELD_OF.get(bare[i]) == field or field == "value" and not bare[i])]


def _twin_differs(field, cell, other, header):
    """The cells of two columns of one field (_twins) name two values or two footprints. A bare number under 'Rev B' or
    'Now' may be a count, so there only a value with its unit says so."""
    if not cell or placeholder_mpn(other) or _hnorm(other) in _FIELD_OF or cell.casefold() == other.casefold():
        return False                                              # ('Value' under VALUE: a library's blank attribute)
    if field == "footprint":
        return _packages_clash(cell, other)
    if _norm(header) == "comment":                                # Altium: Value 2.2uF, Comment 0.1uF ('28015d7876': the
        return bool(_VALUE_ONLY.fullmatch(other.strip())) and _values_differ(cell, other)     # drawing shows the Comment)
    a, b = parse_value(cell), parse_value(other)
    if (a is None) != (b is None):                                # a name and its rating: '1N4148WS' and '250mA/100V'
        return False
    if a is None:                                                 # two names: 'LM358' and 'LM358DR' are one part
        a, b = (re.sub(r"[\W_]+", "", x).casefold() for x in (cell, other))
        return not (a in b or b in a) and "val" in _hnorm(header)
    return _values_differ(cell, other) and ("val" in _hnorm(header) or bool(re.search(r"[^\W\d_]", other)))


def _names_two(d, note, field, title, other, cell):
    """Hold a line whose Value (or footprint) is one thing under one title and another under a second."""
    hold = (f"the BOM line's {field.capitalize()} names more than one {field}: {title!r} says {d[field][:40]!r} and "
            f"{other!r} says {cell[:40]!r}: leave the right one, or name its column in [bom.columns]")
    note.append(hold)
    d["bom_hold"] = f"{d['bom_hold']}; {hold}" if d.get("bom_hold") else hold


# a column whose value is another one than the part's, by its title: the least, the worked out, the sum, a proposal, a stray resistance
_NOT_THE_VALUE = re.compile(r"\b(?:min|minimum|max|maximum|calc\w*|theor\w*|ideal|target|sim\w*|total|sum|measured|actual|parallel|series|load|source|"
                            r"options?|proposed|suggest\w*|tol\w*|range|limit|esr|dcr|impedance|contact|insulation|leakage|r ?ds\w*)\b")


def _of_the_part(header):
    """Whether a column that is read into no field can say what the part itself is, by its title: not an alternate's, not what
    is wired to it, not where or when it is bought (admin_header; a note can)."""
    from .mpn_decode import _CIRCUIT_HEADER, _ELSEWHERE_HEADER
    from .stdparts import _NOTE_HEADER
    head = _fold(_camel_header(header))
    return not any(x.search(head) for x in (_ALTERNATE_HEADER, _CIRCUIT_HEADER, _ELSEWHERE_HEADER, _NOT_THE_VALUE)) and \
        (bool(_NOTE_HEADER.search(head)) or not admin_header(header))


# a title that gives the unit of the bare numbers under it: 'Resistance (kOhm)', 'Capacitance [uF]'
_UNIT_HEADER = re.compile(r"(?<![A-Za-z])([kKMmpnu\u00b5\u03bc]?) ?((?i:ohms?)|[\u03a9\u2126]|[FH])(?![A-Za-z])")
# the kind of part whose value a column holds by its title alone, for a list with a column for each kind ('Resistance', 'Capacitance (uF)')
_QUANTITY = {"R": r"resist(?:ance|encia|enza)|widerstand(?:swert)?|\u963b\u503c|\u7535\u963b\u503c?", "C": r"capacit(?:ance|ancia|e|a)|capacidade?|kapazitat|\u5bb9\u503c|\u7535\u5bb9\u503c?",
             "L": r"induct(?:ance|ancia)|indutancia|induttanza|induktivitat|\u611f\u503c|\u7535\u611f\u503c?"}


def _quantity_of(header):
    """'R', 'C' or 'L' for a title that is resistance, capacitance or inductance and at most its unit, else ''. ('Capacitance @ Frequency',
    'Insulation Resistance' and 'ESR (Equivalent Series Resistance)' say something else about the part.)"""
    title = _fold(re.sub(r"[\s_,/(\[{]*(?:in[\s_]+)?" + _UNIT_HEADER.pattern + r"[\s)\]}]*$", "", str(header))).strip()
    return next((k for k, words in _QUANTITY.items() if re.fullmatch(rf"(?:nominal |rated )?(?:{words})(?: value)?", title)), "")


def _another_value(line, cell, header=""):
    """The cell is a value of the line's own kind and nothing else ('100k' on R1, '100' under 'Resistance (kOhm)'), or names one in a
    column that describes the part ('100k 1%' under Spec), and not the one its Value names. 4.99k is 5k."""
    from .altium_export import description_values
    from .mpn_decode import _SPEC_HEADER, value_reads
    kind = re.match(r"[A-Z]*", str(line.get("designator") or "").strip().upper())[0]
    cat, cell = {"R": "Resistors", "C": "Capacitors", "L": "Inductors"}.get(kind), str(cell).strip()
    unit = _UNIT_HEADER.search(str(header)) if re.fullmatch(r"\d+(?:[.,]\d+)?", cell) else None
    if not cat:
        return False
    if unit:
        says = [parse_value(cell + unit[1] + unit[2])] if _value_class("1" + unit[1] + unit[2]) == kind else []
    elif _VALUE_ONLY.fullmatch(cell):
        says = [parse_value(cell) if parse_value(cell) is not None else parse_value(cell.lower())] if _value_class(cell) == kind else []
    else:
        says = [float(v) for c, v in description_values(cell, cat) if c == cat] if _SPEC_HEADER.search(_fold(_camel_header(header))) else []
    reads = value_reads(str(line.get("value") or "").strip(), cat) if any(says) else ()
    return bool(reads) and all(abs(a - b) > 0.011 * max(a, b) for a in reads for b in says if b is not None)


_PACKAGE_HEADER = re.compile(r"\b(?:packages?|pkg|case|size|footprints?|outline|dimensions?|dimensioni|abmessung(?:en)?|baugro(?:ss|\u00df)e|taille|tamano|"
                             r"body|format|form ?factor|obudowa|korpus|corpo|corps|cuerpo|housing|enclosure|корпус|размер|尺寸)\b")
_NO_PACKAGE_HEADER = re.compile(r"\b(?:qty|quantit(?:y|ies)|count|min|minimum|reel|tape|tray|box|weight|height|power|lens|board|panel|"
                                r"(?:pcb|lot|batch|page|pack|order|file|font|sheet) size)\b")


def package_cells(line):
    """[(header, text)] of a line's cells under a second title for its package ('Package', 'Size', 'Case Code (Metric)'), a metric
    size code as its inch code: a person wrote the package down twice, and the two may not agree (audit 2026-12-22)."""
    out = []
    for h, v in other_cells(line).items():
        nh = _hnorm(_camel_header(h))
        if not _PACKAGE_HEADER.search(f"{nh} {_fold(h)}") or _NO_PACKAGE_HEADER.search(nh) or _ALTERNATE_HEADER.search(nh):
            continue
        for cell in v.split(" | "):
            cell = re.sub(r"^\s*(\d{3})\s*$", r"0\1", cell)                         # (Excel's 402)
            read = metric_size(cell, h)[0] if metric_header(nh) else mixed_size(cell, h)[0] or (cell if not mixed_header(nh) else "")
            out += [(h, read)] if read.strip() else []
    return out


def _packages_clash(a, b):
    """Two footprint cells of one line name two packages for sure: two the tool knows, or a chip size and a body in mm that
    is no chip's ('L_0402_1005Metric' and 'SMD,4.5x4.1mm'). Most second columns say the same another way or nothing
    ('SOP65P490X110-8N' and 'VSSOP-8 Texas Instruments', 'C_0402_1005Metric' and Excel's 402, 'SMD', 'None')."""
    from . import stdparts as SP
    from .altium_export import _distributor_alias, _land_canon, lands_differ
    a, b = (re.sub(r"^(\d{3})$", r"0\1", str(x).split(":")[-1].strip()) for x in (a, b))
    x, y = (package_of(_land_canon(_distributor_alias(t))) or SP._chip_dims(t) or
            ("mm" if re.search(r"\d\s*[x\u00d7*]\s*[A-Z]?\d+(?:\.\d+)?\s*mm", t, re.I) else "") for t in (a, b))
    if "mm" in (x, y):
        return bool(re.fullmatch(r"\d{4}", x if y == "mm" else y))
    return bool(x and y) and not x.startswith(y) and not y.startswith(x) and lands_differ(a, b)


def _shared_cells(df, columns, vj):
    """{(column, cell)} for the cells of the unmapped `columns` that lines of three or more different Values share
    (column vj): a board or project number, a purchase order, an author. One part number is one value, so such a
    cell names no part of any one of those lines. Values are compared as numbers where they read ('0.1uF' is
    '100nF'), else as text; nothing when there is no Value column."""
    if vj is None or not columns:
        return set()
    seen = {}
    for row in df.to_numpy():
        v = str(row[vj]).strip() if vj < len(row) else ""
        if not v:
            continue
        num = parse_value(v)
        if num is None:
            num = parse_value(v.lower())
        key = f"{num:.6g}" if num is not None else re.sub(r"\s+", "", v.lower())
        for j in columns:
            c = str(row[j]).strip() if j < len(row) else ""
            if c:
                seen.setdefault((j, c), set()).add(key)
    return {k for k, vals in seen.items() if len(vals) >= 3}


def _has_part_number(d):
    """True when a BOM line names its part by a number the tool reads: an MPN that is no placeholder, or a Value that
    is itself a part number (an IC's 'STM32F103C8T6', a diode's '1N4148': part_numbers takes it as the MPN
    candidate), not a value with a rating or a size."""
    m = str(d.get("mpn") or "").strip()
    if m and not placeholder_mpn(m):
        return True
    v = str(d.get("value") or "").strip()
    return bool(len(v) >= 4 and parse_value(v) is None and re.search(r"[A-Za-z]", v) and re.search(r"\d", v)
                and " " not in v and not KICAD_GENERIC.fullmatch(v) and not _VALUE_ONLY.match(v)
                and not _spec_token(v) and not _package_word(v))   # not '10uF/16V', 'X7R-50V', '0603'


def _unread_part_number(header, cell, taken=(), elsewhere=(), mouser=False, maker_only=False):
    """The token of an unmapped cell that reads like a part number, or None. Looked at for a line that ends with no
    part number, in every column the reader maps to no field, whatever its header (review 2026-12-06, B1: the
    11-25 fix asked for a header naming a part number and a one-word cell, so 'Manufacturer Ref', 'Artikelnummer',
    'Alternate', 'AVX TAJA106K016RNJ' and an empty MPN cell still released a tantalum as a ceramic chip).
    Not looked at: a column that says something else by its header (_NOT_PN_HEADER: quantity, price, placement,
    link, date, rating, value, land, DNP, board, stock place, customs, the paperwork; unless the header names the
    part's number outright, _PART_NO_HEADER), a schematic symbol's column, a generic symbol's name, and (read_bom) a
    cell that lines of three or more different values share (a board or project number, an order number, a name: no
    part of any one of them). A web address is taken out of the cell; the rest is cut at spaces , ; : / ( ) and each
    token is asked:
      * any column: _part_number_shape (6+ characters, 2 letters, 2 digits, no value / size / package), or 8+ digits
        and nothing else (Wurth 865080540001); never a describing token (_spec_token with real units: 'X7R-50V',
        'RES-0603-10K'), a standard ('AEC-Q200'), a supply's name ('VDD3P3'), a file name, a date or a UUID,
        nor, in a cell of three or more words, a designator, pin or signal (_ref_token: 'see U12-pin4 and AN4545');
      * a column whose header names a part or order number (_PN_HEADER; also a distributor's name, 'IPN',
        '...nummer'): also a code of 4+ characters with a letter and a digit ('T491A'), digits with dashes or
        dots (6+ digits: '100-00123'), and 5+ digits alone.
    Round 2 (the review of this fix on 1,550 real BOMs):
      * an LCSC code (C and digits) is never a part number here, under any header;
      * a distributor's order code (_order_code) holds only when HOLD_ORDER_CODES is set (the owner's decision);
      * a token that is the Value or MPN of another line of the BOM whose designators are of another kind (elsewhere:
        upper-case tokens) names that line's part ('MCP73831 charge current setting' on a resistor);
      * maker_only (a column with no header, a second designator or counter column: 'Item', 'Parts', 'Reference'):
        only the first rule, and never a designator-shaped token.
    taken: what the line already reads (its LCSC / DigiKey code, its designators), upper case.
    mouser: another cell of the line names Mouser (a supplier pair)."""
    cell = str(cell or "").strip()
    if not cell or len(cell) > SAID_CELL_MAX:
        return None
    nh = _hnorm(_camel_header(header))
    if _NOT_PN_HEADER.search(nh) and not (_PART_NO_HEADER.search(nh) and not _NEVER_PN_HEADER.search(nh)) \
            or symbol_header(_camel_header(header)):
        return None
    pn_header = bool(_PN_HEADER.search(nh)) and not maker_only
    dist_header = bool(_DIST_HEADER.search(nh))
    mouser = mouser or "mouser" in nh
    if placeholder_mpn(cell) or cell.upper() in taken:
        return None
    from .altium_project import is_vault_id
    if GENERIC_LIBREF.fullmatch(cell) and not re.search(r"\d{3}", cell) or KICAD_GENERIC.fullmatch(cell) or is_vault_id(cell):
        return None                                        # Altium's 'DesignItemId' Res1 / Cap Pol1 / CMP-1035-02800-1
    cell = _SCRIPT_EDGE.sub(" ", _WEB_WORD.sub(" ", cell))   # a web address names no part of the line; what stands
    prose = len(cell.split()) >= 3                         # beside it may ('TAJA106K016RNJ see https://...')
    for tok in _PN_SPLIT.split(cell):
        t = tok.strip(".-_*#+!?")
        if len(t) < 4 or len(t) > 60 or t.upper() in taken:
            continue
        if _UUID_WORD.fullmatch(t) or _DATE_WORD.fullmatch(t) or _STANDARD_WORD.fullmatch(t) or _FILE_WORD.fullmatch(t) \
                or _LCSC_CODE.fullmatch(t) or _RAIL_WORD.fullmatch(t):
            continue
        if _order_code(t, dist_header, mouser) and not HOLD_ORDER_CODES:
            continue
        if maker_only:
            hit = _part_number_shape(t) and not _spec_token(t, units=True) and not _ref_token(t)
        else:
            hit = bool(re.fullmatch(r"\d{8,}", t)) and not re.fullmatch(           # (not a date written 20240115)
                r"(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])(?:\d{4,6})?", t) \
                or bool(distributor_sku(t))                # a DigiKey order code: it names one part
            hit = hit or _part_number_shape(t) and not _spec_token(t, units=True) and not (prose and _ref_token(t))
            if not hit and pn_header and not _spec_token(t) and not _VALUE_ONLY.fullmatch(t) and not _not_a_part_number(t) \
                    and not _package_word(t):
                hit = bool(re.fullmatch(r"\d{5,}", t)) or bool(re.fullmatch(r"\d+(?:[-.]\d+)+", t)) \
                    and sum(c.isdigit() for c in t) >= 6 and not re.fullmatch(r"\d{1,4}[-.]\d{1,2}[-.]\d{1,4}", t) \
                    or bool(re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9_./#+]*", t) and re.search(r"[A-Za-z]", t) and re.search(r"\d", t))
        if hit and t.upper() not in elsewhere:
            return t
    return None


def _part_kinds(designator):
    """The part classes the designators of one line name, as the tool files them (altium_export.CATEGORY: R, C, L,
    D / LED, Q, Y, J / P / CN / JP, U / IC), by each designator's whole letter prefix ('R1', 'R_AUX1', 'R?', 'R'). A prefix the tool files
    nowhere ('COL1', 'ROW1' of a key matrix, 'RN1') counts as no other kind, and letters after the number are not
    a prefix ('R1_A1', 'R1A')."""
    from .altium_export import CATEGORY
    out = {}
    for t in re.split(r"[\s,;/&+\-]+", str(designator or "")):
        m = re.match(r"([A-Za-z]+)(?:[\d_?*]|$)", t)
        cat = CATEGORY.get(m.group(1).upper()) if m else None
        if cat:
            out.setdefault(cat, m.group(1).upper())
    return out


class _OtherLines:
    """The Values and MPNs of the other lines of a BOM whose designators are of another kind than this line's:
    `token in _OtherLines(named, row label, this line's designator prefixes)`."""
    def __init__(self, named, idx, own):
        self.named, self.idx, self.own = named, idx, own

    def __contains__(self, t):
        if not self.own:
            return False
        other = lambda rows: any(i != self.idx and c and not (self.own & c) for i, c in rows)
        if other(self.named.get(t, ())):
            return True                                   # ... or the family that line's part number begins with
        return len(t) >= 6 and any(k.startswith(t) and other(rows) for k, rows in self.named.items())   # ('MCP73831' of
        #                                                   'MCP73831T-2ACI/OT')


def _elsewhere(df, col):
    """{upper-case Value or MPN cell: [(row label, the row's designator prefixes)]} of a BOM (_unread_part_number)."""
    out = {}
    dj = col.get("designator")
    for f in ("value", "mpn"):
        j = col.get(f)
        if j is None or j >= df.shape[1]:
            continue
        for pos, c in enumerate(df.iloc[:, j]):
            c = str(c).strip().upper()
            if len(c) < 4:
                continue
            kinds = _classes(str(df.iat[pos, dj])) if dj is not None else set()
            for t in {c} | {x.strip(".-_*#+!?") for x in _PN_SPLIT.split(c)}:     # 'MCP73831T-2ACI/OT' is cut at the /
                if len(t) >= 4:
                    out.setdefault(t, []).append((df.index[pos], kinds))
    return out


_PACKAGE_WORD = re.compile(r"(?i)(?:SOT|SOD|SOIC|SOP|SSOP|TSSOP|MSOP|QFN|DFN|QFP|LQFP|TQFP|BGA|SMA|SMB|SMC|DO|TO|SC|"
                           r"MELF|DIP|CAP|RES|IND|LED)[-_ ]?\d")


def _package_word(s):
    """True for a package, chip size or footprint name ('SOT-23', 'C_0603_1608Metric', '0603')."""
    from . import stdparts as SP
    return bool(SP.chip_size(s) or _PACKAGE_WORD.match(s))


def _part_number_shape(s):
    """A cell that reads like a maker's part number: one word of letters and digits (- _ . / # + allowed), at least 6
    characters with 2 letters and 2 digits, and no value, chip size, web address or DNP mark ('TAJA106K016RNJ',
    'T491A106K016AT', 'GRM188R61A106KE69D'; not '10uF', '0603', '4K7', 'B12', 'X7R')."""
    s = str(s or "").strip()
    if len(s) < 6 or len(s) > 60 or not re.fullmatch(r"[A-Za-z0-9][-A-Za-z0-9_./#+]*", s) or "//" in s:
        return False
    if sum(ch.isalpha() for ch in s) < 2 or sum(ch.isdigit() for ch in s) < 2:
        return False
    if distributor_sku(s) or re.search(r"(?i)\.(?:pdf|html?|com|net|org)\b|^www\.", s):
        return False                                       # a DigiKey order code, a web address
    if re.fullmatch(r"(?i)\d+(?:[.,]\d+)?\s*(?:mm|mil|in)", s) or "/" in s and _VALUE_ONLY.match(s):
        return False                                       # a height, '10uF/16V'
    if _package_word(s):
        return False                                       # a package or footprint name ('SOT-23', 'C_0603_1608Metric')
    return not (_VALUE_ONLY.fullmatch(s) or _not_a_part_number(s) or placeholder_mpn(s))


_WORDS_PN = re.compile(r"[A-Za-z][A-Za-z\-]*(?:\s+[A-Za-z][A-Za-z\-]*)+")


def _not_a_part_number(s):
    """Why an MPN cell holds no part number, or None: 'size_value' for a chip size with a value ('0805, 4.7uF', a
    'Part' column that describes the part), 'words' for two or more words with no digit ('Blue LED', 'Push button').
    A Digi-Key order code (-ND) is read further on (d['digikey'])."""
    s = str(s or "").strip()
    if not s:
        return None
    if _size_value_cell(s) and re.search(_SIZE_CODE, s):   # '0805, 4.7uF', '0603 10 ohm', '1608 330'
        return "size_value"
    if _WORDS_PN.fullmatch(s) and not placeholder_mpn(s) and not DNP_MARK.search(s):
        return "words"
    if _VALUE_ONLY.fullmatch(s):                           # '4.7uF', '10k', '4K7', '100 nH' (2026-11-25 real BOM: a
        return "value"                                     # 'PART' column of values, the MPN in 'MAN PART NUMBER':
    return None                                            # an 0805 line built on another line's 0603 part)


# a passive's value with its unit or multiplier, and nothing else: no maker's part number is only this. At most 3
# digits before and after a bare multiplier or R: Wurth '9774030243R', '7M16000017', Keystone '5121K331' are part
# numbers. A farad or henry with its prefix ('4700pF', '1000uF', '.1uF') or an ohm sign may have more digits; a bare
# lower-case p/n/u ('100n', '22p') or milliohm ('100mOhm', '10mR', 'R010') is a value too
_VALUE_ONLY = re.compile(r"\d{1,3}(?:[.,]\d{1,3})?\s*(?:[pPnNuUµμm]\s*[FfHh]|[FfHh]|[kKM]\s*(?:Ω|[Oo]hms?|[Rr])?|Ω|[Oo]hms?|[Rr])"
                         r"|\d{1,3}[pnuµμRrkKM]\d{1,3}\s*[FH]?"        # '4K7', '1n5' (lower case: '2N7002' is a part)
                         r"|(?:\d{1,5}(?:[.,]\d{1,3})?|[.,]\d{1,3})\s*[pPnNuUµμ]\s*[FfHh]"   # '4700pF', '1000uF', '.1uF'
                         r"|\d{1,4}(?:[.,]\d{1,3})?\s*[kKM]?\s*(?:Ω|[Oo]hms?)"            # '1000 Ohm', '4700Ω'
                         r"|\d{1,3}(?:[.,]\d{1,3})?\s*(?:[pnuµμ]|m\s*(?:Ω|[Oo]hms?|[Rr]))"   # '100n', '22p', '10mR'
                         r"|[Rr]0\d{2}")             # 'R010': 10 milliohm ('R0805', 'R0603' are chip sizes)


def _values_differ(value, other):
    """True when a line's Value and a value written in its MPN cell both read as values and are not the same one
    ('1uF' and '10uF', '1k' and '10k'); False when they agree or either does not read ('DNP', a name)."""
    from .kicad_index import parse_value
    def read(s):
        s = str(s or "").strip()
        v = parse_value(s)
        return parse_value(s.lower()) if v is None else v       # '100N' as 100n
    a, b = read(value), read(other)
    if a is None or b is None:
        return False
    return abs(a - b) > 1e-6 * max(abs(a), abs(b), 1e-15)


def maker_only_mpn(s, maker=""):
    """An MPN cell that names a maker and no part: no digit in it, and either a label's colon after it ('onsemi:',
    'Murata:') or the line's own maker / a maker ecadlib knows by name. Part numbers carry digits; a cell without one
    that is a company's name would otherwise be searched and name-matched (a KiCad 'OnSemi_ECH8' land for 'onsemi:')."""
    t = str(s or "").strip()
    if not t or re.search(r"\d", t) or placeholder_mpn(t):   # 'ANY' under a Manufacturer 'ANY': no part named, the
        return False                                          # placeholder it is (any maker's part of that value)
    if t.endswith(":"):
        return True
    known = [maker] + [m for m in P.MAKER_DOMAINS.values() if m]
    return any(m and str(m).strip() and P.same_maker(t, m) for m in known)


def _header_score(raw, columns=None):
    def n(i):
        hs = [str(h).strip() for h in raw.iloc[i]]
        return len(apply_columns(map_headers(hs), hs, columns))   # the rules' [bom] columns count (house headers)
    return max((n(i) for i in range(min(HEADER_ROWS, len(raw)))), default=0)


MAX_UNZIPPED = 256 * 1024 * 1024        # a BOM workbook unpacks to a few MB; more is a zip bomb, not a BOM
MAX_XL_CELLS = 2_000_000


def _compact(cells, where):
    """{(row, col): text} -> (rows of text with the empty rows and columns left out, the sheet column of each one
    (0 = A)): a sheet with one cell at XFD1048576 is two cells, not a 17-billion-cell grid."""
    rows, cols = sorted({r for r, _ in cells}), sorted({c for _, c in cells})
    if len(rows) * len(cols) > MAX_XL_CELLS:
        raise ValueError(f"{where}: the sheet is {len(rows)} rows x {len(cols)} columns; is this really a BOM?")
    ci = {c: k for k, c in enumerate(cols)}
    out = [[""] * len(cols) for _ in rows]
    ri = {r: k for k, r in enumerate(rows)}
    for (r, c), v in cells.items():
        out[ri[r]][ci[c]] = v
    return out, [c - 1 for c in cols]


def _uncached_message(p, sheet, refs):
    what = "holds a formula" if len(refs) == 1 else "hold formulas"
    return (f"{p}: sheet {sheet!r}: {', '.join(refs[:5])}{' ...' if len(refs) > 5 else ''} {what} with no "
            "saved result (the workbook was written by a program, not saved by Excel), so their values are unknown; "
            "open it in Excel or LibreOffice, save it, and try again")


def _xlsx_frames(p, shown=False):
    """[(sheet name, DataFrame of text, [formula cells with no saved value])] of an .xlsx / .xlsm. A sheet whose
    used range is huge (one cell at XFD1048576 in a 5 KB file) is read sparsely instead of as a dense grid."""
    import zipfile, zlib
    try:
        with zipfile.ZipFile(p) as z:
            total = sum(i.file_size for i in z.infolist())
            if total > MAX_UNZIPPED:
                raise ValueError(f"{p}: the workbook unpacks to {total // 2**20} MB; a BOM is far smaller "
                                 "(is this the right file?)")
            has_f, grid = False, 0
            for i in z.infolist():
                if i.filename.startswith("xl/worksheets/") and i.filename.endswith(".xml"):
                    x = z.read(i)
                    has_f = has_f or bool(re.search(rb"<(?:\w+:)?f[ >/]|\bt=[\"']e[\"']", x))        # (or a formula's error, pasted as a value)
                    rows = [int(r[:10]) for r in re.findall(rb"<(?:\w+:)?row\b[^>]*?\br=\"(\d+)\"", x)] or [0]   # [:10]: int()'s digit limit
                    cols = [_col_no(c) for c in set(re.findall(rb"<(?:\w+:)?c\b[^>]*?\br=\"([A-Z]+)\d+\"", x))] or [0]
                    grid = max(grid, max(rows) * max(cols))
    except (zipfile.BadZipFile, OSError, KeyError, RuntimeError, zlib.error, EOFError) as e:
        # zlib.error / EOFError: a sheet's compressed data is damaged or cut off (a broken download or sync)
        raise ValueError(f"{p}: not a readable Excel workbook ({type(e).__name__}: {e})") from e
    try:
        if grid > MAX_XL_CELLS:
            frames = _sparse_frames(p, shown)
        else:
            shown = _BI().xlsx_number_formats(p) if shown else {}       # cells whose format shows text ('4.7k')
            frames = []
            for n, df in pd.read_excel(p, header=None, dtype=object, sheet_name=None).items():
                for (r, c), (v, text) in shown.get(n, {}).items():       # (review 2026-12-06, B3)
                    if r < df.shape[0] and c < df.shape[1] and df.iat[r, c] == v:
                        df.iat[r, c] = text
                    else:                                                # the two readers disagree on where the cell
                        raise ValueError(f"{p}: sheet {n!r}: a cell's number format shows text and the cell could "
                                         "not be matched to its row; save the sheet as CSV and try again")
                frames.append((n, df.map(_xlsx_text) if hasattr(df, "map") else df.applymap(_xlsx_text)))   # numbers as
                                                                         # typed: 1e-07 F -> '100n'
    except ImportError:                                                  # .xlsx without openpyxl: read it ourselves
        unc = {}
        sheets = _BI().xlsx_sheets(p, uncached=unc)
        return [(n, pd.DataFrame(rows, dtype=object), unc.get(n, [])) for n, rows in sheets.items()]
    except Exception as e:                                               # truncated / corrupt zip, missing parts
        if isinstance(e, ValueError) and str(e).startswith(f"{p}:"):    # our own message (_compact)
            raise
        try:                                                             # openpyxl refuses some styles other tools
            unc = {}                                                     # write (PatternFill 'extLst'): the cells
            sheets = _BI().xlsx_sheets(p, uncached=unc)                  # are still readable by the plain reader
            return [(n, pd.DataFrame(rows, dtype=object), unc.get(n, [])) for n, rows in sheets.items()]
        except Exception:
            pass
        raise ValueError(f"{p}: not a readable Excel workbook ({type(e).__name__}: {e})") from e
    broken = set()
    unc = _uncached_formulas(p, broken) if has_f else {}
    for n, df in frames:
        df.attrs["broken"] = bool({n, None} & broken)                    # '#REF!' was read as an empty cell: nobody knows what it says (_bom_sheet)
    return [(n, df, unc.get(n, [])) for n, df in frames]


def _col_no(letters):
    n = 0
    for ch in letters.decode() if isinstance(letters, bytes) else letters:
        n = n * 26 + ord(ch) - 64
    return n


def _sparse_frames(p, shown=False):
    """Every sheet as a DataFrame of the cells that exist, empty rows and columns left out."""
    import openpyxl
    wb = openpyxl.load_workbook(p, data_only=True)        # not read_only: only the cells in the file are made
    out = []
    for ws in wb.worksheets:
        fmt = _BI().shown_cell if shown else (lambda v, f: None)
        cells = {k: _xlsx_text(c.value if c.is_date or fmt(c.value, c.number_format) is None
                             else fmt(c.value, c.number_format)).strip()
                 for k, c in getattr(ws, "_cells", {}).items() if c.value is not None}
        cells = {k: v for k, v in cells.items() if v}
        rows, cols = _compact(cells, f"{p}: sheet {ws.title!r}") if cells else ([], [])
        df = pd.DataFrame(rows, columns=cols, dtype=object)   # labelled by sheet column, as _bom_sheet hides by it;
        df.attrs["sparse"] = True                              # its rows are not the sheet's (no merged-cell fill)
        out.append((ws.title, df))
    return out


def _uncached_formulas(p, broken=None):
    """{sheet name: [cells holding a formula with no saved result]}: pandas / openpyxl read those as empty (and
    cannot tell them from a saved empty text, so the sheet XML is read). broken: as for xlsx_sheets; None in it when they could not be read."""
    out = {}
    try:
        _BI().xlsx_sheets(p, uncached=out, broken=broken)
    except ValueError:                                    # unreadable for the plain reader: nothing more to say
        if broken is not None:
            broken.add(None)
    return out


def _read_excel(p, columns=None, widths=None, keep_hidden=False, shown=False):
    """The sheet that holds the BOM: workbooks often put a cover / notes sheet first. columns: the rules' [bom]
    columns, so a sheet with house headers is found behind a cover sheet. widths: as for _read_csv, when the file
    is text. keep_hidden: see _bom_sheet."""
    head = Path(p).read_bytes()[:8]
    if not head.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):     # not a workbook: CSV / tab text named .xls(x)
        return _read_csv(p, widths)
    if head.startswith(b"PK"):
        return _bom_sheet(p, _xlsx_frames(p, shown), columns, keep_hidden)
    sheets, hidden, merged = _xls_frames(p, shown)                               # old binary .xls (Excel 97-2003)
    return _bom_sheet(p, sheets, columns, keep_hidden, layout=(hidden, merged))


def _xls_frames(p, shown=False):
    """[(sheet name, DataFrame of text, [])], hidden, merged of an old .xls (xlrd). Every formula's result is saved
    in an .xls, so no cell is an unknown formula. A sheet with a huge used range is read with the empty rows and
    columns left out, as an .xlsx is."""
    try:
        books, hidden, merged = _BI().xls_read(p, shown)
    except ImportError as e:                                  # an install from before xlrd was a dependency
        raise ValueError(f"{p}: reading an old .xls workbook needs xlrd (`pip install xlrd`); or save the BOM "
                         "as .xlsx or CSV in Excel") from e
    out = []
    for name, rows in books.items():
        width = max((len(r) for r in rows), default=0)
        if len(rows) * width > MAX_XL_CELLS:
            cells = {(r + 1, c + 1): t for r, row in enumerate(rows) for c, v in enumerate(row) if (t := _xl_text(v).strip())}
            grid, cols = _compact(cells, f"{p}: sheet {name!r}") if cells else ([], [])
            df = pd.DataFrame(grid, columns=cols, dtype=object)
            df.attrs["sparse"] = True
        else:
            df = pd.DataFrame([[_xl_text(v) for v in row] + [""] * (width - len(row)) for row in rows], dtype=object)
        df.attrs["broken"] = any(v != v for row in rows for v in row)    # a formula's error ('#REF!'), as in _xlsx_frames
        out.append((name, df, []))
    return out, hidden, merged


TOTAL = re.compile(r"((grand\s*|sub\s*)?totals?|sum|summe|gesamt(summe)?|insgesamt|totale?|somme)"
                   r"(\s+(parts?|components?|qty|quantity|count|items?|lines?|pcs))?\s*:?\s*\d*",
                   re.I)                                                  # 'Total', 'Total parts:', 'Sum', 'Gesamt: 42'


def _is_total(d):
    """A totals footer: some cell says 'Total' and the row names no part."""
    return (not any(d.get(f) for f in ("mpn", "lcsc", "value", "libref", "footprint", "manufacturer"))
            and any(TOTAL.fullmatch(str(v).strip()) for v in d.values()))


DNP_MARK = re.compile(r"(?<![A-Za-z0-9])(dnp|dnf|dni|do\s*not\s*(populate|place|fit|install|mount|stuff)|"
                      r"not\s*(fitted|populated|placed|mounted|installed|assembled|stuffed)|no\s*(pop(ulate)?|stuff))"
                      r"(?![A-Za-z0-9])", re.I)
DNP_SHORT = re.compile(r"[\s(\[]*(n\s*/\s*f|n\.\s*f\.?|nf|np|n\s*/\s*p|nm|n\s*/\s*m)[\s)\]]*", re.I)  # whole cell only:
                                                                  # 'NF' is DNP, '100 NF' / '10uF NP' are values
_FITTED_WORDS = re.compile(r"(fit|fitted|populated?|install(ed)?|place(d)?|mount(ed)?|stuff(ed)?|assembled?|ok|"
                           r"n a|na|none|default|fitted default)")
_CLEAR_WORDS = re.compile(r"(|0|n|no|false|f|off)")


def dnp_only(s):
    """True when a cell holds nothing but the mark that the part is not fitted: 'DNP', '(DNP)', 'NF', 'not fitted'."""
    s = str(s or "")
    return bool(DNP_MARK.fullmatch(s.strip(" \t()[]")) or DNP_SHORT.fullmatch(s))


def dnp_value(v):
    """True when a Value / Comment / MPN cell says the part is not fitted: 'DNP', '10k (DNF)', 'No Pop', 'NF', 'N/F'."""
    v = str(v or "")
    return bool(DNP_MARK.search(v) or DNP_SHORT.fullmatch(v))


def dnp_written(line):
    """'Value' or 'MPN' when that cell of a BOM line says the part is not fitted ('DNP', '10k (DNF)'; the MPN only as
    the whole cell), else ''.  Shared by the spreadsheet and KiCad readers (BOM-31, BOM-45)."""
    if dnp_value(line.get("value", "")):
        return "Value"
    m = str(line.get("mpn", "") or "").strip()
    return "MPN" if dnp_only(m) else ""


_DNP_WORD = rf"[(\[]?\s*(?:{DNP_MARK.pattern})\s*[)\]]?"
_DNP_AFTER = re.compile(rf"(?i)(?:[\s,;/_-]+{_DNP_WORD})+\s*$")
_DNP_BEFORE = re.compile(rf"(?i)^\s*{_DNP_WORD}[\s,;:_-]+(?=\d)")
_LOST_SIGN = re.compile(r"(?<=\d|[kKMmRr])\s?\?(?=$|[\s,;/])")


def clean_marks(lines):
    """What a person or a program wrote beside a Value or a maker and is no part of it does not reach the finished part
    (audit 2026-12-22): a not-fitted mark ('100n DNP': the line's own dnp says it; '10uF / 25V (NC)'), a footnote's star ('44uF*',
    '*Samsung') and an ohm sign lost in a wrong encoding, a '?' on at least three and nearly all of a list's resistors or
    one whose part number says the same value. A '?' left is a value nobody decided (stdparts.value_hold). In place."""
    from .mpn_decode import _near, decode, value_reads
    ohms = [x for x in lines if set(_part_kinds(x.get("designator"))) == {"Resistors"} and re.search(r"\d", str(x.get("value") or ""))]
    lost = [x for x in ohms if _LOST_SIGN.search(str(x["value"]))]
    whole = len(lost) >= 3 and len(lost) >= 0.8 * len(ohms)                      # (then on a shunt called U26 too)
    for ln in lines:
        value = str(ln.get("value") or "")
        if ln.get("dnp") and DNP_MARK.search(value):
            value = _DNP_BEFORE.sub("", _DNP_AFTER.sub("", value)) or value
        value = re.sub(r"(?<=[A-Za-z\d])\s*\*+\s*$", "", value) if re.match(r"\s*\d", value) else value
        if _part_kinds(ln.get("designator")) and re.match(r"\s*\d", value) and \
                set(_part_kinds(ln["designator"])) <= {"Resistors", "Capacitors", "Inductors"}:                  # (a relay's NC: normally closed)
            value = re.sub(r"(?i)[\s,;/_-]*\(\s*N\.?C\.?\s*\)\s*$|[\s,;/_-]+NC\s*$", "", value)          # not connected: left off the board
        if _LOST_SIGN.search(value) and (whole and "Capacitors" not in _part_kinds(ln.get("designator")) or any(ln is x for x in lost)):
            said = decode(str(ln.get("mpn") or ""))
            plain = _LOST_SIGN.sub("", value)
            if whole or said and said["value"] and any(_near(v, said["value"]) for v in value_reads(plain, "Resistors") or ()):
                value = plain
        if value != str(ln.get("value") or ""):
            ln["value"] = value
        maker = re.sub(r"^[\s*]+(?=\w)|(?<=\w)\s*(?:\*+|\(\?+\))\s*$", "", str(ln.get("manufacturer") or ""))        # (YAGEO(??): its Chinese name lost)
        if maker != str(ln.get("manufacturer") or ""):
            ln["manufacturer"] = maker
        if dnp_only(ln.get("description")):                       # Notes: DNP, read as the description
            ln["description"], ln["dnp"] = "", True
    return lines


def warn_dnp_written(designator, cell, flag_state="the DNP column is empty"):
    """The Value / MPN cell says DNP but the explicit DNP flag does not: the line is treated as DNP, and said so."""
    print(f"  warning: {designator}: {cell} says DNP but {flag_state}: treated as DNP; check the BOM", file=sys.stderr)


def only_a_mark(cell):
    """True for a cell under a DNP or Fitted title that says yes, no or nothing, and no more ('x', 'DNP', 'fitted')."""
    cell = _norm(cell)
    return not cell or cell in ("x", "yes", "y", "1", "true") or any(p.fullmatch(cell) for p in (DNP_MARK, DNP_SHORT, _CLEAR_WORDS, _FITTED_WORDS))


def dnp_cell(v, column="dnp"):
    """The one reading of a do-not-populate cell, shared by every BOM reader.
    column="dnp": a negative column (DNP / DNF / DNI / No Stuff): set (x, yes, 1, DNP, any other mark) = not fitted;
    blank / no / 0 / false and words that say fitted (Fitted, Populated, Installed, Place, N/A, OK) = fitted.
    column="fitted": a positive column (Fitted / Stuff / Populate / Install / Mount): no / 0 / false / 'Not Fitted' /
    DNP = not fitted; blank, yes and anything else = fitted.  Returns True for not fitted."""
    n = _norm(v)
    if dnp_value(v) or (n and DNP_SHORT.fullmatch(n)):
        return True
    if column == "fitted":
        return bool(_CLEAR_WORDS.fullmatch(n)) and n != ""
    if _CLEAR_WORDS.fullmatch(n) or _FITTED_WORDS.fullmatch(n):
        return False
    return True                                                  # 'x', 'yes', '*', a check mark: marked


GENERIC_LIBREF = re.compile(r"(res(istor)?|cap(acitor)?|ind(uctor)?|led|diode|zener|schottky|fuse|bead|ferrite|"
                            r"xtal|crystal|header|conn(ector)?|sw(itch)?|[npm]mos|npn|pnp|[rcldq])"
                            r"([\s_-]*(pol|semi|var|adj|smd|tvs))*[\s_-]*\d*", re.I)   # Altium generic symbols: Res1, Cap Pol1


KICAD_GENERIC = re.compile(r"(Conn|Screw_Terminal|Pin_?Header|Socket)_\d+x\d+\w*|\w+_Small|TestPoint\w*|SW_\w+|"
                           r"MountingHole\w*|(Solder)?Jumper\w*|Fiducial\w*|Crystal_\w+|LED_\w+|D_\w+|Q_\w+", re.I)
                                                                  # KiCad's generic symbol names are not part numbers


PLACEHOLDER_MPN = re.compile(r"\s*(n/?a|none|tbd|tba|tbc|dnp|dnf|n\.?c\.?|generic|any|various|not applicable|-+|\?+|x+)\s*", re.I)


# a Manufacturer cell that says the maker is not known
_NO_MAKER = re.compile(r"(?i)\W*(?:n\. ?a|oem|unk|unknown(?: (?:manufacturer|maker|vendor|brand))?|unspecified|(?:not|un)[ -]?(?:known|identified|specified)|unbekannt|nicht (?:bekannt|identifiziert)|inconnu|"
                       r"desconocido|sconosciuto|desconhecido|onbekend|ok[\u00e4a]nd|(?:ej|inte) identifierad)\W*")


def placeholder_mpn(s):
    """True for an MPN cell that names no part ('N/A', 'TBD', 'Generic', '-', 'not fitted'): two such cells are not the
    same part."""
    return bool(PLACEHOLDER_MPN.fullmatch(str(s or ""))) or dnp_only(s)


# more of KiCad's generic symbol names with a digit in them ('USB_C_Receptacle_USB2.0', 'Conn_ARM_JTAG_SWD_10') and the
# generic connectors of other libraries ('HEADER_2x03_PARALLEL', EAGLE's 'PINHD-1X4', Altium's 'MHDR1X2', 'Header 3X2')
_GENERIC_NAME = re.compile(r"[RCL]_\w+|Conn_[A-Z]\w*|USB_[ABCM][\w.]*|AudioJack\d\w*|"
                           r"(?:M?HDR|(?:Pin[ _-]?)?Header|PINHD|Conn(?:ector)?|Socket|Terminal|Jumper)[ _-]?\d+x\d+(?:[ _-]?[A-Z]+)*", re.I)
# what a broken lookup leaves in a cell ('#N/A', '#REF!', '#DIV/0!', German '#NV', '#BEZUG!')
_SHEET_ERROR = re.compile(r"#\s*(?:N/?A|NV|DIV/0|[^\W\d_]{3,})\s*[!?]?", re.I)
GENERIC_SYMBOL_NAME = "the name of a generic schematic symbol"
# a word that says nothing about the part: that it is known or in stock, or the shop it comes from
_FILLER_WORD = re.compile(r"(?i)\W*(?:same|ditto|std|standard|(?:in )?stock|on hand|unk|unknown|yes|no|ok|true|false|see notes?|"
                          r"none|nan|null|nil|tb[dac]|generic|digi-?key|mouser|lcsc|jlc|jlcpcb|farnell|newark|arrow|avnet|rs|tme)\W*")
# a cell that points at the line above and says no more: a mark ('"', '-"-', '〃', '↑', ',,'), 'ditto', 'same as above', '同上'
DITTO = re.compile(r"(?i)\W*(?:ditto|idem|same|(?:same )?as (?:above|before|previous)|see above|\u540c\u4e0a)\W*|"
                   r"(?=.*(?:[\"'^\u2018-\u201f\u2032\u2033\u2191\u3003]|,,))[\"'^,\s\u2013\u2014\u2018-\u201f\u2032\u2033\u2191\u3003-]+")


@functools.lru_cache(maxsize=1)
def _bare_size():
    from . import stdparts as SP
    codes = "|".join(dict.fromkeys((*SP.IMPERIAL, *SP.METRIC)))
    return re.compile(rf"(?:(?:[RCLDF]|LED|RES|IND|SMD|FUSE)[ _-]?|CAP[ _-])?(?:{codes})(?:[ _-]?(?:{codes})?[ _-]?(?:M|Metric|SMD|inch))?", re.I)


# the whole cell is a body's size (audit 2026-12-22, BOM-15: 'D5.0mm', '6.3x7.7', '12x12mm_H8mm', 'SMD,6x6x3mm'; 'L7805', 'TC-3X4X2.5' are parts) ...
_DIM = r"(?:[DLWHT\u00d8\u2300]|dia\.?)?\s*\d{1,3}(?:[.,]\d{1,3})?\s*(?:mm)?"
_BODY_SIZE = re.compile(rf"(?=.*(?:\dmm|\d\s+mm|\d\s*(?:mm)?\s*[x\u00d7*]\s*[DLWHT]?\d))(?:(?:SM[DT]|THT|LED|body|size)[\s,_-]*)?{_DIM}"
                        rf"(?:\s*[x\u00d7*_]\s*{_DIM}){{0,2}}(?:[\s,_-]*(?:SM[DT]|THT|LED))?", re.I)


@functools.lru_cache(maxsize=1)
def _case_name():
    """... or the name of a case or an outline: a tantalum's ('3216-18', 'CASE-B-3528-21'), a quartz crystal's can ('HC49-U'), an IC's ('SOIC-8')."""
    from . import stdparts as SP
    return re.compile(rf"(?:(?:EIA|case|size)[-_ ]*)?(?:[A-EV][-_ ])?{SP.EIA_CASE.pattern}(?:[\s_-]+[A-EV]|\s*\([A-EV]\))?(?:\s*\(?mm\)?)?|"
                      rf"HC-?49(?:[-/ ]?(?:U|S|SMD|SD|SMX|[34]H|V))*|HC-?(?:18|33|5[0-2]|80)[-/ ]U|P?DIP[- ]?\d{{1,2}}|"
                      rf"{SP.FREE_RE.pattern}|\d{{1,3}}[- ]?(?:{'|'.join(SP.FAMILIES)}|P?DIP)", re.I)


def no_part_number(cell):
    """Why the text of a part-number cell is no maker's part number, in words a note can use, or "" when it may be one
    (an empty cell is none: "an empty cell"). The one answer to that question, for every reader and every rule (code
    audit 2026-12-21: one rule held an empty cell, another a real number, and 'D_Zener', '#N/A' or '1206' fell between
    the two and was released as the Manufacturer Part Number). No number: a placeholder, a spreadsheet error, a mark, a
    schematic symbol's generic name ('C', 'Res1', 'D_Zener', 'Conn_01x04', with or without its library), a bare chip
    or body size, the name of a KiCad land, a case or a package, and any word with no digit. A land named after a module
    ('ESP32-WROOM-32') is that module's number. Real part numbers with no digit are very rare (RF Solutions'
    CON-SMA-EDGE-S, TE's FSMSMTR): a person confirms those."""
    from . import stdparts as SP
    s = clean_part_number(cell).strip("\"'`\u2018\u2019\u201c\u201d ")
    if not s:
        return "an empty cell"
    if placeholder_mpn(s):
        return "a placeholder"
    if _SHEET_ERROR.fullmatch(s):
        return "a spreadsheet error"
    if not re.search(r"[^\W_]", s):
        return "a mark"
    lib, _, name = s.rpartition(":")                                     # 'Device:D_Zener'; Micron's own numbers have a
    if len(re.findall(r"\d", lib)) >= 4 and not re.search(r"[a-z]", lib):  # colon too ('MT48LC16M16A2TG-7E:D')
        name = s
    name = re.sub(r"(?i)-RESCUE-.*$", "", name.strip())                  # KiCad's 'R-RESCUE-board'
    if GENERIC_LIBREF.fullmatch(name) and not re.search(r"\d{3}", name) and not re.fullmatch(r"[A-Za-z]\d+", name) \
            or KICAD_GENERIC.fullmatch(name) or _GENERIC_NAME.fullmatch(name):     # ('L96', 'CAP1206' are part numbers)
        return GENERIC_SYMBOL_NAME
    if _bare_size().fullmatch(name):
        return "a chip size"
    if _BODY_SIZE.fullmatch(name):
        return "a body size"
    if _case_name().fullmatch(name):
        return "the name of a package"
    land = trusted_land(name)
    if land and ("_" in land or _package_word(land) or SP.kicad_names().get(land) in ("Package_TO_SOT_SMD", "Package_LCC")) \
            or re.sub(r"[\s_-]", "", name).upper() in (*SP.ALIASES, *SP.DIODE_ALIASES):
        return "the name of a footprint"
    return "" if re.search(r"\d", s) else "a word with no digit"


def drop_non_part_number(line):
    """In place: text in a line's part-number cell that is no part number (no_part_number) is taken out of it, so every
    later rule sees the empty cell it is, and kept as the library reference when the line has none (the check for a
    plain resistor or capacitor reads that: 'C_Polarized', 'Thermistor'); a mark, a sheet error or a filler word names
    no symbol. A placeholder ('N/A') and a DNP mark stay: every rule knows those. -> the note to say it with, or ''.
    The one function for it: a sheet's rows and a KiCad or Altium line go through it (_check_rows). What may say
    something about the part ('Tantalum', 'CON-SMA-EDGE-S', 'same', a chip size) stays on the line as 'mpn_cell': a
    part that ends with no number is held with it quoted (release_check), a resistor or capacitor when it is more than
    the word for its kind (stdparts.cell_hold; audit 2026-12-22: 'Tantalum' beside LibRef 'CAP' was a plain chip)."""
    cell = str(line.get("mpn") or "").strip()
    why = no_part_number(cell) if cell else ""
    if not why or placeholder_mpn(cell) or DNP_MARK.search(cell):
        return ""
    line["mpn"] = ""
    word = bool(re.search(r"[^\W\d_]", cell)) and not _SHEET_ERROR.fullmatch(cell) and not _FILLER_WORD.fullmatch(cell)
    keep = word and why != "a body size" and not str(line.get("libref") or "").strip()
    if word or why in ("a chip size", "a body size", "the name of a package") or DITTO.fullmatch(cell):
        line["mpn_cell"] = cell
    if keep:
        line["libref"] = cell
    return f"the MPN cell holds {cell!r}, {why}, not the maker's part number: left out" + \
        (" (kept as the library reference)" if keep else "")


def part_numbers(ln):
    """MPN candidates, best first: the MPN column, then an Altium 'Comment'/value that is not a
    passive value (ICs carry their part number there, e.g. STM32F103C8T6), then the LibRef. Altium vault item ids
    (CMP-1035-02800-1: the LibRef / Comment of Content Vault and Altium 365 parts) are never part numbers."""
    from .altium_project import is_vault_id
    out = [ln.get("mpn", "")]
    v = ln.get("value", "")
    if v and parse_value(v) is None and re.search(r"[A-Za-z]", v) and re.search(r"\d", v) and " " not in v.strip() \
            and not KICAD_GENERIC.fullmatch(v.strip()):
        out.append(v)
    lib = ln.get("libref", "").strip()
    if not GENERIC_LIBREF.fullmatch(lib) and ":" not in lib and \
            no_part_number(lib) in ("", "a word with no digit"):     # not 'D_Zener', nor KiCad's 'Device:R' (a library's)
        out.append(lib)
    return [c for c in dict.fromkeys(c.strip() for c in out) if c and not is_vault_id(c)]


def _ref_spans(s):
    """A designator list -> (PREFIX, low, high) per designator or range, or (None, TOKEN, None) for an Altium channel
    designator (R1_CH1, R1_A). 'R1 – R4', 'C1~C4', 'R1..R4', 'R1 to R4', 'R1:R4' and a reversed 'R5-R1' are ranges;
    units of one part (U1A, U1B) are U1. Shared by count_refs and ref_keys, so the Qty check and the designator-on-
    two-lines check read a list the same way."""
    s = re.sub(r"(?<=[0-9A-Za-z])\s*([-–—~～:]|\.\.|\s(?i:to)\s)\s*(?=[A-Za-z]*\d)", "-",
               str(s or "").strip())                             # 'R1 – R4', 'C1~C4', 'R1..R4', 'R1 to R4' -> 'R1-R4'
    for tok in re.split(r"[,;/&+\s]+", s):
        # {1,18}: a "number" of thousands of digits is no designator's (and int() refuses over 4300 digits): such a
        m = re.fullmatch(r"([A-Za-z]+)(\d{1,18})[A-Za-z]?(?:-(?:\1)?(\d{1,18})[A-Za-z]?)?", tok)   # token is one place
        if not m:
            if re.fullmatch(r"[A-Za-z]+\d+[A-Za-z0-9_.]*", tok) or \
                    re.search(r"\d{19}", tok) and re.fullmatch(r"[A-Za-z]+\d+[A-Za-z]?-[A-Za-z]*\d+[A-Za-z]?", tok):
                # Altium channel designators (R1_CH1, R1_A), and a range to a 19+ digit "number": one each
                yield None, tok.upper(), None
            continue
        lo = int(m.group(2))
        hi = int(m.group(3)) if m.group(3) else lo
        yield m.group(1).upper(), min(lo, hi), max(lo, hi)       # 'R5-R1' is R1..R5


def count_refs(s):
    """'R1, R2, R5-R8' -> 6 (ranges like R5-R8, R5-8 or 'R5 - R8' count every designator). Units of one multi-unit
    part ('U1A, U1B', Altium's suffixed designators) count once, as does a designator listed twice."""
    seen, extra = set(), 0
    for pre, lo, hi in _ref_spans(s):
        if pre is None:
            seen.add(("", lo))
        elif hi - lo > 100000:                   # absurd range: count it, don't enumerate it
            extra += hi - lo + 1
        else:
            seen.update((pre, k) for k in range(lo, hi + 1))
    return len(seen) + extra


def ref_keys(s, limit=10000):
    """'R1, R2, R5-R8' -> {'R1', 'R2', 'R5', ..., 'R8'} (units U1A / U1B are U1); an absurd range is left out."""
    out = set()
    for pre, lo, hi in _ref_spans(s):
        if pre is None:
            out.add(lo)
        elif hi - lo <= limit:
            out.update(f"{pre}{k}" for k in range(lo, hi + 1))
    return out


def shared_designators(lines):
    """{line number (1-based): note} for designators listed on more than one fitted line (R2 = 10k and R2 = 1k)."""
    where = {}
    for i, ln in enumerate(lines, 1):
        if not ln.get("dnp"):
            for r in ref_keys(ln.get("designator", "")):
                where.setdefault(r, []).append(i)
    out, more = {}, set()
    for r, ns in sorted(where.items()):
        for i in ns if len(set(ns)) > 1 else ():
            if len(out.setdefault(i, [])) >= 5:          # a note names 5: building the rest made many lines sharing
                more.add(i)                              # a range quadratic (200 x 'R1-R9999': 45 s)
                continue
            others = [str(n) for n in ns if n != i]
            out[i].append(f"{r} is also on line {', '.join(others[:20])}{' ...' if len(others) > 20 else ''}")
    return {i: "designator on two lines: " + "; ".join(v) + (" ..." if i in more else "") for i, v in out.items()}


def trusted_land(cell):
    """The KiCad-library or standard-table land a BOM line's footprint cell names exactly ('R_0603_1608Metric',
    'Resistor_SMD:R_0603_1608Metric'; case is not told apart, as file names are not on Windows and macOS), else ''.
    '0603' or 'SOIC-8' names a package, not a land."""
    return _lands_folded().get(str(cell or "").strip().split(":")[-1].strip().lower(), "")


@functools.lru_cache(maxsize=1)
def _lands_folded():
    from . import stdparts as SP
    return {n.lower(): n for names in (SP.kicad_names(), SP.packages()) for n in reversed(list(names))}


def local_footprint(index, ln, pkg, sym_fp=""):
    """The footprint of the indexed libraries (the person's --lib libraries and the workspace's own footprints) a BOM
    line takes: (its key when the line, or its library symbol, names it; else the key of one matched by the line's
    package, or None). The BOM's land first (R-BF-5), then the symbol's unless the BOM names another, then one of the
    line's package. A workspace-generated footprint (index.generated) is matched by package only for a line that
    names no KiCad-library or standard-table land exactly: the line that names R_0603_1608Metric keeps that land
    whatever 0603 footprint the workspace has under another name (code review of the 2026-12-06 fixes: an
    R_0603_ACME saved with a 1206's dimensions replaced it). It still wins by its exact name; a library given
    with --lib keeps its place. The one selection: the triage and the save request's page (confirm) both ask here."""
    cell = ln.get("footprint", "")
    fp_key, _ = index.footprint(cell)
    if not fp_key and sym_fp:
        from .altium_export import lands_differ
        if not lands_differ(sym_fp, cell):
            fp_key, _ = index.footprint(sym_fp)
    if fp_key:
        return fp_key, None
    cls = re.match(r"[A-Z]+", str(ln.get("designator") or "").upper())
    own = getattr(index, "generated", None)
    skip = {"without": own} if isinstance(own, (set, frozenset)) and own and trusted_land(cell) else {}
    return None, index.find_footprint_for_package(
        pkg, cls.group(0) if cls else "", hint=f"{cell} {ln.get('description', '')}", **skip)


def triage(lines, index, provs, http, shared=None, progress=None):
    """shared: {line number in `lines` (1-based): designator-on-two-lines note}, for a caller that triages a BOM a line
    at a time (the web UI and MCP report progress per line) and so must work them out on the whole BOM; None = from
    `lines`. progress(done, total, label) is called before each line (and may raise to stop)."""
    rows = []
    dup = shared_designators(lines) if shared is None else shared
    for i, ln in enumerate(lines, 1):
        if progress:
            progress(i - 1, len(lines), ln.get("mpn") or ln.get("value") or ln.get("designator", ""))
        if ln.get("dnp"):
            rows.append({"line": i, "designator": ln.get("designator", ""), "qty": ln.get("qty", ""),
                         "mpn": ln.get("mpn", ""), "manufacturer": ln.get("manufacturer", ""), "lcsc": ln.get("lcsc", ""),
                         "value": ln.get("value", ""), "package": "", "status": "dnp (not fitted)",
                         "local_symbol": "", "local_footprint": "", "src": "", "src_symbol": "", "src_footprint": "",
                         "src_3d": "", "src_mpn": "", "src_description": "", "src_description_from": "", "src_manufacturer": "", "src_manufacturer_from": "", "src_makers": "", "src_datasheet": "", "src_datasheet_from": "", "src_package": "", "src_package_from": "", "src_height": "", "src_package_said": "", "src_package_device": "", "src_dims": "", "src_dims_from": "", "src_ratings": "", "src_lcsc": "", "src_lcsc_mpn": "", "src_lcsc_package": "", "src_several": "", "src_datasheet_more": "", "notes": "marked do-not-populate; not triaged"})
            continue
        pns = part_numbers(ln)
        pkg = package_of(ln.get("footprint"), ln.get("description"), ln.get("value"))
        if not pkg and pns:                           # a passive's part number names its size by the maker's own code
            from .stdparts import mpn_size            # (RC0603F103CS is Samsung's 0201); an IC's never does
            pkg = next((s for s in (mpn_size(pn, ln.get("manufacturer", ""))[1] for pn in pns) if s), None) or package_of(*pns)
        cls = re.match(r"[A-Z]+", ln.get("designator", "").upper())
        sym = how = None
        own = "" if placeholder_mpn(ln.get("mpn")) else str(ln.get("mpn") or "").strip()
        skipped = None
        for pn in pns or [""]:
            sym, how = index.match(pn, ln.get("lcsc", ""), ln.get("value", ""), pkg, ref_class=cls.group(0) if cls else "")
            if sym and own and pn != own and how == "mpn":   # R-BF-6: matched on the Comment / Value / LibRef, not
                fam = norm_mpn(own).startswith(norm_mpn(pn))                 # on the MPN the line has
                if not fam:                                 # 'LM358' with MPN OPA171AIDR: another part, not used
                    skipped = skipped or f"local symbol {sym.lib}:{sym.name} matches the Comment/Value {pn}, but the " \
                                         f"MPN is {own}: not used"
                    sym = how = None
                    continue
                how = f"Comment/Value {pn}; MPN {own} is a variant of it: check"   # a suggestion: held (librarian)
            if sym:
                break
        sym_fp = str(sym.props.get("Footprint", "") or "") if sym else ""
        fp_key, gen_fp = local_footprint(index, ln, pkg, sym_fp)
        notes, src, errored, work, unconfigured, desc, sheet, desc_from = [], None, False, dict(ln), [], "", "", ""
        sheet_from = ""                                # the source whose link is `sheet`
        src_said = ""                                  # a case text not used that says the part has no plain land
        src_pkg = src_pkg_from = src_height = src_device = ""       # the package text (and body height) a source gives for this exact MPN
        src_ratings = ""                               # its voltage, tolerance and dielectric as fields ('6.3V 10.0% X5R')
        lcsc_says, lcsc_part = "", None                # what the line's own LCSC number is, by its listing (listing_text)
        src_dims = src_dims_from = ""                  # its measurements (search_land.dims_text), from the first source that has them
        limited = {}                                   # source -> its quota / plan-limit answer
        makers_seen = []                               # every maker any source lists for this exact MPN (src_makers)
        maker, maker_from = "", ""             # who makes this exact MPN, from a part search (BOM maker empty)
        several = False                        # a source lists this exact MPN under more than one maker: none is filled
        from .release_check import _filled     # a BOM maker of "-" / "N/A" / "~" names none: filled like an empty one
        bom_maker = _filled(ln.get("manufacturer"))
        if not bom_maker:                      # nor is it a maker for the sources to pick by ("N/A" -> "NA")
            work["manufacturer"] = ""
        sheets = []                                    # every datasheet link every source gave, in source order

        def seen(*ms):
            for m in ms:
                if m and not any(P.same_maker(m, k) for k in makers_seen):
                    makers_seen.append(m)

        def disagree(m, by):
            """A source says m alone makes this exact MPN: the maker, unless an earlier source named another (each
            says "one maker", together two: a clone and its original), then none is filled."""
            nonlocal maker, maker_from, several
            seen(m)
            if not maker:
                maker, maker_from = m, by
            elif not several and not P.same_maker(maker, m):
                several = True
                if not bom_maker:
                    notes.append(f"{maker_from} names the maker {maker}, {by} names {m}: the maker is not filled")
        if skipped:
            notes.append(skipped)
        if pns and not ln.get("mpn"):
            work["mpn"] = pns[0]                               # let providers search by the Comment/LibRef part number
            notes.append(f"part number taken from {'Comment/value' if pns[0] == ln.get('value', '').strip() else 'LibRef'}: {pns[0]}")
        both = two_readings(ln.get("value"))
        if both:
            notes.append(f"value {ln['value'].strip()} reads two ways: {both[0]} or {both[1]} (a decimal or a thousands comma); "
                         "no library part was picked by it: write the value without the comma")
        ohms = r_in_front(ln.get("value")) if cls and cls.group(0) == "R" and not pns and not sym else None
        if ohms:
            notes.append(f"value {ln['value'].strip()} reads two ways: {ohms[0]} or {ohms[1]} ohm; no library part was picked by it: "
                         f"write {ohms[0]}R or {ohms[1]}R")
        if ln.get("altium_mpn_source") == "Comment":
            notes.append("MPN taken from the schematic Comment (the component has no Manufacturer Part Number parameter)")
        if ln.get("mpn_from"):
            notes.append(f"the line gives no part number: {ln['mpn']} is its {ln['mpn_from']}")
        if re.fullmatch(r"\d+(\.\d+)?E\+\d+", ln.get("mpn", ""), re.I):     # Excel turned 530470610 into 5.30E+08
            notes.append(f"MPN '{ln['mpn']}' is in Excel scientific notation: its digits were lost; "
                         "re-export the BOM with the MPN column formatted as text")
        if re.fullmatch(r"(?i)\d{4}-\d\d-\d\d(T[\d:]+)?|\d{1,2}[-/ ](jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*"
                        r"([-/ ]\d{2,4})?|(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-/ ]\d{1,4}", ln.get("mpn", "")):
            notes.append(f"MPN '{ln['mpn']}' looks like a date Excel made of the part number; re-export the BOM with the "
                         "MPN column formatted as text")
        nref, qm = count_refs(ln.get("designator", "")), re.fullmatch(r"\s*(\d+)\s*", ln.get("qty", ""))
        if nref and qm and (len(qm.group(1)) > 18 or int(qm.group(1)) != nref):   # (int() refuses 4301+ digits)
            notes.append(f"Qty {qm.group(1)[:20]} but {nref} designator(s) ({ln['designator'][:60]}): check the BOM line")
        if ln.get("lcsc_invalid"):
            notes.append(f"ignored malformed LCSC '{ln['lcsc_invalid']}'")
        if ln.get("bom_note"):
            notes.append(ln["bom_note"])
        if dup.get(i):
            notes.append(dup[i])
        inside = bool(sym and fp_key)                  # in the library already: only what its LCSC number is is asked
        if not inside or ln.get("lcsc"):
            lcsc_answered = False
            lcsc_unnamed = False                       # work["lcsc"] came from an LCSC listing that names no maker
            for prov in provs:
                if isinstance(prov, P.LCSC_SEARCHES) and work.get("lcsc"):
                    of_line = not lcsc_says and work["lcsc"] == ln.get("lcsc")   # the BOM's own number: always asked about (audit
                    bare = not inside and not desc and not ln.get("description")   # 2026-12-21, P5: only a line with no
                    if (of_line or bare) and hasattr(prov, "lookup_lcsc"):   # description was, and another part's number
                        r = prov.lookup_lcsc(work["lcsc"])               # went out unsaid); else only LCSC's description
                        if r.error:                                      # is wanted (EasyEDA's answer seldom has one)
                            notes.append(f"{prov.name}: description of {work['lcsc']}: {r.error}")
                        elif r.found:
                            if of_line:
                                lcsc_says, lcsc_part = listing_text(r), r
                            another = listed_for(ln, r)
                            if another:
                                notes.append(f"{prov.name}: LCSC number {work['lcsc']} is {another}, not {own}: "
                                             "nothing of its listing is used")
                            elif bare and (r.extra or {}).get("description"):
                                desc, desc_from = r.extra["description"], prov.name
                    continue
                if inside:
                    continue
                if isinstance(prov, P.EasyEDA) and not work.get("lcsc"):
                    notes.append("easyeda: skipped (needs an LCSC number)")
                    continue                                   # EasyEDA is keyed by LCSC number only
                try:
                    r = prov.lookup(work)
                except P.NotConfigured:
                    unconfigured.append(prov.name)
                    continue
                except Exception as e:                         # a third-party plugin (ecadlib.plugins) never stops triage
                    if not getattr(prov, "_plugin", False):
                        raise
                    r = P.SourceResult(prov.name, error=f"plugin error: {type(e).__name__}: {str(e)[:120]}")
                if not isinstance(r, P.SourceResult):
                    r = P.SourceResult(getattr(prov, "name", "?"), error="plugin returned no SourceResult")
                elif getattr(prov, "_plugin", False) and (bad := P.result_shape_problem(r)):
                    r = P.SourceResult(getattr(prov, "name", "?"), error=f"plugin returned a bad SourceResult ({bad})")
                rdesc = (r.extra or {}).get("description") if isinstance(r.extra, dict) else ""
                # 2026-11-23 review 1.11: the BOM names a maker and this result is another maker's listing of the
                # number (onsemi's SS34 is SMC, MDD's is SMA): its case, device package, measurements and LCSC
                # number are not this part's, whichever source or plugin it came from; said once per source.
                # Round 2 (I5): nor are its description, datasheet links and CAD answer (the line was still built
                # from the other maker's datasheet and footprint): nothing of it is taken, the next source is asked
                # Round 3 (A9): nor is a result that names no maker, or more than one ("onsemi / Vishay", "Vishay
                # (onsemi second source)", a list), this maker's own listing: who made the part it describes is not
                # known. Except a result for the LCSC number the line already has, the BOM's own or the one an accepted
                # listing gave: that number names the listing (EasyEDA's answer for it may carry no maker). An LCSC
                # search's listing with no maker gives its LCSC number only (number_only), so that EasyEDA can be asked
                # whose part it is; EasyEDA's answer for such a number must name the maker itself
                named = P.clean_maker(r.manufacturer) if isinstance(r.manufacturer, str) else ""
                theirs = str(ln.get("manufacturer")).strip()[:60]
                foreign, number_only = "", False
                if bom_maker and r.found and not r.error and P.maker_key(ln.get("manufacturer")):
                    if not P.maker_key(named):
                        own_number = bool(r.lcsc) and not lcsc_unnamed and P.lcsc_number(r.lcsc) == P.lcsc_number(work.get("lcsc"))
                        foreign = "" if own_number else f"names no maker, so it is not {theirs}'s own listing"
                        number_only = bool(foreign) and isinstance(prov, P.LCSC_SEARCHES) and isinstance(r.manufacturer, str) \
                            and bool(P.lcsc_number(r.lcsc))
                    elif not P.same_maker(ln.get("manufacturer"), named):
                        foreign = f"is by {named[:60]}, not {theirs}"
                    elif P.other_makers(ln.get("manufacturer"), named):
                        foreign = f"names more than one maker ({named[:60]}), so it is not {theirs}'s own listing"
                if number_only:
                    notes.append(f"{prov.name}: {str(r.mpn or r.lcsc)[:60]} {foreign}: only its LCSC number is used, "
                                 "its package, description and datasheet are not (check the BOM's maker)")
                elif foreign:
                    notes.append(f"{prov.name}: {str(r.mpn or r.lcsc or 'its listing')[:60]} {foreign}: "
                                 "its package and LCSC number are not used, nor its description, datasheet and CAD "
                                 "data (check the BOM's maker)")
                if not src_said and not foreign and r.found and not r.error and r.mpn \
                        and _same(r.mpn, ln.get("mpn") or work.get("mpn", "")):   # this exact part's case text, when it
                    said = getattr(r, "package", "")                              # says it is not the plain land: kept,
                    src_said = (_case_said(said) or ("" if isinstance(prov, P.EasyEDA) else   # never the same as no
                                                     _case_refused(said, rdesc)))[:80]        # answer
                # (a bare 'SMB' has no digit: it stays only until a later source gives the full case text)
                if not re.search(r"\d", src_pkg) and not foreign and r.found and not r.error and r.mpn and (case := _case_text(
                        getattr(r, "package", "") or slash_case(rdesc, r.mpn), rdesc)) and (not src_pkg or re.search(r"\d", case)) \
                        and _same(r.mpn, ln.get("mpn") or work.get("mpn", "")):   # this exact part's case, never a
                    src_pkg, src_pkg_from = case[:80], prov.name                     # near match's (LM358DR != LM358P)
                    src_height = str((r.extra or {}).get("height") or "")[:60] if isinstance(r.extra, dict) else ""
                    src_device = str((r.extra or {}).get("device_package") or "")[:80] if isinstance(r.extra, dict) else ""
                rdims = (r.extra or {}).get("dims") if isinstance(r.extra, dict) else None
                if not src_ratings and not foreign and isinstance(r.extra, dict) and r.found and not r.error and r.mpn \
                        and _same(r.mpn, ln.get("mpn") or work.get("mpn", "")):   # this exact part's, like its case
                    src_ratings = str(r.extra.get("ratings") or "")
                if not src_dims and not foreign and isinstance(rdims, dict) and rdims and r.found and not r.error and r.mpn \
                        and _same(r.mpn, ln.get("mpn") or work.get("mpn", "")):   # this exact part's, like its case
                    from .search_land import dims_text
                    src_dims, src_dims_from = dims_text(rdims), prov.name
                if r.error and P.account_limit(r.error):    # answered, but this account may not ask: like a source
                    limited.setdefault(prov.name, r.error)  # with no key, not an unreachable one
                    continue
                if r.error:
                    if not (isinstance(prov, P.LCSC_SEARCHES) and lcsc_answered):   # one LCSC search answered: a
                        errored = True                     # second one failing does not make the line unverified
                    notes.append(f"{prov.name}: {r.error}")
                elif isinstance(prov, P.LCSC_SEARCHES):
                    lcsc_answered = True
                    tag = getattr(prov, "note_label", "jlcpcb")
                    if foreign and not number_only:            # another maker's clone: its LCSC number is not taken
                        continue
                    if number_only:                            # (round 3, A9) nobody's listing: its number, no more
                        work["lcsc"], lcsc_unnamed = r.lcsc, True
                    elif r.found:
                        work["lcsc"] = r.lcsc
                        if not desc and (r.extra or {}).get("description"):
                            desc, desc_from = r.extra["description"], prov.name
                        link = (r.extra or {}).get("datasheet")   # LCSC's copy of the datasheet: after any link
                        if link and link not in sheets:          # an official source gave (they are asked first)
                            sheet_from = sheet_from if sheet else prov.name
                            sheet = sheet or link
                            sheets.append(link)
                        makers = (r.extra or {}).get("makers") or []
                        partial = bool((r.extra or {}).get("makers_partial"))   # some listings' makers not known
                        if len(makers) == 1 and not partial:        # LCSC sells this exact MPN under one maker only
                            disagree(makers[0], prov.name)
                        elif len(makers) > 1 or partial:            # clones under the same MPN: not ours to pick
                            several = True
                            seen(*makers)
                            if not bom_maker:               # the BOM names the maker: nothing to fill
                                listed = (f"{len(makers)} makers ({', '.join(makers[:4])})" if not partial else
                                          f"several listings, not all with a known maker ({', '.join(makers[:4]) or 'none read'})")
                                notes.append(f"{tag}: {ln.get('mpn') or work.get('mpn', '')} is listed under "
                                             f"{listed}: the maker is not filled")
                    if not r.found and (r.extra or {}).get("other_maker"):   # listed, but only by another maker
                        notes.append(f"{tag}: not found ({r.extra.get('note', '')})")
                        continue
                    notes.append(f"{tag}: MPN -> {r.lcsc}" if r.found else f"{tag}: no exact MPN match")
                    if r.found and (r.extra or {}).get("package_note"):
                        notes.append(f"{tag}: {r.extra['package_note']}")
                    if (r.extra or {}).get("note") and tag != "jlcpcb":
                        notes.append(f"{tag}: {r.extra['note']}")
                elif foreign and not (r.found and listed_for(ln, r)):   # (2026-11-23 review round 2, I5) only who lists it is kept
                    seen(*([m for m in (r.extra or {}).get("makers") or [] if isinstance(m, str)] if isinstance(r.extra, dict) else [])
                         or [named])
                else:
                    another = listed_for(ln, r) if r.found else ""
                    if not another and not (src and src.found and (not r.found or not (r.has_footprint or r.has_symbol))):
                        src = r                                # a found part is kept over a later miss or a later
                                                               # answer without CAD data (official APIs give none)
                    if r.found and not lcsc_says and isinstance(prov, P.EasyEDA) and r.lcsc and r.lcsc == P.lcsc_number(ln.get("lcsc")):
                        lcsc_says = listing_text(r) or (r.mpn if own else "")   # no LCSC search answered, EasyEDA did
                        lcsc_part = lcsc_part or r
                    if another:                                # its text, links and CAD data are the other part's
                        notes.append(f"MPN mismatch: BOM {own} vs {prov.name} {another}: nothing of its listing is used")
                    elif r.found:
                        if not desc and (r.extra or {}).get("description"):
                            desc, desc_from = r.extra["description"], prov.name
                        # that exact MPN's maker, only where the source says it is the only one: its list of makers
                        # for the MPN names one (an official search), or it answered for the BOM's own LCSC number
                        # (EasyEDA: one part). A source's first hit of several, or EasyEDA's answer for the LCSC
                        # number a search picked among clones, is not this part's maker (R-SRC-5)
                        makers = (r.extra or {}).get("makers") or []
                        one = len(makers) == 1 or (not makers and isinstance(prov, P.EasyEDA) and r.lcsc
                                                   and r.lcsc == P.lcsc_number(ln.get("lcsc")))
                        several = several or len(makers) > 1
                        if len(makers) > 1:
                            seen(*makers)
                        if one and r.manufacturer and r.mpn and _same(r.mpn, ln.get("mpn") or work.get("mpn", "")):
                            disagree(P.clean_maker(r.manufacturer), prov.name)
                        if not sheet and (r.extra or {}).get("datasheet"):
                            sheet, sheet_from = r.extra["datasheet"], prov.name
                        sheets += [u for u in (r.extra or {}).get("datasheets") or [(r.extra or {}).get("datasheet")]
                                   if u and u not in sheets]
                        if r.lcsc and not work.get("lcsc") and not foreign:   # an official source (Nexar: LCSC's offer) found the LCSC
                            work["lcsc"] = r.lcsc              # number, so the unofficial JLCPCB search is not needed
                            notes.append(f"{prov.name}: MPN -> {r.lcsc}")
                    if r.found is False and getattr(prov, "official", True):
                        why = (r.extra or {}).get("note") if isinstance(r.extra, dict) else ""   # a silent miss read
                        notes.append(f"{prov.name}: not found" + (f" ({why})" if why else ""))  # like a lookup never made
                    if r.found and not another and ln.get("mpn") and r.mpn and not _same(r.mpn, ln["mpn"]):
                        notes.append(f"MPN mismatch: BOM {ln['mpn']} vs {prov.name} {r.mpn}")
                    if r.found and not another and r.has_footprint:
                        break

        if sym and fp_key:
            status = "in_library"
        elif sym and gen_fp:
            status = "in_library (generated footprint)"
        elif src and src.found and src.has_footprint:
            status = "available_easyeda" if src.has_symbol else "easyeda_footprint_only"
        elif errored and not (src and src.found) and not (work.get("lcsc") and work.get("lcsc") != ln.get("lcsc")):
            # (a source that found the part answered, an official one or JLCPCB's search with its LCSC number: one unreachable
            status = "unverified (source unreachable)"    # source (JLCPCB's blocked search) does not unverify it
        else:
            status = "needs_footprint_generation"
        if unconfigured:
            notes.append("not configured: " + ",".join(unconfigured))
        for name, err in limited.items():
            notes.append(f"{name}: not used, the account's limit is reached ({err[:120]})")
        spelt = str(src.mpn or "") if src and src.found else ""
        if own and spelt and own != spelt and own.upper() == spelt.upper() and not re.search(r"[A-Z]", own):
            ln["mpn"] = spelt                    # 'grm21br61c106ke15l': the part search's spelling of this very number;
            notes.append(f"MPN '{own}' written as {src.provider} spells it ({spelt})")   # a BOM with capitals keeps its own
        if sym and not fp_key:
            notes.append(f"local symbol OK but footprint '{sym.props.get('Footprint', '')}' not in indexed libs")
        if gen_fp and not sym:
            notes.append(f"generated footprint exists: {gen_fp}")
        rows.append({
            "line": i, "designator": ln.get("designator", ""), "qty": ln.get("qty", ""),
            "mpn": ln.get("mpn") or work.get("mpn", ""), "manufacturer": ln.get("manufacturer", ""), "lcsc": ln.get("lcsc") or (f"{work['lcsc']} (via MPN)" if work.get("lcsc") else ""),
            "value": ln.get("value", ""), "package": pkg or "",
            "status": status,
            "local_symbol": f"{sym.lib}:{sym.name} ({how})" if sym else "",
            "local_footprint": fp_key or (f"{gen_fp} (generated, by package)" if gen_fp else ""),
            "src": src.provider if src else "", "src_symbol": _yn(src and src.has_symbol),
            "src_footprint": _yn(src and src.has_footprint), "src_3d": _yn(src and src.has_3d),
            "src_mpn": src.mpn if src else "", "src_description": desc, "src_description_from": desc_from,
            "src_manufacturer": "" if bom_maker or several else maker,
            "src_manufacturer_from": "" if bom_maker or several else maker_from,
            "src_makers": "; ".join(makers_seen),
            "src_datasheet": sheet, "src_datasheet_from": sheet_from if sheet else "",
            "src_package": src_pkg, "src_package_from": src_pkg_from, "src_height": src_height,
            "src_package_said": src_said, "src_package_device": src_device, "src_dims": src_dims,
            "src_dims_from": src_dims_from if src_dims else "", "src_ratings": src_ratings, "src_lcsc": lcsc_says,
            "src_lcsc_mpn": (lcsc_part.mpn or lcsc_part.extra.get("mpn") or "") if lcsc_part else "",
            "src_lcsc_package": (lcsc_part.package or "") if lcsc_part else "",
            "src_several": "yes" if several and not bom_maker else "",   # makers the BOM does not pick between
            "src_datasheet_more": " ".join(u for u in sheets if u != sheet), "notes": "; ".join(dict.fromkeys(notes)),
        })
    return rows


SLASH_CASE = re.compile(r"(?<!\S)([A-Z0-9][A-Z0-9.+-]*)/([A-Z0-9][A-Z0-9-]*(?:/[A-Z0-9][A-Z0-9-]*)*)(?=\s|$|/)", re.I)
# the first code after the type names a package family (SOT23, SOD323F, SO16, LQFP100, HVQFN24, CFP3, TO-236AB), never a
# reel or lead-free code ('/2K5', '/NOPB', '/TR7'), which would be read as a case no land has
SLASH_PKG = re.compile(r"(?i)^(SOT|SOD|SOJ|SO|SSOP|TSSOP|MSOP|VSSOP|TSOP|QFN|HVQFN|DHVQFN|DFN|XQFN|XSON|HXSON|SON|LQFP|TQFP|"
                       r"QFP|HTQFP|BGA|TFBGA|LFBGA|WLCSP|CSP|DIP|SDIP|TO|SC|CFP|UMT|SMA|SMB|SMC|DO|MELF|SMD)-?\d")


def slash_case(desc, mpn):
    """Mouser's description of NXP / Nexperia parts names the case after the type: 'BC847C/SOT23/TO-236AB',
    '74HC595D/SOT109/SO16' (the type number, then the package codes), most often after Mouser's category ('Bipolar
    Transistors - BJT BC847C/SOT23/TO-236AB') -> 'SOT23/TO-236AB', else ''. Only when the word is this MPN's own type
    (the MPN without its ',215' packing code) and its first code names a package family, so a slash in other text, a
    reel code ('OPA2340UA/2K5') or another type's case is not read as this part's case. An empty field ends it
    ('LPC1768FBD100/LQFP100///STANDARD MARKING' -> 'LQFP100')."""
    own = _n(re.sub(r",\d{3}$", "", str(mpn or "")))
    if not own:
        return ""
    for m in SLASH_CASE.finditer(str(desc or "")):
        if _n(m.group(1)) == own and SLASH_PKG.match(m.group(2)):
            return m.group(2)
    return ""


def listing_text(r):
    """What the listing of an LCSC number (a P.SourceResult) says the part is, for comparing it with the BOM line that
    gives the number: its chip size, what its part number codes, its description ('0603 100mW 10kΩ ... Thick Film
    Resistor'). '' when it says nothing."""
    from .mpn_decode import says
    size = str(r.package or "").strip()
    return " ".join(x for x in (size if re.fullmatch(r"\d{4,5}", size) else "", says(r.mpn),
                                str((r.extra or {}).get("description") or "")) if x)[:400]


def listed_for(ln, r):
    """The part number of a source's listing when it is another part than the BOM line's own part number, else ''. An
    LCSC number is looked up by itself, so one that slipped a row answers for another part: its text gave a 22 uH coil
    the Value 10UH (stress test 2026-12-22). One part: the same number, one in the other (LM358 / LM358DR), or another
    maker's number whose code reads as the same value, size and kind. A line with no part number of its own is what its
    LCSC number is, unless its Value starts with another type number (mpn_decode.listing_differs)."""
    from . import mpn_decode as MD
    own = "" if placeholder_mpn(ln.get("mpn")) else str(ln.get("mpn") or "").strip()
    listed = str(r.mpn or (r.extra or {}).get("mpn") or "").strip() if isinstance(r.extra, (dict, type(None))) else ""
    if not listed or re.fullmatch(r"(?i)C\d+", own):
        return ""
    if not own:
        return listed if MD.listing_differs(ln, listed, r.package) == "other" else ""
    return "" if _same(own, listed) or not MD._apart(own, listed) or MD.part_relation(own, listed) == "same" else listed


def _case_text(text, desc=""):
    from .stdparts import case_text
    return case_text(text, desc or "", bare=True)


def _case_refused(text, desc=""):
    from .stdparts import case_refused
    return case_refused(text, desc or "")


def _case_said(text):
    from .stdparts import case_said
    return case_said(text)


def _n(s):
    from .kicad_index import norm_mpn      # as every MPN is compared: SMAJ5.0A is not SMAJ50A (the '.' is kept)
    return norm_mpn(s)


def _same(a, b):
    from .kicad_index import same_mpn      # one part: 22-23-2021 is Molex's 0022232021
    return same_mpn(a, b)


def _yn(v):
    return "" if v is None or v == "" else ("yes" if v else "no")


def write_reports(rows, mapping, provs, http, out, bom):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(report_file(out, ".csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = SS.DictWriter(f, fieldnames=list(rows[0]) if rows else ["line", "status"])   # no formulas from BOM cells
        w.writeheader()
        w.writerows(rows)
    counts = pd.Series([r["status"] for r in rows]).value_counts()
    md = [f"# BOM triage - `{bom}`", "", "## Summary", ""]
    md += [f"- **{k}**: {v}" for k, v in counts.items()]
    md += ["", "## Header mapping", "", "| field | BOM column |", "|---|---|"]
    c = lambda s: re.sub(r"\s*[\r\n]+\s*", " ", str(s)).replace("|", "\\|")    # a BOM cell 'A|B' or a newline must
    md += [f"| {c(k)} | {c(v)} |" for k, v in mapping.items()]               # not shift or end the table row
    md += ["", "## Lines", "", "| # | Ref | MPN | LCSC | Pkg | Status | Local symbol | Local footprint | Src sym/fp/3D | Notes |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        s3 = "/".join(x or "-" for x in (r["src_symbol"], r["src_footprint"], r["src_3d"]))
        md.append(f"| {r['line']} | {c(r['designator'][:18])} | {c(r['mpn'])} | {c(r['lcsc'])} | {c(r['package'])} | "
                  f"{r['status']} | {c(r['local_symbol'])} | {c(r['local_footprint'])} | {s3} | {c(r['notes'])} |")
    md += ["", "## Providers", "", "| provider | configured | auth |", "|---|---|---|"]
    md += [f"| {p.name} | {'yes' if p.configured() else 'no'} | {p.auth} |" for p in provs]
    hosts = {}
    for m, u, st, cached in http.log:
        h = re.sub(r"^https?://([^/]+).*", r"\1", u)
        hosts.setdefault(h, []).append(("cache " if cached else "") + str(st))
    md += ["", "## HTTP (this run)", ""] + [f"- `{h}`: {len(v)} requests -> {sorted(set(v))}" for h, v in hosts.items()]
    report_file(out, ".md").write_text("\n".join(md) + "\n", encoding="utf-8",   # a path from a C-locale non-ASCII folder
                                       errors="surrogateescape")                 # keeps its own (UTF-8) bytes
    return counts


def main(argv=None):
    ap = argparse.ArgumentParser(description="Triage a BOM against a local KiCad library and part sources")
    ap.add_argument("bom")
    ap.add_argument("--lib", action="append", default=[], help="KiCad library dir (repeatable)")
    ap.add_argument("-o", "--out", help="report path stem (.md and .csv written; default: <[setup] workspace>/reports/"
                    "triage_<BOM name> after `ecadlib init`, else out/triage)")
    ap.add_argument("--providers", help="comma list in order (default: [providers] order in the rules, else "
                    "nexar,digikey,mouser,jlcpcb_search,lcsc_search,easyeda: the official APIs first); plugins: `ecadlib plugins list`")
    ap.add_argument("--offline", action="store_true", help="use HTTP cache only")
    from .firstrun import default_cache    # <workspace>/http_cache when a workspace is set up
    ap.add_argument("--cache", default=default_cache())
    ap.add_argument("--rate", type=float, default=1.0, help="min seconds between requests per host")
    ap.add_argument("--rules", help="library rules file; its [bom] columns name your BOM headers (default: ecadlib.toml found from here)")
    ap.add_argument("--json", action="store_true", help="print the result as JSON (bom, lines, mapping, counts, rows, reports)")
    a = ap.parse_args(argv)
    from .firstrun import default_out, rules_start
    given_out = bool(a.out)
    a.out = a.out or default_out("triage", a.bom)
    if Path(a.out).suffix.lower() in (".md", ".csv", ".json"):         # -o out/t.md: the stem out/t, as before
        a.out = str(Path(a.out).with_suffix(""))

    from . import rules as RU
    from . import plugins as PL
    rules = RU.load(a.rules, start=rules_start(str(Path(a.out).parent), given_out))
    from .firstrun import bom_hint
    try:
        lines, mapping = read_bom(a.bom, RU.bom_columns(rules), rules)
    except (ValueError, OSError) as e:                   # unreadable / headerless BOM: a message, not a traceback
        from .cliutil import plain
        print(f"ecadlib triage: cannot read BOM: {plain(e)}" + bom_hint(e), file=sys.stderr)
        return 2
    if not lines:
        print(f"ecadlib triage: cannot read BOM: {a.bom}: the BOM has a header but no part rows" + bom_hint("no part rows"),
              file=sys.stderr)
        return 2
    http = CachedHTTP(a.cache, min_interval=a.rate, offline=a.offline)    # after the BOM: a bad one writes nothing
    try:
        provs = [] if a.providers is not None and not a.providers.strip(",; ") else \
            [c(http) for c in PL.select(a.providers, rules, default=P.DEFAULT_ORDER)]   # --providers "": none (local only)
    except ValueError as e:
        print(f"ecadlib triage: {e}", file=sys.stderr)
        return 2
    index = KiCadIndex(a.lib)
    say = (lambda *x: None) if a.json else print
    from . import term as TM
    say(f"BOM: {len(lines)} lines; {columns_note(lines, mapping)}")
    if a.lib or TM.VERBOSITY > 0:
        say(f"your KiCad libraries: {len(index.symbols)} symbols, {len(index.footprints)} footprints")
    rows = triage(lines, index, provs, http)
    counts = write_reports(rows, mapping, provs, http, a.out, a.bom)
    if a.json:                                           # stable shape: docs/command-line.md "Machine-readable output (--json)"
        print(json.dumps({"bom": str(a.bom), "lines": len(rows), "mapping": mapping,
                          "counts": {str(k): int(v) for k, v in counts.items()}, "rows": rows,
                          "reports": [report_file(a.out, x).as_posix() for x in (".md", ".csv")]}, indent=2, default=str))
        return 0
    print_result(rows, counts, a)


TRIAGE_WORDS = {   # triage status -> (term status, plain words)
    "in_library": ("ready", "in your library"),
    "in_library (generated footprint)": ("ready", "in your library (footprint generated)"),
    "available_easyeda": ("signoff", "found online (EasyEDA)"),
    "easyeda_footprint_only": ("held", "footprint online, no symbol"),
    "unverified (source unreachable)": ("skipped", "not checked: source unreachable"),
    "needs_footprint_generation": ("held", "needs a new footprint"),
}


def _lib_out(bom):
    """The librarian folder to suggest for this BOM: <[setup] workspace or ecadlib_workspace>/librarian/<BOM name>."""
    from .firstrun import bom_stem, default_out
    out = default_out("librarian", bom)
    stem = bom_stem(bom)
    return out if out != "out/librarian" else f"ecadlib_workspace/librarian/{stem}"


def print_result(rows, counts, a, t=None):
    """Terminal view: a row per BOM line in plain words (-v: the source notes), the counts, the next step."""
    from . import messages as M, term as TM
    t = t or TM.Term()
    table, by, plugin_failed = [], {}, 0
    for r in rows:
        st, word = TRIAGE_WORDS.get(r["status"], ("info", r["status"].replace("_", " ")))
        src = str(r.get("src") or "")
        if "EasyEDA" in word and src and "easyeda" not in src.lower():   # the status key is kept for old readers;
            word = word.replace("EasyEDA", src) if "(" in word else f"{word} ({src})"   # the words name the source
        if str(r["status"]).startswith("unverified") and re.search(r"plugin (?:error|returned)", str(r.get("notes") or "")):
            plugin_failed += 1                        # a plugin that failed: not a network or key problem
        by[word] = by.get(word, 0) + 1                # the summary counts what the rows say (the source's own name)
        table.append([str(r["line"]), t.status(st, word), r["mpn"][:32], r["lcsc"],
                      M.clean(r["notes"])[:200] if t.verbose else ""])
    t.table(table, right=(0,))
    if not rows:
        by = {TRIAGE_WORDS.get(str(k), ("", str(k)))[1]: int(v) for k, v in counts.items()}
    unreach = sum(int(v) for k, v in counts.items() if str(k).startswith("unverified")) - plugin_failed
    notes = []
    if plugin_failed:
        notes.append((f"{M.plural(plugin_failed, 'line')} could not be checked: a part source plugin failed (the "
                      "report's notes say which)", "fix or remove the plugin (`ecadlib plugins list`); -v shows the notes"))
    if unreach > 0:
        notes.append((f"{M.plural(unreach, 'line')} could not be checked: the part sources were not reachable"
                      + (" (--offline: only the cache)" if a.offline else ""),
                      "run again online, or add API keys (`ecadlib doctor` lists them)"))
    stem = Path(a.out)
    from .cliutil import shell_word as q             # a BOM name with spaces stays one word when pasted
    t.summary(f"{M.plural(len(rows), 'BOM line')}: " + ", ".join(f"{v} {k}" for k, v in by.items()),
              written=[(str(report_file(stem, ".md")), "triage report"), (str(report_file(stem, ".csv")), "the same as a table")],
              next=[(f"ecadlib librarian {q(a.bom)} -o {q(_lib_out(a.bom))}", "fill the missing parts and build the library")],
              notes=notes)

if __name__ == "__main__":
    sys.exit(main())
