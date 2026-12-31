import { Redirect, router } from "expo-router";
import { useState } from "react";
import { View } from "react-native";
import {
  AppBottomSheet,
  AppCard,
  AppDivider,
  AppHeader,
  AppScreen,
  AppSurface,
  AppText,
  Checkbox,
  ConfirmationDialog,
  DesignCard,
  EmptyState,
  ErrorState,
  FilterChip,
  FloatingActionButton,
  IconButton,
  InlineAlert,
  InteriorStyleCard,
  LoadingSpinner,
  OfflineState,
  OutlineButton,
  PasswordInputField,
  PrimaryButton,
  ProductCard,
  ProgressBar,
  RadioGroup,
  RoomCard,
  SearchInput,
  SecondaryButton,
  SectionHeader,
  SelectField,
  SkeletonLoader,
  StatusBadge,
  SwitchField,
  TabBarItem,
  TextAreaField,
  TextButton,
  TextInputField,
  ToastNotification,
} from "../../src/components/ui";
import { useTheme } from "../../src/theme";

/**
 * Development-only component library showcase (`/dev/components`).
 * Strictly blocked in production builds and never linked inside production tabs.
 * Uses clearly labeled synthetic fixtures and makes ZERO backend or AI requests.
 */
export default function DevComponentsShowcase() {
  const { theme, setPreviewMode } = useTheme();
  const [textVal, setTextVal] = useState("");
  const [searchVal, setSearchVal] = useState("");
  const [checked, setChecked] = useState(true);
  const [radio, setRadio] = useState<"light" | "balanced">("balanced");
  const [toggle, setToggle] = useState(false);
  const [selectVal, setSelectVal] = useState<"living" | "bedroom" | null>(null);
  const [chipActive, setChipActive] = useState(true);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [toastOpen, setToastOpen] = useState(false);

  if (!__DEV__) {
    return <Redirect href="/(tabs)" />;
  }

  return (
    <AppScreen keyboardAware>
      <AppHeader
        title="Component Showcase"
        subtitle="DEV ONLY — Synthetic fixtures, zero backend/AI requests"
        onBack={() => router.back()}
      />

      {/* Light / Dark Theme Preview */}
      <AppCard>
        <View style={{ gap: theme.spacing.sm }}>
          <SectionHeader eyebrow="Theme Preview" title={`Mode: ${theme.mode}`} />
          <View style={{ flexDirection: "row", gap: theme.spacing.sm }}>
            <OutlineButton
              label="Light Preview"
              size="sm"
              onPress={() => setPreviewMode?.("light")}
            />
            <OutlineButton
              label="Dark Preview"
              size="sm"
              onPress={() => setPreviewMode?.("dark")}
            />
          </View>
          <AppText variant="caption" color="mutedForeground">
            Dark mode remains hidden in production until all real screens are verified.
          </AppText>
        </View>
      </AppCard>

      {/* Colors & Typography */}
      <SectionHeader eyebrow="Tokens" title="Colors & Typography" />
      <AppSurface>
        <View style={{ gap: theme.spacing.sm }}>
          <AppText variant="display">Display Sample</AppText>
          <AppText variant="h1">Heading 1</AppText>
          <AppText variant="h2">Heading 2</AppText>
          <AppText variant="h3">Heading 3</AppText>
          <AppText variant="body">Body copy with accessible text scaling.</AppText>
          <AppText variant="caption" color="mutedForeground">
            Caption · Warm Ivory / Deep Olive / Muted Terracotta
          </AppText>
        </View>
      </AppSurface>

      {/* Buttons */}
      <SectionHeader eyebrow="Actions" title="Buttons" />
      <View style={{ gap: theme.spacing.sm }}>
        <PrimaryButton label="Primary Action" onPress={() => setToastOpen(true)} />
        <SecondaryButton label="Secondary Action" onPress={() => undefined} />
        <OutlineButton label="Outline Action" onPress={() => setDialogOpen(true)} />
        <TextButton label="Text Action" onPress={() => setSheetOpen(true)} />
        <PrimaryButton label="Loading State" loading />
        <PrimaryButton label="Disabled State" disabled />
        <View style={{ flexDirection: "row", alignItems: "center", gap: theme.spacing.md }}>
          <IconButton icon="search" accessibilityLabel="Search icon demo" />
          <FloatingActionButton
            icon="plus"
            label="Demo"
            accessibilityLabel="Floating action demo"
            onPress={() => setSheetOpen(true)}
          />
        </View>
      </View>

      <AppDivider />

      {/* Form Controls */}
      <SectionHeader eyebrow="Inputs" title="Form Controls" />
      <View style={{ gap: theme.spacing.md }}>
        <TextInputField
          label="Synthetic Room Name"
          value={textVal}
          onChangeText={setTextVal}
          placeholder="e.g., Living Room"
          helperText="Validation example only"
        />
        <PasswordInputField label="Synthetic Password" value="" onChangeText={() => undefined} />
        <SearchInput value={searchVal} onChangeText={setSearchVal} />
        <TextAreaField label="Synthetic Notes" value="" onChangeText={() => undefined} />
        <Checkbox label="Synthetic checkbox option" checked={checked} onChange={setChecked} />
        <RadioGroup
          label="Synthetic Mode"
          value={radio}
          onChange={setRadio}
          options={[
            { value: "light", label: "Light Refresh" },
            { value: "balanced", label: "Balanced Update" },
          ]}
        />
        <SwitchField label="Synthetic Toggle" value={toggle} onValueChange={setToggle} />
        <SelectField
          label="Synthetic Room Type"
          value={selectVal}
          onSelect={setSelectVal}
          options={[
            { value: "living", label: "Living Room" },
            { value: "bedroom", label: "Bedroom" },
          ]}
        />
      </View>

      <AppDivider />

      {/* Cards & Badges */}
      <SectionHeader eyebrow="Presentation" title="Cards & Status" />
      <View style={{ flexDirection: "row", flexWrap: "wrap", gap: theme.spacing.xs }}>
        <StatusBadge label="Neutral" tone="neutral" />
        <StatusBadge label="Success" tone="success" />
        <StatusBadge label="Warning" tone="warning" />
        <StatusBadge label="Error" tone="error" />
        <StatusBadge label="Info" tone="info" />
      </View>
      <FilterChip
        label={chipActive ? "Filter Active" : "Filter Inactive"}
        selected={chipActive}
        onPress={() => setChipActive((prev) => !prev)}
      />
      <ProductCard
        name="Synthetic Sample Chair"
        brand="DEV FIXTURE — NOT REAL CATALOGUE"
        priceAmount={null}
        availabilityLabel="Sample"
      />
      <InteriorStyleCard name="Sample Japandi" category="DEV FIXTURE" />
      <RoomCard name="Sample Room" roomType="Living Room" statusLabel="DEV FIXTURE" />
      <DesignCard title="Sample Design" styleLabel="DEV FIXTURE" statusLabel="Placeholder" />

      <AppDivider />

      {/* Feedback & States */}
      <SectionHeader eyebrow="Feedback" title="Loading & Error States" />
      <LoadingSpinner label="Synthetic loading state" />
      <SkeletonLoader height={20} />
      <ProgressBar label="Sample progress" value={35} max={100} />
      <EmptyState title="Empty Example" message="No items in this synthetic list." />
      <ErrorState title="Error Example" message="Sample error state preview." />
      <OfflineState />
      <InlineAlert tone="info" title="Info Example" message="Sample inline notice." />
      <ToastNotification
        visible={toastOpen}
        message="Synthetic toast displayed."
        tone="success"
        onDismiss={() => setToastOpen(false)}
      />

      <View style={{ flexDirection: "row", justifyContent: "space-around" }}>
        <TabBarItem icon="home" label="Home" active />
        <TabBarItem icon="projects" label="Projects" active={false} />
        <TabBarItem icon="profile" label="Profile" active={false} />
      </View>

      <ConfirmationDialog
        visible={dialogOpen}
        title="Sample Confirmation"
        message="Synthetic dialog preview. No data changes."
        onCancel={() => setDialogOpen(false)}
        onConfirm={() => setDialogOpen(false)}
      />
      <AppBottomSheet
        visible={sheetOpen}
        title="Sample Bottom Sheet"
        onClose={() => setSheetOpen(false)}
      >
        <AppText variant="bodySm" color="mutedForeground">
          Pure React Native Modal sheet (hardware back supported on Android).
        </AppText>
      </AppBottomSheet>
    </AppScreen>
  );
}
