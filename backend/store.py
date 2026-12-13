"""Account data, legacy profiles, and atomic game admissions (SQLite / PostgreSQL)."""

from hashlib import sha256
from pathlib import Path
import secrets
import time
from uuid import uuid4

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError
from argon2 import PasswordHasher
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

hasher = PasswordHasher()
lifetime = 7 * 86400


def digest(token):
    return sha256(token.encode()).hexdigest()


def uid():
    return uuid4().hex


def now():
    return int(time.time())


def visible(row):
    return {k: row[k] for k in ("id", "username", "admin", "disabled", "created")}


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

    def authenticate(self, credentials, first_profile=None):
        name = credentials.username.lower()
        token = secrets.token_urlsafe(32)
        try:
            with self.engine.begin() as c:
                if first_profile is not None:
                    account, active = uid(), uid()
                    c.execute(
                        users.insert().values(
                            id=account,
                            username=name,
                            hash=hasher.hash(credentials.password),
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
                else:
                    row = (
                        c.execute(sa.select(users).where(users.c.username == name))
                        .mappings()
                        .first()
                    )
                    if row is None or row.disabled:
                        raise HTTPException(401, "账号或密码错误，或账号已停用")
                    hasher.verify(row.hash, credentials.password)
                    account = row.id
                    active = c.scalar(
                        sa.select(characters.c.id)
                        .where(characters.c.owner == account)
                        .order_by(characters.c.created, characters.c.id)
                    )
                c.execute(sessions.delete().where(sessions.c.expires <= now()))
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

    def issue(self, auth, token, request):
        character = request.character_id or auth["active"]
        if character not in [x["character_id"] for x in auth["characters"]]:
            raise HTTPException(404, "角色不存在")
        key = secrets.token_urlsafe(32)
        with self.engine.begin() as c:
            c.execute(passes.delete().where(passes.c.expires <= now()))
            c.execute(
                passes.insert().values(
                    digest=digest(key),
                    character=character,
                    session=digest(token),
                    kind=request.kind,
                    expires=now() + 30,
                )
            )
        return dict(ticket=key, expires_in=30, v=2)

    def consume(self, ticket):
        with self.engine.begin() as c:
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
                return dict(**row, kind=grant.kind, session=grant.session)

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

    def position(self, character, x, z):
        with self.engine.begin() as c:
            c.execute(
                characters.update().where(characters.c.id == character).values(x=x, z=z)
            )

    def dashboard(self):
        with self.engine.connect() as c:
            accounts = [
                visible(r)
                for r in c.execute(
                    sa.select(users).order_by(users.c.created.desc())
                ).mappings()
            ]
            avatars = [
                dict(
                    id=r.id,
                    owner=r.owner,
                    name=Profile.model_validate_json(r.payload).name,
                )
                for r in c.execute(sa.select(characters)).mappings()
            ]
            logs = [
                dict(r)
                for r in c.execute(
                    sa.select(audit).order_by(audit.c.created.desc()).limit(50)
                ).mappings()
            ]
            return dict(accounts=accounts, characters=avatars, logs=logs)

    def status(self, admin, target, disabled):
        with self.engine.begin() as c:
            person = (
                c.execute(sa.select(users).where(users.c.id == target))
                .mappings()
                .first()
            )
            if not person:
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
