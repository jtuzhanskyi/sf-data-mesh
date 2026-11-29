"""Pydantic model of a data-product contract (YAML under contracts/<domain>/)."""
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Sla(_Strict):
    freshness_hours: int = Field(gt=0)


class Column(_Strict):
    name: str = Field(pattern=r"^[A-Z_][A-Z0-9_]*$")
    type: str
    nullable: bool
    pii: Literal["NONE", "IDENTIFIER", "CONTACT"] = "NONE"


class QualityRule(_Strict):
    metric: Literal["NULL_COUNT", "DUPLICATE_COUNT", "FRESHNESS", "ROW_COUNT", "NEGATIVE_REVENUE_COUNT",
                    "INVALID_SIGNAL_COUNT", "INVALID_CONFIDENCE_COUNT"]
    column: str | None = None
    columns: list[str] | None = None
    max: int | None = None
    min: int | None = None
    max_seconds: int | None = None
    custom: bool = False

    def referenced_columns(self) -> list[str]:
        return ([self.column] if self.column else []) + (self.columns or [])


class Contract(_Strict):
    apiVersion: Literal["v1"]
    kind: Literal["DataProduct"]
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    domain: Literal["SALES", "CUSTOMER", "MARKETING", "MARKET_INTEL"]
    owner: str = Field(pattern=r"^[a-z][a-z0-9-]*$")
    version: str = Field(pattern=r"^\d+\.\d+\.\d+$")
    description: str
    object: str = Field(pattern=r"^[A-Z_]+\.[A-Z_]+\.[A-Z_]+$")
    backing_table: str | None = Field(default=None, pattern=r"^[A-Z_]+\.[A-Z_]+\.[A-Z_]+$")
    sla: Sla
    tier: Literal["GOLD", "SILVER", "BRONZE"]
    columns: list[Column] = Field(min_length=1)
    quality: list[QualityRule] = []
    consumers: list[str] = []


def load(path: Path) -> Contract:
    return Contract.model_validate(yaml.safe_load(Path(path).read_text()))
