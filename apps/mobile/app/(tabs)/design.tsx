import { useLocalSearchParams } from "expo-router";
import { ShellScreen } from "../../src/components/shell-screen";
import { InlineAlert } from "../../src/components/ui";

export default function DesignTabScreen() {
  const params = useLocalSearchParams<{ style?: string }>();
  const selectedStyle =
    typeof params.style === "string" && /^[a-z0-9-]+$/i.test(params.style)
      ? params.style
      : null;

  return (
    <ShellScreen
      eyebrow="AI Room Designer"
      title="Redesign Studio"
      subtitle="Entry point for Ruumivo's private room upload, background job, and fail-closed AI generation services."
    >
      {selectedStyle ? (
        <InlineAlert
          tone="info"
          title="Style Context Passed"
          message={`Selected interior style slug: ${selectedStyle}. No AI generation was started automatically.`}
        />
      ) : null}
      <InlineAlert
        tone="warning"
        title="Disabled Pending Approval"
        message="Production AI generation remains disabled until provider approval, live backend readiness, and mobile design workflows are complete. Selecting this tab triggers zero paid AI requests."
      />
    </ShellScreen>
  );
}
