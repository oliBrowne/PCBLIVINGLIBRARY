"""ecadlib's MCP server as a Claude Desktop extension (.mcpb, built by scripts/build_mcpb.py).

Starts the ecadlib bundled next to this file (server/lib/ecadlib, the version the bundle was built from, free
datasheet reads included) on the workspace chosen in the extension's settings. The Python packages ecadlib needs
(pandas, requests, ...) come from this Python unless the bundle was built with --deps: `pip install ecadlib` installs
them. Nothing but the MCP protocol may go to stdout, so problems go to stderr (Claude Desktop's MCP log)."""
import os
import sys

LIB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib")
sys.path.insert(0, LIB)


def main():
    if sys.version_info < (3, 10):
        sys.stderr.write(f"ecadlib needs Python 3.10 or newer; {sys.executable} is {sys.version.split()[0]}\n")
        return 1
    try:
        from ecadlib import mcp_server
    except ImportError as e:
        sys.stderr.write(f"ecadlib extension: this Python ({sys.executable}) has no {e.name or e}. Run:\n"
                         f"  \"{sys.executable}\" -m pip install ecadlib\n"
                         "(it installs the packages ecadlib needs), then restart Claude Desktop.\n")
        return 1
    return mcp_server.main(sys.argv[1:])


if __name__ == "__main__":
    sys.exit(main())
