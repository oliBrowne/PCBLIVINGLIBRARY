# BOMs and datasheets

Reading BOMs, the datasheet reader and BOMs straight from an Altium project.

On this page:

* [`bom_triage.py`: BOM triage](#bom_triagepy-bom-triage)
* [Integration inputs and outputs: `bom_inputs.py`, `kicad_dblib.py`, `parts_export.py`](#integration-inputs-and-outputs-bom_inputspy-kicad_dblibpy-parts_exportpy)
* [`datasheet.py`: datasheet reader (step 1 of the design)](#datasheetpy-datasheet-reader-step-1-of-the-design)
* [`altium_project.py`: BOM from an Altium project, and where-used](#altium_projectpy-bom-from-an-altium-project-and-where-used)

## `bom_triage.py`: BOM triage

```
python3 -m ecadlib.bom_triage examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints -o out/triage_sample_bom
python3 -m ecadlib.bom_triage examples/sample_bom.csv --lib examples/kicad_lib --lib out/footprints \
        --providers digikey,mouser,nexar,snapmagic,samacsys -o out/triage_sample_bom_stub_providers_only
python3 -m tests.test_offline
```

* **Headers:** headers are matched fuzzily and case-insensitively, using synonyms, word containment and difflib, with guards so "LCSC Part Number" is not taken as the MPN and "Mfr Part #" is not taken as the manufacturer. The header row is found automatically within the first 50 rows, so XLSX files with a title row work; this was tested with an XLSX that had renamed headers (`RefDes`, `MANUFACTURER PART NUMBER`, `lcsc#`). Malformed LCSC numbers are flagged.
* **Local library:**
  * `.kicad_sym` symbols are matched by MPN (symbol name or an MPN-like property), by `LCSC` property, or by value plus package for passives (`0.1uF` equals `100nF`, and `4k7` is understood).
  * The symbol's `Footprint` must resolve inside one of the indexed `*.pretty` folders.
  * A generated footprint counts when the package matches and the designator class agrees, so an LED 0603 is not given `R_0603`.
* **Statuses:**
  * `in_library`
  * `in_library (generated footprint)`
  * `available_easyeda` (symbol and footprint, with 3D reported separately)
  * `easyeda_footprint_only`
  * `needs_footprint_generation`
  * `unverified (source unreachable)`, which is kept separate on purpose so a network failure is never reported as "needs generation"
* **Providers** (`providers.py`, interface `lookup(line) -> SourceResult`, raising `NotConfigured`):

  Default order: `nexar,digikey,mouser,jlcpcb_search,lcsc_search,easyeda`. The official APIs come first; each is skipped with a
  "not configured" note until its key is set. None of them hands out symbol or footprint geometry, so they identify
  the part (maker, description, datasheet link, package, and the LCSC number when LCSC sells it) and the EasyEDA
  route or the datasheet reader supplies the CAD data.

  | provider | official? | auth needed | what it gives |
  |---|---|---|---|
  | `nexar` | yes (Octopart / Altium supply API) | OAuth2 client credentials (`NEXAR_CLIENT_ID/SECRET` or `NEXAR_SUPPLY_TOKEN`), GraphQL, quota-limited | MPN match, maker, description, best datasheet, LCSC number from LCSC's offer |
  | `digikey` | yes (Product Information API v4) | OAuth2 client credentials (`DIGIKEY_CLIENT_ID/SECRET`) | MPN match, maker, description, datasheet, package |
  | `mouser` | yes (Search API v1) | `MOUSER_API_KEY` | MPN match, maker, description, datasheet |
  | `jlcpcb_search` | **no**: anonymous JSON POST to `jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList` (from easyeda2kicad 1.0.1) | none | MPN → LCSC, only when no official source found the LCSC number; and what the BOM line's own LCSC number is, for every line that gives one |
  | `lcsc_search` | **no**: `GET https://jlcsearch.tscircuit.com/api/search?q={MPN}` (tscircuit's free community index of JLCPCB/LCSC parts) and, for each exact match, `GET https://wmsc.lcsc.com/ftps/wm/product/detail?productCode={LCSC}` (the JSON LCSC's own website reads) | none | MPN → LCSC with maker, package, description and LCSC's datasheet link; asked only while no LCSC number is known (JLCPCB's search refused or found nothing), and for what the BOM line's own LCSC number is when JLCPCB's search did not say. Exact MPN only; a maker is named only when every exact listing's product page was read |
  | `easyeda` | **no**: `GET https://easyeda.com/api/products/{LCSC}/components` with `Referer: https://easyeda.com/` | none | the symbol, footprint and 3D data (the only free source of ready CAD data) |
  | `snapmagic` | partner token only, no self-serve public API | | stub |
  | `samacsys` | account plus Library Loader or partner access, no documented public REST API | | stub |

  * The undocumented endpoints are on by default and always asked after the official APIs: many parts (often
    Chinese-made ones such as YXC crystals) are only on LCSC. `ecadlib init` asks whether to use them (`--no-unofficial`
    answers no); `[providers] unofficial = false` in `ecadlib.toml` keeps them out of triage, the librarian's EasyEDA
    source and the UI, and parts then come from your libraries, the KiCad libraries, the standard packages and the
    datasheet reader.
  * `ecadlib sources-check` asks both unofficial endpoints about known parts (NE555DR, LM358DR, RP2040) and checks the
    converter still gives the right pad and pin counts. `.github/workflows/sources-canary.yml` runs it every Monday and
    keeps the raw answers as an artifact, so a change on their side shows up as a red run, not as broken user parts.
  * easyeda2kicad 1.0.1 calls `/components` with no `?version=`. The `?version=6.4.19.5` suffix comes from older releases; I kept it, and the live runs with EasyEDA since have used it ([benchmark](benchmark.md)).
  * easyeda2kicad 1.0.1 also knows `pro.easyeda.com/api/components/searchByNumbers` (LCSC → v2 UUID, unauthenticated). Its other v2 endpoints are marked "requires auth" in its source.
  * I found no public, unauthenticated LCSC search endpoint. The `wmsc.lcsc.com` endpoints are undocumented.
* **HTTP:** `httpcache.py` caches 2xx and 404 responses on disk under `out/http_cache/`, keyed by a sha256 of method, URL and body, with a 7-day TTL. It allows at most one request per second per host (`--rate`), supports `--offline`, and returns network errors as data rather than exceptions. A cache filled on a machine with open egress can be copied over and replayed with `--offline`.

An answer that is empty or cut off is an error and is never kept. One that does not end within 5 minutes or 64 MB is
given up.

### What happened live (2026-10-13, from this sandbox)

The record of that one day. EasyEDA has answered live since: see the [benchmark](benchmark.md).

* **Blocked:** `easyeda.com`, `jlcpcb.com`, `pro.easyeda.com`, `modules.easyeda.com`, `lcsc.com`, `wmsc.lcsc.com`, `api.digikey.com`, `api.mouser.com`, `api.nexar.com` and `altium.com`. Every one was refused by the sandbox's egress proxy with a CONNECT 403 before any request reached the vendor. This is an environment policy, not a vendor response, so **the EasyEDA and JLC providers were not exercised against real responses here.** Their parsers are tested only with synthetic payloads shaped after easyeda2kicad's field paths (`tests/test_offline.py`).
* **Reachable:** `gitlab.com` (raw files and API), `pypi.org` and `raw.githubusercontent.com`. KiCad reference footprints and two public `.DbLib` examples were fetched from these.
* **Live triage result** (`out/triage_sample_bom.md`): 4 `in_library` (10k 0603, 100nF 0402, TPS62133 → generated VQFN-16, CH340C → generated SOIC-16) and 10 `unverified (source unreachable)`. AMS1117-3.3 matched a local symbol, but its footprint `Package_TO_SOT_SMD:SOT-223-3_TabPin2` is a KiCad stock-library footprint and was not indexed. Pass the KiCad system footprint directory as another `--lib` to resolve it.
* **Stub-only run:** with only the stub providers, nothing errors, so the same 10 lines land in `needs_footprint_generation`.
* **LCSC numbers in `sample_bom.csv`:** these were checked against each `lcsc.com/product-detail/Cxxxx.html` page using the assistant's web-fetch tool, outside the sandbox proxy. They were *not* checked through the EasyEDA endpoint, which was blocked.

  | LCSC | MPN on page | package |
  |---|---|---|
  | C8734 | STM32F103C8T6 | LQFP-48 |
  | C6186 | AMS1117-3.3 | SOT-223 |
  | C25804 | 0603WAF1002T5E | 0603 |
  | C1525 | CL05B104KO5NNNC | 0402 |
  | C165948 | TYPE-C-31-M-12 | |
  | C2913202 | **ESP32-S3-WROOM-1-N16R8** | |
  | C73973 | TPS62133RGTR | VQFN-16 3×3 |
  | C84681 | CH340C | SOP-16 |
  | C9002 | X322512MSB4SI | 3225 |
  | C15127 | AO3401A | SOT-23 |
  | C2286 | KT-0603R | LED 0603 |
  | C160404 | SM04B-SRSS-TB(LF)(SN) | |

  * C2913202 is the N16R8 module, not N8R8, which I had guessed first.
  * J3 (Samtec FTSH-105-01-L-DV-K) deliberately has no LCSC number.
  * U6 (TPS62162DSGR) has its LCSC number omitted to exercise MPN search. A search result suggests it is C40256, which I did not verify.
  * The lcsc.com pages for C8734 and C6186 show an "EasyEDA Library" section with symbol and footprint diagrams.

## Integration inputs and outputs: `bom_inputs.py`, `kicad_dblib.py`, `parts_export.py`

```
ecadlib triage board.kicad_sch --lib ... -o out/tri          # KiCad schematic, hierarchical sheets followed
ecadlib triage board.xml ...                                 # KiCad netlist / BOM XML (or the .net S-expression netlist)
ecadlib kicad-dblib out/lib/plan.json -o out/kicad --name mylib --export [--driver SQLite3]
ecadlib export-parts out/lib/plan.json --format csv|json|xlsx -o parts.csv
python3 -m tests.test_integration_io
```

* **BOM inputs** (every one gives the same lines `bom_triage` and the librarian already use):
  * `.kicad_sch` (KiCad 6 to 9): sub-sheets are followed, and a sheet file used twice counts twice with each instance's own references (KiCad 7+ `instances` paths, KiCad 6 root `symbol_instances`). Power symbols and parts marked "exclude from BOM" are left out, "Do not populate" becomes DNP, the units of a multi-unit part count once, and identical parts are grouped (`R1, R2, R30`, quantity 3). Custom fields (`MPN`, `Mfr Part #`, `LCSC`, ...) are matched like CSV headers; when sheets use different names for the same field, each part takes the first one it has. A sub-sheet on a network path (`\\server\share\...`) is refused, unless the schematic itself was opened from that share: copy the file next to the schematic and set the sheet's file to the copy. KiCad 5 `.sch` files get a clear "save it in KiCad 6+" message.
  * A KiCad or Altium line gets the checks a CSV line gets (2026-12-21 audit; `bom_triage._check_rows`, one function for every reader). A field or parameter that no BOM field reads is kept with its line (`other_cells`), as an unread CSV column is: a maker's part number in it holds the line, two parts that differ only there (16 V and 50 V) are two lines and are held, and its words count (`Tantalum`, `NTC`; in a note, a thermistor, varistor or trimmer counts when the note says the part is one, `NTC, 10k at 25C`, not when it speaks of one beside it, `NTC pull-up`, `near the varistor`). The symbol's own name (`Device:Thermistor_NTC`, Altium's `Cap Pol1`) is the line's LibRef, so a resistor or capacitor with no part number is released only when it is drawn with the plain symbol. In one thing a schematic's line is stricter than a CSV's: a part number field that does not hold one maker's part number (a DigiKey order number, `A, B`, `10uF`) holds the line, one that is not fitted too. Not kept: KiCad's bookkeeping fields (`Sheetname`, `Sim.*`, `ki_*`) and what Altium's libraries say about the library entry (`LatestRevisionDate`, `Publisher`, `ComponentLink1URL`, ...). Tests: `tests/test_audit1221_schematic_inputs.py`.
  * KiCad netlist / BOM exports: the XML from `kicad-cli sch export netlist --format kicadxml`, `sch export python-bom` and Eeschema's BOM generator, and the S-expression `.net`. Picked by content, so other `.xml` files are not taken for one; an XML with a DOCTYPE or ENTITY is refused.
  * Old Excel 97-2003 `.xls` workbooks are read with `xlrd` (BSD-3, a dependency since 2026-12) the same way as `.xlsx`: a cover or notes sheet before the BOM, title rows, `[bom] columns` house headers, hidden sheets and hidden columns left out, merged cells filled down, two-row headers, numbers as typed (`1e-07` F reads as `100n`, `1050170001` without `.0`), and a `Total` footer. An install from before then says `pip install xlrd` (or save the BOM as `.xlsx` / CSV). A text file named `.xls` (web tools save those) is still read as text, and an HTML one as the HTML table it is (next point). Fixtures: `tests/fixtures/bom_inputs/*.xls`, written by `make_xls_fixtures.py` there (xlwt, not a dependency); `tests/test_bom_xls.py` also checks that LibreOffice's `.xlsx` of each one reads the same lines, when LibreOffice is installed. An Altium DbLib whose table is an `.xls` (`Excel 8.0`) is read by `ecadlib init` too.
  * An HTML BOM page (`.html` / `.htm`, or HTML saved as `.xls`) is read from its one table with a BOM header (a Designator column beside an MPN, Value, Footprint, Description or Qty column): KiCad's `bom2grouped_html` script, KiBoM's HTML output and Altium's HTML BOM export. Header cells may be `<th>` or `<td>`; a `colspan` / `rowspan` leaves empty cells as an unmerged spreadsheet cell does, so a header two rows deep (`Manufacturer` over `Name | Part Number`) reads like the Excel one; `<script>` and `<style>` text is never a cell. A `rowspan` ends with its `<thead>` / `<tbody>`, as in a browser. Refused rather than guessed: a page with two BOM tables (fitted + not fitted, a BOM + a placement list: "save the one you want as CSV"), and a table with a cell that cannot be read for sure (a span over 64, more than 256 columns, a nested table, a form field, struck-out, superscript or hidden text inside a cell). A page with no BOM table (an interactive BOM keeps its data in a script; a glossary) and Excel 2003 XML are still refused with "open it in Excel and save it as .xlsx or CSV". Tests: `tests/test_real_boms_1206.py`.
  * Very long cells (2026-12-06 review): a cell of a column ecadlib reads is read up to 1,000 characters (part number, value, footprint, maker, quantity, LCSC number), a description or a datasheet link up to 4,000, and a designator list up to 32,767 (the most a spreadsheet cell holds; a line of thousands of decoupling capacitors is fine). A longer cell is left out and its line is held, naming the column and asking to shorten the cell: such a cell was never a part number, and the pattern searches took minutes on it. A row that names no part without the cell (a long note under the table) is left out as before. The fields of a KiCad schematic or netlist and the parameters of an Altium project are held to the same lengths (`bom_triage.cap_lines`, applied to the lines of every reader). `bom_triage.CELL_MAX`, `CELL_MAX_BY_FIELD`.
  * A damaged `.xlsx` (compressed data cut off or changed by a broken download) gives "not a readable Excel workbook", as a file that is no workbook does.
  * `.xlsx` without openpyxl: when openpyxl is missing, the workbook is read with `zipfile` and ElementTree (shared and inline strings, sparse cells, numbers written the same way as before). pandas is still a dependency.
  * The separator of a text BOM (comma, semicolon, tab or `|`) is the one under which a BOM header is found in the first 50 lines, else the one that gives the most lines of one width: a page of notes above the table, with commas of its own, no longer decides it. A Markdown table reads too, without the rule under its header; a `|---|` rule under a BOM header makes `|` the separator, whatever commas the text has.
  * Every table of a file is read by its own header row: a further Markdown table, and a second table on a sheet whose columns stand in another order. A further table that names no parts (`Decision | Choice`) is left out, and so is one whose heading says its parts are not the board's (`Rejected`, `Do not use`, `Not fitted`, `Alternatives`, `Changes`); both are said on the terminal.
  * CSV: comma / semicolon / tab / pipe and UTF-8 (with or without BOM), cp1252, latin-1 and UTF-16 were already detected; they are now pinned by fixture files in `tests/fixtures/bom_inputs/`.
  * One column for the maker and the part number (`Manufacturer/MPN`, `Mfr / MPN`, `Manufacturer & Part Number`, as PocketBeagle's BOM has): `YAGEO RC0402FR-071KL` is read as the maker YAGEO and the part RC0402FR-071KL. `MTCONN MCTF-0403, Suntech ST-TF-003A` is the first maker's part, with the second named as an alternate. A header without the `/`, `&` or `and` (`Manufacturer Part Number`) is the MPN alone, as before.
  * A word or a mark in the part number cell is no part number: a cell with no digit in it (`Fuse`, `Polyfuse`, `same`, `,`), a spreadsheet error (`#N/A`), the name of a generic schematic symbol (`D_Zener`, `Conn_01x04`), a bare chip size (`1206`) or the name of a land (`D_SMA`). The line reads as with an empty cell, the text is kept as its library reference when it has none, and a note says so. Every reader and rule asks one function, `bom_triage.no_part_number`; `drop_non_part_number` takes the text out of the line. A part that ends with no part number is held and the hold quotes what was typed: the few real part numbers with no digit (RF Solutions' `CON-SMA-EDGE-S`, TE's `FSMSMTR`) are held that way. A resistor or capacitor that needs no number is held when the cell says more than the name of its kind (`Tantalum`, `Array`, `same`, a chip size its footprint does not have), whether or not the line has a library reference; `RES`, `Capacitor`, `CAP`, `-`, `n/a`, `generic`, `std`, `SMD` and `any (within parameters)` do not hold it.
  * A column headed just `Part` is the part number only when no other column can be. KiBoM writes the schematic symbol's name there (`R`, `C`, `D_Zener`): when two cells and a quarter of the column are such names, the column is read as the library reference, and as the part number only on the lines whose Value starts with the same name or whose resistor or capacitor code gives the line's value and size (`RC0603FR-0722KL` on a 22k 0603). Another part number there holds a line that has none, and the hold names it.
  * An order number typed as the Value of a resistor or capacitor (`CL05B104KO5NNNC`, `0.1uF - CC0805KRX7R9BB104`) is the part number of a line that has none, when the maker's code gives the line's value and size. On any other part the hold says which number stands under Value.
  * The maker's own column (`Mfg PN`, `Manf PN`, `Maker Part Number`) stays the part number while one cell of it is one, however many hold `-` or `Generic`. An `Old`, `Original`, `Previous`, `Other` or `Alt` number column is never the part number, nor `Alt LCSC` the LCSC number.
  * Two columns for the Value or the Footprint (the same header twice, `Old Value` and `New Value`, `Original`, `Previous`, `Was`, `Now`, `Rev A`, `Rev B`, `Value 2`, or a Value and a Comment that is another value): a line on which they disagree is held, naming both cells. Two footprints disagree when both name a chip size or a package the tool knows (`R_0603` and `0805`, `D_SOD-123` and `SMA`), not when one is another way to write it or says nothing (`SOP65P490X110-8N` and `VSSOP-8 Texas Instruments`, `402`, `SMD`). `[bom.columns] value = "New Value"` says which one counts.
  * A second value or size under a title of its own holds the line too: `100k` under `Resistance`, `Nominal Value`, `Ohm` or `Name`, `100000` under `Resistance (Ohms)` or `100k 1%` under `Spec` beside the Value `10k`, and `0805` under `Body`, `Format` or `尺寸` on an R_0603. The same value written another way, one within 1.1 % (4.99k and 5k), and a column whose title says that it is another value (`Max`, `Total`, `Calculated`, `Old`, `Alternate`, `Options`, `ESR`, a net or a function) do not.
  * The BOM that KiCad's PCB editor writes (File > Fabrication Outputs > BOM: `Id;Designator;Footprint;Quantity;Designation;Supplier and ref`) has the values under `Designation`: that column is the Value when the BOM has designators and no Value or Comment column, and most of its cells are a value or a short name. A `Designation` column of designators or of sentences, `On Board Designation` and French `Désignation` are not read.
  * When no title names the Value column, the cells do: the column in which at least two of three resistor, capacitor and coil lines hold a value of that kind is the Value (`Name` in EasyEDA's list, `PartType`, `Resistance`, `名称`). A column of names or part numbers is not taken.
  * When two columns fit a field by their headers, the one whose cells look like the field is read: DigiKey's cart export has an empty `Customer Reference` before `Reference Designator`. An empty column gives way to a filled one that fits (`Footprint` to `Package`); only an empty `MPN` column stays the part number, because the BOM says there that the maker's number is not known. `Top Designator` and `Bottom Designator` (JLCPCB's BOM tool) are read together. A column that is not read and holds designators no line has (a second table beside the first one) is said on the terminal.
  * `Part` in EAGLE's own parts list (`Part,Value,Device,Package,...`) is the designator, whatever its cells are; `loc` is when its cells read like a board's designators. `Country`, `pin_count` and `Accessory_count` are no quantity. A row with text only in columns that were not read is left out, and that is said. A CSV that is not UTF-8 and has no header the reader can find (a GBK or Big5 file) is refused with a message that names the encoding.
  * A header with `alternate`, `second`, `substitute` or `replacement` in it is never the part number or the maker (its number holds a line that has none, next point), and one with `price`, `cost`, `insurance`, `total` or a currency never the Value.
  * A line with no part number is held when a column the reader does not read holds a maker's part number. The MPN cell may be empty, a placeholder (`N/A`, `-`, `TBD`), the designator, or a value; the other column may have any header (`Manufacturer Ref`, `Artikelnummer`, `Alternate`, `Remarks`, `Current Part Number`, `Material No.`, a header in another script, no header at all). Each word of the cell is looked at: a word of 6 or more characters with letters and digits that is no value, size, package, rating, date, standard, supply name (`VDD3P3`) or file name (`TAJA106K016RNJ` in `AVX TAJA106K016RNJ`, a resistor array's `4816P-1-103LF`), or 8 or more digits (`865080540001`). Under a header that names a part number (`IPN`, `SKU`, `Artikelnummer`) a shorter code counts too (`T491A`, `100-00123`), so a house part number holds the line. Move the maker's part number to the MPN column, name the column in `[bom] columns`, or empty the cell.
    * A distributor's order code does not hold the line: DigiKey's `...-ND` anywhere; a 5 to 8 digit Farnell / RS / Newark number under a header naming a distributor, a supplier or an order (`Farnell`, `Supplier Part`, `Vendorpart`, `Order Code`); Mouser's `603-RC0603FR-0710KL` where the header or the line names Mouser. Whether such a code should hold is undecided (one setting, `HOLD_ORDER_CODES` in `ecadlib/bom_triage.py`). A bare maker's part number under such a header (`TAJA106K016RNJ` under `Supplier Part`) still holds. An LCSC code (`C25804`) never holds, under any header.
    * Not looked at: columns for quantity, price, placement, links, dates, tolerance / voltage / power / dielectric, value, footprint / package, DNP, board / revision / project, stock place (`Stock Number`, `Bin`), lot / PO / job, status, variant, customs codes, the schematic symbol; a web address (a part number beside it is looked at); a house number that only repeats kind, size and value (`RES-0603-10K`, `CAP-08604`); a designator, pin or signal in a sentence (`decoupling U1 pin 14, see AN4545`); the part number of another line of another kind, or its start (`MCP73831 charge current setting` on a resistor when U4 is the MCP73831T-2ACI/OT); and a cell that lines of three or more different values share (a project or order number). A column the reader does read (`LCSC Part #`, Altium's `Supplier 1` = LCSC pair) works as before; a mapped LCSC cell holds only when it carries a maker's part number.
  * In `.xls` and `.xlsx` BOMs a number whose Excel cell format shows a unit or a multiplier is read as shown in the Value, Footprint and MPN columns: `4.7` formatted `0.0"k"` or `0.0\k` is `4.7k`, `100` formatted `0" nF"` is `100 nF`, `603` formatted `0000` is `0603` and `"C"0000` is `C0603` (thousands separators are left out). A Value shown in Excel's exponent format (`4.00E+07`) is read like a typed one (next point). A format that shows text the reader cannot render exactly as Excel does holds the line: a percent, sections by sign, thousands scaling, digits the format rounds away, text typed without quotes (`0.0µF`, `0.0 Ω`, `0°`), General with text on a very small or long number, a format longer than 255 characters. So does a date or time cell in those columns (Excel turned what was typed into a date). Another column reads the stored number as before, except a percent: a Tolerance cell that shows `5%` (stored 0.05) is `5%`. Not covered: an `.xlsx` read without openpyxl, and an `.xls` whose formatting records xlrd cannot read (the stored number is used there, as before).
  * A Value written `4E7`, `2E2`, `1E3`, or the way Excel rewrites those (`4.00E+07`, `1.00E+03`, `4E+07`: a whole number, E, an exponent that is not negative) is held on resistor, capacitor and inductor lines: it reads as 4.7 or as 4 x 10^7. `1E-07` and `4.7E+03` are still read as numbers (`100n`, `4700`); a result above 1 Gohm, 1 F or 1 H is held. A line with no part number whose designators are of two kinds of part (`C1, C2, U3`; not `COL1, ROW1, R6` or `R1_A1, R2_A1`) is held, unless it is a 0 ohm link (`R7, L1` with `0R`).
  * A Value cell that is not read whole holds the line, with or without a part number (2026-12-21 audit): a number followed by a word that starts like a multiplier nothing reads (`10 kFoo`), more than one value (`10nF, 1uF, 100nF`, `10k/12k 1%`, `5pF-100pF`, `10k was 22k`), and `4.700` in a file separated by `;` (like `4,700`, it reads two ways). A tolerance, a rating, a chip size, a count (`3 x 22uF`) or the same value written twice (`100nF (0.1uF)`) is no second value. Unit words are read (`10 kOm`, `1 Meg`, `5.1 kR`, `10 kilohm`, `100 nanofarad`). So is a unit in the header of the Value column: 10, `10 1%` and `10 1/10W` under `Value (kOhm)` are 10k. Every other bare number there is held: a code (`104`, `472`, `0603`; also `100` in a column with `104`), a range or a second number, another unit beside it (`100 (nF)`), a header that names no unit of the line's kind, two of them, or one that is not read or reads two ways (`(kohmios)`, `(in k)`, `(MOHM)`, `(MF)`). So is a number with its unit in a column of its own (`Unit`, `UOM`, `Einheit`, or a cell that is only `kOhm`), and an Excel number below 0.001 where the capacitors of the column are in microfarads.
  * Also held: `5 MOHM` and `10MF` in capitals (milli or mega), a comma before a number of four digits (`120,10k`), a capacitor or inductor of zero (`0pF`). One number: `10 000 ohm`, `10'000`; `4 700` can be two and is held. In a description (no Value column) `4,7k` is 4.7 kohm and nothing is taken from `4,700PF`.
  * A line is also held when its Value only repeats its own designator (`R2` on R2: a field nobody filled) or is another line's (`R2` on R3), when its Value or description says that the value or the part is still open (`TBD`, `to be determined`, `to be confirmed`, `select on test`, `provisional value`, `10k??`; a lone `?` is not such a mark), and when one designator is on two fitted lines with two different values (R1 `10k` and R1 `22k`: both lines). On a line with no part number, a description that names another kind of part (`temperature dependent resistor`, `heating resistor`, `varactor`, `negative temperature coefficient`) holds too.
  * A line that asks for more than its part number is, is held and the hold names both: a resistor's or capacitor's part number is read by its maker's ordering code (value, size, voltage, tolerance, dielectric; `ecadlib/mpn_decode.py`), and its voltage, tolerance and dielectric are compared with what the Value, the description and a Voltage / Rating / Tolerance / Dielectric column say (`10uF 50V` on CL21A106KQCLNNC, a 6.3 V part). Ratings written without spaces (`10uF,50V,X5R`, `1uF50VX7R10%`, `10k1%0603`) are read too. A bare number under a Tolerance header is a percent; below 1 it is the fraction a spreadsheet stores (`0.05` is 5%), except a resistor's 0.1, 0.25 and 0.5. A better part than the line asks for (50 V on a 25 V line) is not held. Where the code says nothing, the part search's own ratings are compared the same way. A resistor's power is compared with what its series is usually rated for in that size. A column that describes the part (`Details`, `Specification`, `Parameters`, `Attributes`) is read like the description, under a title in any script (`耐压`, `Мощность`); any other column only when its cell is a rating and nothing else (`must be 50V`). A lead time (`12W`), a stock, a date code, or a voltage under `Supply`, `Board`, `Product` or `Location` is no rating of the part.
    * A Value that is a voltage is compared with the one a regulator's or Zener's number says in clear: `3.3V` or `LDO 3.3V 1A` with AMS1117-5.0 and `5V1` with BZT52C3V3 are held. A fuse's amperes and a crystal's frequency are compared with the part search's listing.
    * A capacitor above the largest value its chip size is sold with is held (`no_such_chip`: 2.2, 10, 47, 100, 220, 470 and 1000 uF for 01005 to 1210): 22 uF on `C_0201_0603Metric`, 10 uF on `C_01005_0402Metric`. In 589 real lists every such line was a slip in the size.
    * A Value that is itself a part number, but another one than the part number cell's (AO3400A with the Value SI2318CDS, AMS1117-3.3 with AMS1117-5.0), holds the line with both named. A word for a kind of part with its pins or its rating is no part number (`HDR26`, `RJ45`, `NTC10K`). A short or family form of the same number (`74HC595` / SN74HC595DR, `STM32F407VETx`, `LM1117-3.3` / LM1117IMPX-3.3), a KiCad symbol name, a function name (`LCD_MSP4031`), a value with its letter (`R10K`), a 1N / 2N number after a maker's own letters (2N3904 / MMBT3904), two codes that read as one part, and an LCSC number in the part number cell do not. Another maker's part of the same number and voltage (LM7805 / L7805CV) is a note.
    * A part number cell that lists several numbers (`RC0603FR-0710KL, RC0603FR-07100RL`) uses the first and names the others as alternates only while the maker codes read them as one kind, value and size; a list of different parts holds the line and says what each one is.
    * An order code or a maker's number in a column the reader does not read (or in the symbol's name) is compared too on a line whose own part number the codes do not read, and so is a distributor's number in the MPN cell itself: DigiKey's ending and Mouser's prefix are taken off, and a code that reads as another value than the Value, another size than the footprint or a worse part than the line asks for holds the line (`RMCF0805JT10K0CT-ND` beside 47R on R_0603). A code that agrees or that nothing reads does not. Beside a part number of its own, a second maker's number is compared by value only, and only where neither the Value nor the description repeats the first one's: a price list's `Source` often names a like part.
    * A bare number on a capacitor (`0.1`, `22`, `104`) is compared with the value its part number or description gives: it holds unless it agrees as uF, as pF or as the three-digit code. A description's `22r`, `10 k`, `20mR` and `0,1uF` are read when they are compared with the Value. A number that reads two ways (`4,700 OHM`: 4.7 or 4700 ohm; `20 MOHM` in capitals: 0.02 ohm or 20 megohm) holds the line only when neither is the Value, and never fills an empty one. A Value `47,5` is 47.5, not 47.
    * A ferrite bead's part number (known by its series: Murata BLM, TDK MPZ, Würth 742792...) on a line whose Value is an inductance (`10u`), or on a resistor's designators, holds the line. A bead's own line (`600R@100MHz` on FB1 or L1) does not.
    * The line's own LCSC number is looked up on every line (when the LCSC / JLCPCB search or EasyEDA is allowed), also on one with a description of its own: a number whose listing is another value, size, kind of part or a lower rating than the line holds it, naming the number (`100k` with C25804, a 10k resistor). On any other kind of part the listing's part number is compared with the BOM's: another part holds the line (`LCSC C7950 is LM358DR, not 2N7002`), a second maker's number for a similar part is a note, and a reel, lead-free or maker's ending says nothing. A resistor, capacitor or inductor of another maker is normal there and says nothing. A part whose number no search knew carries the note "LCSC number C25804 not compared with the BOM line"; it is not held for it. When nobody answered for any number (offline, or every search refused), that is said once at the top of `review.md`, and each part keeps the fact in `plan.json`. A site that fails three times in a row (no answer in time, refused, broken) is not asked again in that run.
    * When neither the maker's code nor a part search's text says which value a resistor's, capacitor's or inductor's part number is (Würth 885012205018: the last digits are a serial number), the part carries the note "value not checked against the part number"; it is not held for it.
  * A DigiKey order number in the MPN column (`WM15144-ND`, `490-3285-1-ND`) is not the maker's part number: it is left out of the MPN, kept as the part's DigiKey number (Supplier 2), and the review says so. A line whose cells only say `DNP` (`J3 | DNP | DNP | DNP`) names no part: it stays a DNP line in the triage report and no library part is made for it. `ANY` / `Generic` in the MPN and Manufacturer columns name no part (any maker's part of that value).
  * Price columns are not footprints: Octopart's `Unit Price (@ Batch Size: 1)` is no chip `Size`.
  * `[bom] columns` may give a list of house names for a field (`mpn = ["Herst.-Nr.", "Mfr Part #"]`): the first one present in a BOM is used. The named headers also help find the header row below title rows.
  * Altium ActiveBOM `.BomDoc` / `.PrjPcb` / `.SchDoc` were already read ([BOM from an Altium project](#altium_projectpy-bom-from-an-altium-project-and-where-used)).
* **Checked with real KiCad:** `tests/fixtures/kicad_sch/` is a hierarchical schematic (one sheet used twice, a nested sheet in a sub-folder, a 2-unit part, a power symbol, a DNP part and an excluded test point). KiCad 7.0.11's `kicad-cli` exported it as XML, S-expression and python-bom netlists, and all three read the same lines as our schematic reader. `test_kicad_cli_agrees_with_our_schematic_reader` repeats that whenever `kicad-cli` is installed and skips otherwise.
* **KiCad database library** (`kicad-dblib`): `mylib.sqlite` has one table per category with `Part ID` (key), `Symbol`, `Footprint` and the fields `kicad-export` puts on each symbol (house names from `[parameters] names`). `mylib.kicad_dbl` holds the KiCad 7+ settings: `meta`, `source` (`type` odbc, `connection_string` `Driver={...};Database=${CWD}/mylib.sqlite`, or `--dsn`), `cache`, and one library per table mapping every column to a field. `sym-lib-table` gets a `mylib-db` row of type `Database`, and its other rows are kept. Symbol and footprint ids point at `mylib:<name>` from `ecadlib kicad-export --name mylib` (`--export` runs it first). Parts that are held or have no symbol are listed in `kicad_dblib.json`.
  * Verified: the JSON keys (`source.connection_string`, `source.timeout_seconds`, `cache.max_age`, `visible_on_add`, `inherit_properties`, ...), `${CWD}` and the `Database` plugin type all appear in KiCad 7.0.11's `_eeschema.kiface`, and the SQLite tables answer the queries KiCad makes (`SELECT * FROM "table" WHERE "Part ID" = ?`).
  * **Not verified:** KiCad has not opened the database library itself, because no SQLite ODBC driver is installed here. On Windows, install the "SQLite3 ODBC Driver" (ch-werner.de, which is the default `--driver`). On Linux, install libsqliteodbc (driver `SQLite3`). On macOS, install sqliteodbc.
* **Parts table** (`export-parts`): one row per library part (held parts only with `--include-held`). The columns are `parts_export.COLUMNS`: Part ID, Status, Category, Folder, Description, Value, Manufacturer, Manufacturer Part Number, Datasheet, Supplier 1/2 and their part numbers, Lifecycle, Altium symbol/footprint refs and files, KiCad lib ids, 3D height, release check, hold reasons, sign-off and approvers (from the approvals policy), sources, and Other Parameters. New columns are only ever added at the end. CSV is UTF-8 with BOM, XLSX stores every cell as text, and both neutralise formula cells. JSON is `{"format": "ecadlib-parts", "version": 1, "columns": [...], "parts": [...]}` with Other Parameters as an object. Workspace: `export_parts(bom, fmt)` and `kicad_dblib(bom)`, also available as MCP tools.

## `datasheet.py`: datasheet reader (step 1 of the design)

```
ANTHROPIC_API_KEY=... python3 -m ecadlib.datasheet <datasheet.pdf | https://...pdf> --part <MPN> \
        [--package "<hint, e.g. RGT VQFN-16>"] [--pages 30-33] [--model claude-opus-5-5] [--fetch] -o out/datasheet
python3 -m ecadlib.datasheet <pdf> --part <MPN> --from-response out/datasheet/<MPN>.response.json -o out/datasheet  # re-check offline
python3 -m tests.test_datasheet
```

Claude reads the package drawing and pin table and returns every dimension as printed (min/nom/max plus unit), with the PDF page and figure it came from, through a structured-output schema derived from `package_schema.json`. The tool converts inches and mils to mm, then runs schema validation, `footprint_gen.validate`/`build`, sanity rules (pin count vs pin table, pitch x pins vs body, min <= nom <= max, unit plausibility) and symbol checks (unique pins, 1..N plus EP). Anything that fails goes in `needs_review`; nothing is corrected. Outputs: the package spec, the symbol JSON, a provenance sidecar, a review checklist (.md) and the raw response. The PDF is treated as untrusted data. Exit code 0 when clean, 2 when something needs review, 1 on error.

### No API key: your own assistant reads the datasheets (`ds_assistant.py`)

`ecadlib librarian my_bom.csv --read-with-assistant` (or `[datasheet] reader = "assistant"`, or `ECADLIB_DATASHEET_READER=assistant` for one run) sends nothing to any AI service and costs nothing. Every datasheet read the run needs is written to a folder instead, exactly as a model would get it:

```
<plan folder>/datasheet/assistant/READ_ME.md        what to do, and each read still waiting
<plan folder>/datasheet/assistant/<part>-<key>/
    request.md     the instructions (the model's system prompt) and the task for this part
    sent.pdf       the PDF pages a model would be sent (page-01.png ... the same pages as pictures)
    schema.json    the shape the answer must have
    answer.json    <- your assistant writes this
```

Point any assistant that reads PDFs or images at the folder (Claude Code, Claude Desktop, another chat) and ask it to answer each `request.md`. Run the same librarian command again: each `answer.json` is read exactly as a model's answer would be, with the same checks, holds and release rules (a part is released with no person's look only when something else agrees with the read, by default also your assistant's own second read of the same PDF: [the rule](librarian.md#parts-released-with-no-persons-look)). Answers go into the result cache, so they are not asked for again. A part whose first answer left something out gets a new folder asking for more pages. Once the first read is answered, the cross-check's second read is asked for the same way, in its own folder (`<part>-check-<key>`): its request says to read the pages afresh and never reuse the first answer, and it is judged by the same code as a paid second read. So one part can ask your assistant more than once, over several runs; `READ_ME.md` always lists what still waits. Not made in this mode: the web search for a missing PDF (it is billed); `--datasheet-batch` is refused with it. A key in the environment is never used.

The reader needs a PDF to work from. When the BOM has no datasheet link and no DigiKey, Mouser or Nexar key found one, nothing is asked for and the part is held ("no datasheet to read"); save its PDF as `<MPN>.pdf` in your `[datasheet] folder` (or add a Datasheet column, or a free lookup key) and run again.

When ecadlib could not download a part's PDF (the maker's or distributor's site refuses scripts: Littelfuse, Nexperia, Mouser's datasheet links, Molex), its folder has no `sent.pdf`, its `request.md` says so first and lists what was tried, and `READ_ME.md` marks it "no PDF yet". Download the PDF with a browser and save it as `<plan folder>/datasheet/assistant/pdfs/<MPN>.pdf` (the name its `request.md` gives). The next run reads it like a file in your `[datasheet] folder` and asks for the read with its pages, in a new folder.

### A whole BOM in one batch

```
ecadlib keys set ANTHROPIC_API_KEY               # stored for ecadlib only, never an environment variable (docs/api-keys.md)
ecadlib datasheet estimate out/librarian/plan.json          # tokens and $ before anything is sent
ecadlib datasheet batch out/librarian/plan.json [--no-wait] [--no-batch] [--part P] [--yes]
ecadlib datasheet batch examples/sample_bom.csv -o out/librarian --lib ...   # librarian + batch in one go
ecadlib librarian BOM ... --datasheet-batch [--datasheet-no-wait]           # the same, as a librarian option
python3 -m tests.test_datasheet_batch
```

Every plan part that still has no symbol or footprint goes to the reader. Its datasheet link comes from the BOM's datasheet column, every link the official part APIs gave in triage (Nexar's best datasheet and the other copies in its document collections, such as Octopart's and DigiKey's; DigiKey's and Mouser's links; `src_datasheet` and `src_datasheet_more` in the triage table), the plan's `ComponentLink2URL`, a link a source found (KiCad symbol, EasyEDA `lcsc.url`) or LCSC's `https://www.lcsc.com/datasheet/<C-number>.pdf`, tried in that order. Each link is downloaded (stored under `<cache>/datasheets/` with its URL, SHA-256, size and page count) and must start with `%PDF`; an HTML viewer page is skipped. A link this machine cannot reach is sent as a URL document for the API to fetch, and the part is flagged. Only the pages for the part's package are sent first (`[datasheet] page_budget`, see *Fewer pages* below); with `page_budget = 0`, a PDF over `[datasheet] auto_pages` pages (default 40), or over the request limits, is cut to the pages whose text mentions the package outline, land pattern or pin table, plus pages 1 to 3. Page numbers in the outputs are mapped back to the original file. `--pages` chooses the pages yourself.

All parts go into one Message Batch (half price), one request per part with `custom_id` = part name. The batch is polled, the JSONL results are collected, and each part is built through the librarian's writers. A result is released with no person's look only when something else agrees with it ([the rule](librarian.md#parts-released-with-no-persons-look)). Every other result is marked `verify`, so the release check holds it until a person has looked. Each part then ends in the same last checks as in one librarian run (`Run.sources_done`: a package only the BOM names, a listing that names another package, value or maker), asked with the BOM line and the part search's row the librarian kept in `librarian_state.json` (`given`). The app's "Read with AI", the web page, the KiCad window and MCP's paid read take this route. The release check then runs again. The batch id is kept in `<out>/datasheet/batch_state.json`, so `--no-wait` or an interrupted run collects the same batch next time instead of paying twice. A batch create is never retried after an ambiguous failure. Errored or expired requests are sent again on the next run. `--no-batch` makes one Messages call per part instead, with the server-side refusal fallback; the Batches API does not accept that parameter.

* **Result cache:** answers that parsed are stored under `<cache>/datasheet_results/`, keyed by PDF SHA-256 + model + schema version (a hash of the output schema and prompt, so new `package_schema.json` families invalidate it) + part/package/pages/effort. Re-runs cost nothing. Refusals and truncated answers are not cached.
* **Errors and retries:** 429, 5xx and 529 (overloaded) are retried with exponential backoff, honouring `retry-after`. 401, 402/billing, 403, 404 (model) and 413 (too many pages) fail at once with what to do. Every request is logged to `<out>/datasheet/api_log.jsonl` (status, request-id, usage, a body summary with PDFs as size and hash). The key is never logged.
* **Estimate:** `ecadlib datasheet estimate` and `--estimate` send nothing: the input is rough, pages x 3,000 tokens. A run that is about to send, with a Claude key and a `[datasheet] max_cost_usd` you set, counts the input exactly with `/v1/messages/count_tokens` (free; the request with the PDF goes to Anthropic) before checking the cap. The web UI, Altium/KiCad dialogs and MCP quotes are rough too and send nothing before you click; the reads you approve are then checked against your approval the same rough way. Prices are $ per MTok from the claude-api model table, with the batch at half price. `[datasheet] max_cost_usd` (default $10 per run; 0 = no cap) refuses a run whose worst case (every answer at `max_tokens`) is higher, even with `--yes`; `--max-cost-usd N` changes it for one run.
* **Self-check:** compares the extraction with its own footprint name (pin count, EP, pitch, body and EP size) and with family norms (standard pitches; pitch, body and pin-count ranges per `package_type`). Disagreements are listed as `self-check:` review items. A family with no norms gets the generic checks, and the sidecar says so.
* **Workspace / MCP:** `Workspace.datasheet_estimate(bom)` and `datasheet_batch(bom, sync, wait, parts)`; MCP tools `datasheet_estimate` and `datasheet_batch`. `datasheet_batch` needs the librarian's plan and `approved_usd`, the amount the person approved of the estimate's `ai` quote (the reads are capped to it). The tool submits and returns by default; call it again (with the same approval) to collect. With `--offline` nothing is sent to the model.

**Tested live:** reads and batches have run against the real API ([benchmark](benchmark.md)). With an invalid key the live API returned 401 `authentication_error` for messages, count_tokens, batch create and batch retrieve, and the client reported each one correctly. The tests use a fake HTTP layer in the documented Messages, count_tokens and Batches shapes.

### When a maker's site refuses the download (`pdf_fetch.py`)

Some makers' sites answer a script with 403, a bot-check page or a dropped connection, and give the same link to a person's browser (analog.com and Nexperia refused 17 of the 110 benchmark PDFs, see [benchmark.md](benchmark.md)). ecadlib first downloads a link as it always did. Only when the site refuses it does it try the next way, in this order, and stop at the first one that gets a PDF:

1. **Browser headers:** the same request with a desktop Chrome's headers (User-Agent, Accept, Accept-Language, Referer).
2. **Chrome's TLS fingerprint:** [curl_cffi](https://github.com/lexiforest/curl_cffi) makes the connection look like Chrome's own, which is what bot managers such as Akamai check first. No browser runs.
3. **A headless browser:** [Playwright](https://playwright.dev/python/) drives the Edge or Chrome already installed on the machine (else Playwright's own Chromium), headless and in a fresh profile, so none of your cookies or sign-ins are used. It opens the site's home page first so the site's own scripts run, then the link, and keeps the PDF the browser receives (a download, or the PDF it would show).
4. **Your own browser:** the last resort, after every way that runs by itself, the Internet Archive's copy and the web search (below, and [librarian.md](librarian.md)) included. Only when none of the part's links gave a PDF by itself (an LCSC copy after a refused maker link is used without asking, and so is a family datasheet in your `[datasheet] folder`, see [librarian.md](librarian.md)), each refused link opens in your default browser in turn, and ecadlib waits (`handoff_wait_s`, default 3 minutes) for the PDF to land in your Downloads folder (on Linux the XDG Downloads folder). It takes a new file only when its name matches the link or the part number, or its text names the part, and leaves anything else alone. It asks once per link, and after one wait with nothing downloaded it stops asking for the rest of the run. When no browser can be opened (an SSH session, or only a console browser such as w3m), it prints the link to download yourself and save as `<MPN>.pdf` in your `[datasheet] folder` for the next run (with `-` for a character no file name can hold, and how to set the folder when none is). This step runs only when you are watching a run in a terminal (stdin, stdout and stderr all on it: with `2>file` it is skipped); never in CI, the benchmark, the web UI, the Altium or KiCad menus or the MCP server.

None of these solves a CAPTCHA, signs in, reads your browser's cookies or goes through a third-party proxy. A link that is simply gone (404 or 410), a proxy refusal, a name that does not resolve, a closed port or a host that never answers the connection never moves on, from any way: those are not the site refusing a script, and no other way would get further. (Behind a proxy, a host that never answers looks like a site that stalls, so the other ways are tried for it.) A TLS or certificate error does move on: Edge and Chrome check certificates against your system's own store (a company network that inspects HTTPS) and talk to older servers that Python's TLS refuses; every way still checks the certificate. The automatic way that worked is tried first for that site's next link during the run (your own browser never is), and the cached PDF's record (`via`) says which way got it. When every way is refused, the error lists what each one got. One headless browser serves the whole run; one that stops answering (a site that stops sending halfway) is given up after a time limit and a new one starts, so a run never hangs on it.

**A link into your own network** (`192.168.x`, `10.x`, an intranet name such as `fileserver` that stands for one of those) is followed only when it is in a BOM you gave ecadlib yourself. The same link from a part search, a web search, the symbol in a KiCad library or a BOM an assistant uploaded (`upload_bom`) is refused, also when an earlier run had saved its PDF. So is one in a table ecadlib wrote in its workspace (`reports/parts_….csv`), because links from all of these are in it; the table of your own Altium project (`reports/project_….csv`) counts as yours. The part is then treated as any part whose link gave no PDF. Save such a PDF as `<MPN>.pdf` in your `[datasheet] folder`, or give ecadlib the BOM yourself.

On some company networks and VPNs the sites on the internet have such an address too: a company proxy, Cloudflare WARP, Clash or sing-box answers for them. ecadlib follows an ordinary link there as it does anywhere. It can tell because a name that is on the internet for certain has the same kind of address on that network: `www.iana.org` (only the name is looked up, nothing is sent there) or the `www` name of a maker ecadlib knows. Where the network does this for a few chosen names only, a small maker's site can still be refused. What was tried for the part then says so and what to do: put the link in the Datasheet column of your own BOM, or save the PDF as above.

curl_cffi (way 2) and Playwright (way 3) are installed with ecadlib, so every automatic way runs after a plain `pip install ecadlib` with no second command. Both were an optional extra until 2026-11, and a plain install then got none of the PDFs that analog.com, st.com or Nexperia refuse to a script. Way 3 drives the Edge or Chrome already on the machine (every Windows PC has Edge). Only a machine with neither needs one more step:

```
playwright install chromium             # only when the machine has neither Edge nor Chrome
ecadlib doctor                          # shows whether curl_cffi and playwright are installed
```

```toml
[datasheet]
download = "auto"          # "auto": every way above, in order | "plain": ecadlib's own request only | a list, e.g. ["headers", "browser"]
handoff = "auto"           # "auto": open a refused link in your browser when you watch the run | "off"
handoff_wait_s = 180       # seconds to wait for the PDF in Downloads (10 to 3600)
downloads_folder = ""      # "" = the system Downloads folder (on Windows the one Explorer uses)
```

`ECADLIB_DOWNLOAD=plain` (or a comma list such as `headers,browser`) overrides `download` for one run, and `ECADLIB_NO_HANDOFF=1` turns the hand-off off. `ECADLIB_BROWSER` points the headless browser at a particular Chrome or Edge executable. The test suite sets `ECADLIB_DOWNLOAD=plain` and `ECADLIB_NO_HANDOFF=1`; `tests/test_pdf_fetch.py` checks each way against a local site that refuses scripts the ways bot managers do (a User-Agent check, a cookie set by a script, a challenge page that reloads itself, a link written by a script).

### Distributors' copies of a datasheet

The official part searches give more than the maker's link. Mouser's `DataSheetUrl` is often Mouser's own copy (`mouser.com/datasheet/...`), DigiKey's media links can be DigiKey's copy (`mm.digikey.com/...`), Nexar lists every datasheet it knows, and a part with an LCSC number has LCSC's copy. Triage keeps them all (`src_datasheet`, then `src_datasheet_more`), and every one is tried in turn, with the same checks as any link: a complete PDF that names the part and is not a notice or certificate. The part's review says which link gave the PDF; a distributor's copy says "a distributor's copy, mouser.com" (and `distributor` in its provenance).

* The maker's own links are always tried first: the maker's current datasheet is the reference, and a distributor's copy can be an older or newer revision. A distributor's copy is used only when no maker link gives a usable PDF, and then it is used.
* When the part searches give only the maker's link (DigiKey and Mouser both point at we-online.com for Würth parts), there is no distributor copy to try. Nexar (`ecadlib nexar signin`) and an LCSC number add more.

### When no link gives a PDF: the Internet Archive's copy (`ds_archive.py`)

A BOM's datasheet link often dies: the maker renumbered its documents, moved its site or was bought. Other links stay alive and are refused to every automatic way above. The [Wayback Machine](https://web.archive.org) has usually saved the PDF such a link once gave. Once none of a part's links gave a PDF (and no family file in your `[datasheet] folder` did), ecadlib asks the Archive's availability API for the newest good capture of each failed link, and downloads that capture as it downloads any link. It is free and needs no key or account. It comes before your own browser is opened and before a paid web search.

* The PDF must still pass every check a link's PDF does: it is a complete PDF, it names the part, and it does not open as a change notice.
* The copy can be an older revision than the maker's current one. The part's review says so, with the link and the day the copy was saved, so you can compare the package drawing with the current datasheet.
* Only a public link is sent to archive.org. A link to your own network (`192.168.x`, `10.x`), an intranet name (`fileserver`, `docs.acme.local`), a link with a user name in it and a link whose query holds a key or a signature are never sent. Nor is a link that failed because this machine's network refused it (a proxy), or one whose PDF simply does not name the part.
* When the newest capture is not the PDF (the Archive saved the site's bot-check or "moved" page, or a cut-off file), up to two older captures are tried, each a year further back. A capture that is another part's PDF ends it: an older copy of the same document would be too. An Archive that is down (a 5xx, a timeout) is asked once more, 5 s later.
* The Archive is a free public service and blocks a network it takes for an abusive bot, so ecadlib is polite to it: every request (lookup or download) waits 4 s after the last one, a copy is downloaded with one plain request (never the browser ways above, never a retry), and a "too many requests" answer (HTTP 429) stops ecadlib asking the Archive for an hour. The parts after that fail as they did before this step existed, and say why.
* At most three links are asked for per part; `http` and `https` of one link count once. The Archive's answers are kept in the HTTP cache for a week.

```toml
[datasheet]
archive = true             # false: never ask the Internet Archive
```

`ECADLIB_NO_ARCHIVE=1` turns it off for one run (the test suite sets it; `tests/test_ds_archive_1113.py` tests it against a faked Archive).

### When the drawing is a PDF of its own on the product page

Some makers' datasheets have no package drawing: a connector's product sheet can be photos and ratings only, with the drawing a separate PDF that the product page lists beside it (Neutrik). When the BOM links that product page and the PDF it gave holds no drawing of the part's package, ecadlib looks again at the page it already fetched and appends the first PDF on it that is named for the part, like a package document the datasheet names. It is free: no search, only the page the BOM already links.

* Named for the part means its whole part number in the file name or the link's text, with nothing after it but a sheet number, a revision or a drawing word: `st-nc3fbh2-da.PDF` and `NC3FBH2-DA-3.pdf` are NC3FBH2-DA's, never NC3FBH2's.
* Never a 3D model, certificate, declaration, manual, guide, catalogue section, notice, packing or ordering document, or a file on another host than the page's. A file whose name or link says drawing, dimensions, outline or PCB layout is tried first, at most two in all. Links are read from where the page was served (after any redirect).
* The PDF must be short (8 pages at most), not the datasheet itself, and about the part: a drawing with no text counts when its file is named for the part.
* The part's review says the drawing came from the product page, with its link, and from which page it was appended. Such a part always waits for a person's look.

### Fewer pages, a model per part, and what it cost (`ds_route.py`)

```
ecadlib datasheet pages DS.pdf --part AZ1117CH-3.3TRG1 --package SOT-223-3_TabPin2   # pages + model a read would use
python3 -m tests.test_ds_route
```

```toml
[datasheet]
page_budget = 6          # pages on the first try (0 = the whole PDF, as before)
route = "single"         # single: `model` for every part | ladder: start cheap, move up when the checks fail
ladder = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
escalate = true          # retry with more pages / the next model when an answer is incomplete or fails
max_attempts = 4         # most answers paid for per part
zoom_drawings = false    # also send the drawing pages as close-ups (two half-page pictures, ~260 dpi; ~9,000 tokens a page)
```

* **Pages:** every PDF longer than `page_budget` is cut to the pages that matter for *this* part: the package drawing and land pattern that name its package (from the footprint hint, or from the ordering-table row with its MPN, e.g. `AZ1117CH-3.3TRG1` sits under `SOT223`, `BQ771800DPJR` gives the TI drawing code `DPJ`), the pin table, the ordering information and the drawing's next page. Tables of contents, tape-and-reel and revision pages count little. When the answer is incomplete (unresolved dimensions, missing pins, a page cited outside the pages sent) the next try sends about three times as many pages, then the whole PDF. A PDF without a text layer is sent whole. When the PDF has bookmarks, a page under a bookmark that names a drawing, land pattern, pin table or ordering table ("Table 82. LQFP32 - Mechanical data", "62.5 LQFP100") scores for it, and a bookmark naming another package keeps its pages out; chapter-wide bookmarks ("Mechanical, Packaging, and Orderable Information") do not count, since they also hold tape-and-reel pages. `ecadlib datasheet pages` shows the bookmark behind each pick. The ordering table (TI's Package Option Addendum, read by column with pdfplumber when it is installed, `pip install 'ecadlib[pdf]'`, else from its text lines) gives this MPN's pin count: it fills a pin count the read left blank, and a different one is flagged for review. The package's dimension table (ST's "Symbol | millimeters Min Typ Max" grid, NXP and Nexperia's unruled "Unit A A1 bp ... / max / nom / min" rows, Diodes' tables) is read by column in code too, on the pages that were sent. Each dimension the model gives is matched to its row by the drawing's symbol on the page it cited (or the next or previous page): a number that differs is flagged for review and never changed, and a blank the table fills is filled, with a review line. TI and ADI print the numbers on the drawing itself, so for them the model's reading stands alone.
* **Model:** with `route = "ladder"` a part starts on the rung that suits its package: two- and three-terminal parts (chip passives, SOD, SOT-23, SOT-223) on the first, SOIC/SOT-23-6/QFN/DIP up to 32 pins on the middle one, more pins, BGA/LGA/CSP, connectors and unknown packages on the top one; a datasheet over 40 pages moves a part up one rung. An answer that fails datasheet's own checks (schema, sanity, pin table, self-check) or is refused goes to the next model; the top model with every page is the last try, and its answer is kept with its review items. An explicit `--model` means one model.
* **Cache:** every answer is cached under its PDF hash + model + pages + schema version, so a re-run replays the route without paying: a cheaper model's failed answer is cached as a failed step, never as the part's answer. In a batch, parts that need another step go into the next batch round (with `--no-wait`, the next run).
* **Cost:** each answer's tokens and USD (from the API usage block: input, cache write 1.25x, cache read, output, half price in a batch; the Haiku 5.5 rate above 100K prompt tokens) go to `<out>/datasheet/cost.jsonl`. The librarian's `review.md` lists them per part, `ecadlib status` (and the MCP `status` tool) sums them per model, and `ecadlib datasheet estimate` prices each part on the model its route starts on, with the worst case of the further steps.

**Why the default stays `route = "single"` on Claude Opus 5.5.** Page picking is on by default: it cuts what is sent without changing who reads it, and widening covers a miss. A cheaper model is a quality trade nobody has measured here yet (no API key in this sandbox), so the ladder is opt-in; run `ecadlib eval` with `--model` per rung and switch when its pass rate holds.

**Measured (offline, 24 parts in 23 public datasheets from gitlab.com: STM32G0B1, TJA1051, AZ1117C, USBLC6-2, BQ25750, ATmega8, KEMET/Samsung/Yageo/TDK passives, ...):** the pages each part needs (drawing for its package, pin table, land pattern, ordering table; 56 needs, marked by hand) are on the first try for 54 of 56 with 132 pages sent, against 49 of 56 with 503 pages before (whole PDF up to 40 pages, the old picker above); the second step covers 55 of 56, and the miss is a Samsung 84-page catalogue that the whole PDF covers. Rough input (3,000 tokens a page, no key to count) falls from about 1.51 M to 0.40 M tokens; rough first-try USD for the 24 parts, synchronous: $10.61 before, $5.04 with picked pages, $2.20 with the ladder (9 parts start on Haiku 5.5, 10 on Sonnet 5.5, 5 on Opus 5.5). These are page and price estimates, not measured answers: no extraction ran live, and the page labels were made on the same datasheets the picker was tuned on.

## `altium_project.py`: BOM from an Altium project, and where-used

```
ecadlib project Board.PrjPcb [-o bom.csv] [--variant Lite] [--json]      # also a single .SchDoc
ecadlib triage Board.PrjPcb --lib ...        ecadlib librarian Board.PrjPcb --lib ...   (ECADLIB_VARIANT=Lite for a variant)
ecadlib where-used --projects ~/altium/projects [--part GRM188] [--plan out/librarian/plan.json] [--lib DIR] \
        [--a365 a365_state.json] [--lifecycle out/lifecycle_state.json] [-o out/where_used]
python3 -m tests.test_altium_project
```

The project file's `[DocumentN]` list gives the schematics; each `.SchDoc` is read like a SchLib (OLE `FileHeader` stream of
`|KEY=VALUE|` records): components (RECORD=1: LibReference, DesignItemId, SourceLibraryName, UniqueID, ComponentKind,
Altium 365 VaultGUID/ItemGUID/RevisionGUID), their designator (34), parameters (41, `=Value` indirection resolved) and the
current footprint (44 -> 45 with IsCurrent). Parameters are found by their usual names and your `[parameters] names`
first, then by the rules CSV headers are read by (`Mfr PN`, `Manufacturer Part No`), your `[bom] columns` included.
Parts are grouped by MPN parameter (or a DbLib DesignItemId, or LibRef +
value + footprint) with designators and a quantity per project variant; one part number on components with different
Values or LCSC numbers gives one line for each, and the part is held as it is for two such CSV rows. `[ProjectVariantN]` variations (Kind 1 not
fitted, 2 alternate part, matched by UniqueId) and parameter variations are applied with `--variant`; a parameter such as
`DNP = Yes`, `Fitted = No` or `Populate = 0` makes a part not fitted, as that column of a CSV does. Graphical, Net Tie
(No BOM) and Standard (No BOM) components are left out; a multi-part component counts once. A sheet used by `REPEAT` or by
several sheet symbols is counted once per channel, up to 50,000 channels of one sheet and 50,000 components in channels
for one project; more is refused with the sheet and the count (`MAX_CHANNELS`, `MAX_COPIES`). A document or device
sheet the project names on a network path (`\\server\share\...`) is not opened, with a warning: the first look at such a
path signs in to that server with your Windows account, and the project may be somebody else's. The share the project itself
was opened from and the folders in `ECADLIB_DEVICE_SHEETS` are fine. Copy the file next to the project and point its entry
at the copy (`DocumentPath=X.SchDoc`; a device sheet is found by its name). The CSV has the ActiveBOM-style
headers `read_bom` maps back, a column for every parameter none of those reads, and `Qty [variant]` columns. A `.BomDoc` listed in the project overrides the MPN with its
chosen solution and lists the others as alternates.

`where-used` reads every project under the folders and writes `.md`, `.csv` (part x project: designators, quantity,
variants where not fitted, revision), `_flags.csv` and `.json`. Flags: `missing_from_library` and `unused_library_part`
(against a librarian plan, library folders/DbLibs and Altium 365 state, matched by MPN key, Design Item ID or ItemGUID),
`duplicate_in_use` (dedupe group with another keeper), `old_revision` / `mixed_revisions` (same Altium 365 item at
different revisions across projects) and `lifecycle` (NRND / LTB / obsolete from `lifecycle_state.json`, the plan, or the
component's own Lifecycle Status parameter). Exit code 1 when anything is flagged. MCP tools: `project_bom`, `where_used`.

**Checked:** the `.SchDoc` reader against eight Altium-saved schematics from AltiumSharp's TestData (DbLib and Altium 365
components, multiple footprint models, no-BOM test points); `.PrjPcb` variants follow AltiumSharp's reader and fixture.
**Not checked:** no real `.PrjPcb` with variants or `.BomDoc` was available; the ActiveBOM layout is not published, so that
reader is tolerant and warns when it finds nothing. Multi-channel (Repeat) sheets are counted once, with a warning.
Revision order uses the `-N` suffix of Altium 365 item-revision ids; without one, differing revisions are only reported.
