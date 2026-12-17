"""Account data, legacy profiles, and atomic game admissions (SQLite / PostgreSQL)."""

import json
import logging
from hashlib import sha256
import os
from pathlib import Path
import secrets
import time
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from argon2 import PasswordHasher, Type
from argon2.exceptions import VerifyMismatchError
from fastapi import HTTPException

from .models import Profile

metadata = sa.MetaData()
C = sa.Column
profiles = sa.Table(
    "profiles",
    metadata,
    C("owner", sa.String, primary_key=True),
    C("payload", sa.Text, nullable=False),
    C("updated_at", sa.DateTime, server_default=sa.func.current_timestamp()),
)
users = sa.Table(
    "bay_users",
    metadata,
    C("id", sa.String, primary_key=True),
    C("username", sa.String, unique=True, nullable=False),
    C("hash", sa.String, nullable=False),
    C("admin", sa.Boolean, nullable=False, default=False),
    C("disabled", sa.Boolean, nullable=False, default=False),
    C("created", sa.BigInteger, nullable=False),
)
characters = sa.Table(
    "bay_characters",
    metadata,
    C("id", sa.String, primary_key=True),
    C("owner", sa.ForeignKey("bay_users.id"), nullable=False, index=True),
    C("payload", sa.Text, nullable=False),
    C("x", sa.Float),
    C("z", sa.Float),
    C("created", sa.BigInteger, nullable=False),
)
homes = sa.Table(
    "bay_homes",
    metadata,
    C("owner", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("revision", sa.Integer, nullable=False),
    C("layout", sa.JSON, nullable=False),
)
wallets = sa.Table(
    "bay_wallets",
    metadata,
    C("character", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("coins", sa.Integer, nullable=False, default=0),
    C("energy", sa.Integer, nullable=False, default=0),
    C("bag", sa.JSON, nullable=False, default=dict),
    C("job", sa.JSON),
    C("day", sa.Integer, nullable=False, default=0),
    C("completed", sa.Integer, nullable=False, default=0),
    sa.CheckConstraint("coins >= 0 AND energy BETWEEN 0 AND 12"),
)
stock = sa.Table(
    "bay_stock",
    metadata,
    C("day", sa.Integer, primary_key=True),
    C("item", sa.String, primary_key=True),
    C("remaining", sa.Integer, nullable=False),
    sa.CheckConstraint("remaining >= 0"),
)
entries = sa.Table(
    "bay_transactions",
    metadata,
    C("id", sa.Integer, primary_key=True),
    C("order_id", sa.String, nullable=False, index=True),
    C("character", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("kind", sa.String, nullable=False),
    C("request", sa.String, nullable=False),
    C("payload", sa.String, nullable=False),
    C("action", sa.String, nullable=False),
    C("created", sa.BigInteger, nullable=False, index=True),
    C("ok", sa.Boolean, nullable=False),
    C("result", sa.String, nullable=False),
    C("amount", sa.Integer, nullable=False),
    C("balance", sa.Integer, nullable=False),
    C("item", sa.String),
    C("quantity", sa.Integer, nullable=False),
    C("energy", sa.Integer, nullable=False),
    sa.UniqueConstraint("character", "request"),
    sa.Index("bay_book", "character", "id"),
)
relations = sa.Table(
    "bay_relations",
    metadata,
    C("sender", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("recipient", sa.ForeignKey("bay_characters.id"), primary_key=True, index=True),
    C("kind", sa.String, nullable=False),
    C("status", sa.String, nullable=False),
)
letters = sa.Table(
    "bay_letters",
    metadata,
    C("id", sa.Integer, primary_key=True),
    C("sender", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("recipient", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("kind", sa.String, nullable=False),
    C("created", sa.BigInteger, nullable=False),
    C("body", sa.Text, nullable=False),
    C("unread", sa.Boolean, nullable=False, default=True),
    sa.Index("bay_letters_pair", "recipient", "sender", "id"),
)
reports = sa.Table(
    "bay_reports",
    metadata,
    C("id", sa.String, primary_key=True),
    C("reporter", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("target", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("kind", sa.String, nullable=False),
    C("created", sa.BigInteger, nullable=False),
    C("reason", sa.Text, nullable=False),
    C("status", sa.String, nullable=False, default="待审核"),
    C("reviewer", sa.String),
    C("reviewed", sa.BigInteger),
    sa.Index("bay_report_queue", "status", "created"),
)
journals = sa.Table(
    "bay_journals",
    metadata,
    C("character", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("entries", sa.Text, nullable=False),
)
life_events = sa.Table(
    "bay_life_events",
    metadata,
    C("id", sa.String, primary_key=True),
    C("character", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("created", sa.BigInteger, nullable=False, index=True),
    C("event", sa.String, nullable=False),
    C("detail", sa.Text, nullable=False),
)
checkpoints = sa.Table(
    "bay_checkpoints",
    metadata,
    C("character", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("payload", sa.Text, nullable=False),
)
rewards = sa.Table(
    "bay_rewards",
    metadata,
    C("character", sa.ForeignKey("bay_characters.id"), primary_key=True),
    C("task", sa.String, primary_key=True),
    C("place", sa.String, nullable=False),
    C("created", sa.BigInteger, nullable=False),
)
sessions = sa.Table(
    "bay_sessions",
    metadata,
    C("digest", sa.String, primary_key=True),
    C("owner", sa.ForeignKey("bay_users.id"), nullable=False),
    C("active", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("expires", sa.BigInteger, nullable=False),
)
passes = sa.Table(
    "bay_admissions",
    metadata,
    C("digest", sa.String, primary_key=True),
    C("session", sa.String, nullable=False),
    C("character", sa.ForeignKey("bay_characters.id"), nullable=False),
    C("kind", sa.String, nullable=False),
    C("expires", sa.BigInteger, nullable=False),
    C("room", sa.String, nullable=False, server_default=""),
    C("spectate", sa.Boolean, nullable=False, server_default=sa.false()),
)
audit = sa.Table(
    "bay_audit",
    metadata,
    C("id", sa.String, primary_key=True),
    C("actor", sa.String),
    C("target", sa.String),
    C("event", sa.String),
    C("created", sa.BigInteger),
)
INDEXES = (
    sa.Index("bay_sessions_expires", sessions.c.expires),
    sa.Index("bay_admissions_expires", passes.c.expires),
)


def make_hasher():
    """按环境变量构造 argon2id 哈希器；默认取 OWASP 推荐下限。"""
    return PasswordHasher(
        type=Type.ID,
        time_cost=int(os.getenv("BAY_ARGON2_TIME_COST", "2")),
        memory_cost=int(os.getenv("BAY_ARGON2_MEMORY_COST", "19456")),
        parallelism=int(os.getenv("BAY_ARGON2_PARALLELISM", "1")),
    )


hasher = make_hasher()
# 不存在用户也做一次恒定时间校验，消除用户名枚举的时序差。
DUMMY_HASH = hasher.hash(secrets.token_hex(16))
log = logging.getLogger("bay.auth")
lifetime = 7 * 86400


def digest(token):
    return sha256(token.encode()).hexdigest()


def ensure_admission_columns(engine):
    """幂等迁移：为旧库补 bay_admissions.room / spectate 列（Postgres 与 SQLite 两分支）。"""
    with engine.begin() as c:
        if engine.dialect.name == "sqlite":
            cols = {
                r[1]
                for r in c.exec_driver_sql("PRAGMA table_info(bay_admissions)")
            }
            if not cols:
                return
            if "room" not in cols:
                c.exec_driver_sql(
                    "ALTER TABLE bay_admissions ADD COLUMN room VARCHAR NOT NULL DEFAULT ''"
                )
            if "spectate" not in cols:
                c.exec_driver_sql(
                    "ALTER TABLE bay_admissions ADD COLUMN spectate BOOLEAN NOT NULL DEFAULT 0"
                )
        else:
            c.exec_driver_sql(
                "ALTER TABLE bay_admissions ADD COLUMN IF NOT EXISTS room VARCHAR NOT NULL DEFAULT ''"
            )
            c.exec_driver_sql(
                "ALTER TABLE bay_admissions ADD COLUMN IF NOT EXISTS spectate BOOLEAN NOT NULL DEFAULT FALSE"
            )


def uid():
    return uuid4().hex


def now():
    return int(time.time())


def _prune(c, table, key):
    """限量清理过期行：先选最多 500 个主键再按主键删除。"""
    stale = sa.select(key).where(table.c.expires <= now()).limit(500)
    c.execute(table.delete().where(key.in_(stale)))


def _verify_password(hash_value, password, timing):
    """校验口令并把耗时记入 timing["hash_ms"]；不匹配时原样抛错。"""
    started = time.perf_counter()
    try:
        hasher.verify(hash_value, password)
    finally:
        elapsed = (time.perf_counter() - started) * 1000
        timing["hash_ms"] = timing.get("hash_ms", 0.0) + elapsed


def visible(row):
    return {k: row[k] for k in ("id", "username", "admin", "disabled", "created")}


SYSTEM_OWNER = "system:town"


class ProfileStore:
    def __init__(self, path, *, initialize=True):
        if isinstance(path, Path) or "://" not in str(path):
            path = Path(path)
            path.parent.mkdir(exist_ok=True, parents=True)
            path = "sqlite:///" + path.resolve().as_posix()
        url = str(path).replace("postgresql://", "postgresql+psycopg://", 1)
        self.engine = sa.create_engine(url, pool_pre_ping=True)
        if initialize:
            metadata.create_all(self.engine)
            ensure_admission_columns(self.engine)
            for index in INDEXES:
                index.create(self.engine, checkfirst=True)
            from .agency_store import initialize

            initialize(self.engine)

    def load_home(self, key):
        with self.engine.connect() as c:
            row = c.execute(sa.select(homes).where(homes.c.owner == key)).first()
            return (row.revision, row.layout) if row else (0, None)

    def save_home(self, key, revision, layout):
        with self.engine.begin() as c:
            if not revision:
                from sqlalchemy.dialects.postgresql import insert as pg_insert
                from sqlalchemy.dialects.sqlite import insert as sqlite_insert

                insert = (
                    sqlite_insert if self.engine.dialect.name == "sqlite" else pg_insert
                )
                statement = (
                    insert(homes)
                    .values(owner=key, revision=1, layout=layout)
                    .on_conflict_do_nothing(index_elements=["owner"])
                )
            else:
                statement = (
                    homes.update()
                    .where(homes.c.owner == key, homes.c.revision == revision)
                    .values(revision=revision + 1, layout=layout)
                )
            # psycopg may report -1 for a successful INSERT ON CONFLICT.
            return c.scalar(statement.returning(homes.c.revision)) == revision + 1

    def load_progress(self, character):
        with self.engine.connect() as c:
            row = c.execute(
                sa.select(
                    characters.c.x,
                    characters.c.z,
                    checkpoints.c.payload,
                    journals.c.entries,
                )
                .outerjoin(checkpoints, checkpoints.c.character == characters.c.id)
                .outerjoin(journals, journals.c.character == characters.c.id)
                .where(characters.c.id == character)
            ).one()
            stamps = c.scalar(
                sa.select(sa.func.count())
                .select_from(rewards)
                .where(rewards.c.character == character)
            )
            return dict(
                x=row.x,
                z=row.z,
                history=json.loads(row.entries or "[]"),
                stamps=stamps,
                **json.loads(row.payload or "{}"),
            )

    def save_progress(self, records):
        """Commit both sides of an outing and its ledger entries as a unit."""
        from sqlalchemy.dialects.postgresql import insert as pg_insert
        from sqlalchemy.dialects.sqlite import insert as sqlite_insert

        insert = sqlite_insert if self.engine.dialect.name == "sqlite" else pg_insert
        balances = {}
        with self.engine.begin() as c:
            for character, record in records.items():
                for event in record.get("events", []):
                    c.execute(
                        insert(life_events)
                        .values(character=character, **event)
                        .on_conflict_do_nothing(index_elements=["id"])
                    )
                c.execute(
                    characters.update()
                    .where(characters.c.id == character)
                    .values(x=record["x"], z=record["z"])
                )
                for table, key, value in (
                    (checkpoints, "payload", record["state"]),
                    (journals, "entries", record["history"]),
                ):
                    data = {
                        key: json.dumps(
                            value, ensure_ascii=False, separators=(",", ":")
                        )
                    }
                    c.execute(
                        insert(table)
                        .values(character=character, **data)
                        .on_conflict_do_update(index_elements=["character"], set_=data)
                    )
                if record["award"]:
                    c.execute(
                        insert(rewards)
                        .values(character=character, **record["award"])
                        .on_conflict_do_nothing(index_elements=["character", "task"])
                    )
                    balances[character] = c.scalar(
                        sa.select(sa.func.count())
                        .select_from(rewards)
                        .where(rewards.c.character == character)
                    )
        return balances

    def get(self, owner):
        with self.engine.connect() as c:
            raw = c.scalar(
                sa.select(profiles.c.payload).where(profiles.c.owner == owner)
            )
            return Profile.model_validate_json(raw) if raw else None

    def save(self, owner, profile):
        with self.engine.begin() as c:
            payload = profile.model_dump_json()
            changed = c.execute(
                profiles.update()
                .where(profiles.c.owner == owner)
                .values(payload=payload, updated_at=sa.func.now())
            )
            if not changed.rowcount:
                c.execute(profiles.insert().values(owner=owner, payload=payload))

    def _username_taken(self, name):
        with self.engine.connect() as c:
            return bool(
                c.scalar(sa.select(users.c.id).where(users.c.username == name))
            )

    def _register_user(self, c, name, password_digest, first_profile):
        account, active = uid(), uid()
        c.execute(
            users.insert().values(
                id=account,
                username=name,
                hash=password_digest,
                created=now(),
            )
        )
        c.execute(
            characters.insert().values(
                id=active,
                owner=account,
                payload=first_profile.model_dump_json(),
                created=now(),
            )
        )
        return account, active

    def _verify_user(self, c, name, password, timing):
        row = (
            c.execute(sa.select(users).where(users.c.username == name))
            .mappings()
            .first()
        )
        if row is None:
            try:
                _verify_password(DUMMY_HASH, password, timing)
            except VerifyMismatchError:
                pass
            raise HTTPException(401, "账号或密码错误，或账号已停用")
        _verify_password(row.hash, password, timing)
        if row.disabled:
            raise HTTPException(401, "账号已停用，请联系管理员恢复")
        if hasher.check_needs_rehash(row.hash):
            started = time.perf_counter()
            c.execute(
                users.update()
                .where(users.c.id == row.id)
                .values(hash=hasher.hash(password))
            )
            elapsed = (time.perf_counter() - started) * 1000
            timing["hash_ms"] = timing.get("hash_ms", 0.0) + elapsed
        active = c.scalar(
            sa.select(characters.c.id)
            .where(characters.c.owner == row.id)
            .order_by(characters.c.created, characters.c.id)
        )
        return row.id, active

    def authenticate(self, credentials, first_profile=None):
        name = credentials.username.lower()
        token = secrets.token_urlsafe(32)
        timing = {"hash_ms": 0.0}
        mode = "register" if first_profile is not None else "login"
        password_digest = None
        if first_profile is not None:
            if self._username_taken(name):
                raise HTTPException(409, "该用户名已被使用")
            started = time.perf_counter()
            password_digest = hasher.hash(credentials.password)
            timing["hash_ms"] = (time.perf_counter() - started) * 1000
        started = time.perf_counter()
        try:
            with self.engine.begin() as c:
                if first_profile is not None:
                    account, active = self._register_user(
                        c, name, password_digest, first_profile
                    )
                else:
                    account, active = self._verify_user(
                        c, name, credentials.password, timing
                    )
                _prune(c, sessions, sessions.c.digest)
                c.execute(
                    sessions.insert().values(
                        digest=digest(token),
                        owner=account,
                        active=active,
                        expires=now() + lifetime,
                    )
                )
        except VerifyMismatchError:
            raise HTTPException(401, "账号或密码错误，或账号已停用") from None
        except IntegrityError:
            raise HTTPException(409, "该用户名已被使用") from None
        finally:
            db_ms = (time.perf_counter() - started) * 1000
            log.info(
                "auth.timing mode=%s user=%s hash_ms=%.1f db_ms=%.1f",
                mode,
                name,
                timing["hash_ms"],
                db_ms,
            )
        return token

    def logout(self, token):
        with self.engine.begin() as c:
            c.execute(sessions.delete().where(sessions.c.digest == digest(token)))

    def session(self, token):
        with self.engine.connect() as c:
            row = (
                c.execute(
                    sa.select(users, sessions.c.active)
                    .join(sessions, sessions.c.owner == users.c.id)
                    .where(
                        sessions.c.digest == digest(token),
                        sessions.c.expires > now(),
                        ~users.c.disabled,
                    )
                )
                .mappings()
                .first()
            )
            if not row:
                return None
            rows = c.execute(
                sa.select(characters)
                .where(characters.c.owner == row.id)
                .order_by(characters.c.created)
            ).mappings()
            return dict(
                **visible(row),
                active=row.active,
                characters=[
                    dict(
                        character_id=v.id,
                        profile=Profile.model_validate_json(v.payload),
                    )
                    for v in rows
                ],
            )

    def select_character(self, auth, token, character_id=None, profile=None):
        with self.engine.begin() as c:
            if profile:
                character_id = uid()
                c.execute(
                    characters.insert().values(
                        id=character_id,
                        owner=auth["id"],
                        payload=profile.model_dump_json(),
                        created=now(),
                    )
                )
            elif character_id not in [x["character_id"] for x in auth["characters"]]:
                raise HTTPException(404, "角色不存在")
            c.execute(
                sessions.update()
                .where(sessions.c.digest == digest(token))
                .values(active=character_id)
            )
        return self.session(token)

    def update(self, auth, profile):
        with self.engine.begin() as c:
            c.execute(
                characters.update()
                .where(
                    characters.c.owner == auth["id"], characters.c.id == auth["active"]
                )
                .values(payload=profile.model_dump_json())
            )

    def issue(self, auth, token, request, room=None, spectate=None):
        character = request.character_id or auth["active"]
        if character not in [x["character_id"] for x in auth["characters"]]:
            raise HTTPException(404, "角色不存在")
        target = room if room is not None else getattr(request, "room", None)
        watch = bool(spectate if spectate is not None else getattr(request, "spectate", False))
        key = secrets.token_urlsafe(32)
        started = time.perf_counter()
        with self.engine.begin() as c:
            _prune(c, passes, passes.c.digest)
            c.execute(
                passes.insert().values(
                    digest=digest(key),
                    character=character,
                    session=digest(token),
                    kind=request.kind,
                    expires=now() + 30,
                    room=target or "",
                    spectate=watch,
                )
            )
        from .agency_store import assign_room

        if target and not watch:
            assign_room(self.engine, character, target)
        issue_ms = (time.perf_counter() - started) * 1000
        log.info("ticket.timing issue_ms=%.1f", issue_ms)
        return dict(
            ticket=key, expires_in=30, v=2, room=target or "", spectate=watch
        )

    def consume(self, ticket, room=None):
        with self.engine.begin() as c:
            if room is not None:
                row = (
                    c.execute(
                        sa.select(passes).where(
                            passes.c.digest == digest(ticket),
                            passes.c.expires > now(),
                        )
                    )
                    .mappings()
                    .first()
                )
                if not row:
                    return None
                if row.room and row.room != room:
                    return {"wrong_room": row.room}
            grant = (
                c.execute(
                    passes.delete()
                    .where(passes.c.digest == digest(ticket), passes.c.expires > now())
                    .returning(passes)
                )
                .mappings()
                .first()
            )
            if not grant:
                return None
            row = (
                c.execute(
                    sa.select(characters)
                    .join(users, users.c.id == characters.c.owner)
                    .join(sessions, sessions.c.owner == users.c.id)
                    .where(
                        characters.c.id == grant.character,
                        ~users.c.disabled,
                        sessions.c.digest == grant.session,
                        sessions.c.expires > now(),
                    )
                )
                .mappings()
                .first()
            )
            if row:
                return dict(
                    **row,
                    kind=grant.kind,
                    session=grant.session,
                    room=grant.room or "",
                    spectate=bool(grant.spectate),
                )

    def active_sessions(self, keys):
        with self.engine.connect() as c:
            return set(
                c.scalars(
                    sa.select(sessions.c.digest)
                    .join(users, users.c.id == sessions.c.owner)
                    .where(
                        sessions.c.digest.in_(keys),
                        sessions.c.expires > now(),
                        ~users.c.disabled,
                    )
                )
            )

    def dashboard(self):
        with self.engine.connect() as c:
            accounts = [
                visible(r)
                for r in c.execute(
                    sa.select(users)
                    .where(users.c.id != SYSTEM_OWNER)
                    .order_by(users.c.created.desc())
                ).mappings()
            ]
            avatars = [
                dict(
                    id=r.id,
                    owner=r.owner,
                    name=Profile.model_validate_json(r.payload).name,
                )
                for r in c.execute(
                    sa.select(characters).where(characters.c.owner != SYSTEM_OWNER)
                ).mappings()
            ]
            logs = [
                dict(r)
                for r in c.execute(
                    sa.select(audit).order_by(audit.c.created.desc()).limit(50)
                ).mappings()
            ]
            events = [
                dict(r)
                for r in c.execute(
                    sa.select(life_events)
                    .order_by(life_events.c.created.desc())
                    .limit(50)
                ).mappings()
            ]
            queue = [
                dict(r)
                for r in c.execute(
                    sa.select(reports)
                    .order_by(
                        (reports.c.status == "待审核").desc(), reports.c.created.desc()
                    )
                    .limit(100)
                ).mappings()
            ]
            return dict(
                accounts=accounts,
                characters=avatars,
                logs=logs,
                events=events,
                reports=queue,
            )

    def review(self, admin, report_id, status):
        with self.engine.begin() as c:
            result = c.execute(
                reports.update()
                .where(reports.c.id == report_id, reports.c.status == "待审核")
                .values(status=status, reviewer=admin["username"], reviewed=now())
            )
            if result.rowcount != 1:
                raise HTTPException(409, "举报不存在或已处理")
            return {"status": status}

    def status(self, admin, target, disabled):
        with self.engine.begin() as c:
            person = (
                c.execute(sa.select(users).where(users.c.id == target))
                .mappings()
                .first()
            )
            if not person or target == SYSTEM_OWNER:
                raise HTTPException(404, "找不到用户")
            if person.admin:
                raise HTTPException(403, "不能修改管理员状态")
            c.execute(
                users.update().where(users.c.id == target).values(disabled=disabled)
            )
            if disabled:
                c.execute(sessions.delete().where(sessions.c.owner == target))
            c.execute(
                audit.insert().values(
                    id=uid(),
                    actor=admin["username"],
                    target=person.username,
                    event="disable" if disabled else "enable",
                    created=now(),
                )
            )
            return {"disabled": disabled}
