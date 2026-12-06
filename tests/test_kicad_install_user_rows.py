"""kicad-install and the person's own files: a library row of theirs that points somewhere else is never replaced or
removed, the first backup of a table is never written over, and KiCad 7 gets footprints it can read."""
import json
from pathlib import Path

from ecadlib import kicad_install as KI, sexpr
from tests.fixtures_lite import lite
from tests.test_kicad_install import FP9, SYM10, _cfg, _env, _lib, _names

Q = lambda *a, **k: None
SYM9 = SYM10.replace("KICAD10", "KICAD9")


def _with_row(table, name, uri, descr=""):
    return table.replace(")\n)\n", f')\n  (lib (name "{name}")(type "KiCad")(uri "{uri}")(options "")(descr "{descr}"))\n)\n')


@lite
def test_a_row_of_your_own_with_the_same_file_name_is_not_replaced_or_removed(tmp_path):
    lib = _lib(tmp_path / "out")
    own = (tmp_path / "own" / "mylib.kicad_sym").as_posix()               # another library that has the same name
    sym = _with_row(SYM9, "mylib", own, "my own parts")
    c = _cfg(tmp_path / "cfg", "9.0", sym, FP9, {"environment": {"vars": {"OTHER": "/x"}}})
    rep = KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    status = rep["versions"]["9.0"]["status"]
    assert status.startswith("not changed") and "your own library" in status and "--nick" in status, rep
    assert (c / "sym-lib-table").read_text() == sym
    assert (c / "fp-lib-table").read_text() == FP9                          # nothing half done: no footprint row,
    assert json.loads((c / "kicad_common.json").read_text()) == {"environment": {"vars": {"OTHER": "/x"}}}   # no variable
    rep = KI.install(lib, uninstall=True, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert rep["versions"]["9.0"]["status"] == "not there", rep
    assert (c / "sym-lib-table").read_text() == sym                         # and an uninstall leaves it too
    rep = KI.install(lib, nick="mylib_ecadlib", environ=_env(tmp_path / "cfg"), templates=[], log=Q)   # the way out
    assert rep["versions"]["9.0"]["status"] == "installed"
    assert ("mylib", own) in _names(c / "sym-lib-table")
    assert ("mylib_ecadlib", "${ECADLIB_DIR_MYLIB_ECADLIB}/mylib.kicad_sym") in _names(c / "sym-lib-table")


@lite
def test_a_row_added_by_hand_for_this_very_library_is_taken_in(tmp_path):
    """Manage Libraries > add existing library, then the install: one row, no duplicate nickname."""
    lib = _lib(tmp_path / "out")
    for uri in ((lib.resolve() / "mylib.kicad_sym").as_posix(), "${MYLIBS}/out/mylib.kicad_sym"):
        c = _cfg(tmp_path / f"cfg{len(uri)}", "9.0", _with_row(SYM9, "mylib", uri), FP9,
                 {"environment": {"vars": {"MYLIBS": tmp_path.resolve().as_posix()}}})
        rep = KI.install(lib, environ=_env(c.parent), templates=[], log=Q)
        assert rep["versions"]["9.0"]["status"] == "installed", rep
        assert _names(c / "sym-lib-table")[-1] == ("mylib", "${ECADLIB_DIR_MYLIB}/mylib.kicad_sym")
        assert [n for n, _ in _names(c / "sym-lib-table")].count("mylib") == 1


@lite
def test_an_ecadlib_row_of_a_moved_library_is_still_replaced(tmp_path):
    lib = _lib(tmp_path / "out")
    sym = _with_row(SYM9, "mylib", "/old/place/mylib.kicad_sym", "ecadlib library (/old/place)")
    c = _cfg(tmp_path / "cfg", "9.0", sym, FP9, {})
    rep = KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert rep["versions"]["9.0"]["status"] == "installed", rep
    assert _names(c / "sym-lib-table")[-1] == ("mylib", "${ECADLIB_DIR_MYLIB}/mylib.kicad_sym")
    assert any("/old/place" in w for w in rep["warnings"])


@lite
def test_the_first_backup_is_never_written_over(tmp_path):
    lib = _lib(tmp_path / "out")
    c = _cfg(tmp_path / "cfg", "9.0", SYM9, FP9, {})
    env = _env(tmp_path / "cfg")
    KI.install(lib, environ=env, templates=[], log=Q)
    assert (c / "sym-lib-table.ecadlib-bak").read_text() == SYM9
    installed = (c / "sym-lib-table").read_text()
    rep = KI.install(lib, uninstall=True, environ=env, templates=[], log=Q)      # a second change of the table
    assert (c / "sym-lib-table.ecadlib-bak").read_text() == SYM9                 # the original is still there
    assert (c / "sym-lib-table.ecadlib-bak-2").read_text() == installed          # and the later state beside it
    assert str(c / "sym-lib-table.ecadlib-bak-2") in rep["backups"]
    def cycle():
        KI.install(lib, environ=env, templates=[], log=Q)
        KI.install(lib, uninstall=True, environ=env, templates=[], log=Q)
        return sorted(f.name for f in c.glob("sym-lib-table.ecadlib-bak*"))
    once = cycle()                              # on Windows the fixture has CRLF line ends and ecadlib writes LF, so the
    for _ in range(4):                          # table after an uninstall is a third state with its own copy; after that
        assert cycle() == once                  # the same states again and again: no pile of identical copies
    assert once[:2] == ["sym-lib-table.ecadlib-bak", "sym-lib-table.ecadlib-bak-2"] and len(once) <= 3
    assert (c / "sym-lib-table.ecadlib-bak").read_text() == SYM9


@lite
def test_numbered_backups_are_capped_and_the_first_stays(tmp_path):
    f = tmp_path / "sym-lib-table"
    f.write_text("original")
    for i in range(KI.BACKUPS_KEPT + 4):
        assert KI._write(f, f"state {i}", False, [])
    names = sorted(p.name for p in tmp_path.glob("sym-lib-table.ecadlib-bak*"))
    assert (tmp_path / "sym-lib-table.ecadlib-bak").read_text() == "original"
    assert len(names) == 1 + KI.BACKUPS_KEPT, names
    newest = max(int(n.rsplit("-", 1)[1]) for n in names if n[-1].isdigit())
    assert (tmp_path / f"sym-lib-table.ecadlib-bak-{newest}").read_text() == f"state {KI.BACKUPS_KEPT + 2}"


@lite
def test_kicad7_gets_a_footprint_copy_it_can_read(tmp_path):
    lib = _lib(tmp_path / "out")
    (lib / "mylib.pretty" / "R.kicad_mod").write_text(
        '(footprint "R"\n\t(version 20240108)\n\t(generator "ecadlib")\n\t(generator_version "8.0")\n\t(layer "F.Cu")\n'
        '\t(property "Reference" "REF**"\n\t\t(at 0 -1.5 0)\n\t\t(layer "F.SilkS")\n\t\t(uuid "0d1e2f30-0000-4000-8000-000000000001")\n'
        '\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n'
        '\t(pad "1" smd rect\n\t\t(at 0 0)\n\t\t(size 1 1)\n\t\t(layers "F.Cu" "F.Paste" "F.Mask")\n\t)\n)\n')
    c7 = _cfg(tmp_path / "cfg", "7.0", SYM10.replace("KICAD10", "KICAD7"), FP9.replace("KICAD9", "KICAD7"), {})
    c9 = _cfg(tmp_path / "cfg", "9.0", SYM9, FP9, {})
    rep = KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert _names(c7 / "fp-lib-table")[-1] == ("mylib", "${ECADLIB_DIR_MYLIB}/mylib.kicad7.pretty"), rep
    assert _names(c9 / "fp-lib-table")[-1] == ("mylib", "${ECADLIB_DIR_MYLIB}/mylib.pretty")          # KiCad 8+: as written
    copy = (lib / "mylib.kicad7.pretty" / "R.kicad_mod").read_text()
    tree = sexpr.parse(copy)
    assert sexpr.first(tree, "version")[1] == "20221018"                    # the newest format KiCad 7 reads
    assert "generator_version" not in copy and "uuid" not in copy and not list(sexpr.find(tree, "property"))
    assert [t[1:3] for t in sexpr.find(tree, "fp_text")] == [["reference", "REF**"]]
    assert [p[1] for p in sexpr.find(tree, "pad")] == ["1"]
    assert "(version 20240108)" in (lib / "mylib.pretty" / "R.kicad_mod").read_text()   # the library itself is untouched
    assert any("mylib.kicad7.pretty" in n for n in rep["versions"]["7.0"]["notes"])
    assert KI.library(lib)[1] == "mylib"                                    # the copy is not a second library
    # a footprint that left the library leaves the copy; a second install changes nothing else
    (lib / "mylib.pretty" / "C.kicad_mod").write_text((lib / "mylib.pretty" / "R.kicad_mod").read_text().replace('"R"', '"C"'))
    (lib / "mylib.pretty" / "R.kicad_mod").unlink()
    KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert [f.name for f in (lib / "mylib.kicad7.pretty").iterdir()] == ["C.kicad_mod"]
    rep = KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert rep["versions"]["7.0"]["status"] == "already installed", rep
    rep = KI.install(lib, uninstall=True, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert rep["versions"]["7.0"]["status"] == "removed" and [n for n, _ in _names(c7 / "fp-lib-table")] == ["Resistor_SMD"]


@lite
def test_a_path_variable_that_pointed_at_another_folder_is_said(tmp_path):
    a, b = _lib(tmp_path / "a"), _lib(tmp_path / "b")
    _cfg(tmp_path / "cfg", "9.0", SYM9, FP9, {})
    KI.install(a, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    rep = KI.install(b, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert any("ECADLIB_DIR_MYLIB pointed at" in w and a.resolve().as_posix() in w for w in rep["warnings"]), rep["warnings"]


@lite
def test_settings_ecadlib_cannot_edit_leave_the_tables_alone_too(tmp_path):
    """'not changed' means not changed: no rows written when the path variable cannot be."""
    lib = _lib(tmp_path / "out")
    c = _cfg(tmp_path / "cfg", "9.0", SYM9, FP9, {"environment": "odd"})
    rep = KI.install(lib, environ=_env(tmp_path / "cfg"), templates=[], log=Q)
    assert rep["versions"]["9.0"]["status"].startswith("not changed") and not rep["versions"]["9.0"]["changed"], rep
    assert (c / "sym-lib-table").read_text() == SYM9 and (c / "fp-lib-table").read_text() == FP9
