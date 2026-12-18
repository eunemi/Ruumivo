import type { Metadata } from "next";
import { DesignerRoomSelector } from "@/components/designer/designer-room-selector";
import { getDesignerRoomSelectionData } from "@/lib/designer/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "AI Room Designer — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

/**
 * Authorized entry point for selecting an existing room before entering the AI Room Designer.
 */
export default async function DesignerEntryPage() {
  const selectionData = await getDesignerRoomSelectionData();
  return <DesignerRoomSelector data={selectionData} />;
}
