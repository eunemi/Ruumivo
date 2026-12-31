import { useLocalSearchParams } from "expo-router";
import { ShellScreen } from "../../src/components/shell-screen";
import { InlineAlert } from "../../src/components/ui";

export default function ProjectsTabScreen() {
  const params = useLocalSearchParams<{ projectId?: string; roomId?: string }>();
  const projectId =
    typeof params.projectId === "string" && /^[0-9a-f-]{36}$/i.test(params.projectId)
      ? params.projectId
      : null;
  const roomId =
    typeof params.roomId === "string" && /^[0-9a-f-]{36}$/i.test(params.roomId)
      ? params.roomId
      : null;

  return (
    <ShellScreen
      eyebrow="Projects"
      title="Room Workspaces"
      subtitle="Connects to existing Ruumivo FastAPI project and room management endpoints."
    >
      {projectId ? (
        <InlineAlert
          tone="info"
          title="Workspace Context Received"
          message={`Project ID: ${projectId}${roomId ? ` · Room ID: ${roomId}` : ""}. Full mobile project and room management is scheduled for PART 15.5.`}
        />
      ) : null}
      <InlineAlert
        tone="warning"
        title="Scheduled for PART 15.5"
        message="Full mobile project creation, editing, and room management screens are intentionally deferred beyond the PART 15.4 dashboard milestone."
      />
    </ShellScreen>
  );
}
