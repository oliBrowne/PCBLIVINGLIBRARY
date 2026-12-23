"""Bring your own model: which provider, model, endpoint and key every AI feature uses.

Three providers:
  anthropic          Claude through the Messages API (datasheet.Client, unchanged: PDF document blocks, structured
                     outputs, Message Batches, prompt caching, server-side refusal fallback). The default.
  bedrock            the same Claude requests through Amazon Bedrock, signed with your AWS credentials instead of an
                     Anthropic key ([ai] region, else AWS_REGION; ecadlib.llm.bedrock). No Message Batches.
  openai-compatible  any /v1/chat/completions server: OpenAI, OpenRouter, Google's OpenAI-compatible Gemini endpoint,
                     and local servers (Ollama, LM Studio, vLLM, llama.cpp). base_url + the NAME of the env var holding
                     the key; a local server needs no key. ecadlib.llm.openai_compat translates our Messages-shaped
                     requests and answers, so everything after the call (checks, cache, cost ledger) is shared.

Settings (ecadlib.toml), all optional - with no [ai] table everything is read by Claude Sonnet 5.6:

    [ai]
    provider = "anthropic"        # anthropic | bedrock | openai-compatible | a preset: openai, openrouter, gemini, ollama,
                                  #   lmstudio, vllm, llamacpp (preset = openai-compatible + its usual base_url / key var)
    model = ""                    # "" = [datasheet] model (claude-sonnet-5-6)
    base_url = ""                 # openai-compatible only; "" = the preset's
    api_key_env = ""              # NAME of the env var with the key ("" = the preset's; none for local servers)
    assist = "auto"               # guide rails: auto (by the model's tier) | off | full   (ecadlib.llm.rails)
    feedback_retry = true         # one retry that feeds datasheet's exact check errors back (every model, Claude too)
    detect = true                 # ask an openai-compatible server what the model can do (context, vision, price)
    temperature = "auto"          # auto | off | 0..2: temperature 0 + seed where the model takes them (llm.sampling)
    region = ""                   # bedrock only: the AWS region ("" = AWS_REGION / AWS_DEFAULT_REGION)
    paid_reads = true             # false (the setup's "No AI for now"): nothing is sent to a model that costs money,
                                  #   whatever key is stored; a local server and your own assistant still read
    [ai.profiles."qwen2.5:7b"]    # override what ecadlib assumes about a model (ecadlib.llm.profiles)
    tier = "small"                # frontier | mid | small
    [ai.endpoints.local]          # named endpoints for a mixed ladder: [datasheet] ladder = ["local:qwen2.5:7b",
    provider = "ollama"           #   "claude-opus-5-5"] tries the local model first and escalates to Claude

[datasheet] and [agent.proof] may set provider / base_url / api_key_env / model / assist of their own; empty = [ai].
Keys are read from ecadlib's own key store (`ecadlib keys set`, the setup page), else an environment variable of the
name given; ecadlib never puts a key into the environment or writes it anywhere else. Nothing here phones home: no telemetry,
no hosted service of this project; requests go only to the endpoint you configure."""
import ipaddress, os, re
from urllib.parse import urlparse
from .. import keyhosts as KH, userconfig as UC

# preset name -> (base_url, key env var name); every preset is an openai-compatible endpoint
PRESETS = {"openai": ("https://api.openai.com/v1", "OPENAI_API_KEY"),
           "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
           "gemini": ("https://generativelanguage.googleapis.com/v1beta/openai", "GEMINI_API_KEY"),
           "ollama": ("http://localhost:11434/v1", ""),
           "lmstudio": ("http://localhost:1234/v1", ""),
           "vllm": ("http://localhost:8000/v1", ""),
           "llamacpp": ("http://localhost:8080/v1", "")}
ASSIST = ("auto", "off", "full")
ANTHROPIC_MODEL = "claude-sonnet-5-6"                   # = datasheet.MODEL
ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
DEFAULTS = {"provider": "anthropic", "model": "", "base_url": "", "api_key_env": "", "assist": "auto",
            "feedback_retry": True, "detect": True, "profiles": {}, "endpoints": {}, "temperature": "auto",
            "region": "", "paid_reads": True}
SECTION_KEYS = ("provider", "base_url", "assist")       # added to [datasheet] and [agent.proof] (empty = [ai])
MODEL_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,199}")
ENV_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
ENDPOINT_KEYS = ("provider", "base_url", "api_key_env", "assist")
NO_KEY = "no-key-needed"                                # a local endpoint: there is no key to send
PAID_OFF = ("paid AI reads are switched off (\"No AI\" on the setup page, or [ai] paid_reads = false in ecadlib.toml): pick a "
            "model on the setup page (`ecadlib setup`), or set paid_reads = true, to switch them on; free, with no key: "
            "`ecadlib librarian BOM --read-with-assistant` hands each read to an AI assistant you already use")


class AIConfigError(ValueError):
    pass


def _P(preset):
    """(base_url, key env name) of a preset; bedrock has neither (its URL comes from the region, it signs with AWS)."""
    return ("", "") if preset == "bedrock" else PRESETS[preset]


def is_local(url):
    """localhost, loopback, private and link-local addresses, *.local / *.lan hosts: a server on your own network."""
    host = (urlparse(url or "").hostname or "").lower()
    if not host:
        return False
    if host in ("localhost", "host.docker.internal") or host.endswith((".local", ".lan", ".internal", ".localhost")):
        return True
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return False
    return ip.is_loopback or ip.is_private or ip.is_link_local


def _ai(rules):
    got = (rules or {}).get("ai") if isinstance(rules, dict) else None
    return {**DEFAULTS, **{k: v for k, v in (got or {}).items() if k in DEFAULTS}}


def paid_off(rules):
    """[ai] paid_reads = false: no key is taken for a model that costs money (key_for, datasheet.require_key), so no
    paid request can start, whatever starts it. A setting of its own: leaving datasheet out of [sources] order, as the
    setup's "no" did before, also switched off the free reads (audit 2026-12-21, U4)."""
    return isinstance(rules, dict) and _ai(rules)["paid_reads"] is False


def _section(rules, section):
    r = rules if isinstance(rules, dict) else {}
    if section == "proof":
        return ((r.get("agent") or {}).get("proof") or {})
    return r.get(section) or {}


def _norm_provider(p):
    """-> (provider, preset or None)."""
    p = (p or "anthropic").strip().lower()
    if p in PRESETS:
        return "openai-compatible", p
    if p in ("openai-compatible", "openai_compatible", "openai-compat"):
        return "openai-compatible", None
    if p == "anthropic":
        return "anthropic", None
    if p in ("bedrock", "aws-bedrock", "amazon-bedrock"):
        return "anthropic", "bedrock"                 # Claude's own requests, sent through Bedrock (llm.bedrock)
    raise AIConfigError(f"provider {p!r}: use anthropic, bedrock, openai-compatible or one of {', '.join(PRESETS)}")


def split_ref(ref, rules=None):
    """'local:qwen2.5:7b' -> ('local', 'qwen2.5:7b') when [ai.endpoints.local] exists, else (None, ref)."""
    eps = _ai(rules).get("endpoints") or {}
    head, sep, rest = str(ref or "").partition(":")
    if sep and head in eps and rest:
        return head, rest
    return None, ref


def same_server(a, b):
    """True when two resolved endpoints ({provider, base_url}, as endpoint() returns) are the same server: the same
    provider and the same base_url (trailing "/" and case aside). A key name set for one is sent only to the same
    one (R-FX16-1, R-FX16-3); None (an endpoint that does not resolve) is never the same. A provider is compared by
    its wire protocol: "openai", a preset, speaks openai-compatible, so openai and openai-compatible at the same
    base_url are one server (R-FX19-5)."""
    if not a or not b:
        return False

    def wire(p):
        try:
            return _norm_provider(p)[0]
        except AIConfigError:
            return str(p or "").strip().lower()
    return wire(a.get("provider")) == wire(b.get("provider")) and \
        (a.get("base_url") or "").rstrip("/").lower() == (b.get("base_url") or "").rstrip("/").lower()


def _same_endpoint(ai, provider, base):
    """True when a section resolved to (provider, base) talks to [ai]'s own provider, so [ai] api_key_env is its key:
    the same provider and, for openai-compatible, the same server."""
    try:
        ai_provider, ai_preset = _norm_provider(ai["provider"])
    except AIConfigError:
        return False
    if provider != ai_provider:
        return False
    if provider == "anthropic":
        return True
    ai_base = ai["base_url"] or (_P(ai_preset)[0] if ai_preset else "")
    return same_server({"provider": provider, "base_url": ai_base}, {"provider": provider, "base_url": base})


def _own_server(sec):
    """The {provider, base_url} a section's own provider and base_url (or its preset's default) name, or None."""
    try:
        provider, preset = _norm_provider(sec.get("provider"))
    except AIConfigError:
        return None
    return {"provider": provider, "base_url": sec.get("base_url") or (_P(preset)[0] if preset else "")}


def server_of(rules, section="datasheet"):
    """The resolved {provider, base_url} of a section (whatever its model), or None when it does not resolve."""
    try:
        return endpoint(rules, section, model="-")
    except AIConfigError:
        return None


def endpoint(rules=None, section="datasheet", model=None):
    """Where a request for `section` goes: {provider, preset, base_url, key_env, model, ref, name, local, assist,
    feedback_retry, detect}. `model` (an explicit --model or a ladder rung) may name an endpoint: 'local:qwen2.5:7b'.
    With no [ai] table and no section overrides this is Anthropic + [datasheet] model + [datasheet] api_key_env."""
    ai, sec = _ai(rules), _section(rules, section)
    ds = _section(rules, "datasheet")
    ds_key_server = None                                  # [agent.proof] inherits [datasheet]'s key name: its server
    if section == "proof" and not sec.get("api_key_env") and ds.get("api_key_env"):
        ds_key_server = server_of(rules, "datasheet") or {}
    if section == "proof":                                # [agent.proof] empty = [datasheet] (as before)
        # [datasheet]'s provider as resolved: its own, else [ai]'s (default anthropic), not "" as written (R-FX13-7)
        if sec.get("provider") and str(sec["provider"]).strip().lower() != \
                str(ds.get("provider") or ai["provider"] or "anthropic").strip().lower() and \
                not same_server(_own_server(sec), server_of(rules, "datasheet")):
            # its own provider: [datasheet]'s server and key name belong to another provider (R-LE-1), unless it is
            # the same server written another way (openai-compatible at api.openai.com for openai, R-FX19-5)
            ds = {k: v for k, v in ds.items() if k not in ("base_url", "api_key_env")}
        sec = {k: sec.get(k) or ds.get(k) for k in set(sec) | set(ds) | {"provider", "base_url", "assist", "model",
                                                                         "api_key_env"}}
    name, mref = split_ref(model, rules) if model else (None, None)
    if name:
        ep_cfg = ai["endpoints"][name] or {}
        provider, preset = _norm_provider(ep_cfg.get("provider") or "openai-compatible")
        base = ep_cfg.get("base_url") or (_P(preset)[0] if preset else "")
        key_env = ep_cfg.get("api_key_env") or (_P(preset)[1] if preset else "")
        assist = ep_cfg.get("assist") or sec.get("assist") or ai["assist"]
    else:
        provider, preset = _norm_provider(sec.get("provider") or ai["provider"])
        own_provider = bool(sec.get("provider"))
        base = sec.get("base_url") or ("" if own_provider and sec.get("provider") != ai["provider"] else ai["base_url"]) \
            or (_P(preset)[0] if preset else "")
        sk = sec.get("api_key_env") or ""
        if sk and ds_key_server is not None and not same_server(ds_key_server, {"provider": provider, "base_url": base}):
            sk = ""                                       # [datasheet]'s key name belongs to its server, not the proof's (R-FX16-3)
        if sk == ANTHROPIC_KEY and (provider != "anthropic" or ai["api_key_env"]):
            sk = ""                                       # [datasheet]'s default key name: [ai] api_key_env / the endpoint's decide
        # [ai] api_key_env names the key of [ai]'s provider: a section on another provider (or, openai-compatible,
        # another server) never inherits it, or e.g. the OpenAI key went to openrouter.ai as a Bearer header (R-LE-1).
        # It takes its own preset's key variable instead; key_for() then refuses when that one is not set.
        ai_key = ai["api_key_env"] if _same_endpoint(ai, provider, base) else ""
        key_env = sk or ai_key or (_P(preset)[1] if preset else "") or \
            (ANTHROPIC_KEY if provider == "anthropic" else "")
        assist = sec.get("assist") or ai["assist"]
        mref = model
    if not mref:
        sm = sec.get("model") or ""
        from ..datasheet import EARLIER_MODELS
        # [datasheet] model at its default, or at the default of an earlier ecadlib (settings files name it): [ai] model
        # decides. The new default written in the file by the person is their choice, as it was before it was the default;
        # but never for another provider (a copy of `ecadlib rules show` names every setting): it would refuse the name
        named = isinstance(rules, dict) and "datasheet.model" in (rules.get("_set") or ())
        if section in ("datasheet", "proof") and (ai["model"] or provider != "anthropic") and \
                (sm in EARLIER_MODELS or sm == ANTHROPIC_MODEL and (not named or provider != "anthropic")):
            sm = ""
        mref = sm or ai["model"] or (ANTHROPIC_MODEL if provider == "anthropic" else "")
    if not mref:
        raise AIConfigError(f"no model set for provider {preset or provider}: set [ai] model (e.g. \"qwen2.5:7b\" for "
                            "Ollama, \"gpt-6.2-sol\" for OpenAI)")
    if provider == "openai-compatible" and not base:
        raise AIConfigError("provider openai-compatible needs [ai] base_url (e.g. http://localhost:11434/v1)")
    if assist not in ASSIST:
        raise AIConfigError(f"assist = {assist!r}: use auto, off or full")
    ref = f"{name}:{mref}" if name else mref
    if preset == "bedrock":
        base, key_env = "", ""                        # signed with AWS credentials: no URL, no key to name
    off = paid_off(rules) and not is_local(base)      # (and its server is not asked what the model can do either)
    return {"provider": provider, "preset": preset, "base_url": base.rstrip("/") if base else "", "key_env": key_env,
            "region": ai["region"] if preset == "bedrock" else "",
            "model": mref, "ref": ref, "name": name or (preset or provider), "local": is_local(base),
            "assist": assist, "feedback_retry": bool(ai["feedback_retry"]), "detect": bool(ai["detect"]) and not off,
            "paid_off": off}


def key_for(ep, explicit=None, environ=None):
    """The key for an endpoint (userconfig.secret: stored for this user, else the environment). Anthropic: explicit,
    the named key, then ANTHROPIC_API_KEY (as datasheet.require_key always did). A local endpoint needs none (NO_KEY). Otherwise None."""
    env = os.environ if environ is None else environ
    if ep.get("paid_off"):                            # [ai] paid_reads = false: not even a key given by hand
        return None
    if ep.get("preset") == "bedrock":                 # no secret: a marker naming the region (llm.bedrock)
        from . import bedrock as BR
        try:
            region = BR.region_of(ep.get("region"), env)
            BR.credentials(env)                       # there are AWS credentials to sign with (never returned here)
            return BR.key_for(region)
        except BR.BedrockError:
            return None
    if explicit:
        return explicit
    # review 2026-11-23 (2.2): the key name and the server both come from a rules file, which may merely sit in the
    # folder the command runs in; a key goes only to the service it is for, or to a host this user allowed (keyhosts)
    named = ep.get("key_env") if ep.get("key_env") and KH.ok(ep["key_env"], key_host(ep), env) else None
    k = UC.secret(named, env) if named else None
    if ep["provider"] == "anthropic":
        return k or UC.secret(ANTHROPIC_KEY, env)
    if k:
        return k
    if ep.get("key_env") and not named:
        return None                                   # a key was named for a server it may not go to: stop, say so
    return NO_KEY if ep["local"] or not ep.get("key_env") else None   # no key named: the server takes none


def key_host(ep):
    """The server a key for this endpoint is sent to: Claude's API, else the endpoint's base_url."""
    return KH.ANTHROPIC if ep.get("provider") == "anthropic" else ep.get("base_url") or ""


def key_refused(ep, environ=None):
    """Why the key this endpoint names is not sent to its server (one plain message naming both), or None. Claude's
    own endpoint is never refused: a name that belongs to another service is skipped for ANTHROPIC_API_KEY."""
    if ep.get("paid_off"):
        return PAID_OFF
    if ep.get("preset") == "bedrock" or ep.get("provider") == "anthropic" or not ep.get("key_env"):
        return None
    return None if KH.ok(ep["key_env"], key_host(ep), environ) else KH.refusal(ep["key_env"], key_host(ep))


def host_text(ep):
    """Where a request (the key and the datasheet pages) goes, for the cost dialogs: "api.anthropic.com",
    "localhost (this computer)", "Amazon Bedrock (us-east-1)". Claude: ANTHROPIC_BASE_URL's host when that is set."""
    if ep.get("preset") == "bedrock":
        return "Amazon Bedrock" + (f" ({ep['region']})" if ep.get("region") else "")
    host = KH.host_of(os.environ.get("ANTHROPIC_BASE_URL") or KH.ANTHROPIC) if ep.get("provider") == "anthropic" \
        else KH.host_of(ep.get("base_url"))
    if not host:
        return ""
    return host + (" (this computer)" if KH.this_computer(host) else " (your network)" if is_local("//" + host) else "")


def needs_key_message(ep):
    if ep.get("paid_off"):
        return PAID_OFF
    if ep.get("preset") == "bedrock":
        return ("Bedrock needs an AWS region: set [ai] region (e.g. \"us-east-1\") or AWS_REGION, and AWS credentials "
                "(AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY, or an AWS CLI profile with botocore installed)")
    if ep["provider"] == "anthropic":
        name = ep["key_env"] if KH.ok(ep["key_env"], KH.ANTHROPIC) else ANTHROPIC_KEY   # another service's key: not asked for
        return (f"{name} is not set: add your Claude API key on the setup page (`ecadlib setup`) or with "
                f"`ecadlib keys set {name}`")
    why = key_refused(ep)
    if why:                                           # review 2026-11-23 (2.2): the key is there, the server is not its own
        return why[0].upper() + why[1:]
    name = ep['key_env'] or '[ai] api_key_env'
    return (f"{name} is not set: add the key for {ep['base_url']} on the setup page (`ecadlib setup`) or with "
            f"`ecadlib keys set {name}` (or point [ai] base_url at a local server, which needs none)")


# ---------------------------------------------------------------- model registry (prices / profiles of models in use)
_REG = {}


def register(ref, ep, prof):
    _REG[ref] = {"endpoint": ep, "profile": prof}


def price(ref):
    """(input, output) $ per MTok for a model in use, or None when unknown. Claude: datasheet.PRICES. A local
    endpoint: (0, 0), unless [ai.profiles] sets price_in and price_out (a paid gateway on your network). Others: what
    the profile says (rules override, or detected from OpenRouter's /models)."""
    from .. import datasheet as D
    if ref in D.PRICES:
        return D.PRICES[ref]
    r = _REG.get(ref)
    if not r:
        return None
    p = r["profile"]
    if r["endpoint"]["local"] and not p.get("price_set"):   # local = on your network, not free: [ai.profiles] wins
        return (0.0, 0.0)
    if p.get("price_in") is not None and p.get("price_out") is not None:
        try:
            got = (float(p["price_in"]), float(p["price_out"]))
        except (TypeError, ValueError):
            return None
        # nan / inf / negative (a detected or hand-written price): unknown, so a cost cap refuses instead of passing
        return got if all(0 <= x < float("inf") for x in got) else None
    return None


# ---------------------------------------------------------------- rules validation (called from rules.validate)
def validate(where, raw_ai, sections, err):
    """[ai], [ai.profiles.*], [ai.endpoints.*] and the provider keys of [datasheet] / [agent.proof]."""
    from . import profiles as PR
    ai = raw_ai or {}
    if not isinstance(ai, dict):
        err(where, "[ai]", "must be a table")
    for k, v in ai.items():
        if k not in DEFAULTS:
            err(where, f"ai.{k}", f"is not a known key; known in [ai]: {', '.join(DEFAULTS)}")
        if k == "temperature":
            from .sampling import check
            if check(v):
                err(where, "ai.temperature", check(v))
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool):
            if not isinstance(v, bool):
                err(where, f"ai.{k}", "must be true or false")
        elif isinstance(d, dict):
            if not isinstance(v, dict) or not all(isinstance(x, dict) for x in v.values()):
                err(where, f"ai.{k}", f"must be tables: [ai.{k}.\"name\"] key = value")
        elif not isinstance(v, str):
            err(where, f"ai.{k}", "must be text")
    for label, d in [("ai", ai)] + list(sections):
        if not isinstance(d, dict):
            continue
        if d.get("provider"):
            try:
                _norm_provider(d["provider"])
            except AIConfigError as e:
                err(where, f"{label}.provider", f"= {d['provider']!r}: {e}")
        if d.get("assist") and d["assist"] not in ASSIST:
            err(where, f"{label}.assist", f"= {d['assist']!r}: must be auto (by the model's tier), off or full")
        if d.get("base_url") and not re.fullmatch(r"https?://[^\s]+", str(d["base_url"])):
            err(where, f"{label}.base_url", "must be an http(s):// URL such as http://localhost:11434/v1")
        elif d.get("base_url") and not KH.host_of(d["base_url"]):
            err(where, f"{label}.base_url", "is written so that its server cannot be read for certain (a backslash, a "
                                            "blank, or a user@ part): write it plainly, https://host/path")
        if d.get("base_url") and str(d["base_url"]).startswith("http://") and not is_local(d["base_url"]):
            err(where, f"{label}.base_url", "plain http:// is only allowed for a server on this machine or your own "
                                            "network (the key would travel unencrypted); use https://")
        if d.get("api_key_env") and not ENV_RE.fullmatch(str(d["api_key_env"])):
            err(where, f"{label}.api_key_env", "must be the NAME of an environment variable (never the key itself)")
        if d.get("model") and not MODEL_RE.fullmatch(str(d["model"])):
            err(where, f"{label}.model", f"= {d['model']!r}: must be a model id such as claude-opus-5-5 or qwen2.5:7b")
    for n, ep in (ai.get("endpoints") or {}).items():
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", n):
            err(where, f"ai.endpoints.{n}", "endpoint names are letters, digits, _ and - (used as name:model in a ladder)")
        for k, v in ep.items():
            if k not in ENDPOINT_KEYS:
                err(where, f"ai.endpoints.{n}.{k}", f"is not a known key; known: {', '.join(ENDPOINT_KEYS)}")
            if not isinstance(v, str):
                err(where, f"ai.endpoints.{n}.{k}", "must be text")
        validate(where, None, [(f"ai.endpoints.{n}", ep)], err) if ep else None
        try:
            p, preset = _norm_provider(ep.get("provider") or "openai-compatible")
        except AIConfigError:
            continue
        if p == "openai-compatible" and not ep.get("base_url") and not preset:
            err(where, f"ai.endpoints.{n}.base_url", "is needed for an openai-compatible endpoint without a preset")
    for m, prof in (ai.get("profiles") or {}).items():
        for k, v in prof.items():
            msg = PR.check_field(k, v)
            if msg:
                err(where, f"ai.profiles.{m}.{k}", msg)
