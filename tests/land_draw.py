"""Draw a land drawing for the land_text tests (not a test file): one page as land_text.placed_runs and
land_drawing.page_paths give it (Sheet.runs, Sheet.paths), or the same page as a real one-page PDF (Sheet.pdf()), so a
test checks a read against what a datasheet's drawing would give: pads, dimension lines with arrowheads and extension
lines, and the numbers printed on them."""
from ecadlib import land_text as LT

_W = {".": 0.278, ",": 0.278, " ": 0.278, "[": 0.278, "]": 0.278, "(": 0.333, ")": 0.333, ":": 0.278}


def _width(t, s):
    """About what Helvetica takes for t at s points."""
    return s * sum(_W.get(ch, 0.556) for ch in t)


class Sheet:
    def __init__(self, size=7.0):
        self.size, self.runs, self.paths, self._ops, self.boxes = size, [], [], [], []

    # ------------------------------------------------------------ text
    def text(self, cx, cy, t, size=None, turned=False):
        """A run of text with its middle at (cx, cy); turned: reading upwards."""
        s = size or self.size
        half = 0.25 * s * len(t)                       # (numbers() takes a run without glyph places as 0.5 s a letter)
        self.runs.append((cx, cy - half, t, s, True) if turned else (cx - half, cy, t, s, False))
        esc = t.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
        w = _width(t, s)
        if turned:
            self._ops.append(f"BT /F1 {s:g} Tf 0 1 -1 0 {cx + 0.35 * s:.2f} {cy - w / 2:.2f} Tm ({esc}) Tj ET")
        else:
            self._ops.append(f"BT /F1 {s:g} Tf {cx - w / 2:.2f} {cy - 0.35 * s:.2f} Td ({esc}) Tj ET")
        return self

    def title(self, cx, cy, t="Recommended Land Pattern", size=8.0):
        return self.text(cx, cy, t, size)

    # ------------------------------------------------------------ lines
    def line(self, x0, y0, x1, y1):
        self.paths.append(([(x0, y0), (x1, y1)], False, False, True))
        self._ops.append(f"{x0:.2f} {y0:.2f} m {x1:.2f} {y1:.2f} l S")
        return self

    def rect(self, x0, y0, x1, y1, strokes=False):
        """A rectangle: one closed outline, or (strokes) four separate lines, as Wurth draws a hatched pad."""
        if strokes:
            for a in ((x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)):
                self.line(*a)
            return self
        self.paths.append(([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], True, False, True))
        self._ops.append(f"{x0:.2f} {y0:.2f} {x1 - x0:.2f} {y1 - y0:.2f} re S")
        return self

    def rounded(self, x0, y0, x1, y1, r=2.0, close=True):
        """A pad with rounded corners, as one outline of four lines and four curves (Nexperia's solder lands);
        close=False: the same as eight loose strokes (a CAD export that writes every line and arc by itself)."""
        k = 0.55 * r
        parts = [((x0 + r, y0), [(x1 - r, y0)]), ((x1 - r, y0), [(x1 - r + k, y0), (x1, y0 + r - k), (x1, y0 + r)]),
                 ((x1, y0 + r), [(x1, y1 - r)]), ((x1, y1 - r), [(x1, y1 - r + k), (x1 - r + k, y1), (x1 - r, y1)]),
                 ((x1 - r, y1), [(x0 + r, y1)]), ((x0 + r, y1), [(x0 + r - k, y1), (x0, y1 - r + k), (x0, y1 - r)]),
                 ((x0, y1 - r), [(x0, y0 + r)]), ((x0, y0 + r), [(x0, y0 + r - k), (x0 + r - k, y0), (x0 + r, y0)])]
        op = lambda pts: " ".join(f"{px:.2f} {py:.2f}" for px, py in pts) + (" l" if len(pts) == 1 else " c")
        if close:
            pts = [parts[0][0]]
            for _, to in parts:
                pts += to if len(to) == 1 else [q for c in to for q in (None, c)]
            self.paths.append((pts, True, False, True))
            self._ops.append(f"{x0 + r:.2f} {y0:.2f} m " + " ".join(op(to) for _, to in parts) + " h S")
            return self
        for start, to in parts:
            self.paths.append(([start] + (to if len(to) == 1 else [q for c in to for q in (None, c)]), False, False, True))
            self._ops.append(f"{start[0]:.2f} {start[1]:.2f} m {op(to)} S")
        return self

    def picture(self, x0, y0, x1, y1):
        """An image that takes the box (a land drawing that is a picture, a photo of the part)."""
        self.boxes.append((x0, y0, x1, y1))
        self._ops.append(f"q {x1 - x0:.2f} 0 0 {y1 - y0:.2f} {x0:.2f} {y0:.2f} cm /Im1 Do Q")
        return self

    def head(self, x, y, axis, sign, n=4.5):
        """A filled arrowhead with its tip at (x, y), pointing to larger (sign 1) or smaller x (axis 0) / y (axis 1)."""
        if axis == 0:
            pts = [(x, y), (x - sign * n, y + 0.3 * n), (x - sign * n, y - 0.3 * n)]
        else:
            pts = [(x, y), (x + 0.3 * n, y - sign * n), (x - 0.3 * n, y - sign * n)]
        self.paths.append((pts, True, True, False))
        self._ops.append(" ".join(f"{px:.2f} {py:.2f} {'m' if k == 0 else 'l'}" for k, (px, py) in enumerate(pts)) + " h f")
        return self

    def dim(self, axis, level, w0, w1, label=None, frm=None, outside=False, at=None, turned=None, gap=1.5, tail=9.0,
            heads=True, twin=None):
        """A dimension along x (axis 0) or y (axis 1) on the line at `level`, measured from w0 to w1: two arrowheads
        (pointing apart from inside; outside=True: pointing in from beyond the ends, each on a tail), the line between
        them, and an extension line at each end from `frm` (where the measured edges end, across the dimension: a gap
        of `gap` is left there) to 2 pt past the line. label: the number printed at the middle, just over the line
        (left of an upright one, turned with it unless turned=False); at=(x, y): its middle put there instead.
        twin: a second number printed on the line's other side (the same size in inches). heads=False: no arrowheads."""
        pt = (lambda w, l: (w, l)) if axis == 0 else (lambda w, l: (l, w))
        if heads:
            self.head(*pt(w0, level), axis, 1 if outside else -1)
            self.head(*pt(w1, level), axis, -1 if outside else 1)
        if outside:
            self.line(*pt(w0 - tail, level), *pt(w0, level))
            self.line(*pt(w1, level), *pt(w1 + tail, level))
        else:
            self.line(*pt(w0, level), *pt(w1, level))
        if frm is not None:
            far = level + (2.0 if level > frm else -2.0)
            near = frm + (gap if level > frm else -gap)
            for w in (w0, w1):
                self.line(*pt(w, near), *pt(w, far))
        up = self.size * 0.5
        mid = (w0 + w1) / 2
        turned = (axis == 1) if turned is None else turned
        for t, side in ((label, 1), (twin, -1)):
            if t is None:
                continue
            if at is not None and side == 1:
                self.text(at[0], at[1], t, turned=turned)
            elif axis == 0:
                self.text(mid, level + side * up, t, turned=turned)
            else:
                self.text(level - side * up, mid, t, turned=turned)
        return self

    # ------------------------------------------------------------ what the checks read
    def pages(self):
        return {1: list(self.runs)}

    def shapes(self):
        return {1: list(self.paths)}

    def pictures(self):
        return {1: list(self.boxes)}

    def check(self, spec, part="XYZ5252-100M", values=()):
        return LT.check(self.pages(), spec, part, self.shapes(), values, self.pictures())

    def pdf(self, hidden=None):
        """The page as a real PDF (Helvetica, lines 0.5 pt). hidden: another Sheet whose drawing is in the file too,
        clipped away to a corner of the page as an editor leaves an older drawing behind."""
        ops = "0.5 w\n" + "\n".join(self._ops) + "\n"
        if hidden is not None:
            ops += "q 0 0 5 5 re W n\n" + "\n".join(hidden._ops) + "\nQ\n"
        objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [5 0 R] /Count 1 >>",
                "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
                f"<< /Length {len(ops)} >>\nstream\n{ops}endstream",
                "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 3 0 R >> "
                "/XObject << /Im1 6 0 R >> >> /Contents 4 0 R >>",
                "<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 "
                "/Length 1 >>\nstream\nA\nendstream"]
        out, offs = b"%PDF-1.4\n", []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += f"{i} 0 obj\n{o}\nendobj\n".encode()
        x = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
        return out + f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()


def spec(l, w, c, body):
    """A read's two-pad land: pads l long (along the line through both), w wide, their centres c apart."""
    return {"pin_count": 2, "body_length": body[0], "body_width": body[1],
            "land": {"pad_length": l, "pad_width": w, "pad_center": c / 2}}


def fmt(v):
    return f"{v:.3f}".rstrip("0").rstrip(".") if abs(v - round(v, 1)) > 1e-9 else f"{v:.1f}"


UNIT = "Unit: mm"


def land_sheet(l, w, g, k=10.0, upright=False, show=("pad length", "gap", "pad width"), at=(300.0, 500.0),
               title=True, both=False, drawn=None, sheet=None, labels=None, unit=UNIT):
    """A land drawn the usual way: two pads l x w mm with a gap of g, k points a mm, side by side (upright: one over
    the other), with a dimension for each role in `show` ("pad length", "gap", "span", "centre distance", "pad
    width"), labelled with its true size (labels: {role: text} to print something else). both: the pad length on both
    pads. drawn: (l, w, g) the pads are DRAWN with when the drawing is not to scale. at: the first pad's corner.
    unit: the page's units legend, printed once in a corner (None: the page states no unit).
    -> (sheet, pads edges (a1, b1, a2, b2), (c, d))."""
    s = sheet or Sheet()
    if unit and not any(r[2] == unit for r in s.runs):
        s.text(70.0, 770.0, unit, 6.0)
    dl, dw, dg = drawn or (l, w, g)
    ax = 1 if upright else 0
    a1 = at[ax]
    b1 = a1 + dl * k
    a2 = b1 + dg * k
    b2 = a2 + dl * k
    c = at[1 - ax]
    d = c + dw * k
    box = (lambda p, q, r, t: (p, r, q, t)) if ax == 0 else (lambda p, q, r, t: (r, p, t, q))
    s.rect(*box(a1, b1, c, d)).rect(*box(a2, b2, c, d))
    if title:
        s.title((a1 + b2) / 2 if ax == 0 else (c + d) / 2 - 40, (d + 60) if ax == 0 else (b2 + 40))
    text = dict({"pad length": fmt(l), "gap": fmt(g), "span": fmt(g + 2 * l), "centre distance": fmt(g + l),
                 "pad width": fmt(w)}, **(labels or {}))
    low, high = c - 14.0, d + 14.0
    if "pad length" in show:
        s.dim(ax, low, a1, b1, text["pad length"], frm=c)
        if both:
            s.dim(ax, low, a2, b2, text["pad length"], frm=c)
    if "gap" in show:
        s.dim(ax, low, b1, a2, text["gap"], frm=c)
    if "span" in show:
        s.dim(ax, high, a1, b2, text["span"], frm=d)
    if "centre distance" in show:
        s.dim(ax, high + 12.0, (a1 + b1) / 2, (a2 + b2) / 2, text["centre distance"], frm=d)
    if "pad width" in show:
        s.dim(1 - ax, b2 + 14.0, c, d, text["pad width"], frm=b2)
    return s, (a1, b1, a2, b2), (c, d)


# ---------------------------------------------------------------- real sheets, as their PDFs draw them (y up)
def wurth_lhmi(lines=True):
    """Wurth WE-LHMI 74437346100, page 1: the land drawn 2:1, hatched pads of four strokes each, the span 8,4 over
    both, the gap 2,5 and one pad's length 2,95 on one line under it, the pad width 3,5 turned beside the pads."""
    s = Sheet()
    s.title(392, 548, "Recommended Land Pattern: [mm]").text(343, 348, "Schematic:", 8.0)
    if not lines:
        for x, y, t, turned in ((418.2, 535.1, "8,4", False), (418.2, 522.6, "2,5", False),
                                (448.7, 522.9, "2,95", False), (480.9, 451.1, "3,5", True)):
            s.text(x, y, t, turned=turned)
        return s
    s.rect(370.64, 431.33, 404.07, 471.00, strokes=True).rect(432.35, 431.33, 465.79, 471.00, strokes=True)
    s.dim(0, 531.87, 370.64, 465.79, "8,4", frm=471.0)
    s.dim(0, 519.41, 404.07, 432.35, "2,5", frm=471.0)
    s.dim(0, 519.41, 432.35, 465.79, "2,95", frm=471.0)
    s.dim(1, 484.12, 431.33, 471.00, "3,5", frm=465.79)
    return s


def ihlp1616(body_view=False):
    """Vishay IHLP-1616BZ-11, page 1: 'Typical Pad Layout', each size in inches over the same in mm. The span 0.222
    [5.639] between the pads' outer edges, the pad's height 0.090 [2.286] beside the left pad, and 0.076 [1.930]
    under the pads with its two arrows pointing in at lines that continue the pads' INNER edges."""
    s = Sheet()
    s.title(516, 323, "Typical Pad Layout").text(414, 385, "DIMENSIONS in inches [millimeters]", 8.0)
    s.rect(490.3, 274.4, 499.8, 295.0).rect(531.7, 274.4, 541.2, 295.0)
    s.dim(0, 307.8, 490.3, 541.2, "0.222", twin="[5.639]", frm=295.0, gap=4.0)
    s.dim(0, 264.0, 499.8, 531.7, "0.076", twin="[1.930]", frm=274.4, outside=True)
    s.dim(1, 483.7, 274.4, 295.0, frm=490.3, outside=True)
    s.text(475, 289, "0.090").text(475, 282, "[2.286]")
    return s


def ihlp4040(captions=True, right_caption=True):
    """Vishay IHLP-4040DZ-01, page 1: two pad layouts side by side, each under its own 'Typical Pad Layout' and over a
    caption that says which inductances it is for. Neither is to scale (nearly the same picture for both: the right
    one's pads are drawn a little taller)."""
    s = Sheet()
    for x0, lo, hi, low, title_x, span, height, gap, cap in (
            (371.3, 182.7, 199.4, 174.0, 393, ("0.475", "[12.065]"), ("0.128", "[3.251]"), ("0.229", "[5.817]"),
             "1.0 µH and above."),
            (484.0, 181.9, 200.2, 173.1, 505, ("0.480", "[12.192]"), ("0.195", "[4.953]"), ("0.230", "[5.842]"),
             "0.56 µH and below.")):
        a1, b1, a2, b2 = x0, x0 + 8.7, x0 + 36.9, x0 + 45.3
        s.title(title_x, 208, "Typical Pad Layout")
        s.rect(a1, lo, b1, hi).rect(a2, lo, b2, hi)
        s.dim(0, 205.1, a1, b2, span[0], twin=span[1], frm=hi, gap=1.0)
        s.dim(0, low, b1, a2, frm=lo, outside=True)
        s.text(b2 + 14, low + 3, gap[0]).text(b2 + 14, low - 3, gap[1])    # on the right arrow's tail
        s.line(b2 + 3, low, b2 + 24, low)
        s.dim(1, a1 - 10.6, lo, hi, frm=a1, outside=True)
        s.text(a1 - 11, 194, height[0]).text(a1 - 11, 188, height[1])
        if captions and (right_caption or x0 < 400):
            s.text(title_x, 165, "The diagram above applies to values").text(title_x, 158, cap)
    return s


def clf7045():
    """TDK CLF7045, page 1: 2.0 | 3.9 | 2.0 on one line under the pads, the two 2.0 printed OUTSIDE on the line's
    ends (their arrows too small a space to hold them), 2.2 turned beside the right pad."""
    s = Sheet(13.0)
    s.text(391, 501, "*Recommended Land Pattern (Unit : mm)", 10.0)
    s.rect(381.7, 461.1, 399.3, 489.1).rect(435.8, 461.1, 454.1, 489.1)
    s.dim(0, 444.6, 381.7, 399.3, frm=461.1).dim(0, 444.6, 399.3, 435.8, "3.9", frm=461.1)
    s.dim(0, 444.6, 435.8, 454.1, frm=461.1)
    s.line(349.1, 444.6, 381.7, 444.6).line(454.1, 444.6, 488.0, 444.6)
    s.text(362.8, 449.6, "2.0").text(473.6, 449.6, "2.0")
    s.dim(1, 463.2, 461.1, 489.1, frm=454.1)
    s.text(476.2, 473.4, "2.2", turned=False)
    return s


def srp4020():
    """Bourns SRP4020, page 1: 'Recommended Layout', each size in mm over the same in inches with a bar between (the
    bar on the dimension's line). The pads are 1.9 x 1.5 mm and DRAWN 14.6 x 35.3 pt: the picture is not to scale."""
    s = Sheet(6.5)
    s.text(258, 276, "Recommended Layout", 9.0)
    s.rect(253.8, 207.0, 268.4, 242.3).rect(311.6, 207.0, 326.2, 242.3)
    s.dim(0, 255.9, 268.4, 311.6, "2.2", twin="(.087)", frm=242.3, outside=True)
    s.dim(0, 195.9, 253.8, 326.2, "6.0", twin="(.236)", frm=207.0)
    s.dim(1, 340.6, 207.0, 242.3, frm=326.2, outside=True)
    s.text(340.6, 228.0, "1.5").text(340.6, 221.0, "(.059)")
    return s


def xfl4020():
    """Coilcraft XFL4020, page 3: the land's title UNDER the drawing, sizes as inches over mm with decimal commas, the
    centre distance between the pads' centre lines, and the pad length's number outside, on its arrow's tail."""
    s = Sheet(7.2)
    s.text(93, 164, "Recommended", 7.0).text(93, 156, "Land Pattern", 7.0)
    s.rect(68.8, 197.9, 83.0, 246.9).rect(103.1, 197.9, 117.2, 246.9)
    s.dim(0, 259.5, 75.9, 110.15, "0.093", twin="2,37", frm=246.9)
    s.dim(1, 129.1, 197.9, 246.9, frm=117.2)
    s.text(129, 226, "0.134").text(129, 218, "3,4")
    s.dim(0, 183.8, 68.8, 83.0, frm=197.9, outside=True)
    s.line(93.2, 183.8, 108.8, 183.8)
    s.text(100.9, 187.6, "0.038").text(100.9, 179.7, "0,98")
    return s
