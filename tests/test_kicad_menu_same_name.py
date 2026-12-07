"""Use in every project, for two KiCad projects with the same name in different folders: each gets a library name and
a path variable of its own in KiCad, so the second never re-points the first one's library. A project put into KiCad
before keeps the name it had."""
import json, os
from pathlib import Path

from ecadlib import kicad_menu as KM
from tests import test_kicad_menu as TKM
from tests.test_kicad_install import FP9, SYM10


def _kicad(base):
    c = base / "9.0"
    c.mkdir(parents=True)
    (c / "sym-lib-table").write_text(SYM10.replace("KICAD10", "KICAD9"))
    (c / "fp-lib-table").write_text(FP9)
    (c / "kicad_common.json").write_text("{}")
    return c


def _install(d):
    cfg = KM.config(d / "board.kicad_pcb", offline=True)
    return KM.install_everywhere(cfg, str(d / "board.kicad_pcb"), templates=[])


def test_two_projects_with_the_same_name_get_a_library_each():
    a, b = TKM._project(), TKM._project()                         # both are board.kicad_pcb, in two folders
    c = _kicad(a / "kicad-config")
    old = os.environ.get("KICAD_CONFIG_HOME")
    os.environ["KICAD_CONFIG_HOME"] = str(a / "kicad-config")
    try:
        TKM._job(a, "fill")
        TKM._job(b, "fill")
        assert _install(a)["status"] == "ready"
        res = _install(b)
        assert res["status"] == "ready", res
        vars_ = json.loads((c / "kicad_common.json").read_text())["environment"]["vars"]
        lib_a, lib_b = (a / "ecadlib").resolve().as_posix(), (b / "ecadlib").resolve().as_posix()
        assert vars_["ECADLIB_DIR_BOARD"] == lib_a                 # the first project's library is still its own
        mine = [k for k, v in vars_.items() if v == lib_b]
        assert len(mine) == 1 and mine[0].startswith("ECADLIB_DIR_BOARD_") and mine[0] != "ECADLIB_DIR_BOARD", vars_
        nick_b = "ecadlib_board_" + mine[0][len("ECADLIB_DIR_BOARD_"):].lower()
        for t in ("sym-lib-table", "fp-lib-table"):
            text = (c / t).read_text()
            assert text.count('(name "ecadlib_board")') == 1 and text.count(f'(name "{nick_b}")') == 1, text
            assert f"${{{mine[0]}}}/ecadlib." in text
        assert nick_b in res["message"] and "ecadlib_board" in res["message"]          # and the person is told
        models = [m for f in (b / "ecadlib" / "ecadlib.pretty").glob("*.kicad_mod")
                  for m in __import__("re").findall(r'\(model "([^"]+)"', f.read_text())]
        assert models and all(m.startswith(f"${{{mine[0]}}}/") for m in models), models
        # again, in either order: the same names, no further rows
        assert _install(b)["status"] == "ready" and _install(a)["status"] == "ready"
        again = json.loads((c / "kicad_common.json").read_text())["environment"]["vars"]
        assert again == vars_
        assert (c / "sym-lib-table").read_text().count("ecadlib_board") == 2
    finally:
        if old is None:
            os.environ.pop("KICAD_CONFIG_HOME", None)
        else:
            os.environ["KICAD_CONFIG_HOME"] = old


def test_a_project_that_moved_keeps_its_name():
    """The folder the variable pointed at holds no library any more (the project was moved or renamed): the name is
    this project's, as before."""
    a = TKM._project()
    c = _kicad(a / "kicad-config")
    (c / "kicad_common.json").write_text(json.dumps({"environment": {"vars": {
        "ECADLIB_DIR_BOARD": (a / "where-it-was" / "ecadlib").as_posix()}}}))
    old = os.environ.get("KICAD_CONFIG_HOME")
    os.environ["KICAD_CONFIG_HOME"] = str(a / "kicad-config")
    try:
        TKM._job(a, "fill")
        assert _install(a)["status"] == "ready"
        vars_ = json.loads((c / "kicad_common.json").read_text())["environment"]["vars"]
        assert vars_ == {"ECADLIB_DIR_BOARD": (a / "ecadlib").resolve().as_posix()}, vars_
    finally:
        if old is None:
            os.environ.pop("KICAD_CONFIG_HOME", None)
        else:
            os.environ["KICAD_CONFIG_HOME"] = old
