import { FinalCTASection } from "@/components/landing/final-cta-section";
import { HeroSection } from "@/components/landing/hero-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { InteriorStylesSection } from "@/components/landing/interior-styles-section";
import { PersonalizedFeaturesSection } from "@/components/landing/personalized-features-section";
import { ShopYourDesignSection } from "@/components/landing/shop-your-design-section";
import { TransformationGallerySection } from "@/components/landing/transformation-gallery-section";
import { Footer } from "@/components/layout/footer";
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
        <PersonalizedFeaturesSection />
        <FinalCTASection />
      </main>
      <Footer />
    </div>
  );
}
