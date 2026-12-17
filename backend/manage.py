"""Maintenance commands for the server operator."""

import argparse
from contextlib import closing
import sqlite3
from pathlib import Path

import sqlalchemy as sa
from .store import ProfileStore, users, profiles, ensure_admission_columns
from .common import database, room_list, Presence
from .models import Profile


def migrate(source, store):
    with closing(
        sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)
    ) as old:
        rows = old.execute("SELECT owner,payload,updated_at FROM profiles").fetchall()
    from datetime import datetime

    copied = 0
    with store.engine.begin() as c:
        for owner, payload, stamp in rows:
            Profile.model_validate_json(payload)
            if c.scalar(sa.select(profiles.c.owner).where(profiles.c.owner == owner)):
                continue
            c.execute(
                profiles.insert().values(
                    owner=owner,
                    payload=payload,
                    updated_at=datetime.fromisoformat(stamp),
                )
            )
            copied += 1
    return {"read": len(rows), "copied": copied, "skipped": len(rows) - copied}


def main():
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init")
    commands.add_parser("promote").add_argument("username")
    commands.add_parser("migrate").add_argument("source", type=Path)
    commands.add_parser("rooms")
    room_cmd = commands.add_parser("room")
    room_cmd.add_argument("character_id")
    room_cmd.add_argument("room", nargs="?")
    commands.add_parser("migrate-rooms")
    args = parser.parse_args()
    if args.command == "rooms":
        print("BAY_ROOMS:", room_list())
        presence = Presence()
        try:
            for item in presence.rooms():
                print(
                    item.get("room"),
                    item.get("online"),
                    "/",
                    item.get("capacity"),
                    item.get("status"),
                )
        finally:
            presence.close()
        return
    store = ProfileStore(database())
    if args.command == "migrate-rooms":
        ensure_admission_columns(store.engine)
        from . import agency_store as db

        db.initialize(store.engine)
        print("bay_admissions.room/spectate 与 bay_agent_rooms 已就绪")
    if args.command == "room":
        from . import agency_store as db
        from .store import audit, now, uid

        if args.room:
            current = db.room_of(store.engine, args.character_id)
            with store.engine.begin() as c:
                db.assign_room(store.engine, args.character_id, args.room)
                c.execute(
                    audit.insert().values(
                        id=uid(),
                        actor="operator",
                        target=args.character_id,
                        event="线路归属 " + (current or "") + " -> " + args.room,
                        created=now(),
                    )
                )
            print(args.character_id, "->", args.room)
        else:
            print(args.character_id, db.room_of(store.engine, args.character_id))
    if args.command == "promote":
        with store.engine.begin() as c:
            changed = c.execute(
                users.update()
                .where(users.c.username == args.username.lower(), ~users.c.disabled)
                .values(admin=True)
            )
            if not changed.rowcount:
                raise SystemExit("No enabled account matching that username")
            print("Administrator role granted")
    if args.command == "migrate":
        print(migrate(args.source, store))
    store.engine.dispose()


if __name__ == "__main__":
    main()
