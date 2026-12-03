/**
 * Joins conditional class names without external dependencies.
 */
export function cn(
  ...inputs: ReadonlyArray<string | false | null | undefined>
): string {
  return inputs.filter(Boolean).join(" ");
}
