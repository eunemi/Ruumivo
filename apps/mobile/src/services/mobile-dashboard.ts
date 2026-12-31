/**
 * Real-backend data orchestration service for the Ruumivo mobile home dashboard.
 *
 * Strictly reuses existing FastAPI endpoints (ZERO speculative backend calls,
 * ZERO paid AI requests, ZERO ordinary local storage for private photos/tokens):
 *  - GET /api/v1/projects?page=1&limit=6&sort_by=updated_at&sort_order=desc
 *  - GET /api/v1/projects/{project_id}/rooms?page=1&limit=3&sort_by=updated_at&sort_order=desc
 *  - GET /api/v1/projects/{project_id}/rooms/{room_id}/image
 *  - GET /api/v1/projects/{project_id}/rooms/{room_id}/designs?page=1&limit=4
 *  - GET /api/v1/projects/{project_id}/rooms/{room_id}/designs/{design_id}/image
 *  - GET /api/v1/catalogue/styles
 *  - GET /api/v1/catalogue/products?currency=INR&sort_by=newest&page=1&limit=8
 *
 * Enforces bounded pagination, per-section error isolation, request cancellation,
 * duplicate in-flight request collapsing, and strict account-switch cache isolation.
 */

import type {
  ApiDesignImageUrlResponse,
  ApiDesignListResponse,
  ApiProject,
  ApiProjectListResponse,
  ApiPublicProductListResponse,
  ApiPublicStyleListResponse,
  ApiRoom,
  ApiRoomImageUrlResponse,
  ApiRoomListResponse,
  ContinueDesigningItem,
  DashboardSectionState,
  FurnitureDiscoveryItem,
  InteriorStyleItem,
  MobileDashboardSnapshot,
  RecentProjectItem,
  SavedDesignItem,
} from "../types/dashboard";
import {
  classifyStyleCategory,
  formatMoneyAmount,
  formatRoomTypeLabel,
  formatWorkflowStatus,
  isSafeExternalUrl,
  isSafeImageUrl,
} from "../utils/greeting";
import { MobileLogger } from "../utils/logger";
import type { MobileApiClient } from "./api-client";
import type { AuthenticatedApiClient } from "./authenticated-api-client";
import { ApiError, NetworkError, RequestTimeoutError } from "./errors";

export const DASHBOARD_LIMITS = {
  recentProjects: 6,
  projectsToExpandRooms: 3,
  roomsPerProject: 3,
  roomThumbnails: 4,
  roomsToCheckDesigns: 2,
  designsPerRoom: 4,
  continueItems: 5,
  discoveryProducts: 8,
} as const;

export interface MobileDashboardServiceOptions {
  readonly authenticatedApi: AuthenticatedApiClient | null;
  readonly publicApi: MobileApiClient | null;
  readonly logger?: MobileLogger;
  readonly allowLoopbackImageHttp?: boolean;
  readonly now?: () => Date;
}

function emptySection<T>(
  status: DashboardSectionState<T>["status"],
  message: string | null = null,
  partialNote?: string | null,
): DashboardSectionState<T> {
  return { status, items: [], message, partialNote };
}

export function createInitialDashboardSnapshot(
  ownerUserId: string | null,
  status: "loading" | "unconfigured" | "idle" = "idle",
): MobileDashboardSnapshot {
  const message =
    status === "unconfigured"
      ? "Backend API URL is not configured in apps/mobile/.env.local."
      : null;
  return {
    ownerUserId,
    fetchedAt: null,
    isOffline: false,
    sessionExpired: false,
    recentProjects: emptySection(status, message),
    continueDesigning: emptySection(status, message),
    interiorStyles: emptySection(status, message),
    savedDesigns: emptySection(status, message),
    furnitureDiscovery: emptySection(status, message),
  };
}

function isAbortError(error: unknown): boolean {
  return error instanceof NetworkError && error.causeMessage === "aborted";
}

function isOfflineError(error: unknown): boolean {
  return (
    (error instanceof NetworkError && error.causeMessage !== "aborted") ||
    error instanceof RequestTimeoutError
  );
}

function isSessionExpiredError(error: unknown): boolean {
  return error instanceof ApiError && error.status === 401;
}

function sectionErrorMessage(sectionLabel: string, error: unknown): string {
  if (error instanceof ApiError) {
    if (error.status === 503) {
      return `${sectionLabel} service is currently unavailable.`;
    }
    if (error.status === 403 || error.status === 404) {
      return `${sectionLabel} could not be accessed for this account.`;
    }
  }
  if (isOfflineError(error)) {
    return `You appear to be offline. Could not load ${sectionLabel.toLowerCase()}.`;
  }
  return `Unable to load ${sectionLabel.toLowerCase()} right now.`;
}

function pickProductThumbnail(
  media: ApiPublicProductListResponse["items"][number]["primary_image"],
  allowLoopbackHttp: boolean,
): string | null {
  if (!media) return null;
  // Prefer compact derivatives to avoid downloading full-resolution images for carousel cards.
  const candidate = media.thumbnail_url ?? media.card_url ?? media.full_url;
  return isSafeImageUrl(candidate, { allowLoopbackHttp });
}

export class MobileDashboardService {
  private readonly authenticatedApi: AuthenticatedApiClient | null;
  private readonly publicApi: MobileApiClient | null;
  private readonly logger: MobileLogger;
  private readonly allowLoopbackImageHttp: boolean;
  private readonly now: () => Date;

  private activeUserId: string | null = null;
  private generation = 0;
  private activeAbortController: AbortController | null = null;
  private inFlightPromise: Promise<MobileDashboardSnapshot | null> | null = null;
  private inFlightUserId: string | null = null;
  private cachedSnapshot: MobileDashboardSnapshot | null = null;

  constructor(options: MobileDashboardServiceOptions) {
    this.authenticatedApi = options.authenticatedApi;
    this.publicApi = options.publicApi;
    this.logger = options.logger ?? new MobileLogger(false);
    this.allowLoopbackImageHttp = Boolean(options.allowLoopbackImageHttp);
    this.now = options.now ?? (() => new Date());
  }

  /**
   * Immediately purges all private cached records & signed URLs and cancels pending requests
   * whenever the authenticated user changes or logs out.
   */
  resetForUser(nextUserId: string | null): void {
    if (this.activeUserId === nextUserId && this.cachedSnapshot?.ownerUserId === nextUserId) {
      return;
    }
    this.generation += 1;
    this.activeAbortController?.abort();
    this.activeAbortController = null;
    this.inFlightPromise = null;
    this.inFlightUserId = null;
    this.cachedSnapshot = null;
    this.activeUserId = nextUserId;
    this.logger.debug("Dashboard memory cache reset for account boundary");
  }

  getSnapshotForUser(userId: string | null): MobileDashboardSnapshot | null {
    if (!this.cachedSnapshot || !userId || this.cachedSnapshot.ownerUserId !== userId) {
      return null;
    }
    return this.cachedSnapshot;
  }

  cancelActive(): void {
    this.activeAbortController?.abort();
    this.activeAbortController = null;
    this.inFlightPromise = null;
    this.inFlightUserId = null;
  }

  /**
   * Loads all home dashboard sections with bounded requests, partial failure isolation,
   * duplicate in-flight collapsing, and stale-response rejection.
   * Returns `null` when superseded or discarded due to logout/account switch.
   */
  load(params: {
    readonly userId: string | null;
    readonly currency?: string;
    readonly forceRefresh?: boolean;
    readonly signal?: AbortSignal;
  }): Promise<MobileDashboardSnapshot | null> {
    const { userId, currency = "INR", forceRefresh = false, signal } = params;

    if (userId !== this.activeUserId) {
      this.resetForUser(userId);
    }

    if (!forceRefresh && this.inFlightPromise && this.inFlightUserId === userId) {
      return this.inFlightPromise;
    }

    if (forceRefresh && this.activeAbortController) {
      this.activeAbortController.abort();
    }

    const myGeneration = ++this.generation;
    const controller = new AbortController();
    this.activeAbortController = controller;

    const onExternalAbort = () => controller.abort();
    if (signal?.aborted) {
      return Promise.resolve(null);
    }
    signal?.addEventListener("abort", onExternalAbort, { once: true });

    const run = async (): Promise<MobileDashboardSnapshot | null> => {
      try {
        const isCurrent = () =>
          myGeneration === this.generation && userId === this.activeUserId && !controller.signal.aborted;

        const apiConfigured = Boolean(
          this.publicApi?.isConfigured || this.authenticatedApi?.isConfigured,
        );
        if (!apiConfigured) {
          const snap = createInitialDashboardSnapshot(userId, "unconfigured");
          if (!isCurrent()) return null;
          this.cachedSnapshot = userId ? snap : null;
          return snap;
        }

        const [stylesRes, productsRes, privateRes] = await Promise.all([
          this.fetchStyles(controller.signal),
          this.fetchDiscoveryProducts(currency, controller.signal),
          userId && this.authenticatedApi?.isConfigured
            ? this.fetchPrivateSections(userId, controller.signal)
            : Promise.resolve({
                recentProjects: emptySection<RecentProjectItem>(
                  "unconfigured",
                  "Sign in with a configured backend to view your projects.",
                ),
                continueDesigning: emptySection<ContinueDesigningItem>(
                  "unconfigured",
                  "Sign in with a configured backend to resume your rooms.",
                ),
                savedDesigns: emptySection<SavedDesignItem>(
                  "unconfigured",
                  "Sign in with a configured backend to view saved designs.",
                ),
                offline: false,
                sessionExpired: false,
              }),
        ]);

        if (!isCurrent()) {
          return null;
        }

        const isOffline =
          privateRes.offline || stylesRes.offline || productsRes.offline;

        const snapshot: MobileDashboardSnapshot = {
          ownerUserId: userId,
          fetchedAt: this.now().toISOString(),
          isOffline,
          sessionExpired: privateRes.sessionExpired,
          recentProjects: privateRes.recentProjects,
          continueDesigning: privateRes.continueDesigning,
          interiorStyles: stylesRes.section,
          savedDesigns: privateRes.savedDesigns,
          furnitureDiscovery: productsRes.section,
        };

        if (userId && !privateRes.sessionExpired) {
          this.cachedSnapshot = snapshot;
        } else {
          this.cachedSnapshot = null;
        }
        return snapshot;
      } finally {
        signal?.removeEventListener("abort", onExternalAbort);
        if (myGeneration === this.generation) {
          this.inFlightPromise = null;
          this.inFlightUserId = null;
          if (this.activeAbortController === controller) {
            this.activeAbortController = null;
          }
        }
      }
    };

    const promise = run();
    this.inFlightPromise = promise;
    this.inFlightUserId = userId;
    return promise;
  }

  /**
   * Refreshes an expired short-lived signed room thumbnail without persisting it.
   */
  async refreshRoomThumbnail(
    userId: string,
    projectId: string,
    roomId: string,
    signal?: AbortSignal,
  ): Promise<string | null> {
    if (!this.authenticatedApi?.isConfigured || userId !== this.activeUserId) {
      return null;
    }
    const gen = this.generation;
    try {
      const res = await this.authenticatedApi.request<ApiRoomImageUrlResponse>(
        `/api/v1/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}/image`,
        { method: "GET", signal },
      );
      if (gen !== this.generation || userId !== this.activeUserId) {
        return null;
      }
      return isSafeImageUrl(res?.image_url, {
        allowLoopbackHttp: this.allowLoopbackImageHttp,
      });
    } catch {
      return null;
    }
  }

  /**
   * Refreshes an expired short-lived signed generated design thumbnail without persisting it.
   */
  async refreshDesignThumbnail(
    userId: string,
    projectId: string,
    roomId: string,
    designId: string,
    signal?: AbortSignal,
  ): Promise<string | null> {
    if (!this.authenticatedApi?.isConfigured || userId !== this.activeUserId) {
      return null;
    }
    const gen = this.generation;
    try {
      const res = await this.authenticatedApi.request<ApiDesignImageUrlResponse>(
        `/api/v1/projects/${encodeURIComponent(projectId)}/rooms/${encodeURIComponent(roomId)}/designs/${encodeURIComponent(designId)}/image`,
        { method: "GET", signal },
      );
      if (gen !== this.generation || userId !== this.activeUserId) {
        return null;
      }
      return isSafeImageUrl(res?.signed_url, {
        allowLoopbackHttp: this.allowLoopbackImageHttp,
      });
    } catch {
      return null;
    }
  }

  private async fetchStyles(
    signal: AbortSignal,
  ): Promise<{ readonly section: DashboardSectionState<InteriorStyleItem>; readonly offline: boolean }> {
    if (!this.publicApi?.isConfigured) {
      return {
        section: emptySection("unconfigured", "Catalogue API is not configured."),
        offline: false,
      };
    }
    try {
      const res = await this.publicApi.request<ApiPublicStyleListResponse>(
        "/api/v1/catalogue/styles",
        { method: "GET", signal },
      );
      const rows = Array.isArray(res?.items) ? res.items : [];
      const items: InteriorStyleItem[] = [...rows]
        .sort((a, b) => a.sort_order - b.sort_order)
        .map((row) => ({
          id: row.id,
          slug: row.slug,
          name: row.name,
          description: row.description,
          category: row.category,
          categoryLabel: classifyStyleCategory(row.category),
          sortOrder: row.sort_order,
          eligibleProductCount: Math.max(0, row.eligible_product_count ?? 0),
          imageUrl: null,
        }));
      return {
        section:
          items.length > 0
            ? { status: "ready", items, message: null }
            : emptySection("empty", "No active interior styles are published yet."),
        offline: false,
      };
    } catch (error) {
      if (isAbortError(error)) {
        return { section: emptySection("idle"), offline: false };
      }
      const offline = isOfflineError(error);
      return {
        section: emptySection(
          offline ? "offline" : "error",
          sectionErrorMessage("Interior styles", error),
        ),
        offline,
      };
    }
  }

  private async fetchDiscoveryProducts(
    currency: string,
    signal: AbortSignal,
  ): Promise<{ readonly section: DashboardSectionState<FurnitureDiscoveryItem>; readonly offline: boolean }> {
    if (!this.publicApi?.isConfigured) {
      return {
        section: emptySection("unconfigured", "Catalogue API is not configured."),
        offline: false,
      };
    }
    const safeCurrency = ["INR", "USD", "EUR", "GBP"].includes(currency) ? currency : "INR";
    try {
      const res = await this.publicApi.request<ApiPublicProductListResponse>(
        `/api/v1/catalogue/products?currency=${encodeURIComponent(safeCurrency)}&sort_by=newest&page=1&limit=${DASHBOARD_LIMITS.discoveryProducts}`,
        { method: "GET", signal },
      );
      const rows = Array.isArray(res?.items) ? res.items : [];
      const items: FurnitureDiscoveryItem[] = rows.map((row) => {
        const ps = row.price_summary ?? null;
        return {
          id: row.id,
          slug: row.slug,
          name: row.name,
          categoryName: row.category.name,
          brandName: row.brand?.name ?? null,
          imageUrl: pickProductThumbnail(row.primary_image, this.allowLoopbackImageHttp),
          imageAlt: row.primary_image?.alt_text || row.name,
          currency: ps?.currency ?? null,
          minimumPrice: formatMoneyAmount(ps?.minimum_eligible_price),
          maximumPrice: formatMoneyAmount(ps?.maximum_eligible_price),
          priceFreshness: ps?.price_freshness ?? "unknown",
          lastObservedAt: ps?.last_observed_at ?? null,
          availabilityStatus: row.availability_summary.status,
          availabilityFreshness: row.availability_summary.freshness,
          primaryOfferUrl: isSafeExternalUrl(row.primary_offer?.product_url),
          retailerName: row.primary_offer?.retailer?.name ?? null,
        };
      });
      return {
        section:
          items.length > 0
            ? { status: "ready", items, message: null }
            : emptySection("empty", "No published furniture products are available yet."),
        offline: false,
      };
    } catch (error) {
      if (isAbortError(error)) {
        return { section: emptySection("idle"), offline: false };
      }
      const offline = isOfflineError(error);
      return {
        section: emptySection(
          offline ? "offline" : "error",
          sectionErrorMessage("Furniture discovery", error),
        ),
        offline,
      };
    }
  }

  private async fetchPrivateSections(
    _userId: string,
    signal: AbortSignal,
  ): Promise<{
    readonly recentProjects: DashboardSectionState<RecentProjectItem>;
    readonly continueDesigning: DashboardSectionState<ContinueDesigningItem>;
    readonly savedDesigns: DashboardSectionState<SavedDesignItem>;
    readonly offline: boolean;
    readonly sessionExpired: boolean;
  }> {
    if (!this.authenticatedApi) {
      return {
        recentProjects: emptySection("unconfigured", "Authentication client is unavailable."),
        continueDesigning: emptySection("unconfigured", "Authentication client is unavailable."),
        savedDesigns: emptySection("unconfigured", "Authentication client is unavailable."),
        offline: false,
        sessionExpired: false,
      };
    }

    let projectRows: ReadonlyArray<ApiProject>;
    try {
      const projectsRes = await this.authenticatedApi.request<ApiProjectListResponse>(
        `/api/v1/projects?page=1&limit=${DASHBOARD_LIMITS.recentProjects}&sort_by=updated_at&sort_order=desc`,
        { method: "GET", signal },
      );
      projectRows = Array.isArray(projectsRes?.items) ? projectsRes.items : [];
    } catch (error) {
      if (isAbortError(error)) {
        return {
          recentProjects: emptySection("idle"),
          continueDesigning: emptySection("idle"),
          savedDesigns: emptySection("idle"),
          offline: false,
          sessionExpired: false,
        };
      }
      const expired = isSessionExpiredError(error);
      const offline = isOfflineError(error);
      const status = offline ? "offline" : "error";
      const message = expired
        ? "Your session expired. Sign in again to access your projects."
        : sectionErrorMessage("Projects", error);
      return {
        recentProjects: emptySection(status, message),
        continueDesigning: emptySection(status, message),
        savedDesigns: emptySection(status, message),
        offline,
        sessionExpired: expired,
      };
    }

    if (projectRows.length === 0) {
      return {
        recentProjects: emptySection(
          "empty",
          "You have no projects yet. Your room designs will appear here once created.",
        ),
        continueDesigning: emptySection(
          "empty",
          "Start a room project to resume design work from your home screen.",
        ),
        savedDesigns: emptySection(
          "empty",
          "No saved interior designs yet.",
        ),
        offline: false,
        sessionExpired: false,
      };
    }

    const projectsToExpand = projectRows.slice(0, DASHBOARD_LIMITS.projectsToExpandRooms);
    const roomSettled = await Promise.allSettled(
      projectsToExpand.map((project) =>
        this.authenticatedApi!.request<ApiRoomListResponse>(
          `/api/v1/projects/${encodeURIComponent(project.id)}/rooms?page=1&limit=${DASHBOARD_LIMITS.roomsPerProject}&sort_by=updated_at&sort_order=desc`,
          { method: "GET", signal },
        ).then((res) => ({ project, res })),
      ),
    );

    const roomCountByProject = new Map<string, number>();
    const roomsWithProject: Array<{ readonly project: ApiProject; readonly room: ApiRoom }> = [];
    let roomFetchFailures = 0;
    let offlineDetected = false;
    let sessionExpired = false;

    for (const entry of roomSettled) {
      if (entry.status === "fulfilled") {
        const { project, res } = entry.value;
        roomCountByProject.set(project.id, res.pagination?.total ?? res.items.length);
        for (const room of res.items ?? []) {
          roomsWithProject.push({ project, room });
        }
      } else {
        roomFetchFailures += 1;
        if (isSessionExpiredError(entry.reason)) sessionExpired = true;
        if (isOfflineError(entry.reason)) offlineDetected = true;
      }
    }

    roomsWithProject.sort(
      (a, b) => new Date(b.room.updated_at).getTime() - new Date(a.room.updated_at).getTime(),
    );

    const roomThumbnails = new Map<string, string | null>();
    const roomsForThumbs = roomsWithProject
      .filter((entry) => Boolean(entry.room.original_image_path))
      .slice(0, DASHBOARD_LIMITS.roomThumbnails);

    if (roomsForThumbs.length > 0 && !sessionExpired) {
      const thumbSettled = await Promise.allSettled(
        roomsForThumbs.map(({ project, room }) =>
          this.authenticatedApi!.request<ApiRoomImageUrlResponse>(
            `/api/v1/projects/${encodeURIComponent(project.id)}/rooms/${encodeURIComponent(room.id)}/image`,
            { method: "GET", signal },
          ).then((res) => ({
            roomId: room.id,
            url: isSafeImageUrl(res?.image_url, {
              allowLoopbackHttp: this.allowLoopbackImageHttp,
            }),
          })),
        ),
      );
      for (const entry of thumbSettled) {
        if (entry.status === "fulfilled") {
          roomThumbnails.set(entry.value.roomId, entry.value.url);
        } else if (isSessionExpiredError(entry.reason)) {
          sessionExpired = true;
        }
      }
    }

    const designCountsByRoom = new Map<string, number>();
    const savedDesigns: SavedDesignItem[] = [];
    let designFetchFailures = 0;
    const roomsForDesigns = roomsWithProject.slice(0, DASHBOARD_LIMITS.roomsToCheckDesigns);

    if (roomsForDesigns.length > 0 && !sessionExpired) {
      const designSettled = await Promise.allSettled(
        roomsForDesigns.map(({ project, room }) =>
          this.authenticatedApi!.request<ApiDesignListResponse>(
            `/api/v1/projects/${encodeURIComponent(project.id)}/rooms/${encodeURIComponent(room.id)}/designs?page=1&limit=${DASHBOARD_LIMITS.designsPerRoom}`,
            { method: "GET", signal },
          ).then((res) => ({ project, room, res })),
        ),
      );
      for (const entry of designSettled) {
        if (entry.status === "fulfilled") {
          const { project, room, res } = entry.value;
          designCountsByRoom.set(room.id, res.pagination?.total ?? res.items.length);
          for (const d of res.items ?? []) {
            if (d.is_saved) {
              savedDesigns.push({
                designId: d.design_id,
                projectId: project.id,
                roomId: room.id,
                roomName: room.name,
                projectTitle: project.title,
                interiorStyle: d.interior_style,
                geometryValidationStatus: d.geometry_validation_status,
                createdAt: d.created_at,
                thumbnailUrl: null,
              });
            }
          }
        } else {
          designFetchFailures += 1;
          if (isSessionExpiredError(entry.reason)) sessionExpired = true;
          if (isOfflineError(entry.reason)) offlineDetected = true;
        }
      }
    }

    // Fetch short-lived signed thumbnails for saved designs (bounded to top 4).
    const topSaved = savedDesigns.slice(0, 4);
    if (topSaved.length > 0 && !sessionExpired) {
      const savedThumbResults = await Promise.allSettled(
        topSaved.map((item) =>
          this.authenticatedApi!.request<ApiDesignImageUrlResponse>(
            `/api/v1/projects/${encodeURIComponent(item.projectId)}/rooms/${encodeURIComponent(item.roomId)}/designs/${encodeURIComponent(item.designId)}/image`,
            { method: "GET", signal },
          ).then((res) => ({
            designId: item.designId,
            url: isSafeImageUrl(res?.signed_url, {
              allowLoopbackHttp: this.allowLoopbackImageHttp,
            }),
          })),
        ),
      );
      const urlMap = new Map<string, string | null>();
      for (const r of savedThumbResults) {
        if (r.status === "fulfilled") {
          urlMap.set(r.value.designId, r.value.url);
        }
      }
      for (let i = 0; i < topSaved.length; i += 1) {
        const cur = topSaved[i];
        if (cur) {
          topSaved[i] = { ...cur, thumbnailUrl: urlMap.get(cur.designId) ?? null };
        }
      }
    }

    // Map recent projects without fabricating roomCount when unqueried/failed.
    const firstThumbByProject = new Map<string, string | null>();
    for (const { project, room } of roomsWithProject) {
      if (!firstThumbByProject.has(project.id) && roomThumbnails.get(room.id)) {
        firstThumbByProject.set(project.id, roomThumbnails.get(room.id) ?? null);
      }
    }

    const recentProjectItems: RecentProjectItem[] = projectRows.map((p) => ({
      id: p.id,
      title: p.title,
      description: p.description,
      status: p.status,
      updatedAt: p.updated_at,
      roomCount: roomCountByProject.has(p.id) ? (roomCountByProject.get(p.id) ?? null) : null,
      thumbnailUrl: firstThumbByProject.get(p.id) ?? null,
    }));

    const continueItems: ContinueDesigningItem[] = roomsWithProject
      .slice(0, DASHBOARD_LIMITS.continueItems)
      .map(({ project, room }) => {
        const designCount = designCountsByRoom.has(room.id)
          ? (designCountsByRoom.get(room.id) ?? null)
          : null;
        const hasImage = Boolean(room.original_image_path);
        return {
          roomId: room.id,
          roomName: room.name,
          projectId: project.id,
          projectTitle: project.title,
          projectStatus: project.status,
          roomType: room.room_type,
          roomTypeLabel: formatRoomTypeLabel(room.room_type),
          workflowStatusLabel: formatWorkflowStatus({
            projectStatus: project.status,
            hasImage,
            designCount,
          }),
          updatedAt: room.updated_at,
          hasImage,
          thumbnailUrl: roomThumbnails.get(room.id) ?? null,
          designCount,
        };
      });

    const continueSection: DashboardSectionState<ContinueDesigningItem> =
      continueItems.length > 0
        ? {
            status: "ready",
            items: continueItems,
            message: null,
            partialNote:
              roomFetchFailures > 0
                ? "Some recent rooms could not be loaded."
                : null,
          }
        : roomFetchFailures > 0
          ? emptySection(
              offlineDetected ? "offline" : "error",
              "Could not load recent rooms for your projects.",
            )
          : emptySection(
              "empty",
              "Add a room inside a project to pick up your designs here.",
            );

    const savedSection: DashboardSectionState<SavedDesignItem> =
      topSaved.length > 0
        ? {
            status: "ready",
            items: topSaved,
            message: null,
            partialNote:
              roomsWithProject.length > DASHBOARD_LIMITS.roomsToCheckDesigns
                ? "Showing saved designs from your most recent rooms."
                : null,
          }
        : designFetchFailures > 0 && roomsForDesigns.length > 0
          ? emptySection(
              offlineDetected ? "offline" : "error",
              "Could not load saved designs right now.",
            )
          : emptySection(
              "empty",
              "No saved designs found across your most recent rooms yet.",
              roomsWithProject.length > DASHBOARD_LIMITS.roomsToCheckDesigns
                ? "Cross-room saved design lookup requires the proposed mobile-summary endpoint."
                : null,
            );

    return {
      recentProjects: {
        status: "ready",
        items: recentProjectItems,
        message: null,
        partialNote:
          roomFetchFailures > 0
            ? "Room counts unavailable for one or more projects."
            : null,
      },
      continueDesigning: continueSection,
      savedDesigns: savedSection,
      offline: offlineDetected,
      sessionExpired,
    };
  }
}
