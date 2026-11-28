# AGENTS.md — Ruumivo Engineering & AI-Agent Instructions

This file defines persistent, project-specific engineering standards, security rules, and AI-agent workflow rules for **Ruumivo**.

## 1. Project Identity & Purpose
- **Brand:** Ruumivo
- **Product:** An AI-powered interior design and furniture shopping platform enabling AI room redesign, interior inspiration, real furniture discovery, product customization, budget management, and future AR visualization.
- **Delivery Strategy:** Website is the first development target; mobile app (React Native + Expo) and AR visualization will follow in later phases.
- **Current Repository State:** Engineering foundation phase (documentation only). No application code, frameworks, or package dependencies exist yet.

## 2. Coding Standards
- **Language & Type Safety:**
  - Frontend: TypeScript with `strict: true`. Avoid `any` and unvalidated external payloads.
  - Backend (when introduced): Python with type hints and Pydantic models for request/response validation.
- **Clarity & Modularity:** Keep components, functions, and modules small, single-purpose, and shallowly nested.
- **No Duplication:** Extract shared helpers cleanly rather than duplicating logic across components or endpoints.
- **Documentation Integrity:** Preserve existing comments and docstrings unrelated to your changes. Never invent completed functionality or claim planned features are implemented.
- **UI & Accessibility:** All web interfaces must be responsive (mobile, tablet, desktop) and meet WCAG 2.1 AA standards (semantic HTML, keyboard navigation, visible focus states, descriptive `alt` text, and compliant contrast). Follow `docs/DESIGN_SYSTEM.md`.

## 3. Architecture Rules
- **Separation of Concerns:** Keep UI presentation, domain/business logic, data-access layers, and external AI/catalog adapters cleanly separated.
- **Incremental Delivery:** Work feature by feature in small, verifiable slices. Never attempt to build the entire application in one task.
- **Proposed Stack Discipline:** Do not introduce frameworks or architectural patterns outside the approved stack in `docs/ARCHITECTURE.md` without explicit approval.
- **Docs Synchronization:** Update `docs/` whenever architectural, schema, or scope decisions change.

## 4. Security Rules
- **User Room Photos (Private User Data):**
  - Store uploaded room photos and generated renders in private storage buckets (never public-by-default).
  - Serve media via short-lived signed URLs only after verifying user/project ownership.
  - Validate MIME types, file extensions, and file sizes on upload.
  - Strip EXIF/location metadata before persistent storage or third-party AI processing.
- **Secrets & Environment Variables:**
  - Store all API keys, database URLs, and service secrets in environment variables.
  - Never commit `.env`, `.env.local`, credentials, or service role keys.
  - Never expose server-only secrets (e.g., Supabase `SERVICE_ROLE_KEY`, AI provider keys) to client bundles (`NEXT_PUBLIC_*`).
  - Maintain `.env.example` with placeholder keys whenever new environment variables are introduced.
- **Authorization:** Enforce Row Level Security (RLS) in PostgreSQL/Supabase and explicit ownership checks in backend API endpoints.

## 5. Rules Against Unnecessary Refactoring & Unapproved Dependencies
- **No Unnecessary Refactoring:** Keep changes strictly scoped to the assigned task. Do not refactor, rename, or reorganize unrelated existing code or documentation.
- **No Unapproved Dependencies:** Do not install third-party packages or libraries without explicit user approval. Prefer built-in platform APIs, standard library utilities, and existing project primitives (`shadcn/ui`, Tailwind CSS, Next.js) first, and document the rationale for any proposed dependency.

## 6. AI-Agent Workflow
1. **Inspect First:** Read relevant files and `docs/` before proposing or making changes. Preserve existing work.
2. **Flag Unresolved Decisions:** If an architectural, product, or dependency choice is unresolved, flag it clearly for user decision rather than silently deciding it.
3. **Scoped Execution:** Implement only the requested feature slice or documentation update.
4. **Stay Honest:** Report only verified file paths, symbol names, and observed command outputs. Never fabricate test results or claim unbuilt features exist.

## 7. Testing & Reporting Before Completion
- Before declaring any implementation task complete:
  - Run typechecking, linting, and relevant unit/integration tests for all modified packages after the final edit.
  - Only report checks as passing if all reported cases actually ran and passed without skipped/relaxed assertions.
  - Explicitly report which files were created or modified, what was verified, and any remaining gaps or open questions.
