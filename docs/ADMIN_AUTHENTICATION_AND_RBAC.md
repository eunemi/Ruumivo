# Ruumivo — Admin Authentication & Role-Based Access Control (`PART 13.2`)

> **Status:** **`CONDITIONAL PASS` — SQL Migration, FastAPI RBAC Dependencies/APIs, AI Cost-Monitoring Integration, Protected Next.js Admin Route Foundation & Offline Security Tests Complete; Live PostgreSQL/RLS/MFA Integration Verification Pending**
>
> *All runtime admin flags default to fail-closed (`ADMIN_RBAC_ENABLED=false`, `ADMIN_ROLE_MUTATIONS_ENABLED=false`, `ADMIN_REQUIRE_MFA_FOR_SENSITIVE_OPS=true`, `ADMIN_REQUIRE_VERIFIED_EMAIL=true`).*

---

## 1. Administrative Identity Architecture

- **Single Identity Provider:** Administrators authenticate through the **same Supabase Auth** identity pool (`auth.users`) as ordinary users. Zero separate password databases, custom JWT issuers, or public admin registration endpoints exist.
- **Separation of Concerns:** Authentication verifies **who** the caller is (`SupabaseJwtVerifier` in [security.py](../api/app/core/security.py)); PostgreSQL RBAC tables determine **what** the caller is currently authorized to do.
- **Never Trust Client Metadata:** Authoritative roles are never stored in or read from `profiles`, `raw_user_meta_data`, email addresses, email domains, `NEXT_PUBLIC_*` variables, or browser `localStorage`.

---

## 2. Database Schema ([20261220000100_admin_rbac_and_audit.sql](../supabase/migrations/20261220000100_admin_rbac_and_audit.sql))

| Table | Purpose & Key Guarantees |
| --- | --- |
| `public.admin_roles` | 4 seeded protected roles (`SUPER_ADMIN`, `CATALOGUE_MANAGER`, `PRODUCT_EDITOR`, `READ_ONLY_ANALYST`); trigger blocks renaming/deactivating/deleting protected roles |
| `public.admin_permissions` | 31 explicit `domain.resource.action` permission keys (zero wildcards rejected by `CHECK (permission_key !~ '\*')`) |
| `public.admin_role_permissions` | M:N mapping with `ON DELETE RESTRICT` |
| `public.admin_user_roles` | Lifecycle assignments (`assigned_by`, `assigned_at`, `revoked_at`, `revoked_by`, `expires_at`, `reason`); partial unique index blocks duplicate active assignments |
| `public.admin_audit_logs` | Append-only audit ledger (`prevent_append_only_ledger_mutation()` trigger blocks `UPDATE`/`DELETE`); rejects sensitive content via `jsonb_has_disallowed_persistence_content` |

> **Coexistence with `PART 12.13`:** Existing `public.ai_admin_audit_events` remains intact for AI spending/policy records while `public.admin_audit_logs` serves as the centralized RBAC and administrative access audit ledger.

---

## 3. Permission Registry & Default Role-Permission Matrix

**31 granular permissions** (`admin.*` × 6, `catalogue.*` × 18, `ai.*` × 7). Wildcard (`*`) and unrecognized permissions are **always denied by default**.

| Role | Default Permissions Granted | Explicitly Excluded by Default |
| --- | --- | --- |
| `SUPER_ADMIN` | `admin.{access,roles.read,roles.assign,roles.revoke,permissions.manage,audit.read}` + non-destructive `catalogue.*` (except delete/import) | `catalogue.products.delete`, `catalogue.import.execute`, **all 7 `ai.*` permissions** |
| `CATALOGUE_MANAGER` | `admin.access`, `catalogue.{read,analytics.read}`, categories, products (create/update/publish/archive), variants, media, attributes, brands, retailers, offers | All `admin.roles.*`, `admin.permissions.manage`, `admin.audit.read`, `catalogue.products.delete`, `catalogue.import.execute`, **all `ai.*`** |
| `PRODUCT_EDITOR` | `admin.access`, `catalogue.read`, `catalogue.products.{create,update_draft}`, `catalogue.{variants,media,attributes}.manage` *(draft-only enforced by `admin_can_edit_furniture_product`)* | Publish, archive, delete, offers, brands, retailers, roles, audit, **all `ai.*`**, and **indirect edits to published/archived products** |
| `READ_ONLY_ANALYST` | `admin.access`, `catalogue.read`, `catalogue.analytics.read` | All writes, role governance, audit, **all `ai.*`** |

---

## 4. Secure Initial Administrator Bootstrap & Recovery

**Never run automatically or in production without explicit project-owner approval:**
1. Create/confirm the owner's account via Supabase Auth (`email_confirmed_at IS NOT NULL`).
2. Obtain the **exact verified user UUID**.
3. From a trusted database/operator session holding `service_role` privileges, execute:
   ```sql
   SELECT public.bootstrap_initial_super_admin(
     '<VERIFIED_USER_UUID>'::uuid,
     'Owner-approved initial SUPER_ADMIN bootstrap'
   );
   ```
4. **One-Time Safety:** Acquires global `pg_advisory_xact_lock('public.admin_user_roles.governance')`, denies duplicate bootstrap if **any** active `SUPER_ADMIN` already exists, and records a sanitized `admin.bootstrap_super_admin` audit event.
5. **Emergency Recovery Procedure:** Because `revoke_admin_role_atomic()` blocks revoking the final active `SUPER_ADMIN`, exceptional recovery requires explicit project-owner sign-off, direct trusted operator SQL session (after MFA/break-glass approval), granting a replacement verified UUID, recording reason in `admin_audit_logs`, and revoking the compromised assignment afterwards.

---

## 5. Authentication Assurance & MFA Status

- **Email Verification:** `ADMIN_REQUIRE_VERIFIED_EMAIL=true` requires verified `email_verified` / `email_confirmed_at` claims from trusted Auth payloads (fails closed `403 ADMIN_EMAIL_NOT_VERIFIED` when absent or `false`).
- **MFA / Step-Up (`aal2`):** `require_recent_authentication()` requires **both** `aal == "aal2"` (when `ADMIN_REQUIRE_MFA_FOR_SENSITIVE_OPS=true`) **and** recent `auth_time`/`iat` within `ADMIN_RECENT_AUTH_MAX_AGE_SECONDS` (default `900s`).
- **Current Environment Status:** Live Supabase Auth MFA enrollment (TOTP) and JWT claim hooks for `email_verified` have **not** been configured against a live project yet; therefore `ADMIN_RBAC_ENABLED` and `ADMIN_ROLE_MUTATIONS_ENABLED` remain **`false`**.

---

## 6. FastAPI Dependencies, Endpoints & Revocation

- **Dependencies ([admin.py](../api/app/dependencies/admin.py)):** `get_current_admin`, `require_admin_access`, `require_permission(key)`, `require_all_permissions(*keys)`, `require_recent_authentication()`, and upgraded `require_ai_admin` (`require_permission("ai.usage.read")`).
- **Live Revocation:** Queries authoritative PostgreSQL RBAC tables per request (zero cross-request permission cache). Revoked or expired assignments fail on the very next API call even while previously issued JWTs remain unexpired.
- **Endpoints ([endpoints/admin.py](../api/app/api/v1/endpoints/admin.py)):**
  - `GET /api/v1/admin/me` (`admin.access`)
  - `GET /api/v1/admin/permissions/me` (`admin.access`)
  - `GET /api/v1/admin/roles` (`admin.roles.read`)
  - `GET /api/v1/admin/permissions` (`admin.roles.read`)
  - `GET /api/v1/admin/users/{user_id}/roles` (`admin.roles.read` + step-up MFA)
  - `POST /api/v1/admin/users/{user_id}/roles` (`admin.roles.assign` + step-up MFA + `ADMIN_ROLE_MUTATIONS_ENABLED=true`)
  - `DELETE /api/v1/admin/users/{user_id}/roles/{assignment_id}` (`admin.roles.revoke` + step-up MFA + `ADMIN_ROLE_MUTATIONS_ENABLED=true`)
- **HTTP Status Semantics:** `401` missing/invalid/expired JWT, `403` disabled/unverified/denied/step-up/escalation, `409` `LAST_SUPER_ADMIN_PROTECTED`, `503` authorization DB unavailable. All responses emit `Cache-Control: private, no-store`.

---

## 7. Privilege Escalation, Last Super Admin & AI Integration

- **Blocked:** Self-assignment (`p_actor_user_id = p_target_user_id`), assigning roles holding permissions the actor lacks, mutating protected core roles, forged request body fields (`extra="forbid"`), direct `anon`/`authenticated` Data API writes (`REVOKE ALL` + zero write policies), and indirect edits to published products by `PRODUCT_EDITOR` (`admin_can_edit_furniture_product`).
- **Last Super Admin Guard:** `revoke_admin_role_atomic()` serializes all revocations under `pg_advisory_xact_lock` and refuses to drop the final active non-expired `SUPER_ADMIN` (`last_super_admin_protected` → HTTP `409`).
- **Existing AI Cost Controls (`PART 12.13`):** `GET /api/v1/admin/ai-usage` now enforces `require_permission("ai.usage.read")` (`ai.*` unassigned by default). Production AI flags remain disabled.

---

## 8. Protected Frontend Admin Route Foundation (`web/`)

- `/admin/login` ([page.tsx](../web/src/app/admin/login/page.tsx)): Dedicated admin sign-in presentation reusing Supabase Auth `LoginForm` (excluded from `isProtectedRoute()` redirect loop; kept `private, no-store`).
- `/admin` ([page.tsx](../web/src/app/(protected)/admin/page.tsx)): Minimal protected landing verifying `getServerAdminAccess()` server-side against FastAPI `/api/v1/admin/me` (`cache: "no-store"`).
- `/admin/access-denied` ([page.tsx](../web/src/app/(protected)/admin/access-denied/page.tsx)): Safe 403 restriction screen.
- `/admin/ai-usage` ([page.tsx](../web/src/app/(protected)/admin/ai-usage/page.tsx)): Now independently verifies `ai.usage.read` server-side before rendering `AdminAiUsagePanel`.
- UX-only helpers: `AdminAccessProvider`, `useAdminPermissions`, `PermissionGuard`, `AdminAccessDenied`, `AdminSessionExpired`, `AdminAuthorizationUnavailable` (never security boundaries). Full admin dashboard layout belongs to `PART 13.3`.

---

## 9. Verification Summary & Known Limitations

- **Offline Backend (`api/tests/test_admin_rbac.py`):** SQL hygiene, role separation, live revocation, expiration, step-up MFA (`aal2` + `auth_time`), self-assignment/escalation denial, `extra="forbid"`, `503` fail-closed outage, AI permission separation, wildcard denial, and 2-thread concurrent last-`SUPER_ADMIN` revocation test.
- **Offline Frontend (`web/tests/admin-rbac.test.mjs`):** Route classification (`/admin/login` loop prevention), open-redirect blocking, wildcard rejection, and static zero-`localStorage`/`NEXT_PUBLIC_` secret checks.
- **Live PostgreSQL / Supabase / MFA Integration:** **NOT EXECUTED** — no running PostgreSQL server or Supabase CLI in this workspace (`/var/run/postgresql:5432 - no response`). Run [admin_rbac_verification.sql](../supabase/tests/admin_rbac_verification.sql) plus live 2-connection revocation and real TOTP `aal2` E2E tests once dev Supabase is provisioned.
- **Known Limitations:** `email_verified` claim is not always emitted by default Supabase JWKS access tokens without a custom Auth claim hook (remains fail-closed until configured); CSRF same-origin enforcement for cookie mutations remains on Next.js API Route Handlers (FastAPI uses `HTTPBearer`, zero cookie auth); `admin_audit_logs` retention archival scheduling awaits operations automation; live `PART 13.5` catalogue CRUD endpoints will call `admin_can_edit_furniture_product` and record mutation audit entries atomically.
