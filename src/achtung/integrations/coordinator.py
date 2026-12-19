from __future__ import annotations

import threading

import grpc

from achtung.integrations import coordinator_pb2, coordinator_pb2_grpc

_channels: dict[str, grpc.Channel] = {}
_channels_lock = threading.Lock()


class CoordinatorUnavailable(RuntimeError):
    pass


def _get_channel(addr: str) -> grpc.Channel:
    with _channels_lock:
        channel = _channels.get(addr)
        if channel is None:
            channel = grpc.insecure_channel(addr)
            _channels[addr] = channel
        return channel


def _dialable_hint(hint: str) -> str | None:
    host, sep, port = hint.rpartition(":")
    if not sep or not host or not port.isdigit() or not 0 < int(port) < 65536:
        return None
    if host.startswith("[") != host.endswith("]"):
        return None
    if ":" in host and not (host.startswith("[") and host.endswith("]")):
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


def get_job(
    addr: str,
    job_id: str,
    *,
    timeout: float = 5.0,
) -> coordinator_pb2.GetJobResponse:  # ty: ignore[missing-attribute]
    request = coordinator_pb2.GetJobRequest(job_id=job_id)  # ty: ignore[missing-attribute]
    try:
        return coordinator_pb2_grpc.CoordinatorStub(_get_channel(addr)).GetJob(
            request, timeout=timeout
        )
    except grpc.RpcError as exc:
        raise CoordinatorUnavailable(
            f"coordinator {addr}: {exc.code().name}"  # ty: ignore[missing-attribute]
        ) from exc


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
