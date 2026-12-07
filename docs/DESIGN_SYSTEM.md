# Ruumivo — Design System Direction

## 1. Visual Identity & Aesthetic
- **Warm Premium Interior Design Aesthetic:** Ruumivo should feel like a contemporary architectural studio paired with a curated furniture showroom—warm, tactile, calm, and editorial.
- **Image-First Philosophy:** User room photos, AI redesigns, and furniture photography are the focal points. Generous whitespace and restrained UI chrome ensure imagery breathes without visual clutter.

## 2. Color Palette (Implemented Semantic Tokens)
Designed for warm editorial elegance and WCAG 2.1/2.2 AA contrast compliance in `web/src/app/globals.css`, with light mode as the primary experience.

### Light Mode (Primary — Active)
- **Canvas Background (`--background`):** Warm Ivory `#F8F6F0`
- **Secondary Background (`--secondary`):** Soft Beige `#EFE9DF`
- **Card / Elevated Surface (`--surface`):** Soft White `#FFFFFF`
- **Primary Text (`--foreground`):** Deep Charcoal `#222521` (`14.35:1` on `#F8F6F0`)
- **Accessible Secondary Text (`--muted-foreground`):** `#5D5F59` (`5.99:1` on `#F8F6F0`, `5.36:1` on `#EFE9DF`; raw brand muted `#74766F` is preserved in `--palette-muted`)
- **Primary CTA & Focus Ring (`--primary` / `--ring`):** Deep Olive `#465442` (`8.05:1` with `#FFFFFF`)
- **Secondary Accent (`--accent`):** Muted Terracotta `#C58B70` (paired with `#222521` `--accent-foreground`, `5.39:1`)
- **Success (`--success` / `--success-surface`):** `#2F5238` on `#EBF2EC` (`7.73:1`)
- **Warning (`--warning` / `--warning-surface`):** `#7A4E12` on `#FAF0DF` (`6.35:1`)
- **Error (`--error` / `--error-surface`):** `#8E2F23` on `#FCECE9` (`7.10:1`)
- **Hairline Borders (`--border`):** `#DDD8CE`
- **Interactive Control Borders (`--border-strong`):** `#858279` (`>= 3:1` UI contrast across surfaces)

### Dark Mode (Deferred)
Dark mode tokens will be calibrated against the `#465442` / `#C58B70` palette once dark mode support is prioritized.

## 3. Typography Direction
- **Display & Editorial Headings (`--font-serif`):** *Playfair Display* (via `next/font/google`, fallback `Georgia, "Times New Roman", serif`).
- **UI & Body (`--font-sans`):** *Manrope* (via `next/font/google`, fallback system sans-serif stack).
- **Tabular Numerals:** Enforce `tabular-nums` on all prices (`Intl.NumberFormat("en-IN", { currency: "INR" })`), step numbers, budget totals, and furniture dimensions.

## 4. Spacing & Layout Principles
- **Spacing Scale:** Consistent 4px/8px Tailwind scale (`4, 8, 12, 16, 24, 32, 48, 64`).
- **Max Widths:** `1280px`–`1440px` for inspiration and furniture grids; focused `960px`–`1120px` for room studio workspaces.
- **Image Aspect Ratios:** Consistent `4:3` or `3:2` for room photos/redesigns and `1:1` for furniture thumbnails to prevent layout shift.

## 5. Components (`shadcn/ui` + Tailwind CSS)
- **Buttons:** `8px`–`10px` radius, clear primary/secondary/ghost hierarchy, minimum `44x44px` touch targets on mobile.
- **Cards:** Soft `1px` hairline borders (`--border`) over heavy drop shadows; `12px`–`16px` radius.
- **Before / After Comparison Slider:** Smooth drag handle with full keyboard arrow-key support and clear "Original" / "Redesigned" labels.
- **Variant Pickers:** Tactile swatches (wood finish, fabric, color) with visible selected rings and accessible text labels.
- **Budget Progress Bar:** Persistent summary showing `Allocated / Target Budget` with both color and text status indicators (never color alone).
- **AI Generation States:** Calm skeleton loaders and step-by-step status feedback (`Uploading` -> `Designing` -> `Matching Furniture`).

## 6. Responsive Design Rules
- **Mobile-First Breakpoints:** `sm: 640px`, `md: 768px`, `lg: 1024px`, `xl: 1280px`.
- **Adaptive Layouts:**
  - Inspiration & Furniture Grids: `1` column on mobile, `2` on tablet, `3`–`4` on desktop.
  - Redesign Studio: Side-by-side split view on desktop (canvas left, style/items/budget panel right); stacked view with bottom sheet/tabs on mobile.
- **No Horizontal Overflow:** All tables, swatch lists, and comparison views must adapt cleanly to `360px` viewports.

## 7. Accessibility Requirements (WCAG 2.1 AA)
- **Contrast:** Minimum `4.5:1` for normal text and `3:1` for large text and UI components.
- **Keyboard Navigation:** All dialogs, dropdowns, sliders, tabs, and variant pickers must be operable via keyboard with visible `2px` focus rings (`--ring`).
- **Semantic HTML & ARIA:** Proper landmark regions (`main`, `nav`, `aside`), heading hierarchy (`h1` -> `h2` -> `h3`), and descriptive `alt` text for all room and furniture images.
- **Reduced Motion:** Respect `prefers-reduced-motion` by disabling non-essential transitions and animations.
