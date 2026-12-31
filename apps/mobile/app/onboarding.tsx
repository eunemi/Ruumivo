import { router } from "expo-router";
import { useRef, useState, type ComponentRef } from "react";
import {
  ScrollView,
  useWindowDimensions,
  View,
  type NativeScrollEvent,
  type NativeSyntheticEvent,
} from "react-native";
import {
  AppCard,
  AppHeading,
  AppScreen,
  AppText,
  OutlineButton,
  PrimaryButton,
  StatusBadge,
  TextButton,
} from "../src/components/ui";
import { useAuth } from "../src/providers/mobile-auth-provider";
import { useTheme } from "../src/theme";

const SLIDES = [
  {
    key: "welcome",
    eyebrow: "Welcome to Ruumivo",
    title: "Reimagine your space. Redefine your home.",
    description:
      "Discover a smarter way to design your home with AI-powered interior inspiration.",
    note: "No device permissions are requested during onboarding.",
  },
  {
    key: "dream-room",
    eyebrow: "Step 1 · Room Redesign",
    title: "Design Your Dream Room",
    description:
      "Upload room photographs when ready, select Indian or international interior styles, and explore personalized AI-generated room concepts.",
    note: "Production AI generation activates only after provider approval and explicit consent.",
  },
  {
    key: "discover-furniture",
    eyebrow: "Step 2 · Furniture Discovery",
    title: "Discover Furniture You Love",
    description:
      "Browse published catalogue recommendations, inspect exact product variants, and compare eligible verified-domain retailer offers.",
    note: "Prices shown later reflect recorded observations, not live checkout guarantees.",
  },
  {
    key: "budget",
    eyebrow: "Step 3 · Plan & Shop",
    title: "Design Within Your Budget",
    description:
      "Set room furnishing budgets, compare affordable alternatives, save favorites to wishlists, and track organized shopping lists.",
    note: "Ruumivo is a design and shopping planning platform, not a direct checkout store.",
  },
] as const;

export default function OnboardingScreen() {
  const { theme } = useTheme();
  const { width } = useWindowDimensions();
  const { completeOnboarding, skipOnboarding } = useAuth();
  const pagerRef = useRef<ComponentRef<typeof ScrollView> | null>(null);
  const [pageIndex, setPageIndex] = useState(0);

  const slideWidth = Math.max(240, width - theme.layout.screenPaddingHorizontal * 2);
  const isLast = pageIndex === SLIDES.length - 1;

  const goToPage = (next: number) => {
    const clamped = Math.max(0, Math.min(SLIDES.length - 1, next));
    setPageIndex(clamped);
    pagerRef.current?.scrollTo({ x: clamped * slideWidth, animated: true });
  };

  const handleScrollEnd = (e: NativeSyntheticEvent<NativeScrollEvent>) => {
    const x = e.nativeEvent.contentOffset.x;
    const computed = Math.round(x / slideWidth);
    if (Number.isFinite(computed)) {
      setPageIndex(Math.max(0, Math.min(SLIDES.length - 1, computed)));
    }
  };

  const handleGetStarted = async () => {
    await completeOnboarding();
    router.replace("/(auth)/welcome");
  };

  const handleSkip = async () => {
    await skipOnboarding();
    router.replace("/(auth)/welcome");
  };

  const handleSignIn = async () => {
    await completeOnboarding();
    router.replace("/(auth)/login");
  };

  return (
    <AppScreen scrollable>
      <View
        style={{
          flexDirection: "row",
          alignItems: "center",
          justifyContent: "space-between",
        }}
      >
        <StatusBadge label="Ruumivo" tone="neutral" />
        <TextButton label="Skip" onPress={() => void handleSkip()} size="sm" />
      </View>

      <ScrollView
        ref={pagerRef}
        horizontal
        pagingEnabled
        showsHorizontalScrollIndicator={false}
        onMomentumScrollEnd={handleScrollEnd}
        accessibilityLabel="Onboarding slides"
      >
        {SLIDES.map((slide, idx) => (
          <View key={slide.key} style={{ width: slideWidth, paddingVertical: theme.spacing.lg }}>
            <AppCard style={{ gap: theme.spacing.md, minHeight: 280, justifyContent: "space-between" }}>
              <View style={{ gap: theme.spacing.sm }}>
                <AppText variant="label" color="primary">
                  {slide.eyebrow.toUpperCase()}
                </AppText>
                <AppHeading level={1}>{slide.title}</AppHeading>
                <AppText variant="bodyLg" color="mutedForeground">
                  {slide.description}
                </AppText>
              </View>
              <AppText variant="caption" color="mutedForeground">
                {idx + 1} / {SLIDES.length} · {slide.note}
              </AppText>
            </AppCard>
          </View>
        ))}
      </ScrollView>

      {/* Accessible page indicators */}
      <View
        accessibilityRole="tablist"
        accessibilityLabel="Onboarding progress"
        style={{
          flexDirection: "row",
          justifyContent: "center",
          gap: theme.spacing.sm,
        }}
      >
        {SLIDES.map((slide, idx) => {
          const active = idx === pageIndex;
          return (
            <View
              key={slide.key}
              accessibilityRole="tab"
              accessibilityLabel={`Slide ${idx + 1} of ${SLIDES.length}: ${slide.title}`}
              accessibilityState={{ selected: active }}
              style={{
                height: 8,
                width: active ? 24 : 8,
                borderRadius: theme.radius.pill,
                backgroundColor: active ? theme.colors.primary : theme.colors.borderStrong,
              }}
            />
          );
        })}
      </View>

      <View style={{ gap: theme.spacing.sm }}>
        {isLast ? (
          <PrimaryButton
            label="Get Started"
            fullWidth
            onPress={() => void handleGetStarted()}
          />
        ) : (
          <PrimaryButton
            label="Next"
            fullWidth
            onPress={() => goToPage(pageIndex + 1)}
          />
        )}

        {pageIndex > 0 ? (
          <OutlineButton
            label="Back"
            fullWidth
            onPress={() => goToPage(pageIndex - 1)}
          />
        ) : null}

        <TextButton
          label="Already have an account? Sign In"
          fullWidth
          onPress={() => void handleSignIn()}
        />
      </View>
    </AppScreen>
  );
}
