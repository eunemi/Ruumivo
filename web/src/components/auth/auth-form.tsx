import type { FormEventHandler, FormHTMLAttributes, ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface AuthFormProps {
  readonly eyebrow?: string;
  readonly title: string;
  readonly description: string;
  readonly statusBanner?: ReactNode;
  readonly errorBanner?: ReactNode;
  readonly footer?: ReactNode;
  readonly action?: FormHTMLAttributes<HTMLFormElement>["action"];
  readonly onSubmit?: FormEventHandler<HTMLFormElement>;
  readonly className?: string;
  readonly children: ReactNode;
}

/**
 * Shared editorial form wrapper enforcing consistent heading hierarchy, validation banner placement, and spacing.
 */
export function AuthForm({
  eyebrow,
  title,
  description,
  statusBanner,
  errorBanner,
  footer,
  action,
  onSubmit,
  className,
  children,
}: AuthFormProps) {
  return (
    <section aria-labelledby="auth-page-heading" className={cn("space-y-6", className)}>
      <div className="space-y-2.5">
        {eyebrow ? (
          <p className="type-label text-primary">{eyebrow}</p>
        ) : null}

        <h1 id="auth-page-heading" className="type-h1 text-foreground">
          {title}
        </h1>

        <p className="type-body text-muted-foreground">{description}</p>
      </div>

      {statusBanner}
      {errorBanner}

      <form
        noValidate
        action={action}
        onSubmit={onSubmit}
        className="space-y-5"
      >
        {children}
      </form>

      {footer ? (
        <div className="border-t border-border pt-5">{footer}</div>
      ) : null}
    </section>
  );
}
