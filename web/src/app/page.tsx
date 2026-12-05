import { HeroSection } from "@/components/landing/hero-section";
import { InteriorStylesSection } from "@/components/landing/interior-styles-section";
import { Navbar } from "@/components/layout/navbar";

export default function HomePage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <Navbar />
      <main>
        <HeroSection />
        <InteriorStylesSection />
      </main>
    </div>
  );
}
