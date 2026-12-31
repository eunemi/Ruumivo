import { ShellScreen } from "../../src/components/shell-screen";
import { StatusBanner } from "../../src/components/status-banner";

export default function DiscoverShellScreen() {
  return (
    <ShellScreen
      eyebrow="Discover"
      title="Furniture Catalogue"
      subtitle="Will connect to Ruumivo's read-only public catalogue, search, and exact-variant price comparison APIs."
    >
      <StatusBanner
        tone="neutral"
        label="Coming in Next Phase"
        message="No placeholder furniture products, prices, or retailer offers are fabricated here."
      />
    </ShellScreen>
  );
}
