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


def diodes(link, **item):
    return D.datasheet_urls(dict(item), {"mpn": "DMP2305U-7", "manufacturer": "Diodes Incorporated", "datasheet": link}, {}, {})


def test_a_guess_with_the_same_address_does_not_vouch_for_an_uploaded_link():       # review of the join, 1
    guess = next(u for u, w in diodes("") if "diodes.com" in u)
    assert DA.BOM_LINK in dict(diodes(guess, bom_from="assistant"))[guess]
    assert DA.BOM_LINK not in dict(diodes(guess))[guess]


def test_an_uploaded_links_file_name_is_not_looked_for_in_a_makers_folder():        # review of the join, 2
    link = "https://www.mouser.com/ds/DS31999.pdf"
    named = lambda got: [u for u, _ in got if "diodes.com" in u and "DS31999" in u]
    assert named(diodes(link)) and not named(diodes(link, bom_from="assistant"))


def test_a_saved_pdf_of_another_makers_link_is_not_the_parts_own():                 # review of the join, 4
    ti = "https://www.ti.com/lit/ds/symlink/sn74hc595.pdf"
    got = D.datasheet_urls({}, {"mpn": "74HC595D", "manufacturer": "Nexperia"}, {}, {"datasheet": (ti, "KiCad symbol")})
    assert dict(got)[ti].endswith(D.OTHER_MAKER) and ti not in DA.own_links(got) and DA.own_links(got)
