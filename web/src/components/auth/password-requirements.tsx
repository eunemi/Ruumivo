import { MIN_PASSWORD_LENGTH } from "@/lib/validation/auth";
import { cn } from "@/lib/cn";

export interface PasswordRequirementsProps {
  readonly id?: string;
  readonly password: string;
  readonly confirmPassword?: string;
  readonly showMatchRule?: boolean;
  readonly className?: string;
}

interface RequirementRowProps {
  readonly met: boolean;
  readonly hasInput: boolean;
  readonly label: string;
}

function RequirementRow({ met, hasInput, label }: RequirementRowProps) {
  return (
    <li className="flex items-start gap-2">
      <span
        aria-hidden="true"
        className={cn(
          "mt-0.5 inline-flex h-4 w-4 shrink-0 items-center justify-center rounded-full border",
          met
            ? "border-success bg-success-surface text-success"
            : hasInput
              ? "border-border-strong bg-surface text-muted-foreground"
              : "border-border bg-surface text-muted-foreground",
        )}
      >
        {met ? (
          <svg width="10" height="10" viewBox="0 0 12 12" fill="none">
            <path
              d="M2.5 6.2L5 8.7L9.5 3.5"
              stroke="currentColor"
              strokeWidth="1.75"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        ) : (
          <span className="h-1.5 w-1.5 rounded-full bg-current" />
        )}
      </span>
      <span
        className={cn(
          "type-caption",
          met ? "font-medium text-success-foreground" : "text-muted-foreground",
        )}
      >
        {label}
      </span>
    </li>
  );
}

/**
 * Displays the baseline password requirements without restricting passphrases or password managers.
 */
export function PasswordRequirements({
  id,
  password,
  confirmPassword = "",
  showMatchRule = false,
  className,
}: PasswordRequirementsProps) {
  const meetsMinLength = password.length >= MIN_PASSWORD_LENGTH;
  const passwordsMatch =
    password.length > 0 && confirmPassword.length > 0 && password === confirmPassword;

  return (
    <div
      id={id}
      className={cn(
        "rounded-xl border border-border bg-secondary/55 px-3.5 py-3",
        className,
      )}
    >
      <p className="type-caption font-semibold text-foreground">
        Password requirements
      </p>
      <ul className="mt-2 space-y-1.5">
        <RequirementRow
          met={meetsMinLength}
          hasInput={password.length > 0}
          label={`At least ${MIN_PASSWORD_LENGTH} characters (proposed baseline)`}
        />
        {showMatchRule ? (
          <RequirementRow
            met={passwordsMatch}
            hasInput={confirmPassword.length > 0}
            label="Confirmation matches your password"
          />
        ) : null}
        <li className="type-caption pl-6 text-muted-foreground">
          Long passphrases and password-manager paste are supported.
        </li>
      </ul>
    </div>
  );
}
