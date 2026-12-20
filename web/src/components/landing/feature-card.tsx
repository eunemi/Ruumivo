import type { ReactNode } from "react";
import { SpotlightCard } from "@/components/react-bits";
import type { FeatureIconId, PersonalizedFeature } from "@/types/feature";

export interface FeatureCardProps {
  readonly feature: PersonalizedFeature;
  readonly index?: number;
}

const FEATURE_ICONS: Record<FeatureIconId, () => ReactNode> = {
  sparkles: () => (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.5L11.6 7.4L16.5 9L11.6 10.6L10 15.5L8.4 10.6L3.5 9L8.4 7.4L10 2.5Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <path
        d="M15.5 3V5.5M14.25 4.25H16.75"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
      />
    </svg>
  ),
  palette: () => (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M10 2.75C5.86 2.75 2.5 5.95 2.5 9.9C2.5 13.85 5.75 17 9.75 17C10.95 17 11.75 16.22 11.75 15.25C11.75 14.77 11.55 14.37 11.27 14.07C11 13.78 10.85 13.42 10.85 13C10.85 12.1 11.58 11.38 12.48 11.38H14.2C16.02 11.38 17.5 9.93 17.5 8.15C17.5 5.1 14.15 2.75 10 2.75Z"
        stroke="currentColor"
        strokeWidth="1.35"
      />
      <circle cx="6.75" cy="9.25" r="0.85" fill="currentColor" />
      <circle cx="9.25" cy="6.5" r="0.85" fill="currentColor" />
      <circle cx="12.75" cy="7.25" r="0.85" fill="currentColor" />
    </svg>
  ),
  wallet: () => (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <rect
        x="2.75"
        y="4.5"
        width="14.5"
        height="11"
        rx="2"
        stroke="currentColor"
        strokeWidth="1.35"
      />
      <path
        d="M12.75 10H17.25M12.75 8.5H17.25V11.5H12.75C11.92 11.5 11.25 10.83 11.25 10C11.25 9.17 11.92 8.5 12.75 8.5Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
    </svg>
  ),
  sofa: () => (
    <svg width="20" height="20" viewBox="0 0 20 20" fill="none" aria-hidden="true">
      <path
        d="M4.25 9.25V6.75C4.25 5.65 5.15 4.75 6.25 4.75H13.75C14.85 4.75 15.75 5.65 15.75 6.75V9.25"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
      />
      <path
        d="M2.75 10.75C2.75 9.92 3.42 9.25 4.25 9.25C5.08 9.25 5.75 9.92 5.75 10.75V12.25H14.25V10.75C14.25 9.92 14.92 9.25 15.75 9.25C16.58 9.25 17.25 9.92 17.25 10.75V14.25H2.75V10.75Z"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinejoin="round"
      />
      <path
        d="M4.5 14.25V16M15.5 14.25V16"
        stroke="currentColor"
        strokeWidth="1.35"
        strokeLinecap="round"
      />
    </svg>
  ),
};

/**
 * Hairline architectural capability quadrant powered by React Bits SpotlightCard
 * with a whisper-subtle warm olive light sheen on pointer movement.
 */
export function FeatureCard({ feature, index = 0 }: FeatureCardProps) {
  const indexLabel = String(index + 1).padStart(2, "0");

  return (
    <article className="h-full">
      <SpotlightCard
        theme="light"
        spotlightColor="#465442"
        intensity={0.22}
        spotlightSize={280}
        borderGlow={0.35}
        proximity={64}
        className="flex h-full flex-col justify-between gap-8 rounded-none p-7 sm:p-9 lg:p-10"
        style={
          {
            "--spotlight-card-surface": "#f8f6f0",
            "--spotlight-card-border": "transparent",
            "--spotlight-card-shadow": "none",
          } as React.CSSProperties
        }
      >
        <div className="flex items-center justify-between gap-4 border-b border-border pb-4">
          <span className="font-serif text-3xl leading-none font-normal text-primary tabular-nums sm:text-4xl">
            {indexLabel}
          </span>
          <span className="text-foreground/75">
            {FEATURE_ICONS[feature.icon]()}
          </span>
        </div>

        <div className="space-y-2.5">
          <h3 className="font-serif text-2xl leading-snug font-normal tracking-[-0.015em] text-foreground">
            {feature.title}
          </h3>
          <p className="type-body-sm max-w-md text-muted-foreground">
            {feature.description}
          </p>
        </div>
      </SpotlightCard>
    </article>
  );
}
