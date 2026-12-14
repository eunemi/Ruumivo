"""Test-only stateful PostgREST & RLS mock harness for Project Management tests."""

from datetime import UTC, datetime, timedelta
import json
import re
from typing import Any
from urllib.parse import parse_qs
import uuid

import httpx
import jwt

from tests.jwt_fixtures import (
    TEST_PUBLISHABLE_KEY,
    TEST_SUPABASE_ISSUER,
    EphemeralEcKeypair,
)


def _match_ilike(value: str, pattern: str) -> bool:
    """Evaluates PostgreSQL ILIKE wildcard pattern with backslash escapes."""
    if len(pattern) >= 2 and pattern[0] == "*" and pattern[-1] == "*":
        pattern = f"%{pattern[1:-1]}%"
    regex_parts: list[str] = ["^"]
    idx = 0
    while idx < len(pattern):
        ch = pattern[idx]
        if ch == "\\" and idx + 1 < len(pattern):
            regex_parts.append(re.escape(pattern[idx + 1]))
            idx += 2
            continue
        if ch == "%":
            regex_parts.append(".*")
        elif ch == "_":
            regex_parts.append(".")
        else:
            regex_parts.append(re.escape(ch))
        idx += 1
    regex_parts.append("$")
    return bool(re.match("".join(regex_parts), value, flags=re.IGNORECASE | re.DOTALL))


class MockProjectsSupabaseBackend:
    """In-memory PostgREST simulator enforcing caller JWT sub == row user_id RLS rules."""

    def __init__(self, keypair: EphemeralEcKeypair) -> None:
        self.keypair = keypair
        self.projects: dict[str, dict[str, Any]] = {}
        self.projects_with_rooms: set[str] = set()
        self._clock_tick = 0
        self.pre_mutation_hook: Any = None
        self.rpc_missing = False
        self.force_timeout = False

    def _next_timestamp(self) -> str:
        self._clock_tick += 1
        dt = datetime(2026, 12, 14, 10, 0, 0, tzinfo=UTC) + timedelta(seconds=self._clock_tick)
        return dt.isoformat()

    def seed_project(
        self,
        *,
        user_id: str,
        title: str,
        description: str | None = None,
        status: str = "draft",
        project_id: str | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        pid = project_id or str(uuid.uuid4())
        ts = created_at or self._next_timestamp()
        row = {
            "id": pid,
            "user_id": user_id,
            "title": title,
            "description": description,
            "status": status,
            "created_at": ts,
            "updated_at": updated_at or ts,
        }
        self.projects[pid] = row
        return dict(row)

    def _caller_uid(self, request: httpx.Request) -> str | None:
        auth = request.headers.get("authorization", "")
        if not auth.startswith("Bearer "):
            return None
        token = auth[len("Bearer ") :]
        try:
            claims = jwt.decode(
                token,
                self.keypair.public_key,
                algorithms=["ES256"],
                audience="authenticated",
                issuer=TEST_SUPABASE_ISSUER,
            )
            return str(claims["sub"])
        except Exception:
            return None

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/jwks.json"):
            return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

        if self.force_timeout:
            raise httpx.ReadTimeout("Simulated DB timeout", request=request)

        caller_uid = self._caller_uid(request)
        if not caller_uid or request.headers.get("apikey") != TEST_PUBLISHABLE_KEY:
            return httpx.Response(401, json={"code": "PGRST301", "message": "JWT invalid"})

        if path.endswith("/rest/v1/rpc/delete_empty_project"):
            return await self._handle_delete_rpc(request, caller_uid)

        if path.endswith("/rest/v1/projects"):
            return await self._handle_projects_table(request, caller_uid)

        return httpx.Response(404, json={"code": "404", "message": "Not Found"})

    async def _handle_delete_rpc(
        self,
        request: httpx.Request,
        caller_uid: str,
    ) -> httpx.Response:
        if self.rpc_missing:
            return httpx.Response(
                404,
                json={"code": "PGRST202", "message": "Function not found"},
            )
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        project_id = str(body.get("p_project_id", ""))
        row = self.projects.get(project_id)
        if row is None or row["user_id"] != caller_uid:
            return httpx.Response(200, json="not_found")
        if self.pre_mutation_hook is not None:
            self.pre_mutation_hook("rpc_delete", project_id)
        if project_id in self.projects_with_rooms:
            return httpx.Response(200, json="has_dependencies")
        self.projects.pop(project_id, None)
        return httpx.Response(200, json="deleted")

    def _filter_rows(self, params: dict[str, list[str]], caller_uid: str) -> list[dict[str, Any]]:
        rows = [dict(r) for r in self.projects.values() if r["user_id"] == caller_uid]

        for expr in params.get("id", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["id"] == target]

        for expr in params.get("user_id", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["user_id"] == target]

        for expr in params.get("status", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["status"] == target]
            elif expr.startswith("in.(") and expr.endswith(")"):
                targets = {item.strip() for item in expr[4:-1].split(",")}
                rows = [r for r in rows if r["status"] in targets]

        for expr in params.get("title", []):
            if expr.startswith("ilike."):
                pat = expr[6:]
                rows = [r for r in rows if _match_ilike(r["title"], pat)]

        return rows

    async def _handle_projects_table(
        self,
        request: httpx.Request,
        caller_uid: str,
    ) -> httpx.Response:
        params = parse_qs(request.url.query.decode("utf-8"))
        method = request.method.upper()

        if method == "POST":
            payload = json.loads(request.content.decode("utf-8"))
            if payload.get("user_id") != caller_uid:
                return httpx.Response(
                    403,
                    json={"code": "42501", "message": "new row violates row-level security policy"},
                )
            title = str(payload.get("title", ""))
            if not (1 <= len(title.strip()) <= 120):
                return httpx.Response(400, json={"code": "23514", "message": "check violation"})
            created = self.seed_project(
                user_id=caller_uid,
                title=title.strip(),
                description=payload.get("description"),
                status=str(payload.get("status", "draft")),
            )
            return httpx.Response(201, json=[created])

        if method == "PATCH":
            if self.pre_mutation_hook is not None:
                self.pre_mutation_hook("patch", params.get("id", [""])[0])
            updates = json.loads(request.content.decode("utf-8"))
            matched = self._filter_rows(params, caller_uid)
            updated_rows: list[dict[str, Any]] = []
            for row in matched:
                stored = self.projects[row["id"]]
                for key in ("title", "description", "status"):
                    if key in updates:
                        stored[key] = updates[key]
                stored["updated_at"] = self._next_timestamp()
                updated_rows.append(dict(stored))
            return httpx.Response(200, json=updated_rows)

        if method in ("GET", "HEAD"):
            rows = self._filter_rows(params, caller_uid)
            order_spec = params.get("order", [""])[0]
            if order_spec:
                for clause in reversed([c.strip() for c in order_spec.split(",") if c.strip()]):
                    parts = clause.split(".")
                    col = parts[0]
                    is_desc = len(parts) > 1 and parts[1] == "desc"
                    rows.sort(
                        key=lambda item: (item[col].lower() if isinstance(item[col], str) else item[col]),
                        reverse=is_desc,
                    )

            total = len(rows)
            offset_q = params.get("offset")
            limit_q = params.get("limit")
            range_hdr = request.headers.get("range")
            if offset_q is not None or limit_q is not None:
                start = int(offset_q[0]) if offset_q else 0
                lim = int(limit_q[0]) if limit_q else total
                sliced = rows[start : start + lim]
                cr = f"{start}-{start + len(sliced) - 1}/{total}" if sliced else f"*/{total}"
                return httpx.Response(
                    200,
                    json=[] if method == "HEAD" else sliced,
                    headers={"Content-Range": cr},
                )

            if range_hdr and "-" in range_hdr:
                start_s, end_s = range_hdr.split("-", 1)
                start = int(start_s)
                end = int(end_s)
                if start > 0 and start >= total:
                    return httpx.Response(
                        416,
                        json={"code": "PGRST103", "message": "Requested range not satisfiable"},
                        headers={"Content-Range": f"*/{total}"},
                    )
                sliced = rows[start : end + 1]
                cr = f"{start}-{start + len(sliced) - 1}/{total}" if sliced else f"*/{total}"
                return httpx.Response(
                    200,
                    json=[] if method == "HEAD" else sliced,
                    headers={"Content-Range": cr},
                )

            return httpx.Response(
                200,
                json=[] if method == "HEAD" else rows,
                headers={"Content-Range": f"*/{total}"},
            )

        return httpx.Response(405)
