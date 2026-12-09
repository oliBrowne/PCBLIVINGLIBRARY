"""wire_schema() lists every dimension name with its whole package_schema.json text: what a dimension means differs by
package type, and the first sentence alone lost it (e2e 2026-12-07: TO-252's body length vs width read ambiguously,
since "chip: overall length L ..." was all body_length said)."""
import json

from ecadlib import datasheet as D


def dims_text():
    return D.wire_schema()["properties"]["package"]["properties"]["dims"]["description"]


def test_every_dimension_keeps_its_per_package_meaning():
    text = dims_text()
    for k in D.DIMS + D.NUM_DIMS:
        assert D.SCHEMA["properties"][k]["description"].rstrip(". ") in text, k
    assert "gullwing: body length D along the pin rows (Y)" in text
    assert "gullwing: body width E1 (X, excluding leads)" in text
    assert "EP size along X (D2)" in text and "EP size along Y (E2)" in text


def test_the_dimension_record_text_is_not_repeated_per_name():
    # RAW_DIM's "exactly as printed" sentence is the record's own description, once
    assert D.RAW_DIM["description"] not in dims_text()


def test_the_schema_stays_small_and_strict():
    assert D.count_unions(D.wire_schema()) <= D.MAX_UNIONS
    assert len(json.dumps(D.wire_schema())) < 36000
