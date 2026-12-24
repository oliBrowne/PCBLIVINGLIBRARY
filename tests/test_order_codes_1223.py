"""The letters a maker writes after a chip's name (ecadlib/order_codes.py, 2026-12-23): a reel, lead-free, a temperature, more
flash in the same case, or the package. 332 parts of 589 real public lists were held for nothing else (AP2112K-3.3TRG1,
W25Q128JVSIQ, ATmega328P-AU, SN65HVD230DR). Letters that are on no list stay a look, and so does a line that says anything about
the part that is not known of it.
Plain functions, no pytest needed: python3 -m tests.run_all test_order_codes_1223"""
import functools
from unittest import mock

from ecadlib import librarian as L, messages as M, order_codes as OC, stdparts as SP
from ecadlib.dedupe import norm_mpn
from tests import test_librarian as TL
from tests.fixtures_lite import lite

SO8 = "Package_SO:SOIC-8_3.9x4.9mm_P1.27mm"
TI, NXP, DIODES = "https://www.ti.com/lit/ds/symlink/x.pdf", "https://www.nxp.com/docs/en/data-sheet/x.pdf", "https://www.diodes.com/assets/x.pdf"


@functools.lru_cache(maxsize=None)
def _shipped():
    """KiCad's real names: the index that comes with ecadlib."""
    lib = L.KiCadLibrary.__new__(L.KiCadLibrary)
    lib.error, lib._snapshot = None, lambda: L.KiCadLibrary.SNAPSHOT
    assert lib._load_snapshot()
    lib._build_norm()
    return lib


# ---------------------------------------------------------------- the name holds the package: the code orders the same part
SAME = """
AP2112K-3.3TRG1 AP2112K-3.3    AP2127K-ADJTRG1 AP2127K-ADJ    AP2204RA-5.0TRG1 AP2204RA-5.0    AP2112K-1.8TRE1 AP2112K-1.8
AP63203WU-7 AP63203WU          AP7361C-33E-13 AP7361C-33E     1N4148W-7-F 1N4148W              1N4148W-7-F-N 1N4148W
BAT54S-7-F BAT54S              2N7002-7-F 2N7002              DMN3404L-7 DMN3404L              DMG1012T-7 DMG1012T
ZXGD3009E6TA ZXGD3009E6        ZXGD3009E6TC ZXGD3009E6        BC847BS-7-F BC847BS
W25Q128JVSIQ W25Q128JVS        W25Q128JVSIM W25Q128JVS        W25Q128JVSIQTR W25Q128JVS        W25Q128JVPIQ W25Q128JVP
W25Q16JVSSIQ W25Q16JVSS        W25Q32JVZPIQ W25Q32JVZP        W25X40CLSNIG W25X40CLSN
ATMEGA328P-AU ATmega328P-A     ATMEGA328P-AUR ATmega328P-A    ATMEGA328P-PU ATmega328P-P       ATTINY85-20SU ATtiny85-20S
ATTINY1616-MNR ATtiny1616-M    ATMEGA32U4-MU ATmega32U4-M     ATMEGA2560-16AUR ATmega2560-16A  ATXMEGA128A1U-AU ATxmega128A1U-A
ATECC608A-MAHDA-S ATECC608A-MAHDA                             ATECC608A-SSHDA-B ATECC608A-SSHDA
LAN8720A-CP-TR LAN8720A        LAN8742AI-CZ-TR LAN8742A       LAN8710AI-EZK-TR LAN8710A        LAN8710AI LAN8710A
ESP32-S3-WROOM-1-N8 ESP32-S3-WROOM-1                          ESP32-C3-WROOM-02-H4 ESP32-C3-WROOM-02
ESP32-C6-MINI-1-N4 ESP32-C6-MINI-1                            ESP32-WROOM-32E-N4 ESP32-WROOM-32E
ESP32-S3FN8 ESP32-S3           ESP32-C3FH4 ESP32-C3           TJA1051T/3/1J TJA1051T-3         TJA1051TK/3/1J TJA1051TK-3
PCF85063ATL/1,118 PCF85063ATL  PCF8563T/5,518 PCF8563T        NEO-M9N-00B NEO-M9N              MAX-M10S-00B MAX-M10S
ZED-F9P-02B-00 ZED-F9P         NEO-M8N-0-10 NEO-M8N
FT230XS-R FT230XS              FT232RL-R FT232RL              TMC2209-LA-T TMC2209-LA          XC6206P332MR-G XC6206PxxxMR
XL1509-5.0E1 XL1509-5.0        XL1509-ADJTRE1 XL1509-ADJ      TLP293(TPL,E TLP293              TLP2761(TP,E) TLP2761
TLP291(GB) TLP291              EE2-5NU-L EE2-5NU              AQY282SX AQY282S                 AQY282EHAZ AQY282EHA
ACS712ELCTR-20A-T ACS712xLCTR-20A                             NRF52832-QFAA-R nRF52832-QFxx    CP2102N-A02-GQFN24R CP2102N-Axx-xQFN24
MT41K256M16TW-107 MT41K256M16TW                               MT41K256M16TW-107:P MT41K256M16TW
MT48LC16M16A2P-6A MT48LC16M16A2P                              MT48LC16M16A2TG-7E:D MT48LC16M16A2TG
SI5351A-B-GTR Si5351A-B-GT     CD74HC4067SM96 CD74HC4067SM    LP5907MFX-3.3/NOPB LP5907MFX-3.3 AMS1117-3.3V AMS1117-3.3
ESD5Z5.0T1G ESD5Zxx            NCV8402ASTT1G NCV8402xST       NUP2105LT1G NUP2105L             MBR0540T1G MBR0540
SHT40-AD1B-R2 SHT4x            BC847B BC847                   BC857C BC857                     BC817-40 BC817
BC817-40,215 BC817             BC817W-25 BC817W               BC327-40 BC327                   BC547C BC547
""".split()

# a letter that makes another chip, another package or another order of the pins, and numbers that no maker sells
OTHER = """
AMS1117-1.2 AMS1117-1.0 ESP32-S3-WROOM-1-N16R8 ESP32-WROOM-32E-N8R2 ESP32-S3R8 ESP32-S3FH4R2 ESP32-S3N8 ESP32-S3-WROOM-1U
ESP32-S3-WROOM-1U-N8 ESP32-C3FH4AZ ESP32-C6-MINI-1U-N4 STM32G0B1KET6N MCP6001RT-I/OT MCP6001UT-I/OT BAT54WS 2N3904S TUSB320LAIRWBR
LSM6DS3TR-C LSM6DS3USTR TLP250(TP1,F) TLP250(D4-TP1,F) TLP2761(LF4,E TLP291(TP1,E ATMEGA8A-PT TJA1021T/20/CM,118 NEO-M8Q-01A
PCF8563T/F4,118 LM3670MF-1.2 BC847BS DMG2302UK-7 BAT54T1G LMR51430XDDCR LM2903BQDRQ1 LTC4364IMS-2#PBF AP2112K-3.3X AP2112K-3.3TRG1Q
W25Q128JVSIQQ W25Q128JVSWQ ATMEGA328P-15AZ ATMEGA328P-MMU ATMEGA328P-MH MT41K256M16TW-107XYZ XC6206P332MR-GQ NRF52840-CKAA-R
2N7002T-7-F SI5351A-B-GMX MMBT3904-13R EE2-5NUH AMS1117-3.3VX BC847BW BC847BT BC857BV BC817-40W BC847D BC327-60 BC547BTA BC327-40RL1G
MBR0540WT1G NUP2105WT1G LAN8720A-EZK LAN8710A-CP LAN8720AX SHT40-AD1B-R9 AP7361C-12ER BAT54AT
""".split()


def _split(mpn):
    """KiCad's name for a number, and what order_codes makes of the rest."""
    ref, how = _shipped().find_symbol(mpn)
    head, code = OC.split(mpn, how)
    return ref, OC.same_part(head, code) if code else None


def test_a_makers_code_that_orders_the_same_part():
    for mpn, name in zip(SAME[::2], SAME[1::2]):
        ref, same = _split(mpn)
        assert ref and ref.split(":")[-1] == name and same, (mpn, name, ref, same)


def test_a_letter_on_no_list_stays_a_look():
    for mpn in OTHER:
        ref, same = _split(mpn)                                       # (or KiCad's own symbol for it: STM32G0B1KETxN)
        assert not same, (mpn, ref, same)


def test_kicad_draws_no_other_part_under_a_number_the_list_calls_the_same():
    names = {norm_mpn(n): n for n in _shipped().symbols}
    clash = []
    for name in _shipped().symbols:
        at = [i for i, c in enumerate(name) if c.isalnum()]
        for k in range(len(at) - 1, 4, -1):
            head, rest = name[:at[k - 1] + 1].upper(), name[at[k - 1] + 1:].upper()
            if norm_mpn(head) in names and OC.same_part(head, rest):
                clash.append((names[norm_mpn(head)], name, OC.same_part(head, rest)))
    assert not clash, clash


def test_a_code_is_its_own_makers():
    by = OC.made_by
    assert by("Diodes Incorporated", "DIODES") and by("Diodes Incorporated", "BCD Semi") and by("Diodes Incorporated", "Zetex")
    assert not by("Diodes Incorporated", "UMW") and not by("Diodes Incorporated", "onsemi")
    assert by("Microchip", "Atmel") and by("Trinamic", "Analog Devices") and by("KEMET", "TOKIN") and by("Nexperia", "NXP")
    assert by("", "anyone")                                            # a row that is no one maker's: 3.3V for 3.3


# ---------------------------------------------------------------- the letters name a package: the land KiCad draws for the symbol
def test_a_makers_package_letters_name_the_land():
    P = OC.package_code
    ti, sot5, so8 = "Texas Instruments", "SOT-23-5", SO8.split(":")[1]
    for maker, rest, land, code in (
            (ti, "DBVR", "SOT-23-6", "DBV"), (ti, "IDBVR", sot5, "DBV"), (ti, "IDGSR", "TSSOP-10_3x3mm_P0.5mm", "DGS"),
            (ti, "DR", so8, "D"), (ti, "DRG4", "SOIC-14_3.9x8.7mm_P1.27mm", "D"), (ti, "PWR", "TSSOP-16_4.4x5mm_P0.65mm", "PW"),
            (ti, "DCKR", "SOT-353_SC-70-5", "DCK"), (ti, "IDBZT", "SOT-23", "DBZ"), (ti, "QDBVRQ1", "SOT-23-6", "DBV"),
            (ti, "RQMR", "Texas_RQM0029A_VQFN-29_4x4mm_P0.4mm", "RQM"), (ti, "RGTR", "VQFN-16-1EP_3x3mm_P0.5mm_EP1.68x1.68mm_ThermalVias", "RGT"),
            (ti, "DRTR", "Texas_DRT-3", "DRT"), (ti, "DWR", "SOIC-16W_7.5x10.3mm_P1.27mm", "DW"), (ti, "IPAGR", "TQFP-64_10x10mm_P0.5mm", "PAG"),
            (ti, "DCUR", "VSSOP-8_2.3x2mm_P0.5mm", "DCU"), (ti, "DCTR", "SSOP-8_2.95x2.8mm_P0.65mm", "DCT"), (ti, "P", "DIP-8_W7.62mm", "P"),
            ("Microchip", "-I/SN", so8, "SN"), ("Microchip", "T-E/SL", "SOIC-14_3.9x8.7mm_P1.27mm", "SL"), ("Microchip", "-I/P", "DIP-14_W7.62mm", "P"),
            ("Analog Devices", "BRZ", so8, "R"), ("Analog Devices", "BRUZ", "TSSOP-16_4.4x5mm_P0.65mm", "RU"),
            ("Maxim Integrated", "MUD+T", "TSSOP-14_4.4x5mm_P0.65mm", "UD"), ("Maxim Integrated", "EUR+T", "SOT-23", "UR"),
            ("onsemi", "LT1G", "SOT-23", "LT1G"), ("Diodes Incorporated", "SE-7", "SOT-353_SC-70-5", "SE"),
            ("Diodes Incorporated", "W5-7", sot5, "W5"), ("Nexperia", "GW", "SOT-353_SC-70-5", "GW"), ("Nexperia", "GV", sot5, "GV"),
            ("Nexperia", "PW-Q100J", "TSSOP-16_4.4x5mm_P0.65mm", "PW"),
            ("Nordic Semiconductor", "-QIAA-R", "Nordic_AQFN-73-1EP_7x7mm_P0.5mm", "QI")):
        assert P(maker, "X", rest, land) == code, (maker, rest, land, P(maker, "X", rest, land))


def test_letters_beside_the_package_code_or_another_land_name_nothing():
    P = OC.package_code
    ti, sot5, so8 = "Texas Instruments", "SOT-23-5", SO8.split(":")[1]
    for maker, rest, land in (
            (ti, "XDDCR", "SOT-23-6"), (ti, "LAIRWBR", "Texas_X2QFN-12_1.6x1.6mm_P0.4mm"), (ti, "BQDRQ1", so8), (ti, "SIDBVR", "SOT-23-6"),
            (ti, "TIDBVR", sot5), (ti, "ADR", so8), (ti, "UDBVR", sot5), (ti, "DBVR", "SOT-353_SC-70-5"), (ti, "DCKR", sot5),
            (ti, "DR", "SOIC-16W_7.5x10.3mm_P1.27mm"), (ti, "DBVR", "TSOT-23-5"), (ti, "PWR", "HTSSOP-16-1EP_4.4x5mm_P0.65mm_EP3.4x5mm"),
            (ti, "RTER", "VQFN-16-1EP_3x3mm_P0.5mm_EP1.68x1.68mm"), (ti, "RGER", "Texas_RGT0016A_VQFN-16-1EP_3x3mm_P0.5mm_EP1.45x1.45mm"),
            (ti, "DGSR", "VSSOP-8_3x3mm_P0.65mm"), (ti, "DBVR", ""), (ti, "R", sot5), (ti, "", sot5), (ti, "-I/SN", so8),
            (ti, "DT", so8), (ti, "PT", "DIP-8_W7.62mm"),                      # LM317MDT is a TO-252, LM358PT ST's TSSOP-8
            (ti, "AIDBVR", sot5), (ti, "P", "DIP-8_W7.62mm_LongPads"), (ti, "N", "DIP-24_W7.62mm"),
            ("Analog Devices", "BRZ", "SOIC-16_3.9x9.9mm_P1.27mm"),            # (its 16 leads come in the wide case too)
            ("Nexperia", "DP", "TSSOP-8_3x3mm_P0.65mm"),                       # a gate's DP is SOT505-2, 4.0 mm over its leads
            ("Microchip", "R-I/OT", sot5), ("Microchip", "RT-I/OT", sot5), ("Microchip", "-I/SO", so8), ("Microchip", "-I/MF", so8),
            ("Analog Devices", "BRZ", "MSOP-8_3x3mm_P0.65mm"), ("Maxim Integrated", "EUR+T", sot5), ("Maxim Integrated", "ESA+T", "SOIC-14_3.9x8.7mm_P1.27mm"),
            ("onsemi", "LT1G", "D_SOD-123"), ("onsemi", "WT1G", "SOT-23"), ("STMicroelectronics", "DR", so8), ("", "DBVR", sot5), (None, "DBVR", sot5),
            (ti, "DCUR", "SSOP-8_2.95x2.8mm_P0.65mm"), (ti, "DCTR", "VSSOP-8_2.3x2mm_P0.5mm"), (ti, "CDR", so8), (ti, "GW", "SOT-353_SC-70-5"),
            ("Diodes Incorporated", "SE-7", sot5), ("Diodes Incorporated", "FW5-7", sot5), ("Nexperia", "GM", "SOT-353_SC-70-5"),
            ("Nexperia", "GW", sot5), ("Nordic Semiconductor", "-CKAA-R", "Nordic_AQFN-73-1EP_7x7mm_P0.5mm")):
        assert not P(maker, "X", rest, land), (maker, rest, land, P(maker, "X", rest, land))


def test_a_grade_is_read_only_where_the_sheet_calls_it_one():
    """TL072C is the TL072 for 0 to 70 degrees; SN74CBT3253C is another chip than the SN74CBT3253."""
    P, ti, so8 = OC.package_code, "Texas Instruments", SO8.split(":")[1]
    assert P(ti, "TL072", "CDR", so8) == P(ti, "TL082", "BCDR", so8) == P(ti, "LM358", "ADR", so8) == "D"
    assert not P(ti, "SN74CBT3253", "CDR", so8) and not P(ti, "TL072", "XDR", so8) and not P(ti, "TL072", "HIDR", so8)
    # INA226AI is the only INA226 there is; TI's LMV321A has other pins in the SOT-23-5 than the LMV321
    for name, code, land in (("INA226", "AIDGSR", "TSSOP-10_3x3mm_P0.5mm"), ("REF3012", "AIDBZT", "SOT-23"), ("OPA365", "AIDBVR", "SOT-23-5"), ("LMV358", "AIDR", so8),
                             ("LM358", "BIDR", so8), ("LM2903", "BQDRQ1", so8), ("LM339", "BIPWR", "TSSOP-14_4.4x5mm_P0.65mm"), ("LM2904", "BAIDR", so8)):
        assert P(ti, name, code, land), (name, code)
    assert not P(ti, "LMV321", "AIDBVR", "SOT-23-5") and not P(ti, "LMV331", "AIDBVR", "SOT-23-5") and not P(ti, "LM2903", "BTQDRQ1", so8)


def test_the_letters_name_one_of_kicads_lands():
    """KiCad has each DIP three times, plain, with long pads and with a socket: P means the plain one."""
    lands = [n for n in _shipped().footprints if n.startswith(("SOIC-", "DIP-", "SOT-23", "TSSOP-", "VSSOP-", "MSOP-"))]
    for name, code, leads, land in (("LM358", "P", 8, "DIP-8_W7.62mm"), ("LM358", "DR", 8, "SOIC-8_3.9x4.9mm_P1.27mm"), ("SN74HC595", "N", 16, "DIP-16_W7.62mm"),
                                    ("LM358", "DR", 14, "SOIC-14_3.9x8.7mm_P1.27mm"), ("LM358", "DR", 5, ""), ("LM358", "X", 8, "")):
        assert OC.land_of("Texas Instruments", name, code, lands, leads) == land, (name, code, leads)


def test_whose_letters_they_are():
    assert OC.letters_of("SN74HC00DR", "DR") == OC.letters_of("CD74HC4067M96", "M96") == "Texas Instruments"
    assert OC.letters_of("74HC595D", "D") == OC.letters_of("74LVC1G17GW", "GW") == "Nexperia" and OC.letters_of("BSS138LT1G", "LT1G") == "onsemi"
    assert not OC.letters_of("NE5532D", "D") and not OC.letters_of("74HCT04DR", "DR")
    assert OC.anybodys("D") and OC.anybodys("CP") and not OC.anybodys("DR") and not OC.anybodys("DBVR") and not OC.anybodys("ID")


# ---------------------------------------------------------------- what the line says must be known of the part
FLASH = "Memory Flash ; 128Mbit / 16MiB Serial Flash Memory, Standard/Dual/Quad SPI, 2.7-3.6V, SOIC-8 ; flash memory SPI QPI DTR ; W25Q128JVSIQ"
LDO = "Regulator Linear ; 600mA low dropout linear regulator, with enable pin, 3.8V-6V input voltage range, 3.3V fixed positive output, SOT-23-5 ; AP2112K-3.3TRG1"
OPAMP = "Amplifier Operational ; Dual Low-Noise JFET-Input Operational Amplifiers, DIP-8/SOIC-8 ; dual opamp ; TL072CDR"
FET = "Transistor FET ; 0.115A Id, 60V Vds, N-Channel MOSFET, SOT-23 ; N-Channel Switching MOSFET ; 2N7002-7-F"
CAN = "Interface CAN LIN ; CAN Bus Transceivers, 3.3V, 1Mbps, Low-Power capabilities, SOIC-8 ; can transeiver ti low-power ; SN65HVD230DR"
CAN5 = "Interface CAN LIN ; High-Speed CAN Transceiver, separate VIO, silent mode, SOIC-8 ; High-Speed CAN Transceiver ; TJA1051T/3/1J ; TJA1051T/3"
BUCK = "Regulator Switching ; 3A Step-Down Converter with DCS-Control, Adjustable Output Voltage, 3-17V Input Voltage, QFN-16 ; step-down dcdc ; TPS62130ARGTR"
DIODE = "Diode ; 75V 0.15A Fast Switching Diode, SOD-123 ; diode ; 1N4148W-7-F ; 1N4148W"
DIODES = "Diode ; BAV99 High-speed switching diodes, SOT-23 ; diode ; BAV99-7-F ; BAV99"
DARLINGTONS = "Transistor Array ; High Voltage, High Current Darlington Transistor Arrays, SOIC16/SOIC16W/DIP16/TSSOP16 ; darlington transistor array ; ULN2003ADR"
BLE = "MCU Nordic ; Multiprotocol BLE/ANT/2.4 GHz/802.15.4 Cortex-M4F SoC, AQFN-73 ; nRF52 BLE ; NRF52840-QIAA-R ; NRF52840"
TVS = "Diode ; ESD Protection Diode, SOD-523 ; esd tvs unidirectional diode ; ESD5Z5.0T1G ; ESD5Z5.0"
OPTO = "Isolator ; DC Optocoupler, Vce 80V, CTR 50-100%, SOP4 ; NPN DC Optocoupler ; TLP293(TPL,E ; TLP293"
SDRAM = "Memory RAM ; 256M – (16M x 16 bit) Synchronous DRAM (SDRAM), TSOP-II-54 ; SDRAM PC133 256Mb 16Mbx16 MEMORY ; MT48LC16M16A2P-75"
DDR3 = "Memory RAM ; 4Gb 256Mx16 DDR3L-1866 SDRAM, FBGA-96 ; 4Gb DDR3L ; MT41K256M16TW-107:P"
ADC = "Analog ADC ; A/D Converter, 12-Bit, 4-Channel, SPI Interface, 2.7V-5.5V ; 12bit ADC Reference Single Supply SPI 4ch ; MCP3204-CI/SL"
USB = "Interface USB ; Full/Low Speed, iCoupler USB Digital Isolator, 2.5kV protection ; usb isolation ; ADUM3160BRWZ-RL"
GATE = "74xGxx ; Single AND Gate, Low-Voltage CMOS ; Single Gate AND LVC CMOS ; SN74LVC1G08DBVR"
AVR = "MCU Microchip ATmega ; 20MHz, 32kB Flash, 2kB SRAM, 1kB EEPROM, TQFP-32 ; AVR 8bit Microcontroller MegaAVR ; ATMEGA328P-AU"
EE1M = "Memory EEPROM ; I2C Serial EEPROM, 1024Kb, SOIC-8 ; I2C Serial EEPROM ; 24LC1025-I/SN"
SHIFTER = "Logic LevelTranslator ; Bidirectional  level-shifting voltage translator, TSSOP-20 ; 8-bit ; TXS0108EPWR"


def test_a_line_that_says_no_more_than_is_known():
    U = OC.unknown_words
    for line, facts in (("W25Q128JVSIQ", FLASH), ("128Mb SPI flash, 133MHz", FLASH), ("IC FLASH 128MBIT SPI/QUAD 8SOIC", FLASH), ("16MB QSPI NOR", FLASH),
                        ("16M x 8 flash", FLASH), ("128M-bit Serial Flash 2.7V ~ 3.6V", FLASH), ("FLASH 3V", FLASH.replace("2.7-3.6V", "2.7-3.6V, 3V")),
                        ("LDO 3.3V 600mA SOT-23-5", LDO), ("3V3 LDO", LDO), ("IC REG LINEAR 3.3V 600MA SOT25", LDO), ("LDO Voltage Regulator 55uA Iq", LDO),
                        ("Dual JFET opamp", OPAMP), ("2 channel op amp", OPAMP), ("IC OPAMP JFET 2 CIRCUIT 8SOIC", OPAMP), ("audio buffer, low noise", OPAMP),
                        ("MOSFET N-CH 60V 115MA SOT23-3", FET), ("N-Channel 60 V 115mA (Ta) 370mW", FET), ("1 N-channel, 7.5 ohm", FET), ("NMOS", FET),
                        ("1Mbit I2C EEPROM", EE1M), ("IC EEPROM 1MBIT I2C 8SOIC", EE1M), ("128KB EEPROM", EE1M), ("16384KB flash", FLASH),
                        ("8-bit level shifter, bidirectional", SHIFTER), ("", FET), (None, None)):
        assert not U(line, facts), (line, U(line, facts))


def test_what_real_lists_say_beside_a_number_that_is_right():
    """44 of the 394 parts of 589 real lists that these letters stand on were held for words, and each number was right: a supply
    voltage, an isolation, a test condition, a diode's current, a count of reels, a link."""
    U = OC.unknown_words
    for line, facts in (("SMD IC Logic;Single 2–Input Positive-AND Gate,1.65V to 5.5V;SOT-23-5", GATE), ("rating: 5.5 V tolerant input", GATE), ("3.3V->5V driver SC-74A", GATE),
                        ("CAN transceiver, 5 V supply, 3.3 V logic, ECU bus", CAN5), ("HS-CAN-Transceiver, VIO 3.3 V; STB haengt an PERI_EN", CAN5),
                        ("Optoisolator Transistor Output 3750Vrms 1 Channel 4-SO", OPTO), ("USB Digital Isolator 2500Vrms 2 Channel 12Mbps 25kV/µs CMTI 16-SOIC", USB),
                        ("4-ch 12-bit SAR ADC, SPI, ratiometric to +3V3_H", ADC), ("TPS62130 3.3V Buck", BUCK), ("Switching Diode 75V 300mA (VPP_2V5 drop)", DIODE),
                        ("1N4148WS Series 2 A 75 V 200 mW", DIODE), ("SMD MOSFET N-CH;60V-2V-2A-82mR", FET), ("40V 300mW 100@10mA,1V 200mA N-Channel", FET.replace("60V", "40V")),
                        ("100,000 cycles 10uA 120ms@(32KB) 133MHz 2.7V~3.6V 128Mbit 3ms SPI SOIC-8", FLASH), ("SPI flash (262k+ stk Preferred)", FLASH),
                        ("SPI flash 5K/REEL", FLASH), ("256Mb CMOS DRAM, 16Mb x 16Bit x 4 Banks, 54-Pin TSOP", SDRAM), ("DDR3L SDRAM 4Gb x16 1866 MHz", DDR3),
                        ("Datasheet: https://shop.example/9V/64Mbit-3832vdc.pdf", LDO), ("TVS DIODE 5VWM 11.6VC SOD523", TVS), ("LDO, 5V in, 3.3V out", LDO),
                        ("3.8V to 32V input, low Iq synchronous buck", LDO), ("IC REG LINEAR 3.3V 200MA SOT23-3", LDO), ("CAN Bus Transceiver, 3 V to 3.6 V", CAN),
                        ("DIODE GEN PURP 100V 300MA SOD123", DIODE), ("Drive Voltage (Max Rds On): 5V", FET), ("DIODE ARRAY GP 75V", DIODES), ("dual diode in series", DIODES),
                        ("Transistor Array 7 NPN Darlington 50V 500mA", DARLINGTONS), ("BLE SoC 1MB flash 256KB RAM", BLE)):
        assert not U(line, facts), (line, U(line, facts))


def test_a_line_that_says_something_else_of_the_part():
    """Lines of the third check of the first version of these lists: each came out ready on the part beside it."""
    U = OC.unknown_words
    for line, facts, said in (("IC FLASH 64M SPI", FLASH, "64M"), ("64Mbit", FLASH, "64Mbit"), ("8MB flash", FLASH, "8MB"), ("64K x 8", FLASH, "64K x 8"),
                              ("EEPROM", FLASH, "EEPROM"), ("SRAM 128Mb", FLASH, "RAM"), ("1.8V flash", FLASH, "1.8V"), ("LDO 5 Volt", LDO, "5 Volt"),
                              ("REG LINEAR 9V", LDO, "9V"), ("5V0", LDO, "5V0"), ("LDO adjustable", LDO, "adjustable"), ("LDO ADJ 600mA", LDO, "adjustable"),
                              ("1A LDO", LDO, "1A"), ("negative regulator", LDO, "negative"), ("Ch: 1", OPAMP, "Ch: 1"), ("1 Amplifier", OPAMP, "1 Amplifier"),
                              ("quad opamp", OPAMP, "quad"), ("single op-amp", OPAMP, "single"), ("4 channels", OPAMP, "4 channels"),
                              ("comparator, dual", OPAMP, "comparator"), ("Dual N-MOSFET", FET, "Dual"), ("2 N-Channel (Dual)", FET, "Dual"),
                              ("P-Channel 60V", FET, "P-channel"), ("PMOS", FET, "P-channel"), ("N/P-CH", FET, "P-channel"), ("NPN", FET, "NPN"),
                              ("100V FET", FET, "100V"), ("Mosfet array", FET, "array"), ("4-bit", SHIFTER, "4-bit"), ("open drain", SHIFTER, "open drain"),
                              ("5V", CAN, "5V"), ("P\u2011Channel MOSFET", FET, "P-channel"), ("LDO 5\u00a0V", LDO, "5 V"), ("稳压器 输出5V 2A", LDO, "5V"),
                              ("Voltage (V): 5", LDO, "5V"), ("Output Voltage: 5.0", LDO, "5.0V"), ("Imax [A]: 4", LDO, "4A"), ("Capacity (Mbit): 64", FLASH, "64Mbit"),
                              ("TVS DIODE 3.3VWM 14.1VC SOD523", TVS, "3.3VWM"), ("NOR Flash 1024M", FLASH, "1024M"), ("2x N-Channel MOSFET", FET, "2x"),
                              ("Dual op amp", LDO, "op amp"), ("comparator", LDO, "comparator"), ("LDO voltage regulator 3.3V", CAN, "linear regulator"),
                              ("Buck converter", OPAMP, "DC-DC converter"), ("Microcontroller", CAN, "microcontroller"), ("Power MOSFET", FLASH, "MOSFET"),
                              ("CAP CER 10UF X5R 0805", LDO, "capacitor"), ("RES 0.01 OHM 1% 1W 2512", CAN, "resistor"), ("CRYSTAL 16.0000MHZ", AVR, "crystal"),
                              ("LED GREEN CLEAR 0603", FET, "LED"), ("CONN HEADER VERT 4POS", GATE, "connector"), ("IC GATE NOR 4CH 2-INP", GATE, "4CH"),
                              ("EEPROM 512Kbit", EE1M, "512Kbit"), ("2Mbit EEPROM", EE1M, "2Mbit"), ("64KB EEPROM", EE1M, "64KB"),
                              ("Single 2-input OR gate", GATE, "OR gate"), ("IC GATE NAND 1CH 2-INP", GATE, "NAND gate"), ("RS-485 transceiver", CAN, "RS-485")):
        heard = U(line, facts) or OC.other_kind(line, facts)                                # (the two are asked of every such part)
        assert heard.lower() == said.lower(), (line, heard, said)


# ---------------------------------------------------------------- the whole way through the librarian
def _foot(name, pins=8, pitch=0.5, span=3.0, wide=0.8):
    """A KiCad footprint with its pads in two rows, numbered round from the top left (SOT-353: three and two)."""
    left = (pins + 1) // 2
    at = [(-span / 2, (i - (left - 1) / 2) * pitch) for i in range(left)]
    ys = [y for _, y in at] if pins % 2 == 0 else [at[0][1], at[-1][1]]
    at += [(span / 2, y) for y in reversed(ys)]
    pads = "\n".join(f'  (pad "{n}" smd roundrect (at {x:g} {y:g}) (size {wide:g} {pitch * 0.6:g}) (layers "F.Cu" "F.Paste" "F.Mask") (roundrect_rratio 0.25))'
                     for n, (x, y) in enumerate(at, 1))
    x, y = span / 2 + wide, left * pitch / 2 + 0.6
    yard = "\n".join(f'  (fp_rect (start -{x:g} -{y:g}) (end {x:g} {y:g}) (stroke (width 0.05) (type solid)) (fill none) (layer "{la}"))'
                     for la in ("F.CrtYd", "F.Fab"))
    return f'(footprint "{name}" (version 20240108) (generator "pcbnew") (layer "F.Cu") (attr smd)\n{pads}\n{yard}\n)\n'


SMALL = {"Package_TO_SOT_SMD:SOT-353_SC-70-5": (5, 0.65, 1.9), "Package_SO:VSSOP-8_2.3x2mm_P0.5mm": (8, 0.5, 3.0),
         "Package_SO:SSOP-8_2.95x2.8mm_P0.65mm": (8, 0.65, 3.8), "Package_SO:SOIC-14_3.9x8.7mm_P1.27mm": (14, 1.27, 5.0),
         "Diode_SMD:D_SMA": (2, 2.8, 4.0)}
OPS = "SOIC*3.9x4.9mm*P1.27mm* DIP*W7.62mm*"


HEAD = "Designator,Qty,Value,Footprint,Manufacturer,Mfr. Part #,Description,Voltage\n"


def _ready(tmp_path, lines, name, pins=8, land=SO8, datasheet=NXP, filters="", lib="Test_Lib", desc="A chip for tests", first=None, search=None):
    """Lines of a list through the whole librarian, KiCad's symbol `name` with its land drawn -> (status, what held it, the item).
    first: lines the same folder was run with before; search: what the part search answers now {column: text}."""
    text = TL.ksym(name, [str(i) for i in range(1, pins + 1)], footprint=land, datasheet=datasheet, desc=desc)
    if filters:
        text = text.replace('    (property "Description"', f'    (property "ki_fp_filters" "{filters}" (at 0 0 0) (effects (font '
                            '(size 1.27 1.27)) hide))\n    (property "Description"')
    lands = {ref: _foot(ref.split(":")[1], *size) for ref, size in SMALL.items()}
    with mock.patch.dict(TL.FOOTS, {**lands, "Package_TO_SOT_SMD:SOT-23": SP.build("SOT-23")[0]}):
        http = TL.FakeHTTP(syms={f"{lib}:{name}": text})
    for part in filter(None, (first, lines)):
        triage = L.T.triage
        with mock.patch.object(L.T, "triage", lambda *a, **k: [dict(r, **(search or {}) if part is lines else {}) for r in triage(*a, **k)]):
            item, = TL.run(tmp_path, http, HEAD + part + "\n", sources=["kicad"])[0].values()
    return item["status"], " | ".join(map(str, item.get("hold_reasons") or [])), dict(item, tried=item["librarian"]["tried"])


def _each(tmp_path, cases):
    """[(case, status, why, item)] of (line, **how) cases, each in a folder of its own."""
    for i, (line, how) in enumerate(cases):
        d = tmp_path / str(i)
        d.mkdir()
        yield (line, *_ready(d, line, **how))


@lite
def test_a_line_with_such_a_code_comes_out_with_no_look(tmp_path):
    status, why, item = _ready(tmp_path, "U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,CAN transceiver,", "TJA1051T-3")
    assert status == "ready", why
    assert item["source"]["symbol"] == "kicad:Test_Lib:TJA1051T-3" and item["source"]["footprint"] == "kicad:" + SO8, item["source"]
    assert any("production site" in t for t in item["tried"]), item["tried"]


@lite
def test_package_letters_that_name_kicads_own_land_need_no_look(tmp_path):
    status, why, item = _ready(tmp_path, "U1,1,SN65HVD230,,,SN65HVD230DR,,", "SN65HVD230", datasheet=TI)
    assert status == "ready", why
    assert any("'DR'" in t and "SOIC-8_3.9x4.9mm_P1.27mm" in t for t in item["tried"]), item["tried"]


@lite
def test_a_symbol_with_no_land_takes_the_one_its_letters_name(tmp_path):
    drawn = dict(name="LM358", land="", datasheet=TI, desc="Dual Operational Amplifiers")
    (_, status, why, item), (_, other, held, _) = _each(tmp_path, (
        ("U1,1,LM358,,,LM358DR,,", dict(drawn, filters=OPS)), ("U1,1,LM358,,,LM358DR,,", dict(drawn, filters="DIP*W7.62mm*"))))
    assert status == "ready" and item["source"]["footprint"] == "kicad:" + SO8, (why, item["source"])
    assert other == "held" and "check the variant" in held, held              # (KiCad does not draw that symbol for a SOIC)


@lite
def test_a_line_that_names_another_package_maker_or_part_stays_a_look(tmp_path):
    can, sn = dict(name="TJA1051T-3", desc="CAN transceiver, 4.5V-5.5V"), dict(name="SN65HVD230", datasheet=TI, desc="CAN Bus Transceivers, 3.3V, 1Mbps, SOIC-8")
    for line, status, why, item in _each(tmp_path, (
            ("U1,1,TJA1051,SOIC-8,Acme Semi,TJA1051T/3/1J,,", can), ("U1,1,TJA1051,HVSON-8,NXP,TJA1051T/3/1J,,", can),
            ("U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,CAN 3.3V,", can), ("U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,,24V", can),
            ("U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1X,,", can), ("U1,1,SN65HVD230,MSOP-8,,SN65HVD230DR,,", sn),
            ("U1,1,SN65HVD230,,Acme Semi,SN65HVD230DR,,", sn), ("U1,1,SN65HVD230,,,SN65HVD230DR,,", dict(sn, datasheet="https://www.st.com/x.pdf")),
            ("U1,1,SN65HVD230 5V,,,SN65HVD230DR,,", sn), ("U1,1,SN65HVD230,,,SN65HVD230DR,dual comparator,", sn),
            ("U1,1,SN65HVD230,,,SN65HVD230DGKR,,", sn))):
        assert status == "held", (line, item["tried"])
    status, why, _ = _ready(tmp_path, "U1,1,SN65HVD230,SOIC-8,TI,SN65HVD230DR,CAN 3.3V 1Mbps,3.3V", **sn)
    assert status == "ready", why


@lite
def test_a_bare_d_or_p_counts_only_where_the_line_says_whose_it_is(tmp_path):
    """NE5532D is TI's SOIC-8, and onsemi's with 16 pins; LM358P TI's DIP-8 and ST's TSSOP-8. DR is TI's alone."""
    amp = dict(name="NE5532", land="", datasheet=TI, filters=OPS, desc="Dual Low-Noise Operational Amplifiers")
    cases = (("U1,1,NE5532,,,NE5532D,,", False), ("U1,1,NE5532,,TI,NE5532D,,", True), ("U1,1,NE5532,SOIC-8,,NE5532D,,", True),
             ("U1,1,NE5532,SO,,NE5532D,,", False), ("U1,1,NE5532,,onsemi,NE5532D,,", False), ("U1,1,NE5532,,,NE5532DR,,", True))
    for (line, free), (_, status, why, item) in zip(cases, _each(tmp_path, [(line, amp) for line, _ in cases])):
        assert (status == "ready") == free, (line, why, item["source"])


@lite
def test_one_makers_code_says_nothing_on_another_makers_symbol(tmp_path):
    """KiCad drew LM329 from Linear's sheet and TI's LM329DZ/NOPB has other leads; a 2N7002 is a 2N7002 whoever makes it, and the
    letters of a TVS name its case: SMAJ is the SMA of every maker."""
    tos = dict(pins=3, land="Package_TO_SOT_SMD:SOT-23")
    cases = (("U1,1,LM329,,,LM329DZ/NOPB,,", dict(tos, name="LM329DZ", datasheet="https://www.analog.com/media/en/x.pdf"), False),
             ("U1,1,LM329,,,LM329DZ/NOPB,,", dict(tos, name="LM329DZ", datasheet=TI), True),
             ("Q1,1,2N7002,,,2N7002-7-F,,", dict(tos, name="2N7002", datasheet="https://www.onsemi.com/pub/x.pdf"), True),
             ("D1,1,SMAJ5.0A,,Diodes Incorporated,SMAJ5.0A-13-F,,", dict(pins=2, land="Diode_SMD:D_SMA", name="SMAJ5.0A", datasheet="https://www.littelfuse.com/x.pdf"), True),
             ("D1,1,SMAJ5.0A,,Bourns,SMAJ5.0A,,", dict(pins=2, land="Diode_SMD:D_SMA", name="SMAJ5.0A", datasheet="https://www.littelfuse.com/x.pdf"), True),
             ("D1,1,SS34,,onsemi,SS34,,", dict(pins=2, land="Diode_SMD:D_SMA", name="SS34", datasheet="https://www.vishay.com/x.pdf"), False))
    for (line, _, free), (_, status, why, item) in zip(cases, _each(tmp_path, [case[:2] for case in cases])):
        assert (status == "ready") == free, (line, why, item["source"])


@lite
def test_a_hold_says_what_the_line_says_and_what_is_known_of_the_part(tmp_path):
    can, amp = dict(name="TJA1051T-3", desc="CAN transceiver, 4.5V-5.5V"), dict(name="LM358", land="", datasheet=TI, filters=OPS, desc="Dual Operational Amplifiers")
    for (_, status, why, _), said, plain in zip(_each(tmp_path, (
            ("U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,CAN 3.3V,", can), ("U1,1,TJA1051,SOIC-8,Acme Semi,TJA1051T/3/1J,,", can),
            ("U1,1,LM358,DIP-8_W7.62mm,,LM358DR,,", amp))), (
            "part kind: the BOM line says 3.3V but the text of KiCad symbol Test_Lib:TJA1051T-3 (TJA1051T/3/1J without '/1J') says nothing of it: ",
            "maker: the BOM names Acme Semi but the part number TJA1051T/3/1J ends in NXP's letters '/1J': check whose part it is",
            f"footprint: the BOM names DIP-8_W7.62mm but the letters 'DR' in its part number mean {SO8}: check which package"), (
            "says nothing of it", "the part number TJA1051T/3/1J ends in NXP's letters", f"but the letters 'DR' in its part number mean {SO8}.")):
        assert status == "held" and said in why, why
        told = M.explain("verify: " + next(r for r in why.split("verify: ") if said in r).rstrip(" |"))
        assert told["code"].startswith("librarian.") and plain in told["text"] and "variant" not in told["text"], told


@lite
def test_every_line_of_the_part_is_asked_and_asked_again_later(tmp_path):
    """A part is released on what its lines say then: a second line, or a word put in after the release, is asked too."""
    can, good = dict(name="TJA1051T-3", desc="CAN transceiver, 4.5V-5.5V"), "U1,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,CAN transceiver,"
    for line, status, why, _ in _each(tmp_path, (
            (f"{good}\nU2,1,TJA1051,SOIC-8,NXP,TJA1051T/3/1J,CAN 3.3V,", can), (f"{good}\nU2,1,TJA1051,SOIC-8,Acme Semi,TJA1051T/3/1J,CAN,", can))):
        assert status == "held" and "U2" in why, (line, why)
    for i, (after, says) in enumerate(((good, ""), (good.replace("transceiver", "transceiver 3.3V"), "says 3.3V"), (good.replace("NXP", "Acme Semi"), "Acme Semi"))):
        d = tmp_path / f"again{i}"
        d.mkdir()
        status, why, _ = _ready(d, after, first=good, **can)
        assert status == ("held" if says else "ready") and says in why, (after, why)


@lite
def test_a_finished_part_is_asked_whatever_was_edited(tmp_path):
    """The words of a released part count on a later run too: a column nobody reads into the part, a second line, a part search
    that now knows it from another maker, and a run that cannot reach KiCad's library."""
    sn = dict(name="SN65HVD230", datasheet=TI, desc="CAN Bus Transceivers, 3.3V, 1Mbps, SOIC-8")
    good = "U1,1,SN65HVD230,,,SN65HVD230DR,CAN transceiver,"
    for i, (after, search, says) in enumerate((
            (good, None, ""), (good + "3.3V", None, ""), (good + "5V", None, "says 5V"), (f"{good}\nU2,1,SN65HVD230,,,SN65HVD230DR,RS-485 5V,", None, "U2"),
            (good, {"src_mpn": "SN65HVD230DR", "src_manufacturer": "UMW"}, "the part search lists UMW"),
            (good, {"src_mpn": "SN65HVD230DR", "src_several": "yes"}, "several makers"))):
        d = tmp_path / f"edit{i}"
        d.mkdir()
        status, why, _ = _ready(d, after, first=good, search=search, **sn)
        assert status == ("held" if says else "ready") and says in why, (after, search, why)
    d = tmp_path / "offline"
    d.mkdir()
    assert _ready(d, good, **sn)[0] == "ready"
    for line, status in ((good.replace("CAN transceiver", "CAN-Transceiver"), "ready"), (good.replace("transceiver", "transceiver 5V"), "held")):
        (d / "bom.csv").write_text(HEAD + line + "\n", encoding="utf-8")
        item, = L.run(d / "bom.csv", [], d / "out", cache=d / "empty", offline=True, sources=["kicad"], log=lambda *a, **k: None)
        assert item["status"] == status, (line, item["hold_reasons"])


@lite
def test_the_makers_pin_table_still_decides(tmp_path):
    """What frees the line is not the datasheet, so the comparison with its pin table (Run.library_symbol_check) must still
    run: its 'tried' line may not read as one that was confirmed against the PDF."""
    for line, _, _, item in _each(tmp_path, (("U1,1,X,SOIC-8,,TJA1051T/3/1J,,", dict(name="TJA1051T-3")),
                                             ("U1,1,X,SOIC-8,,SN65HVD230DR,,", dict(name="SN65HVD230", datasheet=TI)))):
        assert not any(" confirmed: " in t for t in item["tried"]), item["tried"]
        assert any("not compared with the datasheet" in t for t in item["tried"]), item["tried"]


@lite
def test_a_gate_with_another_makers_letters_takes_their_land(tmp_path):
    """KiCad draws one 74LVC1G07 from TI's sheet, with no land: Diodes' SE and Nexperia's GW are the SOT-353, TI's DCU the small VSSOP."""
    gate = dict(land="", datasheet=TI, lib="74xGxx")
    want = ("SOT-353_SC-70-5", "SOT-353_SC-70-5", "VSSOP-8_2.3x2mm_P0.5mm", "SSOP-8_2.95x2.8mm_P0.65mm")
    for land, (line, status, why, item) in zip(want, _each(tmp_path, (
            ("U1,1,X,,,74LVC1G07SE-7,,", dict(gate, name="74LVC1G07", pins=5)), ('U1,1,X,,,"74LVC1G17GW,125",,', dict(gate, name="74LVC1G17", pins=5)),
            ("U1,1,X,,,SN74LVC2G08DCUR,,", dict(gate, name="74LVC2G08")), ("U1,1,X,,,74LVC2G08DCTR,,", dict(gate, name="74LVC2G08"))))):
        assert status == "ready" and item["source"]["footprint"].endswith(":" + land), (line, why, item["source"])


@lite
def test_an_sn74_number_has_tis_letters_whoever_drew_kicads_symbol(tmp_path):
    """KiCad's 74HCT04 links Nexperia's sheet; SN74HCT04DR is TI's all the same (SN74LS.. onsemi's too, with the same D and N)."""
    gate = dict(land="", datasheet="https://assets.nexperia.com/documents/data-sheet/x.pdf", lib="74xx", name="74HCT04", pins=14)
    cases = (("U1,1,X,,,SN74HCT04DR,,", True), ("U1,1,X,SOIC-14,TI,SN74HCT04D,,", True), ("U1,1,X,TSSOP-14,,SN74HCT04DR,,", False),
             ("U1,1,X,,Nexperia,SN74HCT04DR,,", False), ("U1,1,X,,,74HCT04DR,,", False))
    for (line, free), (_, status, why, item) in zip(cases, _each(tmp_path, [(line, gate) for line, _ in cases])):
        assert (status == "ready") == free, (line, why, item["source"])


if __name__ == "__main__":
    for k, f in sorted(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            print("ok", k)
