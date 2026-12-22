"""The key file while two parts of ecadlib use it at once on Windows (CI 2026-12-22: a finished Altium 365 sign-in was
not seen): the setup page asks for the state while the sign-in stores its keys, and Windows refuses to move the new file
over one that is open, or to open one being moved. Simulated here, so it runs on every system."""
import os, pathlib
from unittest import mock

from ecadlib import fsutil, userconfig as UC
from tests.test_easy_setup import _home


def _refusing(real, times, only=None):
    left = [times]

    def call(*a, **k):
        if left[0] and (only is None or pathlib.Path(a[0]).name == only):
            left[0] -= 1
            raise PermissionError(13, "The process cannot access the file because it is being used by another process")
        return real(*a, **k)
    return call


def _windows():
    return mock.patch.multiple(fsutil, RETRY=True, DELAYS=(0, 0, 0, 0))


def test_a_key_is_stored_although_the_file_is_open_for_a_moment():
    with _home(), _windows():
        UC.set_key("NEXAR_CLIENT_ID", "one")
        with mock.patch.object(os, "replace", _refusing(os.replace, 2)):
            UC.set_key("NEXAR_CLIENT_ID", "two")
        assert UC.get_key("NEXAR_CLIENT_ID") == "two"


def test_a_file_held_open_for_good_is_still_an_error():
    with _home(), _windows():
        UC.set_key("NEXAR_CLIENT_ID", "one")
        with mock.patch.object(os, "replace", _refusing(os.replace, 99)):
            try:
                UC.set_key("NEXAR_CLIENT_ID", "two")
                raise AssertionError("stored nothing and said nothing")
            except PermissionError:
                pass
        assert UC.get_key("NEXAR_CLIENT_ID") == "one"


def test_storing_a_key_never_drops_the_others_when_the_file_is_busy():
    with _home() as d, _windows():
        UC.set_key("NEXAR_CLIENT_ID", "one")
        with mock.patch.object(pathlib.Path, "read_text", _refusing(pathlib.Path.read_text, 2, UC.KEYS)):
            UC.set_key("NEXAR_CLIENT_SECRET", "two")
        assert UC.stored_names() == ["NEXAR_CLIENT_ID", "NEXAR_CLIENT_SECRET"]
        assert not list(d.rglob("*.damaged-*"))


def test_a_key_that_could_not_be_read_once_is_asked_again():
    with _home(), _windows():
        UC.set_key("NEXAR_CLIENT_ID", "one")
        with mock.patch.object(pathlib.Path, "read_text", _refusing(pathlib.Path.read_text, 99, UC.KEYS)):
            assert UC.get_key("NEXAR_CLIENT_ID") is None
        assert UC.get_key("NEXAR_CLIENT_ID") == "one"           # the refusal was not remembered as "no such key"


if __name__ == "__main__":
    import sys
    from tests.run_all import main
    sys.exit(main(["test_key_store_windows_1222"]))
