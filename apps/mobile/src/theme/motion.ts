/**
 * Animation duration tokens respecting OS reduced-motion preferences.
 */

export const MOTION_DURATION = {
  instant: 0,
  fast: 120,
  normal: 200,
  slow: 320,
} as const;

export function resolveMotionDuration(
  durationMs: number,
  reduceMotionEnabled: boolean,
): number {
  return reduceMotionEnabled ? MOTION_DURATION.instant : durationMs;
}
