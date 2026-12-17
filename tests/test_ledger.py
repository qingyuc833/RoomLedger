"""Integration and storage checks for source tracking and snapshot publication."""

import json
import sqlite3
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from roomledger import Claim, Ledger, Message, MessageConflict


def write(db, mid, value, at=1, *, person="u", speaker="u", room="r", field="city", **kw):
    text = f"{person} -> {value}"
    return db.record(
        Message(mid, room, speaker, text, at), [Claim(person, field, value, text)], **kw
    )


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.db = Ledger()
        self.addCleanup(self.db.close)

    def test_invalid_request(self):
        m = Message("a", "r", "u", "Beijing", 1)
        for field, v in (
            ("id", " x "),
            ("room", ""),
            ("speaker", None),
            ("text", chr(0)),
            ("at", True),
            ("at", -1),
            ("at", 2**63),
            ("reply_to", "a"),
        ):
            with self.subTest(field=field, v=v), self.assertRaises(ValueError):
                self.db.record(replace(m, **{field: v}))
        for room in ("", None, " ", " r"):
            with self.assertRaises(ValueError):
                self.db.recall(room, "u", "city")
        with self.assertRaises(TypeError):
            self.db.record(m, mentions="name")
        with self.assertRaises(ValueError):
            self.db.record(m, [Claim("u", "city", "x", "")])
        self.assertTrue(self.db.record(m, []))

    def test_annotation_replays_and_ambiguity(self):
        m = Message("a", "r", "u", "London tea", 1)
        a = Claim("u", "city", "London", "London")
        b = Claim("u", "drink", "tea", "tea")
        with self.assertRaises(ValueError):
            self.db.record(m, [a, replace(a, value="elsewhere")])
        self.assertTrue(self.db.record(m, [a, b, b]))
        self.assertFalse(self.db.record(m, [b, a]))
        with self.assertRaises(MessageConflict):
            self.db.record(m, [a])
        with self.assertRaises(MessageConflict):
            self.db.record(m, [a, b], mentions=["v"])
        self.assertEqual(list(self.db.profile("r", "u")), ["city", "drink"])

    def test_denial_is_different_from_erasure(self):
        write(self.db, "a", "Paris", 1)
        write(self.db, "b", None, 2)
        write(self.db, "c", "Rome", 3, speaker="other")
        finding = self.db.recall("r", "u", "city")
        self.assertEqual((finding.status, finding.value), ("withdrawn", None))
        self.assertEqual(finding.evidence[0].message_id, "b")
        self.assertEqual(self.db.recall("r", "u", "city", as_of=1).value, "Paris")
        self.db.forget_message("r", "b")
        self.assertEqual(self.db.recall("r", "u", "city").value, "Paris")

    def test_reporter_withdraws_only_own_report(self):
        write(self.db, "a", "Rome", 1, speaker="a")
        write(self.db, "b", "Paris", 2, speaker="b")
        write(self.db, "c", None, 3, speaker="b")
        finding = self.db.recall("r", "u", "city")
        self.assertEqual((finding.status, finding.value), ("reported", "Rome"))
        self.assertEqual([e.speaker for e in finding.evidence], ["a"])
        write(self.db, "d", None, 4, speaker="a")
        self.assertEqual(self.db.recall("r", "u", "city").status, "unknown")

    def test_block_includes_subject_speaker_and_explicit_mentions(self):
        write(self.db, "a", "Paris", mentions=["v"])
        write(self.db, "b", "Paris", speaker="v")
        write(self.db, "c", "Paris", person="v")
        write(self.db, "d", "Oslo", room="dm", person="v")
        self.assertEqual(self.db.forget_person("r", "v"), 3)
        self.assertEqual(self.db.profile("r", "u"), {})
        self.assertEqual(self.db.forget_person("r", "v"), 0)
        self.assertFalse(write(self.db, "e", "Tokyo", speaker="v"))
        self.assertFalse(write(self.db, "f", "Tokyo", person="v"))
        self.assertFalse(write(self.db, "g", "Tokyo", mentions=["v"]))
        self.assertEqual(self.db.recall("dm", "v", "city").value, "Oslo")

    def test_parent_order_scope_and_late_descendants(self):
        write(self.db, "a", "x", 2, room="private")
        with self.assertRaises(ValueError):
            write(self.db, "b", "x", 3, derived_from=["a"])
        write(self.db, "a", "x", 2)
        with self.assertRaises(ValueError):
            write(self.db, "b", "x", 1, derived_from=["a"])
        self.assertTrue(write(self.db, "b", "x", 3, derived_from=["a"]))
        self.assertEqual(self.db.forget_message("r", "a"), 2)
        self.assertFalse(write(self.db, "late", "y", 4, derived_from=["b"]))
        self.assertFalse(write(self.db, "copy", "z", 5, derived_from=["late"]))
        self.assertEqual(self.db.history("r", "u", "city"), ())

    def test_bulk_import_conflict_rolls_back_every_source_and_cached_eviction(self):
        write(self.db, "a", "Paris")
        self.db.publish(self.db.snapshot("r", [("u", "city")]), "x", "Paris")
        entries = [
            (Message(mid, "r", "u", value, 2), [Claim("u", "city", value, value)])
            for mid, value in (("b", "Lima"), ("a", "Tokyo"))
        ]
        with self.assertRaises(MessageConflict):
            self.db.record_many(entries)
        self.assertEqual(self.db.cached("r", "x"), "Paris")
        self.assertEqual(self.db.recall("r", "u", "city").value, "Paris")
        self.assertEqual(self.db.record_many([entries[0], entries[0]]), 1)
        self.assertIsNone(self.db.cached("r", "x"))

    def test_indexed_recall_matches_full_history_resolution(self):
        import random

        rng = random.Random(844)
        for i in range(160):
            kind = rng.choice(["state", "deny", "pending", "state"])
            speaker = "u" if kind == "deny" else rng.choice(["u", "a", "b"])
            value = None if kind == "pending" else rng.choice(["A", "B"])
            stamp = rng.randrange(20)
            self.db.record(
                Message(str(i), "r", speaker, "test", stamp),
                [Claim("u", "city", value, "test", kind)],
            )
            for cutoff in (stamp, None, rng.randrange(20)):
                full = self.db.profile("r", "u", as_of=cutoff)
                got = self.db.recall("r", "u", "city", as_of=cutoff)
                if "city" in full:
                    self.assertEqual(got, full["city"])
                else:
                    self.assertEqual(got.status, "unknown")

    def test_foreign_database_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            filename = Path(tmp) / "other.db"
            conn = sqlite3.connect(filename)
            conn.execute("CREATE TABLE untouched(name TEXT)")
            conn.close()
            with self.assertRaises(ValueError):
                Ledger(filename)


class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / "chat.sqlite"
        self.a = Ledger(path)
        self.b = Ledger(path)
        self.addCleanup(self.a.close)
        self.addCleanup(self.b.close)

    def snap(self):
        return self.a.snapshot("r", [("u", "city"), ("u", "job")])

    def test_compare_on_publish_and_unknown_field_invalidation(self):
        write(self.a, "m", "Rome")
        snapshot = self.snap()
        self.assertTrue(self.b.publish(snapshot, "bio", "Summary A"))
        write(self.a, "m2", "tea", field="drink")
        self.assertEqual(self.b.cached("r", "bio"), "Summary A")
        self.assertIsNone(self.b.cached("dm", "bio"))
        write(self.b, "m3", "writer", field="job")
        self.assertIsNone(self.a.cached("r", "bio"))
        self.assertFalse(self.a.publish(snapshot, "bio", "late"))
        self.assertTrue(self.a.publish(self.snap(), "bio", "Summary B"))
        write(self.b, "m4", "Tokyo", 2)
        self.assertIsNone(self.a.cached("r", "bio"))

    def test_erase_invalidates_by_evidence_even_if_value_stays_the_same(self):
        for msg in ("a", "b"):
            write(self.a, msg, "Rome")
        before = self.snap()
        self.assertTrue(self.a.publish(before, "bio", "From A and B"))
        self.b.forget_message("r", "a")
        self.assertEqual(self.snap().findings[0].value, "Rome")
        self.assertIsNone(self.a.cached("r", "bio"))
        self.assertFalse(self.a.publish(before, "bio", "From A and B"))
        self.assertTrue(self.a.publish(self.snap(), "bio", "From B"))

    def test_empty_subject_erasure(self):
        before = self.snap()
        self.assertTrue(self.a.publish(before, "bio", "Nothing known yet"))
        self.b.forget_person("r", "u")
        self.assertIsNone(self.a.cached("r", "bio"))
        self.assertFalse(self.a.publish(before, "bio", "late"))

    def test_cache_replacement_watches_only_declared_slots(self):
        self.a.publish(self.snap(), "bio", "A")
        self.a.publish(self.a.snapshot("r", [("v", "city")]), "bio", "B")
        write(self.b, "m", "Hong Kong")
        self.assertEqual(self.b.cached("r", "bio"), "B")
        write(self.b, "v1", "Shanghai", person="v")
        self.assertIsNone(self.a.cached("r", "bio"))

    def test_render_budget_and_hidden_reports(self):
        write(self.b, "m", "New York", speaker="a")
        write(self.b, "j", "designer", field="job")
        snap = self.snap()
        self.assertNotIn("New York", snap.to_json())
        self.assertEqual(json.loads(snap.to_json(include_reports=True))[0]["value"], "New York")
        self.assertNotIn("quote", snap.to_json())
        for budget in range(2, 180):
            rendered = snap.to_json(max_chars=budget)
            self.assertLessEqual(len(rendered), budget)
            self.assertIsInstance(json.loads(rendered), list)
        with self.assertRaises(ValueError):
            snap.to_json(max_chars=1)
        for bad in ([], ["ab"], [("x", "")], [(str(i), "k") for i in range(129)]):
            with self.assertRaises(ValueError):
                self.a.snapshot("r", bad)


if __name__ == "__main__":
    unittest.main()
