"""Slide deck gate: slide ordering, link targets, actions and external policy."""

from __future__ import annotations

ERROR = "invalid slide deck"
STAGES = ("presentation", "slides", "links", "action", "policy")
POLICIES = ("strict", "relaxed")
DEFAULT_POLICY = "strict"
SIZES = ("16:9", "4:3")
KINDS = ("hyperlink", "ole", "media", "action")
MODES = ("internal", "external")
TITLE_CHARS = frozenset(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_"
)
DIGITS = frozenset("0123456789")
MAX_SLIDES = 8
MAX_LINKS = 4
MAX_TITLE = 16
MIN_SLIDE_ID = 256
MAX_SLIDE_ID = 1000
MAX_INTERNAL = 64
HTTPS_PREFIX = "https://"
ACTION_PREFIX = "/slide/"
LINK_ID_PREFIX = "rId"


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


def _token(value, stage):
    """Title token: one to sixteen letters, digits or underscores."""
    if not isinstance(value, str) or not 1 <= len(value) <= MAX_TITLE:
        raise Reject(stage)
    if any(char not in TITLE_CHARS for char in value):
        raise Reject(stage)
    return value


def _link_id(value, stage):
    """Link identifier: ``rId`` followed by digits, four to sixteen characters."""
    if not isinstance(value, str) or not 4 <= len(value) <= 16:
        raise Reject(stage)
    if not value.startswith(LINK_ID_PREFIX):
        raise Reject(stage)
    tail = value[len(LINK_ID_PREFIX):]
    if not tail or any(char not in DIGITS for char in tail):
        raise Reject(stage)
    return value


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


def _check_target(kind, target, external):
    """Links-stage target rules, chosen by the external flag."""
    if external:
        # Lowercase https address; host at least three chars with a dot;
        # no spaces anywhere in the target.
        if not target.startswith(HTTPS_PREFIX):
            raise Reject("links")
        if target != target.lower() or " " in target:
            raise Reject("links")
        host = target[len(HTTPS_PREFIX):].split("/", 1)[0]
        if len(host) < 3 or "." not in host:
            raise Reject("links")
    else:
        # Absolute slash path, no parent segments, no backslashes, <= 64 chars.
        if not target.startswith("/"):
            raise Reject("links")
        if "\\" in target or len(target) > MAX_INTERNAL:
            raise Reject("links")
        if any(segment == ".." for segment in target.split("/")):
            raise Reject("links")
    # Media must never be externalized.
    if kind == "media" and external:
        raise Reject("links")
    return target


def parse_deck(deck):
    """Run the presentation, slides and links stages and return a parsed copy."""
    # ---- Stage 1: presentation information ---------------------------------
    if not isinstance(deck, dict) or set(deck) != {"presentation", "slides"}:
        raise Reject("presentation")
    presentation = deck["presentation"]
    if not isinstance(presentation, dict) or set(presentation) != {
        "title",
        "size",
    }:
        raise Reject("presentation")
    title = _token(presentation["title"], "presentation")
    size = presentation["size"]
    if size not in SIZES:
        raise Reject("presentation")

    # ---- Stage 2: slide table shape and identifier ordering ----------------
    raw_slides = deck["slides"]
    if not isinstance(raw_slides, list) or not 1 <= len(raw_slides) <= MAX_SLIDES:
        raise Reject("slides")
    parsed_slides = []
    previous = None
    for raw in raw_slides:
        if not isinstance(raw, dict) or set(raw) != {"id", "hidden", "links"}:
            raise Reject("slides")
        identifier = _count(raw["id"], MIN_SLIDE_ID, MAX_SLIDE_ID, "slides")
        if previous is not None and identifier <= previous:
            raise Reject("slides")
        previous = identifier
        if not isinstance(raw["hidden"], bool):
            raise Reject("slides")
        if not isinstance(raw["links"], list) or len(raw["links"]) > MAX_LINKS:
            raise Reject("links")
        parsed_slides.append(
            {"id": identifier, "hidden": raw["hidden"], "links": []}
        )

    # ---- Stage 3: link rows -------------------------------------------------
    for raw, parsed in zip(raw_slides, parsed_slides):
        seen = set()
        for item in raw["links"]:
            if not isinstance(item, dict) or set(item) != {
                "id",
                "kind",
                "target",
                "external",
            }:
                raise Reject("links")
            identifier = _link_id(item["id"], "links")
            if identifier in seen:
                raise Reject("links")
            seen.add(identifier)
            kind = item["kind"]
            if kind not in KINDS:
                raise Reject("links")
            external = item["external"]
            if not isinstance(external, bool):
                raise Reject("links")
            target = item["target"]
            if not isinstance(target, str) or not target:
                raise Reject("links")
            _check_target(kind, target, external)
            parsed["links"].append(
                {
                    "id": identifier,
                    "kind": kind,
                    "target": target,
                    "external": external,
                }
            )

    return {
        "title": title,
        "size": size,
        "slides": parsed_slides,
        "index": {item["id"]: item for item in parsed_slides},
    }


def slide_ids(deck):
    """Slide identifiers in document order; they must rise and never repeat."""
    state = parse_deck(deck)
    return [item["id"] for item in state["slides"]]


def links_of(deck, index):
    """Links attached to the slide at one position."""
    state = parse_deck(deck)
    if not isinstance(index, int) or isinstance(index, bool):
        raise Reject("slides")
    if not 0 <= index < len(state["slides"]):
        raise Reject("slides")
    return [dict(item) for item in state["slides"][index]["links"]]


def _action_slide(link, ids):
    """Action stage: internal /slide/<existing slide id> only."""
    if link["external"]:
        raise Reject("action")
    target = link["target"]
    if not target.startswith(ACTION_PREFIX):
        raise Reject("action")
    tail = target[len(ACTION_PREFIX):]
    if not tail.isdigit():
        raise Reject("action")
    identifier = int(tail)
    if identifier not in ids:
        raise Reject("action")
    return identifier


def audit_links(deck):
    """Counts per kind and mode after target validation and action resolution."""
    state = parse_deck(deck)
    ids = {item["id"] for item in state["slides"]}
    counts = {kind: {"internal": 0, "external": 0} for kind in KINDS}
    for slide in state["slides"]:
        for link in slide["links"]:
            if link["kind"] == "action":
                _action_slide(link, ids)
            mode = "external" if link["external"] else "internal"
            counts[link["kind"]][mode] += 1
    return counts


def _reject(stage, reason, policy):
    """Failure report: counters cleared, only the traversed stages listed."""
    return {
        "state": "rejected",
        "stage": stage,
        "reason": reason,
        "stages": list(STAGES[: STAGES.index(stage) + 1]),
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
        "policy": "external_ole",
    }
    try:
        state = parse_deck(deck)
        ids = slide_ids(deck)
        counts = audit_links(deck)
    except Reject as exc:
        return _reject(exc.stage, reasons[exc.stage], policy)

    total_links = sum(
        counts[kind]["internal"] + counts[kind]["external"] for kind in KINDS
    )
    external = sum(counts[kind]["external"] for kind in KINDS)
    ole_external = counts["ole"]["external"]

    # Stage 5: external OLE objects. Strict rejects the whole deck; relaxed
    # accepts it, flags the deck and counts the flagged entries.
    if ole_external and policy == "strict":
        return _reject("policy", reasons["policy"], policy)
    flags = ole_external if policy == "relaxed" else 0

    return {
        "state": "flagged" if flags else "clean",
        "stage": "policy",
        "reason": "",
        "stages": list(STAGES),
        "policy": policy,
        "slides": len(state["slides"]),
        "links": total_links,
        "external": external,
        "flags": flags,
        "ids": ids,
    }
