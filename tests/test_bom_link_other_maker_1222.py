"""A link from a BOM an assistant uploaded (#470) that is also on another maker's site (#459): both labels hold it."""
from ecadlib import datasheet as D, ds_assistant as DA


def urls(link, **item):
    ln = {"mpn": "BSS138BK", "manufacturer": "Nexperia", "datasheet": link}
    return D.datasheet_urls(dict(item), ln, {}, {})


def test_another_makers_link_from_an_uploaded_bom_keeps_both_labels_and_is_asked_about():
    link = "https://www.onsemi.com/pdf/datasheet/bss138-d.pdf"
    got = dict(urls(link, bom_from="assistant"))
    where = got[link]
    assert DA.BOM_LINK in where and where.endswith(D.OTHER_MAKER)
    assert DA.bom_link({"url": link, "where": where}, "Nexperia")
    assert D._say_other_maker({"url": link, "where": where})["other_maker"] == link
    assert dict(urls(link))[link].endswith(D.OTHER_MAKER)               # a person's own BOM: another maker's, no more


def test_an_uploaded_boms_link_to_an_unknown_site_comes_last():
    link = "https://files.example.net/BSS138BK.pdf"
    got = urls(link, bom_from="assistant")
    assert len(got) > 1 and got[-1] == (link, DA.BOM_LINK)
    assert urls(link)[0][0] == link
