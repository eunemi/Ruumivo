import { FormStatus } from "@/components/auth/form-status";
import { FinalCTASection } from "@/components/landing/final-cta-section";
import { HeroSection } from "@/components/landing/hero-section";
import { HowItWorksSection } from "@/components/landing/how-it-works-section";
import { InteriorStylesSection } from "@/components/landing/interior-styles-section";
import { PersonalizedFeaturesSection } from "@/components/landing/personalized-features-section";
import { ShopYourDesignSection } from "@/components/landing/shop-your-design-section";
import { TransformationGallerySection } from "@/components/landing/transformation-gallery-section";
import { Footer } from "@/components/layout/footer";
import { Navbar } from "@/components/layout/navbar";
import { Container } from "@/components/ui";
import {
  getNavbarDisplayLabel,
  getVerifiedAuthContext,
} from "@/lib/supabase/auth-context";

interface HomePageProps {
  readonly searchParams: Promise<{
    readonly auth?: string;
  }>;
}

export default async function HomePage({ searchParams }: HomePageProps) {
  const [authContext, resolvedParams] = await Promise.all([
    getVerifiedAuthContext(),
    searchParams,
  ]);

  const displayName = getNavbarDisplayLabel(authContext);
  const showVerifiedNotice =
    Boolean(authContext.user) && resolvedParams.auth === "verified";

  return (
    <div className="min-h-screen bg-background text-foreground">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-50 focus:rounded-lg focus:border focus:border-primary focus:bg-surface focus:px-4 focus:py-2.5 focus:font-sans focus:text-sm focus:font-medium focus:text-foreground focus:shadow-[var(--shadow-elevated)]"
      >
        Skip to main content
      </a>
      <Navbar user={displayName ? { displayName } : null} />
      <main id="main-content" tabIndex={-1} className="outline-none">
        {showVerifiedNotice ? (
          <div className="border-b border-border bg-background py-3">
            <Container>
              <FormStatus
                tone="success"
                title="Email Verified"
                message="Your email address has been confirmed and your session is active."
              />
            </Container>
          </div>
        ) : null}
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
