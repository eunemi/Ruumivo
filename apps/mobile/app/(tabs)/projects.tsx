import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";

export default function ProjectsShellScreen() {
  return (
    <ShellScreen
      eyebrow="Projects"
      title="Room Workspaces"
      subtitle="Connects to existing Ruumivo FastAPI project and room endpoints once mobile authentication is enabled."
    >
      <StatusBanner
        tone="warning"
        label="Not Implemented"
        message="Project and room records are not simulated during the foundation milestone."
      />
    </ShellScreen>
  );
}
