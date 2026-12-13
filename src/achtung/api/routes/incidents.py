from __future__ import annotations

from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select

from achtung.api.deps import AppSettings, DbSession
from achtung.api.schemas import IncidentCreate, IncidentOut, Severity, VisionTagUpdate
from achtung.db.models import IncidentRow

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
    "image/webp": ".webp",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _get_or_404(db: DbSession, incident_id: str) -> IncidentRow:
    row = db.get(IncidentRow, incident_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="incident not found")
    return row


@router.post("", response_model=IncidentOut, status_code=status.HTTP_201_CREATED)
def post_incident(payload: IncidentCreate, db: DbSession) -> IncidentRow:
    row = IncidentRow(
        id=f"inc-{uuid4().hex[:12]}",
        incident_type=payload.type,
        severity=payload.severity,
        location=payload.location,
        description=payload.description,
        lat=payload.lat,
        lon=payload.lon,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


@router.get("", response_model=list[IncidentOut])
def get_incidents(
    db: DbSession,
    incident_type: Annotated[str | None, Query()] = None,
    severity: Annotated[Severity | None, Query()] = None,
    vision_status: Annotated[str | None, Query()] = None,
) -> list[IncidentRow]:
    stmt = select(IncidentRow).order_by(IncidentRow.created_at.desc())
    if incident_type is not None:
        stmt = stmt.where(IncidentRow.incident_type == incident_type)
    if severity is not None:
        stmt = stmt.where(IncidentRow.severity == severity)
    if vision_status is not None:
        stmt = stmt.where(IncidentRow.vision_status == vision_status)
    return list(db.scalars(stmt).all())


@router.get("/{incident_id}", response_model=IncidentOut)
def get_incident_by_id(incident_id: str, db: DbSession) -> IncidentRow:
    return _get_or_404(db, incident_id)


@router.post("/{incident_id}/photo", response_model=IncidentOut)
async def upload_incident_photo(
    incident_id: str,
    file: Annotated[UploadFile, File(...)],
    db: DbSession,
    settings: AppSettings,
    lat: Annotated[float | None, Form(ge=-90.0, le=90.0)] = None,
    lon: Annotated[float | None, Form(ge=-180.0, le=180.0)] = None,
) -> IncidentRow:
    if (lat is None) != (lon is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="lat and lon must both be provided",
        )
    row = _get_or_404(db, incident_id)
    ext = ALLOWED_IMAGE_TYPES.get(file.content_type or "")
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported image type; expected jpeg, png, or webp",
        )

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="photo exceeds 10 MiB limit",
        )

    # local disk avoids object-store setup, breaks horizontal replicas sharing no volume.
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    dest = Path(settings.upload_dir) / f"{incident_id}{ext}"
    dest.write_bytes(data)

    # TODO(dl-split): dispatch photo to raft-core split worker (DEC-002/DEC-006),
    # using fault-aware cut cost p_fail * (C_broker + D_{k-1} / B) over li et al. 2020.
    row.photo_path = str(dest)
    if lat is not None and lon is not None:
        row.lat = lat
        row.lon = lon
    db.commit()
    db.refresh(row)
    return row


@router.patch("/{incident_id}/vision", response_model=IncidentOut)
def patch_incident_vision(
    incident_id: str,
    payload: VisionTagUpdate,
    db: DbSession,
) -> IncidentRow:
    row = _get_or_404(db, incident_id)
    # TODO(novelty-routing): write high-confidence hazard tags as ttl edge penalties
    # in the road graph; surface low-confidence tags as route warnings without blocking.
    row.vision_label = payload.vision_label
    row.vision_confidence = payload.vision_confidence
    row.vision_status = "tagged"
    db.commit()
    db.refresh(row)
    return row
