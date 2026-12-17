"""Only synthetic input and local callback stubs are used here."""

import json
import unittest

from roomledger.extract import extract, extract_with_model
from roomledger.models import Claim, Message

NAMES = {"u1": "Alice", "u2": "Erin", "u3": "Bob"}


def msg(text):
    return Message("m1", "room1", "u1", text, 10)


class OfflineExtraction(unittest.TestCase):
    def test_multiple_speakers_and_subjects(self):
        text = "I live in Boston. Erin loves tea! Bob is a teacher. I like drinking milk."
        self.assertEqual(
            extract(msg(text), NAMES),
            [
                Claim("u1", "city", "Boston", "I live in Boston"),
                Claim("u2", "drink", "tea", "Erin loves tea"),
                Claim("u3", "job", "teacher", "Bob is a teacher"),
                Claim("u1", "drink", "milk", "I like drinking milk"),
            ],
        )

    def test_present_only(self):
        for text, expected in [
            ("I used to live in Boston, now I live in Seattle", "Seattle"),
            ("I used to live in Dublin, but now I moved to Madrid", "Madrid"),
            ("I now live in New York", "New York"),
            ("I used to live in Paris, but now I live in London", "London"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract(msg(text)), [Claim("u1", "city", expected, text)])

    def test_named_statements(self):
        for text, uid, key, value in [
            ("Erin now lives in Toronto", "u2", "city", "Toronto"),
            ("Bob lives in Seattle", "u3", "city", "Seattle"),
            ("Erin is an engineer", "u2", "job", "engineer"),
            ("bob now lives in Paris", "u3", "city", "Paris"),
            ("BOB likes drinking coffee", "u3", "drink", "coffee"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(extract(msg(text), NAMES), [Claim(uid, key, value, text)])

    def test_ambiguous_names_and_pronouns(self):
        names = {
            "u2": "Bob",
            "u3": "bob",
            "u4": "Sam",
            "u5": "Sam West",
            "u6": "Sam West",
            "u7": "I",
        }
        self.assertEqual(extract(msg("Bob lives in London. Sam West lives in Seattle"), names), [])
        self.assertEqual(
            extract(msg("I like drinking tea"), names),
            [Claim("u1", "drink", "tea", "I like drinking tea")],
        )
        self.assertEqual(extract(msg("Erin is a teacher")), [])

    def test_conflicts_abstain_per_slot(self):
        text = "I am a teacher. I live in Boston. I live in Seattle. I live in Seattle. I am a teacher."
        self.assertEqual(extract(msg(text)), [Claim("u1", "job", "teacher", "I am a teacher")])

    def test_outside_grammar(self):
        for text in (
            "My mother lives in Seattle",
            "I never liked tea",
            "Am I a teacher?",
            "If I lived in Seattle",
            "You said I live in Boston",
            "Erin said: Hi. I live in Boston.",
            "I formerly lived in Madrid.",
            "I live at home",
            "I am a friend of the boss",
            "Erin used to live in Boston, now I live in Seattle.",
            "I might be a teacher now",
            "I live near Seattle",
            "I do not like tea.",
            "Bob doesn't like coffee.",
            "I live in London?",
            "Could I live in Paris?",
            "I live in a hotel.",
            "I live in London if I get the job.",
            "Bob used to live in Paris, but now I live in London.",
            "Bobbie lives in London.",
            "She said: I live in Paris.",
            "I used to live in London.",
            "I am a teacher allegedly.",
        ):
            with self.subTest(text=text):
                self.assertEqual(extract(msg(text), NAMES), [])


class CallbackExtraction(unittest.TestCase):
    def test_callback_sees_only_the_needed_fields(self):
        def complete(system, user):
            self.assertIn("claims", system)
            self.assertEqual(
                json.loads(user),
                {
                    "speaker": "u1",
                    "members": {"u2": "Erin"},
                    "text": "Erin settled in Prague.",
                },
            )
            return json.dumps(
                {
                    "claims": [
                        {
                            "subject": "u2",
                            "key": "city",
                            "value": "Prague",
                            "quote": "Erin settled in Prague",
                        }
                    ]
                }
            )

        result = extract_with_model(msg("Erin settled in Prague."), complete, NAMES)
        self.assertEqual(result, [Claim("u2", "city", "Prague", "Erin settled in Prague")])

    def test_malformed_response(self):
        for output in (
            "not json",
            None,
            "x" * 65537,
            "[]",
            "null",
            "{}",
            '{"claims":{}}',
            '{"claims":[null]}',
            '{"claims":[],"claims":[]}',
            '{"claims":[],"room":"room2"}',
            '{"claims":[{"key":1}]}',
        ):
            with self.subTest(output=str(output)[:50]), self.assertRaises(ValueError):
                extract_with_model(msg("I am a teacher"), lambda *_, output=output: output)

    def test_reject_bad_claims_as_a_batch(self):
        row = {
            "subject": "u1",
            "key": "job",
            "value": "teacher",
            "quote": "I am a teacher",
        }
        text = "I am a teacher. Bob lives in London."
        for invalid in (
            [row, row],
            [dict(row, subject="u3")],
            [dict(row, subject="unlisted")],
            [dict(row, quote="I am a tea")],
            [dict(row, quote="I am a professor")],
            [dict(row, key="city")],
            [dict(row, key="salary")],
            [dict(row, value="tea")],
            [dict(row, value=None)],
            [dict(row, value="teacher ")],
            [dict(row, value="doctor")],
            [dict(row, room="room2")],
            [
                row,
                {
                    "subject": "u1",
                    "key": "city",
                    "value": "London",
                    "quote": "Bob lives in London",
                },
            ],
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                extract_with_model(
                    msg(text),
                    lambda *_, invalid=invalid: json.dumps({"claims": invalid}),
                    NAMES,
                )

    def test_reject_wrong_grounding(self):
        for text, quote, value in (
            ("My mother lives in Miami", "My mother lives in Miami", "Miami"),
            ("If I live in Seattle", "I live in Seattle", "Seattle"),
            (
                "I used to live in Seattle, but now I live in Boston",
                "I used to live in Seattle, but now I live in Boston",
                "Seattle",
            ),
            (
                "I previously lived in Seattle",
                "I previously lived in Seattle",
                "Seattle",
            ),
            ("I live in Dublin. I live in Seattle.", "I live in Seattle", "Seattle"),
            ("I know Erin lives in Oslo", "I know Erin lives in Oslo", "Oslo"),
            ("I used to live in London", "I used to live in London", "London"),
            ("I do not live in Seattle", "I do not live in Seattle", "Seattle"),
            ("I live in London?", "I live in London", "London"),
            ("I do not live in London", "I do not live in London", "London"),
        ):
            obj = {"claims": [{"subject": "u1", "key": "city", "value": value, "quote": quote}]}
            with self.subTest(text=text), self.assertRaises(ValueError):
                extract_with_model(msg(text), lambda *_, obj=obj: json.dumps(obj))

    def test_skip_quoted_and_blank_messages(self):
        for text in ("", " ", 'Bob said "I live in Paris."'):
            self.assertEqual(extract_with_model(msg(text), lambda *_: self.fail("callback")), [])


if __name__ == "__main__":
    unittest.main()
