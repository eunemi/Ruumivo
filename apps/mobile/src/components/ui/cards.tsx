import type { ReactNode } from "react";
import { Pressable, View } from "react-native";
import { useTheme } from "../../theme/useTheme";
import { AppImage, AppSurface, AppText, type AppSurfaceProps, type TextColorKey } from "./foundation";

export interface AppCardProps extends Omit<AppSurfaceProps, "shadow"> {
  readonly children: ReactNode;
}

export function AppCard({ children, style, ...rest }: AppCardProps) {
  return (
    <AppSurface shadow="subtle" style={style} {...rest}>
      {children}
    </AppSurface>
  );
}

export interface ImageCardProps {
  readonly uri?: string | null;
  readonly alt: string;
  readonly title: string;
  readonly subtitle?: string;
  readonly aspectRatio?: number;
  readonly badge?: ReactNode;
  readonly footer?: ReactNode;
  readonly onPress?: () => void;
}

export function ImageCard({
  uri,
  alt,
  title,
  subtitle,
  aspectRatio = 4 / 3,
  badge,
  footer,
  onPress,
}: ImageCardProps) {
  const { theme } = useTheme();
  const content = (
    <AppCard padded={false} style={{ overflow: "hidden" }}>
      <View style={{ position: "relative" }}>
        <AppImage uri={uri} alt={alt} aspectRatio={aspectRatio} />
        {badge ? (
          <View
            style={{
              position: "absolute",
              top: theme.spacing.sm,
              left: theme.spacing.sm,
            }}
          >
            {badge}
          </View>
        ) : null}
      </View>
      <View style={{ padding: theme.spacing.md, gap: theme.spacing.xs }}>
        <AppText variant="h3">{title}</AppText>
        {subtitle ? (
          <AppText variant="bodySm" color="mutedForeground">
            {subtitle}
          </AppText>
        ) : null}
        {footer ? <View style={{ marginTop: theme.spacing.xs }}>{footer}</View> : null}
      </View>
    </AppCard>
  );

  if (!onPress) return content;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={title} onPress={onPress}>
      {content}
    </Pressable>
  );
}

export type BadgeTone = "neutral" | "success" | "warning" | "error" | "info";

export interface StatusBadgeProps {
  readonly tone?: BadgeTone;
  readonly label: string;
}

export function StatusBadge({ tone = "neutral", label }: StatusBadgeProps) {
  const { theme } = useTheme();
  const map: Record<BadgeTone, { readonly bg: string; readonly border: string; readonly fg: TextColorKey }> = {
    neutral: { bg: theme.colors.backgroundSecondary, border: theme.colors.border, fg: "foreground" },
    success: { bg: theme.colors.successSurface, border: theme.colors.successBorder, fg: "success" },
    warning: { bg: theme.colors.warningSurface, border: theme.colors.warningBorder, fg: "warning" },
    error: { bg: theme.colors.errorSurface, border: theme.colors.errorBorder, fg: "error" },
    info: { bg: theme.colors.infoSurface, border: theme.colors.infoBorder, fg: "info" },
  };
  const palette = map[tone];
  return (
    <View
      style={{
        alignSelf: "flex-start",
        borderRadius: theme.radius.pill,
        borderWidth: theme.layout.borderWidth,
        borderColor: palette.border,
        backgroundColor: palette.bg,
        paddingHorizontal: theme.spacing.sm,
        paddingVertical: theme.spacing.xs,
      }}
    >
      <AppText variant="caption" color={palette.fg} style={{ fontWeight: "700" }}>
        {label}
      </AppText>
    </View>
  );
}

export interface PriceDisplayProps {
  readonly amount: string | null | undefined;
  readonly currency?: string;
  readonly freshnessLabel?: string;
}

/**
 * Formats recorded pricing without ever substituting unknown/missing prices with zero.
 */
export function PriceDisplay({
  amount,
  currency = "INR",
  freshnessLabel,
}: PriceDisplayProps) {
  const { theme } = useTheme();
  if (amount === null || amount === undefined || amount.trim() === "") {
    return (
      <AppText variant="bodySm" color="mutedForeground">
        Price unavailable
      </AppText>
    );
  }
  return (
    <View style={{ gap: 2 }}>
      <AppText variant="price" numeric>
        {currency} {amount}
      </AppText>
      {freshnessLabel ? (
        <AppText
          variant="caption"
          color="mutedForeground"
          style={{ marginTop: theme.spacing.none }}
        >
          {freshnessLabel}
        </AppText>
      ) : null}
    </View>
  );
}

export interface ProductCardProps {
  readonly name: string;
  readonly brand?: string;
  readonly imageUri?: string | null;
  readonly priceAmount?: string | null;
  readonly currency?: string;
  readonly availabilityLabel?: string;
  readonly onPress?: () => void;
}

export function ProductCard({
  name,
  brand,
  imageUri,
  priceAmount,
  currency,
  availabilityLabel,
  onPress,
}: ProductCardProps) {
  return (
    <ImageCard
      uri={imageUri}
      alt={name}
      aspectRatio={1}
      title={name}
      subtitle={brand}
      badge={availabilityLabel ? <StatusBadge label={availabilityLabel} tone="info" /> : undefined}
      footer={<PriceDisplay amount={priceAmount} currency={currency} />}
      onPress={onPress}
    />
  );
}

export interface InteriorStyleCardProps {
  readonly name: string;
  readonly category: string;
  readonly imageUri?: string | null;
  readonly onPress?: () => void;
}

export function InteriorStyleCard({
  name,
  category,
  imageUri,
  onPress,
}: InteriorStyleCardProps) {
  return (
    <ImageCard
      uri={imageUri}
      alt={`${name} interior style`}
      aspectRatio={4 / 3}
      title={name}
      subtitle={category}
      onPress={onPress}
    />
  );
}

export interface RoomCardProps {
  readonly name: string;
  readonly roomType: string;
  readonly statusLabel: string;
  readonly imageUri?: string | null;
  readonly onPress?: () => void;
}

export function RoomCard({
  name,
  roomType,
  statusLabel,
  imageUri,
  onPress,
}: RoomCardProps) {
  return (
    <ImageCard
      uri={imageUri}
      alt={`${name} room`}
      title={name}
      subtitle={roomType}
      badge={<StatusBadge label={statusLabel} tone="neutral" />}
      onPress={onPress}
    />
  );
}

export interface DesignCardProps {
  readonly title: string;
  readonly styleLabel: string;
  readonly statusLabel: string;
  readonly imageUri?: string | null;
  readonly onPress?: () => void;
}

export function DesignCard({
  title,
  styleLabel,
  statusLabel,
  imageUri,
  onPress,
}: DesignCardProps) {
  return (
    <ImageCard
      uri={imageUri}
      alt={title}
      title={title}
      subtitle={styleLabel}
      badge={<StatusBadge label={statusLabel} tone="success" />}
      onPress={onPress}
    />
  );
}

export interface FilterChipProps {
  readonly label: string;
  readonly selected: boolean;
  readonly onPress: () => void;
}

export function FilterChip({ label, selected, onPress }: FilterChipProps) {
  const { theme, minTouchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected }}
      onPress={onPress}
      style={{
        minHeight: minTouchTarget,
        paddingHorizontal: theme.spacing.lg,
        borderRadius: theme.radius.pill,
        borderWidth: theme.layout.borderWidth,
        borderColor: selected ? theme.colors.primary : theme.colors.borderStrong,
        backgroundColor: selected ? theme.colors.primary : theme.colors.surface,
        justifyContent: "center",
        alignItems: "center",
      }}
    >
      <AppText
        variant="bodySm"
        color={selected ? "primaryForeground" : "foreground"}
        style={{ fontWeight: selected ? "600" : "400" }}
      >
        {label}
      </AppText>
    </Pressable>
  );
}
