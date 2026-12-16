"""Stateful test harnesses for background jobs: PostgREST/RPC/RLS mock, fake Redis, and live local Redis helper."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
from typing import Any
from urllib.parse import parse_qs, urlsplit
import uuid

import httpx

from app.core.errors import QueueServiceUnavailableError
from app.jobs.dispatcher import WORKER_ENTRYPOINT
from app.jobs.lifecycle import compute_retry_schedule
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY
from tests.storage_fixtures import TEST_SECRET_KEY, MockRoomStorageSupabaseBackend

_SECRET_PAYLOAD_KEY_RE = re.compile(
    r'"(access_token|refresh_token|signed_url|signedurl|supabase_secret_key|service_role|redis_password|password)"\s*:',
    flags=re.IGNORECASE,
)


def _strip_eq(raw: str | None) -> str | None:
    if not raw:
        return None
    return raw[3:] if raw.startswith("eq.") else raw


def _serialize_job_row(row: dict[str, Any]) -> dict[str, Any]:
    """Matches PostgreSQL `_serialize_background_job_row`: omits payload and lease_token."""
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "project_id": row["project_id"],
        "room_id": row["room_id"],
        "job_type": row["job_type"],
        "status": row["status"],
        "progress": row["progress"],
        "attempt_count": row["attempt_count"],
        "max_retries": row["max_retries"],
        "cancel_requested": row["cancel_requested"],
        "error_code": row["error_code"],
        "enqueue_state": row["enqueue_state"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "started_at": row["started_at"],
        "completed_at": row["completed_at"],
    }


class MockJobsSupabaseBackend(MockRoomStorageSupabaseBackend):
    """Extends Storage/Room/Project mock with background_jobs RLS and all 10 service_role RPCs."""

    def __init__(self, keypair: Any) -> None:
        super().__init__(keypair)
        self.background_jobs: dict[str, dict[str, Any]] = {}
        self.force_db_unavailable = False
        self.rpc_call_log: list[str] = []
        self._lock = threading.RLock()

    def seed_job(
        self,
        *,
        user_id: str,
        job_type: str = "diagnostic_echo",
        project_id: str | None = None,
        room_id: str | None = None,
        status: str = "queued",
        progress: int | None = None,
        attempt_count: int = 0,
        max_retries: int = 3,
        enqueue_state: str = "enqueued",
        cancel_requested: bool = False,
        error_code: str | None = None,
        idempotency_key: str | None = None,
        request_fingerprint: str = "seed-fingerprint",
        payload: dict[str, Any] | None = None,
        lease_token: str | None = None,
        lease_expires_at: datetime | None = None,
        created_at: datetime | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            jid = str(uuid.uuid4())
            now = created_at or datetime.now(tz=UTC)
            now_iso = now.isoformat()
            row: dict[str, Any] = {
                "id": jid,
                "user_id": user_id,
                "project_id": project_id,
                "room_id": room_id,
                "job_type": job_type,
                "status": status,
                "progress": progress,
                "attempt_count": attempt_count,
                "max_retries": max_retries,
                "idempotency_key": idempotency_key,
                "request_fingerprint": request_fingerprint,
                "payload": payload if payload is not None else {"message": "seed", "iterations": 1},
                "result_summary": None,
                "error_code": error_code,
                "enqueue_state": enqueue_state,
                "lease_token": lease_token,
                "lease_expires_at": lease_expires_at.isoformat() if lease_expires_at else None,
                "cancel_requested": cancel_requested,
                "cancel_requested_at": now_iso if cancel_requested else None,
                "next_retry_at": None,
                "started_at": now_iso if status in ("running", "succeeded", "failed") else None,
                "completed_at": now_iso if status in ("succeeded", "failed", "cancelled") else None,
                "created_at": now_iso,
                "updated_at": now_iso,
            }
            self.background_jobs[jid] = row
            return dict(row)

    def force_expire_lease(self, job_id: str, *, seconds_ago: int = 30) -> None:
        with self._lock:
            row = self.background_jobs[job_id]
            expired = datetime.now(tz=UTC) - timedelta(seconds=seconds_ago)
            row["lease_expires_at"] = expired.isoformat()

    def age_created_at(self, job_id: str, *, seconds_ago: int = 120) -> None:
        with self._lock:
            row = self.background_jobs[job_id]
            past = datetime.now(tz=UTC) - timedelta(seconds=seconds_ago)
            row["created_at"] = past.isoformat()

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/jwks.json"):
            return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

        if self.force_timeout:
            raise httpx.ReadTimeout("Simulated DB timeout", request=request)

        if self.force_db_unavailable and not path.endswith("/.well-known/jwks.json"):
            return httpx.Response(503, json={"code": "XX000", "message": "Database unavailable"})

        # Readiness query against interior_styles using publishable key
        if path.endswith("/rest/v1/interior_styles") and request.method.upper() == "GET":
            if request.headers.get("apikey") in (TEST_PUBLISHABLE_KEY, TEST_SECRET_KEY):
                return httpx.Response(200, json=[{"id": "11111111-1111-4111-8111-111111111111"}])

        # Background jobs PostgREST table access (SELECT-only RLS for authenticated users)
        if path.endswith("/rest/v1/background_jobs"):
            return await self._handle_background_jobs_table(request)

        # Service-role-only background_jobs RPCs
        rpc_handlers = {
            "/rest/v1/rpc/create_or_get_background_job": self._rpc_create_or_get,
            "/rest/v1/rpc/mark_background_job_dispatched": self._rpc_mark_dispatched,
            "/rest/v1/rpc/mark_background_job_dispatch_failed": self._rpc_mark_dispatch_failed,
            "/rest/v1/rpc/request_cancel_background_job": self._rpc_request_cancel,
            "/rest/v1/rpc/claim_background_job_attempt": self._rpc_claim_attempt,
            "/rest/v1/rpc/update_background_job_progress": self._rpc_update_progress,
            "/rest/v1/rpc/complete_background_job_attempt": self._rpc_complete_attempt,
            "/rest/v1/rpc/acknowledge_background_job_cancelled": self._rpc_acknowledge_cancelled,
            "/rest/v1/rpc/fail_or_retry_background_job": self._rpc_fail_or_retry,
            "/rest/v1/rpc/recover_stale_background_jobs": self._rpc_recover_stale,
        }
        for suffix, handler in rpc_handlers.items():
            if path.endswith(suffix):
                rpc_name = suffix.rsplit("/", 1)[-1]
                self.rpc_call_log.append(rpc_name)
                if not self._is_admin_secret_request(request):
                    return httpx.Response(
                        403,
                        json={"code": "42501", "message": f"permission denied for function {rpc_name}"},
                    )
                if self.force_cas_rpc_fail:
                    return httpx.Response(500, json={"code": "XX000", "message": "Forced RPC failure"})
                body = json.loads(request.content.decode("utf-8")) if request.content else {}
                with self._lock:
                    return handler(body)

        return await super().handle_request(request)

    async def _handle_background_jobs_table(self, request: httpx.Request) -> httpx.Response:
        is_admin = self._is_admin_secret_request(request)
        caller_uid = self._caller_uid(request)
        if not is_admin and (not caller_uid or request.headers.get("apikey") != TEST_PUBLISHABLE_KEY):
            return httpx.Response(401, json={"code": "PGRST301", "message": "JWT invalid"})

        method = request.method.upper()
        if method != "GET":
            return httpx.Response(
                403,
                json={
                    "code": "42501",
                    "message": "Direct client mutations to background_jobs are forbidden.",
                },
            )

        params = parse_qs(urlsplit(str(request.url)).query, keep_blank_values=True)
        id_eq = _strip_eq((params.get("id") or [None])[0])
        uid_eq = _strip_eq((params.get("user_id") or [None])[0])

        with self._lock:
            rows = list(self.background_jobs.values())
            if not is_admin:
                rows = [r for r in rows if r["user_id"] == caller_uid]
            if id_eq is not None:
                rows = [r for r in rows if r["id"] == id_eq]
            if uid_eq is not None:
                rows = [r for r in rows if r["user_id"] == uid_eq]
            projected = [_serialize_job_row(r) for r in rows]

        accept = request.headers.get("accept", "")
        if "vnd.pgrst.object+json" in accept:
            if not projected:
                return httpx.Response(406, json={"code": "PGRST116", "message": "0 rows"})
            return httpx.Response(200, json=projected[0])
        return httpx.Response(200, json=projected)

    def _rpc_create_or_get(self, body: dict[str, Any]) -> httpx.Response:
        uid = body.get("p_user_id")
        jtype = body.get("p_job_type")
        pid = body.get("p_project_id")
        rid = body.get("p_room_id")
        max_retries = int(body.get("p_max_retries") if body.get("p_max_retries") is not None else 3)
        idem = body.get("p_idempotency_key")
        fp = body.get("p_request_fingerprint")
        payload = body.get("p_payload") or {}
        max_pending = int(body.get("p_max_pending_per_user") or 5)

        if not uid or not jtype:
            return httpx.Response(200, json={"outcome": "invalid_argument", "job": None})

        if _SECRET_PAYLOAD_KEY_RE.search(json.dumps(payload)):
            return httpx.Response(
                400,
                json={"code": "23514", "message": "Sensitive credentials must not be persisted."},
            )

        if pid is not None:
            proj = self.projects.get(pid)
            if proj is None or proj["user_id"] != uid:
                return httpx.Response(200, json={"outcome": "project_not_found", "job": None})
            if proj["status"] == "archived":
                return httpx.Response(200, json={"outcome": "project_archived", "job": None})
            if rid is not None:
                room = self.rooms.get(rid)
                if room is None or room["project_id"] != pid:
                    return httpx.Response(200, json={"outcome": "room_not_found", "job": None})
        elif rid is not None:
            return httpx.Response(200, json={"outcome": "invalid_argument", "job": None})

        if idem is not None:
            for existing in self.background_jobs.values():
                if (
                    existing["user_id"] == uid
                    and existing["job_type"] == jtype
                    and existing["idempotency_key"] == idem
                ):
                    if existing["request_fingerprint"] != fp:
                        return httpx.Response(200, json={"outcome": "idempotency_conflict", "job": None})
                    return httpx.Response(
                        200, json={"outcome": "existing", "job": _serialize_job_row(existing)}
                    )

        pending_count = sum(
            1
            for r in self.background_jobs.values()
            if r["user_id"] == uid and r["status"] in ("queued", "running", "retrying")
        )
        if pending_count >= max_pending:
            return httpx.Response(200, json={"outcome": "limit_exceeded", "job": None})

        row = self.seed_job(
            user_id=uid,
            job_type=jtype,
            project_id=pid,
            room_id=rid,
            status="queued",
            max_retries=max_retries,
            enqueue_state="pending_enqueue",
            idempotency_key=idem,
            request_fingerprint=fp or "",
            payload=payload,
        )
        return httpx.Response(200, json={"outcome": "created", "job": _serialize_job_row(row)})

    def _rpc_mark_dispatched(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        row = self.background_jobs.get(jid or "")
        if row is None:
            return httpx.Response(200, json={"outcome": "not_found", "job": None})
        if row["enqueue_state"] in ("pending_enqueue", "dispatch_failed"):
            row["enqueue_state"] = "enqueued"
            row["updated_at"] = self._next_timestamp()
        return httpx.Response(200, json={"outcome": "updated", "job": _serialize_job_row(row)})

    def _rpc_mark_dispatch_failed(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        err = str(body.get("p_error_code") or "queue_dispatch_failed")
        row = self.background_jobs.get(jid or "")
        if row is None:
            return httpx.Response(200, json={"outcome": "not_found", "job": None})
        if row["status"] == "queued" and row["enqueue_state"] == "pending_enqueue":
            now = self._next_timestamp()
            row["enqueue_state"] = "dispatch_failed"
            row["status"] = "failed"
            row["error_code"] = err[:80]
            row["completed_at"] = now
            row["updated_at"] = now
            return httpx.Response(
                200, json={"outcome": "dispatch_failed", "job": _serialize_job_row(row)}
            )
        return httpx.Response(200, json={"outcome": "noop", "job": _serialize_job_row(row)})

    def _rpc_request_cancel(self, body: dict[str, Any]) -> httpx.Response:
        uid = body.get("p_user_id")
        jid = body.get("p_job_id")
        row = self.background_jobs.get(jid or "")
        if row is None or row["user_id"] != uid:
            return httpx.Response(200, json={"outcome": "not_found", "job": None})
        if row["status"] == "cancelled":
            return httpx.Response(
                200, json={"outcome": "already_cancelled", "job": _serialize_job_row(row)}
            )
        if row["status"] in ("succeeded", "failed"):
            return httpx.Response(
                200, json={"outcome": "terminal_conflict", "job": _serialize_job_row(row)}
            )
        now = self._next_timestamp()
        if row["status"] in ("queued", "retrying"):
            row["status"] = "cancelled"
            row["cancel_requested"] = True
            row["cancel_requested_at"] = row["cancel_requested_at"] or now
            row["completed_at"] = now
            row["lease_token"] = None
            row["lease_expires_at"] = None
            row["next_retry_at"] = None
            row["updated_at"] = now
            return httpx.Response(200, json={"outcome": "cancelled", "job": _serialize_job_row(row)})
        row["cancel_requested"] = True
        row["cancel_requested_at"] = row["cancel_requested_at"] or now
        row["updated_at"] = now
        return httpx.Response(
            200, json={"outcome": "cancel_requested", "job": _serialize_job_row(row)}
        )

    def _rpc_claim_attempt(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        lease_seconds = max(int(body.get("p_lease_seconds") or 360), 15)
        row = self.background_jobs.get(jid or "")
        if row is None:
            return httpx.Response(
                200, json={"outcome": "not_found", "lease_token": None, "job": None, "payload": None}
            )
        if row["status"] in ("succeeded", "failed", "cancelled"):
            return httpx.Response(
                200,
                json={
                    "outcome": "skipped_terminal",
                    "lease_token": None,
                    "job": _serialize_job_row(row),
                    "payload": None,
                },
            )
        if row["cancel_requested"]:
            now = self._next_timestamp()
            row["status"] = "cancelled"
            row["completed_at"] = now
            row["lease_token"] = None
            row["lease_expires_at"] = None
            row["updated_at"] = now
            return httpx.Response(
                200,
                json={
                    "outcome": "skipped_cancelled",
                    "lease_token": None,
                    "job": _serialize_job_row(row),
                    "payload": None,
                },
            )
        if row["status"] == "running" and row["lease_expires_at"]:
            exp = datetime.fromisoformat(row["lease_expires_at"])
            if exp > datetime.now(tz=UTC):
                return httpx.Response(
                    200,
                    json={
                        "outcome": "skipped_already_running",
                        "lease_token": None,
                        "job": _serialize_job_row(row),
                        "payload": None,
                    },
                )
        if row["project_id"] is not None:
            proj = self.projects.get(row["project_id"])
            if proj is None or proj["user_id"] != row["user_id"] or proj["status"] == "archived":
                now = self._next_timestamp()
                row["status"] = "failed"
                row["error_code"] = "resource_unavailable"
                row["completed_at"] = now
                row["lease_token"] = None
                row["lease_expires_at"] = None
                row["updated_at"] = now
                return httpx.Response(
                    200,
                    json={
                        "outcome": "resource_invalid",
                        "lease_token": None,
                        "job": _serialize_job_row(row),
                        "payload": None,
                    },
                )
            if row["room_id"] is not None:
                room = self.rooms.get(row["room_id"])
                if room is None or room["project_id"] != row["project_id"]:
                    now = self._next_timestamp()
                    row["status"] = "failed"
                    row["error_code"] = "resource_unavailable"
                    row["completed_at"] = now
                    row["lease_token"] = None
                    row["lease_expires_at"] = None
                    row["updated_at"] = now
                    return httpx.Response(
                        200,
                        json={
                            "outcome": "resource_invalid",
                            "lease_token": None,
                            "job": _serialize_job_row(row),
                            "payload": None,
                        },
                    )

        now_dt = datetime.now(tz=UTC)
        now = now_dt.isoformat()
        lease_token = str(uuid.uuid4())
        row["status"] = "running"
        row["attempt_count"] = int(row["attempt_count"]) + 1
        row["enqueue_state"] = "enqueued"
        row["started_at"] = row["started_at"] or now
        row["lease_token"] = lease_token
        row["lease_expires_at"] = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        row["next_retry_at"] = None
        row["updated_at"] = now
        return httpx.Response(
            200,
            json={
                "outcome": "claimed",
                "lease_token": lease_token,
                "job": _serialize_job_row(row),
                "payload": row["payload"],
            },
        )

    def _rpc_update_progress(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        token = body.get("p_lease_token")
        progress = body.get("p_progress")
        if progress is not None and (progress < 0 or progress > 100):
            return httpx.Response(200, json={"outcome": "invalid_progress", "cancel_requested": False})
        row = self.background_jobs.get(jid or "")
        if row is None or row["status"] != "running" or row["lease_token"] != token:
            return httpx.Response(200, json={"outcome": "stale_lease", "cancel_requested": False})
        extend = max(int(body.get("p_extend_lease_seconds") or 360), 15)
        if progress is not None:
            row["progress"] = progress
        row["lease_expires_at"] = (datetime.now(tz=UTC) + timedelta(seconds=extend)).isoformat()
        row["updated_at"] = self._next_timestamp()
        return httpx.Response(
            200, json={"outcome": "updated", "cancel_requested": bool(row["cancel_requested"])}
        )

    def _rpc_complete_attempt(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        token = body.get("p_lease_token")
        summary = body.get("p_result_summary")
        row = self.background_jobs.get(jid or "")
        if row is None or row["status"] != "running" or row["lease_token"] != token:
            return httpx.Response(200, json={"outcome": "stale_lease", "job": None})
        now = self._next_timestamp()
        row["status"] = "succeeded"
        row["progress"] = 100
        row["error_code"] = None
        row["result_summary"] = summary
        row["lease_token"] = None
        row["lease_expires_at"] = None
        row["next_retry_at"] = None
        row["completed_at"] = now
        row["updated_at"] = now
        return httpx.Response(200, json={"outcome": "succeeded", "job": _serialize_job_row(row)})

    def _rpc_acknowledge_cancelled(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        token = body.get("p_lease_token")
        row = self.background_jobs.get(jid or "")
        if row is None or row["status"] != "running" or row["lease_token"] != token:
            return httpx.Response(200, json={"outcome": "stale_lease", "job": None})
        now = self._next_timestamp()
        row["status"] = "cancelled"
        row["cancel_requested"] = True
        row["cancel_requested_at"] = row["cancel_requested_at"] or now
        row["lease_token"] = None
        row["lease_expires_at"] = None
        row["next_retry_at"] = None
        row["completed_at"] = now
        row["updated_at"] = now
        return httpx.Response(200, json={"outcome": "cancelled", "job": _serialize_job_row(row)})

    def _rpc_fail_or_retry(self, body: dict[str, Any]) -> httpx.Response:
        jid = body.get("p_job_id")
        token = body.get("p_lease_token")
        retryable = bool(body.get("p_retryable"))
        err = str(body.get("p_error_code") or "job_execution_failed")
        next_retry = body.get("p_next_retry_at")
        row = self.background_jobs.get(jid or "")
        if row is None or row["status"] != "running" or row["lease_token"] != token:
            return httpx.Response(200, json={"outcome": "stale_lease", "job": None})
        now = self._next_timestamp()
        if row["cancel_requested"]:
            row["status"] = "cancelled"
            row["lease_token"] = None
            row["lease_expires_at"] = None
            row["next_retry_at"] = None
            row["completed_at"] = now
            row["updated_at"] = now
            return httpx.Response(200, json={"outcome": "cancelled", "job": _serialize_job_row(row)})
        if retryable and int(row["attempt_count"]) <= int(row["max_retries"]):
            row["status"] = "retrying"
            row["error_code"] = err[:80]
            row["lease_token"] = None
            row["lease_expires_at"] = None
            row["next_retry_at"] = next_retry or (datetime.now(tz=UTC) + timedelta(seconds=5)).isoformat()
            row["updated_at"] = now
            return httpx.Response(200, json={"outcome": "retrying", "job": _serialize_job_row(row)})
        row["status"] = "failed"
        row["error_code"] = err[:80]
        row["lease_token"] = None
        row["lease_expires_at"] = None
        row["next_retry_at"] = None
        row["completed_at"] = now
        row["updated_at"] = now
        return httpx.Response(200, json={"outcome": "failed", "job": _serialize_job_row(row)})

    def _rpc_recover_stale(self, body: dict[str, Any]) -> httpx.Response:
        limit = max(int(body.get("p_limit") or 50), 1)
        grace = max(int(body.get("p_dispatch_grace_seconds") or 30), 5)
        now_dt = datetime.now(tz=UTC)
        now = now_dt.isoformat()
        requeue_ids: list[str] = []
        failed_ids: list[str] = []
        cancelled_ids: list[str] = []

        running_expired = [
            r
            for r in self.background_jobs.values()
            if r["status"] == "running"
            and r["lease_expires_at"]
            and datetime.fromisoformat(r["lease_expires_at"]) < now_dt
        ][:limit]

        for row in running_expired:
            if row["cancel_requested"]:
                row["status"] = "cancelled"
                row["lease_token"] = None
                row["lease_expires_at"] = None
                row["next_retry_at"] = None
                row["completed_at"] = now
                row["updated_at"] = now
                cancelled_ids.append(row["id"])
            elif int(row["attempt_count"]) <= int(row["max_retries"]):
                row["status"] = "retrying"
                row["error_code"] = "worker_lease_expired"
                row["lease_token"] = None
                row["lease_expires_at"] = None
                row["next_retry_at"] = now
                row["updated_at"] = now
                requeue_ids.append(row["id"])
            else:
                row["status"] = "failed"
                row["error_code"] = "worker_lease_expired"
                row["lease_token"] = None
                row["lease_expires_at"] = None
                row["next_retry_at"] = None
                row["completed_at"] = now
                row["updated_at"] = now
                failed_ids.append(row["id"])

        cutoff = now_dt - timedelta(seconds=grace)
        orphans = [
            r
            for r in self.background_jobs.values()
            if r["status"] == "queued"
            and r["enqueue_state"] == "pending_enqueue"
            and int(r["attempt_count"]) == 0
            and datetime.fromisoformat(r["created_at"]) < cutoff
        ][:limit]
        for row in orphans:
            requeue_ids.append(row["id"])

        return httpx.Response(
            200,
            json={
                "requeue_ids": requeue_ids,
                "failed_ids": failed_ids,
                "cancelled_ids": cancelled_ids,
            },
        )


class FakeAsyncRedis:
    """In-memory async Redis stand-in for readiness checks without a live broker."""

    def __init__(
        self,
        *,
        ping_ok: bool = True,
        fail_ping: bool = False,
        worker_queues: list[str] | None = None,
    ) -> None:
        self.ping_ok = ping_ok
        self.fail_ping = fail_ping
        self.worker_queues = worker_queues or []

    async def ping(self) -> bool:
        if self.fail_ping:
            raise OSError("Simulated Redis connection failure")
        return self.ping_ok

    async def smembers(self, _key: str) -> set[bytes]:
        if not self.worker_queues:
            return set()
        return {b"rq:worker:test-worker-1"}

    async def hget(self, _key: bytes, field: str) -> bytes | None:
        if field == "queues" and self.worker_queues:
            return ",".join(self.worker_queues).encode("utf-8")
        return None

    async def aclose(self, **_kwargs: Any) -> None:
        return None


class FakeJobDispatcher:
    """In-memory deterministic dispatcher recording enqueued job IDs and simulating failures."""

    def __init__(
        self,
        *,
        queue_name: str = "testing-ruumivo-default",
        max_depth: int = 1000,
        fail_ping: bool = False,
        fail_enqueue: bool = False,
    ) -> None:
        self.queue_name = queue_name
        self.max_depth = max_depth
        self.fail_ping = fail_ping
        self.fail_enqueue = fail_enqueue
        self.enqueued: list[dict[str, Any]] = []
        self.cancelled_ids: list[str] = []
        self.active_ids: set[str] = set()

    def ping(self) -> None:
        if self.fail_ping:
            raise QueueServiceUnavailableError()

    def enqueue_job(self, *, job_id: uuid.UUID, max_retries: int) -> str:
        from app.core.errors import JobQueueLimitError

        if self.fail_enqueue:
            raise QueueServiceUnavailableError()
        if len(self.active_ids) >= self.max_depth:
            raise JobQueueLimitError(
                message="Background job queue is at capacity; please try again shortly."
            )
        jid_str = str(job_id)
        rq_id = f"{self.queue_name}__{jid_str}"
        if jid_str not in self.active_ids:
            self.active_ids.add(jid_str)
            self.enqueued.append(
                {
                    "rq_job_id": rq_id,
                    "func": WORKER_ENTRYPOINT,
                    "args": (jid_str,),
                    "retry_intervals": compute_retry_schedule(
                        max_retries=max_retries,
                        base_seconds=5.0,
                    )
                    if max_retries > 0
                    else [],
                }
            )
        return rq_id

    def cancel_queued_job(self, *, job_id: uuid.UUID) -> bool:
        jid_str = str(job_id)
        self.cancelled_ids.append(jid_str)
        existed = jid_str in self.active_ids
        self.active_ids.discard(jid_str)
        return existed


def find_free_tcp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class EphemeralLocalRedis:
    """Context manager launching an isolated loopback `redis-server` for real RQ integration tests."""

    def __init__(self) -> None:
        self.port = find_free_tcp_port()
        self.url = f"redis://127.0.0.1:{self.port}/0"
        self._tmpdir: str | None = None
        self._proc: subprocess.Popen[bytes] | None = None

    def __enter__(self) -> "EphemeralLocalRedis":
        binary = shutil.which("redis-server")
        if not binary:
            raise RuntimeError("redis-server binary is not installed.")
        self._tmpdir = tempfile.mkdtemp(prefix="ruumivo-test-redis-")
        self._proc = subprocess.Popen(
            [
                binary,
                "--bind",
                "127.0.0.1",
                "--port",
                str(self.port),
                "--save",
                "",
                "--appendonly",
                "no",
                "--dir",
                self._tmpdir,
                "--loglevel",
                "warning",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        import redis as sync_redis

        deadline = datetime.now(tz=UTC) + timedelta(seconds=5)
        while datetime.now(tz=UTC) < deadline:
            if self._proc.poll() is not None:
                stderr = self._proc.stderr.read().decode("utf-8", errors="ignore") if self._proc.stderr else ""
                raise RuntimeError(f"redis-server exited unexpectedly: {stderr}")
            try:
                client = sync_redis.Redis(host="127.0.0.1", port=self.port, socket_timeout=0.5)
                if client.ping():
                    client.close()
                    return self
            except Exception:
                threading.Event().wait(0.05)
        raise RuntimeError("Timed out waiting for ephemeral redis-server readiness.")

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        if self._proc is not None:
            self._proc.terminate()
            try:
                self._proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self._proc.kill()
                self._proc.wait(timeout=3)
            if self._proc.stderr is not None:
                self._proc.stderr.close()
        if self._tmpdir and os.path.isdir(self._tmpdir):
            shutil.rmtree(self._tmpdir, ignore_errors=True)


class LocalSupabaseHttpBridge:
    """Exposes MockJobsSupabaseBackend over a local HTTP port for forked/subprocess RQ workers."""

    def __init__(self, backend: MockJobsSupabaseBackend) -> None:
        self.backend = backend
        self.port = find_free_tcp_port()
        self.base_url = f"http://127.0.0.1:{self.port}"
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self) -> "LocalSupabaseHttpBridge":
        backend = self.backend

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, _format: str, *_args: Any) -> None:
                return None

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or "0")
                raw_body = self.rfile.read(length) if length > 0 else b""
                req = httpx.Request(
                    method=method,
                    url=f"http://127.0.0.1:{self.server.server_port}{self.path}",  # type: ignore[attr-defined]
                    headers=[(k, v) for k, v in self.headers.items()],
                    content=raw_body,
                )
                resp = asyncio.run(backend.handle_request(req))
                self.send_response(resp.status_code)
                for k, v in resp.headers.items():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                content = resp.content
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                if content:
                    self.wfile.write(content)

            def do_GET(self) -> None:
                self._handle("GET")

            def do_POST(self) -> None:
                self._handle("POST")

            def do_PATCH(self) -> None:
                self._handle("PATCH")

            def do_DELETE(self) -> None:
                self._handle("DELETE")

        self._httpd = ThreadingHTTPServer(("127.0.0.1", self.port), _Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        if self._httpd is not None:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread is not None:
            self._thread.join(timeout=2)
