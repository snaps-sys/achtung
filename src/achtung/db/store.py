from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from achtung.core.models import DisasterReport, Resource
from achtung.db.models import ReportRow, ResourceRow

DEFAULT_MOCK_PATH = Path(__file__).resolve().parents[1] / "data" / "kfs_mock.json"


def _utc(dt: datetime) -> datetime:
    # sqlite drops tzinfo on read, breaking utc subtraction later.
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


class SqlStore:
    # shortcut: full table read per request, add sql filtering past 10k rows.
    def __init__(self, db: Session) -> None:
        self._db = db
        self._reports: list[DisasterReport] | None = None
        self._resources: list[Resource] | None = None

    @property
    def reports(self) -> list[DisasterReport]:
        if self._reports is None:
            rows = self._db.scalars(select(ReportRow)).all()
            self._reports = [
                DisasterReport(
                    id=r.id,
                    source=r.source,
                    text=r.text,
                    kind=r.kind,
                    lat=r.lat,
                    lon=r.lon,
                    hours_ago=r.hours_ago,
                    observed_at=_utc(r.observed_at),
                    trust=r.trust,
                    verified=r.verified,
                )
                for r in rows
            ]
        return self._reports

    @property
    def resources(self) -> list[Resource]:
        if self._resources is None:
            rows = self._db.scalars(select(ResourceRow)).all()
            self._resources = [
                Resource(
                    id=r.id,
                    kind=r.kind,
                    name=r.name,
                    lat=r.lat,
                    lon=r.lon,
                    capacity=r.capacity,
                    source=r.source,
                    trust=r.trust,
                    verified=r.verified,
                )
                for r in rows
            ]
        return self._resources


def upsert_reports(db: Session, reports: list[DisasterReport]) -> int:
    # merge by pk so unverified rumors already in db are never wiped.
    if not reports:
        return 0
    for r in reports:
        db.merge(
            ReportRow(
                id=r.id,
                source=r.source,
                text=r.text,
                kind=r.kind,
                lat=r.lat,
                lon=r.lon,
                hours_ago=r.hours_ago,
                observed_at=_utc(r.observed_at),
                trust=r.trust,
                verified=r.verified,
            )
        )
    db.commit()
    return len(reports)


def seed_mock_data(db: Session, mock_path: Path | None = None) -> tuple[int, int]:
    # TODO(real-data, #14-#17, #29): replace kfs_mock.json with osm pois
    # and cached reliefweb, gdacs, and usgs snapshots.
    raw = json.loads((mock_path or DEFAULT_MOCK_PATH).read_text(encoding="utf-8"))
    now = datetime.now(UTC)
    reports_added = 0
    resources_added = 0

    if (db.scalar(select(func.count()).select_from(ReportRow)) or 0) == 0:
        for r in raw.get("reports", []):
            hours = float(r["hours_ago"])
            db.add(
                ReportRow(
                    id=r["id"],
                    source=r["source"],
                    text=r["text"],
                    kind=r["kind"],
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                    hours_ago=hours,
                    observed_at=now - timedelta(hours=hours),
                    trust=float(r.get("trust", 0.5)),
                    verified=bool(r.get("verified", False)),
                )
            )
            reports_added += 1

    if (db.scalar(select(func.count()).select_from(ResourceRow)) or 0) == 0:
        for r in raw.get("resources", []):
            db.add(
                ResourceRow(
                    id=r["id"],
                    kind=r["kind"],
                    name=r["name"],
                    lat=float(r["lat"]),
                    lon=float(r["lon"]),
                    capacity=int(r.get("capacity", 0)),
                    source=r.get("source", "unknown"),
                    trust=float(r.get("trust", 0.5)),
                    verified=bool(r.get("verified", False)),
                )
            )
            resources_added += 1

    if reports_added or resources_added:
        db.commit()
    return reports_added, resources_added
