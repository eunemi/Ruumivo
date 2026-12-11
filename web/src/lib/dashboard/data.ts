import { INTERIOR_STYLES } from "@/data/interior-styles";
import { extractFirstName, getUserInitials } from "@/lib/dashboard/formatters";
import { requireVerifiedProfile } from "@/lib/supabase/guards";
import { createSupabaseServerClient } from "@/lib/supabase/server";
import type {
  DashboardOverviewData,
  DashboardProjectSummary,
  DashboardProjectsLoadState,
} from "@/types/dashboard";
import type { InteriorStyle } from "@/types/interior-style";

const PREFERRED_DASHBOARD_STYLE_SLUGS = [
  "modern-indian",
  "japandi",
  "scandinavian",
  "contemporary",
] as const;

const DEFAULT_INSPIRATION_STYLES: ReadonlyArray<InteriorStyle> =
  PREFERRED_DASHBOARD_STYLE_SLUGS.map((slug) =>
    INTERIOR_STYLES.find((style) => style.slug === slug),
  ).filter((style): style is InteriorStyle => Boolean(style));

async function resolveCuratedStyles(
  supabase: Awaited<ReturnType<typeof createSupabaseServerClient>>,
): Promise<ReadonlyArray<InteriorStyle>> {
  // Check active catalog slugs when seeded in Supabase while keeping local photography fallback
  // without fabricating unverified database image paths.
  const { data: activeRows, error } = await supabase
    .from("interior_styles")
    .select("slug, name, description")
    .eq("is_active", true)
    .in("slug", [...PREFERRED_DASHBOARD_STYLE_SLUGS]);

  if (error || !activeRows || activeRows.length === 0) {
    return DEFAULT_INSPIRATION_STYLES;
  }

  const rowBySlug = new Map(activeRows.map((row) => [row.slug, row]));

  const merged = PREFERRED_DASHBOARD_STYLE_SLUGS.map((slug) => {
    const localStyle = INTERIOR_STYLES.find((item) => item.slug === slug);
    const dbStyle = rowBySlug.get(slug);
    if (!localStyle) {
      return null;
    }

    return dbStyle
      ? {
          ...localStyle,
          name: dbStyle.name,
          description: dbStyle.description,
        }
      : localStyle;
  }).filter((item): item is InteriorStyle => Boolean(item));

  return merged.length > 0 ? merged : DEFAULT_INSPIRATION_STYLES;
}

async function fetchUserProjectsAndMetrics(
  supabase: Awaited<ReturnType<typeof createSupabaseServerClient>>,
  userId: string,
): Promise<DashboardProjectsLoadState> {
  const [recentResult, totalResult, activeResult, draftResult] =
    await Promise.all([
      supabase
        .from("projects")
        .select("id, title, description, status, updated_at")
        .eq("user_id", userId)
        .order("updated_at", { ascending: false })
        .limit(4),
      supabase
        .from("projects")
        .select("id", { count: "exact", head: true })
        .eq("user_id", userId),
      supabase
        .from("projects")
        .select("id", { count: "exact", head: true })
        .eq("user_id", userId)
        .eq("status", "active"),
      supabase
        .from("projects")
        .select("id", { count: "exact", head: true })
        .eq("user_id", userId)
        .eq("status", "draft"),
    ]);

  if (
    recentResult.error ||
    totalResult.error ||
    activeResult.error ||
    draftResult.error
  ) {
    return {
      status: "error",
      message:
        "We could not load your projects right now. Please try refreshing the workspace.",
    };
  }

  const recentRows = recentResult.data ?? [];
  const roomCountsByProject = new Map<string, number>();

  if (recentRows.length > 0) {
    const projectIds = recentRows.map((project) => project.id);
    const { data: roomRows, error: roomsError } = await supabase
      .from("rooms")
      .select("project_id")
      .in("project_id", projectIds);

    if (roomsError) {
      return {
        status: "error",
        message:
          "We could not load room details for your projects right now. Please try refreshing.",
      };
    }

    for (const room of roomRows ?? []) {
      roomCountsByProject.set(
        room.project_id,
        (roomCountsByProject.get(room.project_id) ?? 0) + 1,
      );
    }
  }

  const projects: ReadonlyArray<DashboardProjectSummary> = recentRows.map(
    (project) => ({
      id: project.id,
      title: project.title,
      description: project.description,
      status: project.status,
      updatedAt: project.updated_at,
      roomCount: roomCountsByProject.get(project.id) ?? 0,
    }),
  );

  return {
    status: "ready",
    projects,
    metrics: {
      totalProjects: totalResult.count ?? 0,
      activeProjects: activeResult.count ?? 0,
      draftProjects: draftResult.count ?? 0,
    },
  };
}

/**
 * Loads server-verified user, RLS-authorized project summaries/metrics, and curated inspiration styles.
 * Independently enforces authentication before executing any database queries.
 */
export async function getDashboardOverviewData(): Promise<DashboardOverviewData> {
  const session = await requireVerifiedProfile({ nextPath: "/dashboard" });
  const supabase = await createSupabaseServerClient();

  const [projectsState, inspirationStyles] = await Promise.all([
    fetchUserProjectsAndMetrics(supabase, session.user.id),
    resolveCuratedStyles(supabase),
  ]);

  const firstName = extractFirstName(session.profile?.fullName);

  return {
    user: {
      displayName: session.displayName,
      firstName,
      initials: getUserInitials(session.displayName),
      email: session.user.email ?? null,
      preferredCurrency: session.profile?.preferredCurrency ?? "INR",
    },
    projectsState,
    inspirationStyles,
  };
}
