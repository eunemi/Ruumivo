import { FlatList, Pressable, View } from "react-native";
import { useTheme } from "../../theme";
import type { FurnitureDiscoveryItem } from "../../types/dashboard";
import {
  formatAvailabilityLabel,
  formatFreshnessLabel,
} from "../../utils/greeting";
import { AppCard, AppImage, AppText, PriceDisplay, StatusBadge } from "../ui";

export interface FurnitureDiscoveryCarouselProps {
  readonly products: ReadonlyArray<FurnitureDiscoveryItem>;
  readonly onSelectProduct: (product: FurnitureDiscoveryItem) => void;
}

/**
 * Bounded horizontal discovery carousel displaying exclusively eligible published
 * catalogue products, observed pricing, and price freshness indicators.
 * Omits wishlist mutations until mobile wishlist workflows are implemented.
 */
export function FurnitureDiscoveryCarousel({
  products,
  onSelectProduct,
}: FurnitureDiscoveryCarouselProps) {
  const { theme } = useTheme();

  return (
    <FlatList
      horizontal
      data={products}
      keyExtractor={(item) => item.id}
      showsHorizontalScrollIndicator={false}
      contentContainerStyle={{ gap: theme.spacing.sm }}
      initialNumToRender={4}
      maxToRenderPerBatch={4}
      windowSize={3}
      renderItem={({ item }) => (
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={`${item.name}${item.brandName ? ` by ${item.brandName}` : ""}`}
          accessibilityHint="Opens furniture discovery tab"
          onPress={() => onSelectProduct(item)}
          style={({ pressed }) => ({
            width: 212,
            opacity: pressed ? 0.9 : 1,
          })}
        >
          <AppCard padded={false} style={{ overflow: "hidden" }}>
            <View style={{ position: "relative" }}>
              <AppImage
                uri={item.imageUrl}
                alt={item.imageAlt}
                aspectRatio={1}
                placeholderLabel="No product image"
              />
              <View
                style={{
                  position: "absolute",
                  top: theme.spacing.sm,
                  left: theme.spacing.sm,
                }}
              >
                <StatusBadge
                  label={formatAvailabilityLabel(item.availabilityStatus)}
                  tone={item.availabilityStatus === "in_stock" ? "info" : "neutral"}
                />
              </View>
            </View>

            <View style={{ padding: theme.spacing.md, gap: theme.spacing.xs }}>
              <AppText variant="h3" numberOfLines={1}>
                {item.name}
              </AppText>
              <AppText variant="bodySm" color="mutedForeground" numberOfLines={1}>
                {item.brandName ?? item.categoryName}
              </AppText>
              <PriceDisplay
                amount={item.minimumPrice}
                currency={item.currency ?? "INR"}
                freshnessLabel={formatFreshnessLabel(
                  item.priceFreshness,
                  item.lastObservedAt,
                )}
              />
            </View>
          </AppCard>
        </Pressable>
      )}
    />
  );
}
