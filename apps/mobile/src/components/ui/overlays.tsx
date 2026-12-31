import type { ReactNode } from "react";
import { Modal, Pressable, ScrollView, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useTheme } from "../../theme/useTheme";
import { OutlineButton, PrimaryButton } from "./buttons";
import { AppHeading, AppIcon, AppText, type AppIconName } from "./foundation";

export interface AppModalProps {
  readonly visible: boolean;
  readonly title: string;
  readonly onClose: () => void;
  readonly children: ReactNode;
}

export function AppModal({ visible, title, onClose, children }: AppModalProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <Modal
      transparent
      visible={visible}
      animationType="fade"
      onRequestClose={onClose}
    >
      <View
        style={{
          flex: 1,
          backgroundColor: theme.colors.overlay,
          justifyContent: "center",
          padding: theme.spacing.xl,
        }}
      >
        <View
          accessibilityViewIsModal
          style={{
            backgroundColor: theme.colors.surfaceElevated,
            borderRadius: theme.radius.lg,
            borderWidth: theme.layout.borderWidth,
            borderColor: theme.colors.border,
            padding: theme.spacing.lg,
            gap: theme.spacing.md,
            maxHeight: "85%",
            ...theme.shadows.elevated,
          }}
        >
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "space-between",
              gap: theme.spacing.sm,
            }}
          >
            <AppHeading level={3} style={{ flex: 1 }}>
              {title}
            </AppHeading>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Close dialog"
              onPress={onClose}
              style={{
                minWidth: minTouchTarget,
                minHeight: minTouchTarget,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <AppIcon name="close" size="md" color="foreground" />
            </Pressable>
          </View>
          <ScrollView>{children}</ScrollView>
        </View>
      </View>
    </Modal>
  );
}

export interface ConfirmationDialogProps {
  readonly visible: boolean;
  readonly title: string;
  readonly message: string;
  readonly confirmLabel?: string;
  readonly cancelLabel?: string;
  readonly onConfirm: () => void;
  readonly onCancel: () => void;
}

export function ConfirmationDialog({
  visible,
  title,
  message,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  onConfirm,
  onCancel,
}: ConfirmationDialogProps) {
  const { theme } = useTheme();
  return (
    <AppModal visible={visible} title={title} onClose={onCancel}>
      <View style={{ gap: theme.spacing.lg }}>
        <AppText variant="body" color="mutedForeground">
          {message}
        </AppText>
        <View
          style={{
            flexDirection: "row",
            justifyContent: "flex-end",
            flexWrap: "wrap",
            gap: theme.spacing.sm,
          }}
        >
          <OutlineButton label={cancelLabel} onPress={onCancel} size="sm" />
          <PrimaryButton label={confirmLabel} onPress={onConfirm} size="sm" />
        </View>
      </View>
    </AppModal>
  );
}

export interface AppBottomSheetProps {
  readonly visible: boolean;
  readonly title: string;
  readonly onClose: () => void;
  readonly children: ReactNode;
}

/**
 * Pure React Native Modal bottom sheet (zero unapproved bottom-sheet library).
 * Supports Android hardware back dismissal (`onRequestClose`) and backdrop press.
 */
export function AppBottomSheet({
  visible,
  title,
  onClose,
  children,
}: AppBottomSheetProps) {
  const { theme, reduceMotion, minTouchTarget } = useTheme();
  return (
    <Modal
      transparent
      visible={visible}
      animationType={reduceMotion ? "none" : "slide"}
      onRequestClose={onClose}
    >
      <View style={{ flex: 1, justifyContent: "flex-end" }}>
        <Pressable
          accessibilityLabel="Close sheet"
          onPress={onClose}
          style={{
            flex: 1,
            backgroundColor: theme.colors.overlay,
          }}
        />
        <SafeAreaView
          edges={["bottom"]}
          style={{
            backgroundColor: theme.colors.surfaceElevated,
            borderTopLeftRadius: theme.radius.xl,
            borderTopRightRadius: theme.radius.xl,
            borderWidth: theme.layout.borderWidth,
            borderColor: theme.colors.border,
            padding: theme.spacing.lg,
            gap: theme.spacing.md,
          }}
        >
          <View
            style={{
              width: 40,
              height: 4,
              borderRadius: theme.radius.pill,
              backgroundColor: theme.colors.borderStrong,
              alignSelf: "center",
            }}
          />
          <View
            style={{
              flexDirection: "row",
              alignItems: "center",
              justifyContent: "space-between",
            }}
          >
            <AppHeading level={3}>{title}</AppHeading>
            <Pressable
              accessibilityRole="button"
              accessibilityLabel="Close bottom sheet"
              onPress={onClose}
              style={{
                minWidth: minTouchTarget,
                minHeight: minTouchTarget,
                alignItems: "center",
                justifyContent: "center",
              }}
            >
              <AppIcon name="close" size="md" color="foreground" />
            </Pressable>
          </View>
          {children}
        </SafeAreaView>
      </View>
    </Modal>
  );
}

export interface BackButtonProps {
  readonly onPress: () => void;
  readonly accessibilityLabel?: string;
}

export function BackButton({
  onPress,
  accessibilityLabel = "Go back",
}: BackButtonProps) {
  const { minTouchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={accessibilityLabel}
      onPress={onPress}
      style={{
        minWidth: minTouchTarget,
        minHeight: minTouchTarget,
        alignItems: "center",
        justifyContent: "center",
      }}
    >
      <AppIcon name="back" size="md" color="foreground" />
    </Pressable>
  );
}

export interface AppHeaderProps {
  readonly title: string;
  readonly subtitle?: string;
  readonly onBack?: () => void;
  readonly rightSlot?: ReactNode;
}

export function AppHeader({
  title,
  subtitle,
  onBack,
  rightSlot,
}: AppHeaderProps) {
  const { theme } = useTheme();
  return (
    <View
      style={{
        flexDirection: "row",
        alignItems: "center",
        gap: theme.spacing.sm,
        paddingBottom: theme.spacing.md,
        borderBottomWidth: theme.layout.borderWidth,
        borderBottomColor: theme.colors.border,
      }}
    >
      {onBack ? <BackButton onPress={onBack} /> : null}
      <View style={{ flex: 1, gap: 2 }}>
        <AppHeading level={2}>{title}</AppHeading>
        {subtitle ? (
          <AppText variant="caption" color="mutedForeground">
            {subtitle}
          </AppText>
        ) : null}
      </View>
      {rightSlot ?? null}
    </View>
  );
}

export interface SectionHeaderProps {
  readonly title: string;
  readonly eyebrow?: string;
  readonly action?: ReactNode;
}

export function SectionHeader({ title, eyebrow, action }: SectionHeaderProps) {
  const { theme } = useTheme();
  return (
    <View
      style={{
        flexDirection: "row",
        alignItems: "flex-end",
        justifyContent: "space-between",
        gap: theme.spacing.sm,
      }}
    >
      <View style={{ flex: 1, gap: theme.spacing.xs }}>
        {eyebrow ? (
          <AppText variant="label" color="primary">
            {eyebrow.toUpperCase()}
          </AppText>
        ) : null}
        <AppHeading level={2}>{title}</AppHeading>
      </View>
      {action ?? null}
    </View>
  );
}

export interface TabBarItemProps {
  readonly icon: AppIconName;
  readonly label: string;
  readonly active: boolean;
  readonly onPress?: () => void;
}

export function TabBarItem({ icon, label, active, onPress }: TabBarItemProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="tab"
      accessibilityState={{ selected: active }}
      onPress={onPress}
      style={{
        minHeight: minTouchTarget,
        minWidth: minTouchTarget,
        alignItems: "center",
        justifyContent: "center",
        gap: 2,
      }}
    >
      <AppIcon name={icon} size="md" color={active ? "primary" : "mutedForeground"} />
      <AppText
        variant="caption"
        color={active ? "primary" : "mutedForeground"}
        style={{ fontWeight: active ? "700" : "400" }}
      >
        {label}
      </AppText>
    </Pressable>
  );
}
