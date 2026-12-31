"use client";

import { useRoomContext } from "@/components/room-workspace/room-context-provider";
import { cn } from "@/lib/cn";
import type { RoomWorkspaceSectionId } from "@/types/room-workspace";

const WORKSPACE_SECTIONS: ReadonlyArray<{
  readonly id: RoomWorkspaceSectionId;
  readonly label: string;
}> = [
  { id: "overview", label: "Overview" },
  { id: "room_photo", label: "Room Photo" },
  { id: "ai_designer", label: "AI Designer" },
  { id: "saved_designs", label: "Saved Designs" },
  { id: "customize", label: "Customize" },
  { id: "furniture_discovery", label: "Furniture Discovery" },
  { id: "budget_planner", label: "Budget Planner" },
  { id: "shopping_list", label: "Shopping List" },
];

/**
 * Accessible horizontal section navigation connecting all 8 room workspace views.
 * Never marks journey steps complete simply because a user navigates to a section.
 */
export function RoomJourneyNavigation() {
  const { activeSection, setActiveSection } = useRoomContext();

  return (
    <nav
      aria-label="Room workspace sections"
      className="overflow-x-auto pb-1"
    >
      <div
        role="tablist"
        aria-label="Room workspace sections"
        className="flex min-w-max items-center gap-1.5 rounded-xl border border-border bg-surface p-1.5"
      >
        {WORKSPACE_SECTIONS.map((section) => {
          const selected = activeSection === section.id;
          return (
            <button
              key={section.id}
              type="button"
              role="tab"
              aria-selected={selected}
              onClick={() => setActiveSection(section.id)}
              className={cn(
                "min-h-10 rounded-lg px-3.5 py-2 font-sans text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                selected
                  ? "bg-primary text-primary-foreground"
                  : "text-muted-foreground hover:bg-secondary/60 hover:text-foreground",
              )}
            >
              {section.label}
            </button>
          );
        })}
      </div>
    </nav>
  );
}
