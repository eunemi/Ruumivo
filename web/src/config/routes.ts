/**
 * Central Ruumivo route classification registry.
 * Distinguishes public marketing pages, guest-oriented auth pages, verification/recovery callbacks,
 * implemented protected pages, and future planned protected routes without creating placeholder pages.
 */

export const PUBLIC_ROUTES = ["/", "/furniture"] as const;

export const PLANNED_PUBLIC_ROUTES = [
  "/styles",
  "/transformations",
] as const;

/**
 * Guest-oriented auth entry routes that redirect already signed-in users to the workspace.
 */
export const GUEST_ONLY_ROUTES = ["/login", "/signup"] as const;

/**
 * Auth lifecycle routes that must remain accessible regardless of session state
 * (e.g., password recovery confirmation, reset link flow, OTP/PKCE callbacks).
 */
export const AUTH_LIFECYCLE_ROUTES = [
  "/forgot-password",
  "/reset-password",
  "/auth/confirm",
] as const;

/**
 * Implemented protected routes requiring a server-verified authenticated user session.
 */
export const PROTECTED_ROUTES = [
  "/dashboard",
  "/settings",
  "/designer",
  "/projects",
  "/wishlist",
  "/shopping-list",
  "/admin",
] as const;

/**
 * Protected API route prefixes that return JSON 401/403 instead of HTML login redirects.
 */
export const PROTECTED_API_ROUTES = [
  "/api/settings",
  "/api/projects",
  "/api/designer",
  "/api/budget",
  "/api/wishlists",
  "/api/shopping-lists",
  "/api/admin",
] as const;

/**
 * Future protected routes reserved for upcoming milestones (do not link or bypass as ready).
 */
export const PLANNED_PROTECTED_ROUTES = [
  "/studio",
  "/projects",
  "/saved-designs",
] as const;

export const DEFAULT_AUTHENTICATED_ROUTE = "/dashboard";
export const DEFAULT_UNAUTHENTICATED_ROUTE = "/";
export const LOGIN_ROUTE = "/login";
export const ADMIN_LOGIN_ROUTE = "/admin/login";
export const ADMIN_HOME_ROUTE = "/admin";
export const ADMIN_ACCESS_DENIED_ROUTE = "/admin/access-denied";

const SUPPORTED_POST_AUTH_PATHS: ReadonlyArray<string> = [
  "/",
  "/dashboard",
  "/settings",
  "/designer",
  "/wishlist",
  "/shopping-list",
  "/admin",
  "/admin/categories",
  "/admin/products",
  "/admin/products/new",
  "/admin/media",
  "/admin/attributes",
  "/admin/offers",
  "/admin/brands",
  "/admin/brands/new",
  "/admin/retailers",
  "/admin/retailers/new",
  "/admin/import",
  "/admin/ai-usage",
  "/admin/access-denied",
];

const ROOM_WORKSPACE_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ROOM_DESIGNER_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/designer$/i;

const ROOM_DESIGN_DETAIL_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/designs\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ROOM_DESIGN_CUSTOMIZE_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/designs\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/customize$/i;

const ROOM_BUDGET_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/budget$/i;

const WISHLIST_DETAIL_PATH_PATTERN =
  /^\/wishlist\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const SHOPPING_LIST_DETAIL_PATH_PATTERN =
  /^\/shopping-list\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ROOM_SHOPPING_LIST_PATH_PATTERN =
  /^\/projects\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/rooms\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/shopping-list$/i;

function matchesRoutePrefix(pathname: string, prefix: string): boolean {
  if (prefix === "/") {
    return pathname === "/";
  }

  return pathname === prefix || pathname.startsWith(`${prefix}/`);
}

export function isProtectedRoute(pathname: string): boolean {
  if (matchesRoutePrefix(pathname, ADMIN_LOGIN_ROUTE)) {
    return false;
  }
  return PROTECTED_ROUTES.some((route) =>
    matchesRoutePrefix(pathname, route),
  );
}

export function isProtectedApiRoute(pathname: string): boolean {
  return PROTECTED_API_ROUTES.some((route) =>
    matchesRoutePrefix(pathname, route),
  );
}

export function isGuestOnlyRoute(pathname: string): boolean {
  return GUEST_ONLY_ROUTES.some((route) =>
    matchesRoutePrefix(pathname, route),
  );
}

export function isAuthNoStoreRoute(pathname: string): boolean {
  return (
    isProtectedRoute(pathname) ||
    matchesRoutePrefix(pathname, ADMIN_LOGIN_ROUTE) ||
    isProtectedApiRoute(pathname) ||
    isGuestOnlyRoute(pathname) ||
    AUTH_LIFECYCLE_ROUTES.some((route) => matchesRoutePrefix(pathname, route))
  );
}

/**
 * Allowlist of currently implemented internal pathnames valid as redirect destinations after login/verification.
 */
const ADMIN_PRODUCT_PATH_PATTERN =
  /^\/admin\/products\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}(\/edit)?$/i;

const ADMIN_BRAND_PATH_PATTERN =
  /^\/admin\/brands\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ADMIN_RETAILER_PATH_PATTERN =
  /^\/admin\/retailers\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

const ADMIN_IMPORT_PATH_PATTERN =
  /^\/admin\/import\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export function isSupportedPostAuthPath(pathname: string): boolean {
  return (
    SUPPORTED_POST_AUTH_PATHS.includes(pathname) ||
    ROOM_WORKSPACE_PATH_PATTERN.test(pathname) ||
    ROOM_DESIGNER_PATH_PATTERN.test(pathname) ||
    ROOM_DESIGN_DETAIL_PATH_PATTERN.test(pathname) ||
    ROOM_DESIGN_CUSTOMIZE_PATH_PATTERN.test(pathname) ||
    ROOM_BUDGET_PATH_PATTERN.test(pathname) ||
    WISHLIST_DETAIL_PATH_PATTERN.test(pathname) ||
    SHOPPING_LIST_DETAIL_PATH_PATTERN.test(pathname) ||
    ROOM_SHOPPING_LIST_PATH_PATTERN.test(pathname) ||
    ADMIN_PRODUCT_PATH_PATTERN.test(pathname) ||
    ADMIN_BRAND_PATH_PATTERN.test(pathname) ||
    ADMIN_RETAILER_PATH_PATTERN.test(pathname) ||
    ADMIN_IMPORT_PATH_PATTERN.test(pathname)
  );
}
