# Using ecadlib from an AI agent (MCP)

`ecadlib mcp` lets an AI agent do the librarian's work in conversation: "check this BOM, fill what is missing and
tell me what still needs me". It works with Claude (Claude Code and Claude Desktop), OpenAI Codex, xAI Grok and any
other client that speaks the Model Context Protocol.

There are two ways to connect:

- **stdio** (the default): the agent starts `ecadlib mcp` on your computer. Use it for Claude Code, Claude Desktop,
  Codex, Cursor and other desktop agents.
- **HTTP** (`ecadlib mcp --http`): ecadlib listens on a port and the agent connects to a URL. Use it when the agent
  cannot start a program on your computer, such as Grok through the xAI API.

Give an absolute `--workspace` either way, because desktop clients start servers from whatever folder they like.
If an agent says it cannot find `ecadlib`, use the full path to the program (on Windows, `ecadlib.exe` in the folder
the installer chose).

## Installing it in one click

- **From the setup page** (`ecadlib setup`, or Setup in the desktop app): under "Add ecadlib to Altium, KiCad and your
  AI assistant", press **Add to Claude Desktop**, **Add to Claude Code** or **Add to Codex**. The page first shows
  what it would add and to which file; nothing is written until you press **Write it** and say yes. The file as it
  was is kept next to it (`<name>.ecadlib-bak`), and your other servers, settings and comments stay as they are. The
  entry starts the installed `ecadlib` command by its full path (`ecadlib.exe` in the Windows app) on the setup page's
  workspace and library folders, so nothing needs to be on PATH, and it runs no Python file lying in the folder the
  assistant was opened in. An entry ecadlib 0.4.2 or older wrote (`python -m ecadlib mcp`, without `-P`) can: press the button once more.
  - Claude Desktop: adds `mcpServers.ecadlib` to `claude_desktop_config.json`. Quit Claude Desktop fully and start
    it again.
  - Claude Code: runs `claude mcp add --scope user ecadlib -- ...` when the `claude` command is on PATH; otherwise
    the page shows the command to paste into a terminal.
  - Codex: adds `[mcp_servers.ecadlib]` to `~/.codex/config.toml` (or `$CODEX_HOME/config.toml`), with
    `startup_timeout_sec = 30` and `tool_timeout_sec = 120` unless you set your own. A config that already names
    ecadlib as an inline table is left for you to change by hand.

  Write it works only in the tab ecadlib opened itself, like the page's other answers (see "What only you can
  grant"), so an agent cannot press it for you.
- **As a Claude Desktop extension** (`.mcpb`): `python3 scripts/build_mcpb.py` writes `dist/ecadlib-<version>.mcpb`.
  Double-click it, or drag it onto Claude Desktop's Settings > Extensions, and pick the workspace folder when asked.
  The extension carries the ecadlib it was built from (free reads included), but ecadlib's Python packages come from
  the Python on your PATH: run `pip install ecadlib` once. `python3 scripts/build_mcpb.py --deps` bundles the
  packages as well, for the system it is built on only.

The sections below give the same settings by hand.

## Free datasheet reads: your assistant reads them

Some parts can only be finished by reading their datasheet: the package drawing and the pin table. Through MCP the
assistant you are already talking to does that reading itself, so you need no API key and nothing is billed. ecadlib
hands it each datasheet's pages as pictures (plus their text and the exact answer format), and checks and builds
from its answer just as it would from a paid read: the same parser, the same cross-check against a second read, and
the same holds for a person when something does not add up.

Ask in plain words, for example: "Build the parts for my BOM at C:/boards/rev2/bom.csv. I don't have an API key, so
read the datasheets yourself through ecadlib." The assistant then works through three tools:

- `assistant_reads` runs the librarian on the BOM (it never pays) and lists the datasheet reads still waiting, each
  with an id. Answers already given are used here: those parts are built and the release check runs again.
- `assistant_read` hands over one read: what to read, the pages ecadlib picked as pictures (up to six at a time and
  about 4 MB of pictures; `pages` asks for others), their text layer, and the answer's JSON schema. After the first read it can pass
  `schema: false`, since every read of the same kind shares one schema (the same schema_id).
- `assistant_answer` checks the answer against the schema and saves it. A wrong answer is refused with every error
  listed and nothing saved, so the assistant can fix it and send it again.

It repeats until `assistant_reads` says nothing is waiting. Some parts ask for a second read: the cross-check, which
must be read afresh rather than copied from the first answer (a copied answer agrees with any mistake). Claude Code
and Codex can hand that read to a sub-agent; in Claude Desktop, answering it in a new chat is the honest equivalent.
When the second read agrees with the first, the part is built and released without waiting for you, but it is
flagged in its review as "released on two agreeing reads by your assistant, not checked by a person", because both
reads came from the same assistant and the same PDF. Compare it with the datasheet when you can. To have such parts
wait for your look instead, set `agreeing_reads = "hold"` under `[datasheet]`. A second read that disagrees always
holds the part, and it cannot be edited to agree. When the first read was the wrong one, the assistant corrects that one
and is asked for a new second read, once; when the first read was right, or the new pair disagrees too, the part waits
for you.
A third kind of read, `pins`, asks what the pinout drawing shows, to confirm the symbol. When the PDF's text has no
pin table that names the pins, a symbol is released on two agreeing reads only once that drawing read agrees too; a
drawing that disagrees, or a drawing read not yet answered, holds it as it would hold any other part.
A read of kind `wider` is a part asked again with more pages, because its answer left something out or failed a
check. It is not asked when more pages cannot help: a maker's land that fails the land check on a page already read,
or a read with more pages that fell short the same way. The part is then held with the reason and the page to look
at: fix the answer (`assistant_answer`, `replace: true`) where the page shows the mistake, or leave it for the user.

When ecadlib could not download a datasheet (some makers' sites refuse scripts, or the server runs `--offline`), the
read says needs_pdf, with the file to save. Claude Code and Codex can usually download it themselves; otherwise save
the PDF there and ask again. An assistant that cannot save files (Claude Desktop, claude.ai) hands it over with
`put_datasheet` instead: a link ecadlib downloads with its usual checks, or the PDF itself as base64 (up to 24 MB).
The same works for a part with no datasheet link at all (`assistant_reads` lists those under no_datasheet). It is
saved only if it is a whole PDF that opens and names the part; the next `assistant_reads` then asks for the read with
its pages. A part built from a PDF your assistant handed over waits for you to check that the PDF is the maker's, because
both reads and every check of the PDF's text stand on that one file. It does not wait when ecadlib downloaded the PDF
itself from the part's own link or its maker's site, so a `url` on the maker's site is the better way to hand it over.
A PDF whose pages are headed by a sibling part's number waits too, wherever it came from: its drawings and pin tables may
be the sibling's.
The same goes for a datasheet link in a BOM your assistant uploaded with `upload_bom`: it is trusted when it is on the
maker's or a distributor's site, or when a part search or KiCad gives the same link; any other makes the part wait. A
BOM you upload on the page or give by its path is yours, and so are its links.
A scan with no text to check is saved too, but said unconfirmed, and the part stays held until you check
the PDF is the part's. A datasheet you already have can go in your `[datasheet] folder` (see
`ecadlib.toml`), named `<part number>.pdf`.

A PDF that ecadlib got but that is broken (it does not open, or none of its pages can be drawn) is said as
broken_pdf: the read takes no answer until the PDF is fetched again.

An answer is checked twice. `assistant_answer` refuses one that does not match the schema or that the parser cannot
use (a dimension that is not a number, say), so the assistant fixes it while the pages are still open. The build then
applies the same geometry checks as a paid read. An answered read whose part still was not built is listed as
not_built in the next `assistant_reads`, with the reason, so the assistant can correct the answer (saved again with
replace) or tell you why the part stays held.

### Setting it up

The free reads need ecadlib 0.4.2 or newer (`pip install -U ecadlib`, or the Windows installer on the GitHub
release); 0.4.1 does not have these three tools. If `ecadlib --version` still says 0.4.1 after that, 0.4.2 is not on
PyPI yet: install it from GitHub as in the [README](../README.md#install). A `.mcpb` extension built from this
repository carries ecadlib with it. Then add the server to your assistant with the setup page's Add to Claude Desktop / Claude Code / Codex (see "Installing it in one click"), or
by hand as in the sections below. No API key goes anywhere in the setup: leave
`ANTHROPIC_API_KEY` unset, and even when it is set, these three tools never use it.

- **Claude Code:** `claude mcp add --scope user ecadlib -- ecadlib mcp --workspace /path/to/workspace`. It reads the page pictures
  and can also open the PDF and pictures from the paths it is given.
- **Claude Desktop:** the `claude_desktop_config.json` entry below. It reads the pictures inside the tool result, so
  it needs nothing else.
- **Codex:** the `config.toml` entry below, with `tool_timeout_sec = 120`. A first `assistant_reads` on a big BOM
  answers with a job after 45 seconds, well inside Codex's limit, and `job_status` waits for the rest. Codex asks
  before each `assistant_reads` call, because it may download datasheets; allow it for the session, or let it run
  without asking. Codex also shortens long tool results for models it has no settings for (the text, not the
  pictures), which can cut the answer schema in half, so give the two tools more room:

  ```toml
  [mcp_servers.ecadlib.tools.assistant_reads]
  approval_mode = "approve"          # optional: run without asking each time
  output_token_limit = 40000

  [mcp_servers.ecadlib.tools.assistant_read]
  output_token_limit = 40000
  ```

To check it end to end, ask: "Use ecadlib's assistant_reads on my BOM at /path/to/bom.csv and read the datasheets
yourself." The first answer lists the reads waiting; an empty list means every part was found without a datasheet.

What this costs: nothing from ecadlib. The reading uses your assistant's own allowance, up to six page pictures and
one answer per read, so a BOM with many datasheet-only parts takes a while. Parts found in the KiCad libraries,
EasyEDA or the standard package tables need no read at all.

## Ready-made prompts (slash commands)

The server also offers three prompts: step-by-step instructions your assistant follows with ecadlib's own tools.
Claude Code shows them as slash commands (`/mcp__ecadlib__bom_to_library`); other clients that support MCP prompts
list them in their own menu. Each takes the BOM's path.

| Prompt | What the assistant does |
|--------|-------------------------|
| `bom_to_library` | `upload_bom` when the BOM is not on ecadlib's computer, `triage_bom`, `librarian_run`, the free reads (`assistant_reads`, `assistant_read`, `assistant_answer`) until none is waiting, then `release_check` and `held_parts`. It ends by telling you which parts are ready. They need a sign-off only when your project's rules ask for one; it is yours, on ecadlib's page. |
| `read_waiting_datasheets` | only the free-read loop, for a BOM the librarian already ran on |
| `why_held` | `release_check` (no `allow`) and `held_parts`, then each held part's reasons and fixes as written, and whether a fix is one it can do with you or one only you can do on the page. Takes an optional `part`. |

Every prompt tells the assistant never to approve, sign off or release a part for you, to spend nothing, and to stop
and ask you wherever ecadlib asks you (a request on the page, a price, a choice between parts). The server holds
those lines anyway (see "What only you can grant"); the prompts keep the assistant from trying. A server started
with `--tools read-only` lists none of them, since they need tools it does not offer.

## Claude Code

One click: **Add to Claude Code** on the setup page. By hand:

```
claude mcp add --scope user ecadlib -- ecadlib mcp --lib /path/to/kicad/libs --workspace /path/to/workspace
```

Check it with `claude mcp list`, which should show `ecadlib ... Connected`. `--scope user` offers it in every project; without it
only in the folder you ran the command in. To take it out again: `claude mcp remove --scope user ecadlib`.

## Claude Desktop

One click: **Add to Claude Desktop** on the setup page, or the `.mcpb` extension. By hand, add this to `claude_desktop_config.json` (Settings, Developer, Edit Config), then restart Claude Desktop (to take it out again, delete the `ecadlib` entry):

```json
{"mcpServers": {"ecadlib": {"command": "ecadlib",
  "args": ["mcp", "--lib", "C:/path/to/libs", "--workspace", "C:/path/to/workspace"]}}}
```

## OpenAI Codex

One click: **Add to Codex** on the setup page. By hand:

```
codex mcp add ecadlib -- ecadlib mcp --lib /path/to/libs --workspace /path/to/workspace
```

To take it out again: `codex mcp remove ecadlib`.

Or add it to `~/.codex/config.toml`:

```toml
[mcp_servers.ecadlib]
command = "ecadlib"
args = ["mcp", "--lib", "/path/to/libs", "--workspace", "/path/to/workspace"]
startup_timeout_sec = 30
tool_timeout_sec = 120
```

Codex gives up on a tool after 60 seconds by default. ecadlib answers within 45 seconds anyway (see "Slow tools"
below), so the default works, and `tool_timeout_sec = 120` leaves some headroom.

## Which workspace, and opening the page

Without `--workspace` (and without `ECADLIB_WORKSPACE` or a `[setup] workspace` in `ecadlib.toml`), `ecadlib mcp`
uses the workspace you picked on the setup page, the one the desktop app (`ecadlib start`, the Start menu's ecadlib)
and its page use. So what your assistant asks of you waits on that page. Only when the setup page was never saved
does it use `./ecadlib_workspace` in the folder your assistant app started it in, as before. A `./ecadlib_workspace`
there no longer wins over the setup page's folder for `ecadlib mcp` (the other commands keep it). `workspace_info`
says which folder is in use and where it came from (its workspace_from), and names the setup page's folder
(setup_page_workspace) when that is another one.

When a call answers with a request for you (a sign-off, a release anyway, a paid run, a footprint edit), the
assistant can call `open_ecadlib_page` with that request's `request_id`. It opens ecadlib's page in your browser at
that request, under **Waiting for your answer**:

- It reuses a page it started before, or an ecadlib already running for this workspace; else it starts the page
  itself, on 127.0.0.1 only (from port 8765), where it runs as long as your assistant app keeps ecadlib running.
- A page it starts takes your answer in the tab it opened. When ecadlib was already running (started with `ecadlib
  start` or a menu), the tab shows what waits, and you answer in the tab ecadlib opened itself: press **Open
  ecadlib** in the small ecadlib window.
- It approves nothing, and the assistant cannot answer on the page: it gets back the plain address, never the
  one-time key the browser gets, and the page takes an answer only from that browser tab.
- Where no browser can be shown (SSH, a remote container, Linux with no desktop) it starts nothing and says to run
  `ecadlib start --workspace ...` on the computer.
- `part` opens the page at the request about that part; `bom` at that BOM's parts.

## xAI Grok

The xAI API connects to remote MCP servers over HTTP only, so run ecadlib in HTTP mode and give it a public URL with
a tunnel:

```
export ECADLIB_MCP_TOKEN=$(python3 -c "import secrets; print(secrets.token_urlsafe(24))")
ecadlib mcp --http --workspace /path/to/workspace --tools core
cloudflared tunnel --url http://127.0.0.1:8766        # prints https://<random>.trycloudflare.com
```

Then pass the server to Grok in the request's `tools` (OpenAI SDK pointed at `https://api.x.ai/v1`):

```python
import os
from openai import OpenAI

client = OpenAI(api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1")
answer = client.responses.create(
    model="grok-4",                                  # any Grok model your key can use
    input="Upload this BOM to ecadlib, triage it and tell me what is missing: ...",
    tools=[{"type": "mcp", "server_label": "ecadlib",
            "server_url": "https://<random>.trycloudflare.com/mcp",
            "authorization": os.environ["ECADLIB_MCP_TOKEN"]}],
)
print(answer.output_text)
```

A remote client cannot see your files, so it sends the BOM with `upload_bom` (the CSV text, or an `.xlsx` as base64)
and uses the path that comes back. A datasheet link in a BOM sent that way may only point to a public site: one into
your own network is not followed, because nobody at your computer chose it. For such links, open the BOM in ecadlib yourself.

Grok inside a desktop agent (Cursor, Cline, the Grok CLI and others that let you pick the model) uses stdio instead:
add ecadlib the same way as for Claude Desktop.

## HTTP mode and safety

```
ecadlib mcp --http [--host 127.0.0.1] [--port 8766] [--path /mcp] [--token ...]
```

A tunnel puts the server on the internet even though it listens on 127.0.0.1, so HTTP mode is locked down by default:

- Every request needs `Authorization: Bearer <token>`. The token comes from `--token` or `ECADLIB_MCP_TOKEN`; without
  either, ecadlib makes a new one at each start and prints it. Keep it secret: anyone with the URL and the token can
  use every tool you offer.
- `--no-auth` is only allowed on 127.0.0.1 or localhost, and then only requests addressed to a local name are answered.
  With `--no-auth`, a request from any web page (also one served from another port of this computer) is refused
  unless its origin was given with `--allow-origin`: an MCP client sends no `Origin` header.
- A `POST` must carry `Content-Type: application/json`, as every MCP client sends it. A web page's form or plain-text
  post, which a browser sends without asking the server first, is refused.
- A request from a web page (it carries an `Origin` header) is refused unless the page is on this computer or you
  allow it with `--allow-origin`. Only an origin given with `--allow-origin` gets the CORS answers a browser needs
  (the `OPTIONS` preflight and `Access-Control-Allow-Origin`), so only a page there can read the replies, and its
  requests need the token like any other (none with `--no-auth`).
- File arguments must be inside the workspace or a `--lib` folder. `--any-path` lifts that.
  A path on another computer (`\\host\share`, `//host/share`) is refused here and over stdio, also when a project in the
  workspace names one. A network folder works when you gave it to the server yourself with `--workspace` or `--lib`.
- Each request gets one JSON reply; nothing is streamed (no server-sent events), so there are no progress
  notifications over HTTP. A slow tool answers with a job, as over stdio (see "Slow tools").
- Offer fewer tools to a remote agent: `--tools read-only` changes nothing but its own reports in the workspace
  (parity, project BOM, where-used, the Altium 365 plan file when there is no librarian plan), and `--tools core`
  keeps only the BOM-to-library flow and leaves out the export tools.

claude.ai's web connectors need OAuth sign-in, which ecadlib does not offer. Use Claude Code or Claude Desktop.

## Choosing tools for smaller models

ecadlib has 58 tools ([every tool](#every-tool)). Frontier models handle that well. A small or local model does better with fewer:

| `--tools` | What the agent gets |
|-----------|---------------------|
| `all` (default) | every tool |
| `core` | the BOM-to-library flow: status, upload, triage, librarian, held parts, candidates, sign-off, AI quote and read, footprint preview, job status, the three free-read tools, `put_datasheet`, and the library into your tool: Altium 365 plan and push, `kicad_install`, `altium_dblib_sync` (27 tools) |
| `read-only` | only tools that change nothing |
| `triage_bom,held_parts,...` | exactly these (you can mix them with the sets) |

`ECADLIB_MCP_TOOLS` sets the same thing for clients where you cannot change the arguments easily.

The server also forgives the slips smaller models make. It accepts `null` for an optional argument, `"true"` or `"5"`
as text, an object sent as a JSON string, and a single name where a list goes. A wrong or missing argument comes back
as an error the model can read, naming the arguments the tool takes, so the model can try again.

## Every tool

The agent sees each tool's full description; this is the short version. "Core" marks the 27 tools that
`--tools core` keeps.

| Tool | What it does | What it changes | Core |
|------|--------------|-----------------|------|
| `workspace_info` | Show the workspace folder, indexed KiCad libraries, symbol/footprint counts, part sources and uploaded BOMs | changes nothing | yes |
| `upload_bom` | Put a BOM into the workspace when its file is not on this computer | writes in the workspace | yes |
| `triage_bom` | Check each BOM line against the library and part sources (in library, available, missing) | writes in the workspace | yes |
| `triage_history` | Past triages and their results, nothing looked up again | changes nothing |  |
| `preview_footprint` | Generate an IPC-7351B footprint from package dimensions without saving | changes nothing | yes |
| `approve_footprint` | Ask the person to save a generated footprint to the workspace library | may overwrite, or change something outside the workspace | yes |
| `preview_symbol` | Lay out an IC symbol with pins grouped by function | may overwrite, or change something outside the workspace |  |
| `export_altium_dblib` | Write the Altium DbLib for a BOM's release-checked ready parts | writes in the workspace |  |
| `altium_dblib_sync` | Sync the BOM's released parts into the user's own Altium DbLib folder | may overwrite, or change something outside the workspace | yes |
| `librarian_run` | BOM to library in one go | writes in the workspace | yes |
| `release_check` | Re-run the release check on a BOM's librarian plan | writes in the workspace | yes |
| `held_parts` | Parts the release check held in a BOM's librarian plan | changes nothing | yes |
| `part_candidates` | Ranked symbol or footprint candidates for one plan part | changes nothing | yes |
| `choose_part` | Use a part_candidates id for one half of a plan part | writes in the workspace | yes |
| `approval_status` | Sign-off state of a BOM's librarian plan | changes nothing | yes |
| `approve_part` | Ask a person to approve or reject one plan part | writes in the workspace | yes |
| `open_ecadlib_page` | Open ecadlib's page for this workspace in the person's browser | writes in the workspace |  |
| `edit_footprint` | Show a held part's datasheet footprint, or ask the person to edit it (as `ecadlib fp-edit` does) | writes in the workspace |  |
| `find_duplicates` | Duplicate parts, footprints and symbols across the plan and workspace libraries | may overwrite, or change something outside the workspace |  |
| `datasheet_estimate` | How many parts still need a datasheet read, and its cost with your API key | changes nothing |  |
| `datasheet_batch` | Read every missing part's datasheet with your API key in one half-price batch | writes in the workspace |  |
| `cross_checks` | Which datasheet-read parts of a BOM's plan were cross-checked against a second source | changes nothing |  |
| `library_parts` | A BOM's library part by part in plain words: ready, held or awaiting sign-off | changes nothing | yes |
| `build_altium_models` | Write Altium .PcbLib files for the ready parts' footprints found in the KiCad libraries (after `librarian_run`): loose files to look at, the parts themselves go with `export_altium_dblib` or `altium365_push` | writes in the workspace |  |
| `altium365_plan` | Plan an Altium 365 release for a BOM the librarian has run for | changes nothing | yes |
| `altium365_push` | Release a BOM's ready parts into an Altium 365 workspace and update parameters of parts already there | may overwrite, or change something outside the workspace | yes |
| `upkeep_run` | Library upkeep: lifecycle, KiCad upstream changes, Altium 365 drift | may overwrite, or change something outside the workspace |  |
| `file_formats` | Which workspace files are in an older or newer ecadlib format | may overwrite, or change something outside the workspace |  |
| `rebuild_check` | Prove a BOM's library is reproducible | changes nothing |  |
| `project_bom` | Read the BOM straight from an Altium project | changes nothing |  |
| `where_used` | Scan folders of Altium projects for where each part is used | changes nothing |  |
| `propose_rules` | Propose the library rules (ecadlib.toml) from your own libraries and BOMs | changes nothing |  |
| `save_rules` | Write ecadlib.toml once you agree to the proposal | may overwrite, or change something outside the workspace |  |
| `learn_house_style` | Learn the user's house style from their library so new parts match it | writes in the workspace |  |
| `house_style` | Show the learned house style, or add direction to it | may overwrite, or change something outside the workspace |  |
| `check_house_style` | How far each part of a BOM's librarian plan is from the house style, per part and field | changes nothing |  |
| `apply_house_style` | Adapt a BOM's plan to the house style | may overwrite, or change something outside the workspace |  |
| `visual_check` | Ask the model whether our footprint and symbol match the datasheet drawings | writes in the workspace |  |
| `ai_quote` | Cost of reading the datasheets with your API key, sending nothing | changes nothing | yes |
| `ai_read` | Read the datasheets ai_quote priced, after you agree to the cost | writes in the workspace | yes |
| `assistant_reads` | Free datasheet reads for you, the assistant: no API key, nothing billed | writes in the workspace | yes |
| `assistant_read` | One datasheet read: the task, the answer schema and the pages as pictures | changes nothing | yes |
| `assistant_answer` | Save your answer to one datasheet read | writes in the workspace | yes |
| `put_datasheet` | Hand ecadlib a part's datasheet PDF (a link or the file itself) | writes in the workspace | yes |
| `house_style_guide` | Have the model write the house style guide, after you agree to the cost | writes in the workspace |  |
| `job_status` | Wait for, or cancel, a slow tool that answered with a job id | writes in the workspace | yes |
| `list_example_specs` | Return the example package specs | changes nothing | yes |
| `workspace_status` | One-screen workspace summary | changes nothing | yes |
| `doctor` | Check the setup: Python, packages, tools, API key names, the rules file | changes nothing | yes |
| `list_plugins` | Installed part-source and exporter plugins and their order | changes nothing |  |
| `plugin_export` | Run an exporter plugin on the librarian plan of a BOM | writes in the workspace |  |
| `export_parts` | Write a BOM's parts table with stable columns | writes in the workspace |  |
| `kicad_dblib` | Write the library as KiCad files plus a KiCad database library | writes in the workspace |  |
| `kicad_install` | Put the BOM's library into KiCad itself for every project | may overwrite, or change something outside the workspace | yes |
| `parity` | Check that the BOM's KiCad and Altium libraries match, read back from the files | changes nothing |  |
| `tool_packages` | Package the library for KiCad's plugin manager and Altium | writes in the workspace |  |
| `altium_menu` | Write the 'ecadlib' menu for Altium Designer into altium_menu/ | writes in the workspace |  |
| `altium_put_in` | Hand parts to the Altium Designer open on this Windows PC | may overwrite, or change something outside the workspace |  |

## Slow tools

A full librarian run on a big BOM takes minutes, longer than some clients wait. A call that is not done after
`--wait` seconds (default 45) answers with a job instead:

```json
{"job": "3-9f2c41aa0b17", "state": "running", "tool": "librarian_run", "done": 12, "total": 40,
 "next": "Still running. Call job_status with id '3-9f2c41aa0b17' to wait for the result (up to 45 s per call)."}
```

The agent calls `job_status` with that id until it gets the result. `job_status` with `cancel: true` stops the job at
its next part, and finished parts are kept. While a job changes a BOM's library, another call that changes that BOM
waits for it, up to `--wait` seconds, and then runs; if the job is still going by then, the call answers "not run yet"
with the job's id. Reading, and saving a first answer to a datasheet read, does not wait. Jobs live in the server's memory, so restarting the server forgets them,
but the work they finished is saved.

Over stdio the server answers calls side by side (at most 16 at once), as it does over HTTP: a ping, the tool list or a
quick call never waits behind a slow one, and answers can come in another order than the calls. A script that needs one
call's result for the next must wait for the answer before it sends the next.

Progress notifications work over stdio only. A client that asks for progress (a `progressToken`) gets them while it
waits. Over HTTP (`--http`) there are none: the server answers each
request with one JSON reply and does not stream, so an HTTP client sees the job's progress in the job answer and in
`job_status` instead.

When the client gives up on a call (its own timeout, or you stop it) and sends `notifications/cancelled`, over stdio or
HTTP, the call answers nothing and its job is asked to stop, as with `job_status` `cancel: true`. The tools that
report progress (`librarian_run`, `assistant_reads`, `ai_read`, `learn_house_style`, `house_style_guide`) stop at
their next part and keep the finished ones; any other tool cannot be stopped halfway, so it finishes in the background
and `job_status` lists it. Cancelling a `job_status` call only stops that wait, not the job it watches. Over HTTP a
cancel reaches only calls sent with the same `Mcp-Session-Id`.

## Long answers

An answer longer than `--max-chars` (default 80000 characters, about 20k tokens; 0 = never) comes as a page that is
still whole JSON: its long list is cut to what fits, every other key (the counts above all) stays, and `cut` comes first:

```json
{"cut": {"list": "held", "shown": 91, "of": 998, "offset": 0, "next_offset": 91, "job": "2-754231be0346",
         "how": "only 91 of 998 `held` are here (from 0): the others exist and are not shown, ..."}, "held": ["..."]}
```

`job_status` with that job id and `offset` gives the next page of the same answer; the tool does not run again. (The
server keeps the last 20 finished jobs; after that, or after a restart, call the tool again.) The tools
with a long list also take `offset` and `limit` themselves, and their answer then has a `page` with the total and the next
offset. A single text that is too long is cut in the middle and says how much is missing.

## Money

`librarian_run` never pays for a model. When some parts can only be finished by reading their datasheet, it returns
the price as `ai` (the model, about how much, at most how much). The agent shows that to you, and only after you say
yes does it call `ai_read` with the amount you approved. The reads are capped to that amount, and refused if the
estimate has gone up since. The house style guide works the same way: `learn_house_style` with `ai` returns a quote,
and `house_style_guide` spends it. `datasheet_batch`, `visual_check` and `apply_house_style` with `ai` are held the
same way, by the server and not only by their descriptions: each needs `approved_usd`, the amount you said yes to, and
is refused without it, when it is less than the quote, or when the quote is over your limit and `over_limit_ok` is not
set. The quotes come from `datasheet_estimate` (its `ai`, for `datasheet_batch`; a `sync` read costs full price, and
`datasheet_batch` with `sync` but no `approved_usd` refuses with that quote), `visual_check` with `render_only` (its `ai`) and `apply_house_style` with `ai` but no
`approved_usd` (its `ai`: nothing is sent). A server started with `--offline` makes no model call at all. See
[api-keys.md](api-keys.md) for where your key lives.

## What only you can grant

An agent cannot write its own approval. These things are yours alone, and the server does not take them from the
arguments of a tool call:

- **A paid run.** The amount the agent passes as `approved_usd` is not your yes. A paid tool starts at once only
  within a cap you set yourself on the setup page ("Paid runs your assistant starts"; it is kept in your own
  settings, never in a workspace), and never for a model with no known price or above the `ecadlib.toml` limit.
  A spending limit in an `ecadlib.toml` never lets a run start on its own: that file can have come with someone
  else's project. Otherwise the call answers with a request for you: answer it on the ecadlib page, under
  **Waiting for your answer** (`ecadlib confirm ID --workspace ...` shows it). Yes grants the quoted
  amount once, for a day; the agent then calls the tool again. The request names the parts to be read, and your yes
  is for those parts only.
- **Release anyway.** `release_check` with `allow` releases nothing. It writes the request down; on the page you see
  why each part is held and type your reason, and the part is released under your name (who, when and why go into
  the library's ledger). `ecadlib review` does the same without the agent.
- **Writing out held parts.** `export_parts`, `kicad_dblib` and `tool_packages` with `include_held` write nothing
  on their own: the call answers with a request listing the held parts and why each is held. Your yes on the page
  lets that tool write them once, within a day. Without `include_held` they run as before. (Merging
  duplicates and upkeep still run on the agent's word.)
- **Publishing to Altium 365.** `altium365_push` with `dry_run` false sends nothing until you say yes on the page,
  each time. The page shows the workspace, the parts that would be sent and the parts left out with the reason. Your
  yes is for one push of those parts as they are: when a part or the workspace changes, you are asked again. Your own
  push from Altium or the command line asks nothing more.
- **Sign-off.** `approve_part` records nothing by itself either: your yes on the page records the approve or reject
  under your name. A symbol or footprint your assistant picks with `choose_part` is built, but the part stays held until
  you release it, or pick that half yourself on the page. On a part that is already released, the change waits for
  `ecadlib part approve`.
- **Changes outside the workspace.** `kicad_install` and `altium_dblib_sync` (see
  [Putting the library into KiCad or an Altium DbLib folder](#putting-the-library-into-kicad-or-an-altium-dblib-folder))
  only show what they would change until you say yes on the page, and then write only the files they showed.
  `altium_put_in` asks before it writes your Altium library folder (see
  [Altium open on the same PC](#altium-open-on-the-same-pc)).
- **Footprint edits.** A held part whose datasheet prints no hole (or names its pads T, R, S) is fixed with
  `edit_footprint`, the MCP form of `ecadlib fp-edit`. `show` lists the pad table and what the check says. A hole size,
  renumbered pads or pads on one net are your check against the datasheet, so the call only asks: your yes on the
  page saves the edit under your name. The agent then runs `librarian_run` on that part to build it, and the part
  still waits for your sign-off.
- **Saving a footprint or a symbol into the workspace library.** The librarian takes a footprint of the workspace
  library ahead of KiCad's library and the standard package table, for every BOM line that names it, and for every
  line that has its package and names no footprint of KiCad's library or the standard table (an empty cell, `0603`,
  a name no library has), and releases the part with it. A line that names a KiCad or standard-table footprint
  exactly (`R_0603_1608Metric`) keeps that one, whatever the workspace holds under another name. So
  `approve_footprint` saves nothing by itself: the call writes a request, and the page shows the name, the pad count,
  pitch, land span and body, each pad's number and place (so a land with its numbers turned is seen), every value it
  was made from, whether the workspace, KiCad's library or the standard table already has a footprint of
  that name, and which parts of the workspace's plans would take it. That list is worked out each time the page shows
  the request, from the plans as they are then (for each part: the footprint cell and package of its BOM line, asked
  of the same selection the librarian uses). It does not read the libraries you gave with `--lib`, and a BOM the
  librarian has not run for has no plan, so other lines of the same package may take the footprint too; the page
  says so. Your yes saves it; the agent has nothing more to call. A name that KiCad's library or the standard table
  already has (`R_0603_1608Metric`) is refused outright over MCP, and again when you answer: it would replace a
  trusted land for every BOM. Save such a footprint yourself, in the page's footprint generator or on the command
  line, which work as before. A 3D model on a network path is refused over MCP. `preview_symbol` with `save` asks the same way before it writes a `.SchLib`; the page
  lists the pins it would save (number, name, type; the first 100, then a count), and the save is refused when the
  pins are not the ones the request counted.

Your yes is for what you were shown. The page sends back, with the answer, a fingerprint of the request exactly as
it showed it (its text, the hold reasons, what Yes does); if the request file or the part's hold reasons are
different by the time you click, the answer is refused and the page shows the request as it is now. A release
anyway, a sign-off and an OK to write held parts are also tied to the content of each part they name: if the agent
rebuilt a part after asking (for example by replacing a datasheet answer), the old request is refused and dropped,
an OK already given no longer counts, and the agent has to ask again.

`ecadlib confirm` without an ID lists what is waiting; with an ID it shows that request and says where to answer
it. It no longer takes an answer at the terminal: an agent with a shell could run it under a pseudo-terminal and type
`yes` itself. The page takes the answer only in a tab ecadlib opened itself (ecadlib's window: Open ecadlib, or
`ecadlib start`), never from the key your own programs use or a page opened with it (`ecadlib ui --no-browser`'s
link, a menu's link). A page that cannot take the answer (one a second `ecadlib start` or the Altium / KiCad menu
opened) shows the request without a Yes button and says where to answer: press Open ecadlib in the small ecadlib
window, or, when ecadlib was started by a menu and has no window, stop it and run `ecadlib start`. Requests lapse
after a day. One yes is one call, also when two calls come at the same moment. At most 50 requests wait in a workspace:
after that the agent is told to wait until you have answered some. Asking the same thing again keeps its request.

What this does not do, said plainly: the page confirm stops an agent that has only MCP (Claude Desktop, a remote
agent over HTTP). It does not stop an agent that has a shell on your account (Claude Code, Codex in a terminal). With
a shell the command line does the same things with no page at all (`ecadlib release-check --allow`,
`ecadlib approve`, `ecadlib fp-edit`, saving a footprint), the page's older routes (release anyway, sign-off and a
paid read from the parts list) accept the key that any program of yours can read, and such an agent can also start
ecadlib with a browser setting of its own or drive your browser. Nothing on one account can stop that. The page makes
sure an agent cannot answer by accident or by typing `yes`; it is not a wall against an agent set on getting around
it. If releases must be a person's, do not give the agent a shell on the account that makes them.

`save_rules` takes only harmless settings from an agent: naming, folders, BOM columns, symbol style, parameter
names and defaults (not of a required parameter), supplier slots, the assembly / 3D body / silkscreen / designator
layers (overlay or mechanical layers only), footprint density and `[style] apply`. A changed BOM column map
(`[bom.columns]`) decides which cell is the part number, so it is saved only after your yes on the page, which shows the
old and the new columns. The same goes for a value written into every new part (`[parameters.defaults]`, which could put
one voltage on every capacitor) and for the fields a part must have (`[parameters] required`): one question for all of
them. A release gate may be made stricter. Everything else (model prices
and profiles, the datasheet checks and folder, sources, providers, where requests and keys go,
spending limits) is refused: edit `ecadlib.toml` yourself, or use the rules page.

## Putting the library into KiCad or an Altium DbLib folder

Without these two tools the library stayed in the workspace, and you ran `ecadlib kicad-install` or
`ecadlib dblib-sync` yourself. Both tools write outside the workspace, so both work in two steps:

1. **The dry run** (the default) writes nothing outside the workspace. It lists exactly what would change.
2. **The real run** (`dry_run: false`) writes nothing on the agent's word. It answers with a request that you answer on
   the ecadlib page, under **Waiting for your answer**. The page lists every file the change writes or deletes. After
   your yes the agent calls again with the same arguments, and that change runs once, within a day. ecadlib makes a
   fresh dry run first: if it would now write other files or other content (KiCad's tables changed, a part was
   rebuilt), nothing is written and you are asked again.

`kicad_install` (`bom`, optional `kicad` such as `9.0`, `uninstall`) is `ecadlib kicad-export --install` for an agent.
The dry run exports the BOM's released parts into the workspace's `kicad/<BOM>/` folder. It then lists each KiCad
version and settings folder it found, the `sym-lib-table` and `fp-lib-table` rows it would add, update or remove,
the path variable in `kicad_common.json`, and each file with the backup copy kept first (`*.ecadlib-bak`). A row of
your own with the same name is never replaced. Close KiCad before the real run and restart it afterwards.

`altium_dblib_sync` (`bom`, `to`: the DbLib folder as an absolute path; optional `name`, `svn`, `prune`, `win_dir`)
is `ecadlib dblib-sync` for an agent. The dry run lists the files it would write or delete in that folder and the
parts it leaves out, each with why: held, no model, or a file open in Altium or Excel. With each model file come its
build recipe and 3D files, and the folder gets `ecadlib_sync.json`, `NOTICE.txt` and a lock file. It never runs svn
commit. `export_altium_dblib` still writes a DbLib into the workspace with no question asked. `win_dir` must be a folder on a local drive of the Altium PC; the
page names it before you answer (a network share is yours to set, with `ecadlib dblib-sync --win-dir`). A server started
with `--confine` (the default over HTTP) takes a `to` inside the workspace or a `--lib` folder only.

## Altium open on the same PC

With Altium Designer open on the Windows PC where `ecadlib mcp` runs, the agent can hand parts straight to it with
`altium_put_in`: `mpn` for one part (like the menu's *Add part from MPN*), or `bom` for a BOM in the workspace (like
*Fill the library*).

First install the ecadlib menu in Altium: press **Add to Altium** on ecadlib's setup page (`ecadlib start`), or run
`ecadlib altium-menu build --out <folder>` and, with Altium closed, `ecadlib altium-menu install-menu --out <folder>`.
The tool uses only the menu your setup installed. A menu built by an older ecadlib is refused until you build it again,
because only a new one asks you before it puts in an agent's parts.

What happens:

1. The job writes your Altium library folder, and Altium shows new parts of a library it already uses at once. So the
   call first only asks: the ecadlib page names the part or BOM and the folder, and nothing is written before your
   yes. The agent then calls again with the same arguments. One yes is for one call, within a day, and for that part
   number or that BOM as it was.
2. ecadlib makes a job in the menu's `jobs` folder, as the menu does, and runs it here with the menu's settings: its
   workspace, its library folder, and no paid model. A part that is held, waiting for sign-off or already in the
   library is reported back and Altium is not asked.
3. The job is then left as *Keep working* leaves one, and ecadlib asks the running Altium to finish it.
4. Altium asks you whether to put it in. Yes opens the ecadlib dialog on the result, and Altium builds the library
   files and installs the library again. No skips it; the agent is told. The files stay in the library folder.

The menu itself, used by you, works as before and asks nothing more.

When Altium is busy (a dialog is open), ecadlib waits up to two minutes and then says so; the agent can call again
with the `job` it was given. When Altium is closed, the next ecadlib menu entry offers the job. ecadlib never starts
Altium, the tool does nothing on Linux or macOS but say so, and it never releases to Altium 365: a menu whose
workspace names an Altium 365 workspace is refused (use `altium365_plan` and `altium365_push`).

## Other limits

- Answers longer than `--max-chars` (default 80,000 characters, about 20,000 tokens) come as a page that
  says so (see Long answers). `library_parts` also takes `part` and `status` to ask for less. Claude Code stops reading at about
  25,000 tokens.
- Nothing but protocol messages goes to stdout, even when a tool starts kicad-cli or pdftoppm. Logs go to stderr.
- Protocol versions 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25. The server offers tools and prompts; it
  answers resource list requests with empty lists.

## Tests

`tests/test_mcp_clients.py` checks every tool schema against what Codex and OpenAI-style APIs (xAI's included) accept,
the argument fixes, slow-tool jobs, the money rule, stdout, and the HTTP transport. When the official `mcp` Python SDK
is installed, its stdio and HTTP clients drive the server end to end. The schema check runs on every tool, so a new
tool with an untyped argument fails the tests.

`tests/test_mcp_prompts.py` checks the prompts: listed, filled with the BOM, naming only real tools, and refused
cleanly when unknown or missing their BOM.

`tests/test_mcp_assistant_reads.py` runs the free reads over MCP from start to finish with a paid key set and any
send to a model API made to fail: list the reads, take one (page pictures, no `structuredContent`), refuse a wrong
answer and save a right one, answer the cross-check and the pinout read, then check the part is built from the
datasheet with nothing billed.
