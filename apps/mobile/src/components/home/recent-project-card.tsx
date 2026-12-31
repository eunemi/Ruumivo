import { Pressable, View } from "react-native";
import { useTheme } from "../../theme";
import type { RecentProjectItem } from "../../types/dashboard";
import { formatShortDate } from "../../utils/greeting";
import { AppCard, AppImage, AppText, StatusBadge } from "../ui";

export interface RecentProjectCardProps {
  readonly project: RecentProjectItem;
  readonly width?: number;
  readonly onPress: (project: RecentProjectItem) => void;
}

function statusTone(status: RecentProjectItem["status"]): "neutral" | "success" | "warning" {
  if (status === "active") return "success";
  if (status === "archived") return "warning";
  return "neutral";
}

function statusLabel(status: RecentProjectItem["status"]): string {
  if (status === "active") return "Active";
  if (status === "archived") return "Archived";
  return "Draft";
}

/**
 * Horizontal project summary card showing server-authoritative metadata only.
 * Displays `Room count unavailable` when room counts were not fetched rather than fabricating 0.
 */
export function RecentProjectCard({
  project,
  width = 236,
  onPress,
}: RecentProjectCardProps) {
  const { theme } = useTheme();
  const roomCountLabel =
    project.roomCount === null
      ? "Room count unavailable"
      : project.roomCount === 1
        ? "1 room"
        : `${project.roomCount} rooms`;

  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${project.title}, ${statusLabel(project.status)}, ${roomCountLabel}`}
      accessibilityHint="Opens the Projects tab"
      onPress={() => onPress(project)}
      style={({ pressed }) => ({
        width,
        opacity: pressed ? 0.9 : 1,
      })}
    >
      <AppCard padded={false} style={{ overflow: "hidden" }}>
        <View style={{ position: "relative" }}>
          <AppImage
            uri={project.thumbnailUrl}
            alt={`${project.title} preview`}
            aspectRatio={16 / 10}
            placeholderLabel="No room photo"
          />
          <View
            style={{
              position: "absolute",
              top: theme.spacing.sm,
              left: theme.spacing.sm,
            }}
          >
            <StatusBadge
              label={statusLabel(project.status)}
              tone={statusTone(project.status)}
            />
          </View>
        </View>

        <View style={{ padding: theme.spacing.md, gap: theme.spacing.xs }}>
          <AppText variant="h3" numberOfLines={1}>
            {project.title}
          </AppText>
          <AppText variant="bodySm" color="mutedForeground" numberOfLines={1}>
            {roomCountLabel}
          </AppText>
          <AppText variant="caption" color="mutedForeground" numberOfLines={1}>
            Updated {formatShortDate(project.updatedAt)}
          </AppText>
        </View>
      </AppCard>
    </Pressable>
  );
}
