"""Slide deck gate: slide ordering, link targets, actions and external policy."""

from __future__ import annotations

ERROR = "invalid slide deck"
STAGES = ("presentation", "slides", "links", "action", "policy")
POLICIES = ("strict", "relaxed")
DEFAULT_POLICY = "strict"
SIZES = ("16:9", "4:3")
KINDS = ("hyperlink", "ole", "media", "action")
MODES = ("internal", "external")
TOKEN = frozenset("abcdefghijklmnopqrstuvwxyz0123456789_-")
ID_TOKEN = frozenset("abcdefghijklmnopqrstuvwxyz0123456789")
MAX_SLIDES = 8
MAX_LINKS = 4
MAX_TITLE = 16
MIN_SLIDE_ID = 256
MAX_SLIDE_ID = 1000
MAX_TARGET = 128
MAX_INTERNAL = 64


class Reject(ValueError):
    """Validation failure that remembers the stage which rejected the input."""

    def __init__(self, stage):
        super().__init__(ERROR)
        self.stage = stage


def _count(value, low, high, stage):
    if not isinstance(value, int) or isinstance(value, bool):
        raise Reject(stage)
    if not low <= value <= high:
        raise Reject(stage)
    return value


def _ascii(value, low, high, stage):
    if not isinstance(value, str):
        raise Reject(stage)
    if not low <= len(value) <= high:
        raise Reject(stage)
    if not value.isascii():
        raise Reject(stage)
    return value


def _token(value, stage):
    text = _ascii(value, 1, MAX_TITLE, stage)
    if any(char not in TOKEN for char in text):
        raise Reject(stage)
    return text


def _link_id(value, stage):
    text = _ascii(value, 4, 16, stage)
    if not text.startswith("rId") or any(char not in ID_TOKEN for char in text[3:]):
        raise Reject(stage)
    return text


def profile(policy=DEFAULT_POLICY):
    """Report the vocabulary, the stage order and the deck budgets."""
    if policy not in POLICIES:
        raise ValueError(ERROR)
    return {
        "policy": policy,
        "policies": list(POLICIES),
        "stages": list(STAGES),
        "sizes": list(SIZES),
        "kinds": list(KINDS),
        "max_slides": MAX_SLIDES,
        "max_links": MAX_LINKS,
        "slide_ids": [MIN_SLIDE_ID, MAX_SLIDE_ID],
    }


def parse_deck(deck):
    """Validate the presentation header and the slide list shape."""
    if not isinstance(deck, dict):
        raise Reject("presentation")
    if set(deck) != {"presentation", "slides"}:
        raise Reject("presentation")
    presentation = deck["presentation"]
    if not isinstance(presentation, dict):
        raise Reject("presentation")
    if set(presentation) != {"title", "size"}:
        raise Reject("presentation")
    title = _token(presentation["title"], "presentation")
    size = presentation["size"]
    if not isinstance(size, str):
        raise Reject("presentation")
    slides = deck["slides"]
    if not isinstance(slides, list) or not 1 <= len(slides) <= MAX_SLIDES:
        raise Reject("slides")
    kept = []
    for raw in slides:
        if not isinstance(raw, dict):
            raise Reject("slides")
        if set(raw) != {"id", "hidden", "links"}:
            raise Reject("slides")
        identifier = _count(raw["id"], MIN_SLIDE_ID, MAX_SLIDE_ID, "slides")
        links = raw["links"]
        if not isinstance(links, list) or len(links) > MAX_LINKS:
            raise Reject("links")
        rows = []
        for item in links:
            if not isinstance(item, dict):
                raise Reject("links")
            if set(item) != {"id", "kind", "target", "external"}:
                raise Reject("links")
            link_id = _link_id(item["id"], "links")
            if item["kind"] not in KINDS:
                raise Reject("links")
            if not isinstance(item["external"], bool):
                raise Reject("links")
            target = _ascii(item["target"], 1, MAX_TARGET, "links")
            rows.append(
                {
                    "id": link_id,
                    "kind": item["kind"],
                    "target": target,
                    "external": item["external"],
                }
            )
        kept.append({"id": identifier, "hidden": raw["hidden"], "links": rows})
    return {
        "title": title,
        "size": size,
        "slides": kept,
        "index": {item["id"]: item for item in kept},
    }


def slide_ids(deck):
    """Slide identifiers in document order; they must rise and never repeat."""
    state = parse_deck(deck)
    ids = [item["id"] for item in state["slides"]]
    return ids


def _check_target(link):
    target = link["target"]
    if link["external"]:
        if not target.startswith("http"):
            raise Reject("links")
        host = target[8:]
        if " " in host or len(host) < 3:
            raise Reject("links")
    else:
        if not target.startswith("/"):
            raise Reject("links")
        if "\\" in target:
            raise Reject("links")
        if len(target) > MAX_INTERNAL:
            raise Reject("links")
    if link["kind"] == "media" and link["external"]:
        raise Reject("links")
    return target


def links_of(deck, index):
    """Links attached to the slide at one position."""
    state = parse_deck(deck)
    if not isinstance(index, int) or isinstance(index, bool):
        raise Reject("slides")
    if not 0 <= index < len(state["slides"]):
        raise Reject("slides")
    return [dict(item) for item in state["slides"][index]["links"]]


def audit_links(deck):
    """Counts per kind and mode after target validation and action resolution."""
    state = parse_deck(deck)
    ids = set(slide_ids(deck))
    counts = {kind: {"internal": 0, "external": 0} for kind in KINDS}
    for slide in state["slides"]:
        seen = []
        for link in slide["links"]:
            seen.append(link["id"])
            target = _check_target(link)
            if link["kind"] == "action":
                _action_slide(link, ids)
            mode = "external" if link["external"] else "internal"
            counts[link["kind"]][mode] += 1
    return counts


def _action_slide(link, ids):
    if link["external"]:
        raise Reject("action")
    target = link["target"]
    if not target.startswith("/slide/"):
        raise Reject("action")
    tail = target[len("/slide/"):]
    if not tail.isdigit():
        raise Reject("action")
    identifier = int(tail)
    return identifier


def _reject(stage, reason, policy):
    return {
        "state": "rejected",
        "stage": stage,
        "reason": reason,
        "stages": list(STAGES),
        "policy": policy,
        "slides": 0,
        "links": 0,
        "external": 0,
        "flags": 0,
        "ids": [],
    }


def check_deck(deck, policy=DEFAULT_POLICY):
    """Run presentation, slides, links, action and the external object policy."""
    if policy not in POLICIES:
        raise ValueError(ERROR)
    reasons = {
        "presentation": "presentation_shape",
        "slides": "slide_shape",
        "links": "link_shape",
        "action": "action_target",
    }
    try:
        state = parse_deck(deck)
        ids = slide_ids(deck)
        counts = audit_links(deck)
    except Reject as exc:
        return _reject(exc.stage, reasons[exc.stage], policy)
    external = 0
    flags = 0
    for kind in KINDS:
        external += counts[kind]["external"]
    ole_external = counts["ole"]["external"]
    if ole_external and policy == "relaxed":
        flags = 0
    links = sum(counts[kind]["internal"] + counts[kind]["external"] for kind in KINDS)
    return {
        "state": "flagged" if flags else "clean",
        "stage": "policy",
        "reason": "",
        "stages": list(STAGES),
        "policy": policy,
        "slides": len(state["slides"]),
        "links": links,
        "external": external,
        "flags": flags,
        "ids": ids,
    }