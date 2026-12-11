import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Badge, Card } from "@/components/ui";

const PLANNED_DELETION_LIFECYCLE = [
  "Re-verify user identity and active session credentials",
  "Remove profile metadata and design preferences from PostgreSQL",
  "Cascade-delete user-owned room projects and space notes",
  "Purge uploaded private room photographs and AI redesign renders from storage",
  "Delete persisted private profile avatar objects from the avatars bucket",
  "Remove authentication identity in Supabase Auth and enforce retention rules",
] as const;

/**
 * Privacy posture overview, legal document launch status, and non-destructive future deletion roadmap.
 */
export function PrivacySettingsSection() {
  return (
    <Card padding="lg" elevation="sm" className="space-y-6 bg-surface">
      <div className="space-y-1.5 border-b border-border pb-5">
        <h2 className="type-h2 text-foreground">Privacy</h2>
        <p className="type-body-sm max-w-xl text-muted-foreground">
          How Ruumivo safeguards your personal details, room photography, and
          future data lifecycle controls.
        </p>
      </div>

      <div className="space-y-4 rounded-xl border border-border bg-secondary/40 p-5">
        <h3 className="type-h4 text-foreground">Private by Architecture</h3>
        <ul className="space-y-2 text-sm text-muted-foreground">
          <li>
            Profile avatars are stored in a private Supabase Storage bucket (
            <code className="text-foreground">avatars</code>) accessible only
            via short-lived signed URLs after verifying ownership.
          </li>
          <li>
            Your profile, currency, and locale preferences are protected by
            PostgreSQL Row Level Security scoped strictly to your authenticated
            account ID.
          </li>
          <li>
            Protected workspace routes disable shared proxy caching (
            <code className="text-foreground">Cache-Control: private, no-store</code>
            ).
          </li>
        </ul>
      </div>

      <SettingsStatusMessage
        variant="warning"
        title="Privacy Policy & Terms pending launch"
        message="Official Privacy Policy (/privacy) and Terms of Service (/terms) documents are required prior to public launch and are not yet published."
      />

      <div className="space-y-4 border-t border-border pt-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="space-y-1">
            <h3 className="type-h4 text-foreground">Account &amp; Data Deletion</h3>
            <p className="type-body-sm text-muted-foreground">
              Self-service account deletion will activate once full storage and
              AI asset cleanup workers are verified.
            </p>
          </div>
          <Badge variant="neutral">Coming in Future Phase</Badge>
        </div>

        <ol className="list-decimal space-y-1.5 pl-5 font-sans text-sm text-muted-foreground">
          {PLANNED_DELETION_LIFECYCLE.map((step) => (
            <li key={step}>{step}</li>
          ))}
        </ol>

        <p className="type-caption rounded-lg border border-border bg-background px-3.5 py-2.5 text-muted-foreground">
          Account deletion cannot be triggered here yet. Deleting database rows
          alone would not purge future cloud storage assets without dedicated
          server cleanup.
        </p>
      </div>
    </Card>
  );
}
