import { useEffect, useState } from "react";
import { View } from "react-native";
import { useTheme } from "../../theme";
import type { ContinueDesigningItem } from "../../types/dashboard";
import { formatShortDate } from "../../utils/greeting";
import { AppCard, AppImage, AppText, OutlineButton, StatusBadge } from "../ui";

export interface ContinueDesigningCardProps {
  readonly item: ContinueDesigningItem;
  readonly onContinue: (item: ContinueDesigningItem) => void;
  readonly onRefreshThumbnail?: (item: ContinueDesigningItem) => Promise<string | null>;
}

/**
 * Displays an actual recent room or active workflow without fabricated completion percentages.
 */
export function ContinueDesigningCard({
  item,
  onContinue,
  onRefreshThumbnail,
}: ContinueDesigningCardProps) {
  const { theme } = useTheme();
  const [resolvedUrl, setResolvedUrl] = useState<string | null>(item.thumbnailUrl);
  const [retried, setRetried] = useState(false);

  useEffect(() => {
    setResolvedUrl(item.thumbnailUrl);
    setRetried(false);
  }, [item.roomId, item.thumbnailUrl]);

  const handleImageError = () => {
    if (retried || !onRefreshThumbnail || !item.hasImage) {
      setResolvedUrl(null);
      return;
    }
    setRetried(true);
    void onRefreshThumbnail(item).then((fresh) => {
      setResolvedUrl(fresh);
    });
  };

  return (
    <AppCard padded={false} style={{ overflow: "hidden" }}>
      <View style={{ flexDirection: "row", alignItems: "stretch" }}>
        <View style={{ width: 108, padding: theme.spacing.sm }}>
          <AppImage
            uri={resolvedUrl}
            alt={`${item.roomName} in ${item.projectTitle}`}
            aspectRatio={1}
            placeholderLabel={item.hasImage ? "Preview expired" : "No photo"}
            onError={handleImageError}
          />
        </View>

        <View
          style={{
            flex: 1,
            paddingVertical: theme.spacing.md,
            paddingRight: theme.spacing.md,
            justifyContent: "space-between",
            gap: theme.spacing.xs,
          }}
        >
          <View style={{ gap: 2 }}>
            <AppText variant="h3" numberOfLines={1}>
              {item.roomName}
            </AppText>
            <AppText variant="bodySm" color="mutedForeground" numberOfLines={1}>
              {item.projectTitle} · {item.roomTypeLabel}
            </AppText>
          </View>

          <View
            style={{
              flexDirection: "row",
              flexWrap: "wrap",
              alignItems: "center",
              gap: theme.spacing.xs,
            }}
          >
            <StatusBadge
              label={item.workflowStatusLabel}
              tone={item.hasImage ? "success" : "neutral"}
            />
            <AppText variant="caption" color="mutedForeground">
              Updated {formatShortDate(item.updatedAt)}
            </AppText>
          </View>

          <View style={{ marginTop: 2 }}>
            <OutlineButton
              label="Continue"
              size="sm"
              onPress={() => onContinue(item)}
              accessibilityLabel={`Continue designing ${item.roomName}`}
            />
          </View>
        </View>
      </View>
    </AppCard>
  );
}
