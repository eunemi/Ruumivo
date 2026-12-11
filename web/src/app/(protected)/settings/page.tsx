import type { Metadata } from "next";
import { SettingsLayout } from "@/components/settings/settings-layout";
import {
  isSettingsSectionId,
  type SettingsSectionId,
} from "@/components/settings/settings-navigation";
import { getSettingsPageData } from "@/lib/settings/data";

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Settings — Ruumivo",
  robots: {
    index: false,
    follow: false,
  },
};

export interface SettingsPageProps {
  readonly searchParams: Promise<Record<string, string | string[] | undefined>>;
}

/**
 * Protected account settings page managing profile, preferences, security, and privacy disclosures.
 */
export default async function SettingsPage({
  searchParams,
}: SettingsPageProps) {
  const [resolvedParams, settingsData] = await Promise.all([
    searchParams,
    getSettingsPageData(),
  ]);

  const rawSection =
    typeof resolvedParams.section === "string"
      ? resolvedParams.section
      : undefined;
  const initialSection: SettingsSectionId = isSettingsSectionId(rawSection)
    ? rawSection
    : "profile";

  return <SettingsLayout data={settingsData} initialSection={initialSection} />;
}
