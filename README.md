# Ruumivo

**Ruumivo** is an AI-powered interior design and furniture shopping platform. Users will be able to upload photos of their rooms, generate AI-powered redesign concepts across Indian and international interior styles, discover and customize real shoppable furniture, and manage their room budget—with mobile and AR visualization planned for future phases.

## Current Project Status
> **Engineering Foundation Phase (Phase 0):** This repository currently contains project documentation and baseline configuration only. No application code, frameworks, or runtime packages have been initialized or installed yet.

## Planned Core Capabilities (Web MVP)
- **Private Room Photo Pipeline:** Secure room photo uploads with validation, EXIF metadata stripping, private storage, and short-lived signed URLs.
- **AI Room Redesign Studio:** Room-structure-preserving redesign concepts across curated Indian and international themes with interactive before/after comparison.
- **Curated Inspiration Gallery:** Filterable room and style inspiration with save/bookmark support.
- **Real Furniture Discovery & Customization:** Catalog-matched furniture and decor items with variant selection (finish, fabric, color, size) and outbound merchant links.
- **Room Budget Tracker:** Itemized project board with live spend vs. target budget tracking and budget-friendly item swaps.

### Supported Interior Style Themes (Planned)
- **Indian Styles:** Indian Contemporary, Heritage / Chettinad Inspired, Artisanal Minimal (Jaipur / Craft-Forward), Tropical Modern (Kerala / Goan)
- **International Styles:** Japandi, Scandinavian, Mid-Century Modern, Minimalist Luxury, Industrial Loft

## Proposed Technology Stack *(Proposed Until Approved)*
- **Web Frontend (First Target):** Next.js (App Router), TypeScript (`strict: true`), Tailwind CSS, `shadcn/ui`
- **Database, Auth & Storage:** Supabase (PostgreSQL with RLS, Auth, Private Storage)
- **Backend / AI Services:** FastAPI (Python) when backend development begins
- **Future Mobile & AR:** React Native + Expo (deferred until after Web MVP)

## Development Roadmap Overview
- **Phase 0 (Current):** Engineering foundation, product spec, architecture, design system, and roadmap
- **Phases 1–6 (Web MVP):** Web scaffold & auth → Private room photo pipeline → FastAPI & AI redesign engine → Inspiration gallery & furniture discovery → Room budget boards → Hardening & launch prep
- **Future Phases:** Mobile app (React Native + Expo) and AR furniture visualization

## Repository Structure
```text
.
├── .gitignore              # Baseline environment & OS file ignores
├── AGENTS.md               # Engineering standards, security rules, and AI-agent workflow
├── README.md               # Project overview and navigation
└── docs/
    ├── PRODUCT_SPEC.md     # Product vision, user journey, theme system, and MVP scope
    ├── ARCHITECTURE.md     # Proposed architecture, AI pipeline, privacy, and open decisions
    ├── ROADMAP.md          # Sequential phases, dependencies, and testing checkpoints
    └── DESIGN_SYSTEM.md    # Visual identity, palette, typography, and WCAG 2.1 AA rules
```

## Documentation
- [AGENTS.md](./AGENTS.md) — Engineering standards, security rules, and AI-agent workflow
- [docs/PRODUCT_SPEC.md](./docs/PRODUCT_SPEC.md) — Product vision, user journey, Indian & international theme system, and MVP scope
- [docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md) — Proposed architecture, AI pipeline, storage/privacy, background jobs, and open decisions
- [docs/ROADMAP.md](./docs/ROADMAP.md) — Sequential phases, dependencies, MVP priorities, and testing checkpoints
- [docs/DESIGN_SYSTEM.md](./docs/DESIGN_SYSTEM.md) — Visual identity, color palette, typography, components, and accessibility rules

## Setup Instructions
Setup instructions are not included yet because no application code or runtime environment has been initialized in this repository. Setup steps will be added once Phase 1 scaffolding is approved and completed.
