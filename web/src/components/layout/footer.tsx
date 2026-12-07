import type { ReactNode } from "react";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import { Container } from "@/components/ui";
import {
  FOOTER_COMPANY_LINKS,
  FOOTER_EXPLORE_LINKS,
  FOOTER_LEGAL_LINKS,
  FOOTER_SOCIAL_LINKS,
  type NavigationItem,
} from "@/config/navigation";

function SocialIcon({ label }: { readonly label: string }): ReactNode {
  if (label === "Instagram") {
    return (
      <svg
        width="16"
        height="16"
        viewBox="0 0 20 20"
        fill="none"
        aria-hidden="true"
      >
        <rect
          x="3"
          y="3"
          width="14"
          height="14"
          rx="4"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <circle
          cx="10"
          cy="10"
          r="3.25"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <circle cx="14.25" cy="5.75" r="0.85" fill="currentColor" />
      </svg>
    );
  }

  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 20 20"
      fill="none"
      aria-hidden="true"
    >
      <circle cx="10" cy="10" r="7.25" stroke="currentColor" strokeWidth="1.5" />
      <path
        d="M8.5 16.5L9.75 11.25M9.75 11.25C9.45 10.6 9.45 9.35 10.35 8.6C11.25 7.85 12.65 8.2 12.9 9.45C13.2 10.85 12.1 12.35 10.75 12.35C10.15 12.35 9.85 11.9 9.75 11.25Z"
        stroke="currentColor"
        strokeWidth="1.5"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  );
}

function FooterNavColumn({
  heading,
  items,
  pendingTag,
}: {
  readonly heading: string;
  readonly items: ReadonlyArray<NavigationItem>;
  readonly pendingTag: string;
}) {
  return (
    <nav aria-label={heading} className="space-y-4">
      <h2 className="type-label text-foreground">{heading}</h2>
      <ul className="space-y-2.5">
        {items.map((item) => (
          <li key={item.label}>
            {item.href && item.status === "ready" ? (
              <a
                href={item.href}
                className="inline-flex min-h-8 items-center rounded-md type-body-sm text-foreground transition-colors duration-150 hover:text-primary focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                {item.label}
              </a>
            ) : (
              <button
                type="button"
                aria-disabled="true"
                data-route-status="pending"
                data-planned-route={item.plannedRoute}
                title={item.title}
                className="inline-flex min-h-8 cursor-default items-center gap-2 rounded-md type-body-sm text-muted-foreground transition-colors duration-150 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
              >
                <span>{item.label}</span>
                <span className="type-caption text-muted-foreground">
                  ({pendingTag})
                </span>
              </button>
            )}
          </li>
        ))}
      </ul>
    </nav>
  );
}

/**
 * Closing site footer with brand identity, active section links, pending routes, and copyright bar.
 */
export function Footer() {
  const currentYear = new Date().getFullYear();

  return (
    <footer className="border-t border-border bg-secondary text-secondary-foreground">
      <Container className="py-12 sm:py-16 lg:py-20">
        <div className="grid grid-cols-1 gap-10 sm:grid-cols-2 lg:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] lg:gap-12">
          {/* Brand Column */}
          <div className="space-y-5">
            <RuumivoWordmark size="md" showTagline as="div" />

            <p className="type-body-sm max-w-sm text-muted-foreground">
              An AI-powered approach to creating beautiful, personalized living
              spaces.
            </p>

            <div className="space-y-2 pt-1">
              <p className="type-label text-foreground">Social</p>
              <div className="flex flex-wrap items-center gap-2.5">
                {FOOTER_SOCIAL_LINKS.map((social) => (
                  <button
                    key={social.label}
                    type="button"
                    aria-disabled="true"
                    data-social-status="pending"
                    title={social.title}
                    className="inline-flex min-h-9 cursor-default items-center gap-2 rounded-full border border-border bg-surface px-3.5 py-1.5 font-sans text-xs font-medium text-muted-foreground transition-colors duration-150 hover:border-border-strong hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
                  >
                    <SocialIcon label={social.label} />
                    <span>{social.label}</span>
                    <span className="text-[11px]">(Soon)</span>
                  </button>
                ))}
              </div>
            </div>
          </div>

          <FooterNavColumn
            heading="Explore"
            items={FOOTER_EXPLORE_LINKS}
            pendingTag="Soon"
          />

          <FooterNavColumn
            heading="Company"
            items={FOOTER_COMPANY_LINKS}
            pendingTag="Soon"
          />

          <FooterNavColumn
            heading="Legal"
            items={FOOTER_LEGAL_LINKS}
            pendingTag="Planned"
          />
        </div>

        <div className="mt-12 flex flex-col gap-2 border-t border-border pt-6 sm:flex-row sm:items-center sm:justify-between">
          <p className="type-caption text-muted-foreground">
            © {currentYear} Ruumivo. All rights reserved.
          </p>
          <p className="type-caption text-muted-foreground">
            Company, legal, and social destinations are pending public launch.
          </p>
        </div>
      </Container>
    </footer>
  );
}
