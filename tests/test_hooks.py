"""Connections to other tools: provider / exporter plugins. The [notify] webhooks and upkeep's GitLab merge requests
were removed on 2026-12-15 (tests/test_upkeep.py checks that old settings with them still load).
Offline.  python3 -m tests.test_hooks"""
import io, json, os, sys, tempfile
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

from ecadlib import bom_triage as T, mcp_server as M, plugins as PL, providers as P, rules as RU
from ecadlib.app import Workspace

HERE = Path(__file__).resolve().parent
EXAMPLE = HERE.parent / "examples" / "ecadlib_example_plugin"
SLACK = "https://hooks.slack.com/services/T000/B000/SECRETxyz"


# ------------------------------------------------------------------ plugins
def _install_example(d):
    """Make the example plugin discoverable the way pip would: a *.dist-info with entry_points.txt on sys.path."""
    di = Path(d) / "ecadlib_example_plugin-0.1.0.dist-info"
    di.mkdir()
    (di / "METADATA").write_text("Metadata-Version: 2.1\nName: ecadlib-example-plugin\nVersion: 0.1.0\n")
    (di / "entry_points.txt").write_text("[ecadlib.providers]\nstockroom = ecadlib_example_plugin:StockroomCSV\n"
                                         "broken = ecadlib_example_plugin_missing:Nope\n\n"
                                         "[ecadlib.exporters]\nmarkdown-catalog = ecadlib_example_plugin:markdown_catalog\n")
    return [str(d), str(EXAMPLE)]


class _Paths:
    def __init__(self, paths):
        self.paths = paths

    def __enter__(self):
        sys.path[:0] = self.paths
        PL.reset()

    def __exit__(self, *a):
        for p in self.paths:
            sys.path.remove(p)
        sys.modules.pop("ecadlib_example_plugin", None)
        PL.reset()


def test_example_plugin_found_by_entry_points_and_used_in_order():
    with tempfile.TemporaryDirectory() as d, _Paths(_install_example(d)):
        d = Path(d)
        info = PL.describe()
        prov = {p["name"]: p for p in info["providers"]}
        assert prov["stockroom"]["plugin"] and not prov["easyeda"]["plugin"]
        assert [e["name"] for e in info["exporters"]] == ["markdown-catalog"]
        assert info["errors"][0]["plugin"] == "broken" and "ModuleNotFoundError" in info["errors"][0]["error"]
        stock = d / "stock.csv"
        stock.write_text("mpn,manufacturer,package,footprint,symbol,url\nTPS1234DSGR,ACME,SOIC-8,yes,yes,https://stock/TPS\n")
        rules = RU.load({"providers": {"order": ["stockroom", "easyeda", "jlcpcb_search"]}})
        classes = PL.select(None, rules)
        assert [c.name for c in classes] == ["stockroom", "jlcpcb_search", "easyeda"]   # jlcpcb finds EasyEDA's key first
        assert [c.name for c in PL.select("easyeda", rules)] == ["easyeda"]            # an explicit flag wins
        assert [c.name for c in PL.select(None, RU.load({}), default="jlcpcb_search,easyeda")] == ["jlcpcb_search", "easyeda"]
        try:                                                        # an explicit choice of a broken plugin: an error
            PL.select("broken", None)
            raise AssertionError("unknown provider accepted")
        except ValueError as e:
            assert "unknown provider 'broken'" in str(e) and "failed to load: ModuleNotFoundError" in str(e)
        # in the rules' order it is skipped with a warning: a broken plugin never stops triage / librarian / UI
        with mock.patch("sys.stderr", io.StringIO()) as err:
            got = PL.select(None, RU.load({"providers": {"order": ["broken", "easyeda"]}}))
        assert [c.name for c in got] == ["easyeda"] and "plugin broken skipped" in err.getvalue(), err.getvalue()
        # an old order that names a source ecadlib never had a client for (cut on 2026-12-22) still loads
        with mock.patch("sys.stderr", io.StringIO()) as err:
            got = PL.select(None, RU.load({"providers": {"order": ["snapmagic", "easyeda", "samacsys"]}}))
        assert [c.name for c in got] == ["easyeda"] and "snapmagic, samacsys skipped" in err.getvalue(), err.getvalue()
        # ... and so does an old library.lock.json / `ecadlib mcp --providers` that names one beside others
        with mock.patch("sys.stderr", io.StringIO()) as err:
            got = PL.select("easyeda,snapmagic")
        assert [c.name for c in got] == ["easyeda"] and err.getvalue().count("snapmagic skipped") == 1, err.getvalue()
        try:                                             # nothing else named: the error that lists what there is
            PL.select("snapmagic")
            raise AssertionError("no source left, and no error")
        except ValueError as e:
            assert "unknown provider 'snapmagic'; available: nexar" in str(e), e
        from tests.test_librarian import FakeHTTP
        http = FakeHTTP({})
        lines = [{"designator": "U1", "mpn": "TPS1234DSGR", "manufacturer": "ACME", "value": "", "footprint": "", "lcsc": ""}]
        with mock.patch.dict(os.environ, {"ECADLIB_STOCKROOM_CSV": str(stock)}):
            rows = T.triage(lines, T.KiCadIndex([]), [c(http) for c in PL.select(["stockroom"], None)], http)
        assert rows[0]["src"] == "stockroom" and rows[0]["src_footprint"] == "yes", rows[0]
        with mock.patch.dict(os.environ, {}, clear=True):                              # not configured: a note, no crash
            rows = T.triage(lines, T.KiCadIndex([]), [c(http) for c in PL.select(["stockroom"], None)], http)
        assert "not configured: stockroom" in rows[0]["notes"]
        # exporter on a plan
        plan = d / "plan.json"
        plan.write_text(json.dumps([{"name": "TPS1234DSGR", "status": "ready", "footprint": {"ref": "SOIC-8"},
                                     "parameters": [{"name": "Manufacturer Part Number", "value": "TPS1234DSGR"},
                                                    {"name": "Manufacturer", "value": "A|CME"}]}]))
        files = PL.run_exporter("markdown-catalog", plan, d / "cat")
        md = Path(files[0]).read_text()
        assert "| TPS1234DSGR | TPS1234DSGR | A\\|CME | SOIC-8 | held |" in md, md   # no files: the re-check holds it
        with redirect_stdout(io.StringIO()) as out:
            assert PL.main(["list"]) == 0 and PL.main(["export", "markdown-catalog", str(plan), "-o", str(d / "cat2")]) == 0
        assert "stockroom" in out.getvalue() and (d / "cat2" / "catalog.md").is_file()


class Exploding(P.Provider):
    name, _plugin = "exploding", True

    def lookup(self, line):
        raise KeyError("their bug")


class Liar(P.Provider):
    name, _plugin = "liar", True

    def lookup(self, line):
        return {"found": True}


def test_broken_plugin_provider_never_stops_triage():
    from tests.test_librarian import FakeHTTP
    http = FakeHTTP({})
    lines = [{"designator": "U1", "mpn": "X1", "manufacturer": "", "value": "", "footprint": "", "lcsc": ""}]
    rows = T.triage(lines, T.KiCadIndex([]), [Exploding(http), Liar(http)], http)
    assert "exploding: plugin error: KeyError" in rows[0]["notes"] and "liar: plugin returned no SourceResult" in rows[0]["notes"]
    assert rows[0]["status"] == "unverified (source unreachable)"
    class BuiltinBug(P.Provider):                              # a built-in's bug still surfaces (not swallowed)
        name = "builtin_bug"

        def lookup(self, line):
            raise KeyError("ours")
    try:
        T.triage(lines, T.KiCadIndex([]), [BuiltinBug(http)], http)
        raise AssertionError("built-in error swallowed")
    except KeyError:
        pass


class _EP:
    def __init__(self, name, obj):
        self.name, self.obj = name, obj

    def load(self):
        return self.obj


def test_plugin_that_fails_to_start_never_stops_triage():
    """A plugin whose __init__ or configured() raises (missing config file ...) used to crash triage at c(http) or in
    the report's provider table; now its lookups become notes and it reports itself as not configured."""
    from tests.test_librarian import FakeHTTP
    class BadInit(P.Provider):
        name, auth = "badinit", "a config file"

        def __init__(self, http):
            raise RuntimeError("no config file")

        def lookup(self, line):
            return P.SourceResult(self.name, found=False)

    class BadConfigured(P.Provider):
        name = "badconf"

        def configured(self):
            raise KeyError("x")

        def lookup(self, line):
            return P.SourceResult(self.name, found=False)
    http = FakeHTTP({})
    eps = [_EP("badinit", BadInit), _EP("badconf", BadConfigured)]
    provs = [c(http) for c in PL.select(["badinit", "badconf"], eps=eps)]
    lines = [{"designator": "U1", "mpn": "X1", "manufacturer": "", "value": "", "footprint": "", "lcsc": ""}]
    rows = T.triage(lines, T.KiCadIndex([]), provs, http)
    assert "badinit: plugin error: RuntimeError: plugin failed to start: RuntimeError: no config file" in rows[0]["notes"], rows
    with tempfile.TemporaryDirectory() as d:
        T.write_reports(rows, {}, provs, http, Path(d) / "t", "b.csv")
        md = (Path(d) / "t.md").read_text()
    assert "| badinit | no | a config file |" in md and "| badconf | no |" in md, md
    assert not hasattr(BadInit, "_plugin") and isinstance(provs[0], BadInit)        # the plugin's own class untouched


def test_workspace_and_mcp_plugins_and_rules_order():
    with tempfile.TemporaryDirectory() as d, _Paths(_install_example(d)):
        ws = Workspace(Path(d) / "ws", offline=True)
        # an old file's [[notify.targets]] still loads (ignored, with a note); list_plugins no longer lists them
        (ws.root / "ecadlib.toml").write_text('[providers]\norder = ["stockroom", "jlcpcb_search"]\n\n[[notify.targets]]\n'
                                              'name = "chan"\ntype = "slack"\nurl_env = "ECADLIB_TEST_HOOK"\n')
        with mock.patch.dict(os.environ, {"ECADLIB_TEST_HOOK": SLACK}), redirect_stderr(io.StringIO()):
            info = M.call_tool(ws, "list_plugins", {})
        assert info["order"] == ["stockroom", "jlcpcb_search"] and "markdown-catalog" in [e["name"] for e in info["exporters"]]
        assert "notify" not in info and SLACK not in json.dumps(info) and "ECADLIB_TEST_HOOK" not in json.dumps(info)
        assert ws._librarian_providers() is None                          # the librarian takes the rules' order
        assert Workspace(Path(d) / "ws", providers=["easyeda"], offline=True)._librarian_providers() == "easyeda"
        assert {"list_plugins", "plugin_export"} <= {t["name"] for t in M.TOOLS}
        try:
            M.call_tool(ws, "plugin_export", {"name": "markdown-catalog", "bom": "nope.csv"})
            raise AssertionError("export without a plan")
        except (ValueError, FileNotFoundError):
            pass


def test_cli_registers_plugins_and_says_notify_was_removed():
    from ecadlib import cli
    assert cli.COMMANDS["plugins"][0] == "ecadlib.plugins" and "notify" not in cli.COMMANDS
    for argv in (["notify"], ["notify", "show"], ["notify", "test", "--event", "upkeep_changes"]):
        with redirect_stderr(io.StringIO()) as err, redirect_stdout(io.StringIO()) as out:
            assert cli.main(argv) == 2, argv
        assert "removed on 2026-12-15" in err.getvalue() and "unknown command" not in err.getvalue(), err.getvalue()
        assert out.getvalue() == "", out.getvalue()
    for mod in ("ecadlib.notify", "ecadlib.forge"):                    # the code is gone, not just unlisted
        try:
            __import__(mod)
            raise AssertionError(f"{mod} still imports")
        except ImportError:
            pass


if __name__ == "__main__":
    import tests.run_all
    sys.exit(tests.run_all.main(["test_hooks"]))
