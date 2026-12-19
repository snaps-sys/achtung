from __future__ import annotations

import asyncio
import hashlib
import os
import tempfile
from pathlib import Path
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, UploadFile, status
from sqlalchemy import select, update

from achtung.api.deps import AppSettings, DbSession, require_callback_auth
from achtung.api.schemas import IncidentCreate, IncidentOut, Severity, VisionCallback
from achtung.db.models import IncidentRow
from achtung.integrations.coordinator import CoordinatorUnavailable, submit_job

router = APIRouter(prefix="/api/v1/incidents", tags=["incidents"])

ALLOWED_IMAGE_TYPES: dict[str, str] = {
    "image/jpeg": ".jpg",
    "image/png": ".png",
}
MAGIC_PREFIXES: dict[str, bytes] = {
    "image/jpeg": b"\xff\xd8\xff",
    "image/png": b"\x89PNG\r\n\x1a\n",
}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024


def _get_or_404(db: DbSession, incident_id: str) -> IncidentRow:
    row = db.get(IncidentRow, incident_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="incident not found")
    return row


def _write_atomic(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".upload-", suffix=dest.suffix)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_name, dest)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def _resolve_job_and_path(
    row: IncidentRow,
    upload_dir: Path,
    incident_id: str,
    digest: str,
    ext: str,
) -> tuple[str, Path, bool]:
    # returns (job_id, dest_path, should_submit); skips submit when identical photo is already tagged.
    prefix = f"{incident_id}:{digest}:attempt="
    if row.vision_job_id and row.vision_job_id.startswith(prefix):
        tail = row.vision_job_id.removeprefix(prefix)
        if tail.isdigit() and int(tail) > 0:
            current = int(tail)
            if row.vision_status == "tagged":
                dest = upload_dir / f"{incident_id}_{digest[:16]}_{current}{ext}"
                return row.vision_job_id, dest, False
            attempt = current + (row.vision_status == "failed")
            dest = upload_dir / f"{incident_id}_{digest[:16]}_{attempt}{ext}"
            return f"{prefix}{attempt}", dest, True

    # bump attempt when an earlier immutable file exists (e.g. A -> B -> A re-upload)
    # so we neither overwrite an in-flight photo nor hit Duplicate in coordinator.
    attempt = 1
    while (upload_dir / f"{incident_id}_{digest[:16]}_{attempt}{ext}").exists():
        attempt += 1
    dest = upload_dir / f"{incident_id}_{digest[:16]}_{attempt}{ext}"
    return f"{prefix}{attempt}", dest, True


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
    x_trace_id: Annotated[str | None, Header()] = None,
) -> IncidentRow:
    if (lat is None) != (lon is None):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="lat and lon must both be provided",
        )
    row = _get_or_404(db, incident_id)
    content_type = file.content_type or ""
    ext = ALLOWED_IMAGE_TYPES.get(content_type)
    if ext is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="unsupported image type; expected jpeg or png",
        )

    data = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="empty photo payload",
        )
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail="photo exceeds 10 MiB limit",
        )
    if not data.startswith(MAGIC_PREFIXES[content_type]):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="photo bytes do not match declared content type",
        )

    digest = await asyncio.to_thread(lambda: hashlib.sha256(data).hexdigest())
    # local disk avoids object-store setup, breaks horizontal replicas sharing no volume.
    upload_dir = Path(settings.upload_dir).resolve()
    job_id, dest, should_submit = _resolve_job_and_path(row, upload_dir, incident_id, digest, ext)
    if should_submit:
        await asyncio.to_thread(_write_atomic, dest, data)

    photo_path = str(dest)
    row.photo_path = photo_path
    if lat is not None and lon is not None:
        row.lat = lat
        row.lon = lon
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
            trace_id=x_trace_id or job_id,
        )
    except CoordinatorUnavailable as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    return row


@router.patch(
    "/{incident_id}/vision",
    response_model=IncidentOut,
    dependencies=[Depends(require_callback_auth)],
)
def patch_incident_vision(
    incident_id: str,
    payload: VisionCallback,
    db: DbSession,
) -> IncidentRow:
    if payload.status == "tagged":
        label = "normal" if payload.label else "hazard"
        values: dict[str, object] = {
            "vision_label": label,
            "vision_confidence": payload.confidence,
            "vision_status": "tagged",
            "vision_failure_reason": None,
        }
    else:
        label = None
        values = {
            "vision_label": None,
            "vision_confidence": None,
            "vision_status": "failed",
            "vision_failure_reason": payload.failure_reason,
        }

    # atomic conditional update prevents late callbacks from overwriting a newer job
    # or racing callbacks from silently last-writer-winning.
    res = db.execute(
        update(IncidentRow)
        .where(
            IncidentRow.id == incident_id,
            IncidentRow.vision_job_id == payload.job_id,
            IncidentRow.vision_status == "pending",
        )
        .values(**values)
    )
    if res.rowcount == 1:
        db.commit()
        row = _get_or_404(db, incident_id)
        db.refresh(row)
        return row

    db.rollback()
    row = _get_or_404(db, incident_id)
    if row.vision_job_id != payload.job_id:
        return row  # stale attempt: ack the callback without touching current state.

    if payload.status == "tagged":
        if row.vision_status == "tagged" and (
            row.vision_label == label and row.vision_confidence == payload.confidence
        ):
            return row
        detail = "vision conflict" if row.vision_status == "tagged" else "vision already failed"
    else:
        if row.vision_status == "failed" and row.vision_failure_reason == payload.failure_reason:
            return row
        detail = "vision conflict" if row.vision_status == "failed" else "vision already tagged"
    raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)
