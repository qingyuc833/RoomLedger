"""Public API invariants. All people, rooms and text here are synthetic."""

import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from itertools import permutations, product
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from threading import Barrier

from roomledger import Claim, Ledger, Message, MessageConflict


def event(mid, speaker, at, city, *, room="group", subject="bob"):
    text = f"{subject} lives in {city}."
    return Message(mid, room, speaker, text, at), [Claim(subject, "city", city, text)]


def state(db, room="group", subject="bob", at=None):
    result = db.recall(room, subject, "city", as_of=at)
    return result.status, result.value


def oracle(receipts, room, subject, at):
    """Resolve the maximal elements of the partial order over surviving reports."""
    rows = [
        (msg.speaker, msg.at, claims[0].value)
        for msg, claims in receipts.values()
        if msg.room == room and claims[0].subject == subject and (at is None or msg.at <= at)
    ]
    # Direct statements dominate second-hand accounts. Time only breaks
    # ties between statements by the same speaker.
    values = {
        value
        for speaker, time, value in rows
        if not any(
            (other == subject and speaker != subject) or (other == speaker and later > time)
            for other, later, _ in rows
        )
    }
    if not values:
        return "unknown", None
    if len(values) > 1:
        return "conflict", None
    direct = any(speaker == subject for speaker, _, _ in rows)
    return ("confirmed" if direct else "reported"), values.pop()


class LedgerInvariants(unittest.TestCase):
    def test_permutations_ties_and_historical_cutoffs(self):
        rows = [
            event("m1", "alice", 1, "Paris"),
            event("m2", "bob", 2, "Tokyo"),
            event("m3", "bob", 2, "London"),
            event("m4", "cara", 3, "Kyoto"),
        ]
        for order in permutations(rows):
            ids = [msg.id for msg, _ in order]
            with self.subTest(order=ids), closing(Ledger()) as db:
                for msg, claims in order:
                    self.assertTrue(db.record(msg, claims))
                    self.assertFalse(db.record(msg, claims))
                self.assertEqual(state(db, at=1), ("reported", "Paris"))
                self.assertEqual(state(db, at=2), ("conflict", None))
                self.assertEqual(state(db), ("conflict", None))
                db.forget_message("group", "m3")
                self.assertEqual(state(db), ("confirmed", "Tokyo"))
                db.forget_message("group", "m2")
                self.assertEqual(state(db), ("conflict", None))
                self.assertEqual(state(db, at=2), ("reported", "Paris"))

    def test_seeded_mixed_writes_deletes_retries_and_time_travel(self):
        rooms = ("group", "group:private", "lounge")
        people = ("alice", "bob", "cara")
        for seed in (17, 2026, 9001):
            rng = Random(seed)
            # ID reuse across rooms is intentional. Timestamps have low
            # cardinality so agreement, contradiction and late writes recur.
            events = [
                event(
                    str(mid),
                    rng.choice(people),
                    rng.randint(1, 5),
                    rng.choice(("Seattle", "Tokyo", "Paris")),
                    room=room,
                    subject=rng.choice(people),
                )
                for room, mid in product(rooms, range(18))
            ]
            live, erased = {}, set()
            with closing(Ledger()) as db:
                for step in range(150):
                    msg, claims = rng.choice(events)
                    identity = (msg.room, msg.id)
                    with self.subTest(seed=seed, step=step, identity=identity):
                        if rng.randrange(4) == 0:
                            db.forget_message(*identity)
                            erased.add(identity)
                            live.pop(identity, None)
                        else:
                            fresh = identity not in live and identity not in erased
                            self.assertIs(db.record(msg, claims), fresh)
                            if fresh:
                                live[identity] = (msg, claims)
                        for room, subject in product(rooms, people):
                            at = rng.choice((None, 0, 1, 2, 3, 4, 5))
                            self.assertEqual(
                                state(db, room, subject, at),
                                oracle(live, room, subject, at),
                                (room, subject, at),
                            )

    def test_forgetting_matches_never_received_in_every_room_and_time_slice(self):
        erased = event("same", "bob", 2, "Osaka")
        rest = [
            event("a", "alice", 1, "Tokyo"),
            event("b", "bob", 3, "London"),
            event("same", "bob", 2, "Paris", room="private"),
        ]
        with closing(Ledger()) as actual, closing(Ledger()) as control:
            actual.record(*erased)
            for row in rest:
                actual.record(*row)
                control.record(*row)
            self.assertEqual(state(actual, at=2), ("confirmed", "Osaka"))
            actual.forget_message("group", "same")
            self.assertFalse(actual.record(*erased))
            for room, at in product(("group", "private"), (1, 2, 3, None)):
                self.assertEqual(
                    actual.recall(room, "bob", "city", as_of=at),
                    control.recall(room, "bob", "city", as_of=at),
                )

    def test_multi_parent_erasure_matches_rebuilding_from_survivors(self):
        # An independent sibling shares a parent with the doomed branch.
        # The diamond at "join" must count each erased source exactly once.
        dag = {
            "root": (),
            "other": (),
            "left": ("root",),
            "right": ("root", "other"),
            "join": ("left", "right"),
            "leaf": ("join",),
            "sibling": ("other",),
        }
        cases = {
            "root": {"other", "sibling"},
            "other": {"root", "left"},
            "left": {"root", "other", "right", "sibling"},
        }
        for erased, survivors in cases.items():
            with self.subTest(erased=erased), Ledger() as db, Ledger() as control:
                rows = []
                for room in ("group", "private"):
                    for at, (mid, parents) in enumerate(dag.items(), 1):
                        speaker = "alice" if mid == "root" else "bob"
                        row = event(mid, speaker, at, f"city-{mid}", room=room)
                        self.assertTrue(db.record(*row, derived_from=parents))
                        rows.append((row, parents))
                        if room == "private" or mid in survivors:
                            self.assertTrue(control.record(*row, derived_from=parents))
                if erased == "root":
                    count = db.forget_person("group", "alice")
                else:
                    count = db.forget_message("group", erased)
                self.assertEqual(count, len(dag) - len(survivors))
                for row, parents in rows:
                    self.assertFalse(db.record(*row, derived_from=parents))
                for room, at in product(("group", "private"), (2, 5, None)):
                    self.assertEqual(
                        db.profile(room, "bob", as_of=at),
                        control.profile(room, "bob", as_of=at),
                    )
                    self.assertEqual(
                        db.history(room, "bob", "city", as_of=at),
                        control.history(room, "bob", "city", as_of=at),
                    )

    def test_forgetting_questioner_preserves_independent_correction_in_reply(self):
        with Ledger() as db:
            db.record(*event("old", "bob", 1, "Paris"))
            db.record(Message("q", "group", "alice", "Where do you live?", 2))
            reply = Message("a", "group", "bob", "I now live in Osaka.", 3, reply_to="q")
            db.record(reply, [Claim("bob", "city", "Osaka", reply.text)])
            self.assertEqual(db.forget_person("group", "alice"), 1)
            self.assertEqual(state(db), ("confirmed", "Osaka"))
            self.assertEqual(state(db, at=1), ("confirmed", "Paris"))

    def test_bad_second_quote_leaves_no_partial_facts_or_reserved_id(self):
        msg, claims = event("m", "bob", 4, "Paris")
        with closing(Ledger()) as db:
            with self.assertRaises(ValueError):
                db.record(msg, [*claims, Claim("bob", "job", "chef", "I am a chef.")])
            self.assertEqual(state(db), ("unknown", None))
            self.assertTrue(db.record(msg, claims))
            with self.assertRaises(MessageConflict):
                db.record(*event("m", "bob", 5, "Tokyo"))
            self.assertEqual(state(db), ("confirmed", "Paris"))

    def test_two_different_payloads_cannot_win_the_same_identity(self):
        gate = Barrier(2, timeout=10)
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "claims.db")

            def submit(city):
                with closing(Ledger(path)) as db:
                    row = event("same", "bob", 1, city)
                    gate.wait()
                    try:
                        return db.record(*row)
                    except MessageConflict:
                        return "rejected"

            with (
                closing(Ledger(path)) as observer,
                ThreadPoolExecutor(max_workers=2) as pool,
            ):
                cities = ["Paris", "Tokyo"]
                results = list(pool.map(submit, cities, timeout=30))
                self.assertCountEqual(results, [True, "rejected"])
                winner = cities[results.index(True)]
                self.assertEqual(state(observer), ("confirmed", winner))

    def test_forget_wins_against_inflight_writes_across_connections(self):
        rows = [event(str(i), "bob", i + 1, "Kyoto") for i in range(12)]
        gate = Barrier(2, timeout=10)
        with TemporaryDirectory() as tmp:
            path = str(Path(tmp) / "ledger.db")

            def worker(erase):
                # Create each connection on the thread that will use it.
                with closing(Ledger(path)) as db:
                    for msg, claims in rows:
                        gate.wait()
                        if erase:
                            db.forget_message(msg.room, msg.id)
                        else:
                            db.record(msg, claims)
                        gate.wait()

            with closing(Ledger(path)) as observer:
                observer.record(*event("keep", "alice", 1, "Oslo"))
                self.assertEqual(state(observer), ("reported", "Oslo"))
                observer.forget_message("group", "not_seen")
                with ThreadPoolExecutor(max_workers=2) as pool:
                    futures = [pool.submit(worker, erase) for erase in (False, True)]
                    for future in futures:
                        future.result(timeout=30)
                self.assertEqual(state(observer), ("reported", "Oslo"))

            with closing(Ledger(path)) as reopened:
                self.assertFalse(reopened.record(*event("not_seen", "bob", 20, "Kyoto")))
                for msg, claims in rows:
                    self.assertFalse(reopened.record(msg, claims))
                    self.assertEqual(state(reopened, at=msg.at), ("reported", "Oslo"))
                self.assertTrue(reopened.record(*event("0", "bob", 1, "Rome", room="private")))
                self.assertEqual(state(reopened, "private"), ("confirmed", "Rome"))
