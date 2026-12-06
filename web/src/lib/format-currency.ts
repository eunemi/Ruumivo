/**
 * Formats a numeric price in Indian Rupees using the en-IN locale.
 */
export function formatINR(amount: number): string {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount);
}

/**
 * Calculates the combined illustrative price across a collection of priced items.
 */
export function calculateFurnitureEstimate(
  items: ReadonlyArray<{ readonly price: number }>,
): number {
  return items.reduce((sum, item) => sum + item.price, 0);
}
