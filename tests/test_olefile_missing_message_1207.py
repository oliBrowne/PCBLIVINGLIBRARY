"""Without olefile installed, reading an Altium .SchLib / .PcbLib / .SchDoc failed with a bare "No module named
'olefile'": `ecadlib project` wrote it as a warning, the MCP server reported it as an internal error to send as a bug
report. Every surface now says what is missing and how to get it (pip install olefile). Nothing is installed here:
the missing package is simulated with sys.modules["olefile"] = None.
    python3 -m tests.run_all test_olefile_missing_message_1207"""
import contextlib, io, sys
from unittest import mock

from ecadlib import altium_lib as AL, altium_project as AP, cli, cliutil, mcp_server as MS, messages as M
from tests.fixtures_lite import lite

OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 504          # an OLE header's magic: never parsed here


def _no_olefile():
    return mock.patch.dict(sys.modules, {"olefile": None})


@lite
def test_reading_an_altium_library_without_olefile_says_what_to_install(tmp_path):
    lib = tmp_path / "parts.SchLib"
    lib.write_bytes(OLE)
    pcb = tmp_path / "parts.PcbLib"
    pcb.write_bytes(OLE)
    with _no_olefile():
        for read, f in ((AL.read_schlib, lib), (AL.read_pcblib, pcb), (AP.read_schdoc, lib)):
            try:
                read(f)
                raise AssertionError(f"{read.__name__}: read without olefile")
            except ModuleNotFoundError as e:
                err = e
            assert err.name == "olefile" and "pip install olefile" in str(err) and "No module named" not in str(err), err
        text, fix = M.friendly_error(err)                 # the MCP server and `ecadlib review`: not "something went wrong"
        assert "olefile is not installed" in text and "pip install olefile" in fix and "report-bug" not in fix, (text, fix)
        said = MS._error_text(err)
        assert "pip install olefile" in said and "report-bug" not in said, said
        msg, hint, code = cliutil.friendly(err)
        assert "olefile" in msg and "pip install olefile" in hint and code == 2, (msg, hint)
        out = io.StringIO()
        with contextlib.redirect_stderr(out):
            rc = cli.main(["altium-lib", "dump", str(lib)])
        assert rc == 2 and "pip install olefile" in out.getvalue() and "Traceback" not in out.getvalue(), out.getvalue()


def test_another_missing_package_is_named_and_a_missing_ecadlib_module_is_still_a_bug():
    text, fix = M.friendly_error(ModuleNotFoundError("No module named 'PIL'", name="PIL"))
    assert text == "The Python package pillow is not installed." and "pip install pillow" in fix, (text, fix)
    text, fix = M.friendly_error(ModuleNotFoundError("No module named 'ecadlib.gone'", name="ecadlib.gone"))
    assert text.startswith("Something went wrong") and "report-bug" in fix, (text, fix)
