"""Builds dist/ecadlib-<version>.mcpb: ecadlib's MCP server as a Claude Desktop extension (MCP Bundle, formerly .dxt;
manifest spec 0.3, https://github.com/modelcontextprotocol/mcpb/blob/main/MANIFEST.md). Standard library only.

    python3 scripts/build_mcpb.py                 build the bundle (the person double-clicks it, or drags it onto
                                                  Claude Desktop's Settings > Extensions)
    python3 scripts/build_mcpb.py --deps          also bundle ecadlib's Python packages (pip install --target), for
                                                  this platform only: pandas and the PDF renderer are compiled

The bundle holds mcpb/manifest.json (its version and tools stamped at build time from ecadlib/__init__.py and
mcp_server.TOOLS, so the committed manifest carries no tool list and a PR that adds a tool needs no manifest change),
mcpb/icon.png, mcpb/server/main.py and the ecadlib package under server/lib, plus LICENSE and NOTICE. The tool list
is read from mcp_server.py's source (ast), so this script imports nothing of ecadlib's and needs none of its packages."""
import argparse, ast, json, os, re, subprocess, sys, tempfile, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "mcpb" / "manifest.json"
FIXED_TIME = (2026, 1, 1, 0, 0, 0)               # the same bytes from the same source: no build-time stamps


def version():
    m = re.search(r'^__version__\s*=\s*"([^"]+)"', (ROOT / "ecadlib" / "__init__.py").read_text(encoding="utf-8"), re.M)
    return m.group(1)


def _summary(text):
    """A tool description's first sentence, for the extension's page (Claude asks the server for the full ones)."""
    text = " ".join(str(text or "").split())
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    s = m.group(1) if m else text
    return s if len(s) <= 200 else s[:197].rstrip() + "..."


def tools(source=None):
    """[{name, description}] of mcp_server.TOOLS, read from the source without importing it."""
    tree = ast.parse((source or (ROOT / "ecadlib" / "mcp_server.py").read_text(encoding="utf-8")))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "TOOLS" for t in node.targets):
            out = []
            for d in node.value.elts:
                if not isinstance(d, ast.Dict):
                    continue
                kv = {k.value: v for k, v in zip(d.keys, d.values) if isinstance(k, ast.Constant)}
                name = kv.get("name")
                if not (isinstance(name, ast.Constant) and isinstance(name.value, str)):
                    raise SystemExit("mcp_server.TOOLS has a tool whose name is not a plain string: update build_mcpb.py")
                desc = kv.get("description")
                out.append({"name": name.value,
                            "description": _summary(desc.value if isinstance(desc, ast.Constant) else "")})
            return out
    raise SystemExit("no TOOLS list in ecadlib/mcp_server.py")


def stamped(manifest=None):
    m = json.loads((manifest or MANIFEST).read_text(encoding="utf-8"))
    m["version"] = version()
    m["tools"] = tools()
    return m


def _files():
    """The package's files: what git tracks under ecadlib/ (no caches, no local junk), else every file but caches."""
    try:
        out = subprocess.run(["git", "-C", str(ROOT), "ls-files", "-z", "ecadlib"], capture_output=True, check=True)
        names = [n for n in out.stdout.decode("utf-8").split("\0") if n]
        if names:
            return [ROOT / n for n in names if (ROOT / n).is_file()]
    except (OSError, subprocess.CalledProcessError):
        pass
    return [p for p in (ROOT / "ecadlib").rglob("*") if p.is_file() and "__pycache__" not in p.parts
            and p.suffix not in (".pyc", ".pyo")]


def _deps():
    try:
        import tomllib
    except ImportError:
        raise SystemExit("--deps reads pyproject.toml with tomllib: run it with Python 3.11 or newer")
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]


def build(out_dir, deps=False):
    m = stamped()
    with tempfile.TemporaryDirectory(prefix="ecadlib-mcpb-") as d:
        stage = Path(d)
        lib = stage / "server" / "lib"
        if deps:
            subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(lib)] + _deps(),
                           check=True)
            m["compatibility"]["platforms"] = [sys.platform]   # compiled packages: this platform only
        entries = {"manifest.json": (json.dumps(m, indent=2, ensure_ascii=False) + "\n").encode("utf-8")}
        for name, src in (("icon.png", ROOT / "mcpb" / "icon.png"), ("server/main.py", ROOT / "mcpb" / "server" / "main.py"),
                          ("LICENSE", ROOT / "LICENSE"), ("NOTICE", ROOT / "NOTICE")):
            if src.is_file():
                entries[name] = src.read_bytes()
        for p in _files():
            entries["server/lib/" + p.relative_to(ROOT).as_posix()] = p.read_bytes()
        if deps:
            for p in lib.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts:
                    entries.setdefault("server/lib/" + p.relative_to(lib).as_posix(), p.read_bytes())
        out_dir = Path(out_dir)
        out_dir.mkdir(parents=True, exist_ok=True)
        target = out_dir / f"ecadlib-{m['version']}{'-' + sys.platform if deps else ''}.mcpb"
        tmp = target.with_name(target.name + ".tmp")
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            for name in sorted(entries):
                info = zipfile.ZipInfo(name, FIXED_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.external_attr = 0o644 << 16
                z.writestr(info, entries[name])
        os.replace(tmp, target)
    return target


def main(argv=None):
    ap = argparse.ArgumentParser(prog="build_mcpb.py", description="build ecadlib's Claude Desktop extension (.mcpb)")
    ap.add_argument("--out", default=str(ROOT / "dist"), help="folder for the .mcpb (default: dist/)")
    ap.add_argument("--deps", action="store_true", help="bundle ecadlib's Python packages too (this platform only)")
    a = ap.parse_args(argv)
    target = build(a.out, a.deps)
    print(f"wrote {target} ({target.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
