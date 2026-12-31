import { useMemo, useState } from "react";
import { FlatList, Pressable, View } from "react-native";
import { useTheme } from "../../theme";
import type { InteriorStyleItem } from "../../types/dashboard";
import { AppCard, AppImage, AppText, FilterChip, StatusBadge } from "../ui";

export interface InteriorStyleCarouselProps {
  readonly styles: ReadonlyArray<InteriorStyleItem>;
  readonly onSelectStyle: (style: InteriorStyleItem) => void;
}

/**
 * Horizontal interior style browser powered strictly by active backend records
 * from `GET /api/v1/catalogue/styles`. Never creates a competing mobile-only catalog.
 */
export function InteriorStyleCarousel({
  styles,
  onSelectStyle,
}: InteriorStyleCarouselProps) {
  const { theme } = useTheme();
  const [selectedCategory, setSelectedCategory] = useState<string>("all");

  const categories = useMemo(() => {
    const seen = new Set<string>();
    for (const entry of styles) {
      if (entry.categoryLabel) {
        seen.add(entry.categoryLabel);
      }
    }
    return ["all", ...Array.from(seen)];
  }, [styles]);

  const filtered = useMemo(() => {
    if (selectedCategory === "all") return styles;
    return styles.filter((s) => s.categoryLabel === selectedCategory);
  }, [styles, selectedCategory]);

  return (
    <View style={{ gap: theme.spacing.sm }}>
      {categories.length > 2 ? (
        <FlatList
          horizontal
          data={categories}
          keyExtractor={(item) => item}
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={{ gap: theme.spacing.xs }}
          renderItem={({ item }) => (
            <FilterChip
              label={item === "all" ? "All styles" : item}
              selected={selectedCategory === item}
              onPress={() => setSelectedCategory(item)}
            />
          )}
        />
      ) : null}

      <FlatList
        horizontal
        data={filtered}
        keyExtractor={(item) => item.id}
        showsHorizontalScrollIndicator={false}
        contentContainerStyle={{ gap: theme.spacing.sm }}
        initialNumToRender={4}
        maxToRenderPerBatch={4}
        windowSize={3}
        renderItem={({ item }) => (
          <Pressable
            accessibilityRole="button"
            accessibilityLabel={`${item.name}, ${item.categoryLabel}`}
            accessibilityHint="Opens Design Studio with this interior style selected"
            onPress={() => onSelectStyle(item)}
            style={({ pressed }) => ({
              width: 224,
              opacity: pressed ? 0.9 : 1,
            })}
          >
            <AppCard padded={false} style={{ overflow: "hidden" }}>
              <AppImage
                uri={item.imageUrl}
                alt={`${item.name} interior style`}
                aspectRatio={4 / 3}
                placeholderLabel={item.categoryLabel}
              />
              <View style={{ padding: theme.spacing.md, gap: theme.spacing.xs }}>
                <StatusBadge label={item.categoryLabel} tone="neutral" />
                <AppText variant="h3" numberOfLines={1}>
                  {item.name}
                </AppText>
                <AppText variant="bodySm" color="mutedForeground" numberOfLines={2}>
                  {item.description}
                </AppText>
              </View>
            </AppCard>
          </Pressable>
        )}
      />
    </View>
  );
}
