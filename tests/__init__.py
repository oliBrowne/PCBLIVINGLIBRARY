import atexit, os, runpy, tempfile

# Every temp folder of a run lives under one root of its own, removed when the run ends (R-G2-8: the suite left ~29 GB
# of folders in /tmp). tempfile and the TMPDIR / TEMP / TMP of child processes (`python -m ecadlib ...`) point at it, so
# a bare mkdtemp() in a test, or one in ecadlib a test does not clean up, goes too. Each process that imports tests
# (python -m tests.run_all, a pytest-xdist worker) has its own. ECADLIB_KEEP_TEST_TMP=1 keeps it, to look for leaks.
TEMP_ROOT = tempfile.mkdtemp(prefix="ecadlib-tests-")
# The librarian's KiCad index starts from the copy shipped with ecadlib (assets/kicad_library_index.json.gz); the tests
# give it a fake gitlab.com instead, so it is built from that (and child processes inherit this too).
# tests/test_kicad_index_snapshot.py turns it back on where it tests the shipped copy.
os.environ["ECADLIB_KICAD_SNAPSHOT"] = "0"
_OWNER = os.getpid()


def _remove_root():
    if os.getpid() != _OWNER or os.environ.get("ECADLIB_KEEP_TEST_TMP"):      # a forked child must not remove it
        return
    try:
        if os.path.abspath(os.getcwd()).startswith(os.path.abspath(TEMP_ROOT)):   # Windows cannot remove the cwd
            os.chdir(os.path.dirname(TEMP_ROOT))
    except OSError:
        pass
    from tests.fixtures_lite import rmtree
    rmtree(TEMP_ROOT)


atexit.register(_remove_root)
tempfile.tempdir = TEMP_ROOT
for _k in ("TMPDIR", "TEMP", "TMP"):
    os.environ[_k] = TEMP_ROOT

# No test reaches the internet, in this process or in one it starts (tests/offline/sitecustomize.py). A proxy set on this
# machine would be asked instead of the real host, so the tests run without one.
_OFFLINE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "offline")
runpy.run_path(os.path.join(_OFFLINE, "sitecustomize.py"))
if _OFFLINE not in os.environ.get("PYTHONPATH", "").split(os.pathsep):
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [_OFFLINE, os.environ.get("PYTHONPATH")]))
for _k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
    os.environ.pop(_k, None), os.environ.pop(_k.lower(), None)

# Keys and settings stored by `ecadlib keys` / the setup page live in a per-user folder (ecadlib.userconfig); the tests
# use an empty one of their own, so a developer's stored keys never change a result.
os.environ["ECADLIB_HOME"] = tempfile.mkdtemp(prefix="ecadlib-test-home-")

# The undocumented EasyEDA / JLCPCB endpoints ([providers] unofficial) are on by default again since 2026-10-20 (they
# were opt-in from 2026-10-19). Most tests were written against fixtures from those sources, so they run with them on
# whatever ships; tests/test_unofficial_default.py checks the shipped default and its effect.
from ecadlib import rules as _RU                       # noqa: E402

SHIPPED_UNOFFICIAL = _RU.DEFAULTS["providers"]["unofficial"]
_RU.DEFAULTS["providers"]["unofficial"] = True

# A datasheet link a test's fake server refuses must stay refused: the suite never tries the real browser ways
# ([datasheet] download, ecadlib.pdf_fetch) or opens a browser. tests/test_pdf_fetch.py turns them on where it tests them.
os.environ["ECADLIB_DOWNLOAD"] = "plain"
os.environ["ECADLIB_NO_HANDOFF"] = "1"
# [datasheet] web_search ships on (2026-11-14): a part whose links all fail is searched for, billed to the person's key.
# Most tests count the requests a failed link makes, so they run with it off; tests that test the search turn it on,
# and tests/test_web_search_default_1114.py checks what ships.
from ecadlib import datasheet as _DS                   # noqa: E402
SHIPPED_WEB_SEARCH = (_RU.DEFAULTS["datasheet"]["web_search"], _DS.SETTINGS["web_search"])
_RU.DEFAULTS["datasheet"]["web_search"] = _DS.SETTINGS["web_search"] = False
os.environ["ECADLIB_NO_ARCHIVE"] = "1"                # no test asks the Internet Archive (tests/test_ds_archive_1113.py fakes it)
