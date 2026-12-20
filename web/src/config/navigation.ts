export interface NavigationItem {
  readonly label: string;
  readonly href?: string;
  readonly status: "ready" | "pending";
  readonly plannedRoute?: string;
  readonly title?: string;
}

export const PRIMARY_NAV_ITEMS: ReadonlyArray<NavigationItem> = [
  { label: "Home", href: "/#home", status: "ready" },
  { label: "Explore Styles", href: "/#explore-styles", status: "ready" },
  { label: "How It Works", href: "/#how-it-works", status: "ready" },
  { label: "Furniture", href: "/furniture", status: "ready" },
  { label: "Inspiration", href: "/#transformations", status: "ready" },
];

/**
 * Shared CTA definition used across Navbar, HeroSection, and FinalCTASection.
 * Intended future route follows Phase 2/3 room studio architecture (/studio).
 */
export const DESIGN_MY_ROOM_CTA: NavigationItem = {
  label: "Design My Room",
  status: "pending",
  plannedRoute: "/studio",
  title: "Room designer studio (/studio) coming in a later phase",
};

export const LOGIN_ACTION: NavigationItem = {
  label: "Log In",
  href: "/login",
  status: "ready",
};

export const SIGNUP_ACTION: NavigationItem = {
  label: "Create Account",
  href: "/signup",
  status: "ready",
};

export const DASHBOARD_ACTION: NavigationItem = {
  label: "Dashboard",
  href: "/dashboard",
  status: "ready",
};

export const FOOTER_EXPLORE_LINKS: ReadonlyArray<NavigationItem> = [
  { label: "Interior Styles", href: "/#explore-styles", status: "ready" },
  { label: "Room Inspiration", href: "/#transformations", status: "ready" },
  { label: "Furniture", href: "/furniture", status: "ready" },
  { label: "How It Works", href: "/#how-it-works", status: "ready" },
];

export const FOOTER_COMPANY_LINKS: ReadonlyArray<NavigationItem> = [
  {
    label: "About Us",
    status: "pending",
    plannedRoute: "/about",
    title: "About Us page (/about) pending",
  },
  {
    label: "Contact",
    status: "pending",
    plannedRoute: "/contact",
    title: "Contact page (/contact) pending",
  },
  {
    label: "FAQs",
    status: "pending",
    plannedRoute: "/faq",
    title: "FAQ page (/faq) pending",
  },
];

export const FOOTER_LEGAL_LINKS: ReadonlyArray<NavigationItem> = [
  {
    label: "Privacy Policy",
    status: "pending",
    plannedRoute: "/privacy",
    title: "Privacy Policy (/privacy) required before public launch",
  },
  {
    label: "Terms of Service",
    status: "pending",
    plannedRoute: "/terms",
    title: "Terms of Service (/terms) required before public launch",
  },
];

export const FOOTER_SOCIAL_LINKS: ReadonlyArray<NavigationItem> = [
  {
    label: "Instagram",
    status: "pending",
    title: "Official Instagram URL not yet provided",
  },
  {
    label: "Pinterest",
    status: "pending",
    title: "Official Pinterest URL not yet provided",
  },
];
