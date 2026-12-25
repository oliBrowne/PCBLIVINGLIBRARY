"""Every outside host written into ecadlib's code is named in the privacy texts (review 2026-11-23, 2.9).

The test reads the web addresses (http:// and https://) out of ecadlib's source: the text in the Python code (not
the docstrings and comments) and the pages and scripts shipped with it. Each host must be written out in PRIVACY.md
and in site/privacy.html, or stand in NOT_ASKED below with the reason ecadlib never sends a request there. So a
change that adds a request to a new host fails here until the privacy texts name it.

What this cannot see: a host put together while running (Amazon Bedrock's, from the region), an address from your own
settings, a datasheet link a part search or your BOM gave, and where a site redirects to. Those are described in
the texts in words; tests/test_security1123_endpoint.py checks some of them.
Run:  python3 -m tests.run_all test_privacy_hosts"""
import ast, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEXTS = ("PRIVACY.md", "site/privacy.html")
URL = re.compile(r"https?://([A-Za-z0-9.-]+)")
OTHER_SOURCES = (".html", ".js", ".css", ".pas", ".bas", ".toml", ".cfg", ".ini")

# hosts that are in the code but that ecadlib never sends a request to, or whose requests another line of the
# privacy texts covers: host -> why
NOT_ASKED = {
    "127.0.0.1": "this computer",
    "localhost": "this computer",
    "w3.org": "the name of an XML format (SVG), never asked",
    "schemas.openxmlformats.org": "the name of an XML format (xlsx), never asked",
    "adaptivecards.io": "the name of a card format in a Teams notification, never asked",
    "go.kicad.org": "the name of a KiCad file format, never asked",
    # the project's own page: the issue link in a saved error report, the install line for older code, the contact in
    # ecadlib's User-Agent. Nothing asks it since the shared store and upkeep's GitHub publishing went (2026-12-15)
    "github.com": "the project's page, shown as a link or in text; never asked",
    "git-lfs.github.com": "the first line of a Git LFS pointer file, which the BOM reader looks for; never asked",
    "lceda.cn": "part of the credit line written into converted EasyEDA parts; never asked",
    "acme.365.altium.com": "an example address in help text",
    "yourcompany.365.altium.com": "an example address in help text",
    # pages where a person gets a key or a program: shown as links, opened only in the person's own browser
    "console.anthropic.com": "a link shown on the setup page",
    "console.aws.amazon.com": "a link shown on the setup page",
    "platform.openai.com": "a link shown on the setup page",
    "aistudio.google.com": "a link shown on the setup page",
    "ollama.com": "a link shown on the setup page",
    "portal.nexar.com": "a link shown in the steps for getting a key",
    "developer.digikey.com": "a link shown in the steps for getting a key",
    "mouser.com": "a link shown in the steps for getting a key",
    # datasheet links of the sample parts (the test pack, the accuracy set): asked like any part's datasheet link,
    # which the texts describe as "the website a part's datasheet link points to"
    "yageo.com": "a sample part's datasheet link",
    "onsemi.com": "a sample part's datasheet link",
    "we-online.com": "a sample part's datasheet link",
    "industrial.panasonic.com": "a sample part's datasheet link",
    "content.kemet.com": "a sample part's datasheet link",
}

# Every module that builds a request to an AI model -> words that both privacy texts must have for what it sends
# (2026-12-24: the house style guide sent parts of the user's own library, and neither text said so).
AI_REQUESTS = {
    "ecadlib/datasheet.py": r"(?s)[Dd]atasheet pages.{0,1500}link of a datasheet that (ecadlib|the Software) cannot download itself goes to Claude",
    "ecadlib/crosscheck.py": r"[Dd]atasheet pages",                       # the second read of the same pages
    "ecadlib/llm/rails.py": r"[Dd]atasheet pages",                        # the same read in small steps
    "ecadlib/drawing_read.py": r"maker's drawings",
    "ecadlib/pin_drawing.py": r"\bpins\b.{0,60}maker's drawings|up to 3 pages for the pins",
    "ecadlib/visual_check.py": r"for the visual check",
    "ecadlib/ds_search.py": r"Claude's web search \(.*price .{0,120}leaves them out",       # ai_cost.quote does not count it
    "ecadlib/house_style.py": r"name, description, parameters and footprint name of up to 8",
}
# The links that both texts say go neither to an AI provider nor to the Internet Archive, in these words -> one of each kind (2026-12-24: a link into
# the own network, or one with a signature in it, went to the AI provider)
KEPT = ("into your own network, to a file in a store such as SharePoint, Google Drive, Dropbox or Altium 365, or with a key, a password "
        "or a signature in them")
KEPT_LINKS = ("https://10.0.0.5/ds.pdf", "http://192.168.1.5/ds.pdf", "http://fileserver/ds.pdf", "https://docs.acme.local/ds.pdf",
              "https://acme.sharepoint.com/:b:/s/hw/EaBcD/ds.pdf", "https://onedrive.live.com/download?cid=1&resid=2",
              "https://1drv.ms/b/s!AbC/ds.pdf", "https://drive.google.com/uc?id=1AbC&export=download",
              "https://www.dropbox.com/s/abc/ds.pdf?dl=1", "https://acme.app.box.com/s/abc/ds.pdf",
              "https://acme.365.altium.com/files/ds.pdf", "https://we.tl/t-abc", "https://acme.atlassian.net/wiki/download/attachments/1/ds.pdf",
              "https://drive.usercontent.google.com/download?id=1AbC", "https://files.maker.example/ds.pdf?api_key=abc",
              "https://files.maker.example/ds.pdf?pwd=abc", "https://files.maker.example/ds.pdf?X-Amz-Signature=abc")
NO_AI_REQUEST = {
    "ecadlib/llm/openai_compat.py": "passes on the requests of the modules above to another provider",
    "ecadlib/mcp_prompts.py": "the words offered to an assistant the person connected, which has a line of its own",
}


def _host(h):
    h = h.lower().strip(".-")
    return h[4:] if h.startswith("www.") else h


def _reserved(h):
    """Names set aside for examples and tests (RFC 2606 / 6761): they lead nowhere."""
    return h.endswith((".invalid", ".example", ".test", ".localhost")) or \
        any(h == d or h.endswith("." + d) for d in ("example.com", "example.org", "example.net"))


_FOUND = {}


def hosts_in_code(root=ROOT / "ecadlib"):
    """-> {host: [files]} for every web address in ecadlib's code that names a real host."""
    if root in _FOUND:
        return _FOUND[root]
    found = _FOUND.setdefault(root, {})
    for f in sorted(root.rglob("*")):
        if not f.is_file() or f.suffix.lower() not in OTHER_SOURCES + (".py",):
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        if f.suffix.lower() == ".py":
            tree = ast.parse(text)
            docs = {id(n.body[0].value) for n in ast.walk(tree)
                    if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body
                    and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
            strings = [n.value for n in ast.walk(tree)
                       if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]
        else:
            strings = [text]
        for s in strings:
            for h in URL.findall(s):
                h = _host(h)
                if "." in h and not _reserved(h):          # "https://host/..." in a help text is not a host
                    found.setdefault(h, []).append(f.relative_to(root.parent).as_posix())
    return found


def test_every_host_in_the_code_is_named_in_the_privacy_texts():
    found = hosts_in_code()
    # the reader works: hosts known to be in the code are found
    for h in ("jlcpcb.com", "jlcsearch.tscircuit.com", "api.anthropic.com", "archive.org", "gitlab.com",
              "modules.easyeda.com", "api.nexar.com"):
        assert h in found, f"{h} was not found in ecadlib's code: {sorted(found)}"
    for name in TEXTS:
        text = (ROOT / name).read_text(encoding="utf-8")
        missing = {h: sorted(set(fs))[:3] for h, fs in found.items() if h not in NOT_ASKED and h not in text}
        assert not missing, (f"{name} does not name these hosts from ecadlib's code: {missing}. Say in PRIVACY.md and "
                             "site/privacy.html which host it is, what is sent and when (and raise the page's version), "
                             "or, if ecadlib never sends a request there, add the host to NOT_ASKED in this test "
                             "with the reason.")


def test_a_new_host_in_the_code_is_caught():
    """The check itself: a made-up module that asks a host the texts do not name is reported; a docstring, a comment
    and an example name are not."""
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        pkg = Path(d) / "ecadlib"
        pkg.mkdir()
        (pkg / "new_source.py").write_text(
            '"""Docs: https://docs.not-asked-anywhere.net/page"""\n'
            "# see https://comment.not-asked-anywhere.net\n"
            'API = "https://api.new-parts-site.net/v1/search?q={}"\n'
            'HELP = "for example https://gitlab.example.com/group/project"\n'
            "def f(q):\n"
            '    return f"https://WWW.Second-New-Site.net/{q}"\n', encoding="utf-8")
        (pkg / "page.html").write_text('<script src="https://cdn.third-site.net/x.js"></script>', encoding="utf-8")
        found = hosts_in_code(pkg)
    assert sorted(found) == ["api.new-parts-site.net", "cdn.third-site.net", "second-new-site.net"], found
    text = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    assert all(h not in text and h not in NOT_ASKED for h in found)


def test_the_site_page_and_privacy_md_name_the_same_outside_hosts():
    """The two texts stay in step: a host named in one list of outside services is named in the other."""
    md = (ROOT / "PRIVACY.md").read_text(encoding="utf-8")
    page = (ROOT / "site" / "privacy.html").read_text(encoding="utf-8")
    hosts = set(hosts_in_code()) - set(NOT_ASKED)
    for h in sorted(hosts):
        assert (h in md) == (h in page), f"{h}: named in only one of PRIVACY.md and site/privacy.html"
    assert re.search(r"Version \d+\.\d+ · Last revised \d{1,2} [A-Z][a-z]+ 20\d\d", page), "the page's version line"


def ai_requests_in_code(root=ROOT / "ecadlib"):
    """The modules that build a request to an AI model (a dict with "messages" in it)."""
    found = set()
    for f in sorted(root.rglob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == "messages" for k in n.keys):
                found.add(f.relative_to(root.parent).as_posix())
    return found


def test_every_request_to_an_ai_model_is_in_the_privacy_texts():
    found = ai_requests_in_code()
    new = sorted(found - set(AI_REQUESTS) - set(NO_AI_REQUEST))
    assert not new, (f"{new} ask an AI model. Say in PRIVACY.md and site/privacy.html what is sent, when and how to turn "
                     "it off (and raise the page's version), then name the words in AI_REQUESTS in this test.")
    gone = sorted((set(AI_REQUESTS) | set(NO_AI_REQUEST)) - found)
    assert not gone, f"{gone} no longer build a request: take them out of this test, and out of the texts if nothing else sends it"
    for name in TEXTS:
        text = (ROOT / name).read_text(encoding="utf-8")
        missing = sorted(f for f, words in AI_REQUESTS.items() if not re.search(words, text))
        assert not missing, f"{name} does not say what these send to the AI model: {missing}"


def test_the_links_the_privacy_texts_call_private_are_not_sent():
    """Neither an AI provider nor the Internet Archive is given one of them (told by the link's text, nothing is looked up)."""
    from ecadlib import datasheet as D, ds_archive as A
    for name in TEXTS:
        assert KEPT in (ROOT / name).read_text(encoding="utf-8"), f"{name} no longer says which links are private: {KEPT}"
    for url in KEPT_LINKS:
        assert D.private_link(url, resolve=False), f"{url} may be given to an AI provider: repair that, or change both texts"
        assert A.asked(url, resolve=False), f"{url} may be sent to the Internet Archive: repair that, or change both texts"
    public = "https://www.ti.com/lit/ds/symlink/lm358.pdf"
    assert not D.private_link(public, resolve=False) and not A.asked(public, resolve=False)
