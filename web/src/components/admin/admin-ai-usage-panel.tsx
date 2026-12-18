import { Badge, Card } from "@/components/ui";

/**
 * Isolated administrative cost-monitoring panel kept fail-closed until a verified
 * server-side RBAC role system is configured. Renders zero fabricated metrics or charts.
 */
export function AdminAiUsagePanel() {
  return (
    <div className="space-y-6">
      <div className="space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="type-h2 text-foreground">AI Cost Monitoring</h1>
          <Badge variant="warning">Admin Authorization Pending</Badge>
          <Badge variant="neutral">AI Execution Disabled</Badge>
        </div>
        <p className="type-body-sm text-muted-foreground">
          Administrative expenditure dashboards, policy mutations, and emergency runtime switches remain locked until a trusted server-side RBAC role system is approved and configured.
        </p>
      </div>

      <Card padding="lg" elevation="sm" className="space-y-4 bg-surface">
        <h2 className="type-h4 text-foreground">Access Gate Active</h2>
        <p className="type-body-sm text-muted-foreground">
          No financial records, provider pricing rules, global budgets, or private user data are loaded in this view. Client-editable profile metadata and email addresses are never trusted for administrative privileges.
        </p>
        <div className="grid gap-3 rounded-xl border border-border bg-secondary/35 p-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <p className="text-muted-foreground">Daily Expenditure</p>
            <p className="mt-1 font-semibold text-foreground">Locked</p>
          </div>
          <div>
            <p className="text-muted-foreground">Monthly Expenditure</p>
            <p className="mt-1 font-semibold text-foreground">Locked</p>
          </div>
          <div>
            <p className="text-muted-foreground">Outstanding Reservations</p>
            <p className="mt-1 font-semibold text-foreground">Locked</p>
          </div>
          <div>
            <p className="text-muted-foreground">Reconciliation Backlog</p>
            <p className="mt-1 font-semibold text-foreground">Locked</p>
          </div>
        </div>
      </Card>
    </div>
  );
}
