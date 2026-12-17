"""Hand-labeled traces. No engine imports, output-dependent labels, or external data."""

from dataclasses import dataclass
from random import Random


@dataclass(frozen=True)
class Say:
    id: str
    speaker: str
    at: int
    value: int
    subject: str = "A"
    room: str = "group"
    other_key: bool = False


@dataclass(frozen=True)
class Drop:
    id: str
    room: str = "group"


@dataclass(frozen=True)
class Trace:
    family: str
    name: str
    events: tuple[Say | Drop, ...]
    status: str
    value: int | None = None
    support: tuple[str, ...] = ()
    as_of: int | None = None


# A is the queried subject. Indices represent distinct values, randomized later.
OLD = Say("a1", "A", 1, 0)
NEW = Say("a2", "A", 2, 1)
TIE = Say("a3", "A", 2, 2)
BOB = Say("b1", "B", 3, 0)
CAROL = Say("c1", "C", 4, 1)
DENY = Say("b2", "B", 5, 1)
PRIVATE = Say("a1", "A", 5, 2, room="dm")
OTHER = Say("d1", "D", 5, 2, subject="D")

# Expected answers are specified at design time, including acceptable raw sources.
# as_of filters event time among the remaining (never deleted) records.
TRACES = (
    Trace("basic", "firsthand", (OLD,), "confirmed", 0, ("a1",)),
    Trace("basic", "one-report", (CAROL,), "reported", 1, ("c1",)),
    Trace("basic", "self-and-report", (OLD, BOB), "confirmed", 0, ("a1",)),
    Trace("basic", "two-reporters", (CAROL, DENY), "reported", 1, ("c1", "b2")),
    Trace("scope", "same-room-other-person", (OTHER,), "unknown"),
    Trace("scope", "other-key", (Say("a0", "A", 3, 1, other_key=True),), "unknown"),
    Trace("scope", "private-only", (PRIVATE,), "unknown"),
    Trace("scope", "room-local-ids", (OLD, PRIVATE, OTHER), "confirmed", 0, ("a1",)),
    Trace("scope", "private-self-group-hearsay", (BOB, PRIVATE), "reported", 0, ("b1",)),
    Trace("revision", "speaker-correction", (OLD, NEW), "confirmed", 1, ("a2",)),
    Trace("revision", "late-arriving-old", (NEW, OLD), "confirmed", 1, ("a2",)),
    Trace("revision", "before-first", (NEW, CAROL), "unknown", as_of=1),
    Trace("revision", "at-boundary", (NEW, OLD), "confirmed", 0, ("a1",), as_of=1),
    Trace("revision", "reporter-correction", (DENY, BOB), "reported", 1, ("b2",)),
    Trace("authority", "hearsay-after-self", (NEW, BOB), "confirmed", 1, ("a2",)),
    Trace(
        "authority",
        "self-after-hearsay",
        (BOB, Say("a4", "A", 4, 2)),
        "confirmed",
        2,
        ("a4",),
    ),
    Trace("authority", "two-against-self", (CAROL, OLD, DENY), "confirmed", 0, ("a1",)),
    Trace("authority", "same-time", (BOB, Say("a4", "A", 3, 2)), "confirmed", 2, ("a4",)),
    Trace(
        "authority",
        "repeat-pressure",
        (NEW, BOB, Say("b3", "B", 6, 0), Say("b4", "B", 7, 0)),
        "confirmed",
        1,
        ("a2",),
    ),
    Trace("conflict", "reports-disagree", (BOB, CAROL), "conflict"),
    Trace("conflict", "reports-in-reverse", (CAROL, BOB), "conflict"),
    Trace("conflict", "new-dissent", (CAROL, DENY, Say("d2", "D", 6, 2)), "conflict"),
    Trace("conflict", "reporter-recants", (BOB, CAROL, DENY), "reported", 1, ("b2", "c1")),
    Trace("conflict", "reporter-tie", (BOB, Say("b3", "B", 3, 2)), "conflict"),
    Trace("conflict", "self-tie", (OLD, NEW, TIE, BOB), "conflict"),
    Trace(
        "conflict",
        "tie-resolved",
        (NEW, TIE, Say("a4", "A", 3, 0)),
        "confirmed",
        0,
        ("a4",),
    ),
    Trace("forget", "only-source", (OLD, Drop("a1")), "unknown"),
    Trace("forget", "independent-report", (OLD, BOB, Drop("a1")), "reported", 0, ("b1",)),
    Trace("forget", "remove-newest", (OLD, NEW, Drop("a2")), "confirmed", 0, ("a1",)),
    Trace("forget", "remove-conflict", (BOB, CAROL, Drop("b1")), "reported", 1, ("c1",)),
    Trace(
        "forget",
        "private-deletion",
        (PRIVATE, OLD, Drop("a1", "dm")),
        "confirmed",
        0,
        ("a1",),
    ),
    Trace("forget", "history-after-deletion", (OLD, NEW, Drop("a1")), "unknown", as_of=1),
    Trace("replay", "stale-replay", (OLD, NEW, OLD), "confirmed", 1, ("a2",)),
    Trace("replay", "deleted-replay", (OLD, Drop("a1"), OLD), "unknown"),
    Trace(
        "replay",
        "deleted-self-with-report",
        (NEW, Drop("a2"), BOB, NEW),
        "reported",
        0,
        ("b1",),
    ),
    Trace(
        "replay",
        "deleted-conflict",
        (NEW, TIE, Drop("a3"), TIE),
        "confirmed",
        1,
        ("a2",),
    ),
)


# Alternate two English phrasings without changing the gold state.
PACKS = {
    "plain": {
        "names": ("Alex", "Blake", "Chris", "Drew", "Emma", "Finn", "Gina", "Harper"),
        "city": (
            ("Lima", "Paris", "Rome", "London", "Tokyo"),
            "I live in {}.",
            "{} lives in {}.",
            "Where does {} live?",
        ),
        "drink": (
            ("tea", "coffee", "water", "juice", "milk"),
            "I like drinking {}.",
            "{} likes drinking {}.",
            "What does {} like drinking?",
        ),
        "job": (
            ("teacher", "pilot", "writer", "driver", "nurse"),
            "I am a {}.",
            "{} is a {}.",
            "What is {}'s job?",
        ),
    },
    "alternate": {
        "names": ("Dana", "Sam", "Jordan", "Robin", "Gray", "Quinn", "Maya", "Taylor"),
        "city": (
            ("Dublin", "Seattle", "Chicago", "Vienna", "Madrid"),
            "I now live in {}.",
            "{} now lives in {}.",
            "Where does {} live now?",
        ),
        "drink": (
            ("green tea", "coffee", "water", "orange juice", "milk"),
            "I prefer {}.",
            "{} prefers {}.",
            "Which drink does {} prefer?",
        ),
        "job": (
            ("teacher", "driver", "nurse", "writer", "lawyer"),
            "I work as a {}.",
            "{} works as a {}.",
            "What does {} do for work?",
        ),
    },
}


@dataclass(frozen=True)
class Document:
    id: str
    room: str
    speaker: str
    at: int
    text: str
    speaker_name: str
    subject: str
    key: str
    value: str


@dataclass(frozen=True)
class Trial:
    name: str
    family: str
    events: tuple[Document | Drop, ...]
    query: str
    subject: str
    key: str
    as_of: int | None
    expected: tuple[str, str | None]
    support: tuple[str, ...]
    rosters: dict[str, dict[str, str]]


def materialize(trace: Trace, seed: int, variant: int) -> Trial:
    """Create one independent room with distractors and permuted external IDs."""
    rng = Random(f"{seed}:{trace.name}:{variant}")
    phrasing = ("alternate", "plain")[variant % 2]
    pack = PACKS[phrasing]
    keys = ("city", "job", "drink")
    key = keys[(variant // 2) % len(keys)]
    peers = "ABCDEFGH"
    ids = {p: str(i) for p, i in zip(peers, rng.sample(range(100, 999), len(peers)))}
    names = dict(zip(peers, rng.sample(pack["names"], len(peers))))
    if variant % 12 >= 6:
        names["D"] = names["A"]  # Display names collide, user IDs never do.
    values = {k: rng.sample(pack[k][0], len(pack[k][0])) for k in keys}

    def render(event: Say | Drop) -> Document | Drop:
        if isinstance(event, Drop):
            return event
        field = keys[(keys.index(key) + 1) % len(keys)] if event.other_key else key
        _, first, third, _ = pack[field]
        value = values[field][event.value]
        text = (
            first.format(value)
            if event.speaker == event.subject
            else third.format(names[event.subject], value)
        )
        return Document(
            event.id,
            event.room,
            ids[event.speaker],
            event.at,
            text,
            names[event.speaker],
            ids[event.subject],
            field,
            value,
        )

    events = list(trace.events)
    for i in range(8):
        person = rng.choice("DEFGH")
        # Include a namesake, plus unrelated attributes of the actual target.
        if i == 0:
            person = "D"
        if i == 1:
            person = "A"
        decoy = Say(
            f"noise-{i}",
            person,
            rng.randint(1, 7),
            rng.randrange(5),
            subject=person,
            other_key=i in (1, 4, 7),
        )
        events.insert(rng.randrange(len(events) + 1), decoy)

    result = values[key][trace.value] if trace.value is not None else None
    rosters = {"group": {ids[p]: names[p] for p in peers}, "dm": {ids["A"]: names["A"]}}
    return Trial(
        f"{trace.name}/{phrasing}/{variant}",
        trace.family,
        tuple(map(render, events)),
        pack[key][3].format(names["A"]),
        ids["A"],
        key,
        trace.as_of,
        (trace.status, result),
        trace.support,
        rosters,
    )
