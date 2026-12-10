import Link from "next/link";
import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";

/**
 * Shared top navigation bar inside authentication screens.
 */
export function AuthHeader() {
  return (
    <header className="flex flex-wrap items-center justify-between gap-3">
      <Link
        href="/"
        aria-label="Ruumivo home"
        className="inline-flex items-center rounded-md py-1 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-ring"
      >
        <RuumivoWordmark size="md" />
      </Link>

      <Link
        href="/"
        className="inline-flex min-h-11 items-center gap-1.5 rounded-lg px-2.5 py-2 font-sans text-sm font-medium text-muted-foreground transition-colors duration-150 hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
      >
        <svg
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M10 3.5L5.5 8L10 12.5"
            stroke="currentColor"
            strokeWidth="1.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
        <span>Back to Home</span>
      </Link>
    </header>
  );
}
