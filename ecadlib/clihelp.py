"""`ecadlib <command> -h` polish, applied by ecadlib/cli.py to whatever parser the command builds:

- every command and subcommand gets a one-line description (a subcommand without one takes its `help=` text, a
  command without one takes its line in cli.COMMANDS);
- every command's help ends with a few examples (EXAMPLES below), so a new user can copy a working line.

Done from the outside (a wrapper around ArgumentParser.parse_known_args while the command runs), so the commands'
own modules stay as they are and `python -m ecadlib.<module>` still works. tests/test_firstrun.py walks the whole
argparse tree and checks every command has a description, examples and the common flag spellings."""
import argparse, types

EXAMPLES = {
    "init": ["ecadlib init                                   # questions: tool, library folders, workspace, sources",
             "ecadlib init --yes --tool kicad --lib ~/kicad/libs --workspace ws",
             "ecadlib init --from ~/altium/libs --yes         # also learn naming / parameters from existing libraries"],
    "demo": ["ecadlib demo", "ecadlib demo -o /tmp/try --tool kicad"],
    "kicad-pcm": ["ecadlib kicad-pcm out/librarian/plan.json -o out/pcm --name mylib",
                  "ecadlib kicad-pcm out/kicad -o out/pcm --kicad 7", "ecadlib kicad-pcm --plugin -o out/pcm"],
    "altium-menu": ["ecadlib altium-menu build --out out/altium_menu --workspace D:/ecadlib-ws --win-dir D:\\ecadlib-menu",
                    "ecadlib altium-menu add-part LM358DR --manufacturer TI --workspace D:/ecadlib-ws --result-file r.ini"],
    "kicad-menu": ["ecadlib kicad-menu run-job JOB --action add-part --project board.kicad_pcb --mpn LM358DR",
                   "ecadlib kicad-menu check-bom board.kicad_sch --no-open"],
    "altium-pkg": ["ecadlib altium-pkg out/librarian/plan.json --out out/altium_pkg --name mylib",
                   "ecadlib altium-pkg out/altium_models --out out/altium_pkg"],
    "testpack": ["ecadlib testpack --out altium_kicad_testpack"],
    "costs": ["ecadlib costs", "ecadlib costs --model gemini-3.8-flash", "ecadlib costs --all --md docs/costs.md --xlsx costs.xlsx"],
    "ai": ["ecadlib ai show", "ecadlib ai show --model qwen2.5:7b --detect", "ecadlib ai rails"],
    "rules": ["ecadlib rules check", "ecadlib rules check ecadlib.toml", "ecadlib rules show"],
    "style": ["ecadlib style learn --from ~/altium/libs           # learn your conventions -> house_style.json",
              "ecadlib style direct \"IC descriptions start with the function in capitals\"",
              "ecadlib style learn --ai --model qwen2.5:7b    # a model (here a local one) writes the guide from your direction",
              "ecadlib style check out/librarian/plan.json", "ecadlib style apply out/librarian/plan.json --ai --dry-run",
              "ecadlib style export-dataset -o train.jsonl --eval-share 0.1"],
    "ui": ["ecadlib ui", "ecadlib ui --lib ~/kicad/libs --workspace ws"],
    "mcp": ["claude mcp add ecadlib -- ecadlib mcp --lib ~/kicad/libs --workspace ws",
            "codex mcp add ecadlib -- ecadlib mcp --workspace ws --tools core",
            "ecadlib mcp --http --workspace ws    # for Grok through the xAI API (docs/mcp.md)"],
    "triage": ["ecadlib triage my_bom.csv -o out/triage", "ecadlib triage my_bom.csv --lib ~/kicad/libs --offline --json"],
    "altium-native": ["ecadlib altium-native write out/altium_pkg", "ecadlib altium-native compare out/altium_pkg"],
    "sources-check": ["ecadlib sources-check", "ecadlib sources-check --save out/sources-check --json"],
    "footprint": ["ecadlib footprint gen ecadlib/package_specs/soic8.json -o out/fp",
                  "ecadlib footprint compare out/fp/SOIC-8.kicad_mod ref/SOIC-8.kicad_mod"],
    "check": ["ecadlib check out/fp/*.kicad_mod"],
    "fp-edit": ["ecadlib fp-edit out/lib/plan.json --part NLJ2MDXX-V show", "ecadlib fp-edit out/lib/plan.json --part NLJ2MDXX-V rename 1+=1 1-=2",
                "ecadlib fp-edit out/lib/plan.json --part SIC431A same-net 27,28",
                "ecadlib fp-edit out/lib/plan.json --part GBU4A hole"],
    "footprint-bench": ["ecadlib footprint-bench --offline", "ecadlib footprint-bench --json bench.json"],
    "eval": ["ecadlib eval sets", "ecadlib eval run --set kicad-v1 --limit 5 --offline", "ecadlib eval compare runA.json runB.json",
             "ecadlib eval gate", "ecadlib eval golden --update", "ecadlib eval scoreboard"],
    "dblib": ["ecadlib dblib out/lib/plan.json -o out/altium", "ecadlib dblib my_bom.csv -o out/altium --draft"],
    "altium-lib": ["ecadlib altium-lib pcblib specs/SOIC-8_3.9x4.9mm_P1.27mm.json -o out/altium", "ecadlib altium-lib dump x.PcbLib"],
    "altium365": ["ecadlib altium365 plan my_bom.csv -o out/a365/plan.json", "ecadlib altium365 push out/a365/plan.json --workspace https://acme.365.altium.com --dry-run"],
    "dblib-sync": ["ecadlib dblib-sync out/library/plan.json --to //server/libs/Components --dry-run"],
    "librarian": ["ecadlib librarian my_bom.csv -o ws/library",
                  "ecadlib librarian my_bom.csv --lib ~/kicad/libs -o ws/library --json",
                  "ecadlib librarian my_bom.csv --offline --sources standard   # no network, no API key"],
    "datasheet": ["ecadlib datasheet TPS62133.pdf --part TPS62133RGTR -o out/ds",
                  "ecadlib datasheet estimate ws/library/plan.json"],
    "release-check": ["ecadlib release-check ws/library/plan.json", "ecadlib release-check ws/library/plan.json --allow CH340C"],
    "kicad-export": ["ecadlib kicad-export ws/library/plan.json -o ws/kicad --name mylib"],
    "review": ["ecadlib review                                 # every held part in the workspace, one at a time",
               "ecadlib review ws/library/plan.json --part CH340C", "ecadlib review --workspace ws --yes   # print only, never ask"],
    "resolve": ["ecadlib resolve ws/library/plan.json list", "ecadlib resolve ws/library/plan.json --part CH340C show"],
    "upstream": ["ecadlib upstream check-kicad --offline"],
    "approve": ["ecadlib approve ws/library/plan.json status", "ecadlib approve ws/library/plan.json approve --part CH340C --user alice"],
    "confirm": ["ecadlib confirm --workspace ws", "ecadlib confirm K7Q2M9 --workspace ws"],
    "dedupe": ["ecadlib dedupe ws/library/plan.json", "ecadlib dedupe ws/library/plan.json --merge"],
    "step-gen": ["ecadlib step-gen SOIC-8_3.9x4.9mm_P1.27mm -o out/soic8.step", "ecadlib step-gen --check out/soic8.step"],
    "upkeep": ["ecadlib upkeep ws/library/plan.json", "ecadlib upkeep ws/library/plan.json --github issue"],
    "store": ["ecadlib store status", "ecadlib store get TI TPS62133RGTR",
              "ecadlib store share ws/library/plan.json -o store_share --by your-github-name",
              "ecadlib store report TPS62133RGTR --plan ws/library/plan.json --reason \"pad 1 is on the wrong side\""],
    "store-repo": ["ecadlib store-repo verify . --all", "ecadlib store-repo add . store_share"],
    "project": ["ecadlib project board.PrjPcb -o bom.csv", "ecadlib project check board.kicad_pro -o out/drift",
                "ecadlib project freeze board.kicad_pro", "ecadlib project scan board.kicad_pro --library ws/library",
                "ecadlib project check board.PrjPcb --workspace https://acme.365.altium.com --library ws/library"],
    "where-used": ["ecadlib where-used --projects ~/projects --part CH340C"],
    "part": ["ecadlib part status ws/library", "ecadlib part show ws/library AO3401A",
             "ecadlib part approve ws/library --part AO3401A --digest 3f2a9c41d0e8 -m \"new datasheet drawing\"",
             "ecadlib part history ws/library AO3401A", "ecadlib part revert ws/library AO3401A@2"],
    "visual-check": ["ecadlib visual-check out/fp/SOIC-8.kicad_mod --datasheet ds.pdf --pages 3 --render-only"],
    "symbol": ["ecadlib symbol pins.csv -o out/MCU.SchLib --preview out/MCU.svg"],
    "setup": ["ecadlib setup", "ecadlib setup --workspace D:/ecadlib --port 8766"],
    "start": ["ecadlib start", "ecadlib start --setup", "ecadlib start --no-window --no-browser"],
    "keys": ["ecadlib keys list", "ecadlib keys set ANTHROPIC_API_KEY", "ecadlib keys remove NEXAR_TOKEN"],
    "nexar": ["ecadlib nexar signin", "ecadlib nexar status", "ecadlib nexar signout"],
    "doctor": ["ecadlib doctor", "ecadlib doctor --workspace ws --lib ~/kicad/libs --json"],
    "status": ["ecadlib status", "ecadlib status --workspace ws --json"],
    "report-bug": ["ecadlib report-bug                    # show the last saved error, then open GitHub (you press Submit)",
                   "ecadlib report-bug --print            # only the text and the link", "ecadlib report-bug --clear",
                   "ecadlib report-bug --auto off         # stop automatic crash reports"],
    "completion": ["mkdir -p ~/.local/share/bash-completion/completions && "
                   "ecadlib completion bash > ~/.local/share/bash-completion/completions/ecadlib",
                   "source <(ecadlib completion zsh)"],
    "plugins": ["ecadlib plugins list", "ecadlib plugins export myexporter ws/library/plan.json -o out/x"],
    "notify": ["ecadlib notify show", "ecadlib notify test --event upkeep_changes"],
    "kicad-dblib": ["ecadlib kicad-dblib ws/library/plan.json -o ws/kicad --name mylib --export"],
    "kicad-install": ["ecadlib kicad-install ~/kicad-libs/mylib --dry-run", "ecadlib kicad-install ~/kicad-libs/mylib",
                      "ecadlib kicad-install ~/kicad-libs/mylib --uninstall"],
    "export-parts": ["ecadlib export-parts ws/library/plan.json --format xlsx -o parts.xlsx"],
    "parity": ["ecadlib parity ws/library/plan.json", "ecadlib parity ws/library/plan.json --kicad ws/kicad --altium ws/altium",
               "ecadlib parity survey --quick"],
    "stdparts": ["ecadlib stdparts resolve \"SOIC-8 3.9x4.9mm\"", "ecadlib stdparts coverage my_bom.csv"],
    "migrate": ["ecadlib migrate ws --check             # exit 1 when files need migrating or are from a newer ecadlib",
                "ecadlib migrate ws --dry-run", "ecadlib migrate ws                     # backups in .ecadlib_backup/"],
    "rebuild": ["ecadlib rebuild ws/library --check     # offline; exit 1 on drift",
                "ecadlib rebuild ws/library --check --keep /tmp/rb --json", "ecadlib rebuild ws/library"],
}


def _fill(parser, fallback=""):
    if getattr(parser, "_ecadlib_polished", False):
        return
    parser._ecadlib_polished = True
    if not (parser.description or "").strip() and fallback:
        parser.description = fallback
    for act in parser._actions:
        if isinstance(act, argparse._SubParsersAction):
            helps = {ca.dest: ca.help for ca in act._choices_actions}
            for name, sub in act.choices.items():
                _fill(sub, (helps.get(name) or "").replace("%%", "%"))   # help= is %-formatted, a description is not


def polish(parser, cmd, summary=""):
    """Descriptions everywhere under `parser`, and the examples for `cmd` at the end of its help."""
    _fill(parser, summary)
    ex = EXAMPLES.get(cmd)
    if ex and not getattr(parser, "_ecadlib_examples", False):
        parser._ecadlib_examples = True
        orig = parser.format_help
        text = "\nexamples:\n" + "".join(f"  {e}\n" for e in ex)

        def format_help(self):
            h = orig()
            return h if "\nexamples:" in h else h.rstrip("\n") + "\n" + text
        parser.format_help = types.MethodType(format_help, parser)
    return parser


class installed:
    """with installed(cmd, summary): the first parser the command parses with gets polish(); restored on exit."""
    def __init__(self, cmd, summary=""):
        self.cmd, self.summary, self.done = cmd, summary, False

    def __enter__(self):
        self.orig = argparse.ArgumentParser.parse_known_args
        me = self

        def parse_known_args(parser, *a, **k):
            if not me.done:
                me.done = True
                polish(parser, me.cmd, me.summary)
            return me.orig(parser, *a, **k)
        argparse.ArgumentParser.parse_known_args = parse_known_args
        return self

    def __exit__(self, *exc):
        argparse.ArgumentParser.parse_known_args = self.orig
        return False
