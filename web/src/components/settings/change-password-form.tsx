"use client";

import { useActionState, useState } from "react";
import { PasswordInput } from "@/components/auth/password-input";
import { PasswordRequirements } from "@/components/auth/password-requirements";
import { SettingsStatusMessage } from "@/components/settings/settings-status-message";
import { Button } from "@/components/ui";
import {
  changePasswordAction,
  type ChangePasswordActionState,
} from "@/lib/settings/actions";

export interface ChangePasswordFormProps {
  readonly hasEmailPasswordIdentity: boolean;
}

const INITIAL_STATE: ChangePasswordActionState = { status: "idle" };

/**
 * Authenticated password rotation form requiring current-password proof before mutation.
 */
export function ChangePasswordForm({
  hasEmailPasswordIdentity,
}: ChangePasswordFormProps) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");

  const [state, formAction, isPending] = useActionState(
    async (
      prevState: ChangePasswordActionState,
      formData: FormData,
    ): Promise<ChangePasswordActionState> => {
      const result = await changePasswordAction(prevState, formData);
      if (result.status === "success") {
        setCurrentPassword("");
        setNewPassword("");
        setConfirmPassword("");
      }
      return result;
    },
    INITIAL_STATE,
  );

  if (!hasEmailPasswordIdentity) {
    return (
      <SettingsStatusMessage
        variant="info"
        title="Password changes unavailable"
        message="This account does not use an email and password login credential."
      />
    );
  }

  return (
    <form action={formAction} noValidate className="space-y-5">
      {state.status === "error" && state.formError ? (
        <SettingsStatusMessage variant="error" message={state.formError} />
      ) : null}

      {state.status === "success" && state.message ? (
        <SettingsStatusMessage variant="success" message={state.message} />
      ) : null}

      <PasswordInput
        id="settings-current-password"
        name="currentPassword"
        label="Current password"
        autoComplete="current-password"
        required
        value={currentPassword}
        onChange={(event) => setCurrentPassword(event.target.value)}
        disabled={isPending}
        error={
          state.status === "error"
            ? state.fieldErrors?.currentPassword
            : undefined
        }
        hint="Required to verify your identity before updating your password."
      />

      <div className="grid gap-5 sm:grid-cols-2">
        <PasswordInput
          id="settings-new-password"
          name="newPassword"
          label="New password"
          autoComplete="new-password"
          required
          value={newPassword}
          onChange={(event) => setNewPassword(event.target.value)}
          disabled={isPending}
          error={
            state.status === "error"
              ? state.fieldErrors?.newPassword
              : undefined
          }
        />

        <PasswordInput
          id="settings-confirm-password"
          name="confirmPassword"
          label="Confirm new password"
          autoComplete="new-password"
          required
          value={confirmPassword}
          onChange={(event) => setConfirmPassword(event.target.value)}
          disabled={isPending}
          error={
            state.status === "error"
              ? state.fieldErrors?.confirmPassword
              : undefined
          }
        />
      </div>

      <PasswordRequirements
        password={newPassword}
        confirmPassword={confirmPassword}
        showMatchRule
      />

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-5">
        <p className="type-caption max-w-md text-muted-foreground">
          Updating your password keeps your existing active sessions on other
          devices signed in until you sign out there.
        </p>

        <Button type="submit" variant="primary" size="md" disabled={isPending}>
          {isPending ? "Updating Password..." : "Update Password"}
        </Button>
      </div>
    </form>
  );
}
