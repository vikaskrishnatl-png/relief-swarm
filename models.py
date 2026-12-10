"""Validated request schemas: every external input is checked before reaching agents."""
from enum import Enum

from pydantic import BaseModel, Field, field_validator

from .agents import ITEMS, NODES


class Priority(str, Enum):
    critical = "critical"
    high = "high"
    normal = "normal"


def _known(value: str, allowed: frozenset[str], kind: str) -> str:
    if value not in allowed:
        raise ValueError(f"unknown {kind}")
    return value


class WeatherUpdate(BaseModel):
    node: str = Field(max_length=40)
    rainfall_mm: float = Field(ge=0, le=1000)

    @field_validator("node")
    @classmethod
    def node_known(cls, v: str) -> str:
        return _known(v, NODES, "zone")


class ReliefRequest(BaseModel):
    destination: str = Field(max_length=40)
    item: str = Field(max_length=20)
    quantity: int = Field(gt=0, le=10_000)
    priority: Priority = Priority.normal

    @field_validator("destination")
    @classmethod
    def destination_known(cls, v: str) -> str:
        return _known(v, NODES, "zone")

    @field_validator("item")
    @classmethod
    def item_known(cls, v: str) -> str:
        return _known(v, ITEMS, "item")
