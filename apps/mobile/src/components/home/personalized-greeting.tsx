import { useMemo } from "react";
import { formatPersonalizedGreeting } from "../../utils/greeting";
import { AppHeading } from "../ui";

export interface PersonalizedGreetingProps {
  readonly fullName?: string | null;
  readonly referenceDate?: Date;
}

/**
 * Renders a time-appropriate greeting using the device's local clock
 * and actual authenticated user's first name (never hardcoded, zero location permissions).
 */
export function PersonalizedGreeting({
  fullName,
  referenceDate,
}: PersonalizedGreetingProps) {
  const greeting = useMemo(
    () => formatPersonalizedGreeting(fullName, referenceDate ?? new Date()),
    [fullName, referenceDate],
  );

  return (
    <AppHeading level={1} accessibilityRole="header">
      {greeting}
    </AppHeading>
  );
}
