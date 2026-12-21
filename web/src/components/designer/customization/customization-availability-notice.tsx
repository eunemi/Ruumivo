"use client";

import { FormStatus } from "@/components/auth/form-status";

export interface CustomizationAvailabilityNoticeProps {
  readonly backendUnavailableMessage?: string | null;
}

/**
 * Transparent foundation notice explaining that AI image-editing operations
 * remain disabled pending approved providers, mask verification, and live DB wiring.
 */
export function CustomizationAvailabilityNotice({
  backendUnavailableMessage,
}: CustomizationAvailabilityNoticeProps) {
  return (
    <FormStatus
      tone="warning"
      title={
        backendUnavailableMessage
          ? "Customization sessions unavailable"
          : "Room editing operations disabled"
      }
      message={
        backendUnavailableMessage ??
        "This workspace establishes the customization session and immutable design revision foundation only. Live furniture replacement, addition, removal, and material/color/finish edits remain disabled until approved image-editing providers and spending controls are verified."
      }
    />
  );
}
