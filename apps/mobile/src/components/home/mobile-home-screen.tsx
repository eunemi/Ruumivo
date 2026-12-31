import { router } from "expo-router";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { FlatList, RefreshControl, ScrollView, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import type { QuickActionDefinition } from "../../config/navigation";
import { useAuth } from "../../providers/mobile-auth-provider";
import { MobileApiClient } from "../../services/api-client";
import {
  MobileDashboardService,
  createInitialDashboardSnapshot,
} from "../../services/mobile-dashboard";
import { useTheme } from "../../theme";
import type {
  ContinueDesigningItem,
  FurnitureDiscoveryItem,
  InteriorStyleItem,
  MobileDashboardSnapshot,
  RecentProjectItem,
  SavedDesignItem,
} from "../../types/dashboard";
import { MobileLogger } from "../../utils/logger";
import { ConfigErrorState } from "../config-error-state";
import { InlineAlert, OfflineState } from "../ui";
import { ContinueDesigningCard } from "./continue-designing-card";
import { FeaturedDesignCard } from "./featured-design-card";
import { FurnitureDiscoveryCarousel } from "./furniture-discovery-carousel";
import { HomeScreenEmptyState } from "./home-screen-empty-state";
import { HomeScreenErrorState } from "./home-screen-error-state";
import { HomeScreenSkeleton } from "./home-screen-skeleton";
import { HomeSectionHeader } from "./home-section-header";
import { InteriorStyleCarousel } from "./interior-style-carousel";
import { MobileAppHeader } from "./mobile-app-header";
import { QuickActionGrid } from "./quick-action-grid";
import { RecentProjectCard } from "./recent-project-card";
import { SavedDesignPreview } from "./saved-design-preview";

function extractUserMetaString(
  meta: Record<string, unknown> | undefined,
  key: string,
): string | null {
  const val = meta?.[key];
  return typeof val === "string" && val.trim() ? val.trim() : null;
}

/**
 * Authenticated Ruumivo Mobile Home Screen & Personalized Dashboard.
 *
 * Uses a single vertical ScrollView with bounded horizontal FlatLists
 * (zero nested vertical scroll containers), real backend services only,
 * pull-to-refresh, partial failure isolation, and strict account-switch cleanup.
 */
export function MobileHomeScreen() {
  const { theme } = useTheme();
  const { status, user, config, authenticatedApi } = useAuth();
  const userId = status === "authenticated" && user ? user.id : null;
  const userMeta = user?.user_metadata as Record<string, unknown> | undefined;
  const fullName = extractUserMetaString(userMeta, "full_name");
  const avatarUrl = extractUserMetaString(userMeta, "avatar_url");
  const preferredCurrency =
    extractUserMetaString(userMeta, "preferred_currency") ?? "INR";

  const publicApi = useMemo(() => {
    if (!config.apiBaseUrl) return null;
    return new MobileApiClient({
      baseUrl: config.apiBaseUrl,
      logger: new MobileLogger(config.isDevelopment),
    });
  }, [config.apiBaseUrl, config.isDevelopment]);

  const service = useMemo(
    () =>
      new MobileDashboardService({
        authenticatedApi,
        publicApi,
        logger: new MobileLogger(config.isDevelopment),
        allowLoopbackImageHttp: config.isDevelopment,
      }),
    [authenticatedApi, publicApi, config.isDevelopment],
  );

  const [snapshot, setSnapshot] = useState<MobileDashboardSnapshot>(() =>
    createInitialDashboardSnapshot(
      userId,
      config.apiBaseUrl ? "loading" : "unconfigured",
    ),
  );
  const [initialLoading, setInitialLoading] = useState<boolean>(
    Boolean(config.apiBaseUrl),
  );
  const [refreshing, setRefreshing] = useState(false);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      service.cancelActive();
    };
  }, [service]);

  const loadDashboard = useCallback(
    async (forceRefresh = false) => {
      if (!forceRefresh) {
        const cached = service.getSnapshotForUser(userId);
        if (cached && mountedRef.current) {
          setSnapshot(cached);
          setInitialLoading(false);
          return;
        }
      }

      if (forceRefresh) {
        setRefreshing(true);
      } else {
        setInitialLoading(Boolean(config.apiBaseUrl));
      }

      const next = await service.load({
        userId,
        currency: preferredCurrency,
        forceRefresh,
      });

      if (!mountedRef.current) return;
      if (next) {
        setSnapshot(next);
      }
      setInitialLoading(false);
      setRefreshing(false);
    },
    [service, userId, preferredCurrency, config.apiBaseUrl],
  );

  // Immediately clear private cached records & re-fetch whenever account changes or signs out.
  useEffect(() => {
    service.resetForUser(userId);
    setSnapshot(
      createInitialDashboardSnapshot(
        userId,
        config.apiBaseUrl ? "loading" : "unconfigured",
      ),
    );
    void loadDashboard(false);
  }, [service, userId, config.apiBaseUrl, loadDashboard]);

  const handleOpenDesign = useCallback((styleSlug?: string) => {
    if (styleSlug) {
      router.push({ pathname: "/(tabs)/design", params: { style: styleSlug } });
      return;
    }
    router.push("/(tabs)/design");
  }, []);

  const handleOpenProjects = useCallback(() => {
    router.push("/(tabs)/projects");
  }, []);

  const handleOpenDiscover = useCallback((styleSlug?: string) => {
    if (styleSlug) {
      router.push({ pathname: "/(tabs)/discover", params: { style: styleSlug } });
      return;
    }
    router.push("/(tabs)/discover");
  }, []);

  const handleOpenProfile = useCallback(() => {
    router.push("/(tabs)/profile");
  }, []);

  const handleQuickAction = useCallback((action: QuickActionDefinition) => {
    if (!action.available || !action.href) return;
    router.push(action.href);
  }, []);

  const handleContinueRoom = useCallback((item: ContinueDesigningItem) => {
    router.push({
      pathname: "/(tabs)/projects",
      params: { projectId: item.projectId, roomId: item.roomId },
    });
  }, []);

  const handleProjectPress = useCallback((project: RecentProjectItem) => {
    router.push({
      pathname: "/(tabs)/projects",
      params: { projectId: project.id },
    });
  }, []);

  const handleStyleSelect = useCallback(
    (style: InteriorStyleItem) => {
      handleOpenDesign(style.slug);
    },
    [handleOpenDesign],
  );

  const handleSavedDesignPress = useCallback((design: SavedDesignItem) => {
    router.push({
      pathname: "/(tabs)/projects",
      params: { projectId: design.projectId, roomId: design.roomId },
    });
  }, []);

  const handleProductPress = useCallback((product: FurnitureDiscoveryItem) => {
    router.push({
      pathname: "/(tabs)/discover",
      params: { product: product.slug },
    });
  }, []);

  const refreshRoomThumb = useCallback(
    async (item: ContinueDesigningItem) => {
      if (!userId) return null;
      return service.refreshRoomThumbnail(userId, item.projectId, item.roomId);
    },
    [service, userId],
  );

  const refreshDesignThumb = useCallback(
    async (design: SavedDesignItem) => {
      if (!userId) return null;
      return service.refreshDesignThumbnail(
        userId,
        design.projectId,
        design.roomId,
        design.designId,
      );
    },
    [service, userId],
  );

  const isAuthUnconfigured = status === "unavailable";

  return (
    <SafeAreaView
      edges={["top", "left", "right"]}
      style={{ flex: 1, backgroundColor: theme.colors.background }}
    >
      <ScrollView
        contentContainerStyle={{
          width: "100%",
          maxWidth: theme.layout.maxContentWidth,
          alignSelf: "center",
          paddingHorizontal: theme.layout.screenPaddingHorizontal,
          paddingTop: theme.spacing.md,
          paddingBottom: theme.spacing.xxl,
          gap: theme.spacing.xl,
        }}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => void loadDashboard(true)}
            tintColor={theme.colors.primary}
            colors={[theme.colors.primary]}
          />
        }
      >
        {/* Section A — Personalized header (zero notification bell, zero location perms) */}
        <MobileAppHeader
          fullName={fullName}
          email={user?.email ?? null}
          avatarUrl={avatarUrl}
          onProfilePress={handleOpenProfile}
        />

        <ConfigErrorState errors={config.errors} />

        {isAuthUnconfigured ? (
          <InlineAlert
            tone="warning"
            title="Authentication Backend Unconfigured"
            message="Configure EXPO_PUBLIC_SUPABASE_URL, EXPO_PUBLIC_SUPABASE_PUBLISHABLE_KEY, and EXPO_PUBLIC_API_BASE_URL in apps/mobile/.env.local to load your private studio data."
          />
        ) : null}

        {snapshot.sessionExpired ? (
          <InlineAlert
            tone="error"
            title="Session Expired"
            message="Please sign in again to refresh your private projects and designs."
            actionLabel="Sign In"
            onAction={() => router.replace("/(auth)/login")}
          />
        ) : null}

        {snapshot.isOffline ? (
          <OfflineState
            title="You appear to be offline"
            message="Some sections could not be reached. Pull down or tap retry once your connection returns."
            actionLabel="Retry"
            onAction={() => void loadDashboard(true)}
          />
        ) : null}

        {/* Section B — Featured design action */}
        <FeaturedDesignCard
          onDesignPress={() => handleOpenDesign()}
          onExploreStylesPress={() => handleOpenDiscover()}
        />

        {/* Section C — Quick actions */}
        <View style={{ gap: theme.spacing.sm }}>
          <HomeSectionHeader
            title="Quick Actions"
            subtitle="Jump into available studio workflows."
          />
          <QuickActionGrid onPressAction={handleQuickAction} />
        </View>

        {initialLoading ? (
          <HomeScreenSkeleton />
        ) : (
          <>
            {/* Section D — Continue designing */}
            <View style={{ gap: theme.spacing.sm }}>
              <HomeSectionHeader
                title="Continue Designing"
                subtitle="Pick up where you left off across recent rooms."
              />
              {snapshot.continueDesigning.status === "ready" ? (
                <View style={{ gap: theme.spacing.sm }}>
                  {snapshot.continueDesigning.items.map((item) => (
                    <ContinueDesigningCard
                      key={`${item.projectId}:${item.roomId}`}
                      item={item}
                      onContinue={handleContinueRoom}
                      onRefreshThumbnail={refreshRoomThumb}
                    />
                  ))}
                  {snapshot.continueDesigning.partialNote ? (
                    <InlineAlert
                      tone="info"
                      title="Partial Room Data"
                      message={snapshot.continueDesigning.partialNote}
                    />
                  ) : null}
                </View>
              ) : snapshot.continueDesigning.status === "error" ||
                snapshot.continueDesigning.status === "offline" ? (
                <HomeScreenErrorState
                  mode={snapshot.continueDesigning.status === "offline" ? "offline" : "error"}
                  message={snapshot.continueDesigning.message ?? "Unable to load recent rooms."}
                  onRetry={() => void loadDashboard(true)}
                />
              ) : (
                <HomeScreenEmptyState
                  title="No active rooms yet"
                  message={
                    snapshot.continueDesigning.message ??
                    "Recent rooms will appear here once created."
                  }
                  actionLabel="Open Projects"
                  onAction={handleOpenProjects}
                />
              )}
            </View>

            {/* Section E — Recent projects */}
            <View style={{ gap: theme.spacing.sm }}>
              <HomeSectionHeader
                title="Recent Projects"
                subtitle="Your latest room planning workspaces."
                actionLabel="View All"
                onAction={handleOpenProjects}
              />
              {snapshot.recentProjects.status === "ready" ? (
                <View style={{ gap: theme.spacing.xs }}>
                  <FlatList
                    horizontal
                    data={snapshot.recentProjects.items}
                    keyExtractor={(item) => item.id}
                    showsHorizontalScrollIndicator={false}
                    contentContainerStyle={{ gap: theme.spacing.sm }}
                    initialNumToRender={3}
                    maxToRenderPerBatch={3}
                    windowSize={3}
                    renderItem={({ item }) => (
                      <RecentProjectCard
                        project={item}
                        onPress={handleProjectPress}
                      />
                    )}
                  />
                  {snapshot.recentProjects.partialNote ? (
                    <InlineAlert
                      tone="info"
                      title="Partial Project Counts"
                      message={snapshot.recentProjects.partialNote}
                    />
                  ) : null}
                </View>
              ) : snapshot.recentProjects.status === "error" ||
                snapshot.recentProjects.status === "offline" ? (
                <HomeScreenErrorState
                  mode={snapshot.recentProjects.status === "offline" ? "offline" : "error"}
                  message={snapshot.recentProjects.message ?? "Unable to load projects."}
                  onRetry={() => void loadDashboard(true)}
                />
              ) : (
                <HomeScreenEmptyState
                  title="No projects yet"
                  message={
                    snapshot.recentProjects.message ??
                    "Create a project in the upcoming mobile project workspace."
                  }
                  actionLabel="View Projects"
                  onAction={handleOpenProjects}
                />
              )}
            </View>

            {/* Section F — Explore interior styles */}
            <View style={{ gap: theme.spacing.sm }}>
              <HomeSectionHeader
                title="Explore Interior Styles"
                subtitle="Active Indian, international, and contemporary styles from Ruumivo."
                actionLabel="Discover"
                onAction={() => handleOpenDiscover()}
              />
              {snapshot.interiorStyles.status === "ready" ? (
                <InteriorStyleCarousel
                  styles={snapshot.interiorStyles.items}
                  onSelectStyle={handleStyleSelect}
                />
              ) : snapshot.interiorStyles.status === "error" ||
                snapshot.interiorStyles.status === "offline" ? (
                <HomeScreenErrorState
                  mode={snapshot.interiorStyles.status === "offline" ? "offline" : "error"}
                  message={snapshot.interiorStyles.message ?? "Unable to load interior styles."}
                  onRetry={() => void loadDashboard(true)}
                />
              ) : (
                <HomeScreenEmptyState
                  title="Interior styles unavailable"
                  message={
                    snapshot.interiorStyles.message ??
                    "Active interior styles will appear here once connected to the catalogue API."
                  }
                />
              )}
            </View>

            {/* Section G — Saved designs and furniture discovery */}
            <View style={{ gap: theme.spacing.md }}>
              <HomeSectionHeader
                title="Saved Designs"
                subtitle="Generated concepts saved across your recent rooms."
              />
              {snapshot.savedDesigns.status === "ready" ? (
                <FlatList
                  horizontal
                  data={snapshot.savedDesigns.items}
                  keyExtractor={(item) => item.designId}
                  showsHorizontalScrollIndicator={false}
                  contentContainerStyle={{ gap: theme.spacing.sm }}
                  renderItem={({ item }) => (
                    <SavedDesignPreview
                      design={item}
                      onPress={handleSavedDesignPress}
                      onRefreshThumbnail={refreshDesignThumb}
                    />
                  )}
                />
              ) : snapshot.savedDesigns.status === "error" ||
                snapshot.savedDesigns.status === "offline" ? (
                <HomeScreenErrorState
                  mode={snapshot.savedDesigns.status === "offline" ? "offline" : "error"}
                  message={snapshot.savedDesigns.message ?? "Unable to load saved designs."}
                  onRetry={() => void loadDashboard(true)}
                />
              ) : (
                <HomeScreenEmptyState
                  title="No saved designs yet"
                  message={
                    snapshot.savedDesigns.message ??
                    "Saved AI concepts will appear here once generated and saved."
                  }
                  note={snapshot.savedDesigns.partialNote}
                />
              )}

              <HomeSectionHeader
                title="Furniture Discovery"
                subtitle="Eligible catalogue pieces with observed pricing."
                actionLabel="Browse"
                onAction={() => handleOpenDiscover()}
              />
              {snapshot.furnitureDiscovery.status === "ready" ? (
                <FurnitureDiscoveryCarousel
                  products={snapshot.furnitureDiscovery.items}
                  onSelectProduct={handleProductPress}
                />
              ) : snapshot.furnitureDiscovery.status === "error" ||
                snapshot.furnitureDiscovery.status === "offline" ? (
                <HomeScreenErrorState
                  mode={snapshot.furnitureDiscovery.status === "offline" ? "offline" : "error"}
                  message={
                    snapshot.furnitureDiscovery.message ??
                    "Unable to load catalogue products."
                  }
                  onRetry={() => void loadDashboard(true)}
                />
              ) : (
                <HomeScreenEmptyState
                  title="Catalogue products unavailable"
                  message={
                    snapshot.furnitureDiscovery.message ??
                    "Published furniture products will appear here once connected to the catalogue API."
                  }
                />
              )}
            </View>
          </>
        )}
      </ScrollView>
    </SafeAreaView>
  );
}
