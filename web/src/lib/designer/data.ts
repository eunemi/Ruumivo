import {
  fetchFastApiServerJson,
  getConfiguredConsentPolicyVersion,
  isDesignerBackendConfigured,
} from "@/lib/designer/backend-proxy";
import { VERIFIED_LOCAL_STYLE_PREVIEWS } from "@/lib/designer/constants";
import { isDesignerCurrency, isValidUuid } from "@/lib/designer/validation";
import { requireVerifiedProfile } from "@/lib/supabase/guards";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type { DesignComparisonPageData } from "@/types/comparison";
import type {
  DesignerCurrency,
  DesignerPageData,
  DesignerRoomPickerProject,
  DesignerRoomSelectionData,
  DesignerStyleOption,
  GeneratedDesignListResponse,
  GenerationListResponse,
  RoomImageUrlResponse,
} from "@/types/designer";

function mapStyleRow(row: {
  readonly id: string;
  readonly slug: string;
  readonly name: string;
  readonly description: string;
  readonly category: "Indian" | "International" | "Aesthetic";
  readonly is_active: boolean;
  readonly sort_order: number;
}): DesignerStyleOption {
  return {
    id: row.id,
    slug: row.slug,
    name: row.name,
    description: row.description,
    category: row.category,
    previewImageSrc: VERIFIED_LOCAL_STYLE_PREVIEWS[row.slug] ?? null,
    isActive: row.is_active,
    sortOrder: row.sort_order,
  };
}

function formatBudgetValue(value: number | null): string | null {
  if (value === null || !Number.isFinite(value)) {
    return null;
  }
  return String(value);
}

export async function getDesignerRoomSelectionData(): Promise<DesignerRoomSelectionData> {
  const session = await requireVerifiedProfile({ nextPath: "/designer" });
  const supabase = await createSupabaseServerClient();
  const backendConfigured = isDesignerBackendConfigured();

  const { data: projectRows, error: projectsError } = await supabase
    .from("projects")
    .select("id, title, status, updated_at")
    .eq("user_id", session.user.id)
    .order("updated_at", { ascending: false })
    .limit(50);

  if (projectsError) {
    return {
      projects: [],
      loadError:
        "We could not load your projects right now. Please try refreshing the workspace.",
      backendConfigured,
    };
  }

  const projectsList = projectRows ?? [];
  if (projectsList.length === 0) {
    return {
      projects: [],
      loadError: null,
      backendConfigured,
    };
  }

  const projectIds = projectsList.map((project) => project.id);
  const { data: roomRows, error: roomsError } = await supabase
    .from("rooms")
    .select("id, project_id, name, room_type, original_image_path, updated_at")
    .in("project_id", projectIds)
    .order("updated_at", { ascending: false });

  if (roomsError) {
    return {
      projects: [],
      loadError:
        "We could not load your rooms right now. Please try refreshing the workspace.",
      backendConfigured,
    };
  }

  const roomsByProject = new Map<
    string,
    Array<DesignerRoomPickerProject["rooms"][number]>
  >();
  for (const room of roomRows ?? []) {
    const bucket = roomsByProject.get(room.project_id) ?? [];
    bucket.push({
      id: room.id,
      name: room.name,
      roomType: room.room_type,
      hasOriginalImage: Boolean(room.original_image_path),
      updatedAt: room.updated_at,
    });
    roomsByProject.set(room.project_id, bucket);
  }

  return {
    projects: projectsList.map((project) => ({
      id: project.id,
      title: project.title,
      status: project.status,
      rooms: roomsByProject.get(project.id) ?? [],
    })),
    loadError: null,
    backendConfigured,
  };
}

export type DesignerPageLoadResult =
  | { readonly status: "ready"; readonly data: DesignerPageData }
  | { readonly status: "not_found"; readonly message: string }
  | { readonly status: "error"; readonly message: string };

/**
 * Loads server-verified project/room ownership, catalog styles, and optional initial FastAPI
 * room media/history/design state. Never fabricates project, room, style, or AI records.
 */
export async function getDesignerPageData(
  projectId: string,
  roomId: string,
): Promise<DesignerPageLoadResult> {
  const safeNextPath =
    isValidUuid(projectId) && isValidUuid(roomId)
      ? `/projects/${projectId}/rooms/${roomId}/designer`
      : "/designer";

  const session = await requireVerifiedProfile({ nextPath: safeNextPath });

  if (!isValidUuid(projectId) || !isValidUuid(roomId)) {
    return {
      status: "not_found",
      message: "The requested project or room could not be found.",
    };
  }

  const supabase = await createSupabaseServerClient();

  const { data: projectRow, error: projectError } = await supabase
    .from("projects")
    .select("id, user_id, title, description, status")
    .eq("id", projectId)
    .eq("user_id", session.user.id)
    .maybeSingle();

  if (projectError) {
    return {
      status: "error",
      message:
        "We could not verify access to this project right now. Please try again.",
    };
  }

  if (!projectRow) {
    return {
      status: "not_found",
      message: "This room workspace was not found or you do not have access.",
    };
  }

  const { data: roomRow, error: roomError } = await supabase
    .from("rooms")
    .select(
      "id, project_id, name, room_type, original_image_path, preferred_style_id, budget_min, budget_max, currency, design_notes, updated_at",
    )
    .eq("id", roomId)
    .eq("project_id", projectRow.id)
    .maybeSingle();

  if (roomError) {
    return {
      status: "error",
      message: "We could not load this room right now. Please try again.",
    };
  }

  if (!roomRow) {
    return {
      status: "not_found",
      message: "This room workspace was not found or you do not have access.",
    };
  }

  const { data: activeStyleRows, error: stylesError } = await supabase
    .from("interior_styles")
    .select("id, slug, name, description, category, is_active, sort_order")
    .eq("is_active", true)
    .order("sort_order", { ascending: true })
    .order("name", { ascending: true });

  const activeStyles = (activeStyleRows ?? []).map(mapStyleRow);
  const stylesLoadError = stylesError
    ? "Interior style catalog could not be loaded right now."
    : null;

  let historicalSavedStyle: DesignerStyleOption | null = null;
  if (
    roomRow.preferred_style_id &&
    !activeStyles.some((style) => style.id === roomRow.preferred_style_id)
  ) {
    const { data: savedStyleRow } = await supabase
      .from("interior_styles")
      .select("id, slug, name, description, category, is_active, sort_order")
      .eq("id", roomRow.preferred_style_id)
      .maybeSingle();

    if (savedStyleRow) {
      historicalSavedStyle = mapStyleRow(savedStyleRow);
    }
  }

  const roomCurrency: DesignerCurrency = isDesignerCurrency(roomRow.currency)
    ? roomRow.currency
    : "INR";
  const userPreferredCurrency: DesignerCurrency =
    session.profile?.preferredCurrency &&
    isDesignerCurrency(session.profile.preferredCurrency)
      ? session.profile.preferredCurrency
      : roomCurrency;

  const backendConfigured = isDesignerBackendConfigured();
  let initialRoomImage: RoomImageUrlResponse | null = null;
  let initialGenerations: GenerationListResponse | null = null;
  let initialDesigns: GeneratedDesignListResponse | null = null;
  let initialBackendError: string | null = null;

  if (backendConfigured) {
    const {
      data: { session: authSession },
    } = await supabase.auth.getSession();

    if (authSession?.access_token) {
      const apiBase = `/api/v1/projects/${projectRow.id}/rooms/${roomRow.id}`;
      const [imageRes, gensRes, designsRes] = await Promise.all([
        roomRow.original_image_path
          ? fetchFastApiServerJson<RoomImageUrlResponse>(
              `${apiBase}/image`,
              authSession.access_token,
            )
          : Promise.resolve(null),
        fetchFastApiServerJson<GenerationListResponse>(
          `${apiBase}/generations?page=1&limit=10&sort_order=desc`,
          authSession.access_token,
        ),
        fetchFastApiServerJson<GeneratedDesignListResponse>(
          `${apiBase}/designs?page=1&limit=10`,
          authSession.access_token,
        ),
      ]);

      if (imageRes?.ok) {
        initialRoomImage = imageRes.data;
      }
      if (gensRes.ok) {
        initialGenerations = gensRes.data;
      }
      if (designsRes.ok) {
        initialDesigns = designsRes.data;
      }

      if (!gensRes.ok || !designsRes.ok) {
        initialBackendError =
          "Generation status and history could not be loaded from the backend right now.";
      }
    }
  }

  return {
    status: "ready",
    data: {
      project: {
        id: projectRow.id,
        title: projectRow.title,
        description: projectRow.description,
        status: projectRow.status,
      },
      room: {
        id: roomRow.id,
        projectId: roomRow.project_id,
        name: roomRow.name,
        roomType: roomRow.room_type,
        hasOriginalImage: Boolean(roomRow.original_image_path),
        preferredStyleId: roomRow.preferred_style_id,
        budgetMin: formatBudgetValue(roomRow.budget_min),
        budgetMax: formatBudgetValue(roomRow.budget_max),
        currency: roomCurrency,
        designNotes: roomRow.design_notes,
        updatedAt: roomRow.updated_at,
      },
      activeStyles,
      historicalSavedStyle,
      stylesLoadError,
      userPreferredCurrency,
      userPreferredLocale: session.profile?.preferredLocale ?? "en-IN",
      consentPolicyVersion: getConfiguredConsentPolicyVersion(),
      backendConfigured,
      initialRoomImage,
      initialGenerations,
      initialDesigns,
      initialBackendError,
    },
  };
}

export type DesignComparisonPageLoadResult =
  | { readonly status: "ready"; readonly data: DesignComparisonPageData }
  | { readonly status: "not_found"; readonly message: string }
  | { readonly status: "error"; readonly message: string };

/**
 * Server-side auth, ownership, and room-membership gate for `/projects/[projectId]/rooms/[roomId]/designs/[designId]`.
 * Design publication state and exact source revision are verified authoritatively by FastAPI.
 */
export async function getDesignComparisonPageData(
  projectId: string,
  roomId: string,
  designId: string,
): Promise<DesignComparisonPageLoadResult> {
  const safeNextPath =
    isValidUuid(projectId) && isValidUuid(roomId) && isValidUuid(designId)
      ? `/projects/${projectId}/rooms/${roomId}/designs/${designId}`
      : "/designer";

  const session = await requireVerifiedProfile({ nextPath: safeNextPath });

  if (
    !isValidUuid(projectId) ||
    !isValidUuid(roomId) ||
    !isValidUuid(designId)
  ) {
    return {
      status: "not_found",
      message: "The requested design comparison could not be found.",
    };
  }

  const supabase = await createSupabaseServerClient();

  const { data: projectRow, error: projectError } = await supabase
    .from("projects")
    .select("id, user_id, title, status")
    .eq("id", projectId)
    .eq("user_id", session.user.id)
    .maybeSingle();

  if (projectError) {
    return {
      status: "error",
      message:
        "We could not verify access to this project right now. Please try again.",
    };
  }

  if (!projectRow) {
    return {
      status: "not_found",
      message: "This design comparison was not found or you do not have access.",
    };
  }

  const { data: roomRow, error: roomError } = await supabase
    .from("rooms")
    .select("id, project_id, name")
    .eq("id", roomId)
    .eq("project_id", projectRow.id)
    .maybeSingle();

  if (roomError) {
    return {
      status: "error",
      message: "We could not load this room right now. Please try again.",
    };
  }

  if (!roomRow) {
    return {
      status: "not_found",
      message: "This design comparison was not found or you do not have access.",
    };
  }

  return {
    status: "ready",
    data: {
      projectId: projectRow.id,
      projectTitle: projectRow.title,
      projectStatus: projectRow.status,
      roomId: roomRow.id,
      roomName: roomRow.name,
      designId,
      backendConfigured: isDesignerBackendConfigured(),
    },
  };
}
