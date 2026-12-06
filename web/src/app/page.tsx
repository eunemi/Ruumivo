import { HeroSection } from "@/components/landing/hero-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { InteriorStylesSection } from "@/components/landing/interior-styles-section";
import { ShopYourDesignSection } from "@/components/landing/shop-your-design-section";
import { TransformationGallerySection } from "@/components/landing/transformation-gallery-section";
import { Navbar } from "@/components/layout/navbar";

export default function HomePage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <Navbar />
      <main>
        <HeroSection />
        <InteriorStylesSection />
        <HowItWorksSection />
        <TransformationGallerySection />
        <ShopYourDesignSection />
      </main>
    </div>
  );
}
