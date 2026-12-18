/**
 * Strict TypeScript contracts mirroring Ruumivo PART 12.13 cost-control schemas.
 * Note: monetary totals and vendor tariffs are never exposed to ordinary end users.
 */

export interface UserQuotaSummaryResponse {
  readonly policy_key: string;
  readonly policy_version: string;
  readonly daily_requests_used: number;
  readonly daily_requests_limit: number;
  readonly daily_designs_used: number;
  readonly daily_designs_limit: number;
  readonly daily_designs_remaining: number;
  readonly monthly_designs_used: number;
  readonly monthly_designs_limit: number;
  readonly monthly_designs_remaining: number;
  readonly pending_groups: number;
  readonly max_pending_groups: number;
  readonly concurrent_groups: number;
  readonly max_concurrent_groups: number;
  readonly max_variations_per_request: number;
  readonly credits_enabled: boolean;
  readonly available_credits: number;
  readonly reserved_credits: number;
  readonly generation_eligible: boolean;
  readonly restriction_reasons: ReadonlyArray<string>;
  readonly next_daily_reset_utc: string;
  readonly next_monthly_reset_utc: string;
}

export interface CreditAccountSummary {
  readonly credits_enabled: boolean;
  readonly available_credits: number;
  readonly reserved_credits: number;
  readonly lifetime_granted: number;
  readonly note: string;
}

export interface GenerationEstimateResponse {
  readonly eligible: boolean;
  readonly variation_mode: "single" | "same_style" | "different_styles";
  readonly requested_count: number;
  readonly reuses_compatible_analysis: boolean;
  readonly estimated_credits_required: number;
  readonly credits_enabled: boolean;
  readonly pricing_version: string | null;
  readonly estimate_currency: string;
  readonly expected_cost_estimate: string | null;
  readonly conservative_max_reservation: string | null;
  readonly estimate_disclaimer: string;
  readonly restriction_reasons: ReadonlyArray<string>;
  readonly next_daily_reset_utc: string;
  readonly next_monthly_reset_utc: string;
}
