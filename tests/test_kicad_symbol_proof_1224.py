"""KiCad's symbol proved by the maker's own page (2026-12-24): a table's column for this part's package beside others that
give the same numbers, a pad labelled in the middle of the drawing, drawings captioned for other packages or devices.
Each with planted wrong ones that stay held. Plain functions, no pytest."""
from ecadlib import drawing_caption as DC, pin_drawing as PD, pin_sources as PS, pin_text as PT

# ---------------------------------------------------------------- a column per package, its numbers alike (LM1117)
LAND = ("Package_TO_SOT_SMD:SOT-223-3_TabPin2", "TO-261-4, TO-261AA")
REG = [("1", "GND"), ("2", "VO"), ("3", "VI")]


def table(tab="2, 4", head="NAME TO-252 WSON SOT-223 TO-263 TO-220", first="1"):
    return {3: f"Table 6-1. Pin Functions\nPIN\nI/O DESCRIPTION\n{head}\nADJ/GND 1 1 {first} 1 1 - Ground pin\n"
               f"VIN 3 2, 3, 4 3 3 3 I Input voltage pin for the regulator\n"
               f"VOUT 2 , TAB 5, 6, 7, TAB {tab} 2, TAB 2, TAB O Output voltage pin for the regulator\n"}


def test_the_column_headed_for_this_package_is_the_one_that_agrees():
    v = PT.check(table(), REG, package=LAND)
    assert v["status"] == "agreed" and v["column"] == 2 and "SOT-223 column" in v["where"], v


def test_a_package_column_does_not_agree_when_its_tab_is_not_the_lands():
    named = lambda v: v["status"] == "agreed" and "the header names one package" in v["where"]
    assert named(PT.check(table(), REG, package=LAND))
    assert not named(PT.check(table(), REG, package=("Package_TO_SOT_SMD:SOT-223-3_TabPin3",)))   # the tab on another pin
    assert not named(PT.check(table(), REG, package=("Package_TO_SOT_SMD:SOT-223-4",)))           # ... or not said
    assert not named(PT.check(table(tab="2, 5"), REG, package=LAND))
    assert not named(PT.check(table(head="NAME TO-252 WSON SOT-89 TO-263 TO-220"), REG, package=LAND))
    v = PT.check(table(first="4"), REG, package=LAND)                            # another number in its own column: the other
    assert not named(v) and PS._another_package(v, REG, LAND, table()[3])        # columns agree, and are another package's
    for wrong in ([("1", "VO"), ("2", "GND"), ("3", "VI")], [("1", "GND"), ("2", "VI"), ("3", "VO")]):
        assert PT.check(table(), wrong, package=LAND)["status"] != "agreed"


# ---------------------------------------------------------------- drawings, as words at their places
def word(text, x, y, h=6.0):
    half = 2.0 * len(text)
    return (text, x, y, x - half, x + half, h, tuple((x - half + 4 * i, y - h / 2, x - half + 4 * i + 4, y + h / 2) for i in range(len(text))))


def dual(names, x=100.0, y=300.0, pitch=20.0, caption="", numbered=True):
    """An 8-pin outline seen from the top, its caption under it."""
    out = []
    for i, nm in enumerate(names):
        left, row = i < 4, i if i < 4 else 7 - i
        px, py = (x if left else x + 60), y - pitch * row
        out += [word(str(i + 1), px, py)] if numbered else []
        out.append(word(nm, px + (-20 if left else 20), py))
    if caption:
        out.append(word(caption, x + 30, y - 3 * pitch - 18))
    return out


SO = "RO RE DE DI GND A B VCC".split()
UMAX = "B VCC RO RE DE DI GND A".split()
OURS = ("Package_SO:SOIC-8_3.9x4.9mm_P1.27mm", "8-SOIC")


def placed(words, names=SO, title="DIP/SO", packages=OURS):
    mapping = {str(i + 1): nm for i, nm in enumerate(names)}
    return PD.placed_names(b"", [1], mapping, words_of=lambda d, p: words, dual=True, pins=list(mapping.items()),
                           packages=packages, title=title)


def test_an_outline_captioned_with_another_package_does_not_object():
    page = dual(SO, caption="DIP/SO") + dual(UMAX, y=200.0, caption="\u00b5MAX")
    assert placed(page) is None
    assert placed(page, title="") and placed(page, title="\u00b5MAX")           # the reader has to say so too
    assert placed(page, names=UMAX)                                             # the other package's own order
    assert placed(page, names=UMAX, title="SOIC-8")
    assert placed(dual(SO, caption="DIP/SO") + dual(UMAX, y=200.0))             # an outline nobody names objects
    assert placed(dual(SO, caption="DIP/SO") + dual(UMAX, y=200.0, caption="SO"))
    assert placed(dual(SO) + dual(UMAX, y=200.0, caption="\u00b5MAX"))          # ours has no caption
    swapped = list(SO)
    swapped[5], swapped[6] = swapped[6], swapped[5]
    assert placed(page, names=swapped)


def test_a_line_nearer_to_the_next_outline_is_not_this_ones_caption():
    """Captions above, the first one a picture and a stray package's name under the last outline: by the count of sides they
    stand below, and the SO's caption would go to the uMAX's outline."""
    page = dual(UMAX) + [word("DIP/SO", 130.0, 218.0)] + dual(SO, y=200.0, caption="TSSOP")
    assert placed(page, names=UMAX) and placed(page, names=UMAX, title="SOIC-8")


def test_names_by_no_number_do_not_void_a_drawing_captioned_with_this_package():
    names = "VCC IN SD COM LO VS HO VB".split()
    block = [word(nm, 500.0, 700.0 - 30 * i) for i, nm in enumerate(names)]     # a block diagram's labels
    page = dual(names, caption="SOIC") + block
    assert placed(page, names, title="8 Lead SOIC") is None
    assert "no pin number" in placed(dual(names) + block, names, title="8 Lead SOIC")
    assert "no pin number" in placed(page, names, title="")
    far = dual(names, x=300.0, caption="SOIC", numbered=False)                  # this package's outline, not numbered
    assert placed(dual(names, caption="PDIP") + far + block, names, title="SOIC")
    assert placed(page + dual(names[::-1], x=300.0, y=600.0, caption="SOIC", numbered=False), names, title="SOIC")


def quad(names, middle, x=100.0, y=300.0, p=20.0):
    n, out = len(names) // 4, []
    side = p * (n + 1)
    for i, nm in enumerate(names):
        s, k = divmod(i, n)
        px, py = ((x, y - p * (k + 1)), (x + p * (k + 1), y - side), (x + side, y - side + p * (k + 1)), (x + side - p * (k + 1), y))[s]
        out += [word(str(i + 1), px, py), word(nm, px + (-25, 0, 25, 0)[s], py + (0, -14, 0, 14)[s])]
    return out + [word(t, x + side / 2, y - side / 2 - 8 * j) for j, t in enumerate(middle)]


QFN = [f"N{i}" for i in range(24)]
QFN[21] = "GND"


def labelled(middle, name="GND"):
    return PD.pad_labelled(b"", [1], name, 24, "XY8081RNA", words_of=lambda d, p: quad(QFN, middle))


def test_the_pads_name_in_the_middle_of_the_drawing_is_its_net():
    assert labelled(["PADDLE", "GROUND", "(ON", "BOTTOM", "OF", "CHIP)"]) and labelled(["XY8081RNA", "Top", "View", "GND", "(Optional)"])
    for wrong in (["PADDLE"], ["NOT", "GROUND"], ["GND", "VDD"], ["GND", "GND"], ["AGND"], ["SEE", "GND"], ["VDD"], ["GND", "N5"], []):
        assert not labelled(wrong), wrong
    assert not labelled(["PADDLE", "GROUND"], "AGND") and not labelled(["GND"], "VSS")
    near = quad(QFN, []) + [word("GND", 115.0, 220.0)]                          # a lead's label printed inside
    assert not PD.pad_labelled(b"", [1], "GND", 24, "XY8081RNA", words_of=lambda d, p: near)


# ---------------------------------------------------------------- whose pages (MAX485)
FIG = "Figure {}. {} Pin Configuration and Typical Operating Circuit"
LIST = "ORDERING XY481ESA XY485ESA XY488ESA. The XY481, XY485, XY488 and XY490 are transceivers."


def test_a_page_captioned_for_other_devices_is_not_this_parts():
    one, two = FIG.format(1, "XY481/XY483/XY485"), FIG.format(2, "XY488/XY490")
    pages = lambda *t, part="XY485ESA+", extra="": DC.headed_pages(list(range(1, len(t) + 1)), part, OURS, [*t, LIST + extra])
    assert pages(one, two, "") == [1, 3]
    assert pages("", two) == [1, 2] and pages(one, one) == [1, 2]                # nothing says which page is this part's
    assert pages(one + "\n" + two, two) == [1, 2]                                # its page draws the others' too
    assert pages(one, "see " + two) == [1, 2] and pages(one, two + "\n" + one) == [1, 2]
    assert pages(one, two, part="XY488ESA+") == [2]                              # the sister keeps its own page
    assert pages(one, two, part="XY4851ESA+") == [1, 2]
    assert pages(one, two, extra="\nXY485ESA: reversed pinout") == [1, 2]        # a variant with its own pins
    assert pages(one, two, extra="\nThe pins of the XY485 differ.") == [1, 2]


def judged(pages, names, read=None, words="", part="XY485ESA+"):
    """judge() of a symbol with the names (a '/' before one: active low), on made-up pages {page: (text, words)}."""
    read = read or names
    rd = {"instructions": [], "found": True, "title": "DIP/SO", "view": "top", "printed": True, "notes": "", "connections": {},
          "terminals": [{"number": str(i + 1), "label": x, "side": "left" if i < 4 else "right", "position": i + 1 if i < 4 else 8 - i}
                        for i, x in enumerate(read)]}
    texts = {p: t for p, (t, _) in pages.items()} | {len(pages) + 1: LIST + words}
    pins = [(str(i + 1), "~{" + x[1:] + "}" if x[0] == "/" else x) for i, x in enumerate(names)]
    was = PD.page_words, DC.page_texts, PT.page_texts
    from ecadlib import pdf_overline as PO
    bars, PO.page_bars = PO.page_bars, lambda d, p: {}
    PD.page_words, DC.page_texts, PT.page_texts = (lambda d, p: pages[p][1]), (lambda d: list(texts.values())), (lambda d: texts)
    try:
        return PD.judge(rd, pins, "other", OURS, b"%PDF", list(pages), texts=texts, part=part)
    finally:
        PD.page_words, DC.page_texts, PT.page_texts = was
        PO.page_bars = bars


def test_the_page_captioned_for_the_part_confirms_beside_a_sisters():
    so, sister = "RO EN DE DI GND A B VCC".split(), "VCC RO DI GND Y Z B A".split()
    text = lambda n, dev, names: FIG.format(n, dev) + "\n" + " ".join(names)
    pages = {1: (text(1, "XY481/XY485", so), dual(so, caption="DIP/SO") + dual(so[-2:] + so[:-2], y=200.0, caption="\u00b5MAX")),
             2: (text(2, "XY488/XY490", sister), dual(sister, caption="DIP/SO"))}
    v = judged(pages, so)
    assert v["status"] == "agreed", v
    plain = dict(pages)
    plain[2] = (" ".join(sister), pages[2][1])                                   # the sister's page not captioned
    assert judged(plain, so)["status"] != "agreed"
    for wrong in (sister, so[-2:] + so[:-2], so[4:] + so[:4], ["EN", "RO"] + so[2:]):    # sister, uMAX, turned, two swapped
        assert judged(pages, wrong)["status"] != "agreed"
        assert judged(pages, so, read=wrong)["status"] != "agreed" and judged(pages, wrong, read=so)["status"] != "agreed"
    assert judged(pages, so, part="XY488ESA+")["status"] != "agreed"
    low = judged(pages, so, words="\nEN is an active low input.")
    assert low["status"] != "agreed" and "active low" in low["why"], low
