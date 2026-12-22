"""A part search's listing that is the BOM's part number plus only a reel, tray or lead-free finish code.

People write 'TPS26600PWP' in a BOM; distributors sell it as 'TPS26600PWPR' (the same chip, on a reel). The searches
answered with that listing and it was thrown away, so the line had no description, no datasheet link and nothing but
the BOM to say which package it is.

The codes are per maker, as each maker's ordering table defines its own: TI's R after a package code is a reel, an R in
another maker's number can be a package or a grade. A listing counts only when
  - what follows the BOM's number is wholly such a code of the listing's own maker,
  - the BOM's maker, when it names one, is that maker; when it names none, nobody else lists a number that starts with it,
  - every number that maker lists starting with the BOM's is in one and the same package.
Anything else (a missing package or grade letter: AD7606 -> AD7606BSTZ, LM317A -> LM317AT) stays a near number, named
for the person and never used."""
import re

from .kicad_index import norm_mpn

# TI: package codes a reel letter may follow. LM317A + T is the TO-220 version, not a reel, so A is no such code
_TI_PKG = ("D|DW|PW|PWP|DB|DBV|DBZ|DCK|DCN|DCT|DCU|DDA|DDC|DGG|DGK|DGN|DGQ|DGS|DGV|DAP|DCA|DCP|DBQ|DBT|DLH|DL|DRB|DRC|DRL|"
           "DRV|DRY|DSE|DSG|DSQ|DQN|DYY|NS|NSR|PS|PAG|PAP|PFB|PHP|PM|PN|PT|PZ|PZP|RGE|RGR|RGT|RGW|RGY|RGZ|RHA|RHB|RHD|RHL|"
           "RHH|RJE|RNN|RNX|ROA|RPA|RSA|RSE|RSL|RTE|RTJ|RTV|RTW|RUG|RUK|RUM|RVA|RVE|RVK|RWP|YBG|YFF|YFP|YKA|YZF|YZP|YZR|ZQE")
# maker -> (what the BOM's number must end in, the codes that may follow it), both on upper-case text as written
_RULES = (
    ("Texas Instruments", rf"\d[A-Z]{{0,2}}(?:{_TI_PKG})", r"(?:R(?:G3|G4|E4)?|G4|E4)"),
    ("Texas Instruments", rf"\d[A-Z]{{0,2}}(?!(?:D|DB|PN|PM|PT|PAG|PZ|PZP|PGE)$)(?:{_TI_PKG})", r"T(?:G3|G4|E4)?"),   # DT is a
    # TO-252 and DBT a TSSOP of its own; processors in a QFP end in T for the temperature (PNT, PMT, PAGT)
    ("Texas Instruments", r"[A-Z0-9]", r"/NOPB"),                      # National's numbers: lead-free
    ("Analog Devices", r"[A-Z0-9]", r"(?:#(?:TR)?PBF|#TRM?PBF|-REEL7?|-RL7?|-R7|\+(?:T\d{0,2}|T&R)?)"),
    ("Linear Technology", r"[A-Z0-9]", r"#(?:TRM?)?PBF"),
    ("Maxim Integrated", r"[A-Z0-9]", r"\+(?:T\d{0,2}|T&R)?"),
    ("STMicroelectronics", r"^STM(?:32|8)[A-Z0-9]+[A-Z]\d", r"TR"),   # package and temperature written (C8T6), never
    # a bare name: ST3232C + TR is ST3232 C, T = TSSOP, R = reel
    ("Nexperia", r"[A-Z0-9]", r",\d{3}"),
    ("NXP", r"[A-Z0-9]", r",\d{3}"),
    ("Diodes Incorporated", r"[A-Z0-9]", r"-(?:7|13)(?:-F)?"),
    ("onsemi", r"\d[A-Z]{0,2}(?:D|DW|DT|DTB)", r"R2G"),          # the letters before the reel are the package: BAT54 +
    ("onsemi", r"^(?:MBR|MUR)[SA]\d+[A-Z]?", r"T3G"),            # T1G is SOD-123, BAT54LT1G is SOT-23
    ("Vishay", r"-[EM]3", r"/\d{1,3}[A-Z]{0,2}"),
    ("Vishay", r"\d[A-Z]{0,2}", r"-[EM]3/\d{1,3}[A-Z]{0,2}"),
    ("ROHM", r"[A-Z0-9]", r"-(?:E2|TR|TL)"),
    ("Silicon Labs", r"-(?:[A-Z]-)?G[MQSU]", r"R"),
    ("JST", r"[A-Z0-9]", r"(?:\(LF\)|\(SN\)){1,2}"),
    ("Infineon", r"[A-Z0-9]", r"(?:ATMA|XTMA|XUMA|AUMA|XTSA|HTSA|HUMA)1"),
)


def packing_code(mpn, listed, maker):
    """What the listed number adds to the BOM's, when that is only maker's reel / tray / lead-free code, else ''."""
    from .providers import same_maker
    a, b = str(mpn or "").strip().upper(), str(listed or "").strip().upper()
    if len(norm_mpn(a)) < 5 or len(a) > 60 or not b.startswith(a) or a == b or not str(maker or "").strip():
        return ""
    rest = b[len(a):]
    return rest if any(re.fullmatch(code, rest) and re.search(rf"(?:{end})$", a) and same_maker(maker, name)
                       for name, end, code in _RULES) else ""


def maybe_packing(mpn, listed):
    """Could the listed number be the BOM's plus a packing code of some maker (whose it is, is not known yet)?"""
    return any(packing_code(mpn, listed, name) for name in {r[0] for r in _RULES})


def same_part(mpn, listed, maker, wanted=""):
    """One listing on its own (EasyEDA's answer for an LCSC number): the BOM's part plus a packing code, by the BOM's
    maker when it names one (wanted)."""
    from .providers import maker_key, same_maker
    return bool(packing_code(mpn, listed, maker)) and (not maker_key(wanted) or same_maker(wanted, maker))


def same_but_packing(mpn, items, mpn_of, mfr_of, case_of, maker=""):
    """The listings that are the BOM's part with only a packing code added (see above), [] when none is or when they
    leave any doubt. Called only when no listing has the exact number. Every other number of that stem the maker lists
    must be in the same package: ST3232C is sold as ST3232CDR (SO-16) and ST3232CTR (TSSOP-16), so it names neither.
    A package not given agrees with nothing."""
    from .providers import maker_key, same_maker
    stem = norm_mpn(mpn)
    items = [i for i in items if isinstance(i, dict) and stem and norm_mpn(mpn_of(i)).startswith(stem)]
    out = [i for i in items if same_part(mpn, mpn_of(i), mfr_of(i), maker)]
    if not out:
        return []
    ours = str(mfr_of(out[0]) or "")
    kin = [i for i in items if not maker_key(mfr_of(i)) or same_maker(mfr_of(i), ours)]    # (maker not known: may be)
    if len(kin) < len(items) and not maker_key(maker):     # no maker on the line, and somebody else lists that stem
        return []
    cases = {str(case_of(i) or "").strip().upper() for i in kin}
    return out if len(cases) == 1 and "" not in cases else []


def listed_note(source, mpn, listed):
    """Said on the line, so the person sees which listing its facts came from."""
    return f"{source} lists {mpn} as {str(listed)[:60]}: the same part, with a reel or lead-free code added"
