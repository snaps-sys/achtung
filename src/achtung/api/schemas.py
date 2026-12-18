from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from achtung.core.models import Need

type VisionStatus = Literal["tagged", "failed"]
type Severity = Literal["low", "medium", "high", "critical"]
type ResourceKind = Literal["food", "water", "shelter", "medical"]
type RouteAlgo = Literal["astar", "dijkstra"]


class IncidentCreate(BaseModel):
    type: str = Field(min_length=1, max_length=64)
    severity: Severity
    location: str = Field(min_length=1, max_length=256)
    description: str = ""
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lon: float | None = Field(default=None, ge=-180.0, le=180.0)


class VisionCallback(BaseModel):
    job_id: str = Field(min_length=1)
    status: VisionStatus
    label: bool | None = None
    confidence: int | None = Field(default=None, ge=1, le=100)
    failure_reason: str | None = None

    @model_validator(mode="after")
    def check_fields(self) -> Self:
        if self.status == "tagged" and (self.label is None or self.confidence is None):
            raise ValueError("tagged requires label and confidence")
        if self.status == "failed" and not (self.failure_reason and self.failure_reason.strip()):
            raise ValueError("failed requires failure_reason")
        return self


class IncidentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    type: str = Field(validation_alias="incident_type")
    severity: str
    description: str
    location: str
    lat: float | None
    lon: float | None
    photo_path: str | None
    vision_job_id: str | None
    vision_label: str | None
    vision_confidence: int | None
    vision_status: str
    vision_failure_reason: str | None
    verified: bool
    created_at: datetime
    updated_at: datetime


class ReportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    source: str
    text: str
    kind: str
    lat: float
    lon: float
    hours_ago: float
    observed_at: datetime
    trust: float
    verified: bool


class ReportListOut(BaseModel):
    confirmed: list[ReportOut]
    unverified: list[ReportOut]
    total: int


class SyncReportsOut(BaseModel):
    collected: int
    confirmed: int
    unverified: int
    offline: bool


class ResourceCreate(BaseModel):
    kind: ResourceKind
    name: str = Field(min_length=1, max_length=256)
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    capacity: int = Field(default=0, ge=0)
    source: str = Field(default="manual", min_length=1, max_length=256)
    trust: float = Field(default=0.5, ge=0.0, le=1.0)
    verified: bool = False


class ResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    name: str
    lat: float
    lon: float
    capacity: int
    source: str
    trust: float
    verified: bool


class RankedResourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    resource: ResourceOut
    score: float
    distance_km: float
    verified: bool


class RouteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    nodes: list[str]
    distance_km: float
    algo: str
    expanded: int


class PipelineOut(BaseModel):
    need: Need
    collected: int
    confirmed: list[ReportOut]
    unverified: list[ReportOut]
    ranked: list[RankedResourceOut]
    route: RouteOut | None


class HealthOut(BaseModel):
    status: Literal["ok", "degraded"]
    database: bool
    plugins: dict[str, bool]
