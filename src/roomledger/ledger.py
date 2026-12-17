"""SQLite event store. Facts, replay barriers and summary invalidation share a transaction."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from os import PathLike
from typing import Self

from .models import (
    Claim,
    Evidence,
    Finding,
    Message,
    MessageConflict,
    Snapshot,
    _text,
    _time,
)

_APP_ID = 0x524C4447  # RLDG
_SCHEMA = (
    """CREATE TABLE sources (
        room TEXT, mid TEXT, speaker TEXT NOT NULL, at INTEGER NOT NULL,
        fingerprint BLOB NOT NULL, PRIMARY KEY (room,mid)
    ) WITHOUT ROWID""",
    """CREATE TABLE claims (
        room TEXT, mid TEXT, subject TEXT, field TEXT, value TEXT, quote TEXT NOT NULL,
        kind TEXT NOT NULL, speaker TEXT NOT NULL, at INTEGER NOT NULL,
        PRIMARY KEY (room,mid,subject,field),
        FOREIGN KEY (room,mid) REFERENCES sources ON DELETE CASCADE
    ) WITHOUT ROWID""",
    "CREATE INDEX lookup ON claims(room,subject,field,speaker,at DESC,mid)",
    """CREATE TABLE people (
        room TEXT, mid TEXT, person TEXT, PRIMARY KEY (room,mid,person),
        FOREIGN KEY (room,mid) REFERENCES sources ON DELETE CASCADE
    ) WITHOUT ROWID""",
    "CREATE INDEX by_person ON people(room,person,mid)",
    """CREATE TABLE dependencies (
        room TEXT, mid TEXT, parent TEXT, PRIMARY KEY (room,mid,parent),
        FOREIGN KEY (room,mid) REFERENCES sources ON DELETE CASCADE
    ) WITHOUT ROWID""",
    "CREATE INDEX children ON dependencies(room,parent,mid)",
    """CREATE TABLE summaries (
        room TEXT, label TEXT, body TEXT NOT NULL, PRIMARY KEY (room,label)
    ) WITHOUT ROWID""",
    """CREATE TABLE watched (
        room TEXT, label TEXT, subject TEXT, field TEXT,
        PRIMARY KEY (room,label,subject,field),
        FOREIGN KEY (room,label) REFERENCES summaries ON DELETE CASCADE
    ) WITHOUT ROWID""",
    "CREATE INDEX by_field ON watched(room,subject,field,label)",
    # Evict on any change, including a prior unknown becoming known. The
    # trigger runs in the mutation transaction, also on cascading deletes.
    *(
        f"""CREATE TRIGGER evict_{action} AFTER {action} ON claims
        BEGIN
            DELETE FROM summaries WHERE room={row}.room AND label IN (
                SELECT label FROM watched WHERE room={row}.room
                AND subject={row}.subject AND field={row}.field
            );
        END"""
        for action, row in (("INSERT", "NEW"), ("DELETE", "OLD"))
    ),
    """CREATE TABLE barriers (
        room TEXT, kind TEXT, digest BLOB, PRIMARY KEY (room,kind,digest)
    ) WITHOUT ROWID""",
)

_SELECT = """
SELECT c.subject, c.field, c.mid, c.speaker, c.at, c.value, c.quote, c.kind
FROM claims c WHERE c.room=? AND c.subject=? AND c.at<=?
"""
_ORDER = " ORDER BY c.at DESC, c.speaker, c.mid"


def _hash(text: str) -> bytes:
    return hashlib.sha256(text.encode("utf-8")).digest()


def _barrier(room: str, kind: str, token: str) -> bytes:
    # Scope the digest. This is replay protection, not anonymization.
    return _hash(room + "\0" + kind + "\0" + token)


def _ids(values: Iterable[str], field: str) -> set[str]:
    if isinstance(values, str):
        raise TypeError(f"{field} expects a collection of IDs")
    return {_text(field, value) for value in values}


def _prepare(
    m: Message,
    claims: Iterable[Claim],
    mentions: Iterable[str],
    derived_from: Iterable[str],
) -> tuple[list, set[str], set[str], bytes]:
    _text("room", m.room)
    _text("id", m.id)
    _text("speaker", m.speaker)
    _text("text", m.text, 1_000_000)
    _time(m.at)
    people = _ids(mentions, "mentions") | {m.speaker}
    parents = _ids(derived_from, "derived_from")
    if m.reply_to is not None:
        _text("reply_to", m.reply_to)
    if m.id in parents or m.id == m.reply_to:
        raise ValueError("a source cannot depend on itself")

    slots = {}
    for c in claims:
        person = _text("subject", c.subject)
        field = _text("key", c.key)
        if c.kind not in ("state", "deny", "pending"):
            raise ValueError("unsupported claim kind")
        if c.kind == "deny" and (c.subject != m.speaker or c.value is None):
            raise ValueError("a targeted denial requires a value and the subject's own voice")
        if c.kind == "pending" and c.value is not None:
            raise ValueError("pending changes must withhold the value")
        if c.value is not None:
            _text("value", c.value, 4096)
        if _text("quote", c.quote, 8192) not in m.text:
            raise ValueError("quote must occur verbatim in the source")
        people.add(person)
        pair = (person, field)
        if pair in slots and slots[pair] != c:
            raise ValueError("one claim per subject and key in each message")
        slots[pair] = c

    rows = [(a, b, c.value, c.quote, c.kind) for (a, b), c in sorted(slots.items())]
    # Fingerprint annotations too. A changed extraction must not silently replace the old one.
    canonical = json.dumps(
        [m.speaker, m.text, m.at, m.reply_to, rows, sorted(people), sorted(parents)],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return rows, people, parents, _hash(canonical)


def _resolve(room: str, subject: str, field: str, history: list[Evidence]) -> Finding:
    """Input sorted newest first. No use of delivery order, frequency or model confidence."""
    latest: dict[str, list[Evidence]] = {}
    denied: dict[str, Evidence] = {}
    for item in history:
        if item.kind == "deny":
            denied.setdefault(item.value, item)
            continue
        group = latest.setdefault(item.speaker, [])
        if not group or item.at == group[0].at:
            group.append(item)

    # Only a subject may deny a specific value. An unrelated denial does not
    # erase their current state. Older assertions never break a newer tie.
    direct = subject in latest
    if direct:
        active = tuple(latest[subject])
    else:
        # An explicit denial can remove the last positive value in a tied
        # reporter group. That reporter's remaining withdrawal gets no vote.
        reports = []
        for group in latest.values():
            remaining = [e for e in group if e.value not in denied]
            if any(e.value is not None or e.kind == "pending" for e in remaining):
                reports.extend(remaining)
        active = tuple(reports)
    if any(item.kind == "pending" for item in active):
        return Finding(room, subject, field, "pending", None, active)

    if direct:
        if len({e.value for e in active}) > 1:
            return Finding(room, subject, field, "conflict", None, active)
        head = active[0]
        rejection = denied.get(head.value)
        if rejection and rejection.at >= head.at:
            if rejection.at == head.at:
                return Finding(room, subject, field, "conflict", None, (*active, rejection))
            return Finding(room, subject, field, "withdrawn", None, (rejection,))
        if head.value is None:
            return Finding(room, subject, field, "withdrawn", None, active)
        return Finding(room, subject, field, "confirmed", head.value, active)

    if not active:
        if denied:
            return Finding(room, subject, field, "withdrawn", None, tuple(denied.values()))
        return Finding(room, subject, field, "unknown", None)
    if len({e.value for e in active}) > 1:
        return Finding(room, subject, field, "conflict", None, active)
    return Finding(room, subject, field, "reported", active[0].value, active)


class Ledger:
    """Open one connection per thread. Use with Ledger(path) to close on exit."""

    def __init__(self, path: str | PathLike[str] = ":memory:"):
        db = self._db = sqlite3.connect(path, isolation_level=None, timeout=10)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            with self._write():
                app = db.execute("PRAGMA application_id").fetchone()[0]
                version = db.execute("PRAGMA user_version").fetchone()[0]
                if (
                    app == 0
                    and version == 0
                    and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()
                ):
                    for stmt in _SCHEMA:
                        db.execute(stmt)
                    db.execute(f"PRAGMA application_id={_APP_ID}")
                    db.execute("PRAGMA user_version=1")
                elif app != _APP_ID or version != 1:
                    raise ValueError("expected an empty database or RoomLedger schema v1")
        except BaseException:
            db.close()
            raise

    def close(self) -> None:
        self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @contextmanager
    def _write(self) -> Iterator[None]:
        # Serialize the barrier check and the mutation, even across processes.
        self._db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self._db.commit()
        except BaseException:
            self._db.rollback()
            raise

    def _blocked(self, room: str, kind: str, token: str) -> bool:
        return (
            self._db.execute(
                "SELECT 1 FROM barriers WHERE room=? AND kind=? AND digest=?",
                (room, kind, _barrier(room, kind, token)),
            ).fetchone()
            is not None
        )

    def record(
        self,
        message: Message,
        claims: Iterable[Claim] = (),
        *,
        mentions: Iterable[str] = (),
        derived_from: Iterable[str] = (),
    ) -> bool:
        """Insert all evidence atomically. False means exact retry or erasure barrier.

        reply_to is conversational metadata only. Pass hard dependencies in
        derived_from, after their live sources have been recorded.
        """
        prepared = _prepare(message, claims, mentions, derived_from)
        with self._write():
            return self._insert(message, prepared)

    def record_many(self, entries: Iterable[tuple[Message, Iterable[Claim]]]) -> int:
        """Atomic bulk import of independent sources. Returns the number inserted.

        Prepare a bounded batch before taking the writer lock. Use record() for
        sources requiring explicit mentions or derivation edges.
        """
        prepared = [(m, _prepare(m, claims, (), ())) for m, claims in entries]
        with self._write():
            return sum(self._insert(m, row) for m, row in prepared)

    def _insert(self, message: Message, prepared: tuple) -> bool:
        rows, people, parents, digest = prepared
        room, mid = message.room, message.id
        db = self._db
        if self._blocked(room, "message", mid):
            return False
        old = db.execute(
            "SELECT fingerprint FROM sources WHERE room=? AND mid=?", (room, mid)
        ).fetchone()
        if old:
            if old[0] != digest:
                raise MessageConflict("message ID already used with different data")
            return False
        if any(self._blocked(room, "person", p) for p in people) or any(
            self._blocked(room, "message", p) for p in parents
        ):
            self._erase(room, [mid])
            return False
        for parent in parents:
            source = db.execute(
                "SELECT at FROM sources WHERE room=? AND mid=?", (room, parent)
            ).fetchone()
            if not source or source[0] > message.at:
                raise ValueError("missing or later dependency in this room")
        db.execute(
            "INSERT INTO sources VALUES (?,?,?,?,?)",
            (room, mid, message.speaker, message.at, digest),
        )
        db.executemany(
            "INSERT INTO claims VALUES (?,?,?,?,?,?,?,?,?)",
            ((room, mid, *row, message.speaker, message.at) for row in rows),
        )
        db.executemany("INSERT INTO people VALUES (?,?,?)", ((room, mid, p) for p in people))
        db.executemany("INSERT INTO dependencies VALUES (?,?,?)", ((room, mid, p) for p in parents))
        return True

    def _erase(self, room: str, roots: list[str]) -> int:
        # Traverse registered edges once, even if several roots share a descendant.
        seen = set(roots)
        todo = list(seen)
        while todo:
            for (child,) in self._db.execute(
                "SELECT mid FROM dependencies WHERE room=? AND parent=?",
                (room, todo.pop()),
            ):
                if child not in seen:
                    seen.add(child)
                    todo.append(child)
        self._db.executemany(
            "INSERT OR IGNORE INTO barriers VALUES (?,?,?)",
            ((room, "message", _barrier(room, "message", mid)) for mid in seen),
        )
        return self._db.executemany(
            "DELETE FROM sources WHERE room=? AND mid=?", ((room, mid) for mid in seen)
        ).rowcount

    def forget_message(self, room: str, message_id: str) -> int:
        """Erase source and dependents, reserving even an unseen ID against late delivery."""
        with self._write():
            return self._erase(_text("room", room), [_text("message_id", message_id)])

    def forget_person(self, room: str, person: str) -> int:
        """Block the identity in this room and erase entire linked messages and descendants."""
        _text("room", room)
        _text("person", person)
        with self._write():
            self._db.execute(
                "INSERT OR IGNORE INTO barriers VALUES (?,?,?)",
                (room, "person", _barrier(room, "person", person)),
            )
            self._db.execute(
                """DELETE FROM summaries WHERE room=? AND label IN (
                    SELECT label FROM watched WHERE room=? AND subject=?)""",
                (room, room, person),
            )
            ids = [
                r[0]
                for r in self._db.execute(
                    "SELECT mid FROM people WHERE room=? AND person=?", (room, person)
                )
            ]
            return self._erase(room, ids)

    def _read(
        self, room: str, subject: str, key: str | None, as_of: int | None
    ) -> dict[str, list[Evidence]]:
        args = [
            _text("room", room),
            _text("subject", subject),
            2**63 - 1 if as_of is None else _time(as_of),
        ]
        sql = _SELECT
        if key is not None:
            args.append(_text("key", key))
            sql += " AND c.field=?"
        result: dict[str, list[Evidence]] = {}
        for _, field, *row in self._db.execute(sql + _ORDER, args):
            result.setdefault(field, []).append(Evidence(*row))
        return result

    def history(
        self, room: str, subject: str, key: str, *, as_of: int | None = None
    ) -> tuple[Evidence, ...]:
        """Surviving evidence including superseded and disputed statements, newest first."""
        return tuple(self._read(room, subject, _text("key", key), as_of).get(key, ()))

    def recall(self, room: str, subject: str, key: str, *, as_of: int | None = None) -> Finding:
        # A newer direct assertion dominates older assertions and all hearsay.
        # Scan only the newest timestamp (including ties) in the common case.
        # A targeted denial may refer to an older value, so resolve it in full.
        args = (
            _text("room", room),
            _text("subject", subject),
            2**63 - 1 if as_of is None else _time(as_of),
            _text("key", key),
            subject,
        )
        sql = _SELECT + " AND c.field=? AND c.speaker=? ORDER BY c.at DESC, c.mid"
        newest = []
        for _, _, *row in self._db.execute(sql, args):
            if newest and row[2] != newest[0].at:
                break
            newest.append(Evidence(*row))
        if newest and any(e.kind != "deny" for e in newest):
            return _resolve(room, subject, key, newest)
        rows = self._read(room, subject, key, as_of)
        return _resolve(room, subject, key, rows.get(key, []))

    def profile(self, room: str, subject: str, *, as_of: int | None = None) -> dict[str, Finding]:
        """Read all fields for one person from the same SQLite snapshot."""
        rows = self._read(room, subject, None, as_of)
        return {key: _resolve(room, subject, key, rows[key]) for key in sorted(rows)}

    def snapshot(self, room: str, targets: Iterable[tuple[str, str]]) -> Snapshot:
        """Capture up to 128 ordered (subject, key) pairs under one read transaction."""
        _text("room", room)
        pairs = {}
        for item in targets:
            if not isinstance(item, (tuple, list)) or len(item) != 2:
                raise ValueError("expected (subject, key) pairs")
            pairs[(_text("subject", item[0]), _text("key", item[1]))] = None
            if len(pairs) > 128:
                raise ValueError("too many targets")
        if not pairs:
            raise ValueError("at least one target is required")
        own_read = not self._db.in_transaction
        if own_read:
            self._db.execute("BEGIN")
        try:
            return Snapshot(room, tuple(self.recall(room, person, key) for person, key in pairs))
        finally:
            if own_read:
                self._db.rollback()  # End the read-only snapshot.

    def publish(self, snapshot: Snapshot, label: str, body: str) -> bool:
        """Cache text derived exclusively from a snapshot. Reject stale evidence.

        Compute the text outside of any database transaction. The caller controls
        the content. A False return means discard it and take another snapshot.
        """
        room = _text("room", snapshot.room)
        _text("label", label)
        _text("body", body, 1_000_000)
        targets = [(f.subject, f.key) for f in snapshot.findings]
        with self._write():
            if any(self._blocked(room, "person", p) for p, _ in targets):
                return False
            if snapshot != self.snapshot(room, targets):
                return False
            self._db.execute("DELETE FROM summaries WHERE room=? AND label=?", (room, label))
            self._db.execute("INSERT INTO summaries VALUES (?,?,?)", (room, label, body))
            self._db.executemany(
                "INSERT INTO watched VALUES (?,?,?,?)",
                ((room, label, p, k) for p, k in targets),
            )
            return True

    def cached(self, room: str, label: str) -> str | None:
        """Read a summary, or None if its inputs changed or were erased."""
        row = self._db.execute(
            "SELECT body FROM summaries WHERE room=? AND label=?",
            (_text("room", room), _text("label", label)),
        ).fetchone()
        return row[0] if row else None
