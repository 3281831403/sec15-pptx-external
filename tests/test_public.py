"""Public smoke tests for the slide deck external link exercise."""

from __future__ import annotations

import pytest

from pptxlink import (
    STAGES,
    audit_links,
    check_deck,
    links_of,
    parse_deck,
    profile,
    slide_ids,
)


def link(identifier="rId1", kind="hyperlink", target="https://a.example", external=True):
    return {"id": identifier, "kind": kind, "target": target, "external": external}


def slide(identifier=256, hidden=False, links=()):
    return {"id": identifier, "hidden": hidden, "links": list(links)}


def deck(slides=None, title="deck1", size="16:9"):
    return {
        "presentation": {"title": title, "size": size},
        "slides": list(slides if slides is not None else [slide()]),
    }


def test_profile_and_presentation_gate():
    prof = profile()
    assert prof["stages"] == list(STAGES)
    assert prof["sizes"] == ["16:9", "4:3"]
    assert prof["max_slides"] == 8
    assert parse_deck(deck(size="4:3"))["size"] == "4:3"
    with pytest.raises(ValueError):
        parse_deck(deck(size="16:10"))
    with pytest.raises(ValueError):
        profile("loose")


def test_slide_identifiers_rise_and_do_not_repeat():
    assert slide_ids(deck([slide(256), slide(300)])) == [256, 300]
    with pytest.raises(ValueError):
        slide_ids(deck([slide(300), slide(300)]))
    with pytest.raises(ValueError):
        slide_ids(deck([slide(300), slide(256)]))
    out = check_deck(deck([slide(300), slide(256)]))
    assert out["stage"] == "slides" and out["stages"] == list(STAGES[:2])


def test_link_identifiers_are_unique_per_slide():
    clash = deck([slide(links=[link(), link(kind="ole", target="/ppt/ole1.bin",
                                           external=False)])])
    with pytest.raises(ValueError):
        audit_links(clash)
    assert check_deck(clash)["stage"] == "links"
    same_id_other_slide = deck(
        [slide(256, links=[link()]), slide(300, links=[link()])]
    )
    assert check_deck(same_id_other_slide)["state"] == "clean"


def test_external_targets_need_https_and_a_host():
    good = deck([slide(links=[link()])])
    assert audit_links(good)["hyperlink"] == {"internal": 0, "external": 1}
    for target in ("http://a.example", "https://example", "https://a b.example"):
        with pytest.raises(ValueError):
            audit_links(deck([slide(links=[link(target=target)])]))
        assert check_deck(deck([slide(links=[link(target=target)])]))["stage"] == "links"
    internal = deck([slide(links=[link(target="/ppt/notes.xml", external=False)])])
    assert audit_links(internal)["hyperlink"] == {"internal": 1, "external": 0}


def test_actions_must_point_at_a_live_slide():
    good = deck([slide(256), slide(300, links=[link(kind="action",
                                                   target="/slide/256",
                                                   external=False)])])
    assert audit_links(good)["action"] == {"internal": 1, "external": 0}
    dead = deck([slide(256), slide(300, links=[link(kind="action",
                                                   target="/slide/999",
                                                   external=False)])])
    assert check_deck(dead)["stage"] == "action"
    assert check_deck(dead)["stages"] == list(STAGES[:4])
    assert [item["id"] for item in links_of(good, 1)] == ["rId1"]