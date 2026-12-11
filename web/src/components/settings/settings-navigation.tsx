"use client";

import type { KeyboardEvent } from "react";
import { cn } from "@/lib/cn";

export type SettingsSectionId =
  | "profile"
  | "preferences"
  | "security"
  | "privacy";

export interface SettingsSectionMeta {
  readonly id: SettingsSectionId;
  readonly label: string;
  readonly description: string;
}

export const SETTINGS_SECTIONS: ReadonlyArray<SettingsSectionMeta> = [
  {
    id: "profile",
    label: "Personal Profile",
    description: "Name and photo",
  },
  {
    id: "preferences",
    label: "Preferences",
    description: "Currency and locale",
  },
  {
    id: "security",
    label: "Account & Security",
    description: "Password and email status",
  },
  {
    id: "privacy",
    label: "Privacy",
    description: "Storage and data policies",
  },
];

export function isSettingsSectionId(
  value: string | undefined,
): value is SettingsSectionId {
  return SETTINGS_SECTIONS.some((section) => section.id === value);
}

export interface SettingsNavigationProps {
  readonly activeSection: SettingsSectionId;
  readonly onSelectSection: (section: SettingsSectionId) => void;
}

/**
 * Accessible keyboard-navigable section rail adapting cleanly from mobile tabs to desktop sidebar.
 */
export function SettingsNavigation({
  activeSection,
  onSelectSection,
}: SettingsNavigationProps) {
  const handleKeyDown = (
    event: KeyboardEvent<HTMLButtonElement>,
    index: number,
  ) => {
    let nextIndex: number | null = null;
    if (event.key === "ArrowRight" || event.key === "ArrowDown") {
      nextIndex = (index + 1) % SETTINGS_SECTIONS.length;
    } else if (event.key === "ArrowLeft" || event.key === "ArrowUp") {
      nextIndex =
        (index - 1 + SETTINGS_SECTIONS.length) % SETTINGS_SECTIONS.length;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else if (event.key === "End") {
      nextIndex = SETTINGS_SECTIONS.length - 1;
    }

    if (nextIndex === null) {
      return;
    }

    event.preventDefault();
    const targetSection = SETTINGS_SECTIONS[nextIndex];
    if (targetSection) {
      onSelectSection(targetSection.id);
      const button = document.getElementById(`settings-tab-${targetSection.id}`);
      button?.focus();
    }
  };

  return (
    <nav aria-label="Account settings sections" className="lg:w-64 lg:shrink-0">
      <div
        role="tablist"
        aria-label="Settings categories"
        className="flex flex-wrap gap-2 lg:flex-col lg:gap-1.5"
      >
        {SETTINGS_SECTIONS.map((section, index) => {
          const isSelected = section.id === activeSection;
          return (
            <button
              key={section.id}
              id={`settings-tab-${section.id}`}
              type="button"
              role="tab"
              aria-selected={isSelected}
              aria-controls={`settings-panel-${section.id}`}
              tabIndex={isSelected ? 0 : -1}
              onClick={() => onSelectSection(section.id)}
              onKeyDown={(event) => handleKeyDown(event, index)}
              className={cn(
                "min-h-11 rounded-xl border px-3.5 py-2.5 text-left transition-colors",
                "focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                isSelected
                  ? "border-primary/40 bg-secondary text-foreground"
                  : "border-border bg-surface text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
              )}
            >
              <span className="block font-sans text-sm font-semibold">
                {section.label}
              </span>
              <span className="type-caption hidden text-muted-foreground lg:block">
                {section.description}
              </span>
            </button>
          );
        })}
      </div>
    </nav>
  );
}
