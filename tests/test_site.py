"""The landing page (site/): checks a browser test would miss on Chromium alone."""
import json
import re
from html.parser import HTMLParser
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


def test_svg_stroke_widths_are_plain_numbers():
    """Oliver saw SOT-23 silk drawn as 1 mm slabs over the pads (17 Oct): stroke-width: calc(var(--sw) * 1.2) is a
    unitless calc(), which Chromium takes but Safari and Firefox drop, falling back to 1 user unit = 1 mm. Every
    stroke-width in the footprint player must be a plain number, a length or a var() of one."""
    css = (SITE / "site.css").read_text()
    bad = [m.group(0) for m in re.finditer(r"stroke-width:\s*calc\([^;]*\)", css)]
    assert not bad, bad
    js = (SITE / "site.js").read_text()
    used = set(re.findall(r"var\((--sw[\w-]*)\)", css))
    assert used and all(f'"{v}"' in js for v in used), used          # each one is set from site.js


def test_hero_data_matches_the_generators():
    """The hero shows ecadlib's own TLC5951DAP footprint and symbol: site/hero-data.js must be what the generators make
    today, so a generator change can't leave the landing page drawing an old part."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site_hero", SITE.parent / "scripts" / "build_site_hero.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    have = (SITE / "hero-data.js").read_text(encoding="utf-8").replace("\r\n", "\n")
    assert have == mod.text(), "site/hero-data.js is stale: run python3 scripts/build_site_hero.py"


def test_footprint_data_matches_the_generator():
    """The footprint player draws site/footprints.json, made by ecadlib's own land pattern generator: it must be what
    the generator makes today (SOT-223 kept an old pin count for weeks)."""
    import importlib.util
    spec = importlib.util.spec_from_file_location("build_site_footprints", SITE.parent / "scripts" / "build_site_footprints.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    have = json.loads((SITE / "footprints.json").read_text(encoding="utf-8"))
    assert have == json.loads(json.dumps([mod.one(n) for n in mod.SPECS])), \
        "site/footprints.json is stale: run python3 scripts/build_site_footprints.py"


def test_hero_never_meets_the_site_stylesheet():
    """The hero sits inside a page styled by site.css, which already has .panel, .layer, .pin, --ink (a registered
    number) and more. Every class, id and custom property the hero owns carries the xh- prefix, so neither side can
    restyle the other."""
    css = re.sub(r"/\*.*?\*/", "", (SITE / "hero.css").read_text(), flags=re.S)
    own = re.sub(r"\.nav\.xh-over\s*\{[^}]*\}", "", css).splitlines()      # the one rule that dresses the site's nav
    sels = re.findall(r"([^{}]+)\{", "\n".join(own))
    classes = {c for s in sels if not s.strip().startswith("@") for c in re.findall(r"\.([a-zA-Z_][\w-]*)", s)}
    assert classes and all(c.startswith("xh") for c in classes), sorted(c for c in classes if not c.startswith("xh"))
    props = set(re.findall(r"(--[\w-]+)\s*:", "\n".join(own)))
    assert props and all(p.startswith("--xh-") or p == "--copper" for p in props), sorted(props)
    page = (SITE / "index.html").read_text(encoding="utf-8")
    hero = page[page.index('<section class="xh'):page.index("</section>", page.index('<section class="xh')) + 10]
    tokens = {t for v in re.findall(r'(?:class|id)="([^"]*)"', hero) for t in v.split()}
    assert tokens and all(t.startswith("xh") for t in tokens), sorted(t for t in tokens if not t.startswith("xh"))
    js = (SITE / "hero.js").read_text(encoding="utf-8")
    made = {t for v in re.findall(r'(?:class|id)="([^"$]*)"', js) for t in v.split()}
    made |= {t for v in re.findall(r"setAttribute\('(?:class|id)', '([^']*)'\)", js) for t in v.split()}
    made |= {t for v in re.findall(r"className = [`'\"]([^`'\"$]*)", js) for t in v.split()}
    asked = {c for q in re.findall(r"(?:querySelector(?:All)?|\$)\('([^']*)'\)", js) for c in re.findall(r"[.#]([a-zA-Z_][\w-]*)", q)}
    toggled = set(re.findall(r"classList\.(?:toggle|add|remove)\('([^']*)'", js))
    bad = sorted(t for t in made | asked | toggled if not t.startswith("xh") and t != "nav")    # .nav: the site's, which it darkens
    assert made and asked and toggled and not bad, bad


def test_hero_phone_layout_is_one_rule():
    """hero.js picks the phone camera with matchMedia and hero.css the phone layout with @media: they must be the same
    query, or a size between the two gets the phone camera on the wide layout (or the reverse)."""
    css = (SITE / "hero.css").read_text(encoding="utf-8")
    js = (SITE / "hero.js").read_text(encoding="utf-8")
    phone = re.search(r"narrow = matchMedia\('([^']*)'\)", js).group(1)
    assert "/* phones:" in css and re.search(r"/\* phones:[^\n]*\*/\n@media ([^{]*) \{", css).group(1) == phone, phone


def test_hero_dark_fallback_matches_its_pairs():
    """Each hero colour is light-dark(light, dark), so the hero follows the site's theme. A browser without
    light-dark() gets the dark set from an @supports block at the end of hero.css: it must list every pair's dark
    value, or that browser draws the colour as nothing."""
    css = re.sub(r"/\*.*?\*/", "", (SITE / "hero.css").read_text(encoding="utf-8"), flags=re.S)
    main, fallback = css.split("@supports not (color: light-dark(")
    val = r"((?:rgba?\([^)]*\))|[^,;()]+)"
    for sel in (".xh {", ".nav.xh-over {"):
        block = main[main.index(sel):main.index("}", main.index(sel))]
        pairs = dict((k, d.strip()) for k, _l, d in re.findall(r"(--[\w-]+): light-dark\(" + val + ", " + val + r"\)", block))
        assert pairs and block.count("light-dark(") == len(pairs), sel
        back = fallback[fallback.index(sel):fallback.index("}", fallback.index(sel))]
        assert dict((k, v.strip()) for k, v in re.findall(r"(--[\w-]+): ([^;]+);", back)) == pairs, sel


def test_walkthrough_never_meets_the_site_stylesheet():
    """The Workflow walkthrough (walk.css / walk.js) draws two whole design tools with short class names (.tbar, .mb,
    .pn, .rows...). Every rule in walk.css is scoped under a .wk class, and the section's own markup uses only wk- classes
    besides the page's shared section ones, so site.css and the walkthrough can't restyle each other."""
    css = re.sub(r"/\*.*?\*/", "", (SITE / "walk.css").read_text(encoding="utf-8"), flags=re.S)
    css = re.sub(r"@keyframes [\w-]+ \{(?:[^{}]*\{[^}]*\})*[^{}]*\}", "", css)
    sels = [s.strip() for s in re.findall(r"([^{}]+)\{", css) if not s.strip().startswith(("@", "from", "to", "50%"))]
    bad = [p.strip() for s in sels for p in s.split(",") if not p.strip().startswith(".wk")]
    assert sels and not bad, bad
    page = (SITE / "index.html").read_text(encoding="utf-8")
    at = page.index('<section id="workflow"')
    sec = page[at:page.index("</section>", at)]
    tokens = {t for v in re.findall(r'class="([^"]*)"', sec) for t in v.split()}
    shared = {"block", "wk", "head", "reveal", "eyebrow", "num", "sub"}
    assert tokens and all(t.startswith("wk-") or t in shared for t in tokens), sorted(tokens - shared)
    js = (SITE / "walk.js").read_text(encoding="utf-8")
    # and the other way: no site.css rule may start on a bare class the walkthrough also uses (.layertabs, .n did)
    mine = set(re.findall(r"\.([a-zA-Z_][\w-]*)", css))
    site = re.sub(r"/\*.*?\*/", "", (SITE / "site.css").read_text(encoding="utf-8"), flags=re.S)
    lead = [p.strip().split()[0] for s in re.findall(r"([^{}]+)\{", site) if not s.strip().startswith("@") for p in re.split(r",(?![^(]*\))", s) if p.strip()]
    clash = [l for l in lead if re.fullmatch(r"(\.[\w-]+)+(:[\w-]+(\([^)]*\))?)*", l) and set(re.findall(r"\.([\w-]+)", l)) <= mine]
    assert not clash, clash
    assert 'from "./hero-data.js"' in js            # the walkthrough draws the same generator output as the hero


def test_old_workflow_code_is_gone():
    """walk.js replaced the first walkthrough (#win, #wfsteps): none of its hooks may be left in the page or scripts."""
    for name in ("index.html", "site.js", "site.css"):
        text = (SITE / name).read_text(encoding="utf-8")
        assert not re.search(r"wfsteps|wfcanvas|wfdlg|\.win\b|id=\"win\"", text), name


HOME = "https://pcblivinglibrary.vercel.app"


def _pages():
    return {p.name: p.read_text(encoding="utf-8") for p in sorted(SITE.glob("*.html"))}


def _tags(page):
    """[(tag, {attribute: value})] of a page, in order."""
    found = []
    parser = HTMLParser()
    parser.handle_starttag = lambda tag, attrs: found.append((tag, dict(attrs)))
    parser.feed(page)
    return found


def test_every_page_sets_the_theme_before_it_draws():
    """A visitor who picked dark on a light computer saw half a second of the light page on a phone connection, because
    the choice was read by a script at the end. theme.js must come before the stylesheet, and not as a module (those
    wait for the page)."""
    for name, page in _pages().items():
        head = page[:page.index("</head>")]
        script = re.search(r'<script src="/?theme\.js"></script>', head)
        assert script and script.start() < head.index('rel="stylesheet"'), name


def test_front_page_text_needs_no_script():
    """When hairline.js or site.js did not load, 91 of 95 blocks of text below the hero stayed invisible, and the
    walkthrough's steps and the example settings were empty boxes. The text is in index.html, and a rule may hide text
    only behind a class that a running script sets: .js (site.js's last act) or .on (the step walk.js plays)."""
    page = (SITE / "index.html").read_text(encoding="utf-8")
    hides = re.compile(r"(?<![\w-])(?:opacity:\s*0(?![.\d])|display:\s*none|visibility:\s*hidden|clip(?:-path)?:\s*(?!none)|"
                       r"color:\s*transparent|font-size:\s*0(?![.\d]))")
    text = re.compile(r"\.(?:reveal|block|head|eyebrow|sub|card|grid\d|lines|bill|term|wk-steps)(?![\w-])|"
                      r"(?<![\w.#-])(?:main|section|article|h[1-3]|p|[uod]l|li|d[td]|pre)(?![\w-])")
    hidden = []
    for name in ("site.css", "walk.css"):
        css = re.sub(r"/\*.*?\*/", "", (SITE / name).read_text(encoding="utf-8"), flags=re.S)
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            parts = [re.sub(r":not\([^)]*\)", "", s).strip() for s in re.split(r",(?![^(]*\))", sel)]
            hidden += [s for s in parts if hides.search(body) and text.search(s)]
    assert ".js .reveal" in hidden and not [s for s in hidden if not re.search(r"\.(?:js|on)(?![\w-])", s)], hidden
    js = (SITE / "site.js").read_text(encoding="utf-8")
    last = 'document.documentElement.classList.add("js");'
    assert js.count(last) == 1 and js.rstrip().endswith(last)
    assert 'import("./hairline.js")' in js and not re.search(r"^import .*hairline", js, flags=re.M)
    steps = re.findall(r'<ol class="wk-steps".*?</ol>', page, flags=re.S)
    assert [len(re.findall(r"<li><h3>[^<]+</h3><p>.+?</p></li>", s)) for s in steps] == [4, 4]
    assert "claude-" in page[page.index('id="aiconf"'):page.index("</pre>", page.index('id="aiconf"'))]
    short = [s[:60] for s in re.findall(r"<section.*?</section>", page, flags=re.S) if len(re.sub(r"<[^>]*>", " ", s).split()) < 40]
    assert not short, short


def test_pages_keep_to_the_security_policy():
    """vercel.json lets a page load scripts, styles, pictures and data from this site only: the privacy page promises no
    third-party scripts or fonts. What the policy blocks still works in a local preview, so it is caught here."""
    conf = json.loads((SITE.parent / "vercel.json").read_text(encoding="utf-8"))
    policy = {h["key"]: h["value"] for h in conf["headers"][0]["headers"]}["Content-Security-Policy"]
    assert {k: v for k, _, v in (r.strip().partition(" ") for r in policy.split(";"))} == {
        "default-src": "'none'",
        "script-src": "'self'",
        "style-src": "'self' 'unsafe-inline'",       # style attributes: the hero's layers, the walkthrough's windows
        "img-src": "'self' data:",                   # the hero's grain is a canvas turned into a picture
        "connect-src": "'self'",                     # footprints.json
        "base-uri": "'none'", "form-action": "'none'", "frame-ancestors": "'none'"}, policy
    for name, page in _pages().items():
        for tag, attrs in _tags(page):
            where = f"{name}: <{tag}> {attrs}"
            assert tag not in ("base", "form", "iframe", "object", "embed", "video", "audio"), f"{where}: the policy blocks it"
            assert tag != "script" or attrs.get("src"), f"{where}: inline script"
            assert not [a for a in attrs if a.startswith("on")], f"{where}: inline handler"
            assert tag != "link" or attrs.get("rel") == "canonical" or "//" not in attrs["href"], f"{where}: another host"
    for f in sorted(p for p in SITE.iterdir() if p.suffix in (".html", ".css", ".js")):
        quoted = r"""(?<!href=)(?<!content=)["'`(]\s*((?:https?:)?//[\w-]+\.[^\s"'`)]+)"""       # links and meta tags load nothing
        away = set(re.findall(quoted, f.read_text(encoding="utf-8"))) - {"http://www.w3.org/2000/svg"}
        assert not away, f"{f.name} loads from another host: {sorted(away)}"


def test_a_page_has_one_address():
    """The pages load site.css and theme.js from beside themselves. Without trailingSlash Vercel serves /keys/ as well as
    /keys, and there both files are missing: the page came without any style."""
    conf = json.loads((SITE.parent / "vercel.json").read_text(encoding="utf-8"))
    assert conf["cleanUrls"] is True and conf["trailingSlash"] is False


def test_only_main_and_site_branches_are_deployed():
    """Vercel deploys a branch when one of the rules it matches says true. Its free plan stops at 100 deployments a day:
    with a preview for every push to every branch, the live site itself was refused on 22 December 2026."""
    conf = json.loads((SITE.parent / "vercel.json").read_text(encoding="utf-8"))
    assert conf["git"]["deploymentEnabled"] == {"**": False, "main": True, "claude/site-*": True}


def test_sitemap_lists_every_page():
    """Search engines find the pages through robots.txt and sitemap.xml: a new page has to be added to it. Each page names
    its own address as the one to show."""
    assert f"Sitemap: {HOME}/sitemap.xml" in (SITE / "robots.txt").read_text(encoding="utf-8")
    own = {n: f"{HOME}/{'' if n == 'index.html' else n[:-5]}" for n in _pages() if n != "404.html"}
    assert sorted(re.findall(r"<loc>([^<]+)</loc>", (SITE / "sitemap.xml").read_text(encoding="utf-8"))) == sorted(own.values())
    for name, address in own.items():
        said = [a["href"] for tag, a in _tags(_pages()[name]) if tag == "link" and a.get("rel") == "canonical"]
        assert said == [address], (name, said)


def test_every_command_the_pages_name_exists():
    """PRIVACY.md named `ecadlib lifecycle`, which is not a command: every command in the code of the site's pages and of
    PRIVACY.md must be one that ecadlib has."""
    import html
    from ecadlib.cli import COMMANDS
    code = {"PRIVACY.md": re.findall(r"`([^`]+)`", (SITE.parent / "PRIVACY.md").read_text(encoding="utf-8"))}
    for name, text in _pages().items():
        code[name] = [html.unescape(re.sub(r"<[^>]+>", "", c))
                      for c in re.findall(r"<(?:code|pre)\b[^>]*>(.*?)</(?:code|pre)>", text, re.S)]
    named = {name: {m for c in cs for m in re.findall(r"^ecadlib ([a-z][a-z0-9-]*)", c, re.M)} for name, cs in code.items()}
    assert "librarian" in named["index.html"] and "report-bug" in named["PRIVACY.md"], named      # the reader works
    wrong = {name: sorted(cmds - set(COMMANDS)) for name, cmds in named.items() if cmds - set(COMMANDS)}
    assert not wrong, wrong
