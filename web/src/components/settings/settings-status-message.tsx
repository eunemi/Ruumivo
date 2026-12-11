import { FormError } from "@/components/auth/form-error";
import { FormStatus, type FormStatusTone } from "@/components/auth/form-status";

export interface SettingsStatusMessageProps {
  readonly id?: string;
  readonly variant: "error" | FormStatusTone;
  readonly title?: string;
  readonly message?: string;
  readonly className?: string;
}

/**
 * Unified accessible inline feedback banner for settings updates, errors, and honest capability notices.
 */
export function SettingsStatusMessage({
  id,
  variant,
  title,
  message,
  className,
}: SettingsStatusMessageProps) {
  if (!message) {
    return null;
  }

  if (variant === "error") {
    return (
      <FormError id={id} title={title} message={message} className={className} />
    );
  }

  return (
    <FormStatus
      id={id}
      tone={variant}
      title={title}
      message={message}
      className={className}
    />
  );
}
