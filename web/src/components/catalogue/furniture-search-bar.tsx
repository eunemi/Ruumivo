"use client";

import { useRouter } from "next/navigation";
import { useEffect, useId, useRef, useState } from "react";
import { buttonVariants } from "@/components/ui";
import type {
  PublicSearchSuggestionItem,
  PublicSearchSuggestionsResponse,
} from "@/types/public-search";

export interface FurnitureSearchBarProps {
  readonly initialQuery?: string;
  readonly placeholder?: string;
  readonly className?: string;
}

const DEBOUNCE_MS = 300;

/**
 * Accessible ARIA combobox search bar for public furniture discovery.
 * Uses 300ms debounced suggestions, AbortController cancellation, stale-response
 * guards, keyboard Arrow/Enter/Escape handling, and zero persistent search history.
 */
export function FurnitureSearchBar({
  initialQuery = "",
  placeholder = "Search sofas, sheesham tables, lighting, styles…",
  className = "",
}: FurnitureSearchBarProps) {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const reqSeqRef = useRef(0);

  const [value, setValue] = useState(initialQuery);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [suggestions, setSuggestions] = useState<ReadonlyArray<PublicSearchSuggestionItem>>([]);
  const [activeIndex, setActiveIndex] = useState(-1);
  const [errorText, setErrorText] = useState<string | null>(null);

  useEffect(() => {
    const trimmed = value.trim();
    if (trimmed.length < 2) {
      return;
    }

    const controller = new AbortController();
    const seq = ++reqSeqRef.current;

    const timer = setTimeout(() => {
      void (async () => {
        setLoading(true);
        setErrorText(null);
        try {
          const res = await fetch(
            `/api/catalogue/search/suggestions?q=${encodeURIComponent(trimmed)}`,
            { method: "GET", cache: "no-store", signal: controller.signal },
          );
          if (reqSeqRef.current !== seq) return;
          if (!res.ok) {
            setSuggestions([]);
            setErrorText("Suggestions unavailable");
            return;
          }
          const data = (await res.json()) as PublicSearchSuggestionsResponse;
          if (reqSeqRef.current !== seq) return;
          setSuggestions(data.items);
          setActiveIndex(-1);
        } catch {
          if (!controller.signal.aborted && reqSeqRef.current === seq) {
            setSuggestions([]);
            setErrorText("Suggestions unavailable");
          }
        } finally {
          if (reqSeqRef.current === seq) {
            setLoading(false);
          }
        }
      })();
    }, DEBOUNCE_MS);

    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [value]);

  useEffect(() => {
    const onPointerDown = (event: PointerEvent) => {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener("pointerdown", onPointerDown);
    return () => window.removeEventListener("pointerdown", onPointerDown);
  }, []);

  const submitSearch = (queryText: string) => {
    const trimmed = queryText.trim().slice(0, 120);
    setOpen(false);
    setActiveIndex(-1);
    const qs = trimmed ? `?q=${encodeURIComponent(trimmed)}` : "";
    router.push(`/furniture/search${qs}`);
  };

  const handleKeyDown = (event: React.KeyboardEvent<HTMLInputElement>) => {
    if (event.key === "Escape") {
      setOpen(false);
      setActiveIndex(-1);
      return;
    }
    if (!open || suggestions.length === 0) {
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      setActiveIndex((prev) => (prev + 1) % suggestions.length);
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      setActiveIndex((prev) => (prev <= 0 ? suggestions.length - 1 : prev - 1));
    } else if (event.key === "Enter" && activeIndex >= 0) {
      event.preventDefault();
      const chosen = suggestions[activeIndex];
      if (chosen) {
        setOpen(false);
        router.push(chosen.href);
      }
    }
  };

  const trimmedLen = value.trim().length;
  const showPanel = open && trimmedLen >= 2;

  return (
    <div ref={containerRef} className={`relative w-full ${className}`}>
      <form
        role="search"
        onSubmit={(event) => {
          event.preventDefault();
          submitSearch(value);
        }}
        className="flex flex-col gap-2 sm:flex-row sm:items-center"
      >
        <div className="relative flex-1">
          <label htmlFor={`${listId}-input`} className="sr-only">
            Search furniture catalogue
          </label>
          <input
            ref={inputRef}
            id={`${listId}-input`}
            type="search"
            role="combobox"
            aria-expanded={showPanel}
            aria-controls={listId}
            aria-autocomplete="list"
            aria-activedescendant={
              activeIndex >= 0 ? `${listId}-opt-${activeIndex}` : undefined
            }
            maxLength={120}
            autoComplete="off"
            value={value}
            onFocus={() => setOpen(true)}
            onChange={(event) => {
              const nextVal = event.target.value;
              setValue(nextVal);
              setOpen(true);
              if (nextVal.trim().length < 2) {
                reqSeqRef.current += 1;
                setSuggestions([]);
                setLoading(false);
                setErrorText(null);
                setActiveIndex(-1);
              }
            }}
            onKeyDown={handleKeyDown}
            placeholder={placeholder}
            className="min-h-11 w-full rounded-[4px] border border-border-strong/70 bg-surface py-2.5 pr-16 pl-4 font-sans text-sm text-foreground placeholder:text-muted-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
          />
          {value ? (
            <button
              type="button"
              onClick={() => {
                reqSeqRef.current += 1;
                setValue("");
                setSuggestions([]);
                setLoading(false);
                setErrorText(null);
                setActiveIndex(-1);
                setOpen(false);
                inputRef.current?.focus();
              }}
              aria-label="Clear search query"
              className="absolute top-1/2 right-2 -translate-y-1/2 rounded px-2 py-1 text-xs font-medium text-muted-foreground hover:bg-secondary hover:text-foreground focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
            >
              Clear
            </button>
          ) : null}
        </div>
        <button
          type="submit"
          className={buttonVariants({
            variant: "primary",
            size: "md",
            className: "min-h-11 shrink-0 rounded-[4px]",
          })}
        >
          Search
        </button>
      </form>

      <div className="sr-only" aria-live="polite">
        {showPanel
          ? loading
            ? "Loading search suggestions"
            : suggestions.length > 0
              ? `${suggestions.length} suggestions available`
              : "No matching suggestions"
          : ""}
      </div>

      {showPanel ? (
        <ul
          id={listId}
          role="listbox"
          aria-label="Search suggestions"
          className="absolute right-0 left-0 z-30 mt-1.5 max-h-80 overflow-y-auto rounded-xl border border-border bg-surface p-1.5 shadow-[var(--shadow-elevated)]"
        >
          {loading ? (
            <li className="px-3 py-2.5 text-sm text-muted-foreground">
              Searching eligible catalogue…
            </li>
          ) : errorText ? (
            <li className="px-3 py-2.5 text-sm text-muted-foreground">
              {errorText}. Press Enter to search full results.
            </li>
          ) : suggestions.length === 0 ? (
            <li className="px-3 py-2.5 text-sm text-muted-foreground">
              No matching suggestions for “{value.trim()}”. Press Enter to search.
            </li>
          ) : (
            suggestions.map((item, idx) => (
              <li
                key={`${item.kind}-${item.slug}`}
                id={`${listId}-opt-${idx}`}
                role="option"
                aria-selected={idx === activeIndex}
                onMouseEnter={() => setActiveIndex(idx)}
                onClick={() => {
                  setOpen(false);
                  router.push(item.href);
                }}
                className={`flex cursor-pointer items-center justify-between gap-3 rounded-lg px-3 py-2.5 text-sm transition-colors ${
                  idx === activeIndex
                    ? "bg-secondary text-foreground"
                    : "text-foreground/90 hover:bg-secondary/60"
                }`}
              >
                <span className="min-w-0 truncate font-medium">{item.label}</span>
                <span className="type-caption shrink-0 rounded border border-border bg-background px-1.5 py-0.5 text-muted-foreground uppercase">
                  {item.subtitle ?? item.kind}
                </span>
              </li>
            ))
          )}
        </ul>
      ) : null}
    </div>
  );
}
