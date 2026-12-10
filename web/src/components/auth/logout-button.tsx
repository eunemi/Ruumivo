"use client";

import { useFormStatus } from "react-dom";
import { signOutAction } from "@/lib/auth/actions";
import {
  Button,
  type ButtonSize,
  type ButtonVariant,
} from "@/components/ui";

export interface LogoutButtonProps {
  readonly variant?: ButtonVariant;
  readonly size?: ButtonSize;
  readonly fullWidth?: boolean;
  readonly className?: string;
  readonly onSubmitted?: () => void;
}

function LogoutSubmitButton({
  variant = "ghost",
  size = "sm",
  fullWidth = false,
  className,
  onSubmitted,
}: LogoutButtonProps) {
  const { pending } = useFormStatus();

  return (
    <Button
      type="submit"
      variant={variant}
      size={size}
      fullWidth={fullWidth}
      disabled={pending}
      onClick={onSubmitted}
      className={className}
    >
      {pending ? "Signing Out..." : "Sign Out"}
    </Button>
  );
}

/**
 * Mutation-safe POST Server Action form button for ending the active Supabase browser session.
 */
export function LogoutButton(props: LogoutButtonProps) {
  return (
    <form action={signOutAction} className={props.fullWidth ? "w-full" : undefined}>
      <LogoutSubmitButton {...props} />
    </form>
  );
}
