"""The pins of a MOSFET in a three-lead package from onsemi's own list of pin styles, where the front page draws the
outline with G, S and D on its leads but prints neither pin numbers nor a style (FDV301N, BSS138: every such onsemi sheet
ends with the package's drawing and its 'STYLE n: PIN 1. ... 2. ... 3. ...' list).

fet_order(page_texts, words) -> 'GSD' (pins 1, 2, 3) or None. Nothing is taken from the view the front page's
drawing is seen in, and nothing from how such parts usually are:
  - the front page names one case only, one of LONE_LEAD_3 (JEDEC's three-lead outlines: the lead alone on its side is
    pin 3), and no style; the PDF has that case's style list, every number of it from 1 to the last read;
  - each drawing on the front page of three leads lettered G, S and D has the same letter on the lone lead;
  - exactly one style of the list names a gate, a source and a drain with that one on pin 3. Seen from above that style's
    pins 1 and 2 stand left and right under the lone lead: the drawings must show them so too (an order that is in no
    style, or a drawing from below, does not fit).
A bipolar transistor is not read so: BASE EMITTER COLLECTOR and EMITTER BASE COLLECTOR are both on the list with the
collector on 3, and only the view would tell them apart."""
import re

LONE_LEAD_3 = {"318", "318D", "419", "463", "463C", "631AA"}       # SOT-23, SC-59, SC-70, SC-75, SC-89, SOT-723
_CASE = re.compile(r"\bCASE\s+(\d{2,4}[A-Z]{0,2})\b(?!\s*,?\s*\w*\s*STYLES)", re.I)
_STYLE = re.compile(r"\bSTYLE\s+(\d{1,2})(?:\s+THRU\s+(\d{1,2}))?\s*:\s*(CANCELL?ED|(?:PIN\s+1\s*\.\s*(.+?)\s+2\s*\.\s*(.+?)\s+3\s*\.\s*(.+?)"
                    r"(?=\s+STYLE\s+\d|\s+(?:4\s*\.|onsemi\b|ON\s+Semiconductor|DOCUMENT\b|DATE\b|DIM\b|NOTES?\b)|\s*$)))", re.I)
_REEL = re.compile(r"(?:L?T\d{1,2})?G?")                             # onsemi's: LT1G, T1G, T3, G
_ROLE = {"GATE": "G", "SOURCE": "S", "DRAIN": "D"}


def _flat(text):
    return " ".join(re.sub("[\u2212\u2013\u2014\u2010\u2011\u2012]", "-", str(text or "")).split())


def styles(page_texts, case):
    """{style number: (pin 1, pin 2, pin 3)} of a case's list, () for a cancelled one; None when a number of it was not
    read, or two pages' lists differ."""
    out = {}
    for t in map(_flat, page_texts.values()):
        if not re.search(rf"\bCASE\s+{re.escape(case)}\b(?!-?\d)", t, re.I):
            continue
        said = {int(n) for m in re.finditer(r"\bSTYLE\s+(\d{1,2})(?:\s+THRU\s+(\d{1,2}))?\s*:", t, re.I)
                for n in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1)}
        for m in _STYLE.finditer(t):
            pins = () if m.group(4) is None else tuple(" ".join(x.split()).strip(" .,;").upper() for x in m.group(4, 5, 6))
            for n in range(int(m.group(1)), int(m.group(2) or m.group(1)) + 1):
                if out.setdefault(n, pins) != pins:
                    return None
        if said - set(out):
            return None
    return out if out and sorted(out) == list(range(1, max(out) + 1)) else None


def _drawings(words):
    """{(letter on the lone lead, left one, right one)} of every three-lead outline whose leads are lettered G, S and D
    among a page's words, the lone lead above."""
    at = {r: [w for w in words if w[0] == r] for r in "GSD"}
    out = set()
    for top in "GSD":
        a, b = [r for r in "GSD" if r != top]
        for t in at[top]:
            for p in at[a]:
                for q in at[b]:
                    left, right = sorted((p, q), key=lambda w: w[1])
                    wide = right[1] - left[1]
                    if 15 <= wide <= 150 and abs(p[2] - q[2]) <= 0.05 * wide and 0.3 * wide <= t[2] - (p[2] + q[2]) / 2 <= 2 * wide \
                            and abs(t[1] - (p[1] + q[1]) / 2) <= 0.15 * wide:
                        out.add((top, left[0], right[0]))
    return out


def fet_order(page_texts, words):
    """See the module doc. page_texts: {page: text}; words: pin_drawing.page_words of the first page."""
    front = _flat(page_texts.get(1))
    cases = {c.upper() for c in _CASE.findall(front)}
    if len(cases) != 1 or not cases <= LONE_LEAD_3 or re.search(r"\bSTYLE\s+\d", front, re.I):
        return None
    letters, listed = _drawings(words), styles(page_texts, cases.pop())
    if len(letters) != 1 or not listed:
        return None
    lone, left, right = next(iter(letters))
    orders = {"".join(_ROLE[x] for x in p) for p in listed.values() if set(p) == set(_ROLE)}
    fit = [o for o in orders if o[2] == lone]
    return fit[0] if len(fit) == 1 and fit[0] == left + right + lone else None


def check(pdf_bytes, pins, part, package=()):
    """The symbol's three pins against the list -> 'agreed', or None (it settles nothing else)."""
    from . import pin_drawing as PD, pin_text as PT
    own = {str(n).strip(): " ".join(str(nm or "").split()).upper() for n, nm in pins or ()}
    if len(pins or ()) != 3 or set(own) != {"1", "2", "3"}:
        return None
    want = "".join(_ROLE.get(own[n], own[n]) for n in "123")
    if sorted(want) != ["D", "G", "S"]:
        return None
    texts = PT.page_texts(pdf_bytes)
    number = re.sub(r"[^A-Z0-9]", "", str(part or "").upper())
    said = lambda t: {x for x in re.findall(r"(?<![A-Z0-9])[A-Z0-9]*[A-Z][A-Z0-9]*(?![A-Z0-9])", _flat(t).upper()) if len(x) >= 5 and number.startswith(x)}
    # every device the PDF names that this number begins with is this one: what follows it is a reel's code (LT1G), never a
    # letter of a sister's (ABC301N for an ABC301NR)
    own = all(_REEL.fullmatch(number[len(t):]) for t in set().union(*map(said, texts.values())))
    if fet_order(texts, PD.page_words(pdf_bytes, 1)) != want or not said(texts.get(1)) or not own or PT._named_doubt(texts, 1, package, 3):
        return None                                    # (the page is this part's, and names its package alone)
    return {"status": "agreed", "page": 1, "pins": 3, "where": "maker's list of pin styles for this case and the drawing", "above": str(part)}
