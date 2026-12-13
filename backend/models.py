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


class Input(Payload):
    type: Literal["input"]
    x: float = Field(default=0, ge=-1, le=1)
    z: float = Field(default=0, ge=-1, le=1)
    run: bool = False
    wave: bool = False


class Credentials(Payload):
    username: str = Field(pattern=r"^[a-zA-Z0-9_]{3,32}$")
    password: str = Field(min_length=8, max_length=128)


class TicketRequest(Payload):
    kind: Literal["player", "agent"]
    character_id: str | None = None


class Admission(Payload):
    type: Literal["join"]
    v: Literal[2]
    ticket: str = Field(min_length=30, max_length=128)


class StatusChange(Payload):
    disabled: bool
