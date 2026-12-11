export type DashboardNavIcon =
  | "overview"
  | "projects"
  | "designer"
  | "saved"
  | "styles"
  | "furniture"
  | "wishlist"
  | "shopping"
  | "settings"
  | "help";

export interface DashboardNavItem {
  readonly id: string;
  readonly label: string;
  readonly icon: DashboardNavIcon;
  readonly status: "ready" | "pending";
  readonly href?: string;
  readonly plannedRoute?: string;
  readonly title?: string;
}

export interface DashboardNavGroup {
  readonly id: string;
  readonly label: string;
  readonly items: ReadonlyArray<DashboardNavItem>;
}

export const DASHBOARD_PRIMARY_CTA: DashboardNavItem = {
  id: "create-new-design",
  label: "Create New Design",
  icon: "designer",
  status: "pending",
  plannedRoute: "/studio",
  title: "AI Room Designer (/studio) coming in an upcoming phase",
};

export const DASHBOARD_NAV_GROUPS: ReadonlyArray<DashboardNavGroup> = [
  {
    id: "workspace",
    label: "Workspace",
    items: [
      {
        id: "overview",
        label: "Overview",
        icon: "overview",
        status: "ready",
        href: "/dashboard",
      },
      {
        id: "projects",
        label: "My Projects",
        icon: "projects",
        status: "pending",
        plannedRoute: "/projects",
        title: "Full project management (/projects) coming in an upcoming phase",
      },
      {
        id: "designer",
        label: "AI Room Designer",
        icon: "designer",
        status: "pending",
        plannedRoute: "/studio",
        title: "AI Room Designer (/studio) coming in an upcoming phase",
      },
      {
        id: "saved-designs",
        label: "Saved Designs",
        icon: "saved",
        status: "pending",
        plannedRoute: "/saved-designs",
        title: "Saved Designs (/saved-designs) coming in an upcoming phase",
      },
    ],
  },
  {
    id: "discover",
    label: "Discover",
    items: [
      {
        id: "explore-styles",
        label: "Explore Styles",
        icon: "styles",
        status: "ready",
        href: "/#explore-styles",
      },
      {
        id: "furniture",
        label: "Furniture",
        icon: "furniture",
        status: "ready",
        href: "/#furniture",
      },
      {
        id: "wishlist",
        label: "Wishlist",
        icon: "wishlist",
        status: "pending",
        plannedRoute: "/wishlist",
        title: "Wishlist (/wishlist) coming in an upcoming phase",
      },
      {
        id: "shopping-list",
        label: "Shopping List",
        icon: "shopping",
        status: "pending",
        plannedRoute: "/shopping-list",
        title: "Shopping List (/shopping-list) coming in an upcoming phase",
      },
    ],
  },
];

export const DASHBOARD_BOTTOM_ITEMS: ReadonlyArray<DashboardNavItem> = [
  {
    id: "settings",
    label: "Settings",
    icon: "settings",
    status: "pending",
    plannedRoute: "/settings",
    title: "Account settings (/settings) coming in an upcoming phase",
  },
  {
    id: "help",
    label: "Help & Support",
    icon: "help",
    status: "pending",
    plannedRoute: "/faq",
    title: "Help & Support (/faq) coming soon",
  },
];
