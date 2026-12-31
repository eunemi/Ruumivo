import { useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import { useTheme } from "../../theme";
import type { SavedDesignItem } from "../../types/dashboard";
import { formatShortDate } from "../../utils/greeting";
import { AppCard, AppImage, AppText, StatusBadge } from "../ui";

export interface SavedDesignPreviewProps {
  readonly design: SavedDesignItem;
  readonly width?: number;
  readonly onPress?: (design: SavedDesignItem) => void;
  readonly onRefreshThumbnail?: (design: SavedDesignItem) => Promise<string | null>;
}

/**
 * Displays an actual saved generated design from existing room design APIs.
 * Refreshes short-lived private signed URLs at most once on image load failure.
 */
export function SavedDesignPreview({
  design,
  width = 220,
  onPress,
  onRefreshThumbnail,
}: SavedDesignPreviewProps) {
  const { theme } = useTheme();
  const [resolvedUrl, setResolvedUrl] = useState<string | null>(design.thumbnailUrl);
  const [retried, setRetried] = useState(false);

  useEffect(() => {
    setResolvedUrl(design.thumbnailUrl);
    setRetried(false);
  }, [design.designId, design.thumbnailUrl]);

  const handleImageError = () => {
    if (retried || !onRefreshThumbnail) {
      setResolvedUrl(null);
      return;
    }
    setRetried(true);
    void onRefreshThumbnail(design).then((fresh) => setResolvedUrl(fresh));
  };

  const card = (
    <AppCard padded={false} style={{ overflow: "hidden" }}>
      <AppImage
        uri={resolvedUrl}
        alt={`${design.interiorStyle ?? "Saved"} design for ${design.roomName}`}
        aspectRatio={4 / 3}
        placeholderLabel="Private preview unavailable"
        onError={handleImageError}
      />
      <View style={{ padding: theme.spacing.md, gap: theme.spacing.xs }}>
        <StatusBadge
          label={design.interiorStyle ?? "Custom style"}
          tone="success"
        />
        <AppText variant="h3" numberOfLines={1}>
          {design.roomName}
        </AppText>
        <AppText variant="bodySm" color="mutedForeground" numberOfLines={1}>
          {design.projectTitle}
        </AppText>
        <AppText variant="caption" color="mutedForeground">
          Saved {formatShortDate(design.createdAt)}
        </AppText>
      </View>
    </AppCard>
  );

  if (!onPress) {
    return <View style={{ width }}>{card}</View>;
  }

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`Saved design for ${design.roomName}`}
      onPress={() => onPress(design)}
      style={({ pressed }) => ({ width, opacity: pressed ? 0.9 : 1 })}
    >
      {card}
    </Pressable>
  );
}
