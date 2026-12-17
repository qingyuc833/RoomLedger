"""Revisions, denials and source erasure are separate operations."""

import unittest

from roomledger import Claim, Ledger, Message
from roomledger.updates import extract_updates


class Changes(unittest.TestCase):
    def setUp(self):
        self.db = Ledger()
        self.addCleanup(self.db.close)

    def say(self, text, at, who="alice", **kw):
        msg = Message(f"{who}-{at}", "room", who, text, at)
        claims = extract_updates(msg, {"alice": "Alice", "bob": "Bob"}, **kw)
        self.db.record(msg, claims)
        return claims

    def state(self, key="city", at=None):
        f = self.db.recall("room", "alice", key, as_of=at)
        return f.status, f.value

    def test_targeted_denial_is_order_independent(self):
        self.say("I no longer live in London.", 3)
        self.say("I live in London.", 1)
        self.say("I am a lawyer.", 2)
        self.say("Alice lives in Sydney.", 4, "bob")
        self.assertEqual(self.state(), ("withdrawn", None))
        self.assertEqual(self.state(at=2), ("confirmed", "London"))
        self.assertEqual(self.state("job"), ("confirmed", "lawyer"))
        self.say("I live in London again.", 5)  # unsupported statement
        self.say("I moved to Boston.", 6)
        self.say("I don't live in Paris.", 7)
        self.assertEqual(self.state(), ("confirmed", "Boston"))
        self.say("I live in London.", 8)
        self.assertEqual(self.state(), ("confirmed", "London"))

    def test_denial_and_erasure_of_hearsay(self):
        self.say("Alice lives in Boston.", 1, "bob")
        self.say("I do not live in Boston.", 2)
        self.assertIsNone(self.state()[1])
        self.db.forget_message("room", "alice-2")
        self.assertEqual(self.state(), ("reported", "Boston"))

    def test_pending_change_stops_old_value(self):
        self.say("I live in Boston.", 1)
        self.say("I now live in reykjavik.", 2)
        self.assertEqual(self.state(), ("pending", None))
        self.assertEqual(self.state(at=1), ("confirmed", "Boston"))
        self.say("I live in reykjavik.", 3, vocabulary={"city": ["reykjavik"]})
        self.assertEqual(self.state(), ("confirmed", "reykjavik"))

    def test_attributed_changes_and_verbatim_quotes(self):
        self.say("I am a developer.", 1)
        text = "Correction, I now work as a software engineer"
        self.assertEqual(self.say(text + ".", 2)[0].quote, text)
        self.say("I'm no longer an engineer.", 3)  # A different literal value.
        self.assertEqual(self.state("job"), ("confirmed", "software engineer"))
        self.say("I am no longer a software engineer.", 4)
        self.assertEqual(self.state("job"), ("withdrawn", None))

    def test_dont_infer_from_ambiguous_statements(self):
        for i, text in enumerate(
            (
                "I might live in Toronto.",
                "My mother lives in Denver.",
                'Bob said "I am a student."',
                "If I were a translator.",
                "I live in my car.",
                "I like swimming.",
                "I am not going to live in Osaka.",
            )
        ):
            with self.subTest(text=text):
                self.assertEqual(self.say(text, i), [])
        self.say("I live in Paris. I live in Rome.", 10)
        self.assertEqual(self.state(), ("pending", None))

    def test_reporter_tied_withdrawal_after_denial(self):
        for mid, who, value, kind in (
            ("1", "a", "Paris", "state"),
            ("2", "a", None, "state"),
            ("3", "b", "Tokyo", "state"),
            ("4", "alice", "Paris", "deny"),
        ):
            self.db.record(
                Message(mid, "room", who, "test", 1),
                [Claim("alice", "city", value, "test", kind)],
            )
        self.assertEqual(self.state(), ("reported", "Tokyo"))

    def test_conversation_subject_does_not_carry_across_speakers(self):
        self.say("I switched careers.", 1)
        self.assertEqual(self.say("Now a nurse.", 2, "bob"), [])
        self.assertEqual(self.say("If I had switched careers, I would be a writer.", 3), [])
        self.say("I changed jobs. Now a photographer.", 4)
        self.assertEqual(self.state("job"), ("confirmed", "photographer"))

    def test_explicit_role_withdrawal_keeps_unrelated_roles(self):
        self.say("I work as a writer.", 1)
        self.say("I am not a doctor anymore.", 2)
        self.assertEqual(self.state("job"), ("confirmed", "writer"))
        self.say("I'm not a writer any more.", 3)
        self.assertEqual(self.state("job"), ("withdrawn", None))

    def test_relocation_and_career_updates(self):
        self.say("I relocated last year, and now I live in Munich.", 1)
        self.say("I changed jobs. Now working as a stage manager.", 2)
        self.assertEqual(self.state(), ("confirmed", "Munich"))
        self.assertEqual(self.state("job"), ("confirmed", "stage manager"))

    def test_invalid_denials_and_conflicting_timestamps(self):
        msg = Message("a", "room", "alice", "Oslo", 1)
        for claim in [
            Claim("bob", "city", "Oslo", "Oslo", "deny"),
            Claim("alice", "city", None, "Oslo", "deny"),
            Claim("alice", "city", "Oslo", "Oslo", "pending"),
        ]:
            with self.assertRaises(ValueError):
                self.db.record(msg, [claim])
        self.db.record(msg, [Claim("alice", "city", "Oslo", "Oslo")])
        self.say("I no longer live in Oslo.", 1)
        self.assertEqual(self.state(), ("conflict", None))


if __name__ == "__main__":
    unittest.main()
