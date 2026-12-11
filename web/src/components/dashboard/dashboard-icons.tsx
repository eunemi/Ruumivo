import type { DashboardNavIcon } from "@/config/dashboard-navigation";
import { cn } from "@/lib/cn";

export interface IconProps {
  readonly className?: string;
}

const BASE_SVG_PROPS = {
  width: 18,
  height: 18,
  viewBox: "0 0 20 20",
  fill: "none",
  "aria-hidden": true,
} as const;

/**
 * Minimal architectural line icon set matching Ruumivo's editorial stroke language.
 */
export function DashboardIcon({
  name,
  className,
}: {
  readonly name: DashboardNavIcon;
  readonly className?: string;
}) {
  const sharedClass = cn("shrink-0", className);

  switch (name) {
    case "overview":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <rect
            x="3"
            y="3"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <rect
            x="11"
            y="3"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <rect
            x="3"
            y="11"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <rect
            x="11"
            y="11"
            width="6"
            height="6"
            rx="1.5"
            stroke="currentColor"
            strokeWidth="1.5"
          />
        </svg>
      );
    case "projects":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M3 5.5C3 4.67 3.67 4 4.5 4H8.2L9.8 6H15.5C16.33 6 17 6.67 17 7.5V14.5C17 15.33 16.33 16 15.5 16H4.5C3.67 16 3 15.33 3 14.5V5.5Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "designer":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M10 2.75L11.45 7.05L15.75 8.5L11.45 9.95L10 14.25L8.55 9.95L4.25 8.5L8.55 7.05L10 2.75Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <path
            d="M15.5 13.5L16.15 15.35L18 16L16.15 16.65L15.5 18.5L14.85 16.65L13 16L14.85 15.35L15.5 13.5Z"
            stroke="currentColor"
            strokeWidth="1.35"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "saved":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M5.5 3.5H14.5C15.05 3.5 15.5 3.95 15.5 4.5V16.75L10 13.25L4.5 16.75V4.5C4.5 3.95 4.95 3.5 5.5 3.5Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "styles":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <circle
            cx="10"
            cy="10"
            r="6.75"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <circle cx="7.5" cy="8.5" r="1" fill="currentColor" />
          <circle cx="11.25" cy="7.25" r="1" fill="currentColor" />
          <circle cx="12.75" cy="10.75" r="1" fill="currentColor" />
          <path
            d="M9.5 13.25C8 13.25 6.75 12.25 6.75 11"
            stroke="currentColor"
            strokeWidth="1.4"
            strokeLinecap="round"
          />
        </svg>
      );
    case "furniture":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M4.5 10.5V7.5C4.5 6.4 5.4 5.5 6.5 5.5H13.5C14.6 5.5 15.5 6.4 15.5 7.5V10.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
          <path
            d="M3 10.5C3 9.95 3.45 9.5 4 9.5H5C5.55 9.5 6 9.95 6 10.5V12.5H14V10.5C14 9.95 14.45 9.5 15 9.5H16C16.55 9.5 17 9.95 17 10.5V14.25C17 14.66 16.66 15 16.25 15H3.75C3.34 15 3 14.66 3 14.25V10.5Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <path
            d="M5 15V16.75M15 15V16.75"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      );
    case "wishlist":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M10 16.25C10 16.25 3.75 12.25 3.75 7.75C3.75 5.68 5.43 4 7.5 4C8.69 4 9.75 4.56 10 5.45C10.25 4.56 11.31 4 12.5 4C14.57 4 16.25 5.68 16.25 7.75C16.25 12.25 10 16.25 10 16.25Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
        </svg>
      );
    case "shopping":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <path
            d="M4.5 6.5H15.5L14.5 16H5.5L4.5 6.5Z"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinejoin="round"
          />
          <path
            d="M7.5 6.5V5.5C7.5 4.12 8.62 3 10 3C11.38 3 12.5 4.12 12.5 5.5V6.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      );
    case "settings":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <circle
            cx="10"
            cy="10"
            r="2.5"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <path
            d="M10 3V4.5M10 15.5V17M3 10H4.5M15.5 10H17M5.05 5.05L6.11 6.11M13.89 13.89L14.95 14.95M14.95 5.05L13.89 6.11M6.11 13.89L5.05 14.95"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
        </svg>
      );
    case "help":
      return (
        <svg {...BASE_SVG_PROPS} className={sharedClass}>
          <circle
            cx="10"
            cy="10"
            r="7"
            stroke="currentColor"
            strokeWidth="1.5"
          />
          <path
            d="M8 7.8C8 6.8 8.85 6 9.95 6C11.15 6 12 6.82 12 7.8C12 8.78 11.2 9.25 10.45 9.75C10.05 10.02 9.95 10.35 9.95 11"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
          />
          <circle cx="10" cy="13.75" r="0.85" fill="currentColor" />
        </svg>
      );
  }
}

export function MenuIcon({ className }: IconProps) {
  return (
    <svg {...BASE_SVG_PROPS} className={cn("shrink-0", className)}>
      <path
        d="M3.5 5.5H16.5M3.5 10H16.5M3.5 14.5H16.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function CloseIcon({ className }: IconProps) {
  return (
    <svg {...BASE_SVG_PROPS} className={cn("shrink-0", className)}>
      <path
        d="M5 5L15 15M15 5L5 15"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
      />
    </svg>
  );
}

export function ChevronDownIcon({ className }: IconProps) {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      aria-hidden="true"
      className={cn("shrink-0", className)}
    >
      <path
        d="M4.5 6.25L8 9.75L11.5 6.25"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function RefreshIcon({ className }: IconProps) {
  return (
    <svg {...BASE_SVG_PROPS} className={cn("shrink-0", className)}>
      <path
        d="M15.75 10A5.75 5.75 0 1 1 14.07 5.93L15.75 7.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d="M16 4V7.75H12.25"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

export function ArrowRightIcon({ className }: IconProps) {
  return (
    <svg {...BASE_SVG_PROPS} className={cn("shrink-0", className)}>
      <path
        d="M4.25 10H15.75M11.25 5.5L15.75 10L11.25 14.5"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}
