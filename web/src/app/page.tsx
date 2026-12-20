import { FinalCTASection } from "@/components/landing/final-cta-section";
import { HeroSection } from "@/components/landing/hero-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { InteriorStylesSection } from "@/components/landing/interior-styles-section";
import { PersonalizedFeaturesSection } from "@/components/landing/personalized-features-section";
import { ShopYourDesignSection } from "@/components/landing/shop-your-design-section";
import { StyleMarqueeBand } from "@/components/landing/style-marquee-band";
import { TransformationGallerySection } from "@/components/landing/transformation-gallery-section";
import { Footer } from "@/components/layout/footer";
import { Navbar } from "@/components/layout/navbar";
import {
  getNavbarDisplayLabel,
  getVerifiedAuthContext,
} from "@/lib/supabase/auth-context";
import { getUserInitials } from "@/lib/dashboard/formatters";

export default async function HomePage() {
  const authContext = await getVerifiedAuthContext();
  const displayName = getNavbarDisplayLabel(authContext);

  return (
    <div className="paper-grain min-h-screen bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-[4px] focus:border focus:border-primary focus:bg-surface focus:px-4 focus:py-2.5 focus:font-sans focus:text-sm focus:font-medium focus:text-foreground focus:shadow-[var(--shadow-elevated)]"
      >
        Skip to main content
      </a>
      <Navbar
        user={
          displayName
            ? {
                displayName,
                initials: getUserInitials(displayName),
                avatarUrl: authContext.profile?.avatarUrl ?? null,
              }
            : null
        }
      />
      <main id="main-content" tabIndex={-1} className="outline-none">
        <HeroSection />
        <StyleMarqueeBand />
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
