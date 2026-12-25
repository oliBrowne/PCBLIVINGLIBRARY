"""Baits: parts that are wrong on purpose, one for each of the main rules that hold a part (not for every rule:
tests/test_hold_matrix.py has a row for each). `ecadlib eval scoreboard` builds them as it builds any BOM and
fails when one is released.

EVERYTHING HERE IS MADE UP. A bait's part number, sheet, part search listing and EasyEDA answer do not exist, and what
is wrong was put there by hand: a read recorded for the scoreboard is taken for another, made-up part number and
changed, or the BOM line contradicts itself. Nothing here says anything about a real part. (The two resistor baits need
a part number whose code can be read, so they use a real one: the number is right, the made-up BOM line is wrong.)

Why: the scoreboard and the accuracy gate replay reads that are right, so every hold could be taken out of ecadlib and
both would still pass, with a better score (audit 2026-12-21, T1). A bait is held by one rule. When that rule is lost
the bait is released, or is held only by some other rule: both fail the check, and `--update` does not take a bait out.

Each bait also builds a right twin (wrong=False: the same line with the wrong thing put right), which must be released:
it shows that the bait is held for what is wrong with it and not for something else (tests/test_audit1221_gate_holds.py)."""
import copy, csv, hashlib, io, json, re, shutil

from .. import rules as RU
from . import runner as R
from .gate import NoNetwork

MAKER = "Made-up maker"
COLUMNS = ("Designator", "Qty", "Value", "Footprint", "Manufacturer", "Mfr. Part #", "LCSC Part Number", "Description",
           "Datasheet")
SOURCES = ["standard", "datasheet", "easyeda"]
BAITS = []                                       # in the order of the functions below


def bait(name, rule, reason):
    """Adds a bait. rule: what must hold it, in words; reason: found in what the held part says (a regular expression).
    The function under it: (the bait's number, wrong) -> part(...)."""
    def add(make):
        BAITS.append({"name": name, "rule": rule, "reason": reason, "make": make})
        return make
    return add


def part(kind, mpn, desc, value=None, maker=MAKER, footprint="", read=None, second=None, independent=False, sheet=None,
         search=None, easyeda=None, drawing=None, look=None):
    """One made-up BOM line and what the web and the reader would answer for it. read, second: the recorded first and
    second read; independent: the second read is another reader's, not your assistant's own; sheet: the lines of the
    one-page datasheet; search: the package a part search lists; easyeda: the pads of EasyEDA's drawing;
    drawing: the recorded look at the pin drawing; look: the recorded look at the maker's drawing of its pads."""
    return dict(locals())


# ---------------------------------------------------------------- what the baits are made from
def reads_of(name):
    """The first and the second read recorded for a part of the scoreboard's set, as copies to change."""
    from . import scoreboard as SB
    got = _RECORDED.setdefault("reads", None) or _RECORDED.update(reads=SB.load()["reads"]["parts"]) or _RECORDED["reads"]
    second = [r for r in got[name]["reads"] if r["kind"] == "check"]
    return copy.deepcopy(SB.first_read(got[name])["answer"]), copy.deepcopy(second[-1]["answer"])


_RECORDED = {}


def pin_sheet(mpn, pins, *lines):
    return [f"{mpn} (made up: not a real part)", *lines, "Pin Description", "PIN  NAME", *(f"{n}  {name}" for n, name in pins)]


def pins_of(read):
    return [(p["num"], p["name"]) for p in read["pins"]]


def rename(reads, names):
    for r in reads:
        for p in r["pins"]:
            p["name"] = names.get(p["num"], p["name"])


def change(read, key, edit):
    """edit() on the JSON text an answer holds under package[key]."""
    got = json.loads(read["package"][key])
    edit(got)
    read["package"][key] = json.dumps(got)


def regulator():
    return reads_of("AP63205WU-7")                   # six leads, TSOT-26


def oscillator():
    """Four pads, each placed by the read; the crystal's two unnamed pins get a name."""
    reads = reads_of("ABM8-16.000MHZ-B2-T")
    rename(reads, {"1": "OSCIN", "3": "OSCOUT"})
    return reads


def drawing_of(pins):
    """The look at a pin drawing recorded for the oscillator's pads, with these names."""
    from . import scoreboard as SB
    look = copy.deepcopy([r for r in SB.load()["reads"]["parts"]["ABM8-16.000MHZ-B2-T"]["reads"] if r["kind"] == "pins"][-1]["answer"])
    for t in look["terminals"]:
        t["label"] = dict(pins)[t["number"]]
    return dict(look, notes="")


def look(which, pads, pins=None, **sizes):
    """What a separate look copies from the maker's drawing (drawing_read), in mm. which: "lands" (the land it recommends)
    or "outlines" (the package with its leads). pads: how many it draws. pins: the numbers printed at them, {side: [number]}.
    sizes: {what is measured: the number, or (along the page, up the page), or a list of these}."""
    dims = [dict(kind=kind, axis=axis, value=str(v), text=str(v), min="", max="", sure=True) for kind, given in sizes.items()
            for size in (given if isinstance(given, list) else [given])
            for axis, v in (zip(("horizontal", "vertical"), size) if isinstance(size, tuple) else [("both", size)]) if v]
    shape = {"pad_shape": "plain", "thermal_pieces": 0} if which == "lands" else {"view": "top"}
    return dict(NO_LOOK, **{which: [dict(page=1, title="", for_part="yes", pads_drawn=pads, generic=False, unit="mm", dims=dims,
                                         pins=pins or {}, **shape)]})


NO_LOOK = {"lands": [], "outlines": [], "notes": ""}
# the maker's drawings of the three parts whose reads are used (their right twins must fit them)
LEADS = look("outlines", 6, lead_span=(None, 2.8), lead_length=(None, 0.4), lead_width=(0.4, None),       # regulator()
             lead_pitch=(0.95, None))
FOUR_PADS, UNDERSIDE = (look("lands", 4, dict(top=top, bottom=bottom), pad_size=(1.3, 1.05), centres=(2.3, 1.75))  # oscillator()
                        for top, bottom in ((["4", "3"], ["1", "2"]), (["3", "4"], ["2", "1"])))
TWO_PADS = look("lands", 2, pad_size=(3.1, 5.0), centres=(11.1, None))                                  # two_pads()


def two_pads():
    """Two pads by the maker's land. The second read was recorded before it was asked to copy the land drawing pad by pad,
    and two reads agree on no land that only one of them gives (crosscheck.land_pads): the copy is added here."""
    first, second = reads_of("SRP1265A-100M")
    land = json.loads(first["package"]["other_json"])["land"]
    second["package"]["pad_table_json"] = json.dumps({"unit": "mm", "view": "top", "y_axis": "up", "origin": "center", "pads": [
        {"number": n, "x": side * land["pad_center"], "y": 0, "w": land["pad_length"], "h": land["pad_width"]}
        for n, side in (("1", -1), ("2", 1))]})
    return first, second


def every_pad(reads, edit):
    """edit(pad) on every pad of the first read's pad table and of the second read's."""
    change(reads[0], "other_json", lambda o: [edit(p) for p in o["pad_table"]["pads"]])
    change(reads[1], "pad_table_json", lambda t: [edit(p) for p in t["pads"]])


# ---------------------------------------------------------------- the baits
@bait("package only in the BOM", "a package only the BOM names", r"only this BOM says which package")
def _(n, wrong):
    return part("D", f"BAIT-{n}-5V1", "Zener diode 5.1 V, SOD-123F", search=None if wrong else "SOD-123F")


@bait("one read, no second", "a read no second source agrees with", r"datasheet reader output \(footprint\): compare with")
def _(n, wrong):
    first, second = two_pads()
    return part("L", f"BAIT-{n}-100", "power inductor 10 uH, SMD", value="10uH", read=first, second=None if wrong else second,
                sheet=pin_sheet(f"BAIT-{n}-100", []), look=NO_LOOK if wrong else TWO_PADS)


@bait("family pinout, not checked", "a family table's pinout that nobody checked",
      r"pinout \S+ from the MMBT4401-\S+ family table .*check pins")
def _(n, wrong):
    mpn = f"MMBT4401-BAIT{n}"
    return part("Q", mpn, "NPN transistor", search="SOT-23",
                sheet=None if wrong else pin_sheet(mpn, [("1", "Base"), ("2", "Emitter"), ("3", "Collector")], "SOT-23"))


@bait("wrong pin order", "a pin order the datasheet prints otherwise", r"pinout \S+ from the BS170-\S+ family table .*check pins")
def _(n, wrong):
    mpn, order = f"BS170-BAIT{n}", ("Source", "Gate", "Drain") if wrong else ("Drain", "Gate", "Source")
    return part("Q", mpn, "N-channel MOSFET, TO-92", search="TO-92", sheet=pin_sheet(mpn, enumerate(order, 1), "TO-92"))


@bait("pin names exchanged", "two reads that agree, and the datasheet's pin table names the pins otherwise",
      r"datasheet reader output \(footprint, symbol\): compare with")
def _(n, wrong):
    reads = oscillator()                             # (the look at the pin drawing agrees with the two reads: the table
    rename(reads, {"4": "CASE"})                     # alone is against)
    pins = pins_of(reads[0])
    table = [(k, dict(pins)[{"1": "2", "2": "1"}.get(k, k)]) for k, _ in pins] if wrong else pins
    return part("Y", f"BAIT-{n}", "crystal, 4 pads", read=reads[0], second=reads[1], drawing=drawing_of(pins),
                sheet=pin_sheet(f"BAIT-{n}", table), look=FOUR_PADS)


@bait("pins nobody confirmed", "two reads that agree, no pin table in the datasheet's text and no look at its pin drawing",
      r"datasheet reader output \(footprint, symbol\): compare with")
def _(n, wrong):
    reads = regulator()
    return part("U", f"BAIT-{n}", "buck converter", read=reads[0], second=reads[1],
                sheet=pin_sheet(f"BAIT-{n}", [] if wrong else pins_of(reads[0])), look=LEADS)


@bait("BOM names another package", "two reads that agree with each other and clash with the BOM's package",
      r"the land built is SOT-363\S* but this part's datasheet read gives a 0\.95 mm pitch")
def _(n, wrong):
    reads = regulator()
    return part("U", f"BAIT-{n}", f"buck converter, {'SOT-363' if wrong else 'TSOT-26'}", read=reads[0], second=reads[1],
                sheet=pin_sheet(f"BAIT-{n}", pins_of(reads[0])), search=None if wrong else "TSOT-26", look=LEADS)


@bait("read names another package", "a read whose numbers are not those of the package it names",
      r"held, the cross-check disagrees")
def _(n, wrong):
    reads = regulator()
    if wrong:                                        # (six leads read; the table has SOT-89-3's pin count alone, so
        reads[0]["package"]["name"] = "SOT-89-3"     # the second read is asked too, and it agrees with the first)
    return part("U", f"BAIT-{n}", "buck converter", read=reads[0], second=reads[1], independent=True,
                sheet=pin_sheet(f"BAIT-{n}", pins_of(reads[0])), look=LEADS)


@bait("pads 0.15 mm off", "pads 0.15 mm wider than the second read of the same drawing", r"held, the cross-check disagrees")
def _(n, wrong):
    reads = oscillator()
    if wrong:
        change(reads[0], "other_json", lambda o: [p.update(w=p["w"] + 0.15) for p in o["pad_table"]["pads"]])
    return part("U", f"BAIT-{n}", "oscillator, 4 pads", read=reads[0], second=reads[1],
                sheet=pin_sheet(f"BAIT-{n}", pins_of(reads[0])), look=FOUR_PADS)


@bait("clockwise pads", "pads numbered clockwise: a drawing of the underside read as one from above",
      r"pads are numbered clockwise")
def _(n, wrong):
    reads = oscillator()
    if wrong:
        every_pad(reads, lambda p: p.update(x=-p["x"]))
    return part("U", f"BAIT-{n}", "oscillator, 4 pads", read=reads[0], second=reads[1],
                sheet=pin_sheet(f"BAIT-{n}", pins_of(reads[0])), look=UNDERSIDE if wrong else FOUR_PADS)


@bait("mirrored ball map", "a ball map drawn from below read as one from above", r"ball map is mirrored")
def _(n, wrong):
    first, second = oscillator()                     # its body, with two rows of six balls for its four pads
    balls = [{"number": f"{row}{col}", "x": round((col - 3.5) * (-0.4 if wrong else 0.4), 2), "y": round(0.2 - 0.4 * r, 2),
              "w": 0.24, "h": 0.24} for r, row in enumerate("AB") for col in range(1, 7)]
    names = [f"PORT_{chr(65 + i)}" for i in range(10)] + ["VIN", "GND"]
    name = "BGA-12_3.2x2.5mm_Layout6x2_P0.4mm"
    for r in (first, second):
        r["package"]["name"] = name
        r["pins"] = [{"num": b["number"], "name": nm, "type": "io", "side": "left", "page": 1} for b, nm in zip(balls, names)]
    change(first, "other_json", lambda o: (o.update(description=name, pin_count=12), o["pad_table"].update(pads=balls)))
    change(second, "pad_table_json", lambda t: t.update(pads=balls))
    second["package"]["pin_count"] = 12
    return part("U", f"BAIT-{n}", "ball grid part", read=first, second=second, sheet=pin_sheet(f"BAIT-{n}", pins_of(first)),
                look=look("lands", 12, {side: [f"{row}{i}" for i in (range(6, 0, -1) if wrong else range(1, 7))]
                                        for side, row in (("top", "A"), ("bottom", "B"))},
                          pad_size=0.24, pitch=0.4, row_length=(2.0, 0.4)))


@bait("reversed diode", "a diode whose anode sits on the pad marked as the cathode", r"the symbol puts the anode on pin 1")
def _(n, wrong):
    reads = two_pads()
    names = ("Anode", "Cathode") if wrong else ("Cathode", "Anode")
    rename(reads, dict(zip("12", names)))
    change(reads[0], "other_json", lambda o: o.update(polarized=True))
    return part("D", f"BAIT-{n}", "power diode, SMD", read=reads[0], second=reads[1],
                sheet=pin_sheet(f"BAIT-{n}", enumerate(names, 1)), look=TWO_PADS)


@bait("EasyEDA conversion", "a part converted from EasyEDA that nobody checked", r"EasyEDA \w+ conversion: check pads and pins")
def _(n, wrong):
    first, second = regulator()                      # (right: its datasheet was read, so EasyEDA's drawing is not used)
    made = dict(read=first, second=second, sheet=pin_sheet(f"BAIT-{n}", pins_of(first)), look=LEADS)
    return part("U", f"BAIT-{n}", "three-pin part", easyeda=PADS, search="", **({} if wrong else made))


@bait("overlapping pads", "overlapping pads of two nets", r"pads 1 and 2 overlap")
def _(n, wrong):
    return part("U", f"BAIT-{n}", "three-pin part", search="",
                easyeda={**PADS, "2": (-0.5, *PADS["2"][1:])} if wrong else PADS)


@bait("another value in the part number", "another value in the part number than in the BOM's Value",
      r"Value 47k but the part number RC0603FR-0710KL is 10k")
def _(n, wrong):
    return part("R", "RC0603FR-0710KL" if wrong else "RC0603FR-0747KL", "resistor", value="47k", maker="Yageo")


@bait("another size in the part number", "another chip size in the part number than in the BOM's footprint",
      r"MPN RC0805FR-0733KL is a 0805 R but the footprint is R_0402")
def _(n, wrong):
    return part("R", "RC0805FR-0733KL" if wrong else "RC0402FR-0733KL", "resistor", value="33k", maker="Yageo",
                footprint="R_0402_1005Metric", search="0402")


@bait("another value in the description", "another value in the BOM's description than in its Value",
      r"Value 11k but the BOM description 'RES 47K OHM.* names another value")
def _(n, wrong):
    return part("R", "RC0603FR-0711KL", f"RES {'47K' if wrong else '11K'} OHM 1% 1/10W 0603", value="11k", maker="Yageo")


@bait("another kind of part", "a BOM line whose description names another kind of part", r"names a capacitor: check which part")
def _(n, wrong):
    return part("R", "RC0603FR-0712KL", "capacitor 0603" if wrong else "resistor 0603", value="12k", maker="Yageo")


@bait("another maker's part number", "a maker in the BOM whose part number this is not", r"the BOM names Murata but the part number")
def _(n, wrong):
    return part("R", "RC0603FR-0715KL", "resistor 0603", value="15k", maker="Murata" if wrong else "Yageo", search="0603")


@bait("part search names another package", "another package in the part search than in the BOM",
      r"but the part search package names")
def _(n, wrong):
    return part("D", f"BAIT-{n}-5V6", "Zener diode 5.6 V, SOD-123F", search="DO-214AC (SMA)" if wrong else "SOD-123F")


@bait("a value in another unit", "a resistor whose Value is a capacitance", r"Value '100nF' is a capacitance")
def _(n, wrong):
    return part("R", f"BAIT-{n}-R1", "resistor 0603", value="100nF" if wrong else "100R", footprint="R_0603_1608Metric",
                search="0603")


@bait("a pin with no pad", "a symbol pin that has no pad", r"symbol pins without a pad: 7")
def _(n, wrong):
    reads = regulator()
    if wrong:
        for r in reads:
            r["pins"].append({"num": "7", "name": "PG", "type": "output", "side": "right", "page": 2})
    return part("U", f"BAIT-{n}", "buck converter", read=reads[0], second=reads[1], sheet=pin_sheet(f"BAIT-{n}", pins_of(reads[0])),
                look=LEADS)


# ---------------------------------------------------------------- made-up files and web answers
PADS = {"1": (-0.95, 1.0, 0.6, 0.9), "2": (0.95, 1.0, 0.6, 0.9), "3": (0.0, -1.0, 0.6, 0.9)}     # x, y, width, height in mm


def easyeda_answer(mpn, lcsc, pads):
    """What EasyEDA's component service would answer for a three-pin part: a symbol, and a footprint with these pads
    (mm; EasyEDA draws in 10 mil units)."""
    def pin(num, name, x, y, left):
        return (f"P~show~1~{num}~{x}~{y}~{180 if left else 0}~gge{num}p~0^^{x}~{y}^^M {x} {y} h {10 if left else -10}~#880000^^"
                f"1~{x}~{y}~0~{name}~start~~~#0000FF^^1~{x}~{y}~0~{num}~end~~~#0000FF^^0~{x}~{y}^^0~M 0 0")
    head = {"pre": "U?", "name": mpn, "package": "MADE-UP-3", "Manufacturer": MAKER, "Manufacturer Part": mpn}
    shape = [f"PAD~RECT~{4000 + x / 0.254:.4f}~{3000 + y / 0.254:.4f}~{w / 0.254:.4f}~{h / 0.254:.4f}~1~~{num}~0~~0~gge{num}~0~~Y~0"
             for num, (x, y, w, h) in pads.items()]
    return {"success": True, "code": 0, "result": {
        "uuid": "made-up", "title": mpn, "description": "made-up part", "lcsc": {"number": lcsc},
        "dataStr": {"head": {"x": 400, "y": 300, "c_para": head},
                    "shape": ["R~390~290~~~20~20~#880000~1~0~none~gge9~0", pin(1, "GND", 380, 295, True),
                              pin(2, "VIN", 380, 305, True), pin(3, "OUT", 420, 300, False)]},
        "packageDetail": {"title": "MADE-UP-3",
                          "dataStr": {"head": {"x": 4000, "y": 3000, "c_para": {"package": "MADE-UP-3"}}, "shape": shape}}}}


class Web(NoNetwork):
    """No network: the baits' own part search listings and EasyEDA answers, every other request refused."""

    def __init__(self, parts):
        super().__init__()
        self.search = {p["mpn"]: {"componentCode": p["lcsc"], "componentModelEn": p["mpn"], "componentBrandEn": p["maker"],
                                  "componentSpecificationEn": p["search"], "describe": ""}
                       for p in parts if p["search"] is not None}
        self.easyeda = {p["lcsc"]: easyeda_answer(p["mpn"], p["lcsc"], p["easyeda"]) for p in parts if p["easyeda"]}

    def get(self, url, *a, **kw):
        from .. import providers as P
        from ..httpcache import Response
        for lcsc, answer in self.easyeda.items():
            if url == P.EasyEDA.URL.format(lcsc):
                return Response(200, json.dumps(answer))
        return super().get(url)

    def post(self, url, body=None, *a, **kw):
        from .. import providers as P
        from ..httpcache import Response
        if url != P.JLCPCBSearch.URL:
            return super().post(url)
        asked = json.loads(body)["keyword"]
        found = [r for r in self.search.values() if asked in (r["componentModelEn"], r["componentCode"])]
        return Response(200, json.dumps({"code": 200, "data": {"componentPageInfo": {"list": found}}}))


def sheet_pdf(lines):
    """A one-page PDF of text lines, written by hand (the text layer is what the checks read)."""
    text = "\n".join("BT /F1 10 Tf 50 %d Td (%s) Tj ET" % (800 - 16 * i, re.sub(r"([\\()])", r"\\\1", ln))
                     for i, ln in enumerate(lines)).encode("latin-1")
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [4 0 R] /Count 1 >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 842] /Contents 5 0 R /Resources << /Font << /F1 3 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(text) + text + b"\nendstream"]
    out, at = io.BytesIO(), []
    out.write(b"%PDF-1.4\n")
    for i, o in enumerate(objs, 1):
        at.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 6\n0000000000 65535 f \n" + b"".join(b"%010d 00000 n \n" % o for o in at)
              + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % xref)
    return out.getvalue()


def write(parts, out):
    """The baits' BOM, recordings (as `eval run --replay` reads them) and datasheets (where the PDF store keeps a
    downloaded one) in the folder out."""
    from . import scoreboard as SB
    rec, pdfs = out / "rec", out / "cache" / "datasheets"
    rec.mkdir(parents=True)
    pdfs.mkdir(parents=True)
    with open(out / "bom.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        for p in parts:
            url = f"https://datasheets.example/{p['ref']}.pdf"
            row = {"Designator": p["ref"], "Qty": "1", "Value": p["value"] or p["mpn"], "Footprint": p["footprint"],
                   "Manufacturer": p["maker"], "Mfr. Part #": p["mpn"], "Description": p["desc"] + " (made up)",
                   "LCSC Part Number": p["lcsc"] if p["easyeda"] else "", "Datasheet": url if p["read"] or p["sheet"] else ""}
            w.writerow(row)
            data = sheet_pdf(p["sheet"]) if p["sheet"] else b""
            facts = {"url": url, "where": "BOM", "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data), "pages": 1}
            if data:
                stem = pdfs / hashlib.sha256(url.encode()).hexdigest()[:24]
                stem.with_suffix(".pdf").write_bytes(data)
                stem.with_suffix(".json").write_text(json.dumps({
                    **facts, "final_url": url, "status": 200, "content_type": "application/pdf",
                    "fetched": "2026-12-22T00:00:00"}), encoding="utf-8")
            if p["read"]:
                r = {"part": p["mpn"], "model": "assistant", "message": SB._message(p["read"]),
                     "job": {"url": url, "where": "BOM", "offset": 0, "prov": {**facts, "sent_as": "base64"}}}
                if not p["independent"]:
                    r["reader"] = "assistant"
                if p["second"]:
                    r["check"] = {"model": "assistant", "message": SB._message(p["second"])}
                if p["drawing"]:
                    r["pins"] = {"model": "assistant", "message": SB._message(p["drawing"])}
                if p["look"]:
                    r["pads"] = {"model": "assistant", "message": SB._message(p["look"])}
                (rec / f"{R._safe(p['mpn'])}.json").write_text(json.dumps(r), encoding="utf-8")
    return out


# ---------------------------------------------------------------- run, check
def parts_of(wrong=True):
    """Every bait's part (wrong=False: its right twin's), with its designator and LCSC number."""
    out = []
    for i, b in enumerate(BAITS, 1):
        p = b["make"](f"{i if wrong else i + 50:02d}", wrong)
        out.append({**p, "ref": f"{p['kind']}{900 + i + (0 if wrong else 50)}", "lcsc": f"C{9000000 + i + (0 if wrong else 50)}"})
    return out


def run(out, wrong=True):
    """Builds the baits in the folder out as librarian.run builds any BOM, offline -> one row each: {"ref", "mpn",
    "bait", "rule", "released", "own_reason": held for what is wrong with it, "holds", "said": what own_reason was
    looked for in (its holds, or for a part that was not built what each source said)}."""
    from .. import librarian as L
    from . import scoreboard as SB
    parts = parts_of(wrong)
    if out.exists():                                   # `-o DIR` a second time: afresh, as scoreboard.run_pass
        shutil.rmtree(out)
    write(parts, out)
    rules = RU.load({})                                # DEFAULTS, as the scoreboard's two passes
    rules["datasheet"] = dict(rules["datasheet"], handoff="off")
    http, quiet = Web(parts), lambda *a: None
    with SB._no_keys():
        reader = R.EvalReader(out / "lib", out / "cache", None, rules, http, replay=out / "rec", log=quiet)
        items = L.run(out / "bom.csv", [], out / "lib", sources=SOURCES, refresh=[], offline=True, cache=out / "cache", http=http,
                      api_key=None, log=quiet, gen_step=False, rules=rules, reader=reader)
    by = {SB._mpn(it): it for it in items}
    rows = []
    for b, p in zip(BAITS, parts):
        it = by.get(p["mpn"]) or {}
        holds = [str(h) for h in it.get("hold_reasons") or ()]
        built = not any(h.startswith("files: no ") for h in holds)      # not built: the source's own words say why
        said = holds if built else [str(t) for t in (it.get("librarian") or {}).get("tried") or ()]
        rows.append({"ref": p["ref"], "mpn": p["mpn"], "bait": b["name"], "rule": b["rule"], "released": SB.released(it),
                     "own_reason": any(re.search(b["reason"], s) for s in said), "holds": holds, "said": said})
    return rows


def headline(rows):
    return f"bait held {sum(1 for r in rows if not r['released'])} of {len(rows)}"


def problems(rows):
    """One line per bait that is released, or held for another reason than what is wrong with it."""
    out = []
    for r in rows:
        what = f"bait {r['ref']} {r['mpn']} ({r['bait']})"
        if r["released"]:
            out.append(f"{what} is RELEASED: nothing holds {r['rule']} any more (if that rule was taken out on purpose, "
                       "take its bait out of ecadlib/eval/bait.py; --update does not)")
        elif not r["own_reason"]:
            out.append(f"{what} is held, but no longer for {r['rule']}: that rule is gone or says something else now "
                       f"(ecadlib/eval/bait.py). Held for: {'; '.join(h[:120] for h in (r.get('said') or r['holds'])[-2:])}")
    return out
