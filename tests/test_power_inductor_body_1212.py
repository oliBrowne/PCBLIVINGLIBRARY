"""A molded power inductor's real body is not called a reading error (MCP test 2026-12-12).

Bourns SRP1265A is 13.5 x 12.5 mm, printed so. The molded family check (1.0 to 9.0 mm, sized for tantalums and
diodes) called it "outside the usual" and the honest read was refused and sent back for every page. A coil gets the
size shielded SMD coils come in; any other molded body keeps the old range."""
from ecadlib import datasheet as D


def _spec(body, desc):
    return {"name": "L_Bourns_SRP1265A", "package_type": "molded", "pin_count": 2, "description": desc,
            "body_length": {"nom": body[0]}, "body_width": {"nom": body[1]}, "terminal_length": {"nom": 2.75},
            "terminal_width": {"nom": 4.7}}


def _odd(spec):
    review = []
    D.self_check(spec, {"pins": [{"num": "1"}, {"num": "2"}]}, review)
    return [r for r in review if "outside the usual" in r]


def test_a_power_inductor_body_passes():
    assert _odd(_spec((13.5, 12.5), "Bourns SRP1265A shielded power inductor")) == []
    assert _odd(_spec((22.5, 22.0), "Wurth WE-HCI 2212 power inductor")) == []


def test_a_coil_body_far_past_any_coil_is_still_questioned():
    assert _odd(_spec((135.0, 125.0), "shielded power inductor"))     # a unit slip


def test_another_molded_body_keeps_the_old_range():
    spec = _spec((13.5, 12.5), "tantalum capacitor")
    spec["name"] = "CP_Tantalum_Case-X"
    assert _odd(spec)


if __name__ == "__main__":
    for name, f in list(globals().items()):
        if name.startswith("test_"):
            f()
    print("ok")
