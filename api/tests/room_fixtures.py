"""Test-only stateful PostgREST & RLS mock harness for Room Management tests."""

from decimal import Decimal
import json
from typing import Any
from urllib.parse import parse_qs
import uuid

import httpx

from app.schemas.rooms import ROOM_TYPES, SUPPORTED_CURRENCIES
from tests.jwt_fixtures import TEST_PUBLISHABLE_KEY
from tests.project_fixtures import MockProjectsSupabaseBackend

DEFAULT_ACTIVE_STYLE_ID = "11111111-1111-4111-8111-111111111111"
DEFAULT_ACTIVE_STYLE_ALT_ID = "22222222-2222-4222-8222-222222222222"
DEFAULT_INACTIVE_STYLE_ID = "33333333-3333-4333-8333-333333333333"


class MockRoomsSupabaseBackend(MockProjectsSupabaseBackend):
    """Extends MockProjectsSupabaseBackend with rooms, interior_styles, and RPC simulation."""

    def __init__(self, keypair: Any) -> None:
        super().__init__(keypair)
        self.rooms: dict[str, dict[str, Any]] = {}
        self.styles: dict[str, dict[str, Any]] = {
            DEFAULT_ACTIVE_STYLE_ID: {
                "id": DEFAULT_ACTIVE_STYLE_ID,
                "slug": "modern-indian",
                "name": "Modern Indian",
                "is_active": True,
            },
            DEFAULT_ACTIVE_STYLE_ALT_ID: {
                "id": DEFAULT_ACTIVE_STYLE_ALT_ID,
                "slug": "japandi",
                "name": "Japandi",
                "is_active": True,
            },
            DEFAULT_INACTIVE_STYLE_ID: {
                "id": DEFAULT_INACTIVE_STYLE_ID,
                "slug": "retired-baroque",
                "name": "Retired Baroque",
                "is_active": False,
            },
        }
        self.room_pre_mutation_hook: Any = None
        self.force_fk_error_on_insert = False

    def seed_room(
        self,
        *,
        project_id: str,
        name: str,
        room_type: str = "living_room",
        original_image_path: str | None = None,
        preferred_style_id: str | None = None,
        budget_min: str | Decimal | int | None = None,
        budget_max: str | Decimal | int | None = None,
        currency: str = "INR",
        design_notes: str | None = None,
        room_id: str | None = None,
        created_at: str | None = None,
        updated_at: str | None = None,
    ) -> dict[str, Any]:
        rid = room_id or str(uuid.uuid4())
        ts = created_at or self._next_timestamp()
        row = {
            "id": rid,
            "project_id": project_id,
            "name": name,
            "room_type": room_type,
            "original_image_path": original_image_path,
            "preferred_style_id": preferred_style_id,
            "budget_min": str(budget_min) if budget_min is not None else None,
            "budget_max": str(budget_max) if budget_max is not None else None,
            "currency": currency,
            "design_notes": design_notes,
            "created_at": ts,
            "updated_at": updated_at or ts,
        }
        self.rooms[rid] = row
        return dict(row)

    async def handle_request(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/.well-known/jwks.json"):
            return httpx.Response(200, json={"keys": [self.keypair.to_jwk()]})

        if self.force_timeout:
            raise httpx.ReadTimeout("Simulated DB timeout", request=request)

        caller_uid = self._caller_uid(request)
        if not caller_uid or request.headers.get("apikey") != TEST_PUBLISHABLE_KEY:
            return httpx.Response(401, json={"code": "PGRST301", "message": "JWT invalid"})

        if path.endswith("/rest/v1/rpc/delete_eligible_room"):
            return await self._handle_delete_room_rpc(request, caller_uid)

        if path.endswith("/rest/v1/interior_styles"):
            return await self._handle_interior_styles_table(request)

        if path.endswith("/rest/v1/rooms"):
            return await self._handle_rooms_table(request, caller_uid)

        return await super().handle_request(request)

    async def _handle_interior_styles_table(
        self,
        request: httpx.Request,
    ) -> httpx.Response:
        if request.method.upper() != "GET":
            return httpx.Response(405)
        params = parse_qs(request.url.query.decode("utf-8"))
        rows = [dict(s) for s in self.styles.values() if s["is_active"] is True]
        for expr in params.get("id", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["id"] == target]
        for expr in params.get("is_active", []):
            if expr == "eq.true":
                rows = [r for r in rows if r["is_active"] is True]
        if request.headers.get("accept", "") == "application/vnd.pgrst.object+json":
            if not rows:
                return httpx.Response(406, json={"code": "PGRST116", "message": "Zero rows"})
            return httpx.Response(200, json=rows[0])
        return httpx.Response(200, json=rows)

    def _owns_project(self, project_id: str, caller_uid: str) -> dict[str, Any] | None:
        proj = self.projects.get(project_id)
        if proj is None or proj["user_id"] != caller_uid:
            return None
        return proj

    def _validate_room_constraints(self, row: dict[str, Any]) -> httpx.Response | None:
        if row["room_type"] not in ROOM_TYPES:
            return httpx.Response(
                400,
                json={"code": "23514", "message": "rooms_room_type_supported check violation"},
            )
        if row["currency"] not in SUPPORTED_CURRENCIES:
            return httpx.Response(
                400,
                json={"code": "23514", "message": "rooms_currency_supported check violation"},
            )
        bmin = Decimal(str(row["budget_min"])) if row["budget_min"] is not None else None
        bmax = Decimal(str(row["budget_max"])) if row["budget_max"] is not None else None
        if bmin is not None and bmin < 0:
            return httpx.Response(
                400,
                json={"code": "23514", "message": "rooms_budget_min check violation"},
            )
        if bmax is not None and bmax < 0:
            return httpx.Response(
                400,
                json={"code": "23514", "message": "rooms_budget_max check violation"},
            )
        if bmin is not None and bmax is not None and bmax < bmin:
            return httpx.Response(
                400,
                json={"code": "23514", "message": "rooms_budget_range_valid check violation"},
            )
        return None

    async def _handle_delete_room_rpc(
        self,
        request: httpx.Request,
        caller_uid: str,
    ) -> httpx.Response:
        if self.rpc_missing:
            return httpx.Response(
                404,
                json={"code": "PGRST202", "message": "Function delete_eligible_room not found"},
            )
        body = json.loads(request.content.decode("utf-8")) if request.content else {}
        project_id = str(body.get("p_project_id", ""))
        room_id = str(body.get("p_room_id", ""))

        if self.room_pre_mutation_hook is not None:
            self.room_pre_mutation_hook("rpc_delete_room", project_id, room_id)

        project = self._owns_project(project_id, caller_uid)
        room = self.rooms.get(room_id)
        if project is None or room is None or room["project_id"] != project_id:
            return httpx.Response(200, json="not_found")
        if project["status"] == "archived":
            return httpx.Response(200, json="project_archived")
        if room["original_image_path"] is not None:
            return httpx.Response(200, json="has_dependencies")
        self.rooms.pop(room_id, None)
        return httpx.Response(200, json="deleted")

    def _filter_room_rows(
        self,
        params: dict[str, list[str]],
        caller_uid: str,
    ) -> list[dict[str, Any]]:
        rows = [
            dict(r)
            for r in self.rooms.values()
            if self._owns_project(r["project_id"], caller_uid) is not None
        ]
        for expr in params.get("id", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["id"] == target]
        for expr in params.get("project_id", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["project_id"] == target]
        for expr in params.get("room_type", []):
            if expr.startswith("eq."):
                target = expr[3:]
                rows = [r for r in rows if r["room_type"] == target]
        return rows

    async def _handle_rooms_table(
        self,
        request: httpx.Request,
        caller_uid: str,
    ) -> httpx.Response:
        params = parse_qs(request.url.query.decode("utf-8"))
        method = request.method.upper()

        if method == "POST":
            payload = json.loads(request.content.decode("utf-8"))
            project_id = str(payload.get("project_id", ""))
            if self.room_pre_mutation_hook is not None:
                self.room_pre_mutation_hook("insert_room", project_id, "")
            project = self._owns_project(project_id, caller_uid)
            if project is None:
                return httpx.Response(
                    403,
                    json={"code": "42501", "message": "new row violates row-level security policy"},
                )
            if project["status"] == "archived":
                return httpx.Response(
                    400,
                    json={"code": "55000", "message": "Rooms cannot be added to an archived project"},
                )
            if self.force_fk_error_on_insert or (
                payload.get("preferred_style_id") is not None
                and payload.get("preferred_style_id") not in self.styles
            ):
                return httpx.Response(
                    409,
                    json={"code": "23503", "message": "rooms_preferred_style_id_fkey violation"},
                )
            candidate = {
                "name": str(payload.get("name", "")).strip(),
                "room_type": payload.get("room_type"),
                "preferred_style_id": payload.get("preferred_style_id"),
                "budget_min": payload.get("budget_min"),
                "budget_max": payload.get("budget_max"),
                "currency": payload.get("currency", "INR"),
                "design_notes": payload.get("design_notes"),
            }
            violation = self._validate_room_constraints(candidate)
            if violation is not None:
                return violation
            created = self.seed_room(
                project_id=project_id,
                name=candidate["name"],
                room_type=candidate["room_type"],
                preferred_style_id=candidate["preferred_style_id"],
                budget_min=candidate["budget_min"],
                budget_max=candidate["budget_max"],
                currency=candidate["currency"],
                design_notes=candidate["design_notes"],
            )
            return httpx.Response(201, json=[created])

        if method == "PATCH":
            if self.room_pre_mutation_hook is not None:
                self.room_pre_mutation_hook(
                    "patch_room",
                    params.get("project_id", [""])[0],
                    params.get("id", [""])[0],
                )
            updates = json.loads(request.content.decode("utf-8"))
            matched = self._filter_room_rows(params, caller_uid)
            updated_rows: list[dict[str, Any]] = []
            for row in matched:
                project = self.projects[row["project_id"]]
                if project["status"] == "archived":
                    return httpx.Response(
                        400,
                        json={"code": "55000", "message": "Archived project rooms are read-only"},
                    )
                if "project_id" in updates and updates["project_id"] != row["project_id"]:
                    return httpx.Response(
                        400,
                        json={"code": "23514", "message": "rooms_project_id_immutable"},
                    )
                candidate = dict(self.rooms[row["id"]])
                for key in (
                    "name",
                    "room_type",
                    "preferred_style_id",
                    "budget_min",
                    "budget_max",
                    "currency",
                    "design_notes",
                ):
                    if key in updates:
                        candidate[key] = updates[key]
                if (
                    candidate.get("preferred_style_id") is not None
                    and candidate["preferred_style_id"] not in self.styles
                ):
                    return httpx.Response(
                        409,
                        json={"code": "23503", "message": "rooms_preferred_style_id_fkey violation"},
                    )
                violation = self._validate_room_constraints(candidate)
                if violation is not None:
                    return violation
                candidate["updated_at"] = self._next_timestamp()
                self.rooms[row["id"]] = candidate
                updated_rows.append(dict(candidate))
            return httpx.Response(200, json=updated_rows)

        if method in ("GET", "HEAD"):
            rows = self._filter_room_rows(params, caller_uid)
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
                if method == "GET" and start > 0 and start >= total:
                    return httpx.Response(
                        416,
                        json={"code": "PGRST103", "message": "Requested range not satisfiable"},
                        headers={"Content-Range": f"*/{total}"},
                    )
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

            if request.headers.get("accept", "") == "application/vnd.pgrst.object+json":
                if not rows:
                    return httpx.Response(406, json={"code": "PGRST116", "message": "Zero rows"})
                return httpx.Response(200, json=rows[0])

            return httpx.Response(
                200,
                json=[] if method == "HEAD" else rows,
                headers={"Content-Range": f"*/{total}"},
            )

        return httpx.Response(405)
