"""A footprint held against the maker's own drawing before its part is released: one of KiCad's or the checked table's
taken by its name (applies, judge), and one built from a datasheet read (from_read, judge_read).

KiCad's symbol names a footprint, or the BOM or the part search names a package KiCad has one for, and until 2026-12-22
that name was all that was looked at: the pads themselves were never compared with the datasheet (Oliver 2026-12-22: that
comparison comes first). The comparison is drawing_check's; this module says which footprints are asked about and what
an answer means for the release:

- the pads are the maker's printed copper, or every lead of the maker's drawing lies on its pad: released;
- a lead off its pad, another number of pads, a thermal pad only one of them has: held;
- the maker prints its own copper, the pads are more than FAR from it (or by how much is not known), and the leads
  could not be shown to fit: held; nearer than that: released with a warning that names the difference;
- nothing to compare (no key, no PDF, a datasheet that draws neither): released as before, with a warning that says the
  pads were not compared. KiCad's footprints were right on 89 of the 92 compared by hand, and a missing drawing is no
  sign against one. A footprint that an earlier look found wrong for this part stays held then (earlier_no).

Pads built from a read have no such record: two reads that make the same mistake agree with each other (stress test
2026-12-22: 34 of 98 wrong lands released that way). They are released only when the separate look at the drawing shows
them: the maker's printed copper, or, where the maker prints none, every lead on its pad; and only when that drawing is
surely this part's."""
import hashlib
import json
import re

from .kicad_index import norm_mpn

CHIP = re.compile(r"_(?:01005|0201|0402|0603|0805|1008|1206|1210|1808|1812|2010|2512)_\d{4}Metric")
NO_PART = ("TestPoint", "Fiducial", "MountingHole", "NetTie", "Jumper", "Symbol")   # KiCad libraries of bare copper
NAMED = ("kicad:", "standard:")
FAR = 0.3        # mm: crystals and can capacitors in KiCad differ from their makers' lands by up to 0.3 (12 of 127, all right)
HELD, NOTED, FITS = "held", "not compared", "fits"


def applies(st):
    """Is this part's footprint one that stands for a maker's package by its name: KiCad's, or the built-in table's of
    standard packages? Not a chip land (resistor, capacitor, LED, fuse: sized by its EIA code; the maker's sheet gives a
    range of lands) and not bare copper (a test point). Not a part already held: its drawing is read when nothing else is
    left to settle."""
    src = str((st.get("footprint") or {}).get("source") or "")
    if not src.startswith(NAMED) or not st.get("symbol") or st.get("verify"):
        return False
    lib, _, name = src.partition(":")[2].rpartition(":")
    return lib not in NO_PART and not CHIP.search(name)


def owes_proof(st):
    """The hold of a land the part search's case fits but does not settle (librarian.case_leaves_open), kept unless the
    maker's own drawing shows this very land under the part's leads; None for every other land."""
    fp = st.get("footprint") or {}
    owed, src, by = st.get("land_by_drawing") or {}, str(fp.get("source") or ""), fp.get("chosen_by") or fp.get("chosen")
    if not owed or src.rpartition(":")[2] != owed.get("land") or by and by != "assistant":      # (a person's own pick was looked at)
        return None
    return f"footprint: {owed['land']}: the part search's case leaves {owed['why']} open, and no drawing of the maker's was read that shows it"


_SIZE_ONLY = re.compile(r"(?:pad_size|exposed_size) [\d.]+ mm in the drawing, [\d.]+ mm in the pads")


def same_places(verdict):
    """Do all pads stand where the maker's printed land has them, with only their sizes a little off (judge: NOTED)? That
    shows the land's pitch and rows, which is what owes_proof asks for."""
    v = verdict or {}
    return v.get("land") == "differs" and bool(v.get("why")) and all(_SIZE_ONLY.fullmatch(str(w)) for w in v["why"])


def from_read(st):
    """Were this part's pads built from the numbers of a datasheet read (and is nothing else holding it)?"""
    return str((st.get("footprint") or {}).get("source") or "").startswith("datasheet:") and bool(st.get("symbol")) \
        and not st.get("verify")


def land_print(text, mpn):
    """What an earlier look's no is remembered by: this part number and these very pads (not the file's other text)."""
    from . import librarian as L
    pads = sorted([str(p[0])] + [round(float(x), 3) for x in p[1:5]] for p in L.land_holes(text))
    return hashlib.sha256(json.dumps([norm_mpn(mpn, dots=False), pads]).encode()).hexdigest()[:24]


def earlier_no(st):
    """{"land", "why"} when a look at the drawing said that this part's KiCad footprint does not fit it, else None: a run that can
    ask no more (no key, looks not wanted, no PDF) must not release it, whatever became of the saved answer (stress test
    2026-12-23: new instructions for the look, and the part went out as "not compared")."""
    st = st or {}
    lc = st.get("land_check") or {}
    if lc.get("result") == HELD and lc.get("land") and lc.get("status") in ("differs", "unproven", "leads"):
        return {"land": lc["land"], "why": lc["why"]}
    return st.get("land_before")


def witness(cc, contacts=False):
    """What a source that is no read of the drawing said of the pads built from a read (cc: its cross-check record) ->
    {"numbers", "pegs": KiCad's land, "row": {"row", "page"}}, each only when it was settled whole:

    numbers  KiCad's land named after this part's series has the same number at every pad, or (contacts:
             librarian.two_contacts) joins a switch's nameless pins into the same two contacts
    pegs     that land has the same locating holes at the same places (librarian.pegs_alike)
             (both only of a land that has the housing where the read has it, too: librarian.housing_same)
    row      the maker's land table, in the row that the ordering line with this whole part number names (land_text.table_row)

    Never proof by itself: `judge_read` takes it only for the one thing the look at the drawing left open."""
    out = {}
    for c in (cc or {}).get("checks") or ():
        if c.get("status") != "agreed":
            continue
        if c.get("source") == "kicad land" and c.get("housed") and "(named after the MPN's series)" in str(c.get("against")):
            if contacts or not c.get("joins"):
                out["numbers"] = c["against"]
            if c.get("pegs"):
                out["pegs"] = c["against"]
        if c.get("source") == "pdf land text" and c.get("land_row"):
            out["row"] = c["land_row"]
    return out


def _titled(title, row):
    """Does the look's title of a land carry the label of this row of the land table, letter for letter ("size E(\u00f88x6.2L)": row
    'E (\u00f88x6.2L)')? A bare letter says too little: another table of the page has a row E as well."""
    title, row = (re.sub(r"\s+", "", str(x)).casefold() for x in (title, row))
    return bool(re.search(r"\d", row)) and re.search(rf"(?<!\d){re.escape(row)}(?!\d)", title) is not None


def judge_read(verdict, listed=False, seen=None):
    """drawing_check.verdict's answer for pads built from a read -> (HELD | FITS, what to say). listed: the read gave its pads one
    by one with their numbers (crosscheck.pads_read), so nothing else says which number belongs where: the drawing has to, or
    seen (`witness`, of these very pads)."""
    v, seen = verdict or {}, seen or {}
    s, why = v.get("status"), "; ".join(str(w) for w in v.get("why") or ())[:300]
    page = f" (datasheet page {v['page']})" if v.get("page") else ""
    if s == "leads" and v.get("land") == "unproven":  # a number too hard to read for one look is so for every look
        return HELD, (f"footprint: the pads built from the read could not all be compared with the maker's printed land{page}: "
                      + (why or "not every number of it could be read"))
    if s in ("maker", "leads", "unproven") and v.get("numbers") == "differs":      # (whatever seen says: the maker's own drawing objects)
        return HELD, f"footprint: the pads built from the read carry other numbers than the maker's drawing{page} prints at them"
    if s in ("maker", "leads") and listed and v.get("numbers") != "match" and (v.get("pads") != 2 or v.get("ends")) \
            and not (s == "maker" and seen.get("numbers")):
        return HELD, (f"footprint: the read listed its pads one by one, and the drawing{page} prints too few pad numbers to check "
                      "which number belongs to which pad")
    if s == "maker" and v.get("turned"):
        return HELD, f"footprint: the pads built from the read have the long and the short sides of the maker's land{page} swapped"
    if s in ("maker", "leads") and v.get("land") != "differs" and not v.get("own"):   # the read may have taken the same one
        return HELD, (f"footprint: the pads built from the read fit a drawing{page} that is not surely this part's: the pages "
                      "draw more than one package, or do not say whose the drawing is or how many pads it has")
    if s in ("maker", "leads") and v.get("land") != "differs" and v.get("pegs") \
            and not (s == "maker" and v.get("pegs_drawn") and seen.get("pegs")):
        return HELD, (f"footprint: the pads built from the read fit the maker's drawing{page}, but where its "
                      f"{v['pegs']} locating hole{'s' if v['pegs'] > 1 else ''} go was not compared")
    if s == "maker":
        return FITS, f"the pads built from the read are the maker's printed land, by a separate look at the drawing{page}"
    if s == "leads" and v.get("land") is None:
        return FITS, f"every lead of the maker's drawing lies on the pads built from the read, by a separate look at it{page}"
    if s == "waiting":
        return HELD, f"footprint: the pads built from the read are not yet compared with the maker's drawing: {why}"
    if s == "differs" or v.get("land") == "differs":
        return HELD, f"footprint: the pads built from the read do not fit the maker's drawing{page}: {why or 'its pads differ'}"
    row = seen.get("row")
    if s == "unproven" and row and v.get("pads") == 2 and row.get("page") in (v.get("unread") or ()):
        return FITS, (f"the pads built from the read are row {row['row']} of the maker's land table (datasheet page {row['page']}), which "
                      "the ordering line with this part number names; a separate look saw that land drawn with letters only")
    if s == "unproven" and row and v.get("pads") == 2 and [row.get("page"), True] in [[p, _titled(t, row["row"])] for p, t in v.get("rows") or ()]:
        return FITS, (f"the pads built from the read are row {row['row']} of the maker's land table (datasheet page {row['page']}), which "
                      "the ordering line with this part number names; a separate look copied the same sizes from that row")
    return HELD, f"footprint: the pads built from the read could not be shown to be the maker's: {why or 'no drawing'}"


def judge(verdict, land, source="kicad:"):
    """drawing_check.verdict's answer for a footprint taken by its name -> (HELD | NOTED | FITS, what to say)."""
    its = f"the standard {land}" if str(source).startswith("standard:") else f"KiCad's {land}"
    v = verdict or {}
    s, why = v.get("status"), "; ".join(str(w) for w in v.get("why") or ())[:300]
    page = f" (datasheet page {v['page']})" if v.get("page") else ""
    if s == "maker":
        return FITS, f"{land}: its pads are the maker's printed land{page}"
    if s == "leads":
        off = v.get("off")                            # (Oliver's decision 2026-12-22: KiCad's pads stay where the part fits them)
        whose = "the standard" if str(source).startswith("standard:") else "KiCad's"
        kept = f"; {whose} pads were kept though they are up to {off:.2f} mm from the maker's printed land" \
            if off and v.get("land") == "differs" else ""
        return FITS, f"{land}: every lead of the maker's drawing lies on its pad{page}{kept}"
    if s == "waiting":
        return HELD, f"footprint: {its} is not yet compared with the maker's drawing: {why}"
    off = v.get("off")
    near = isinstance(off, (int, float)) and off <= FAR
    if s == "unproven" and v.get("land") == "differs" and near:
        return NOTED, (f"pads: {its} is up to {off:.2f} mm from the maker's printed land{page}, and its leads were "
                       f"not compared with the maker's drawing: {why}")
    if s == "differs" or s == "unproven" and v.get("land") == "differs":
        return HELD, f"footprint: {its} does not fit the maker's drawing{page}: {why or 'its pads differ'}"
    if s in ("unproven", "none"):
        return NOTED, f"pads: {its} was not compared with the maker's drawing: {why or 'no drawing'}"
    return HELD, f"footprint: {its} could not be compared with the maker's drawing: unknown answer {s!r}"
