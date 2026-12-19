from __future__ import annotations

import atexit
import threading

import grpc

from achtung.integrations import coordinator_pb2, coordinator_pb2_grpc

_CHANNELS: dict[str, grpc.Channel] = {}
_CHANNELS_LOCK = threading.Lock()


class CoordinatorUnavailable(RuntimeError):
    pass


def _close_channels() -> None:
    with _CHANNELS_LOCK:
        for ch in _CHANNELS.values():
            ch.close()
        _CHANNELS.clear()


atexit.register(_close_channels)


def _get_channel(addr: str) -> grpc.Channel:
    with _CHANNELS_LOCK:
        ch = _CHANNELS.get(addr)
        if ch is None:
            ch = grpc.insecure_channel(addr)
            _CHANNELS[addr] = ch
        return ch


def _dialable_hint(hint: str) -> str | None:
    host, sep, port = hint.rpartition(":")
    if not sep or not host or not port.isdigit() or not 0 < int(port) < 65536:
        return None
    if host.startswith("[") or host.endswith("]"):
        if not (host.startswith("[") and host.endswith("]") and len(host) > 2):
            return None
    elif ":" in host:
        return None
    return hint


def _submit(
    addr: str,
    request: coordinator_pb2.SubmitJobRequest,  # ty: ignore[missing-attribute]
    timeout: float,
) -> str | None:
    # accepted -> None, rejected -> leader_hint
    try:
        response = coordinator_pb2_grpc.CoordinatorStub(_get_channel(addr)).SubmitJob(
            request, timeout=timeout
        )
    except grpc.RpcError as exc:
        raise CoordinatorUnavailable(
            f"coordinator {addr}: {exc.code().name}"  # ty: ignore[missing-attribute]
        ) from exc
    return None if response.accepted else response.leader_hint


def submit_job(
    addr: str,
    job_id: str,
    incident_id: str,
    photo_path: str,
    *,
    trace_id: str = "",
    timeout: float = 5.0,
) -> None:
    """Submit one job to the leader; follow one dialable leader hint."""
    request = coordinator_pb2.SubmitJobRequest(  # ty: ignore[missing-attribute]
        job_id=job_id,
        incident_id=incident_id,
        photo_path=photo_path,
        trace_id=trace_id,
    )
    hint = _submit(addr, request, timeout)
    if hint is None:
        return
    # shortcut: one hint retry only; a racing election can still return 503.
    target = _dialable_hint(hint)
    if target is not None and target != addr and _submit(target, request, timeout) is None:
        return
    raise CoordinatorUnavailable("coordinator did not accept job")


def get_job(
    addr: str,
    job_id: str,
    *,
    timeout: float = 5.0,
) -> coordinator_pb2.GetJobResponse:  # ty: ignore[missing-attribute]
    """Query one job's status from the coordinator."""
    request = coordinator_pb2.GetJobRequest(job_id=job_id)  # ty: ignore[missing-attribute]
    try:
        return coordinator_pb2_grpc.CoordinatorStub(_get_channel(addr)).GetJob(
            request, timeout=timeout
        )
    except grpc.RpcError as exc:
        raise CoordinatorUnavailable(
            f"coordinator {addr}: {exc.code().name}"  # ty: ignore[missing-attribute]
        ) from exc
