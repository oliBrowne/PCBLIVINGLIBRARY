"""The two texts of a release that people read outside this repository. release.yml runs both; neither publishes anything.
    python .github/scripts/release_texts.py readme v0.4.2    README.md, in place: PyPI shows it, where a link to docs/... leads nowhere
    python .github/scripts/release_texts.py notes v0.4.2     prints the notes for GitHub's release page
Links to files become full links to the same file at the tag, so an old version keeps the docs it was released with."""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPO = "oliBrowne/PCBLIVINGLIBRARY"
LIMIT = 125_000                        # characters GitHub takes as release notes; above it the release is refused

# code as it stands, or a link: [text](target), ![text](target), src="target", srcset="target", href="target"
LINK = re.compile(r"(?ms)^ *```.*?^ *```[^\n]*$|`[^`\n]+`"
                  r"|(?P<img>!)?(?P<text>\[(?:[^\[\]]|\[[^\]]*\]|!\[[^\]]*\]\([^)]*\))*\]\()(?P<md>[^)\s]+)"
                  r'|(?P<attr>\b(?:src|srcset|href)=")(?P<html>[^"]+)')


def full_links(text, tag, root=None, page=None):
    """page: the file the text is shown without; its own #headings are then links into that file. Without one they stay."""
    root = root or ROOT

    def full(target, picture):
        path, sign, heading = target.partition("#")
        if re.match(r"[a-z][a-z0-9+.-]*:|//", target, re.I) or not path and not page:
            return target
        path = path or page
        if not (root / path).exists():
            sys.exit(f"the link {target} leads to no file of this repository")
        if picture:
            return f"https://raw.githubusercontent.com/{REPO}/{tag}/{path}"
        return f"https://github.com/{REPO}/{'tree' if (root / path).is_dir() else 'blob'}/{tag}/{path.rstrip('/')}{sign}{heading}"

    def link(m):
        if m["attr"]:
            return m["attr"] + full(m["html"], not m["attr"].startswith("href"))
        if m["md"]:
            return (m["img"] or "") + LINK.sub(link, m["text"]) + full(m["md"], bool(m["img"]))
        return m[0]
    return LINK.sub(link, text)


def readme(tag, text, root=None):
    """The README for PyPI, which knows a link to a heading of the page but not one to a name the README sets itself (<a id="...">)."""
    text = full_links(text, tag, root)
    for name in re.findall(r'<a id="([^"]+)">', text):
        text = text.replace(f"](#{name})", f"](https://github.com/{REPO}/blob/{tag}/README.md#{name})")
    return text


def unwrapped(text):
    """GitHub shows every line break of release notes on the page, as in a comment: a paragraph and a list item go on one line each."""
    out, code = [""], False
    for line in text.split("\n"):
        fence = line.lstrip().startswith("```")
        starts = code or fence or not line.strip() or re.match(r" *([-*+] |\d+\. |#{1,6} |\||>)", line)
        if starts or not out[-1].strip() or re.match(r" *(#{1,6} |\||```)", out[-1]):
            out.append(line)
        else:
            out[-1] += " " + line.strip()
        code ^= fence
    return "\n".join(out[1:])


def notes(tag, log, root=None):
    """The part "In short" of the version's section in CHANGELOG.md with a link to the rest; the whole section when it has none."""
    version = tag.removeprefix("v")
    m = re.search(rf"(?ms)^## (\[{re.escape(version)}\] - [^\n]+)\n(.*?)(?=^## \[|^\[[^\]\n]+\]: |\Z)", log)
    if not m:
        sys.exit(f"CHANGELOG.md has no '## [{version}] - DATE' section")
    text = m[2].strip() + "\n"
    if short := re.search(r"(?ms)^### In short\n(.*?)(?=^### |\Z)", text):
        heading = re.sub(r"[^\w\- ]", "", m[1].lower()).replace(" ", "-")
        text = f"{short[1].strip()}\n\n[Every change in {version}, one by one](CHANGELOG.md#{heading})\n"
    text = unwrapped(full_links(text, tag, root, "CHANGELOG.md"))
    if len(text) > LIMIT:
        sys.exit(f"the notes have {len(text):,} characters and GitHub takes {LIMIT:,}: start the section with a part '### In short'")
    return text


def main(argv):
    what, tag = argv if len(argv) == 2 else ("", "")
    if what == "readme":
        p = ROOT / "README.md"
        p.write_text(readme(tag, p.read_text(encoding="utf-8")), encoding="utf-8", newline="\n")
    elif what == "notes":
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdout.write(notes(tag, (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
