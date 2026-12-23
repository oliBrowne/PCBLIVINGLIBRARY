"""What an assistant asks for and only the person can grant (security review 2026-11-23, 2.3).

    ecadlib confirm [--workspace DIR]            what is waiting for your answer
    ecadlib confirm ID [--workspace DIR]         show one request and open the page that answers it

Over MCP the calling model used to pass the person's name, "release anyway" and the approved dollar amount as plain
arguments: it could write its own approval. Now such a call only asks:

  release anyway (release_check allow)   the request is written down; the ecadlib page shows why each part is held,
                                         asks for your reason and releases it as you (review_cli.release_anyway: who /
                                         when / why go into the library's ledger). The tool call then succeeds on retry.
  sign-off (approve_part)                the same: the page records your approve / reject as you.
  a footprint edit (edit_footprint)      the same: a hole size, pad numbers or pads on one net for a held part's
                                         datasheet footprint are your check from the datasheet (`ecadlib fp-edit`);
                                         the page saves the edit as you.
  writing outside the workspace          the same (kicad_install: KiCad's own library tables and path variable;
  (kicad_install, altium_dblib_sync,     altium_dblib_sync: your Altium DbLib folder): the call runs only as a dry run
   altium_put_in)                        that lists every file it would write; the page shows that list, and your yes
                                         lets that very change run once, for a day (any other is asked again).
                                         altium_put_in has no dry run: the page names the part or BOM and the folder.
  a footprint or symbol saved into the   the same (approve_footprint, preview_symbol save; review 2026-12-06 M1): the
  workspace library                      librarian takes a workspace footprint ahead of KiCad's library and the
                                         standard table, so what an assistant generated is saved only on your yes;
                                         the page shows the name, the pads and which BOM lines would take it.
  the BOM's column map (save_rules)      the same: [bom.columns] says which cell is the part number, so the page shows
                                         the old and the new map and your yes lets that map be saved, once.
  a push to Altium 365                   the page shows the workspace, the parts that would be sent and the parts left
  (altium365_push)                       out; your yes lets that push run, once.
  a paid run (ai_read, datasheet_batch,  runs at once only within a cap you set yourself on the setup page (settings.json
  house_style_guide, visual_check,       mcp_max_cost_usd; never a rules file, which may have come with someone else's
  apply_house_style ai)                  project); otherwise the page shows the quote and grants that amount once, for a
                                         day. The model's own approved_usd is never the approval.

A request is a file in <workspace>/confirm/ (what was asked: not proof of anything). A grant is a file in this user's
settings folder (userconfig.config_dir()/confirmed/), outside every workspace and --lib folder, so no MCP file
argument reaches it. The person answers on the local page (ecadlib start: "Waiting for your answer"), from a browser
session that a link ecadlib opened itself let in, never with the run's key this user's programs read nor a session
made from it (decision 2026-12-01, review 2026-11-25 X1: a terminal is no proof of a person, since an assistant with a
shell can run `ecadlib confirm` under `script` and type its own yes). `ecadlib confirm ID` shows the request and says
where to answer it.
What this cannot stop: an assistant that runs as you with a shell can still start ecadlib itself with a $BROWSER of its
own, or drive your browser. That is a deliberate attack on your own account, not a slip; the page only makes sure an assistant
cannot answer by accident or with a typed "yes".
Said plainly (review 2026-12-06, S3): the page confirm stops an assistant that has only MCP. It does not stop one that
has a shell on your account: the command line (`ecadlib release-check --allow`, `ecadlib approve`, `ecadlib fp-edit`)
does the same things with no page at all, and the page's older routes take the run's key that a program of yours can
read. Do not give an assistant a shell on the account whose releases must be a person's.

What a yes is tied to (review 2026-12-06, S1 / S2): the page gets, with each request, a hash of exactly what it shows
(shown) and sends it back with the answer; a request file that was changed in between is refused. A release anyway, a
sign-off and a held export also carry the content stamp of each part they name (approvals.content_hash): a part that
was rebuilt after the question was asked must be asked about again."""
import argparse, contextvars, datetime, hashlib, hmac, json, os, secrets, sys
from pathlib import Path

REQUESTS = "confirm"                           # <workspace>/confirm/<id>.json
GRANTS = "confirmed"                           # <user settings folder>/confirmed/<id>.json
KINDS = ("release_anyway", "approve_part", "spend", "export_held", "footprint_edit", "save_footprint", "save_symbol", "install", "bom_columns",
         "a365_push")
PLAN_KINDS = ("release_anyway", "approve_part", "export_held", "footprint_edit")   # they name a plan of the workspace
STAMPED = ("release_anyway", "approve_part", "export_held")   # bound to the content of the parts they name (stamps)
VALID_S = 24 * 3600                            # a request, and a granted amount, lapse after a day
_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: read out and typed by a person
_CALLER = contextvars.ContextVar("ecadlib_confirm_caller", default=None)   # {"tool": name} while an MCP tool call runs


_TAKEN = contextvars.ContextVar("ecadlib_confirm_taken", default=None)     # the grants this MCP tool call used up


class NeedsPerson(ValueError):
    """The call was not carried out: it needs the person's own answer (`ecadlib confirm ID`). The text tells the
    assistant what to ask the person to do; .request is what was written down."""

    def __init__(self, msg, request=None):
        super().__init__(msg)
        self.request = request


def over_mcp(tool):
    """Context manager: the calls made inside come from an MCP client (mcp_server.call_tool)."""
    import contextlib

    @contextlib.contextmanager
    def cm():
        tok, taken = _CALLER.set({"tool": str(tool)}), _TAKEN.set([])
        try:
            yield
        except BaseException:                  # the write the person allowed was not done: their yes still stands
            for f in _TAKEN.get():
                _give_back(f)
            raise
        finally:
            _TAKEN.reset(taken)
            _CALLER.reset(tok)
    return cm()


def caller():
    """{"tool": name} when this call was asked for over MCP, else None (the local page, the command line, a menu)."""
    return _CALLER.get()


def _now():
    return datetime.datetime.now(datetime.timezone.utc)


def _fresh(stamp):
    try:
        return (_now() - datetime.datetime.fromisoformat(str(stamp))).total_seconds() < VALID_S
    except (TypeError, ValueError):
        return False


def _digest(kind, key):
    return hashlib.sha256(json.dumps([kind, key], sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _read(f):
    try:
        d = json.loads(Path(f).read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else None
    except (OSError, ValueError):
        return None


def _write(f, data):
    from .fsutil import write_text_atomic
    Path(f).parent.mkdir(parents=True, exist_ok=True)
    write_text_atomic(Path(f), json.dumps(data, indent=2, sort_keys=True, default=str))


def _valid_id(rid):
    rid = str(rid or "").strip().upper()
    return rid if rid and len(rid) <= 12 and all(c in _ALPHABET for c in rid) else None


def grants_dir():
    from .userconfig import config_dir
    return config_dir() / GRANTS


# ---------------------------------------------------------------- requests (written for an MCP call; not proof)
def pending(ws_root):
    """The requests of this workspace still waiting for the person, oldest first."""
    d = Path(ws_root) / REQUESTS
    out = []
    try:
        files = sorted(d.glob("*.json"))
    except OSError:
        files = []
    for f in files:
        r = _read(f)
        if r and r.get("kind") in KINDS and _valid_id(r.get("id")) == f.stem and _fresh(r.get("asked_at")) \
                and isinstance(r.get("show"), dict) and isinstance(r.get("key"), dict):   # (a hand-made or foreign
            out.append(r)                      # file of another shape is no request: review 2026-12-06, C7)
    return sorted(out, key=lambda r: str(r.get("asked_at")))


MAX_WAITING = 50                               # requests of one workspace waiting at once: more is a flood nobody reads
MAX_TEXT = 500                                 # a comment, a role, a name: longer is not a request, it is a page


def _odd(ch):
    """A character that can change what a terminal shows rather than be shown: a control or escape code, a line
    break, a direction mark, an unassigned or private-use code point."""
    import unicodedata
    return unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp")


def plain(text):
    """Text as it may be printed for the person: every such character becomes "?" (second review 2026-11-23, C2:
    an escape code in an approve_part comment redrew the line, and "yes" recorded a sign-off other than the one
    on screen). A request file is not trusted, so this is applied to all of it, whatever wrote it."""
    return "".join("?" if _odd(c) else c for c in str(text))


def _refuse_odd(value, where="request"):
    """ValueError when what an MCP call passed (a part, role, comment, target ...) holds such a character or is
    over-long: it is not written down, so nobody is asked to answer it."""
    if isinstance(value, dict):
        for k, v in value.items():
            _refuse_odd(v, str(k))
    elif isinstance(value, (list, tuple)):
        for v in value:
            _refuse_odd(v, where)
    elif isinstance(value, str):
        if any(_odd(c) for c in value):
            raise ValueError(f"not asked: the {where} holds a control character or a line break (the person is "
                             "shown it at a terminal, so it must be plain text on one line)")
        if len(value) > MAX_TEXT and where not in ("plan", "bom"):
            raise ValueError(f"not asked: the {where} is longer than {MAX_TEXT} characters")


def request(ws_root, kind, key, show, tool=None):
    """Write down what an MCP call asked for (one request per same question: asked again, it keeps its id, unless
    what the person would be shown changed, an amount above all: then the old request is dropped and a new id
    given, so an id they were told never comes to mean something else) -> the request. key: what a grant is bound
    to; show: what the person is shown."""
    _refuse_odd(key)
    from .fsutil import computer_lock
    with computer_lock("confirm"):             # two calls asking the same thing at once: one request, and no more than the limit
        return _request(Path(ws_root).resolve(), kind, key, show, tool)


def _request(ws_root, kind, key, show, tool):
    dg = _digest(kind, key)
    waiting = pending(ws_root)
    old = next((r for r in waiting if r.get("digest") == dg), None)
    if old and old.get("show") != json.loads(json.dumps(show, default=str)):
        _drop(ws_root, old["id"])
        old = None
    if "stamps" in key:                        # the same question about a part that was rebuilt since: the earlier
        bare = _plain_json({k: v for k, v in key.items() if k != "stamps"})   # request is about what the part was
        for r in waiting:
            if r.get("kind") == kind and r.get("digest") != dg and \
                    {k: v for k, v in r["key"].items() if k != "stamps"} == bare:
                _drop(ws_root, r["id"])
    if not old and len(waiting := pending(ws_root)) >= MAX_WAITING:
        raise ValueError(f"not asked: {len(waiting)} requests already wait for the user's answer in this workspace, and "
                         "no more are taken until some are answered. Do not ask for anything else now: tell the user "
                         "to answer them on the ecadlib page (Waiting for your answer), wait for that, then call this "
                         "again")
    rid = old["id"] if old else "".join(secrets.choice(_ALPHABET) for _ in range(6))
    r = {"id": rid, "kind": kind, "digest": dg, "key": key, "show": show, "workspace": str(ws_root),
         "tool": tool or (caller() or {}).get("tool") or "", "asked_at": _now().isoformat(timespec="seconds")}
    _write(ws_root / REQUESTS / f"{rid}.json", r)
    return r


def _plain_json(v):
    return json.loads(json.dumps(v, default=str))


def stamps(plan, parts):
    """{part: its content stamp now} for the named parts of a plan: approvals.content_hash, the hash a sign-off is
    bound to (the model files' bytes and the part's key fields and parameters). "" for a part the plan does not have
    or whose stamp cannot be made: such a stamp never counts as unchanged (changed)."""
    from . import approvals as AP
    try:
        data = json.loads(Path(plan).read_text(encoding="utf-8"))
        data = data.get("items") if isinstance(data, dict) else data
        items = {str(i.get("name")): i for i in data if isinstance(i, dict)}
    except (OSError, ValueError, TypeError, AttributeError):
        items = {}
    out = {}
    for n in parts:
        try:
            out[str(n)] = AP.content_hash(items[str(n)], Path(plan).parent) if str(n) in items else ""
        except Exception:
            out[str(n)] = ""
    return out


def changed(r):
    """The parts a request names that are not what they were when it was asked (review 2026-12-06, S2: the assistant
    can replace its datasheet answers and rebuild a part while the request waits; the yes would then release, sign
    off or write out something the person never looked at). A request of an older ecadlib, with no stamps, counts as
    changed: it is asked again. -> names, [] when none (or the kind names no parts)."""
    if r.get("kind") not in STAMPED:
        return []
    s, was = r.get("show") or {}, (r.get("key") or {}).get("stamps")
    parts = [s.get("part")] if r["kind"] == "approve_part" else list(s.get("parts") or [])
    parts = [str(p) for p in parts if isinstance(p, str)]
    if not isinstance(was, dict):
        return parts or ["the request"]
    now = stamps(str(s.get("plan") or ""), parts)
    return [p for p in parts if not now.get(p) or now.get(p) != was.get(p)]


CHANGED = "changed since this was asked: answer No and have your assistant ask again"


def how(ws_root, r):
    """The command the person runs, as the refusal gives it to the assistant."""
    from .cliutil import shell_word
    return f"ecadlib confirm {r['id']} --workspace {shell_word(str(Path(ws_root).resolve()))}"


def _drop(ws_root, rid):
    try:
        (Path(ws_root) / REQUESTS / f"{rid}.json").unlink()
    except OSError:
        pass


def _answered(ws_root, rid):
    """Drop a request the person answered, never while the same question is being asked again (request): that wrote the
    answered one back under its id, and a second yes to it did nothing."""
    from .fsutil import computer_lock
    with computer_lock("confirm"):
        _drop(ws_root, rid)


# ---------------------------------------------------------------- grants (written only where the person answers)
def _grant_spend(r, who, usd):
    g = {"id": r["id"], "kind": "spend", "digest": r["digest"], "workspace": r["workspace"], "by": who,
         "at": _now().isoformat(timespec="seconds"), "approved_usd": usd,
         "over_limit_ok": bool(r["show"].get("over_limit")), "price_unknown_ok": not r["show"].get("price_known", True),
         "used_at": None}
    _write(grants_dir() / f"{r['id']}.json", g)
    return g


def _take_grant(ws_root, digest, kind="spend", fits=None):
    """The person's unused grant for this workspace and question, not older than a day, now used up; or None. One yes is
    one call, also when two calls (threads, or two server processes) come at the same moment: a grant is taken by
    making <id>.used beside it, which only one of them can (review 2026-12-06, S9). fits: a test the grant must pass."""
    try:
        files = sorted(grants_dir().glob("*.json"))
    except OSError:
        return None
    for f in files:
        g = _read(f)
        if g and g.get("kind") == kind and g.get("digest") == digest and not g.get("used_at") \
                and g.get("workspace") == str(Path(ws_root).resolve()) and _fresh(g.get("at")) and (not fits or fits(g)):
            try:
                os.close(os.open(f.with_suffix(".used"), os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600))
            except FileExistsError:
                continue                       # another call took it
            g["used_at"] = _now().isoformat(timespec="seconds")
            _write(f, g)
            if kind != "spend" and _TAKEN.get() is not None:   # (a paid run that failed may have cost money: its yes is used)
                _TAKEN.get().append(f)
            return g
    return None


def _give_back(f):
    """A yes whose call failed (Altium had the library open): unused again, so the same call needs no second answer."""
    g = _read(f)
    if g:
        _write(f, dict(g, used_at=None))
        f.with_suffix(".used").unlink(missing_ok=True)


CAP_SETTING = "mcp_max_cost_usd"               # settings.json: what an assistant may start over MCP with no one asked


def own_cap():
    """The no-person cap: USD a paid run asked for over MCP may cost without the person's answer, or 0 (always ask).
    Only from this user's own settings (settings.json in their settings folder, set on the setup page), never from a
    rules file: an ecadlib.toml in the workspace or a parent folder can have come with someone else's project
    (decision 2026-12-01, review 2026-11-25 X2). [datasheet] max_cost_usd there still caps every run."""
    from . import ai_cost as AC, userconfig as UC
    try:
        return AC.cap_usd(UC.load_settings().get(CAP_SETTING), CAP_SETTING)
    except (ValueError, OSError):
        return 0.0


def set_own_cap(usd):
    """Set (or with 0 clear) the no-person cap; the setup page calls it, from a browser session only."""
    from . import ai_cost as AC, userconfig as UC
    v = AC.cap_usd(usd, "the cap")
    UC.save_settings({CAP_SETTING: v})
    return {"cap_usd": v}


def spend(ws_root, q, asked_usd, what):
    """A paid step asked for over MCP: -> (approved_usd, over_limit_ok, price_unknown_ok) for ai_cost.approve, taken
    from the person and never from the call: their grant of this quote (`ecadlib confirm`, used once), else the cap
    they set themselves on their setup page (own_cap: the model's amount counts only up to it, and never for a higher
    cost, an unknown price or a run over the rules file's own limit). Otherwise the request is written down and NeedsPerson raised."""
    from . import ai_cost as AC
    tool = (caller() or {}).get("tool") or "a paid step"
    if asked_usd is None and q["price_known"]:   # no amount at all: the quote first, in ai_cost.approve's words
        raise ValueError(f"approve the cost first: about {AC.money(q['usd'])}, at most {AC.money(AC.up(q['usd_max']))}")
    names = sorted(map(str, q.get("names") or []))       # the parts the quote is for: a yes to read one pays for no other
    key = {"tool": tool, "what": str(what), "names": names}
    g = _take_grant(ws_root, _digest("spend", key), fits=lambda g: g.get("price_unknown_ok") if not q["price_known"] else
                    isinstance(g.get("approved_usd"), (int, float)) and q["usd_max"] <= g["approved_usd"] + AC.TOLERANCE)
    if g:                                      # one run per grant
        return g.get("approved_usd"), bool(g.get("over_limit_ok")), bool(g.get("price_unknown_ok"))
    cap = own_cap()
    if cap and q["price_known"] and not q["over_limit"] and q["usd_max"] <= cap + AC.TOLERANCE:
        try:                                   # the person's own cap, set on their setup page: the run may start under it
            asked = AC.cap_usd(asked_usd, "approved_usd") if asked_usd is not None else None
        except ValueError:
            asked = None
        return (min(asked, cap) if asked is not None else None), False, False
    r = request(ws_root, "spend", key, {"text": q.get("text") or "", "model": q.get("model"), "parts": q.get("parts"),
                                        "usd_max": q.get("usd_max"), "approve_usd": q.get("approve_usd"),
                                        "price_known": bool(q["price_known"]), "over_limit": bool(q["over_limit"]),
                                        "what": str(what), "names": names}, tool)
    cost = f"at most {AC.money(q['approve_usd'])}" if q["price_known"] else "a cost ecadlib cannot estimate"
    raise NeedsPerson(f"Not started: {tool} costs money ({cost}) and the amount an assistant passes is not the "
                      f"person's yes. Show them the quote and ask them to approve it themselves on the ecadlib page "
                      f"(Waiting for your answer, request {r['id']}; `{how(ws_root, r)}` shows it), or to set their own "
                      f"cap for paid runs without asking on their setup page. Then call {tool} again.", r)


def ask_release(ws_root, plan, bom, parts):
    """release_check allow over MCP: the request for the person, raised as NeedsPerson."""
    key = {"plan": str(plan), "parts": sorted(parts), "stamps": stamps(plan, parts)}
    r = request(ws_root, "release_anyway", key, dict(key, bom=str(bom)))
    raise NeedsPerson(f"Not released: {', '.join(sorted(parts))} {'is' if len(parts) == 1 else 'are'} held, and "
                      "releasing a held part anyway is the person's decision: an assistant cannot make it or name "
                      f"who made it. Ask them to answer request {r['id']} on the ecadlib page (Waiting for your answer; "
                      f"`{how(ws_root, r)}` shows it: it shows why each part is held and asks for their reason), or to "
                      "release it with `ecadlib review`. Then call release_check again.", r)


def ask_decision(ws_root, plan, bom, part, decision, role="", comment=""):
    """approve_part over MCP: the request for the person, raised as NeedsPerson."""
    key = {"plan": str(plan), "part": part, "decision": decision, "role": role or "", "comment": comment or "",
           "stamps": stamps(plan, [part])}
    r = request(ws_root, "approve_part", key, dict(key, bom=str(bom)))
    raise NeedsPerson(f"Not recorded: a sign-off ({decision} {part}) is the person's own decision under their own "
                      "name: an assistant cannot give it or name who gave it. Ask them to answer request "
                      f"{r['id']} on the ecadlib page (Waiting for your answer; `{how(ws_root, r)}` shows it), or to "
                      "decide with `ecadlib approve`. Then call approval_status to see it.", r)


def held_export(ws_root, plan, bom, tool, held):
    """A tool asked over MCP to write out held parts (include_held: export_parts, kicad_dblib, tool_packages).
    Oliver's decision 2026-12-01: that is the person's call, as a release anyway is. Their OK on the page (a grant,
    used once, for a day) for this tool, plan and these held parts lets the call run; otherwise the request is
    written down and NeedsPerson raised. -> None when it may run. Asked even when nothing is held in the plan now:
    the KiCad export also writes, marked held, a part that fails its own export check only with include_held."""
    held = sorted(held)
    key = {"tool": str(tool), "plan": str(plan), "parts": held, "stamps": stamps(plan, held)}   # (S2: an OK given
    if _take_grant(ws_root, _digest("export_held", key), "export_held"):      # for what a part was is not one for what it is)
        return None                            # one call per OK
    r = request(ws_root, "export_held", key, dict(key, bom=str(bom)), tool)
    now = f"{', '.join(held)} {'is' if len(held) == 1 else 'are'} held" if held else "include_held was asked for"
    raise NeedsPerson(f"Not written: {now}, and writing held parts "
                      "out of the library is the person's decision: an assistant cannot make it. Ask them to answer "
                      f"request {r['id']} on the ecadlib page (Waiting for your answer; `{how(ws_root, r)}` shows it), "
                      f"or call {tool} without include_held. Then call {tool} again.", r)


def ask_install(ws_root, tool, key, show, dry_run=True):
    """kicad_install / altium_dblib_sync over MCP, not a dry run, and altium_put_in: a write outside the workspace (KiCad's own settings,
    the person's DbLib folder) is the person's decision. key: what their yes is bound to (the files the dry run
    listed and what goes into them); show: what the page shows them ({"what", "writes", "removes", "also",
    "left_out"}); dry_run: the tool has one the assistant can show them. Their yes on the page (a grant, used once, for a day) for exactly this change lets the call run;
    otherwise the request is written down and NeedsPerson raised. -> None when it may run."""
    if _take_grant(ws_root, _digest("install", key), "install"):
        return None                            # one call per yes
    r = request(ws_root, "install", key, dict(show, tool=str(tool)), tool)
    raise NeedsPerson(f"Not written: {tool} changes files outside the workspace ({plain(show.get('what') or '')}), "
                      "which is the person's decision: an assistant cannot make it. " +
                      ("Show them the dry run (what it adds or changes, and which parts it leaves out) and ask them"
                       if dry_run else "Ask them") + f" to answer request {r['id']} on "
                      f"the ecadlib page (Waiting for your answer; `{how(ws_root, r)}` shows it). Then call {tool} "
                      "again with the same arguments: it runs once, and only the change they saw.", r)


def ask_push(ws_root, q):
    """altium365_push over MCP, not a dry run: what goes into the person's Altium 365 workspace is their decision, each
    time (Oliver 2026-12-22). q: app.altium365_question's answer (the workspace, the parts and what happens to each,
    the parts left out, a digest of the requests and the files). Their yes on the page (a grant, used once, for a day)
    for exactly this lets the call run; otherwise the request is written down and NeedsPerson raised. -> None when it may run."""
    key = {k: q[k] for k in ("workspace", "parts", "transition", "digest")}
    if _take_grant(ws_root, _digest("a365_push", key), "a365_push"):
        return None                            # one call per yes
    r = request(ws_root, "a365_push", key, dict(key, left_out=q["left_out"]), "altium365_push")
    raise NeedsPerson(f"Not pushed: sending {_n_parts(q['parts'])} to the Altium 365 workspace {plain(q['workspace'])} is "
                      "the person's decision: an assistant cannot make it. Show them the dry run (the parts it sends and "
                      f"the ones it leaves out) and ask them to answer request {r['id']} on the ecadlib page (Waiting "
                      f"for your answer; `{how(ws_root, r)}` shows it). Then call altium365_push again with the same "
                      "arguments: it runs once, and sends only the parts they saw.", r)


def askable(name):
    """Whether a part's name can stand in a question: one line of plain text of a sane length (_refuse_odd)."""
    try:
        _refuse_odd(str(name))
    except ValueError:
        return False
    return True


def yes_is_used():
    """The call the person allowed has begun to change something outside this computer: its yes is not given back when
    it fails later (over_mcp), so the same yes never makes a second push."""
    if _TAKEN.get() is not None:
        _TAKEN.get().clear()


PUSH_WORDS = (("release", "New there:"), ("new_revision", "Released again as a new revision (the drawing changed):"),
              ("update_parameters", "Already there, their parameters are updated:"))


def _n_parts(parts):
    return f"{len(parts)} part{'s' if len(parts) != 1 else ''}"


def ask_columns(ws_root, old, new, defaults=None, required=None):
    """save_rules over MCP with another [bom.columns] than the rules in force: which cell is the part number, the
    description or the footprint decides what is held, so the person says yes to the map (a grant, used once, for a
    day); otherwise the request is written down and NeedsPerson raised. -> None when it may be saved.
    defaults, required: [now, new] when the text also, or only, changes the values written into every new part, or the
    fields a part must have. One question for all of them: a yes is used once."""
    key = {"columns": new, "now": old, **({"defaults": defaults} if defaults else {}), **({"required": required} if required else {})}
    if _take_grant(ws_root, _digest("bom_columns", key), "bom_columns"):
        return None
    r = request(ws_root, "bom_columns", key, dict(key))
    what = [t for t, on in (("the BOM column map ([bom.columns]), which decides which cell is the part number, the description "
                             "and the footprint", old != new),
                            ("the values written into every new part ([parameters.defaults])", defaults),
                            ("the fields a part must have ([parameters] required)", required)) if on]
    raise NeedsPerson(f"Not saved: this text changes {', and '.join(what)}, so it is the person's decision. Show them the "
                      f"change and ask them to answer request {r['id']} on the ecadlib page (Waiting for your answer; "
                      f"`{how(ws_root, r)}` shows it). Then call save_rules again with the same text.", r)


def _column_words(v):
    """The BOM header(s) of one [bom.columns] field, as the page says them."""
    v = [v] if isinstance(v, (str, int, float)) else v
    return ", ".join(f'"{x}"' for x in v) if v else "found by ecadlib"


def _default_words(v):
    return "nothing" if v is None else f'"{v}"'


def ask_footprint_edit(ws_root, plan, bom, part, cmd, value, read_as=None, renamed=None):
    """edit_footprint over MCP: the request for the person, raised as NeedsPerson. The edit (fp_edit.edit) is a
    person's check from the datasheet (Oliver 2026-10-23: a hole is held until a person confirms it), so it is saved
    only when they allow it on the page, under their name. read_as: the datasheet read it is asked of (fp_edit.made_on);
    renamed: the rename saved by then, whose numbers a same-net uses."""
    key = {"plan": str(plan), "part": str(part), "edit": str(cmd), "value": value}
    r = request(ws_root, "footprint_edit", key, dict(key, bom=str(bom), **({"read_as": read_as} if read_as else {}),
                                                     **({"renamed": renamed} if renamed else {})))
    raise NeedsPerson(f"Not saved: a footprint edit ({_edit_words(cmd, value)} for {part}) is the person's check "
                      "against the datasheet: an assistant cannot make it for them. Show them what you would change "
                      f"and why, and ask them to answer request {r['id']} on the ecadlib page (Waiting for your "
                      f"answer; `{how(ws_root, r)}` shows it), or to run `ecadlib fp-edit` themselves. Then call "
                      f"librarian_run with refresh [{part!r}] to build the part; it stays held for a person's sign-off.", r)


def ask_save_footprint(ws_root, name, spec, density, overwrite, facts):
    """approve_footprint over MCP (review 2026-12-06, M1): the request for the person, raised as NeedsPerson. A
    footprint in the workspace library is taken by the librarian ahead of KiCad's library and the standard table, for
    every BOM of the workspace, and a part with it is released with no hold; so what an assistant generated is saved
    only on the person's yes. facts: what they are shown (app.Workspace.footprint_facts)."""
    key = {"name": str(name), "spec": spec, "density": str(density or ""), "overwrite": bool(overwrite)}
    r = request(ws_root, "save_footprint", key, dict(key, facts=facts))
    raise NeedsPerson(f"Not saved: a footprint in the workspace library ({name}) is used for BOM parts ahead of "
                      "KiCad's library and the standard table, so saving one is the person's decision: an assistant "
                      "cannot make it. Show them the preview (preview_footprint) and the datasheet drawing it came "
                      f"from, and ask them to answer request {r['id']} on the ecadlib page (Waiting for your answer; "
                      f"`{how(ws_root, r)}` shows it). Their yes saves it; nothing more to call.", r)


def ask_save_symbol(ws_root, name, pins, split, stack, overwrite, facts):
    """preview_symbol save over MCP: the same for a symbol written into <workspace>/altium_models/SchLib, which an
    Altium 365 plan made from a triage takes as the part's symbol by its name."""
    key = {"name": str(name), "pins": pins, "split": split, "stack": stack, "overwrite": bool(overwrite)}
    r = request(ws_root, "save_symbol", key, dict(key, facts=facts))
    raise NeedsPerson(f"Not saved: a symbol in the workspace library ({name}) is used for BOM parts by its name, so "
                      "saving one is the person's decision: an assistant cannot make it. Show them the layout and "
                      f"the datasheet pin table it came from, and ask them to answer request {r['id']} on the ecadlib "
                      f"page (Waiting for your answer; `{how(ws_root, r)}` shows it). Their yes saves it; nothing "
                      "more to call.", r)


def _mm(v):
    return f"{v:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "?"


_TAKERS = {}                                   # the last answer of _takers, by what it read


def _takers(root, name):
    """The parts of this workspace's librarian plans, as they are now, whose BOM line would take a workspace
    footprint of this name: asked of the triage's own selection (bom_triage.local_footprint) with the footprint
    added to the workspace's own, per part from what the plan folder keeps of its line (the footprint cell and
    description in librarian_state.json, the designator and package in triage.csv). Worked out when the page shows
    the request, not when it was asked (code review of the 2026-12-06 fixes: asked before any plan existed, the page
    said no part would take it for good). The person's --lib libraries are not read here, so a line that takes one of
    those by name is listed too. -> [{"plan", "part", "why", "status"}]; a plan that cannot be read lists nothing."""
    import csv
    from . import bom_triage as T
    from .kicad_index import KiCadIndex, package_of
    root, name = Path(root), str(name)
    own = root / "footprints"
    try:
        plans = sorted((root / "librarian").glob("*/plan.json"))
        files = [p.with_name(n) for p in plans for n in ("plan.json", "librarian_state.json", "triage.csv")]
        files += sorted(own.rglob("*.kicad_mod"))
    except OSError:
        return []
    sig = [str(root), name]
    for f in files:
        try:
            st = f.stat()
            sig.append((str(f), st.st_mtime_ns, st.st_size))
        except OSError:
            continue
    if _TAKERS.get("sig") == sig:
        return _TAKERS["out"]
    try:
        index = KiCadIndex([own], generated=[own])
    except OSError:
        return []
    key = f"ecadlib:{name}"
    index.footprints.setdefault(key, {"path": "", "has_3d": False})
    index.generated.add(key)
    out = []
    for plan in plans:
        try:
            items = json.loads(plan.read_text(encoding="utf-8"))
            state = json.loads(plan.with_name("librarian_state.json").read_text(encoding="utf-8"))
            with open(plan.with_name("triage.csv"), encoding="utf-8-sig", newline="") as fh:
                rows = [r for r in csv.DictReader(fh) if not str(r.get("status") or "").startswith("dnp")]
            for it in items:
                st = state.get(it["name"]) or {}
                names = st.get("names") or ["", "", ""]
                par = {p.get("name"): str(p.get("value") or "") for p in it.get("parameters") or []}
                mpn, val = par.get("Manufacturer Part Number", ""), par.get("Value", "")
                row = (st.get("given") or {}).get("row") or next(       # its own line's row; an older ecadlib kept none
                    (r for r in rows if (r.get("mpn") == mpn if mpn else not r.get("mpn") and r.get("value") == val)), {})
                ln = {"footprint": str(names[1] or ""), "description": str(names[2] or ""), "value": val,
                      "designator": row.get("designator") or ""}
                pkg = row.get("package") or package_of(ln["footprint"], ln["description"], val)
                by_name, by_package = T.local_footprint(index, ln, pkg)
                why = "its BOM line names this footprint" if by_name == key else \
                    f"its BOM line names no library footprint and has the package {pkg}" if by_package == key else None
                if why:
                    out.append({"plan": plan.parent.name, "part": str(it["name"]), "why": why,
                                "status": str(it.get("status") or "")})
        except (OSError, ValueError, TypeError, KeyError, AttributeError, IndexError):
            continue
    _TAKERS.update(sig=sig, out=out)
    return out


def _at(v):
    return f"{round(v, 2) + 0.0:g}" if isinstance(v, (int, float)) and not isinstance(v, bool) else "?"


def _values(v, at=""):
    """Every value of a footprint spec as "key = value", so nothing a yes saves goes unsaid."""
    if isinstance(v, dict) and v:
        for k, x in v.items():
            yield from _values(x, f"{at}.{k}" if at else str(k))
    elif isinstance(v, list) and any(isinstance(x, (dict, list)) for x in v):
        for i, x in enumerate(v, 1):
            yield f"{at}[{i}]: " + ", ".join(_values(x)) if isinstance(x, dict) else f"{at}[{i}] = {x}"
    elif at != "name":                         # (the name is in the first line)
        yield f"{at} = {v}"


def _footprint_lines(s, root=None):
    """What the person is shown of a footprint to save: the facts recorded when it was asked, and, as they are when
    the page shows it, whether the workspace has one of that name and which parts of its plans would take it."""
    f, name = s.get("facts") if isinstance(s.get("facts"), dict) else {}, str(s.get("name"))
    span, body = (f.get(k) if isinstance(f.get(k), list) else [] for k in ("span", "body"))
    ep = f.get("exposed_pad") if isinstance(f.get("exposed_pad"), list) else []
    out = [f"  {f.get('pads', '?')} pads"
           + (f" (one is the exposed pad, {' x '.join(_mm(x) for x in ep)} mm)" if ep else "")
           + (f", pitch {_mm(f.get('pitch'))} mm" if f.get("pitch") else "")
           + (f", land span {' x '.join(_mm(x) for x in span)} mm (toe to toe)" if span else "")
           + (f", body {' x '.join(_mm(x) for x in body)} mm" if body else "")
           + (f", {f['type']} package" if f.get("type") else "")]
    pads = f.get("pad_list") if isinstance(f.get("pad_list"), list) else []
    if pads:                                   # (audit 2026-12-21, SEC-4: every pad one number on read as the right land)
        out.append("  Pad numbers and centres (x, y in mm, seen from the top, y up). Compare them with the datasheet's "
                   "drawing:")
        said = [f"{n} ({_at(x)}, {_at(y)})" for n, x, y in pads[:PADS_SHOWN]]
        out += ["    " + "  ".join(said[i:i + 6]) for i in range(0, len(said), 6)]
        if len(pads) > PADS_SHOWN:
            out.append(f"    and {len(pads) - PADS_SHOWN} more")
    out.append("  Made from these values" + (f" at density {s['density']}" if s.get("density") else "") + ":")
    vals = list(_values(s.get("spec")))
    out += [f"    {v}" for v in vals[:VALUES_SHOWN]]
    if len(vals) > VALUES_SHOWN:
        out.append(f"    and {len(vals) - VALUES_SHOWN} more values")
    there = f.get("in_workspace")
    if root is not None:
        try:
            there = (Path(root) / "footprints" / "ecadlib.pretty" / f"{name}.kicad_mod").is_file()
        except OSError:
            pass
    out.append("  The workspace library has a footprint of that name: this one REPLACES it." if there else
               "  The workspace library has no footprint of that name yet.")
    for k, where in (("in_kicad", "KiCad's library"), ("in_standard", "ecadlib's standard package table")):
        if f.get(k):
            out.append(f"  {where} has a footprint of that name: parts would take this one instead of it.")
    lines = _takers(root, name) if root is not None else []
    if lines:
        out.append("  Found in this workspace's plans as they are now, these parts would take it (in place of the "
                   "footprint they have):")
        out += [f"    - {x['part']} ({x['why']}; {x['status']}; plan {x['plan']})" for x in lines[:TAKERS_SHOWN]]
        if len(lines) > TAKERS_SHOWN:
            out.append(f"    - and {len(lines) - TAKERS_SHOWN} more")
        out.append("  Other lines of the same package may take it too: every BOM line here that names this footprint, "
                   "or has its package and names no footprint of KiCad's library or the standard table, takes it "
                   "ahead of KiCad's library and the standard table. Check it against the datasheet's drawing.")
    else:
        out.append("  No part of this workspace's plans, as they are now, would take it. Every later BOM line here "
                   "that names this footprint, or has its package and names no footprint of KiCad's library or the "
                   "standard table, takes it ahead of KiCad's library and the standard table. Check it against the "
                   "datasheet's drawing.")
    for c in f.get("warnings") if isinstance(f.get("warnings"), list) else []:
        out.append(f"  warning: {c}")
    return out


TAKERS_SHOWN = 30                              # parts listed on the page; the rest are counted
PADS_SHOWN = 120                               # pads of a footprint listed on the page; the rest are counted
VALUES_SHOWN = 200                             # values of its spec listed on the page; the rest are counted
PINS_SHOWN = 100                               # pins of a symbol listed on the page; the rest are counted


def _names(v):
    """A request's list of part names as text; ValueError when it is no list (a file made by hand)."""
    if not isinstance(v, (list, tuple)):
        raise ValueError("the request's parts are not a list")
    return [str(n) for n in v]


def _pin_lines(pins):
    """A symbol's pins as the person reads them: number, name and electrical type, one a line."""
    if not isinstance(pins, list) or not all(isinstance(p, dict) for p in pins):
        return ["  Its pins cannot be read: a yes saves nothing."]
    out = [f"    pin {p.get('num')}: {p.get('name')}" + (f" ({p['type']})" if p.get("type") else "") for p in pins[:PINS_SHOWN]]
    return out + ([f"    and {len(pins) - PINS_SHOWN} more"] if len(pins) > PINS_SHOWN else [])


def _edit_value(s):
    """What a yes to a waiting footprint edit saves: pads to join under the numbers they have now (a rename asked with
    it may have been allowed first)."""
    if s.get("edit") != "same-net":
        return s.get("value")
    from . import fp_edit as FE
    try:
        got, kept = FE.read(s["plan"], s["part"]), FE.for_part(FE.load(Path(s["plan"]).parent), s["part"]) or {}
        now = {} if FE.other_read(kept, got) else kept.get("rename")
        return [",".join(g) for g in FE.joined(s["part"], got, s["value"], s.get("renamed"), now)]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return s.get("value")                  # the yes itself says what is wrong


def _edit_words(cmd, value):
    """A footprint edit in plain words, built from the request's own fields."""
    if cmd == "hole":
        return f"hole {value:g} mm" if isinstance(value, (int, float)) else "hole: the IPC-2222 suggestion"
    if cmd == "rename":                                  # one pair per item (fp_edit.rename_pairs): said one by one
        return "renumber " + " and ".join("pad {} as {}".format(*(plain(x) for x in str(v).partition("=")[::2]))
                                          for v in (value if isinstance(value, (list, tuple)) else []))
    if cmd == "same-net":
        return "; ".join("put pads " + " and ".join(plain(x) for x in str(v).split(",")) + " on one net"
                         for v in (value if isinstance(value, (list, tuple)) else []))
    return "drop the footprint edits" if cmd == "undo" else f"the edit {plain(str(cmd))!r}"


# ---------------------------------------------------------------- the person's answer
def describe(r, root=None):
    """Plain lines saying what a request asks, with what is true now (the hold reasons as the plan has them; a part
    that changed since it was asked). root: the workspace the request waits in."""
    from . import messages as M
    s, lines = r.get("show") or {}, []
    stale = changed(r)
    if r["kind"] == "save_footprint":
        lines.append(f"Save a footprint into the workspace library, asked by your assistant ({r.get('tool') or 'MCP'}): "
                     f"{s.get('name')}")
        lines += _footprint_lines(s, root)
    elif r["kind"] == "save_symbol":
        f = s.get("facts") if isinstance(s.get("facts"), dict) else {}
        lines.append(f"Save a symbol into the workspace library, asked by your assistant ({r.get('tool') or 'MCP'}): "
                     f"{s.get('name')}")
        pins = s.get("pins")                   # counted and listed from the pins a yes saves, not from a number
        lines.append(f"  {len(pins) if isinstance(pins, list) else '?'} pins in {f.get('parts', '?')} part(s); "
                     f"file {f.get('file')}")       # in the file (code review of the 2026-12-06 fixes)
        lines += _pin_lines(pins)
        lines.append("  It REPLACES the symbol of that name in the workspace." if s.get("overwrite") else
                     "  Saved only if the workspace has no symbol of that name.")
        lines += [f"  problem: {p}" for p in (f.get("problems") if isinstance(f.get("problems"), list) else [])]
        lines.append("  An Altium 365 plan made from a triage takes it for the BOM lines whose Library Ref is this "
                     "name. Check the pins against the datasheet's pin table.")
    elif r["kind"] == "release_anyway":
        parts = _names(s.get("parts") or [])
        lines.append(f"Release anyway, asked by your assistant ({r.get('tool') or 'MCP'}): {', '.join(parts)}")
        try:
            items = {str(i["name"]): i for i in json.loads(Path(str(s["plan"])).read_text(encoding="utf-8"))}
        except (OSError, ValueError, KeyError, TypeError):
            items = {}
        for n in parts:
            it = items.get(n)
            if not it:
                lines.append(f"  {n}: no longer in the plan")
            elif it.get("status") != "held":
                lines.append(f"  {n}: not held any more ({it.get('status')})")
            else:
                lines.append(f"  {n} is held:")
                for e in M.explain_all(it.get("hold_reasons") or [], it):
                    lines.append(f"    - {e['text']} {e.get('note') or ''}".rstrip())
        lines.append(f"  plan: {s.get('plan')}")
    elif r["kind"] == "export_held":
        parts = _names(s.get("parts") or [])
        lines.append(f"Write out held parts, asked by your assistant ({r.get('tool') or 'MCP'}): "
                     f"{', '.join(parts) or 'none held now'}")
        try:
            items = {str(i["name"]): i for i in json.loads(Path(str(s["plan"])).read_text(encoding="utf-8"))}
        except (OSError, ValueError, KeyError, TypeError):
            items = {}
        for n in parts:
            it = items.get(n)
            if it and it.get("status") == "held":
                lines.append(f"  {n} is held:")
                for e in M.explain_all(it.get("hold_reasons") or [], it):
                    lines.append(f"    - {e['text']} {e.get('note') or ''}".rstrip())
        if not parts:
            lines.append("  No part is held in the plan now; a part that fails the export's own check would be "
                         "written too, marked held.")
        lines.append("  They would go into the files with the ready parts, still marked held.")
        lines.append(f"  plan: {s.get('plan')}")
    elif r["kind"] == "footprint_edit":
        lines.append(f"Footprint edit, asked by your assistant ({r.get('tool') or 'MCP'}): "
                     f"{_edit_words(s.get('edit'), _edit_value(s))} for {s.get('part')}")
        lines.append("  Check it against the datasheet's drawing: the part is built with it and then waits for a "
                     "person's sign-off.")
        lines.append(f"  plan: {s.get('plan')}")
    elif r["kind"] == "install":
        lines.append(f"{s.get('what') or 'Write outside the workspace'}, asked by your assistant ({r.get('tool') or 'MCP'})")
        lines.append("  It writes these files outside the workspace, and no others:")
        lines += [f"    {w}" for w in s.get("writes") or []] or ["    (none)"]
        if s.get("removes"):
            lines.append("  It deletes:")
            lines += [f"    {w}" for w in s.get("removes")]
        lines += [f"  {a}" for a in s.get("also") or []]
        if s.get("left_out"):
            lines.append("  Left out:")
            lines += [f"    {x.get('name')}: {x.get('why')}" if isinstance(x, dict) else f"    {x}" for x in s["left_out"]]
    elif r["kind"] == "a365_push":
        lines.append(f"Publish {_n_parts(s['parts'])} to Altium 365, asked by your assistant ({r.get('tool') or 'MCP'})")
        lines.append(f"  Workspace: {s['workspace']}")
        words = dict(PUSH_WORDS)
        for a in [*words, *sorted({x["action"] for x in s["parts"]} - set(words))]:
            names = [x["name"] for x in s["parts"] if x["action"] == a]
            lines += [f"  {words.get(a, a)}", *(f"    {n}" for n in names)] if names else []
        if s.get("transition"):
            lines.append(f"  New revisions of parts already there are then moved to: {s['transition']}")
        lines.append("  Everyone who uses that workspace sees them. A released revision stays in its history.")
        if s.get("left_out"):
            lines.append("  Left out, nothing is sent for them:")
            lines += [f"    {x['name']}: {x['why']}" for x in s["left_out"]]
    elif r["kind"] == "bom_columns":
        new, now, by = s.get("columns") or {}, s.get("now") or {}, f"asked by your assistant ({r.get('tool') or 'MCP'}):"
        if new != now:
            lines.append(f"Change which BOM columns ecadlib reads ([bom.columns] in ecadlib.toml), {by}")
            lines += [f"  {k}: {_column_words(new.get(k))} (now {_column_words(now.get(k))})"
                      for k in sorted({*new, *now}) if new.get(k) != now.get(k)]
            lines.append("  A wrong column can release a wrong part: check the headers against your BOM. It holds for every "
                         "BOM of this workspace.")
        if s.get("defaults"):
            was, to = s["defaults"]
            lines.append(f"Write these values into every new part that has none ([parameters.defaults] in ecadlib.toml), {by}")
            lines += [f"  {k}: {_default_words(to.get(k))} (now {_default_words(was.get(k))})"
                      for k in sorted({*to, *was}) if to.get(k) != was.get(k)]
            lines.append("  Only say yes to what is true of every part: a rating or a tolerance is not.")
        if s.get("required"):
            was, to = s["required"]
            lines.append(f"Change the fields a part must have before it is released ([parameters] required in ecadlib.toml), {by}")
            lines += [f"  {', '.join(str(x) for x in to) or 'none'} (now {', '.join(str(x) for x in was) or 'none'})"]
    elif r["kind"] == "approve_part":
        lines.append(f"Sign-off, asked by your assistant ({r.get('tool') or 'MCP'}): {s.get('decision')} {s.get('part')}"
                     + (f" as {s['role']}" if s.get("role") else "") + (f", comment: {s['comment']}" if s.get("comment") else ""))
        lines.append(f"  plan: {s.get('plan')}")
    else:
        lines.append(f"A paid step, asked by your assistant ({r.get('tool') or 'MCP'}) for {s.get('what')}:")
        lines += [f"  {t}" for t in str(s.get("text") or "").splitlines() or [""]]
        lines += [f"  Parts: {', '.join(_names(s['names']))}"] if s.get("names") else []
    if stale:                                  # (S2) a yes would be refused: say so where the person reads
        lines.append(f"  {', '.join(stale)} {CHANGED}")
    return [plain(x) for line in lines for x in str(line).split("\n")]


def asks(r, who):
    """What "yes" does, in the question itself and built from the request's own fields (never from free text), so
    the person answers what is recorded whatever the lines above it show."""
    s = r.get("show") or {}
    if r["kind"] == "release_anyway":
        return f"release {plain(', '.join(_names(s.get('parts') or [])))} anyway, as {plain(who)}"
    if r["kind"] == "save_footprint":
        return f"save the footprint {plain(s.get('name'))} into the workspace library as {plain(who)}"
    if r["kind"] == "save_symbol":
        return f"save the symbol {plain(s.get('name'))} into the workspace library as {plain(who)}"
    if r["kind"] == "approve_part":
        d = str(s.get("decision"))
        d = {"approve": "APPROVE", "reject": "REJECT"}.get(d) or f"the decision {plain(d)!r}"
        return f"record {d} of {plain(s.get('part'))}" + (f" (role {plain(s['role'])})" if s.get("role") else "") + f" as {plain(who)}"
    if r["kind"] == "footprint_edit":
        return f"save the footprint edit ({_edit_words(s.get('edit'), _edit_value(s))}) for {plain(s.get('part'))} as {plain(who)}"
    if r["kind"] == "bom_columns":
        what = "settings" if s.get("defaults") or s.get("required") else "BOM columns"
        return f"allow {plain(r.get('tool') or 'save_rules')} to save these {what}, once"
    if r["kind"] == "a365_push":
        return f"allow altium365_push to publish these {_n_parts(s['parts'])} to {plain(s['workspace'])}, once"
    if r["kind"] == "install":
        n, m = len(s.get("writes") or []), len(s.get("removes") or [])
        return (f"allow {plain(r.get('tool') or 'the tool')} to make this change outside the workspace ({n} "
                f"file{'s' if n != 1 else ''} written" + (f", {m} deleted" if m else "") + "), once")
    if r["kind"] == "export_held":
        n = len(_names(s.get("parts") or []))
        return f"allow {plain(r.get('tool') or 'the export')} to write held parts out ({n} held now), once"
    tool = plain(r.get("tool") or "the paid step")
    if s.get("price_known"):
        return f"allow {tool} to spend up to {_money(s.get('approve_usd'))}, once"
    return f"allow {tool} to run once without a cost estimate"


def readable(ws_root, who=None):
    """The waiting requests that can be shown, each with its lines and what "yes" does: [(request, lines, asks)].
    A request file whose show holds values of another type than its kind has ("parts": 5, made by hand or by another
    program) is left out, as one of another shape is (pending): it must not stop the page, or `ecadlib confirm`,
    for every other request (review 2026-12-06, C7)."""
    out = []
    for r in pending(ws_root):
        try:
            out.append((r, describe(r, ws_root), asks(r, who if who is not None else "")))
        except Exception:                      # whatever the file holds: not a request anyone can answer
            continue
    return out


def shown(r, who, root=None):
    """A hash of exactly what the page shows of a request: its kind, key and show, the plain lines (describe: with
    the hold reasons as they are now) and what "yes" does (asks). The page gets it with the request and sends it
    back with the answer; grant refuses when the request file, or what it says of the plan, is another by then
    (review 2026-12-06, S1: the answer named only an id, so the file could be swapped under the button)."""
    what = [r.get("id"), r.get("kind"), r.get("tool"), r.get("key"), r.get("show"), describe(r, root), asks(r, who)]
    return hashlib.sha256(json.dumps(what, sort_keys=True, default=str).encode("utf-8")).hexdigest()


def _install_files(key):
    """The files an install request's key binds the grant to, as the page lists them: (writes, removes), sorted.
    kicad_install binds {path: sha256}; altium_dblib_sync binds names relative to its folder "to"."""
    w, rm = key.get("writes") or [], key.get("removes") or []
    w = list(w) if isinstance(w, (dict, list, tuple)) else [w]
    rm = list(rm) if isinstance(rm, (list, tuple)) else [rm]
    if key.get("to"):
        base = Path(str(key["to"]))
        w, rm = [str(base / str(x)) for x in w], [str(base / str(x)) for x in rm]
    return sorted(map(str, w)), sorted(map(str, rm))


def _says_one_thing(r):
    """A request's key (what a grant is bound to) and its show (what the person reads) name the same things: a file
    made by hand could show one tool, plan or amount and bind the grant to another. An install shows the files in
    place of its key's other fields: every file the key would write or delete must be one the page lists, and no
    other (the tool then runs only a change whose fresh dry run is that very key)."""
    s = r["show"]
    if r["kind"] == "install":
        w, rm = _install_files(r["key"])
        return (str(r["key"].get("tool") or "") == str(r.get("tool") or "") and isinstance(s.get("writes") or [], list)
                and isinstance(s.get("removes") or [], list) and w == sorted(map(str, s.get("writes") or []))
                and rm == sorted(map(str, s.get("removes") or [])))
    return all(_plain_json(v) == _plain_json(s[k] if k in s else r.get(k)) for k, v in r["key"].items())


def grant(ws_root, rid, user=None, reason="", log=print, seen=None, ws=None):
    """Carry out one request as the person: the release anyway (their reason is required), the sign-off, the save,
    or the grant of the quoted amount. Called only where a person answered: the local page, from a browser session
    (ui.server confirm_answer). seen: the hash of what the page showed them (shown), checked against the request as
    it is now; ws: the page's Workspace (for a save). -> {"id", "kind", "result"}; ValueError when it cannot be done."""
    from . import approvals as AP
    rid = _valid_id(rid)
    r = next((x for x in pending(ws_root) if x["id"] == rid), None) if rid else None
    if not r:
        raise ValueError(f"no request {rid or ''} is waiting in {ws_root} (it was answered, or is older than a day): "
                         "`ecadlib confirm` lists the ones that are")
    root = Path(ws_root).resolve()
    try:                                       # what cannot be shown was never read by anyone: not carried out
        now = shown(r, user or AP.identity(None, cwd=ws_root), root)
    except Exception:
        raise ValueError(f"request {r['id']} cannot be read (its file is not one ecadlib wrote): not carried out") from None
    if seen is not None and not hmac.compare_digest(str(seen), now):
        raise ValueError(f"request {r['id']} is not what the page showed you any more (it, or the part it is about, "
                         "changed): look at it again, then answer")
    s = r["show"]
    # a request file is not trusted (anything that writes into the workspace can make one): the grant is bound to
    # this workspace and to the digest of the request's own kind and key, never to what the file says they are
    r = dict(r, digest=_digest(r["kind"], r["key"]), workspace=str(root))
    if not _says_one_thing(r):
        raise ValueError(f"request {r['id']} shows one thing and asks for another: not carried out")
    if r["kind"] in PLAN_KINDS:                # and its plan must be this workspace's
        plan = Path(str(s.get("plan") or "")).resolve()
        if root not in plan.parents or not plan.is_file():
            raise ValueError(f"request {r['id']} names a plan that is not in {ws_root}: not carried out")
    stale = changed(r)
    if stale:                                  # (S2) the part was rebuilt after the question: the yes is for the old one
        _drop(ws_root, r["id"])
        raise ValueError(f"not carried out: {', '.join(stale)} changed since this was asked (the part was built "
                         "again, or is no longer in the plan). The request is dropped: have your assistant ask again")
    if r["kind"] == "release_anyway":
        from . import review_cli as RV
        reason = " ".join(str(reason or "").split())
        if not reason:
            raise ValueError("not released: a release anyway needs your reason")
        plan, result = Path(s["plan"]), {}
        names = {i["name"]: i.get("status") for i in json.loads(plan.read_text(encoding="utf-8"))}
        for n in _names(s["parts"]):
            if names.get(n) != "held":
                result[n] = names.get(n) or "not in the plan"
                continue
            it = RV.release_anyway(plan, n, user, reason, via="ecadlib confirm (asked over MCP)")
            result[n] = it.get("status")
            log(f"  {n}: {'released anyway' if it.get('status') != 'held' else 'still held: ' + '; '.join(it.get('hold_reasons') or [])}")
    elif r["kind"] == "approve_part":
        if s.get("decision") not in ("approve", "reject"):
            raise ValueError(f"request {r['id']}: the decision is approve or reject")
        # each value in one word with its option (review 2026-12-06, S5): a comment, role or part that starts with
        # "--" is then that option's value, never read as an option; argparse's own exit becomes an answer
        argv = ["--part=" + str(s["part"]), "--comment=" + str(s.get("comment") or "")]
        argv += ["--user=" + str(user)] if user else []
        argv += ["--role=" + str(s["role"])] if s.get("role") else []
        argv += ["--", str(s["plan"]), s["decision"]]
        try:
            result = {"exit": AP.main(argv)}
        except SystemExit as e:
            raise ValueError(f"not recorded: {e.code if isinstance(e.code, str) else 'the sign-off was refused'}") from None
    elif r["kind"] in ("save_footprint", "save_symbol"):
        result = _save(ws, root, r, AP.identity(user, cwd=ws_root), log)
    elif r["kind"] == "footprint_edit":
        from . import fp_edit as FE
        v, said = s.get("value"), _edit_words(s["edit"], _edit_value(s))
        FE.edit(s["plan"], s["part"], s["edit"], pairs=v if s["edit"] == "rename" else None,
                groups=v if s["edit"] == "same-net" else None, mm=v if s["edit"] == "hole" else None,
                by=AP.identity(user, cwd=ws_root), read_as=s.get("read_as"), renamed=s.get("renamed") or {})
        result = {"part": s["part"], "saved": said}
        log(f"  saved: ask your assistant to run the librarian on {s['part']} again to build it")
    elif r["kind"] in ("export_held", "install", "bom_columns", "a365_push"):   # a grant the tool checks against its own dry run again
        g = {"id": r["id"], "kind": r["kind"], "digest": r["digest"], "workspace": r["workspace"],
             "by": AP.identity(user, cwd=ws_root), "at": _now().isoformat(timespec="seconds"), "used_at": None}
        _write(grants_dir() / f"{r['id']}.json", g)
        result = {"by": g["by"], "valid_until": (_now() + datetime.timedelta(seconds=VALID_S)).isoformat(timespec="seconds")}
        log(f"  allowed once, for a day: ask your assistant to call {r.get('tool') or 'the tool'} again")
    else:
        usd = s.get("approve_usd")
        g = _grant_spend(r, AP.identity(user, cwd=ws_root), usd)
        result = {"approved_usd": usd, "valid_until": (_now() + datetime.timedelta(seconds=VALID_S)).isoformat(timespec="seconds"),
                  "by": g["by"]}
        log(f"  granted once, for a day: ask your assistant to call {r.get('tool') or 'the tool'} again")
    _answered(ws_root, r["id"])
    return {"id": r["id"], "kind": r["kind"], "result": result}


def _save(ws, root, r, who, log):
    """The person's yes to a footprint or symbol an assistant asked to save (M1): written by the workspace's own
    save, from the request's key; what it would build must still be what the request showed."""
    k = r["key"]
    if ws is None:
        from .app import Workspace
        ws = Workspace(root)
    try:
        if r["kind"] == "save_footprint":
            # the name and the trusted-name check again (code review of the 2026-12-06 fixes: only the MCP call made
            # them, so a request file made by hand saved a footprint named as a KiCad or standard-table land)
            name = ws.footprint_name(k["spec"])["name"]
            if name != str(k.get("name")):
                raise ValueError(f"request {r['id']} would save the footprint under another name ({plain(name)}) "
                                 "than the one it shows: not saved")
            trusted = ws.trusted_footprint(name)
            if trusted:
                raise ValueError(f"not saved: {trusted} already has a footprint named {plain(name)}, and a workspace "
                                 "footprint of that name would be used in its place for every BOM. A footprint that "
                                 "must replace a library one is saved by you, in the footprint generator of the "
                                 "ecadlib page")
            now, was = ws.footprint_facts(k["spec"], k.get("density") or None), r["show"].get("facts") or {}
            if not isinstance(was, dict) or any(_plain_json(now.get(x)) != _plain_json(was.get(x)) for x in ("pads", "pitch", "span", "body", "type", "exposed_pad", "pad_list")):
                raise ValueError(f"request {r['id']} would not build the footprint it shows: not saved")
            res = ws.approve_footprint(k["spec"], k.get("density") or None, bool(k.get("overwrite")))
            out = {"name": res["name"], "files": res["files"], "warnings": res["warnings"], "by": who}
        else:
            pins, was = k["pins"], r["show"].get("facts")
            if not isinstance(pins, list) or not all(isinstance(p, dict) for p in pins):   # (a file's path is read
                raise ValueError(f"request {r['id']} names no pins: not saved")             # when asked, never here)
            now = ws.preview_symbol(pins, str(k["name"]), k.get("split"), k.get("stack"), False, False)
            if not isinstance(was, dict) or any(_plain_json(now.get(x)) != _plain_json(was.get(x)) for x in ("pins", "parts")):
                raise ValueError(f"request {r['id']} would not build the symbol it shows: not saved")
            res = ws.preview_symbol(pins, str(k["name"]), k.get("split"), k.get("stack"), True, bool(k.get("overwrite")))
            out = {"name": res["name"], "files": [res["file"]], "by": who}
    except FileExistsError as e:
        raise ValueError(f"not saved: {e}") from None
    except (KeyError, TypeError) as e:
        raise ValueError(f"request {r['id']} cannot be read ({type(e).__name__}): not saved") from None
    log(f"  saved {out['files'][0]}")
    return out


def refuse(ws_root, rid):
    """The person said no on the page: the request is dropped (asked again, it gets a new id). -> what was done."""
    rid = _valid_id(rid)
    r = next((x for x in pending(ws_root) if x["id"] == rid), None) if rid else None
    if not r:
        raise ValueError(f"no request {rid or ''} is waiting in {ws_root} (it was answered, or is older than a day)")
    _answered(ws_root, r["id"])
    return {"id": r["id"], "kind": r["kind"], "result": "refused"}


def open_page(ws_root, port=8765, opener=None, say=print):
    """Say where the person answers: on the page ecadlib opened itself (its window's Open ecadlib, or `ecadlib start`).
    No link is opened or printed from here: a link a program asks for answers nothing (ui.access: a program's
    session), and one handed to $BROWSER could be read by whatever holds this terminal (code review 2026-12-01).
    -> False (nothing opened)."""
    from .ui import access as AC
    try:
        there = json.loads(AC.run_file(port).read_text(encoding="utf-8")).get("workspace") or ""
    except (OSError, ValueError, AttributeError):
        there = ""
    if AC.key_for(port) and there and Path(there).resolve() != Path(ws_root).resolve():
        say(f"The ecadlib page on port {port} runs in another workspace ({there}). Move it to this one on its setup "
            f"page, or start another: `ecadlib start --workspace {_shell(ws_root)} --port {port + 1}`. Then answer "
            "under Waiting for your answer.")
    elif AC.key_for(port):
        say("Answer it on the ecadlib page: press Open ecadlib in the small ecadlib window, then see Waiting for your "
            "answer at the top.")
    else:
        say(f"Answer it on the ecadlib page: ask your assistant to call open_ecadlib_page, or run `ecadlib start "
            f"--workspace {_shell(ws_root)}`, then see Waiting for your answer at the top.")
    return False


def _shell(p):
    from .cliutil import shell_word
    return shell_word(str(Path(p).resolve()))


def main(argv=None, opener=None):
    ap = argparse.ArgumentParser(prog="ecadlib confirm", description="answer what your assistant asked for over MCP and "
                                 "only you can grant: a release anyway, a sign-off, a paid run")
    ap.add_argument("id", nargs="?", help="the request (the assistant names it); none: list what is waiting")
    ap.add_argument("--workspace", default=os.environ.get("ECADLIB_WORKSPACE") or "ecadlib_workspace")
    ap.add_argument("--port", type=int, default=8765, help="the port the ecadlib page runs on (default 8765)")
    ap.add_argument("--user", help=argparse.SUPPRESS)     # (answered on the page now, which records who you are)
    a = ap.parse_args(argv)
    ws = Path(a.workspace)
    waiting = readable(ws)                     # (a request that cannot be shown is left out: C7)
    if not a.id:
        if not waiting:
            print(f"Nothing is waiting for your answer in {ws}.")
            return 0
        for r, lines, _ in waiting:
            print(f"{r['id']}  (asked {r['asked_at']})")
            for line in lines:
                print(f"  {line}")
            print(f"  to answer: on the ecadlib page (Waiting for your answer); `{how(ws, r)}` shows it")
        return 0
    rid = _valid_id(a.id)
    r, lines = next(((x, ls) for x, ls, _ in waiting if x["id"] == rid), (None, None))
    if not r:
        print(f"ecadlib confirm: no request {a.id} is waiting in {ws} (it was answered, or is older than a day); "
              "`ecadlib confirm` lists the ones that are", file=sys.stderr)
        return 2
    # decision 2026-12-01 (review 2026-11-25 X1): no answer is taken here. A terminal is no proof of a person (an
    # assistant with a shell runs this under `script` and types yes), so the answer is given on the local page
    for line in lines:
        print(line)
    open_page(ws, a.port, opener=opener)
    return 0


def _money(v):
    from .ai_cost import money
    return money(v) if isinstance(v, (int, float)) else "?"


if __name__ == "__main__":
    sys.exit(main())
