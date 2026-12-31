import {
  fetchFastApiServerJson,
  isDesignerBackendConfigured,
} from "@/lib/designer/backend-proxy";
import { isValidUuid } from "@/lib/designer/validation";
import { requireVerifiedProfile } from "@/lib/supabase/guards";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type {
  ModuleAvailabilityState,
  RoomWorkspacePageData,
  RoomWorkspaceSummaryResponse,
  WorkspaceAction,
  WorkspaceJourneyStep,
} from "@/types/room-workspace";

export type RoomWorkspaceLoadResult =
  | { readonly status: "ready"; readonly data: RoomWorkspacePageData }
  | { readonly status: "not_found"; readonly message: string }
  | { readonly status: "error"; readonly message: string };

/**
 * Loads server-verified project/room ownership via Supabase RLS and enriches with
 * FastAPI `GET /workspace-summary` when configured. Never fabricates AI, budget,
 * wishlist, or shopping counts when the aggregated backend is unavailable.
 */
export async function getRoomWorkspacePageData(
  projectId: string,
  roomId: string,
): Promise<RoomWorkspaceLoadResult> {
  const safeNextPath =
    isValidUuid(projectId) && isValidUuid(roomId)
      ? `/projects/${projectId}/rooms/${roomId}`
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
    .select("id, user_id, title, status")
    .eq("id", projectId)
    .eq("user_id", session.user.id)
    .maybeSingle();

  if (projectError) {
    return {
      status: "error",
      message: "We could not verify access to this project right now.",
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
      message: "We could not load this room right now.",
    };
  }

  if (!roomRow) {
    return {
      status: "not_found",
      message: "This room workspace was not found or you do not have access.",
    };
  }

  let styleName: string | null = null;
  if (roomRow.preferred_style_id) {
    const { data: styleRow } = await supabase
      .from("interior_styles")
      .select("name")
      .eq("id", roomRow.preferred_style_id)
      .maybeSingle();
    styleName = styleRow?.name ?? null;
  }

  const backendConfigured = isDesignerBackendConfigured();
  let liveSummaryUnavailableReason: string | null = null;

  if (backendConfigured) {
    const {
      data: { session: authSession },
    } = await supabase.auth.getSession();

    if (authSession?.access_token) {
      const apiRes = await fetchFastApiServerJson<RoomWorkspaceSummaryResponse>(
        `/api/v1/projects/${projectRow.id}/rooms/${roomRow.id}/workspace-summary`,
        authSession.access_token,
      );
      if (apiRes.ok) {
        return {
          status: "ready",
          data: {
            summary: apiRes.data,
            backendConnected: true,
            liveSummaryUnavailableReason: null,
          },
        };
      }
      liveSummaryUnavailableReason =
        apiRes.status === 503
          ? "Aggregated workspace backend is currently unavailable pending live service wiring."
          : "Aggregated room summary could not be loaded right now; showing verified room metadata only.";
    }
  } else {
    liveSummaryUnavailableReason =
      "FastAPI backend (RUUMIVO_API_BASE_URL) is not configured in this environment. Showing verified RLS room metadata only.";
  }

  const baseRoom = `/projects/${projectRow.id}/rooms/${roomRow.id}`;
  const designerHref = `${baseRoom}/designer`;
  const budgetHref = `${baseRoom}/budget`;
  const shoppingHref = `${baseRoom}/shopping-list`;
  const hasPhoto = Boolean(roomRow.original_image_path);
  const hasPrefs = Boolean(
    roomRow.preferred_style_id ||
      roomRow.budget_min !== null ||
      roomRow.budget_max !== null,
  );
  const isArchived = projectRow.status === "archived";

  const moduleAvailability: Record<string, ModuleAvailabilityState> = {
    source_image: {
      state: hasPhoto ? "ready" : "unavailable",
      message: hasPhoto
        ? "Room photo reference exists; signed preview requires FastAPI backend."
        : "No room photograph has been uploaded yet.",
    },
    ai_designer: {
      state: "unavailable",
      message: "Live AI generation status requires FastAPI backend wiring.",
    },
    customization: {
      state: "unavailable",
      message: "Revision history and customization require FastAPI backend wiring.",
    },
    furniture_discovery: {
      state: "unavailable",
      message: "Design recognition status requires FastAPI backend wiring; public catalogue browsing remains available.",
    },
    budget_planner: {
      state: "unavailable",
      message: "Room budget totals require FastAPI backend wiring.",
    },
    wishlist: {
      state: "unavailable",
      message: "Saved wishlist counts require FastAPI backend wiring.",
    },
    shopping_list: {
      state: "unavailable",
      message: "Shopping list totals require FastAPI backend wiring.",
    },
    price_comparison: {
      state: "ready",
      message: "Exact-variant retailer comparison is available on catalogue product pages.",
    },
    export_sharing: {
      state: "not_implemented",
      message: "PART 14.12 (Shopping List Export and Sharing) is not implemented yet.",
    },
  };

  const journeySteps: ReadonlyArray<WorkspaceJourneyStep> = [
    { id: "create_project", step_number: 1, label: "Create project", optional: false, status: "completed", href: "/dashboard", reason: null },
    { id: "select_room", step_number: 2, label: "Create or select room", optional: false, status: "completed", href: baseRoom, reason: null },
    { id: "upload_photo", step_number: 3, label: "Upload room photograph", optional: true, status: hasPhoto ? "completed" : "available", href: designerHref, reason: null },
    { id: "configure_preferences", step_number: 4, label: "Configure style, preferences, and budget", optional: true, status: hasPrefs ? "completed" : "available", href: designerHref, reason: null },
    { id: "generate_design", step_number: 5, label: "Generate AI room design", optional: true, status: "unavailable", href: designerHref, reason: "Requires FastAPI backend & approved AI provider." },
    { id: "compare_designs", step_number: 6, label: "Compare original and generated designs", optional: true, status: "unavailable", href: null, reason: "Requires FastAPI backend." },
    { id: "explore_variations", step_number: 7, label: "Explore design variations", optional: true, status: "unavailable", href: null, reason: "Requires FastAPI backend." },
    { id: "save_design", step_number: 8, label: "Save preferred design", optional: true, status: "unavailable", href: null, reason: "Requires FastAPI backend." },
    { id: "customize_furniture", step_number: 9, label: "Customize furniture and appearance", optional: true, status: "unavailable", href: null, reason: "Requires FastAPI backend & approved editing provider." },
    { id: "navigate_revisions", step_number: 10, label: "Navigate design revision history", optional: true, status: "unavailable", href: null, reason: "Requires FastAPI backend." },
    { id: "discover_furniture", step_number: 11, label: "Discover matching catalogue furniture", optional: true, status: "available", href: "/furniture/search", reason: null },
    { id: "compare_alternatives", step_number: 12, label: "Compare affordable alternatives", optional: true, status: "available", href: "/furniture/search", reason: null },
    { id: "configure_budget", step_number: 13, label: "Configure room furnishing budget", optional: true, status: "unavailable", href: budgetHref, reason: "Requires FastAPI backend." },
    { id: "save_wishlist", step_number: 14, label: "Save preferred furniture to wishlist", optional: true, status: "unavailable", href: "/wishlist", reason: "Requires FastAPI backend." },
    { id: "build_shopping_list", step_number: 15, label: "Build room shopping list", optional: true, status: "unavailable", href: shoppingHref, reason: "Requires FastAPI backend." },
    { id: "compare_retailer_offers", step_number: 16, label: "Compare eligible retailer offers", optional: true, status: "available", href: "/furniture/search", reason: null },
    { id: "track_purchases", step_number: 17, label: "Track purchases", optional: true, status: "unavailable", href: shoppingHref, reason: "Requires FastAPI backend." },
    { id: "export_share_plan", step_number: 18, label: "Export or securely share furnishing plan", optional: true, status: "not_implemented", href: null, reason: "PART 14.12 is not implemented yet." },
  ];

  const availableActions: ReadonlyArray<WorkspaceAction> = [
    {
      id: "continue_designing",
      label: isArchived ? "View Room History" : "Continue designing",
      description: "Open the AI Room Designer to review room photo and preferences.",
      enabled: true,
      href: designerHref,
      reason: null,
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "view_generated_design",
      label: "View generated design",
      description: "Available once generated designs exist and backend is connected.",
      enabled: false,
      href: null,
      reason: "Connect FastAPI backend to load generated designs.",
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "customize_design",
      label: "Customize this design",
      description: "Available once a room design exists and backend is connected.",
      enabled: false,
      href: null,
      reason: "Connect FastAPI backend and select a design first.",
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "discover_furniture",
      label: "Discover matching furniture",
      description: "Browse published catalogue furniture immediately without AI generation.",
      enabled: true,
      href: "/furniture/search",
      reason: null,
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "plan_budget",
      label: "Plan furnishing budget",
      description: "Open the room budget planner route.",
      enabled: true,
      href: budgetHref,
      reason: null,
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "build_shopping_list",
      label: "Build shopping list",
      description: "Open the room shopping list route.",
      enabled: true,
      href: shoppingHref,
      reason: null,
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "compare_retailer_offers",
      label: "Compare retailer offers",
      description: "Compare exact-variant verified-domain offers in the catalogue.",
      enabled: true,
      href: "/furniture/search",
      reason: null,
      requires_confirmation: false,
      paid_ai_operation: false,
    },
    {
      id: "export_furnishing_plan",
      label: "Export furnishing plan",
      description: "Export or share plans once PART 14.12 is implemented.",
      enabled: false,
      href: null,
      reason: "PART 14.12 (Shopping List Export and Sharing) is not implemented yet.",
      requires_confirmation: false,
      paid_ai_operation: false,
    },
  ];

  const fallbackSummary: RoomWorkspaceSummaryResponse = {
    room: {
      project_id: projectRow.id,
      project_title: projectRow.title,
      project_status: projectRow.status,
      room_id: roomRow.id,
      room_name: roomRow.name,
      room_type: roomRow.room_type,
      preferred_style_id: roomRow.preferred_style_id,
      preferred_style_name: styleName,
      budget_min: roomRow.budget_min !== null ? String(roomRow.budget_min) : null,
      budget_max: roomRow.budget_max !== null ? String(roomRow.budget_max) : null,
      currency: roomRow.currency ?? "INR",
      has_design_notes: Boolean(roomRow.design_notes?.trim()),
      updated_at: roomRow.updated_at,
    },
    source_image: {
      has_image: hasPhoto,
      version_id: null,
      uploaded_at: null,
      availability_status: hasPhoto ? "available" : "missing",
    },
    design_summary: null,
    customization_summary: null,
    furniture_discovery_summary: null,
    budget_summary: null,
    wishlist_summary: null,
    shopping_summary: null,
    active_jobs: [],
    journey_steps: journeySteps,
    available_actions: availableActions,
    module_availability: moduleAvailability,
    generated_at: new Date().toISOString(),
    paid_ai_triggered: false,
  };

  return {
    status: "ready",
    data: {
      summary: fallbackSummary,
      backendConnected: false,
      liveSummaryUnavailableReason,
    },
  };
}
