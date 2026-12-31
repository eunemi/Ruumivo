import { useLocalSearchParams } from "expo-router";
import { ShellScreen } from "../../src/components/shell-screen";
import { InlineAlert } from "../../src/components/ui";

export default function DiscoverTabScreen() {
  const params = useLocalSearchParams<{ style?: string; product?: string }>();
  const selectedStyle =
    typeof params.style === "string" && /^[a-z0-9-]+$/i.test(params.style)
      ? params.style
      : null;
  const selectedProduct =
    typeof params.product === "string" && /^[a-z0-9-]+$/i.test(params.product)
      ? params.product
      : null;

  return (
    <ShellScreen
      eyebrow="Discover"
      title="Furniture & Styles"
      subtitle="Will expand into full browsing over Ruumivo's read-only public catalogue, search, and verified-domain price comparison APIs."
    >
      {selectedStyle ? (
        <InlineAlert
          tone="info"
          title="Style Filter Selected"
          message={`Requested style: ${selectedStyle}. Full mobile catalogue filtering arrives in an upcoming milestone.`}
        />
      ) : null}
      {selectedProduct ? (
        <InlineAlert
          tone="info"
          title="Product Selected"
          message={`Selected catalogue item slug: ${selectedProduct}. Full mobile product detail view arrives in an upcoming milestone.`}
        />
      ) : null}
      <InlineAlert
        tone="info"
        title="Preview Mode"
        message="Home screen discovery previews pull only eligible published records from FastAPI. No placeholder products, discounts, or inventory counts are fabricated here."
      />
    </ShellScreen>
  );
}
