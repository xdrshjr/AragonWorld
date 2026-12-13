"""Maintenance commands for the server operator."""

import argparse
from contextlib import closing
import sqlite3
from pathlib import Path

import sqlalchemy as sa
from .store import ProfileStore, users, profiles
from .common import database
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
    args = parser.parse_args()
    store = ProfileStore(database())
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
