/**
 * Single source of truth for primary mobile tabs and Home Screen quick actions.
 * Prevents duplicate route declarations and marks unbuilt modules honestly.
 */

export type MobileTabRouteName = "index" | "projects" | "design" | "discover" | "profile";

export interface MobileTabDefinition {
  readonly name: MobileTabRouteName;
  readonly label: string;
  readonly icon: "home" | "projects" | "design" | "discover" | "profile";
  readonly accessibilityLabel: string;
  readonly accessibilityHint: string;
  readonly featured?: boolean;
}

export const MOBILE_PRIMARY_TABS: ReadonlyArray<MobileTabDefinition> = [
  {
    name: "index",
    label: "Home",
    icon: "home",
    accessibilityLabel: "Home",
    accessibilityHint: "Opens your personalized Ruumivo dashboard",
  },
  {
    name: "projects",
    label: "Projects",
    icon: "projects",
    accessibilityLabel: "Projects",
    accessibilityHint: "Opens room and project management",
  },
  {
    name: "design",
    label: "Design",
    icon: "design",
    accessibilityLabel: "Design Studio",
    accessibilityHint: "Opens the AI room designer entry point without starting generation",
    featured: true,
  },
  {
    name: "discover",
    label: "Discover",
    icon: "discover",
    accessibilityLabel: "Discover",
    accessibilityHint: "Opens furniture and interior style discovery",
  },
  {
    name: "profile",
    label: "Profile",
    icon: "profile",
    accessibilityLabel: "Profile",
    accessibilityHint: "Opens account and preferences",
  },
];

export type QuickActionId =
  | "new-room-design"
  | "my-projects"
  | "saved-designs"
  | "wishlist"
  | "budget-planner"
  | "shopping-list";

export interface QuickActionDefinition {
  readonly id: QuickActionId;
  readonly label: string;
  readonly icon: "design" | "projects" | "check" | "discover" | "info" | "plus";
  readonly href?: "/(tabs)/design" | "/(tabs)/projects";
  readonly available: boolean;
  readonly statusLabel?: string;
  readonly accessibilityHint: string;
}

export const HOME_QUICK_ACTIONS: ReadonlyArray<QuickActionDefinition> = [
  {
    id: "new-room-design",
    label: "New Room Design",
    icon: "design",
    href: "/(tabs)/design",
    available: true,
    accessibilityHint: "Opens the Design Studio entry point without starting AI generation",
  },
  {
    id: "my-projects",
    label: "My Projects",
    icon: "projects",
    href: "/(tabs)/projects",
    available: true,
    accessibilityHint: "Opens your Projects tab",
  },
  {
    id: "saved-designs",
    label: "Saved Designs",
    icon: "check",
    available: false,
    statusLabel: "Soon",
    accessibilityHint: "Unavailable until mobile saved design library is enabled",
  },
  {
    id: "wishlist",
    label: "Wishlist",
    icon: "discover",
    available: false,
    statusLabel: "Soon",
    accessibilityHint: "Unavailable until mobile wishlist screen is implemented",
  },
  {
    id: "budget-planner",
    label: "Budget Planner",
    icon: "info",
    available: false,
    statusLabel: "Soon",
    accessibilityHint: "Unavailable until mobile budget planner is implemented",
  },
  {
    id: "shopping-list",
    label: "Shopping List",
    icon: "plus",
    available: false,
    statusLabel: "Soon",
    accessibilityHint: "Unavailable until mobile shopping list is implemented",
  },
];
