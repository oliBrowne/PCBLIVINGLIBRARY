"""The cost of an AI step, shown before it starts and next to what it really cost afterwards (issue #49).

The Altium dialog, the KiCad window and the web UI never start a paid model call by themselves:

  1. the free part runs first (Fill the library / Add part: every free source; the house style scan). Parts only a
     datasheet read can finish are priced, not sent: `quote()` -> the model, about how much, at most how much;
  2. the person says yes (a second, explicit yes when the most it can cost is above the limit: [datasheet]
     max_cost_usd when you set one, else [datasheet] ask_above_usd, default $1.00, or when the model's price is unknown);
  3. the reads run held to what was approved (`approve()`: the Reader spends no more than the approved amount,
     so a retry or a bigger answer can never spend more than the person saw), and `after()` puts what the cost
     ledger (<plan folder>/datasheet/cost.jsonl) recorded for this run next to the estimate.

Estimates come from datasheet.Reader.estimate (exact input token counts with a key, pages x PAGE_TOKENS without; the
web search for a part with no datasheet, and the read of what it finds) plus the cross-check's second read where
[datasheet] cross_check may make one, and the looks at the pad and pinout drawings. "at most" is the worst case: every
answer at max_tokens and every step of the part's route. The command line keeps `ecadlib datasheet estimate`; it
refuses a run over [datasheet] max_cost_usd (default $10 per run, --max-cost-usd changes it, --yes does not lift it);
the library agent keeps its own [agent.proof] max_cost_usd."""
import json
import math
from pathlib import Path

LOOK_PAGES, LOOK_PAGE_TOKENS, LOOK_TYPICAL_OUT = 3, 2800, 1500    # a look at the pad drawing: pictures of 3 pages (75 parts,
#                                    2026-12-22), a letter page at drawing_read.DPI, the numbers copied from them
CHECK_TYPICAL_OUT = 1000           # a cross-check answer: the critical numbers and pin names only
PINOUT_SHARE, PINOUT_TYPICAL_OUT = 0.25, 1200    # the look at the pinout drawing, pages as above: 20 of the 87 parts read in the paid run of
#                                    2026-12-21 got one, 3.0 cents each and 5.6 at most (Claude Sonnet 5.6)
TOLERANCE = 0.005                  # an estimate may come back half a cent higher than the one the person approved (covers)


def cap_usd(v, what="max_cost_usd"):
    """A spending cap as a float (0 = no cap), or ValueError: nan / inf / negative / not a number. A nan cap made
    every `spent + next > cap` test False, so it held nothing; inf is not "no cap" either (0 is)."""
    try:
        if isinstance(v, bool):
            raise ValueError
        f = float(v or 0)
    except (TypeError, ValueError):
        raise ValueError(f"{what} = {v!r} is not a number of dollars") from None
    if not math.isfinite(f) or f < 0:
        raise ValueError(f"{what} = {v!r}: a spending cap is a number of 0 or more (0 = no cap; not nan or inf)")
    return f


def usd_arg(s):
    """argparse type for --max-cost-usd / --max-total-usd (cap_usd's rule)."""
    import argparse
    try:
        return cap_usd(s, "the cap")
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None


def limit(rules=None):
    """(USD, setting name) above which the dialogs ask a second time."""
    from . import datasheet as D
    s = D.settings(rules)
    cap = float(s.get("max_cost_usd") or 0)
    if cap > 0 and (cap != D.DEFAULT_MAX_COST_USD or D.cap_chosen(rules)):   # a cap you set (10 too); the default
        return cap, "max_cost_usd"                                           # one is for unattended runs
    return float(s.get("ask_above_usd") or 0), "ask_above_usd"


def _over(worst, lim, which):
    """Ask a second time? Price unknown, or above the limit. max_cost_usd 0 = no cap; ask_above_usd 0 = ask twice for
    any paid request (the cautious setting). One rule for every quote, so they cannot drift apart."""
    return worst is None or ((lim > 0 or which == "ask_above_usd") and worst > lim)


def up(v):
    """v rounded up to what money() shows (cents from $0.095, else tenths of a cent): the "at most" a dialog prints
    and the amount it approves are then the same number, never the approval a cent above the text."""
    if not v:
        return v
    step = 100 if v >= 0.095 else 1000
    return math.ceil(round(v * step, 6)) / step


def money(v):
    if v is None:
        return "price unknown"
    if v == 0:
        return "$0 (free)"
    if v < 0.001:
        return "under $0.001"
    return f"${v:.2f}" if v >= 0.095 else f"${v:.3f}" if v >= 0.001 else "under $0.001"


def _check_cost(rows, cfg, batch, rules=None):
    """(typical, worst) USD of the reads that check the first one: the cross-check's second reads and, when
    [datasheet] second_model is set, the other model's whole read of each part (at most: only a held part gets one).
    (0, 0) when both are off; None if unpriced."""
    from . import crosscheck as CC, datasheet as D
    same = lambda r: (r["input_tokens"],) * 2
    asks = []
    if str(cfg.get("cross_check") or "auto") != "off":
        asks.append(_sync_cost(rows, cfg, rules, same, CHECK_TYPICAL_OUT, CC.CHECK_MAX_TOKENS))
    if cfg.get("second_model") and cfg.get("reader") != "assistant":
        asks.append(_sync_cost(rows, cfg, rules, same, D.OUT_TOKENS, D.MAX_TOKENS, cfg["second_model"]))
    return None if None in asks else (sum(a[0] for a in asks), sum(a[1] for a in asks))


def _look_cost(rows, cfg, rules=None):
    """(typical, worst) USD of the looks at the maker's pad drawing (ecadlib.drawing_read: one for each part built from a
    read), or (0, 0) when pad_drawing_check is off; None if unpriced."""
    from . import datasheet as D, drawing_read as DRD
    if str(cfg.get("pad_drawing_check") or "auto") == "off":
        return 0.0, 0.0
    text = (len(DRD.SYSTEM) + len(json.dumps(DRD.schema()))) // 4
    tokens = LOOK_PAGES * LOOK_PAGE_TOKENS + text, DRD.MAX_PAGES * D.IMG_TOKENS + text
    return _sync_cost(rows, cfg, rules, lambda r: tokens, LOOK_TYPICAL_OUT, DRD.MAX_TOKENS)


def pinout_cost(rows, cfg, rules=None):
    """(typical, worst) USD of the looks at the pinout drawing (ecadlib.pin_drawing: only a part whose PDF has no pin table gets one, PINOUT_SHARE
    of them), or (0, 0) when pin_drawing_check is off; None if unpriced."""
    from . import datasheet as D, pin_drawing as PD
    if PD.mode_of(cfg) == "off":
        return 0.0, 0.0
    text = (len(PD.SYSTEM) + len(json.dumps(PD.schema()))) // 4
    tokens = LOOK_PAGES * LOOK_PAGE_TOKENS + text, PD.MAX_PAGES * D.IMG_TOKENS + text
    cost = _sync_cost(rows, cfg, rules, lambda r: tokens, PINOUT_TYPICAL_OUT, PD.MAX_TOKENS)
    return cost and (cost[0] * PINOUT_SHARE, cost[1])


def looks_cost(names, model, rules=None):
    """(typical, worst) USD of the looks at the drawings of these parts, whose footprints came from KiCad; None if unpriced."""
    from . import datasheet as D
    cfg = D.settings(rules)
    return _look_cost([{"model": model or cfg["model"]}] * len(names), cfg, rules)


def looks_text(names, model, rules=None):
    """One sentence: how many finished footprints (KiCad's, or a read's that got no answer) are compared with the maker's drawing by AI, and what that costs."""
    from . import datasheet as D, messages as M
    cfg, cost = D.settings(rules), looks_cost(names, model, rules)
    s = (f"{M.plural(len(names), 'finished footprint')} {'is' if len(names) == 1 else 'are'} compared with the maker's drawing by AI "
         f"({cfg.get('cross_check_model') or model or cfg['model']}): ")
    return s + ("ecadlib does not know this model's price." if cost is None else f"about {money(cost[0])}, at most {money(up(cost[1]))}.")


def looks_wanted(rules, looks=None):
    """Are KiCad's own footprints compared with the maker's drawing by a paid look? looks: a person's choice for this once (True /
    False), else the setting: "auto" yes, "reads" only when chosen, "off" never."""
    from . import datasheet as D
    mode = str(D.settings(rules).get("pad_drawing_check") or "auto")
    return mode != "off" and (mode != "reads" if looks is None else bool(looks))


def _sync_cost(rows, cfg, rules, tokens, typical_out, max_out, other=None):
    """(typical, worst) USD of one more synchronous request for each part. tokens(row): its (typical, worst) input. other: the
    model asked, when it is not the cross-check's."""
    from . import datasheet as D, ds_route as DR
    from .llm import run as LR, AIConfigError
    cw = D.CACHE_WRITE                                # always a synchronous request, batch run or not
    typ = worst = 0.0
    for r in rows:
        model, (tin, tmax) = other or cfg.get("cross_check_model") or r["model"], tokens(r)
        p = DR.prices(model, tin)
        if not p:                                     # "local:qwen2.5:7b" no request has used yet: resolve it as the
            try:                                      # Reader will before the second read (its endpoint and profile)
                LR.info(model, rules)
            except AIConfigError:
                return None
            p = DR.prices(model, tin)
        if not p:
            return None
        typ += (tin * cw * p[0] + typical_out * p[1]) / 1e6
        worst += D.worst_usd(model, tmax, max_out, cw, 1.0, fallback=model in D.FALLBACK_MODELS)   # as the Reader's cap counts it
    return typ, worst


def host_of(model, rules=None, section="datasheet"):
    """Where the requests of these models go (the key and the datasheet pages), for the dialogs: "api.anthropic.com",
    "localhost (this computer)"; several servers joined with ", "; "" when the setup does not resolve. Review
    2026-11-23 (2.2): the dialogs named only the model, and a settings file can name any server."""
    from . import llm as LL
    hosts = []
    for m in [x.strip() for x in str(model or "").split(",") if x.strip()] or [None]:
        try:
            h = LL.host_text(LL.endpoint(rules if isinstance(rules, dict) else None, section, m))
        except LL.AIConfigError:
            h = ""
        if h and h not in hosts:
            hosts.append(h)
    return ", ".join(hosts)


def _key_refused(model, rules=None, section="datasheet"):
    """Why the key the settings name is not sent to the server they name (llm.key_refused), or ""."""
    from . import llm as LL
    for m in [x.strip() for x in str(model or "").split(",") if x.strip()] or [None]:
        try:
            why = LL.key_refused(LL.endpoint(rules if isinstance(rules, dict) else None, section, m))
        except LL.AIConfigError:
            why = None
        if why:
            return why
    return ""


def _at(q):
    """"model at host" for a dialog's text (the model alone when the host is not known)."""
    return f"{q['model']} at {q['host']}" if q.get("host") else str(q["model"])


def quote(est, rules=None, key_set=True, looks=None, offer=False):
    """What the dialogs show before the datasheet reads: None when no part needs one. est: Reader.estimate /
    datasheet.estimate_plan. looks: with the looks at KiCad's own footprints (looks_wanted). offer: also "offer", those looks as a
    choice of their own: {"on", "text", "other": the quote with the other answer}; then a quote with 0 parts is possible."""
    from . import datasheet as D, pin_drawing as PD
    rows = (est or {}).get("rows") or []
    # KiCad's footprints whose look at the maker's drawing waits for a yes. With no key they stay as they are: a person who
    # uses no AI is not asked for a key for parts that came finished from the library
    kicad = list((est or {}).get("looks") or []) if key_set and looks_wanted(rules, True) else []
    chosen = looks_wanted(rules, looks)
    again = list((est or {}).get("relooks") or []) if key_set else []      # reads whose look got no answer: they wait for it
    owed = again + (kicad if chosen else [])
    if not rows and not owed and not (offer and kicad):
        return None
    cfg = D.settings(rules)
    batch = str(est.get("mode", "")).startswith("batch")
    usd = est.get("usd") if rows else 0.0
    worst = 0.0 if not rows else est.get("usd_max_route") if est.get("usd_max_route") is not None else est.get("usd_max")
    models = list(est.get("models") or {}) or [est.get("model") or cfg["model"]]
    check = _check_cost(rows, cfg, batch, rules)
    look = _look_cost(rows + [{"model": est.get("model") or cfg["model"]}] * len(owed), cfg, rules)
    pins = pinout_cost(rows, cfg, rules)
    if None in (check, look, pins, usd, worst):
        usd = worst = None
    else:
        usd, worst = round(usd + check[0] + look[0] + pins[0], 4), round(worst + check[1] + look[1] + pins[1], 4)
    lim, which = limit(rules)
    q = {"step": "datasheet", "parts": len(rows) + len(owed), "looks": owed, "again": again, "names": [r["part"] for r in rows] + owed, "model": ", ".join(models),
         "searches": list(est.get("searches") or []),      # the parts whose datasheet a web search has to find first
         "usd": usd, "usd_max": worst, "limit_usd": lim, "limit_name": which, "price_known": worst is not None,
         "over_limit": _over(worst, lim, which), "exact": bool(est.get("exact_input")),
         "cross_check": str(cfg.get("cross_check") or "auto") != "off",
         "drawing_check": str(cfg.get("pad_drawing_check") or "auto") != "off", "pinout_check": PD.mode_of(cfg) != "off", "key_set": bool(key_set),
         "skipped": [s["part"] for s in est.get("skipped") or []], "cached": list(est.get("cached") or [])}
    q["approve_usd"] = up(worst) if worst is not None else None
    q["host"] = host_of(q["model"], rules)
    q["key_refused"] = _key_refused(q["model"], rules) if not key_set else ""
    q["text"] = text(q) if q["parts"] else ""
    if offer and kicad:
        q["offer"] = {"on": chosen, "text": looks_offer(kicad, est.get("model"), rules), "other": quote(est, rules, key_set, not chosen) or
                      dict(q, parts=0, names=[], looks=[], again=[], usd=0.0, usd_max=0.0, approve_usd=0.0, price_known=True, over_limit=False, text="")}
    return q


def looks_offer(names, model, rules=None):
    """The words beside the box that adds the looks at library footprints (KiCad's, the standard packages) to a read."""
    from . import messages as M
    cost = looks_cost(names, model, rules)
    return f"Also compare {M.plural(len(names), 'library footprint')} with the maker's drawing (" + \
        ("price unknown)" if cost is None else f"about {money(cost[0])}, at most {money(up(cost[1]))})")


def text(q):
    """One plain paragraph for a dialog: how many reads, which model, about / at most, and the limit."""
    from . import messages as M
    looks, find = len(q.get("looks") or ()), len(q.get("searches") or ())
    reads = q["parts"] - looks
    what = f"{M.plural(reads, 'part')} need{'s' if reads == 1 else ''} the datasheet read by AI" if reads else ""
    if find:
        what += f", {'' if find == reads else f'{find} of them '}after a web search for it"
    if looks:
        what += (", and " if find else " and " if reads else "") + \
            f"{M.plural(looks, 'finished footprint')} can be compared with the maker's drawing" + ("" if reads else " by AI")
    what += f" ({_at(q)})"
    if not q["key_set"] and q.get("key_refused"):     # the key is there, the settings file names a server it may not go to
        return what + ". " + q["key_refused"][0].upper() + q["key_refused"][1:] + "."
    if not q["key_set"]:
        return what + ". No API key is stored for it yet: add one on the setup page or with `ecadlib keys set`."
    if not q["price_known"]:
        return what + ". ecadlib does not know this model's price, so it cannot say what the reads cost."
    s = f"{what}: about {money(q['usd'])}, at most {money(up(q['usd_max']))}"
    more = (["the cross-check's second read"] * bool(q["cross_check"]) + ["a look at the pad drawing"] * bool(q.get("drawing_check"))
            + [("one" if q.get("drawing_check") else "a look") + " at the pinout drawing if the PDF has no pin table"] * bool(q.get("pinout_check"))) if reads else []
    s += f" (with {' and '.join(filter(None, (', '.join(more[:-1]), more[-1])))})." if more else "."
    if q["over_limit"]:
        s += f" That is more than your limit of {money(q['limit_usd'])} ([datasheet] {q['limit_name']})."
    return s


def covers(approved, usd_max):
    """Is a worst case within the amount a person approved? Half a cent more is (TOLERANCE), but never above $0: that was
    a yes to something free."""
    return usd_max <= approved + (TOLERANCE if approved else 0)


def approve(q, approved_usd=None, over_limit_ok=False, price_unknown_ok=False):
    """The amount to hold the reads to, or ValueError when the person did not approve this much. Returns (cap, yes):
    cap is the most this run may spend (datasheet.Reader.hold_to; 0 = nothing that costs money); yes=True, and cap None,
    only for a model whose price is unknown, approved as such."""
    if not q["price_known"]:
        if not price_unknown_ok:
            raise ValueError(f"the price of {q['model']} is unknown: confirm reading without a cost estimate first")
        return None, True
    if q["over_limit"] and not over_limit_ok:
        raise ValueError(f"at most {money(up(q['usd_max']))} is over your limit of {money(q['limit_usd'])}: "
                         "confirm the higher cost first")
    try:
        approved = float(approved_usd)
        if isinstance(approved_usd, bool) or not math.isfinite(approved) or approved < 0:
            raise ValueError(approved_usd)   # NaN / inf / -1 would compare as "within the approval" and lift the cap
    except (TypeError, ValueError):
        raise ValueError(f"approve the cost first: about {money(q['usd'])}, at most {money(up(q['usd_max']))}")
    if not covers(approved, q["usd_max"]):
        raise ValueError(f"the reads now cost up to {money(up(q['usd_max']))}, more than the {money(approved)} you approved: "
                         "check the new estimate")
    return max(approved, q["usd_max"]), False


def ledger(folder):
    return Path(folder) / "datasheet" / "cost.jsonl"


def mark(folder):
    """Where the cost ledger ends now (bytes), so after() counts only this run's answers."""
    try:
        return ledger(folder).stat().st_size
    except OSError:
        return 0


def spent(folder, since=0):
    """{usd, reads, models, unpriced} of the ledger lines written after `since`."""
    out = {"usd": 0.0, "reads": 0, "models": [], "unpriced": 0}
    try:
        with open(ledger(folder), "rb") as f:
            f.seek(since)
            data = f.read().decode("utf-8", "replace")
    except OSError:
        return out
    for line in data.splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue
        if not isinstance(rec, dict):                 # a damaged line ("5", a list): not a read
            continue
        out["reads"] += 1
        try:
            usd = None if rec.get("usd") is None or isinstance(rec["usd"], bool) else float(rec["usd"])
        except (TypeError, ValueError):
            usd = None
        if usd is None or not math.isfinite(usd) or usd < 0:   # NaN would make a folder total NaN: no cap at all
            out["unpriced"] += 1
        else:
            out["usd"] += usd
        m = rec.get("model_served") or rec.get("model")
        if m and m not in out["models"]:
            out["models"].append(m)
    out["usd"] = round(out["usd"], 4)
    return out


def after(q, got):
    """What the dialogs show afterwards: the estimate and the real cost side by side."""
    from . import messages as M
    est = q or {}
    r = {"estimate_usd": est.get("usd"), "estimate_max_usd": est.get("usd_max"), "actual_usd": got["usd"],
         "reads": got["reads"], "models": got["models"], "unpriced": got["unpriced"]}
    s = f"Cost: {money(got['usd'])} for {M.plural(got['reads'], 'AI answer')}"
    if est:
        s += f" (estimated about {money(est.get('usd'))}, at most {money(est.get('usd_max'))})"
    if got["unpriced"]:
        s += f"; {got['unpriced']} without a known price"
    r["text"] = s + "."
    return r


def style_quote(system, user, schema, model, rules=None, max_tokens=8000, retry=True, key_set=True):
    """The house style guide request priced the same way (one request; a second one only when the answer does not
    fit). -> a quote dict like quote()'s, step "style"."""
    from . import ds_route as DR
    tin = (len(system) + len(user) + len(json.dumps(schema))) // 3 + 50
    p = DR.prices(model, tin)
    lim, which = limit(rules)
    usd = round((tin * p[0] + 2000 * p[1]) / 1e6, 4) if p else None
    worst = round((tin * p[0] + max_tokens * p[1]) / 1e6 * (2.2 if retry else 1), 4) if p else None
    q = {"step": "style", "parts": 1, "names": [], "model": model, "usd": usd, "usd_max": worst, "limit_usd": lim,
         "limit_name": which, "price_known": worst is not None, "over_limit": _over(worst, lim, which),
         "exact": False, "cross_check": False, "key_set": bool(key_set), "skipped": [], "cached": [],
         "host": host_of(model, rules)}
    q["approve_usd"] = up(worst) if worst is not None else None
    if worst is None:
        q["text"] = f"Writing the style guide asks {_at(q)} once; ecadlib does not know its price."
    else:
        q["text"] = (f"Writing the style guide asks {_at(q)} once: about {money(usd)}, at most {money(up(worst))}."
                     + (f" That is more than your limit of {money(lim)} ([datasheet] {which})." if q["over_limit"] else ""))
    if not key_set:
        q["text"] += no_key(rules)
    return q


def no_key(rules):
    from .llm import PAID_OFF, paid_off
    return " P" + PAID_OFF[1:] + "." if paid_off(rules) else \
        " No API key is stored for it yet: add one on the setup page or with `ecadlib keys set`."


def request_quote(step, model, usd, worst, rules=None, key_set=True, what="This asks the model once"):
    """A quote dict like quote()'s for model requests priced elsewhere (a visual check, the house style rewording):
    `usd` typical, `worst` at most (None = price unknown)."""
    lim, which = limit(rules)
    q = {"step": step, "parts": 1, "names": [], "model": model, "usd": usd, "usd_max": worst, "limit_usd": lim,
         "limit_name": which, "price_known": worst is not None,
         "over_limit": _over(worst, lim, which),
         "exact": False, "cross_check": False, "key_set": bool(key_set), "skipped": [], "cached": [],
         "host": host_of(model, rules, "proof" if step == "visual" else "datasheet")}
    q["approve_usd"] = up(worst) if worst is not None else None
    if worst is None:
        q["text"] = f"{what} ({_at(q)}); ecadlib does not know its price."
    else:
        q["text"] = (f"{what} ({_at(q)}): about {money(usd)}, at most {money(up(worst))}."
                     + (f" That is more than your limit of {money(lim)} ([datasheet] {which})." if q["over_limit"] else ""))
    if not key_set:
        q["text"] += no_key(rules)
    return q
