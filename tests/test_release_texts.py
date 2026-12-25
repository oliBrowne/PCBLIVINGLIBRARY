"""The two texts of a release that people read outside the repository (.github/scripts/release_texts.py): the README, which is the
project's page on PyPI, and the notes on GitHub's release page. Nothing is published here.
Run:  python3 -m tests.run_all test_release_texts"""
import importlib.util, re, subprocess, sys
from pathlib import Path

from tests.fixtures_lite import lite

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".github" / "scripts" / "release_texts.py"
spec = importlib.util.spec_from_file_location("release_texts", SCRIPT)
R = importlib.util.module_from_spec(spec)
spec.loader.exec_module(R)

AT = "https://github.com/oliBrowne/PCBLIVINGLIBRARY/blob/v9.9.9/"
RAW = "https://raw.githubusercontent.com/oliBrowne/PCBLIVINGLIBRARY/v9.9.9/"
LINK = re.compile(r'\]\(([^)\s]+)|\b(?:src|srcset|href)="([^"]+)"')


def links(text):
    return [a or b for a, b in LINK.findall(text)]


def refused(fn, *args):
    """What the script says when it stops -> str."""
    try:
        fn(*args)
    except SystemExit as e:
        return str(e)
    raise AssertionError("not refused")


def anchors(page):
    """The names GitHub gives the headings of a page (lower case, no punctuation, a hyphen for a blank, a number from the second on), and
    those it sets itself: <a id="no-api-key">."""
    text = page.read_text(encoding="utf-8")
    seen, out, code = {}, set(re.findall(r'<a id="([^"]+)">', text)), False
    for line in text.splitlines():
        code ^= line.lstrip().startswith("```")
        if m := None if code else re.match(r"#{1,6} +(.*?)\s*#*$", line):
            words = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", m[1])
            name = re.sub(r"[^\w\- ]", "", words.lower()).replace(" ", "-")
            n = seen[name] = seen.get(name, -1) + 1
            out.add(f"{name}-{n}" if n else name)
    return out


def folder(d, **files):
    for name, text in files.items():
        p = d / name.replace("__", "/").replace("_md", ".md").replace("_svg", ".svg")
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
    return d


# ---------------------------------------------------------------- the README on PyPI
@lite
def test_a_link_to_a_file_becomes_the_full_link_to_that_file_at_the_tag(tmp_path):
    """PyPI shows the README as it is: docs/START_HERE.md led to pypi.org/project/ecadlib/docs/..., and the header picture was missing."""
    folder(tmp_path, docs__a_md="# A", docs__pic_svg="<svg/>", LICENSE="MIT")
    got = R.full_links('[a](docs/a.md) [`b`\nand c](docs/a.md#part-2 "title") [d](docs/) ![p](docs/pic.svg) [![p](docs/pic.svg)](LICENSE)\n'
                       '<a href="LICENSE"><img src="docs/pic.svg"></a>\n<source srcset="docs/pic.svg">\n', "v9.9.9", tmp_path)
    assert got == (f'[a]({AT}docs/a.md) [`b`\nand c]({AT}docs/a.md#part-2 "title") [d]({AT.replace("/blob/", "/tree/")}docs) ![p]({RAW}docs/pic.svg)'
                   f' [![p]({RAW}docs/pic.svg)]({AT}LICENSE)\n'
                   f'<a href="{AT}LICENSE"><img src="{RAW}docs/pic.svg"></a>\n<source srcset="{RAW}docs/pic.svg">\n'), got
    assert R.full_links(got, "v9.9.9", tmp_path) == got                             # run twice, nothing changes


@lite
def test_other_links_and_code_stay_as_they_are(tmp_path):
    text = ('[x](https://example.com/a.md) [m](mailto:a@example.com) [h](#install) <img src="https://example.com/x.svg">\n'
            "```\n[a](docs/none.md)\n```\n`[a](docs/none.md)` is Markdown\n")
    assert R.full_links(text, "v9.9.9", tmp_path) == text


@lite
def test_a_link_to_a_file_that_is_not_there_stops_the_release(tmp_path):
    assert "docs/gone.md" in refused(R.full_links, "[a](docs/gone.md)", "v9.9.9", tmp_path)


def test_every_link_of_the_readme_leads_somewhere():
    """Every file is there, and so is every heading a link names: on PyPI a wrong one cannot be put right for that version."""
    was = (ROOT / "README.md").read_text(encoding="utf-8")
    now = R.readme("v9.9.9", was)
    left = [x for x in links(now) if not re.match(r"https?://|#|mailto:", x)]
    assert not left, left
    ours = [x for x in links(now) if x.startswith((AT, RAW))]
    assert len(ours) >= sum(not re.match(r"https?://|#|mailto:", x) for x in links(was)) > 30
    for x in ours + [AT + "README.md" + x for x in links(now) if x.startswith("#")]:
        path, _, name = x.removeprefix(AT).removeprefix(RAW).partition("#")
        assert (ROOT / path).is_file(), x
        assert not name or name in anchors(ROOT / path), x


@lite
def test_the_readme_is_changed_in_place(tmp_path, monkeypatch):
    folder(tmp_path, README_md='[a](docs/a.md) [b](#b) [c](#c)\n# b\n<a id="c"></a>**c**\n', docs__a_md="# A")
    monkeypatch.setattr(R, "ROOT", tmp_path)
    R.main(["readme", "v9.9.9"])
    assert (tmp_path / "README.md").read_text(encoding="utf-8") == \
        f'[a]({AT}docs/a.md) [b](#b) [c]({AT}README.md#c)\n# b\n<a id="c"></a>**c**\n'


# ---------------------------------------------------------------- the notes on GitHub
LOG = """# Changelog

## [Unreleased]

## [9.9.9] - 2027-01-02

Words before it.

### In short

Read [this](#fixed) and [that](docs/a.md).

### Fixed

- A long list.

## [9.9.8] - 2027-01-01

### Fixed

- Older.

[Unreleased]: https://example.com/a
[9.9.9]: https://example.com/b
"""


@lite
def test_the_notes_are_the_short_part_and_a_link_to_the_rest(tmp_path):
    folder(tmp_path, CHANGELOG_md=LOG, docs__a_md="# A")
    got = R.notes("v9.9.9", LOG, tmp_path)
    assert got.startswith(f"Read [this]({AT}CHANGELOG.md#fixed) and [that]({AT}docs/a.md).\n\n"), got
    assert f"]({AT}CHANGELOG.md#999---2027-01-02)" in got and "long list" not in got and "Words before" not in got and "Older" not in got, got


def test_a_paragraph_of_the_notes_is_one_line():
    """GitHub breaks a line of release notes wherever the file does: the notes of 0.4.1 had 64 such breaks inside sentences."""
    text = ("One **bold**\nsentence, see\n#12.\n\n- An item\n  goes on\n- `a\n  b`\n  - inner\n    one\n1. first\n   on\n2. second\n\n"
            "| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nx = 1\ny = 2\n```\n> said\n\n### Head\nText\nmore\n")
    assert R.unwrapped(text) == ("One **bold** sentence, see #12.\n\n- An item goes on\n- `a b`\n  - inner one\n1. first on\n2. second\n\n"
                                 "| a | b |\n|---|---|\n| 1 | 2 |\n\n```\nx = 1\ny = 2\n```\n> said\n\n### Head\nText more\n")


@lite
def test_without_a_short_part_the_notes_are_the_whole_section(tmp_path):
    folder(tmp_path, CHANGELOG_md=LOG, docs__a_md="# A")
    assert R.notes("v9.9.8", LOG, tmp_path) == "### Fixed\n\n- Older.\n"
    assert "9.9.7" in refused(R.notes, "v9.9.7", LOG, tmp_path)
    assert "9.9.9rc1" in refused(R.notes, "v9.9.9rc1", LOG, tmp_path)


@lite
def test_notes_longer_than_github_takes_stop_the_release_before_anything_is_published(tmp_path):
    """0.4.2 had 239,000 characters. GitHub refuses more than 125,000, and it did so only after PyPI had the version."""
    text = LOG.replace("- Older.", "- Older. " + "x" * R.LIMIT)
    folder(tmp_path, CHANGELOG_md=text, docs__a_md="# A")
    assert R.LIMIT == 125_000 and "In short" in refused(R.notes, "v9.9.8", text, tmp_path)
    assert R.notes("v9.9.9", text, tmp_path)


def test_the_notes_of_the_newest_version_can_be_made():
    log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    tag = "v" + re.search(r"(?m)^## \[(\d[^\]]*)\] - ", log)[1]
    got = R.notes(tag, log)
    assert 200 < len(got) <= R.LIMIT, len(got)
    left = [x for x in links(got) if not re.match(r"https?://", x)]
    assert not left, left
    at = AT.replace("v9.9.9", tag)
    for x in [x for x in links(got) if x.startswith(at)]:
        path, _, name = x.removeprefix(at).partition("#")
        assert (ROOT / path).is_file() and (not name or name in anchors(ROOT / path)), x


# ---------------------------------------------------------------- the workflow
def test_the_release_makes_both_texts_after_the_tests_and_before_it_publishes():
    flow = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    build = flow.split("\n  build:\n")[1].split("\n  windows:\n")[0]
    order = [build.index(x) for x in ("python -m tests.run_all", 'release_texts.py readme "$GITHUB_REF_NAME"', "run: python -m build",
                                      "twine check --strict", 'release_texts.py notes "$GITHUB_REF_NAME" > release-notes.md',
                                      "upload-artifact")]
    assert order == sorted(order), order
    assert flow.count("--notes-file release-notes.md") == 2


@lite
def test_the_script_runs_from_any_folder(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), "notes", "v0.4.1"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0 and len(r.stdout) > 1000, r.stderr
    r = subprocess.run([sys.executable, str(SCRIPT), "notes", "v0.0.1"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 1 and "0.0.1" in r.stderr and not r.stdout, r
    assert "release_texts.py notes" in refused(R.main, []) and "release_texts.py notes" in refused(R.main, ["note", "v0.4.1"])
