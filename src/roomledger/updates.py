"""Optional offline update parser. Keep the original closed grammar reproducible."""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping

from .extract import (
    _CITIES,
    _DRINKS,
    _JOBS,
    _NOW,
    _QUOTED,
    _SPLIT,
    _UNSAFE,
    _names,
    _subject,
)
from .models import Claim, Message

# Parse only attributed, single-clause updates. A grammar match can signal
# that an old value is stale even when we cannot identify a safe new value.
_FIELDS = {
    "city": re.compile(r"(?:lives? in |moved to |resides? in )(.+)", re.IGNORECASE),
    "job": re.compile(r"(?:am|is|works? as) (?:now |currently )?(?:an? )?(.+)", re.IGNORECASE),
    "drink": re.compile(
        r"(?:really )?(?:likes?|loves?|prefers?) (?:drinking )?(.+)", re.IGNORECASE
    ),
}
_VOCAB = {"city": _CITIES, "job": _JOBS, "drink": _DRINKS}
_CHANGE = re.compile(r"used to live in [a-z ]{2,50}, (?:but )?now I (.+)", re.IGNORECASE)
_NEGATE = re.compile(
    r"(?:I (?:no longer |do not |don['\u2019]t )(.+?)(?: anymore| any more)?"
    r"|I am (?:not |no longer )(.+?)(?: anymore| any more)?)",
    re.IGNORECASE,
)
_SIMPLE = re.compile(r"[a-zA-Z-]{2,24}(?: [a-zA-Z-]{2,24}){0,2}")
_NOT_VALUE = re.compile(
    r"\b(?:and|or|but|at|my|your|their|his|her|the|with|for|when|instead|too|today|tomorrow|"
    r"there|here|now|yet|anymore|next|used|near|sometimes|again|currently|last)\b",
    re.IGNORECASE,
)


def _classify(key: str, predicate: str, value: str, extra: Mapping[str, Collection[str]]) -> str:
    """Return state, pending (suspected new value), or skip (too little signal)."""
    word = value.casefold()
    if word in _VOCAB[key] or any(word == x.casefold() for x in extra.get(key, ())):
        return "state"
    if not _SIMPLE.fullmatch(value) or _NOT_VALUE.search(value):
        return "skip"
    if key == "city":
        if re.fullmatch(r"[A-Z][a-z]+(?: [A-Z][a-z]+){0,2}", value):
            return "state"
        return "pending"
    if key == "job":
        if re.match(r"works? as ", predicate, re.IGNORECASE) or re.fullmatch(
            r"(?:[a-z]+ )?[a-z]{3,}(?:ist|ician)", word
        ):
            return "state"
        if re.match(r"(?:am|is) (?:now |currently )?an? ", predicate, re.IGNORECASE):
            return "pending"
    if key == "drink" and (
        re.search("drinking ", predicate, re.IGNORECASE)
        or re.search(r"\b(?:tea|milk|juice|coffee|water|beer)$", word)
    ):
        return "state"
    return "skip"


_LEAD = re.compile(r"^(?:actually|correction|to clarify|in fact),\s*", re.IGNORECASE)
_CONTRACTION = re.compile(r"\b(?:I['\u2019]m|don['\u2019]t)\b", re.IGNORECASE)
_LEFT = re.compile(
    r"I (?:have )?(?:left|moved (?:out of|away from)) (.+?)(?: for good)?",
    re.IGNORECASE,
)


def _normalize(sentence: str) -> str:
    text = _LEAD.sub("", sentence)
    text = re.sub(r"^I['\u2019]m\b", "I am", text, flags=re.IGNORECASE)
    text = re.sub(
        r"^I (?:just |recently |have |have just )moved ",
        "I moved ",
        text,
        flags=re.IGNORECASE,
    )
    return re.sub(r" (?:now|currently|these days)$", "", text, flags=re.IGNORECASE)


_PREFACE = re.compile(
    r"^(?:these days|currently|now|lately|recently),?\s+(?=I\b|my\b)", re.IGNORECASE
)
_SWITCH = re.compile(r"I (?:changed|switched) (?:jobs|careers)", re.IGNORECASE)


def _conversational(text, after_switch):
    """Normalize present-tense frames while keeping the original evidence."""
    text = re.sub(
        r"^I (?:moved|relocated)(?: last (?:week|month|year)| recently)?,\s*(?:and )?(?=now I )",
        "",
        text,
        flags=re.IGNORECASE,
    )
    text = _PREFACE.sub("", text)
    if after_switch and re.match(r"^(?:now |currently )?(?:working as |an? )", text, re.IGNORECASE):
        text = re.sub(r"^(?:now |currently )?", "", text, flags=re.IGNORECASE)
        if re.match("working as ", text, re.IGNORECASE):
            text = re.sub("^working as ", "I work as ", text, flags=re.IGNORECASE)
        else:
            text = "I am " + text
    text = re.sub(
        r"^my favou?rite (?:beverage|drink) is ",
        "I like drinking ",
        text,
        flags=re.IGNORECASE,
    )
    if re.match(r"^I (?:moved|left|relocated)", text, re.IGNORECASE):
        text = re.sub(
            r" (?:last (?:week|month|year)|yesterday|recently)$",
            "",
            text,
            flags=re.IGNORECASE,
        )
    return text


def _sentence(quote, speaker, roster, extra, *, conversational, after_switch):
    text = _conversational(quote, after_switch) if conversational else quote
    normalized = _normalize(text)
    if (departed := _LEFT.fullmatch(normalized)) and not _UNSAFE.search(normalized):
        place = departed[1]
        if _classify("city", normalized, place, extra) == "state":
            return Claim(speaker, "city", place, quote, "deny")
    denial = _NEGATE.fullmatch(normalized)
    if denial:
        person = speaker
        fragment = denial[1] or "am " + denial[2]
        if _UNSAFE.search(fragment):
            return None
    else:
        owner = _subject(normalized, speaker, roster)
        if not owner:
            return None
        person, fragment = owner
        transition = _CHANGE.fullmatch(fragment)
        if transition:
            if person != speaker or not _FIELDS["city"].fullmatch(transition[1]):
                return None
            fragment = transition[1]
        fragment = _NOW.sub("", fragment)
    for key, pattern in _FIELDS.items():
        matched = pattern.fullmatch(fragment)
        if not matched:
            continue
        value = matched[1]
        action = _classify(key, fragment, value, extra)
        if action == "skip":
            return None
        if denial:
            return Claim(person, key, value, quote, "deny")
        if action == "pending":
            return Claim(person, key, None, quote, "pending")
        return Claim(person, key, value, quote)
    return None


def extract_updates(
    message: Message,
    names: Mapping[str, str] | None = None,
    *,
    conversational: bool = True,
    vocabulary: Mapping[str, Collection[str]] | None = None,
) -> list[Claim]:
    """Recognize explicit changes and targeted denials. See docs/extraction.md for limits.

    Supply per-domain vocabulary as {"city": ["..."], "job": [...], "drink": [...]}.
    Pending records suppress stale values until reviewed. Review candidates before use.
    """
    if vocabulary:
        for key, words in vocabulary.items():
            if key not in _VOCAB or isinstance(words, str):
                raise ValueError("expected city, job or drink collections of words")
    if _QUOTED.search(_CONTRACTION.sub("", message.text)):
        return []
    roster = _names(names)
    slots = {}
    switched = False
    for sentence in _SPLIT.split(message.text):
        sentence = sentence.strip()
        if not sentence:
            continue
        after_switch, switched = switched, bool(_SWITCH.fullmatch(sentence))
        if len(sentence) > 512:
            continue
        item = _sentence(
            sentence,
            message.speaker,
            roster,
            vocabulary or {},
            conversational=conversational,
            after_switch=after_switch,
        )
        if item is None:
            continue
        slot = (item.subject, item.key)
        other = slots.get(slot)
        if other is None:
            slots[slot] = item
        elif (item.kind, item.value) != (other.kind, other.value):
            # Never infer order among incompatible claims within one message.
            slots[slot] = Claim(*slot, None, sentence, "pending")
    return list(slots.values())
