"""Private character data. Each change and the resulting views share one transaction."""

import json

import sqlalchemy as sa

from .store import characters, relations, letters, reports, uid, now


def pair(table, a, b):
    return sa.or_(
        sa.and_(table.c.sender == a, table.c.recipient == b),
        sa.and_(table.c.sender == b, table.c.recipient == a),
    )


def inbox(c, me, peer=None):
    r = relations.c
    other = sa.case((r.sender == me, r.recipient), else_=r.sender)
    contacts = {}
    hidden = set()
    for row in c.execute(
        sa.select(relations, characters.c.payload, other.label("peer"))
        .join(characters, characters.c.id == other)
        .where(sa.or_(r.sender == me, r.recipient == me))
    ):
        status = row.status
        if status == "blocked" and row.recipient == me:
            hidden.add(row.peer)
            continue
        if status == "pending":
            status = "incoming" if row.recipient == me else "outgoing"
        contacts[row.peer] = dict(
            name=json.loads(row.payload)["name"],
            status=status,
            origin=row.kind if status == "incoming" else None,
            unread=0,
        )

    for sender, count in c.execute(
        sa.select(letters.c.sender, sa.func.count())
        .where(letters.c.recipient == me, letters.c.unread.is_(True))
        .group_by(letters.c.sender)
    ):
        if sender in contacts:
            contacts[sender]["unread"] = count
    thread = None
    if peer and contacts.get(peer, {}).get("status") == "friend":
        lines = [
            dict(m)
            for m in c.execute(
                sa.select(
                    letters.c.id,
                    letters.c.sender,
                    letters.c.created,
                    letters.c.kind,
                    letters.c.body,
                )
                .where(pair(letters, me, peer))
                .order_by(letters.c.id.desc())
                .limit(40)
            ).mappings()
        ]
        thread = dict(peer=peer, lines=lines[::-1])
    return dict(contacts=contacts, thread=thread), hidden


def change(engine, actor, cmd, kind, views):
    """The single world lock serializes writes to the graph for online and offline peers."""
    me, peer, op = actor.character, cmd.target, cmd.action
    with engine.begin() as c:
        both = pair(relations, me, peer)
        if op == "request":
            c.execute(
                relations.insert().values(
                    sender=me,
                    recipient=peer,
                    kind="auto" if actor.autonomous else actor.kind,
                    status="pending",
                )
            )
        elif op == "accept":
            c.execute(
                relations.update()
                .where(
                    both, relations.c.status == "pending", relations.c.recipient == me
                )
                .values(status="friend")
            )
        elif op in ("decline", "remove", "block"):
            c.execute(relations.delete().where(both, relations.c.status != "blocked"))
            c.execute(letters.delete().where(pair(letters, me, peer)))
            if op == "block":
                c.execute(
                    relations.insert().values(
                        sender=me,
                        recipient=peer,
                        kind="auto" if actor.autonomous else actor.kind,
                        status="blocked",
                    )
                )
        elif op == "unblock":
            c.execute(
                relations.delete().where(
                    relations.c.sender == me,
                    relations.c.recipient == peer,
                    relations.c.status == "blocked",
                )
            )
        elif op == "message":
            c.execute(
                letters.insert().values(
                    sender=me,
                    recipient=peer,
                    kind="auto" if actor.autonomous else actor.kind,
                    created=now(),
                    body=cmd.text,
                )
            )
            conversation = pair(letters, me, peer)
            newest = (
                sa.select(letters.c.id)
                .where(conversation)
                .order_by(letters.c.id.desc())
                .limit(40)
            )
            c.execute(letters.delete().where(conversation, letters.c.id.not_in(newest)))
        elif op == "open":
            c.execute(
                letters.update()
                .where(
                    letters.c.sender == peer,
                    letters.c.recipient == me,
                    letters.c.unread.is_(True),
                )
                .values(unread=False)
            )
        elif op == "report":
            pending = sa.select(reports.c.id).where(
                reports.c.reporter == me,
                reports.c.target == peer,
                reports.c.status == "待审核",
            )
            if c.scalar(pending):
                return None
            c.execute(
                reports.insert().values(
                    id=uid(),
                    reporter=me,
                    target=peer,
                    kind=kind,
                    created=now(),
                    reason=cmd.text,
                )
            )
        return {key: inbox(c, key, thread) for key, thread in views.items()}


def load(engine, me):
    with engine.connect() as c:
        return inbox(c, me)
