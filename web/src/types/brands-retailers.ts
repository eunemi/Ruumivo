export type BrandVerificationStatus = "unverified" | "verified" | "disputed";
export type RetailerVerificationStatus = "unverified" | "pending_review" | "verified" | "rejected";
export type DomainVerificationStatus = "pending_review" | "verified" | "rejected" | "revoked";

export interface BrandItem {
  readonly id: string;
  readonly name: string;
  readonly slug: string;
  readonly description: string | null;
  readonly logo_path: string | null;
  readonly logo_url: string | null;
  readonly website_url: string | null;
  readonly country_code: string | null;
  readonly verification_status: BrandVerificationStatus;
  readonly source_reference: string | null;
  readonly is_active: boolean;
  readonly product_count: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface BrandListResponse {
  readonly items: ReadonlyArray<BrandItem>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}

export interface RetailerDomainItem {
  readonly id: string;
  readonly retailer_id: string;
  readonly hostname: string;
  readonly allow_subdomains: boolean;
  readonly verification_status: DomainVerificationStatus;
  readonly verification_reference: string | null;
  readonly verified_at: string | null;
  readonly is_active: boolean;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RetailerItem {
  readonly id: string;
  readonly name: string;
  readonly slug: string;
  readonly description: string | null;
  readonly logo_path: string | null;
  readonly logo_url: string | null;
  readonly website_url: string | null;
  readonly country_code: string | null;
  readonly verification_status: RetailerVerificationStatus;
  readonly source_reference: string | null;
  readonly is_active: boolean;
  readonly approved_domain_count: number;
  readonly offer_count: number;
  readonly eligible_offer_count: number;
  readonly created_at: string;
  readonly updated_at: string;
}

export interface RetailerListResponse {
  readonly items: ReadonlyArray<RetailerItem>;
  readonly total: number;
  readonly page: number;
  readonly limit: number;
  readonly total_pages: number;
}
