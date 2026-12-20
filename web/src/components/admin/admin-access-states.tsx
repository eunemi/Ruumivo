import Link from "next/link";
import { Badge, Button, Card } from "@/components/ui";
import {
  ADMIN_LOGIN_ROUTE,
  DEFAULT_AUTHENTICATED_ROUTE,
} from "@/config/routes";

export function AdminAccessDenied({
  title = "Administrative Access Required",
  message = "Your account does not currently have permission to view this administrative area.",
  code,
}: {
  readonly title?: string;
  readonly message?: string;
  readonly code?: string;
}) {
  return (
    <Card padding="lg" elevation="sm" className="mx-auto max-w-xl space-y-4 bg-surface">
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant="neutral">403 Restricted</Badge>
        {code ? <Badge variant="warning">{code}</Badge> : null}
      </div>
      <h1 className="type-h2 text-foreground">{title}</h1>
      <p className="type-body-sm text-muted-foreground">{message}</p>
      <div className="flex flex-wrap gap-3 pt-2">
        <Link href={DEFAULT_AUTHENTICATED_ROUTE}>
          <Button variant="primary" size="sm">
            Return to Dashboard
          </Button>
        </Link>
      </div>
    </Card>
  );
}

export function AdminSessionExpired() {
  return (
    <Card padding="lg" elevation="sm" className="mx-auto max-w-xl space-y-4 bg-surface">
      <Badge variant="warning">Session Expired</Badge>
      <h1 className="type-h2 text-foreground">Please Sign In Again</h1>
      <p className="type-body-sm text-muted-foreground">
        Your verified administrative session is no longer active. Sign in again to continue.
      </p>
      <div className="pt-2">
        <Link href={ADMIN_LOGIN_ROUTE}>
          <Button variant="primary" size="sm">
            Go to Admin Sign In
          </Button>
        </Link>
      </div>
    </Card>
  );
}

export function AdminAuthorizationUnavailable({
  statusLabel = "Authorization Unavailable",
  message = "Administrative authorization could not be verified. Access remains blocked until the authorization service is ready.",
}: {
  readonly statusLabel?: string;
  readonly message?: string;
}) {
  return (
    <Card padding="lg" elevation="sm" className="mx-auto max-w-xl space-y-4 bg-surface">
      <Badge variant="warning">{statusLabel}</Badge>
      <h1 className="type-h2 text-foreground">Admin Access Locked</h1>
      <p className="type-body-sm text-muted-foreground">{message}</p>
      <div className="pt-2">
        <Link href={DEFAULT_AUTHENTICATED_ROUTE}>
          <Button variant="secondary" size="sm">
            Back to Workspace
          </Button>
        </Link>
      </div>
    </Card>
  );
}
