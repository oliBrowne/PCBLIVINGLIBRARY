# KiCad and Altium match: board

**1 part matches, 1 differs.** 1 not compared.

Parts whose KiCad and Altium files differ are held until they match.
**Next:** build each one again (`ecadlib librarian BOM --refresh PART`), approve what changed; report it if the two still differ.

## Differ (1)

### BAD1

- The KiCad footprint has 8 pads and the Altium one 9.
- The KiCad and Altium symbols differ: pin 3 name is IN_A in KiCad and +IN_A in Altium.

## Match (1)

| Part | Compared |
|---|---|
| OK1 | footprint (2 pads), a second Altium reader, pins to pads |

## Not compared (1)

- **H1**: held (not exported to KiCad)

## Approximations (not held)

- **BAD1**: approximation shape: KiCad pad 1: curve / Altium as written

## Details

Compared in export mode. Every number is in the machine-readable report next to this file (.json).
