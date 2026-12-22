"""One record per part: what every part search said about it, and who said it.

The triage asks several distributors about one part number. Each answer is added here, whole, under its source's name;
nothing is averaged and nothing overwrites. The triage row's own fields (src_package, src_height, src_dims,
src_datasheet ...) are read from the record: the first source in the asked order that gives the fact, as before. Where
two sources differ is said in the row field `src_conflicts`.

The record itself lives for the run only, on the row (Row.record), and is written to no file: Nexar's terms allow its
data to be stored for 24 hours, Mouser's not at all, and DigiKey's not as a database of one's own. It is no field of the
row, so no writer of the rows (triage.csv, .md, the app's .json, --json, the MCP server) can write it.

How a difference is settled: it is not, here.
  * Agreement is never evidence. Distributors type the maker's datasheet and copy each other, so two that agree may be
    one mistake twice: no count of sources releases a part or lifts a hold.
  * A difference is evidence that one of them is wrong. It is said in the notes, and the librarian holds a part whose
    built land any one listing's package contradicts (librarian.package_clash), not only the first listing's.
  * The maker's datasheet decides, or a person. Never a vote.

An answer for another maker's part, or for a near number, gives no facts: it is not this part. The API terms of DigiKey
and Mouser also ask that their data is not mixed with others' "without distinction", which the source names keep."""
import re

FACTS = ("mpn", "maker", "package", "device_package", "pins", "height", "dims", "lifecycle", "datasheets")
HEIGHT_TOL = 0.25                          # mm: makers round, and a "max" beside a "typical" differs by about this much


def pin_count(value):
    """8 from '8-SOIC', 14 from '14-VFLGA Module'; None from 'TO-263-6, D2PAK (5 Leads + Tab)' or '0603'."""
    m = re.match(r"\s*([1-9]\d{0,3})-(?=[A-Za-z])", str(value or ""))
    return int(m.group(1)) if m else None


class Row(dict):
    """A triage row, with this run's PartRecord beside its fields; None on a row read back from a file."""
    record = None


class PartRecord:
    def __init__(self):
        self.sources = {}                  # source name -> {fact: value}, in the order they were asked
        self._links = []                   # [(source, url)], each url once, in source order

    def add(self, source, result, exact, package=None):
        """One accepted answer (providers.SourceResult). exact: it is for the very part number asked; a near one gives
        its datasheet links only, as the triage always took them, and no fact about the part. package: the package
        text where the source writes it outside its package field (bom_triage.slash_case)."""
        extra = result.extra if isinstance(result.extra, dict) else {}
        more = extra.get("datasheets")
        links = [u for u in [extra.get("datasheet"), *(more if isinstance(more, (list, tuple)) else [more])]
                 if u and isinstance(u, str)]
        known = {u for _, u in self._links}
        for u in dict.fromkeys(links):
            if u not in known:
                self._links.append((source, u))
        if not exact:
            return
        case = str(package or result.package or "").strip()[:80]
        device = str(extra.get("device_package") or "").strip()
        facts = {"mpn": result.mpn, "maker": result.manufacturer, "package": case, "device_package": device,
                 "pins": _whole(extra.get("pins")) or pin_count(case) or pin_count(device),
                 "height": str(extra.get("height") or "")[:60],
                 "dims": extra.get("dims") if isinstance(extra.get("dims"), dict) else None,
                 "lifecycle": str(extra.get("lifecycle") or "")[:60], "datasheets": list(dict.fromkeys(links))}
        self.sources[source] = {k: facts[k] for k in FACTS if facts[k]}

    def dims(self):
        """(the measurements as the triage cell writes them, source) of the first source that gives any."""
        from .search_land import dims_text
        return next(((dims_text(f["dims"]), s) for s, f in self.sources.items() if "dims" in f), ("", ""))

    def links(self):
        """[(source, url)] of every datasheet link, in source order."""
        return list(self._links)

    def conflicts(self):
        """['package: digikey says ..., mouser says ...'] for each fact two sources give differently."""
        out = []
        for fact, differ in (("package", packages_differ), ("pins", pins_differ), ("height", heights_differ)):
            said = listed(self.sources) if fact == "package" else \
                [(s, f[fact]) for s, f in self.sources.items() if fact in f]
            other = next(((a, b) for i, a in enumerate(said) for b in said[i + 1:] if differ(a[1], b[1])), None)
            if other:
                out.append(f"{fact}: " + ", ".join(f"{s} says {str(v)[:60]!r}" for s, v in other))
        return out


def _whole(v):
    """A pin count as a plugin may give it (8, '8') -> 8, else None."""
    return int(v) if re.fullmatch(r"\s*[1-9]\d{0,3}\s*", str(v)) else None


def listed(sources):
    """[(source, package text)] of the listings whose text names a case by itself (stdparts.case_text: '0603, 3 PC Pad'
    does not; a name with no digit, 'SMB', does). Not EasyEDA's: that is the label of its own drawing, not a listing (librarian.easyeda_case)."""
    from .stdparts import case_text
    thin = re.compile(r"(?i)\s*T?SOT-?23[- ]THIN\s*")      # no lead count: not the three-lead SOT-23 (case_or_device_land)
    return [(s, str(f["package"])) for s, f in sources.items() if s != "easyeda" and f.get("package")
            and not thin.fullmatch(str(f["package"])) and (case_text(f["package"]) or not re.search(r"\d", str(f["package"])))]


def other_packages(row):
    """[(source, package text)] of the listings beside the one a triage row's src_package came from; none for a row
    that was read back from a file (Row.record)."""
    record = getattr(row, "record", None)
    return [(s, t) for s, t in listed(record.sources) if s != row.get("src_package_from")] if record else []


def packages_differ(a, b):
    """Two listings' package texts name two lands; False when either names none we know. Read by the librarian's own
    comparison (package_clash), which knows the names one land goes by ('SMC(DO-214AB)' / 'DO-214AB, SMC', 'SOP-8' / '8-SOIC')."""
    from . import librarian as LB
    for x, y in ((a, b), (b, a)):
        land = LB.case_land(LB.as_built(x, ""))
        if land and LB.package_clash({"footprint": {"source": f"standard:{land}"}}, {}, {}, {"src_package": LB.as_built(y, land)}, None):
            return True
    return False


def pins_differ(a, b):
    return abs(a - b) > 1                  # one apart: the exposed pad or tab, counted by one source and not the other


def heights_differ(a, b):
    from .search_land import _one
    x, y = _one(a), _one(b)
    return x is not None and y is not None and abs(x - y) > HEIGHT_TOL
