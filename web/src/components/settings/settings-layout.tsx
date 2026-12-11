"use client";

import { useState } from "react";
import { AccountSecuritySection } from "@/components/settings/account-security-section";
import { PreferencesForm } from "@/components/settings/preferences-form";
import { PrivacySettingsSection } from "@/components/settings/privacy-settings-section";
import { ProfileSettingsForm } from "@/components/settings/profile-settings-form";
import {
  SettingsNavigation,
  type SettingsSectionId,
} from "@/components/settings/settings-navigation";
import type { SettingsPageData } from "@/lib/settings/data";

export interface SettingsLayoutProps {
  readonly data: SettingsPageData;
  readonly initialSection?: SettingsSectionId;
}

/**
 * Editorial settings workspace organizing profile, preferences, security, and privacy sections.
 */
export function SettingsLayout({
  data,
  initialSection = "profile",
}: SettingsLayoutProps) {
  const [activeSection, setActiveSection] =
    useState<SettingsSectionId>(initialSection);

  const handleSelectSection = (section: SettingsSectionId) => {
    setActiveSection(section);

    if (typeof window !== "undefined") {
      const nextUrl = new URL(window.location.href);
      nextUrl.searchParams.set("section", section);
      window.history.replaceState(null, "", nextUrl.toString());
    }
  };

  return (
    <div className="space-y-8">
      <header className="space-y-2 border-b border-border pb-6">
        <p className="type-label text-primary">Account Settings</p>
        <h1 className="type-h1 text-foreground">Workspace Preferences</h1>
        <p className="type-body-lg max-w-2xl text-muted-foreground">
          Keep your personal details, currency and locale defaults, and account
          security up to date.
        </p>
      </header>

      <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:gap-8">
        <SettingsNavigation
          activeSection={activeSection}
          onSelectSection={handleSelectSection}
        />

        <div
          id={`settings-panel-${activeSection}`}
          role="tabpanel"
          aria-labelledby={`settings-tab-${activeSection}`}
          className="min-w-0 flex-1"
        >
          {activeSection === "profile" ? (
            <ProfileSettingsForm
              initialFullName={data.fullName}
              displayName={data.displayName}
              initials={data.initials}
              email={data.email}
              createdAt={data.createdAt}
              avatarUrl={data.avatarUrl}
              hasSavedAvatar={Boolean(data.avatarPath)}
              locale={data.preferredLocale}
            />
          ) : null}

          {activeSection === "preferences" ? (
            <PreferencesForm
              initialCurrency={data.preferredCurrency}
              initialLocale={data.preferredLocale}
            />
          ) : null}

          {activeSection === "security" ? (
            <AccountSecuritySection
              email={data.email}
              pendingNewEmail={data.pendingNewEmail}
              isEmailVerified={data.isEmailVerified}
              hasEmailPasswordIdentity={data.hasEmailPasswordIdentity}
              createdAt={data.createdAt}
              lastSignInAt={data.lastSignInAt}
              locale={data.preferredLocale}
            />
          ) : null}

          {activeSection === "privacy" ? <PrivacySettingsSection /> : null}
        </div>
      </div>
    </div>
  );
}
