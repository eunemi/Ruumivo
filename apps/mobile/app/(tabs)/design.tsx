import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";

export default function DesignShellScreen() {
  return (
    <ShellScreen
      eyebrow="AI Room Designer"
      title="Redesign Studio"
      subtitle="Reuses Ruumivo's private room upload, background job, and fail-closed AI generation services in a later milestone."
    >
      <StatusBanner
        tone="warning"
        label="Disabled Pending Approval"
        message="Production AI generation remains disabled until provider approval, live backend readiness, and mobile auth are complete."
      />
    </ShellScreen>
  );
}
