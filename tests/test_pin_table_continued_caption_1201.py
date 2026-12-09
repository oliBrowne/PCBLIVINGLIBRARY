"""A pin table whose "(continued)" caption comes after its rows on the page (ST: STM32G071RBT6 p43-48, clear-rate run
2026-12-01) goes whole, as a table marked at the top of its pages did."""
from ecadlib import ds_route as DR


def test_a_pin_table_whose_continued_caption_comes_after_its_rows():
    # ST's text layer puts "Table 12. ... (continued)" at the foot of each page (STM32G071RBT6 p43-48): the whole
    # 64-pin table goes, past the page budget, as a table marked "(continued)" at the top of its pages always did
    rows = "\n".join(f"{n} PA{n} I/O FT USART_TX" for n in range(40))          # the rows come first, the caption after
    texts = ["STM32G071RB LQFP64 ordering information", "Electrical", "Figure 9. LQFP64 pinout top view",
             "Table 12. Pin assignment and description\nPin name Pin type LQFP64 PA0",
             rows + "\nTable 12. Pin assignment and description (continued)",
             rows + "\nTable 12. Pin assignment and description (continued)",
             rows + "\nTable 12. Pin assignment and description (continued)",
             rows + "\nTable 13. Port A alternate function mapping (continued) pin name",
             "Electrical characteristics", "LQFP64 package outline mm MIN NOM MAX A1 E1 D1", "LQFP64 recommended footprint"]
    pages, why = DR.pick_pages(texts, 5, "STM32G071RBT6", "LQFP-64")
    assert {4, 5, 6, 7, 10} <= set(pages), (pages, why)
    assert 8 not in pages, (pages, why)                   # another table's "(continued)": not this run's
