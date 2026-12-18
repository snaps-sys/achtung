from __future__ import annotations

import asyncio
import hashlib
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import select

from achtung.api.deps import AppSettings, DbSession
from achtung.api.schemas import IncidentCreate, IncidentOut, Severity, VisionCallback
from achtung.db.models import IncidentRow
from achtung.integrations.coordinator import CoordinatorUnavailable, submit_job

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


def _photo_job_id(row: IncidentRow, incident_id: str, digest: str) -> tuple[str, bool]:
    # returns the job id to submit; submit=False when the same photo was already tagged.
    prefix = f"{incident_id}:{digest}:attempt="
    attempt = 1
    if row.vision_job_id and row.vision_job_id.startswith(prefix):
        tail = row.vision_job_id.removeprefix(prefix)
        if tail.isdigit() and int(tail) > 0:
            current = int(tail)
            if row.vision_status == "tagged":
                return row.vision_job_id, False
            attempt = current + (row.vision_status == "failed")
    return f"{prefix}{attempt}", True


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
    upload_dir = Path(settings.upload_dir).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)
    dest = upload_dir / f"{incident_id}{ext}"
    dest.write_bytes(data)
    photo_path = str(dest)

    row.photo_path = photo_path
    if lat is not None and lon is not None:
        row.lat = lat
        row.lon = lon
    job_id, should_submit = _photo_job_id(row, incident_id, hashlib.sha256(data).hexdigest())
    if should_submit:
        row.vision_job_id = job_id
        row.vision_status = "pending"
        row.vision_label = None
        row.vision_confidence = None
        row.vision_failure_reason = None
    db.commit()
    db.refresh(row)
    if not should_submit:
        return row

    try:
        await asyncio.to_thread(
            submit_job,
            settings.coordinator_addr,
            job_id,
            incident_id,
            photo_path,
        )
    except CoordinatorUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return row


@router.patch("/{incident_id}/vision", response_model=IncidentOut)
def patch_incident_vision(
    incident_id: str,
    payload: VisionCallback,
    db: DbSession,
) -> IncidentRow:
    row = _get_or_404(db, incident_id)
    if row.vision_job_id != payload.job_id:
        return row  # stale attempt: ack the callback without touching current state.

    if payload.status == "tagged":
        label = "normal" if payload.label else "hazard"
        if row.vision_status == "tagged":
            if row.vision_label == label and row.vision_confidence == payload.confidence:
                return row
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="vision conflict")
        if row.vision_status == "failed":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="vision already failed",
            )
        row.vision_job_id = payload.job_id
        row.vision_label = label
        row.vision_confidence = payload.confidence
        row.vision_status = "tagged"
        row.vision_failure_reason = None
    else:
        if row.vision_status == "failed":
            if row.vision_failure_reason == payload.failure_reason:
                return row
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="vision conflict")
        if row.vision_status == "tagged":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="vision already tagged",
            )
        row.vision_job_id = payload.job_id
        row.vision_label = None
        row.vision_confidence = None
        row.vision_status = "failed"
        row.vision_failure_reason = payload.failure_reason
    db.commit()
    db.refresh(row)
    return row
