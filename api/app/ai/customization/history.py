"""Design Revision History, Undo/Redo, Branching & Restoration services (PART 14.6).

Extends the existing immutable branching revision foundation (`CustomizationSessionService`
and `DesignRevisionService`) without duplicating revision rows, overwriting generated
images, bypassing optimistic concurrency, or initiating any paid AI requests.

Service boundaries:
  - `RevisionHistoryService`
  - `RevisionBranchService`
  - `RevisionNavigationService`
  - `RevisionRestorationService`
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID, uuid4

from fastapi import status
from pydantic import BaseModel, ConfigDict, Field

from app.ai.customization.contracts import (
    CustomizationOperationType,
    CustomizationSessionResponse,
    DesignRevisionEventResponse,
    DesignRevisionStatus,
    RecognitionRefreshState,
)
from app.ai.customization.services import CustomizationSessionService
from app.core.errors import AppError

NavigationEventType = Literal["revision_undone", "revision_redone", "revision_restored"]

OPERATION_DESCRIPTIONS: dict[str, str] = {
    "initial": "Initial AI-generated design",
    "replace_furniture": "Furniture replacement",
    "add_furniture": "Furniture addition",
    "remove_furniture": "Furniture removal",
    "change_color": "Color customization",
    "change_material": "Material customization",
    "change_texture": "Texture customization",
    "change_finish": "Finish customization",
    "adjust_furniture_placement": "Placement adjustment",
    "adjust_decor": "Decor adjustment",
}


def _headers() -> dict[str, str]:
    return {"Cache-Control": "private, no-store"}


def derive_operation_description(
    *,
    operation_type: CustomizationOperationType | None,
    is_initial_revision: bool,
) -> str:
    """Derives an honest human-readable description strictly from validated metadata."""
    if is_initial_revision:
        return OPERATION_DESCRIPTIONS["initial"]
    if operation_type is None:
        return "Customization revision"
    return OPERATION_DESCRIPTIONS.get(operation_type, "Customization revision")


@dataclass(frozen=True, slots=True)
class RevisionEvaluationMeta:
    """Safe summary metadata referencing validated edit & evaluation records."""

    operation_type: CustomizationOperationType | None = None
    edit_request_id: UUID | None = None
    geometry_evaluation_status: str = "not_evaluated"
    edit_quality_status: str = "not_evaluated"
    image_available_override: bool | None = None


class RevisionHistoryItem(BaseModel):
    """Safe, leak-free revision metadata (never exposes Storage paths or raw prompts)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    customization_session_id: UUID
    parent_revision_id: UUID | None = None
    generated_design_id: UUID
    edit_request_id: UUID | None = None
    revision_number: int = Field(ge=1)
    operation_type: CustomizationOperationType | None = None
    operation_description: str
    revision_status: DesignRevisionStatus
    is_initial_revision: bool
    recognition_state: RecognitionRefreshState
    image_available: bool
    geometry_evaluation_status: str = "not_evaluated"
    edit_quality_status: str = "not_evaluated"
    eligible_child_ids: list[UUID] = Field(default_factory=list)
    created_by: UUID
    created_at: datetime


class PaginatedRevisionHistoryResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: UUID
    current_revision_id: UUID | None = None
    session_version: int = Field(ge=1)
    total_count: int = Field(ge=0)
    offset: int = Field(ge=0)
    limit: int = Field(ge=1, le=50)
    has_more: bool
    items: list[RevisionHistoryItem] = Field(default_factory=list)
    paid_ai_triggered: bool = False


class RevisionTreeNode(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    revision: RevisionHistoryItem
    depth: int = Field(ge=0)
    child_count: int = Field(ge=0)
    has_more_children: bool = False
    children: list[RevisionTreeNode] = Field(default_factory=list)


class RevisionTreeResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: UUID
    current_revision_id: UUID | None = None
    session_version: int = Field(ge=1)
    root_nodes: list[RevisionTreeNode] = Field(default_factory=list)
    total_nodes: int = Field(ge=0)
    truncated: bool = False
    paid_ai_triggered: bool = False


class RevisionNavigationStateResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session_id: UUID
    session_status: Literal["active", "archived"]
    session_version: int = Field(ge=1)
    current_revision_id: UUID | None = None
    parent_revision_id: UUID | None = None
    eligible_child_revisions: list[RevisionHistoryItem] = Field(default_factory=list)
    undo_available: bool = False
    redo_available: bool = False
    redo_target_revision_id: UUID | None = None
    redo_ambiguous: bool = False
    paid_ai_triggered: bool = False


class UndoRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class RedoRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)
    target_revision_id: UUID | None = None


class RevisionNavigationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    session: CustomizationSessionResponse
    navigation_state: RevisionNavigationStateResponse
    previous_revision_id: UUID
    event_type: NavigationEventType
    paid_ai_triggered: bool = False
    credits_refunded: bool = False


class _RevisionNavigationStateStore:
    """In-memory metadata & active redo path store paired with `CustomizationSessionService`."""

    def __init__(self) -> None:
        self.meta_by_revision: dict[UUID, RevisionEvaluationMeta] = {}
        self.last_child_by_session_parent: dict[tuple[UUID, UUID], UUID] = {}


class RevisionHistoryService:
    """Read-only, bounded pagination & safe metadata enrichment for revision history."""

    def __init__(
        self,
        sessions: CustomizationSessionService,
        store: _RevisionNavigationStateStore | None = None,
    ) -> None:
        self._sessions = sessions
        self._store = store or _RevisionNavigationStateStore()

    def register_revision_meta(self, revision_id: UUID, meta: RevisionEvaluationMeta) -> None:
        self._store.meta_by_revision[revision_id] = meta

    def _is_image_available(self, design_id: UUID, meta: RevisionEvaluationMeta | None) -> bool:
        if meta is not None and meta.image_available_override is not None:
            return meta.image_available_override
        design = self._sessions._designs.get(design_id)
        return (
            design is not None
            and design.deleted_at is None
            and design.publication_status == "available"
        )

    def _build_item(self, rev_id: UUID, all_revs_list: list) -> RevisionHistoryItem:
        rev = self._sessions._revisions[rev_id]
        meta = self._store.meta_by_revision.get(rev_id)
        eligible_children = [
            c.id
            for c in all_revs_list
            if c.parent_revision_id == rev_id
            and c.revision_status == "available"
            and self._is_image_available(c.generated_design_id, self._store.meta_by_revision.get(c.id))
        ]
        op_type = meta.operation_type if meta else None
        return RevisionHistoryItem(
            id=rev.id,
            customization_session_id=rev.customization_session_id,
            parent_revision_id=rev.parent_revision_id,
            generated_design_id=rev.generated_design_id,
            edit_request_id=meta.edit_request_id if meta and meta.edit_request_id else rev.edit_request_id,
            revision_number=rev.revision_number,
            operation_type=op_type,
            operation_description=derive_operation_description(
                operation_type=op_type,
                is_initial_revision=rev.is_initial_revision,
            ),
            revision_status=rev.revision_status,
            is_initial_revision=rev.is_initial_revision,
            recognition_state=rev.recognition_state,
            image_available=self._is_image_available(rev.generated_design_id, meta),
            geometry_evaluation_status=meta.geometry_evaluation_status if meta else "not_evaluated",
            edit_quality_status=meta.edit_quality_status if meta else "not_evaluated",
            eligible_child_ids=eligible_children,
            created_by=rev.created_by,
            created_at=rev.created_at,
        )

    def list_history(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        offset: int = 0,
        limit: int = 20,
    ) -> PaginatedRevisionHistoryResponse:
        session = self._sessions.get_session(user_id=user_id, session_id=session_id)
        if offset < 0 or not (1 <= limit <= 50):
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="INVALID_PAGINATION",
                message="Pagination requires offset >= 0 and 1 <= limit <= 50.",
                headers=_headers(),
            )
        revs = sorted(
            (r for r in self._sessions._revisions.values() if r.customization_session_id == session_id),
            key=lambda r: r.revision_number,
        )
        page = revs[offset : offset + limit]
        return PaginatedRevisionHistoryResponse(
            session_id=session.id,
            current_revision_id=session.current_revision_id,
            session_version=session.version,
            total_count=len(revs),
            offset=offset,
            limit=limit,
            has_more=(offset + len(page)) < len(revs),
            items=[self._build_item(r.id, revs) for r in page],
        )

    def get_item(self, *, user_id: UUID, session_id: UUID, revision_id: UUID) -> RevisionHistoryItem:
        self._sessions.get_revision(user_id=user_id, session_id=session_id, revision_id=revision_id)
        revs = sorted(
            (r for r in self._sessions._revisions.values() if r.customization_session_id == session_id),
            key=lambda r: r.revision_number,
        )
        return self._build_item(revision_id, revs)


class RevisionBranchService:
    """Bounded DAG revision tree & lazy branch retrieval (never truncates branches)."""

    def __init__(self, history: RevisionHistoryService) -> None:
        self._history = history

    def get_revision_tree(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        root_revision_id: UUID | None = None,
        max_depth: int = 8,
        max_nodes: int = 100,
    ) -> RevisionTreeResponse:
        session = self._history._sessions.get_session(user_id=user_id, session_id=session_id)
        max_depth = max(1, min(max_depth, 20))
        max_nodes = max(1, min(max_nodes, 200))
        revs = sorted(
            (
                r
                for r in self._history._sessions._revisions.values()
                if r.customization_session_id == session_id
            ),
            key=lambda r: r.revision_number,
        )
        children_map: dict[UUID | None, list] = {}
        for r in revs:
            children_map.setdefault(r.parent_revision_id, []).append(r)

        if root_revision_id is not None:
            root_rev = self._history._sessions.get_revision(
                user_id=user_id, session_id=session_id, revision_id=root_revision_id
            )
            roots = [root_rev]
        else:
            roots = children_map.get(None, [])

        visited = 0
        truncated = False

        def build(rev_obj, depth: int) -> RevisionTreeNode:
            nonlocal visited, truncated
            visited += 1
            raw_children = children_map.get(rev_obj.id, [])
            child_nodes: list[RevisionTreeNode] = []
            has_more_children = False
            if depth < max_depth:
                for ch in raw_children:
                    if visited >= max_nodes:
                        truncated = True
                        has_more_children = True
                        break
                    child_nodes.append(build(ch, depth + 1))
            elif raw_children:
                truncated = True
                has_more_children = True
            return RevisionTreeNode(
                revision=self._history._build_item(rev_obj.id, revs),
                depth=depth,
                child_count=len(raw_children),
                has_more_children=has_more_children,
                children=child_nodes,
            )

        root_nodes: list[RevisionTreeNode] = []
        for root in roots:
            if visited >= max_nodes:
                truncated = True
                break
            root_nodes.append(build(root, 0))

        return RevisionTreeResponse(
            session_id=session.id,
            current_revision_id=session.current_revision_id,
            session_version=session.version,
            root_nodes=root_nodes,
            total_nodes=visited,
            truncated=truncated,
        )


class RevisionNavigationService:
    """Server-authoritative Undo, Redo, and active navigation path state (zero AI calls)."""

    def __init__(
        self,
        sessions: CustomizationSessionService,
        history: RevisionHistoryService,
    ) -> None:
        self._sessions = sessions
        self._history = history
        self._store = history._store

    def get_navigation_state(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
    ) -> RevisionNavigationStateResponse:
        session = self._sessions.get_session(user_id=user_id, session_id=session_id)
        revs = sorted(
            (r for r in self._sessions._revisions.values() if r.customization_session_id == session_id),
            key=lambda r: r.revision_number,
        )
        cur_id = session.current_revision_id
        cur_rev = self._sessions._revisions.get(cur_id) if cur_id else None

        parent_id: UUID | None = None
        undo_ok = False
        if cur_rev is not None and cur_rev.parent_revision_id is not None:
            parent_rev = self._sessions._revisions.get(cur_rev.parent_revision_id)
            if (
                parent_rev is not None
                and parent_rev.customization_session_id == session_id
                and parent_rev.revision_status == "available"
                and self._history._is_image_available(
                    parent_rev.generated_design_id, self._store.meta_by_revision.get(parent_rev.id)
                )
            ):
                parent_id = parent_rev.id
                undo_ok = session.status == "active"

        eligible_children = [
            self._history._build_item(r.id, revs)
            for r in revs
            if cur_id is not None
            and r.parent_revision_id == cur_id
            and r.revision_status == "available"
            and self._history._is_image_available(
                r.generated_design_id, self._store.meta_by_revision.get(r.id)
            )
        ]

        redo_target: UUID | None = None
        redo_ambiguous = False
        if session.status == "active" and eligible_children:
            if len(eligible_children) == 1:
                redo_target = eligible_children[0].id
            else:
                remembered = (
                    self._store.last_child_by_session_parent.get((session_id, cur_id))
                    if cur_id
                    else None
                )
                if remembered is not None and any(c.id == remembered for c in eligible_children):
                    redo_target = remembered
                else:
                    redo_ambiguous = True

        return RevisionNavigationStateResponse(
            session_id=session.id,
            session_status=session.status,
            session_version=session.version,
            current_revision_id=cur_id,
            parent_revision_id=parent_id,
            eligible_child_revisions=eligible_children,
            undo_available=undo_ok,
            redo_available=session.status == "active" and len(eligible_children) > 0,
            redo_target_revision_id=redo_target,
            redo_ambiguous=redo_ambiguous,
        )

    def _apply_navigation(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        target_revision_id: UUID,
        expected_version: int,
        event_type: NavigationEventType,
        remember_edge: tuple[UUID, UUID] | None = None,
    ) -> RevisionNavigationResult:
        session = self._sessions.get_session(user_id=user_id, session_id=session_id)
        if session.status != "active":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="SESSION_ARCHIVED",
                message="Archived customization sessions cannot navigate revisions.",
                headers=_headers(),
            )
        if session.version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SESSION_VERSION_CONFLICT",
                message="Customization session changed concurrently; reload navigation state and retry.",
                headers=_headers(),
            )
        prev_id = session.current_revision_id
        assert prev_id is not None

        target_rev = self._sessions.get_revision(
            user_id=user_id, session_id=session_id, revision_id=target_revision_id
        )
        if target_rev.revision_status != "available":
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="REVISION_NOT_AVAILABLE",
                message="Only available revisions can become the active revision.",
                headers=_headers(),
            )
        if not self._history._is_image_available(
            target_rev.generated_design_id, self._store.meta_by_revision.get(target_rev.id)
        ):
            raise AppError(
                status_code=status.HTTP_410_GONE,
                code="REVISION_IMAGE_UNAVAILABLE",
                message="Target revision image is unavailable due to deletion or policy changes.",
                headers=_headers(),
            )

        now = datetime.now(timezone.utc)
        if remember_edge is not None:
            self._store.last_child_by_session_parent[(session_id, remember_edge[0])] = remember_edge[1]
        updated = session.model_copy(
            update={
                "current_revision_id": target_revision_id,
                "version": session.version + 1,
                "updated_at": now,
            }
        )
        self._sessions._sessions[session_id] = updated
        self._sessions._events.append(
            DesignRevisionEventResponse(
                id=uuid4(),
                customization_session_id=session_id,
                revision_id=target_revision_id,
                actor_user_id=user_id,
                event_type=event_type,
                created_at=now,
            )
        )
        state = self.get_navigation_state(user_id=user_id, session_id=session_id)
        return RevisionNavigationResult(
            session=updated.model_copy(update={"operation_availability": self._sessions._availability()}),
            navigation_state=state,
            previous_revision_id=prev_id,
            event_type=event_type,
        )

    def undo(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        expected_version: int,
    ) -> RevisionNavigationResult:
        state = self.get_navigation_state(user_id=user_id, session_id=session_id)
        if state.session_version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SESSION_VERSION_CONFLICT",
                message="Customization session changed concurrently; reload navigation state and retry.",
                headers=_headers(),
            )
        if not state.undo_available or state.parent_revision_id is None or state.current_revision_id is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="UNDO_UNAVAILABLE",
                message="No eligible parent revision exists to undo to.",
                headers=_headers(),
            )
        return self._apply_navigation(
            user_id=user_id,
            session_id=session_id,
            target_revision_id=state.parent_revision_id,
            expected_version=expected_version,
            event_type="revision_undone",
            remember_edge=(state.parent_revision_id, state.current_revision_id),
        )

    def redo(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        expected_version: int,
        target_revision_id: UUID | None = None,
    ) -> RevisionNavigationResult:
        state = self.get_navigation_state(user_id=user_id, session_id=session_id)
        if state.session_version != expected_version:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="SESSION_VERSION_CONFLICT",
                message="Customization session changed concurrently; reload navigation state and retry.",
                headers=_headers(),
            )
        if not state.redo_available or state.current_revision_id is None:
            raise AppError(
                status_code=status.HTTP_400_BAD_REQUEST,
                code="REDO_UNAVAILABLE",
                message="No eligible child revision exists to redo to.",
                headers=_headers(),
            )

        eligible_ids = {c.id for c in state.eligible_child_revisions}
        if target_revision_id is not None:
            if target_revision_id not in eligible_ids:
                raise AppError(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    code="INVALID_REDO_TARGET",
                    message="Requested redo target is not an eligible child of the current revision.",
                    headers=_headers(),
                )
            chosen = target_revision_id
        elif state.redo_target_revision_id is not None:
            chosen = state.redo_target_revision_id
        else:
            raise AppError(
                status_code=status.HTTP_409_CONFLICT,
                code="REDO_BRANCH_AMBIGUOUS",
                message="Multiple child branches exist; specify target_revision_id to redo.",
                headers=_headers(),
            )

        return self._apply_navigation(
            user_id=user_id,
            session_id=session_id,
            target_revision_id=chosen,
            expected_version=expected_version,
            event_type="revision_redone",
            remember_edge=(state.current_revision_id, chosen),
        )


class RevisionRestorationService:
    """Restores any eligible historical revision non-destructively (zero copies, zero AI)."""

    def __init__(self, navigation: RevisionNavigationService) -> None:
        self._navigation = navigation

    def restore_revision(
        self,
        *,
        user_id: UUID,
        session_id: UUID,
        revision_id: UUID,
        expected_version: int,
    ) -> RevisionNavigationResult:
        rev = self._navigation._sessions.get_revision(
            user_id=user_id, session_id=session_id, revision_id=revision_id
        )
        edge = (rev.parent_revision_id, rev.id) if rev.parent_revision_id is not None else None
        return self._navigation._apply_navigation(
            user_id=user_id,
            session_id=session_id,
            target_revision_id=revision_id,
            expected_version=expected_version,
            event_type="revision_restored",
            remember_edge=edge,
        )
