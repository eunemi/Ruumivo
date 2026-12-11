import { ChangePasswordForm } from "@/components/settings/change-password-form";
import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Badge, Card } from "@/components/ui";
import { formatAccountTimestamp } from "@/lib/validation/profile";

export interface AccountSecuritySectionProps {
  readonly email: string | null;
  readonly pendingNewEmail: string | null;
  readonly isEmailVerified: boolean;
  readonly hasEmailPasswordIdentity: boolean;
  readonly createdAt: string | null;
  readonly lastSignInAt: string | null;
  readonly locale: string;
}

/**
 * Verified account identity overview and authenticated password rotation card.
 */
export function AccountSecuritySection({
  email,
  pendingNewEmail,
  isEmailVerified,
  hasEmailPasswordIdentity,
  createdAt,
  lastSignInAt,
  locale,
}: AccountSecuritySectionProps) {
  const memberSince = formatAccountTimestamp(createdAt, locale);
  const lastSignIn = formatAccountTimestamp(lastSignInAt, locale);

  return (
    <div className="space-y-6">
      <Card padding="lg" elevation="sm" className="space-y-6 bg-surface">
        <div className="space-y-1.5 border-b border-border pb-5">
          <h2 className="type-h2 text-foreground">Account &amp; Security</h2>
          <p className="type-body-sm max-w-xl text-muted-foreground">
            Review your verified authentication details and manage your account
            password.
          </p>
        </div>

        <dl className="grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-border bg-secondary/35 p-4">
            <dt className="type-caption font-medium text-muted-foreground">
              Registered email address
            </dt>
            <dd className="mt-1.5 flex flex-wrap items-center gap-2">
              <span className="type-body-sm font-semibold break-all text-foreground">
                {email ?? "Unavailable"}
              </span>
              <Badge variant={isEmailVerified ? "success" : "warning"}>
                {isEmailVerified ? "Verified" : "Unverified"}
              </Badge>
            </dd>
          </div>

          <div className="rounded-xl border border-border bg-secondary/35 p-4">
            <dt className="type-caption font-medium text-muted-foreground">
              Account timeline
            </dt>
            <dd className="mt-1.5 space-y-0.5 text-sm text-foreground tabular-nums">
              <p>Created: {memberSince ?? "Unavailable"}</p>
              {lastSignIn ? (
                <p className="type-caption text-muted-foreground">
                  Last signed in: {lastSignIn}
                </p>
              ) : null}
            </dd>
          </div>
        </dl>

        {pendingNewEmail ? (
          <SettingsStatusMessage
            variant="info"
            title="Pending email change confirmation"
            message={`A change request to ${pendingNewEmail} is awaiting confirmation. Your verified login email remains ${email ?? "unchanged"} until verification completes.`}
          />
        ) : null}

        <SettingsStatusMessage
          variant="pending"
          title="Email changes currently read-only"
          message="Self-service email updates remain disabled until custom production SMTP and confirmation templates are configured in the Supabase project."
        />

        <div className="space-y-4 border-t border-border pt-6">
          <div className="space-y-1">
            <h3 className="type-h4 text-foreground">Change Password</h3>
            <p className="type-body-sm text-muted-foreground">
              Enter your current password to verify your identity before setting
              a new one.
            </p>
          </div>

          <ChangePasswordForm
            hasEmailPasswordIdentity={hasEmailPasswordIdentity}
          />
        </div>
      </Card>
    </div>
  );
}
