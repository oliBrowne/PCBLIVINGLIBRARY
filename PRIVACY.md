# Privacy

ecadlib runs on your own computer. It has no telemetry and no account. It sends data only to the services listed
below, and only when you use the feature that needs them. This project runs no server that receives anything from
ecadlib.

| Where | What is sent | When | How to turn it off |
|---|---|---|---|
| Your AI provider (Anthropic by default, api.anthropic.com; Claude through Amazon Bedrock, bedrock-runtime.REGION.amazonaws.com; OpenAI, api.openai.com; Gemini, generativelanguage.googleapis.com; OpenRouter, openrouter.ai; or a model on your own machine or at an address you set) | Datasheet pages and part numbers for parts no library has, and pictures of a generated footprint for the visual check. With a Claude key, the part number, maker and package go to Claude's web search for a part that has no datasheet, and for a ball-grid part whose datasheet does not list its balls, to find the maker's pin-out file (`[datasheet] web_search` and `web_search_pinout`, both on by default; `web_search = false` turns both off). Your API key goes with each request (with Bedrock, the request is signed with your AWS credentials instead). With `--read-with-assistant` ecadlib sends nothing to any AI service; what you hand your own assistant follows that assistant's terms. | Only when a part needs the datasheet reader or the visual check, and only to the provider you picked. When you check a key on the setup page, that key goes once to its own provider with a request for its list of models | Pick "No AI" on the setup page, or remove `datasheet` from `[sources] order` in `ecadlib.toml` |
| gitlab.com (KiCad's official libraries) | Requests for library index and footprint/symbol files | When looking parts up online | Run with `--offline`, or remove `kicad` from `[sources] order` |
| EasyEDA / LCSC (easyeda.com and its 3D model host modules.easyeda.com) | Part numbers (the part's LCSC number; for a 3D model, the model's id) | When looking parts up online | Remove `easyeda` from `[sources] order`, or set `[providers] unofficial = false` |
| JLCPCB's part search (jlcpcb.com), the jlcsearch parts index (jlcsearch.tscircuit.com, a community server run by a third party, tscircuit; not by JLCPCB, LCSC or this project) and LCSC's website (wmsc.lcsc.com, www.lcsc.com) | Part numbers: the manufacturer part number to jlcpcb.com and to jlcsearch.tscircuit.com, and the LCSC number they gave to lcsc.com. They take no key and no account; each sees your IP address | When a part search runs (checking a BOM, the librarian, `ecadlib lifecycle`), also when you have set no key at all: they are on by default and are asked after Nexar, DigiKey and Mouser | Set `[providers] unofficial = false` in `ecadlib.toml`, leave `jlcpcb_search` and `lcsc_search` out of `[providers] order` (or `--providers`), or run with `--offline` |
| The website a part's datasheet link points to (the maker's or a distributor's). For some makers ecadlib builds the link from the part number: ti.com, analog.com, aosmd.com, assets.nexperia.com, diodes.com, onsemi.com, st.com, nxp.com, molex.com, we-online.com, bourns.com, kingbrightusa.com, omronfs.omron.com, jst-mfg.com, nichicon.co.jp, sameskydevices.com, minicircuits.com, cdn.amphenol-icc.com, gct.co, allegromicro.com, espressif.com and suddendocs.samtec.com, and lcsc.com for a part with an LCSC number. A package drawing kept in a separate document is asked from nxp.com, analog.com or pdfserv.maximintegrated.com. When a distributor's copy keeps the maker's own file name, that file is also asked for at diodes.com, bourns.com, jst-mfg.com, schurter.com, ndk.com or abracon.com. Such a built link is asked for when no other link gave the datasheet, once | The request for the PDF: the link (it usually holds the part number, or the drawing's document number) and your IP address. A site that refuses ecadlib's own request is asked again with a browser's request headers and, if you installed `ecadlib[browser]`, by the Edge or Chrome on your computer, headless, in a fresh profile (none of your cookies or sign-ins). A link that Claude's web search found for a part is downloaded the same way | When a part needs its datasheet and it is not in your `[datasheet]` folder or downloaded before | Put the PDFs in the `[datasheet]` folder, run with `--offline`, or remove `datasheet` from `[sources] order`. `[datasheet] download = "plain"` keeps to ecadlib's own request |
| The Internet Archive (archive.org, web.archive.org) | A part's datasheet link, when it is a public web link | Only when none of the part's datasheet links gave a PDF (a dead link, or a site that refused the download). Never a link to your own network, an intranet name, or a link holding a user name, key or signature | Set `archive = false` under `[datasheet]` |
| DigiKey (api.digikey.com), Mouser (api.mouser.com), Nexar (api.nexar.com, with its sign-in at identity.nexar.com), SnapMagic, SamacSys | Part numbers, with your key | Only if you set that service's key: when a part search runs, and one test search for a well-known part when you check the key on the setup page | Do not set the key |
| Altium 365 (through Nexar: api.nexar.com, files.nexar.com, and the sign-in at identity.nexar.com) | The parts you push, with your token. Other Altium 365 commands send your token with a request for your workspaces or their components | Only when you push to Altium 365 or run another Altium 365 command (`ecadlib nexar signin`, `ecadlib altium365 workspaces`, `ecadlib lifecycle --a365`) | Do not set `NEXAR_TOKEN` and do not sign in |

Bug reports are never sent by ecadlib. When ecadlib hits an error it did not expect (a bug, not a wrong path or a bad
setting), it saves the error on your computer, in the `crashes` folder next to your stored keys (`%APPDATA%\ecadlib`
on Windows), keeping the newest 20. Before saving, it blanks out API keys, tokens, e-mail addresses, your user name, your computer's name,
your company's name in an Altium 365 address and your home folder. `ecadlib report-bug` (or **Report a bug** in the web UI) shows you that text and opens a GitHub issue
filled in with it, the ecadlib version, your OS and your Python version. Nothing leaves your computer until you choose
to open that link: the text then travels to GitHub inside the link so GitHub can show it to you, and it becomes a
public issue only when you press Submit. You can edit or delete any of it first. `ecadlib report-bug --clear`
deletes the saved errors.

Version 0.4.1 only (22 November 2026): it can ask you, once, after a crash in a terminal, whether to send error reports
to the project's website by itself; its setup page has the same switch. Unless you turned it on, it sends nothing. A
report holds the kind of error, the lines of ecadlib's own code it went through, which part of ecadlib was running, and
the ecadlib, Python and operating system versions, never the error's message, a part number or a project name. Each new
kind of error was to become a public issue in this project; none was ever made. The address that received these reports
was removed on 15 December 2026, so they no longer reach this project, and no other version sends them.

API keys you add on the setup page or with `ecadlib keys set` are stored only on your computer: on Windows they are
encrypted for your Windows account, elsewhere they are in a file only you can read. They are never written to your
library, your project files or `ecadlib.toml`.

The Windows installer changes only its own folder, the Start menu (and, if you tick them, a desktop icon and your
PATH). Uninstalling removes those. Your workspace and stored keys (`%APPDATA%\ecadlib`) are kept until you delete
them.
