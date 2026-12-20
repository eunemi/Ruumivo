import { CatalogueGridSkeleton } from "@/components/catalogue/catalogue-states";
import { Container, Section } from "@/components/ui";

export default function FurnitureLoading() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <Section spacing="md" background="default">
        <Container size="wide" className="space-y-8">
          <div className="h-12 w-72 animate-pulse rounded bg-secondary" />
          <CatalogueGridSkeleton count={8} />
        </Container>
      </Section>
    </div>
  );
}
