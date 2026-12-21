"""Modular Room Customization service boundaries & safe in-memory foundation (PART 14.1).

Service boundaries:
  - `CustomizationValidationService`
  - `FurnitureSelectionService`
  - `DesignEditRequestService`
  - `DesignRevisionService`
  - `CustomizationSessionService`
  - `CustomizationOrchestrator`
  - `RoomCustomizationService`

Live AI edit execution remains strictly disabled pending approved editing providers,
mask-editing capability verification, spending authorization, and live DB/Storage wiring.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
from typing import Any
from uuid import UUID, uuid4

from fastapi import status

from app.ai.customization.contracts import (
    CUSTOMIZATION_CAPABILITY_MATRIX,
    CUSTOMIZATION_POLICY_VERSION,
    CUSTOMIZATION_SCHEMA_VERSION,
    MIN_MANUAL_SELECTION_SIZE,
    SELECTION_CONTEXT_SCHEMA_VERSION,
    CustomizationOperationAvailability,
    CustomizationSessionResponse,
    DesignEditOperationRequest,
    DesignRevisionEventResponse,
    DesignRevisionListResponse,
    DesignRevisionResponse,
    DesignRevisionStatus,
    FurnitureSelectionContext,
    FurnitureSelectionValidationRequest,
    FurnitureSelectionValidationResponse,
)
from app.schemas.media import APPROVAL_RIGHTS_STATUSES
from app.services.public_catalogue import _Snapshot
from app.core.config import Settings
from app.core.errors import AppError


def build_operation_availability(settings: Settings) -> list[CustomizationOperationAvailability]:
    """Computes truthful per-operation availability from approved capability matrix + config."""
    out: list[CustomizationOperationAvailability] = []
    for op_key, spec in CUSTOMIZATION_CAPABILITY_MATRIX.items():
        flag_on = bool(getattr(settings, spec.config_flag_name, False))
        enabled = settings.ai_room_customization_enabled and flag_on and spec.supported_by_approved_provider
        reason = (
            "Available."
            if enabled
            else (
                "AI room customization is disabled by configuration."
                if not settings.ai_room_customization_enabled
                else spec.availability_reason
            )
        )
        out.append(
            CustomizationOperationAvailability(
                operation_type=op_key,
                label=spec.label,
                enabled=enabled,
                reason=reason,
            )
        )
    return out


@dataclass(frozen=True, slots=True)
class BaseDesignRecord:
    id: UUID
    user_id: UUID
    project_id: UUID
    room_id: UUID
    publication_status: str
    deleted_at: datetime | None = None


class CustomizationValidationService:
    """Validates edit requests, provider capabilities, architectural rules, and consent."""

    @staticmethod
    def fingerprint_request(req: DesignEditOperationRequest) -> str:
        canonical = json.dumps(
            {
                "session_id": str(req.customization_session_id),
                "source_revision_id": str(req.source_revision_id),
                "operation_type": req.operation_type,
                "target_object_id": str(req.target_object_id) if req.target_object_id else None,
                "selected_product_id": str(req.selected_product_id) if req.selected_product_id else None,
                "selected_variant_id": str(req.selected_variant_id) if req.selected_variant_id else None,
                "parameters": req.canonical_parameters_dict(),
                "schema_version": CUSTOMIZATION_SCHEMA_VERSION,
                "policy_version": CUSTOMIZATION_POLICY_VERSION,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    @staticmethod
    def require_operation_enabled(req: DesignEditOperationRequest, *, settings: Settings) -> None:
        spec = CUSTOMIZATION_CAPABILITY_MATRIX[req.operation_type]
        if not settings.ai_room_customization_enabled:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="AI_ROOM_CUSTOMIZATION_DISABLED",
                message="Room customization execution is disabled by configuration.",
                headers={"Cache-Control": "private, no-store"},
            )
        if not getattr(settings, spec.config_flag_name, False) or not spec.supported_by_approved_provider:
            raise AppError(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                code="CUSTOMIZATION_OPERATION_UNSUPPORTED",
                message=spec.availability_reason,
                headers={"Cache-Control": "private, no-store"},
            )
        if not req.consent_accepted:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="CONSENT_REQUIRED",
                message="Explicit user consent is required before submitting an AI edit request.",
                headers={"Cache-Control": "private, no-store"},
            )


class FurnitureSelectionService:
    """Placeholder boundary validating target objects & catalogue selections (full UI in PART 14.2)."""

    @staticmethod
    def validate_target_membership(
        *,
        target_object_id: UUID | None,
        known_object_ids_for_revision: set[UUID],
    ) -> None:
        if target_object_id is not None and target_object_id not in known_object_ids_for_revision:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_TARGET_OBJECT",
                message="Target recognized object does not belong to the selected source revision.",
                headers={"Cache-Control": "private, no-store"},
            )


class DesignEditRequestService:
    """Constructs and validates typed edit request records (never executes unapproved AI calls)."""

    @staticmethod
    def prepare_edit_request(
        req: DesignEditOperationRequest,
        *,
        settings: Settings,
        known_object_ids_for_revision: set[UUID],
    ) -> dict[str, Any]:
        CustomizationValidationService.require_operation_enabled(req, settings=settings)
        FurnitureSelectionService.validate_target_membership(
            target_object_id=req.target_object_id,
            known_object_ids_for_revision=known_object_ids_for_revision,
        )
        return {
            "operation_type": req.operation_type,
            "schema_version": CUSTOMIZATION_SCHEMA_VERSION,
            "policy_version": CUSTOMIZATION_POLICY_VERSION,
            "request_fingerprint": CustomizationValidationService.fingerprint_request(req),
            "operation_parameters": req.canonical_parameters_dict(),
        }


class DesignRevisionService:
    """Enforces immutable branching DAG lineage, cycle guards, and non-destructive selection."""

    @staticmethod
    def detect_cycle(
        *,
        parent_revision_id: UUID | None,
        new_revision_id: UUID,
        revisions_by_id: dict[UUID, DesignRevisionResponse],
        session_id: UUID,
    ) -> None:
        cursor = parent_revision_id
        hops = 0
        while cursor is not None:
            if cursor == new_revision_id:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="REVISION_CYCLE_DETECTED",
                    message="Revision ancestry cycle is forbidden.",
                    headers={"Cache-Control": "private, no-store"},
                )
            hops += 1
            if hops > 200:
                raise AppError(
                    status_code=status.HTTP_409_CONFLICT,
                    code="REVISION_DEPTH_EXCEEDED",
                    message="Revision lineage depth exceeded safety cap.",
                    headers={"Cache-Control": "private, no-store"},
                )
            node = revisions_by_id.get(cursor)
            if node is None or node.customization_session_id != session_id:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INVALID_PARENT_REVISION",
                    message="Parent revision does not belong to this customization session.",
                    headers={"Cache-Control": "private, no-store"},
                )
            cursor = node.parent_revision_id


class CustomizationSessionService:
    """Owns customization session lifecycle, OCC revision selection, and safe archival."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._designs: dict[UUID, BaseDesignRecord] = {}
        self._sessions: dict[UUID, CustomizationSessionResponse] = {}
        self._revisions: dict[UUID, DesignRevisionResponse] = {}
        self._events: list[DesignRevisionEventResponse] = []

    def register_design(self, design: BaseDesignRecord) -> None:
        self._designs[design.id] = design

    def _availability(self) -> list[CustomizationOperationAvailability]:
        return build_operation_availability(self._settings)

    def create_or_reuse_session(
        self,
        *,
        user_id: UUID,
        base_design_id: UUID,
    ) -> CustomizationSessionResponse:
        design = self._designs.get(base_design_id)
        if design is None or design.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="DESIGN_NOT_FOUND",
                message="Generated design not found.",
                headers={"Cache-Control": "private, no-store"},
            )
        if design.deleted_at is not None or design.publication_status != "available":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="DESIGN_NOT_CUSTOMIZABLE",
                message="Only available generated designs can start a customization session.",
                headers={"Cache-Control": "private, no-store"},
            )

        for existing in self._sessions.values():
            if existing.user_id == user_id and existing.base_design_id == base_design_id and existing.status == "active":
                return existing.model_copy(
                    update={"reused_existing_session": True, "operation_availability": self._availability()}
                )

        now = datetime.now(timezone.utc)
        session_id = uuid4()
        rev_id = uuid4()
        rev = DesignRevisionResponse(
            id=rev_id,
            customization_session_id=session_id,
            parent_revision_id=None,
            generated_design_id=design.id,
            edit_request_id=None,
            revision_number=1,
            revision_status="available",
            is_initial_revision=True,
            recognition_state="not_evaluated",
            created_by=user_id,
            created_at=now,
        )
        session = CustomizationSessionResponse(
            id=session_id,
            user_id=user_id,
            project_id=design.project_id,
            room_id=design.room_id,
            base_design_id=design.id,
            current_revision_id=rev_id,
            status="active",
            version=1,
            created_at=now,
            updated_at=now,
            archived_at=None,
            reused_existing_session=False,
            operation_availability=self._availability(),
        )
        self._revisions[rev_id] = rev
        self._sessions[session_id] = session
        self._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=rev_id,
                actor_user_id=user_id,
                event_type="session_created",
                created_at=now,
            )
        )
        self._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=rev_id,
                actor_user_id=user_id,
                event_type="revision_created",
                created_at=now,
            )
        )
        return session

    def list_sessions(self, *, user_id: UUID) -> list[CustomizationSessionResponse]:
        return [
            s.model_copy(update={"operation_availability": self._availability()})
            for s in sorted(
                (x for x in self._sessions.values() if x.user_id == user_id),
                key=lambda x: x.updated_at,
                reverse=True,
            )
        ]

    def get_session(self, *, user_id: UUID, session_id: UUID) -> CustomizationSessionResponse:
        session = self._sessions.get(session_id)
        if session is None or session.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SESSION_NOT_FOUND",
                message="Customization session not found.",
                headers={"Cache-Control": "private, no-store"},
            )
        return session.model_copy(update={"operation_availability": self._availability()})

    def list_revisions(self, *, user_id: UUID, session_id: UUID) -> DesignRevisionListResponse:
        session = self.get_session(user_id=user_id, session_id=session_id)
        revs = sorted(
            (r for r in self._revisions.values() if r.customization_session_id == session_id),
            key=lambda r: r.revision_number,
        )
        return DesignRevisionListResponse(
            session_id=session.id,
            current_revision_id=session.current_revision_id,
            items=revs,
        )

    def get_revision(
        self, *, user_id: UUID, session_id: UUID, revision_id: UUID
    ) -> DesignRevisionResponse:
        self.get_session(user_id=user_id, session_id=session_id)
        rev = self._revisions.get(revision_id)
        if rev is None or rev.customization_session_id != session_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="REVISION_NOT_FOUND",
                message="Design revision not found in this session.",
                headers={"Cache-Control": "private, no-store"},
            )
        return rev

    def append_revision(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        parent_revision_id: UUID,
        generated_design_id: UUID,
        revision_status: DesignRevisionStatus = "available",
        advance_current_if_parent_matches: bool = False,
    ) -> tuple[DesignRevisionResponse, bool]:
        """Appends an immutable branching revision without clobbering user's newer selection."""
        session = self.get_session(user_id=user_id, session_id=session_id)
        design = self._designs.get(generated_design_id)
        if (
            design is None
            or design.user_id != session.user_id
            or design.project_id != session.project_id
            or design.room_id != session.room_id
        ):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_REVISION_DESIGN",
                message="Revision generated design must belong to the same user, project, and room.",
                headers={"Cache-Control": "private, no-store"},
            )

        new_rev_id = uuid4()
        DesignRevisionService.detect_cycle(
            parent_revision_id=parent_revision_id,
            new_revision_id=new_rev_id,
            revisions_by_id=self._revisions,
            session_id=session_id,
        )

        existing_nums = [
            r.revision_number for r in self._revisions.values() if r.customization_session_id == session_id
        ]
        next_num = (max(existing_nums) if existing_nums else 0) + 1
        now = datetime.now(timezone.utc)
        rev = DesignRevisionResponse(
            id=new_rev_id,
            customization_session_id=session_id,
            parent_revision_id=parent_revision_id,
            generated_design_id=generated_design_id,
            edit_request_id=None,
            revision_number=next_num,
            revision_status=revision_status,
            is_initial_revision=False,
            recognition_state="refresh_required",
            created_by=user_id,
            created_at=now,
        )
        self._revisions[new_rev_id] = rev

        advanced = False
        if (
            advance_current_if_parent_matches
            and session.status == "active"
            and revision_status == "available"
            and session.current_revision_id == parent_revision_id
        ):
            self._sessions[session_id] = session.model_copy(
                update={
                    "current_revision_id": new_rev_id,
                    "version": session.version + 1,
                    "updated_at": now,
                }
            )
            advanced = True

        self._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=new_rev_id,
                actor_user_id=user_id,
                event_type="revision_created",
                created_at=now,
            )
        )
        return rev, advanced

    def select_current_revision(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        revision_id: UUID,
        expected_version: int,
    ) -> CustomizationSessionResponse:
        session = self.get_session(user_id=user_id, session_id=session_id)
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot switch active revision.",
                headers={"Cache-Control": "private, no-store"},
            )
        if session.version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SESSION_VERSION_CONFLICT",
                message="Customization session was modified concurrently; reload and retry.",
                headers={"Cache-Control": "private, no-store"},
            )
        rev = self._revisions.get(revision_id)
        if rev is None or rev.customization_session_id != session_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="REVISION_NOT_FOUND",
                message="Revision does not belong to this customization session.",
                headers={"Cache-Control": "private, no-store"},
            )
        if rev.revision_status != "available":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="REVISION_NOT_AVAILABLE",
                message="Only available revisions can be selected as the current revision.",
                headers={"Cache-Control": "private, no-store"},
            )
        now = datetime.now(timezone.utc)
        updated = session.model_copy(
            update={
                "current_revision_id": revision_id,
                "version": session.version + 1,
                "updated_at": now,
            }
        )
        self._sessions[session_id] = updated
        self._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=revision_id,
                actor_user_id=user_id,
                event_type="revision_selected",
                created_at=now,
            )
        )
        return updated.model_copy(update={"operation_availability": self._availability()})

    def archive_session(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        expected_version: int,
    ) -> CustomizationSessionResponse:
        session = self.get_session(user_id=user_id, session_id=session_id)
        if session.version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SESSION_VERSION_CONFLICT",
                message="Customization session was modified concurrently; reload and retry.",
                headers={"Cache-Control": "private, no-store"},
            )
        if session.status == "archived":
            return session
        now = datetime.now(timezone.utc)
        archived = session.model_copy(
            update={
                "status": "archived",
                "archived_at": now,
                "version": session.version + 1,
                "updated_at": now,
            }
        )
        self._sessions[session_id] = archived
        self._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=session.current_revision_id,
                actor_user_id=user_id,
                event_type="session_archived",
                created_at=now,
            )
        )
        return archived.model_copy(update={"operation_availability": self._availability()})

    def list_events(self, *, user_id: UUID, session_id: UUID) -> list[DesignRevisionEventResponse]:
        self.get_session(user_id=user_id, session_id=session_id)
        return [e for e in self._events if e.customization_session_id == session_id]


class CustomizationOrchestrator:
    """Future async edit orchestrator (execution disabled in PART 14.1)."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    def submit_edit(self, req: DesignEditOperationRequest) -> None:
        CustomizationValidationService.require_operation_enabled(req, settings=self._settings)
        raise AppError(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            code="CUSTOMIZATION_EXECUTION_NOT_IMPLEMENTED",
            message="Live customization edit execution is deferred to later PART 14 milestones.",
            headers={"Cache-Control": "private, no-store"},
        )


class RoomCustomizationService:
    """Facade uniting session, revision, validation, and orchestration boundaries."""

    def __init__(self, settings: Settings) -> None:
        self.sessions = CustomizationSessionService(settings)
        self.orchestrator = CustomizationOrchestrator(settings)


class FurnitureSelectionContextValidator:
    """Validates temporary selection context against exact revision & catalogue eligibility.

    Never invokes paid AI recognition/generation and never requires a retailer offer
    merely to select an eligible visual reference product/variant/image.
    """

    @staticmethod
    def validate_context(
        *,
        user_id: UUID,
        session: CustomizationSessionResponse,
        revision: DesignRevisionResponse,
        expected_source_image_identity: str,
        recognized_objects_by_id: dict[str, Any],
        snap: _Snapshot | None,
        payload: FurnitureSelectionValidationRequest,
        settings: Settings,
        min_manual_size: float = MIN_MANUAL_SELECTION_SIZE,
    ) -> FurnitureSelectionValidationResponse:
        if session.user_id != user_id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="SESSION_NOT_FOUND",
                message="Customization session not found.",
                headers={"Cache-Control": "private, no-store"},
            )
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot accept new selections.",
                headers={"Cache-Control": "private, no-store"},
            )
        if revision.customization_session_id != session.id:
            raise AppError(
                status_code=status.HTTP_404_NOT_FOUND,
                code="REVISION_NOT_FOUND",
                message="Revision does not belong to this customization session.",
                headers={"Cache-Control": "private, no-store"},
            )
        if payload.source_revision_id != session.current_revision_id:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_REVISION_SELECTION",
                message="Selection references an outdated revision. Reload current revision before continuing.",
                headers={"Cache-Control": "private, no-store"},
            )
        if payload.generated_design_id != revision.generated_design_id:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="DESIGN_REVISION_MISMATCH",
                message="generated_design_id does not match the selected source revision.",
                headers={"Cache-Control": "private, no-store"},
            )
        if payload.source_image_identity != expected_source_image_identity:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="STALE_SOURCE_IMAGE",
                message="Source image identity no longer matches this revision.",
                headers={"Cache-Control": "private, no-store"},
            )

        warnings: list[str] = []
        stale_reasons: list[str] = []
        resolved_box = payload.normalized_bounding_box

        if payload.selection_type == "recognized_object":
            if revision.recognition_state in ("invalidated", "refresh_required"):
                stale_reasons.append(
                    "Recognition coordinates from an earlier revision are invalidated until re-analyzed."
                )
            obj_id = payload.recognized_object_id or ""
            rec_obj = recognized_objects_by_id.get(obj_id)
            if rec_obj is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="OBJECT_NOT_IN_REVISION",
                    message="Recognized object does not belong to the exact analyzed revision.",
                    headers={"Cache-Control": "private, no-store"},
                )
            if resolved_box is None and getattr(rec_obj, "bounding_box", None) is not None:
                resolved_box = rec_obj.bounding_box
            if resolved_box is None:
                warnings.append(
                    "Selected recognized object has no reliable bounding box; using object identity only."
                )
        else:
            assert payload.normalized_bounding_box is not None
            if (
                payload.normalized_bounding_box.width < min_manual_size
                or payload.normalized_bounding_box.height < min_manual_size
            ):
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="MANUAL_SELECTION_TOO_SMALL",
                    message=f"Manual selection must be at least {min_manual_size:.2f} normalized width and height.",
                    headers={"Cache-Control": "private, no-store"},
                )
            warnings.append(
                "Manual selection defines a user-drawn rectangular region — not an AI-recognized object or segmentation mask."
            )

        # Revalidate optional catalogue product, variant, and approved reference image (offer NOT required).
        if payload.selected_product_id is not None:
            if snap is None:
                raise AppError(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    code="CATALOGUE_UNAVAILABLE",
                    message="Catalogue snapshot is unavailable to verify the selected replacement product.",
                    headers={"Cache-Control": "private, no-store"},
                )
            pid = str(payload.selected_product_id)
            prod = next((p for p in snap.products if str(p["id"]) == pid), None)
            if prod is None:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INELIGIBLE_REPLACEMENT_PRODUCT",
                    message="Selected catalogue product is unpublished, archived, or otherwise ineligible.",
                    headers={"Cache-Control": "private, no-store"},
                )
            if payload.selected_variant_id is not None:
                vid = str(payload.selected_variant_id)
                variant = next(
                    (v for v in snap.variants_by_product.get(pid, ()) if str(v["id"]) == vid),
                    None,
                )
                if variant is None:
                    raise AppError(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="INVALID_PRODUCT_VARIANT",
                        message="Selected variant is inactive or does not belong to the selected product.",
                        headers={"Cache-Control": "private, no-store"},
                    )
            if payload.selected_reference_image_id is not None:
                img_id = str(payload.selected_reference_image_id)
                img_row = next(
                    (
                        img
                        for img in snap.images_by_product.get(pid, ())
                        if str(img.get("id")) == img_id
                        and img.get("media_status") == "ready"
                        and img.get("is_public_eligible") is True
                        and img.get("rights_status") in APPROVAL_RIGHTS_STATUSES
                    ),
                    None,
                )
                if img_row is None:
                    raise AppError(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        code="UNAUTHORIZED_REFERENCE_IMAGE",
                        message="Selected reference image is missing, unapproved, or lacks usage rights.",
                        headers={"Cache-Control": "private, no-store"},
                    )
            warnings.append(
                "Selected catalogue item is a visual reference only — it is not yet inserted into the room image."
            )

        availability = build_operation_availability(settings)
        if payload.requested_operation is not None:
            op_entry = next(
                (o for o in availability if o.operation_type == payload.requested_operation),
                None,
            )
            if op_entry is not None and not op_entry.enabled:
                warnings.append(f"{op_entry.label} is currently disabled: {op_entry.reason}")

        ctx = FurnitureSelectionContext(
            schema_version=SELECTION_CONTEXT_SCHEMA_VERSION,
            customization_session_id=session.id,
            source_revision_id=revision.id,
            generated_design_id=revision.generated_design_id,
            source_image_identity=expected_source_image_identity,
            selection_type=payload.selection_type,
            recognized_object_id=payload.recognized_object_id,
            normalized_bounding_box=resolved_box,
            selected_product_id=payload.selected_product_id,
            selected_variant_id=payload.selected_variant_id,
            selected_reference_image_id=payload.selected_reference_image_id,
            requested_operation=payload.requested_operation,
            created_at=datetime.now(timezone.utc),
        )
        return FurnitureSelectionValidationResponse(
            valid=len(stale_reasons) == 0,
            selection_context=ctx,
            operation_availability=availability,
            warnings=warnings,
            stale_reasons=stale_reasons,
            paid_ai_triggered=False,
        )
