"use client";

import { useRouter } from "next/navigation";
import { useActionState, useState } from "react";
import { AvatarUploader } from "@/components/settings/avatar-uploader";
import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Badge, Button, Card, Input } from "@/components/ui";
import {
  updateProfileNameAction,
  type ProfileSettingsActionState,
} from "@/lib/settings/actions";
import {
  formatAccountTimestamp,
  MAX_PROFILE_FULL_NAME_LENGTH,
} from "@/lib/validation/profile";

export interface ProfileSettingsFormProps {
  readonly initialFullName: string;
  readonly displayName: string;
  readonly initials: string;
  readonly email: string | null;
  readonly createdAt: string | null;
  readonly avatarUrl: string | null;
  readonly hasSavedAvatar: boolean;
  readonly locale: string;
}

const INITIAL_STATE: ProfileSettingsActionState = { status: "idle" };

/**
 * Editable personal profile card managing avatar upload/removal, full name, and read-only account identity.
 */
export function ProfileSettingsForm({
  initialFullName,
  displayName,
  initials,
  email,
  createdAt,
  avatarUrl,
  hasSavedAvatar,
  locale,
}: ProfileSettingsFormProps) {
  const router = useRouter();
  const [fullNameInput, setFullNameInput] = useState(initialFullName);

  const [state, formAction, isPending] = useActionState(
    async (
      prevState: ProfileSettingsActionState,
      formData: FormData,
    ): Promise<ProfileSettingsActionState> => {
      const result = await updateProfileNameAction(prevState, formData);
      if (result.status === "success" && result.savedFullName !== undefined) {
        setFullNameInput(result.savedFullName);
        router.refresh();
      }
      return result;
    },
    INITIAL_STATE,
  );

  const savedBaseline =
    state.status === "success" && state.savedFullName !== undefined
      ? state.savedFullName
      : initialFullName;

  const hasUnsavedChanges = fullNameInput.trim() !== savedBaseline.trim();
  const memberSince = formatAccountTimestamp(createdAt, locale);

  return (
    <Card padding="lg" elevation="sm" className="space-y-6 bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-border pb-5">
        <div className="space-y-1.5">
          <h2 className="type-h2 text-foreground">Your Profile</h2>
          <p className="type-body-sm max-w-xl text-muted-foreground">
            Manage your personal information and make Ruumivo feel more like
            you.
          </p>
        </div>

        {hasUnsavedChanges ? (
          <Badge variant="warning">Unsaved changes</Badge>
        ) : null}
      </div>

      <AvatarUploader
        displayName={displayName}
        initials={initials}
        initialAvatarUrl={avatarUrl}
        hasSavedAvatar={hasSavedAvatar}
      />

      <form action={formAction} noValidate className="space-y-5">
        {state.status === "error" && state.formError ? (
          <SettingsStatusMessage variant="error" message={state.formError} />
        ) : null}

        {state.status === "success" && state.message ? (
          <SettingsStatusMessage variant="success" message={state.message} />
        ) : null}

        <div className="grid gap-5 sm:grid-cols-2">
          <Input
            id="profile-full-name"
            name="fullName"
            label="Full name"
            type="text"
            autoComplete="name"
            required
            maxLength={MAX_PROFILE_FULL_NAME_LENGTH}
            value={fullNameInput}
            onChange={(event) => setFullNameInput(event.target.value)}
            disabled={isPending}
            error={state.status === "error" ? state.fieldError : undefined}
            hint={`Shown across your workspace (${fullNameInput.trim().length}/${MAX_PROFILE_FULL_NAME_LENGTH} characters).`}
          />

          <Input
            id="profile-email"
            name="emailReadOnly"
            label="Email address"
            type="email"
            value={email ?? "Unavailable"}
            readOnly
            disabled
            hint="Managed under Account & Security."
          />
        </div>

        {memberSince ? (
          <p className="type-caption text-muted-foreground tabular-nums">
            Account created on {memberSince}
          </p>
        ) : null}

        <div className="flex flex-wrap items-center justify-end gap-3 border-t border-border pt-5">
          <Button
            type="button"
            variant="ghost"
            size="md"
            disabled={!hasUnsavedChanges || isPending}
            onClick={() => setFullNameInput(savedBaseline)}
          >
            Cancel
          </Button>
          <Button
            type="submit"
            variant="primary"
            size="md"
            disabled={isPending}
          >
            {isPending ? "Saving Changes..." : "Save Changes"}
          </Button>
        </div>
      </form>
    </Card>
  );
}
