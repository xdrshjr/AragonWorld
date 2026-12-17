"""Shared HTTP and WebSocket payloads."""

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Color = Annotated[str, StringConstraints(pattern=r"^[a-fA-F0-9]{6}$")]
Name = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, min_length=1, max_length=16, pattern=r"^[^\p{C}\r\n]+$"
    ),
]
Preset = Literal["Leo", "Mia", "Kai", "Mochi", "Coco", "Pip"]


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Style(Payload):
    head: int = Field(ge=0, le=3)
    hair: int = Field(ge=-1, le=5)
    eyes: int = Field(ge=0, le=2)
    mouth: int = Field(ge=0, le=2)
    top: int = Field(ge=0, le=5)
    bottom: int = Field(ge=0, le=3)
    shoe: int = Field(ge=0, le=2)
    extra: int = Field(ge=-1, le=4)
    skin: Color
    hairColor: Color
    cloth: Color


class Profile(Payload):
    name: Name
    id: Preset
    style: Style

    @model_validator(mode="after")
    def matching_head(self):
        expected = {"Mochi": 1, "Coco": 2, "Pip": 3}.get(self.id, 0)
        if self.style.head != expected or (expected and self.style.hair != -1):
            raise ValueError("Invalid head or hair for the selected character")
        return self


class Join(Payload):
    type: Literal["join"]
    kind: Literal["player", "agent"]
    name: Name
    id: Preset
    style: Style | None = None
    room: str | None = Field(default=None, max_length=32)


class Input(Payload):
    type: Literal["input"]
    x: float = Field(default=0, ge=-1, le=1)
    z: float = Field(default=0, ge=-1, le=1)
    run: bool = False
    wave: bool = False


class Credentials(Payload):
    username: str = Field(pattern=r"^[a-zA-Z0-9_]{3,32}$")
    password: str = Field(min_length=8, max_length=128)


NAME_MAX = 16


class Registration(Credentials):
    """注册请求：在账号密码之外允许用户自行填写首个角色的显示名。"""

    character_name: Name | None = None


class TicketRequest(Payload):
    kind: Literal["player", "agent"]
    character_id: str | None = None
    room: str | None = Field(default=None, max_length=32)
    spectate: bool = False


class QueueRequest(Payload):
    room: str | None = Field(default=None, max_length=32)


class Admission(Payload):
    type: Literal["join"]
    v: Literal[2]
    ticket: str = Field(min_length=30, max_length=128)
    attach: bool = False
    spectate: bool = False
    room: str | None = Field(default=None, max_length=32)


class Command(Payload):
    type: Literal[
        "navigate",
        "meet",
        "delegate",
        "interact",
        "say",
        "cancel",
        "takeover",
        "handoff",
        "allow",
        "emote",
        "think",
        "talk",
        "counter",
    ]
    npc: str | None = Field(default=None, max_length=20)
    choice: Literal["coffee", "mail"] | None = None
    place: str | None = Field(default=None, max_length=32)
    partner: str | None = Field(default=None, max_length=32)
    x: float | None = None
    z: float | None = None
    text: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True,
                min_length=1,
                max_length=80,
                pattern=r"^[^\p{Cc}\r\n]+$",
            ),
        ]
        | None
    ) = None
    request: str | None = Field(default=None, min_length=1, max_length=64)
    task: str | None = Field(default=None, min_length=1, max_length=64)


class StatusChange(Payload):
    disabled: bool


class HomeCommand(Payload):
    type: Literal["home"]
    action: Literal[
        "go", "enter", "exit", "invite", "dismiss", "move", "stow", "ride", "park"
    ]
    target: (
        Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | Preset | None
    ) = None
    item: str | None = Field(default=None, max_length=20)
    x: float | None = Field(default=None, ge=-5, le=5, multiple_of=0.5)
    z: float | None = Field(default=None, ge=-4, le=4, multiple_of=0.5)
    turn: int = Field(default=0, ge=0, le=3)
    revision: int | None = Field(default=None, ge=0)
    request: str | None = Field(default=None, min_length=1, max_length=64)


class EconomyCommand(Payload):
    type: Literal["economy"]
    action: Literal[
        "start",
        "pickup",
        "deliver",
        "cancel",
        "buy",
        "use",
        "offer",
        "withdraw",
        "accept",
    ]
    request: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    ref: str | None = Field(default=None, pattern=r"^[0-9a-f]{32}$")
    target: (
        Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | Preset | None
    ) = None
    item: str | None = Field(default=None, max_length=24)
    quantity: int = Field(default=1, ge=1, le=10)
    price: int | None = Field(default=None, ge=1, le=99)


class SocialCommand(Payload):
    type: Literal["social"]
    action: Literal[
        "request",
        "accept",
        "decline",
        "remove",
        "block",
        "unblock",
        "message",
        "open",
        "close",
        "report",
        "invite",
        "join",
        "reject",
        "leave",
        "commission",
    ]
    target: (
        Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{32}$")] | Preset | None
    ) = None
    text: (
        Annotated[
            str,
            StringConstraints(
                strip_whitespace=True,
                min_length=1,
                max_length=160,
                pattern=r"^[^\p{C}]+$",
            ),
        ]
        | None
    ) = None
    place: str | None = Field(default=None, max_length=32)
    request: str | None = Field(default=None, min_length=1, max_length=64)


class ReportDecision(Payload):
    status: Literal["已处理", "未采纳"]
