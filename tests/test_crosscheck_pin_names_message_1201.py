"""A cross-check hold on pin names says which names (MCP test 2026-12-01: FA-20H's hold read "disagree on the numbers
(? vs ?)" because the pin names' own "; " stopped the parse)."""
from ecadlib import messages as M


def test_a_pin_name_disagreement_names_both_reads():
    text, _ = M.held("crosscheck.disagree",
                     detail="second read (your assistant): pin names read 2 GND; 4 GND, second read 2 #2; 4 #4")
    assert "disagree on pin names (2 GND; 4 GND vs 2 #2; 4 #4)" in text, text
    assert "?" not in text, text


def test_the_first_disagreement_still_wins_and_numbers_keep_their_unit():
    text, _ = M.held("crosscheck.disagree", detail=(
        "the land drawing's printed numbers: not checked (the pads lie mostly outside the body); second read (your "
        "assistant): package type read gullwing, second read molded; pin names read 1 K; 2 A, second read 1 1; 2 2"))
    assert "disagree on package type (gullwing vs molded)" in text, text
    text, _ = M.held("crosscheck.disagree", detail="standard:SOIC-8: pitch read 0.5, table 0.65; body length read 3, table 4")
    assert "standard package table disagree on pitch (0.5 mm vs 0.65 mm)" in text, text
    text, _ = M.held("crosscheck.disagree", detail=(
        "second read (your assistant): body length read 3 (2.85..3.15) mm, second read 4 (3.85..4.15) mm; body width "
        "read 4 (3.85..4.15) mm, second read 3 (2.85..3.15) mm"))
    assert "disagree on body length (3 (2.85..3.15) mm vs 4 (3.85..4.15) mm)" in text, text


def test_the_line_after_the_disagreement_stays_out_of_it():
    # review 2026-12-01: the second value ran to the end of the line and lost its unit
    for tail in ("standard:SOIC-8 agrees (pitch, body length)", "held: a person's sign-off",
                 "the land drawing's printed numbers: not checked (the pads lie mostly outside the body)"):
        text, _ = M.held("crosscheck.disagree",
                         detail=f"second read (your assistant): pitch read 0.5, second read 0.65; {tail}")
        assert "disagree on pitch (0.5 mm vs 0.65 mm)" in text and tail not in text, (tail, text)
        text, _ = M.held("crosscheck.disagree", detail=("second read (your assistant): pin names read 2 GND; 4 GND, "
                                                        f"second read 2 #2; 4 #4; {tail}"))
        assert "disagree on pin names (2 GND; 4 GND vs 2 #2; 4 #4)" in text and tail not in text, (tail, text)
