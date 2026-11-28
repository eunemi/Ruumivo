# Ruumivo — Design System Direction

## 1. Visual Identity & Aesthetic
- **Warm Premium Interior Design Aesthetic:** Ruumivo should feel like a contemporary architectural studio paired with a curated furniture showroom—warm, tactile, calm, and editorial.
- **Image-First Philosophy:** User room photos, AI redesigns, and furniture photography are the focal points. Generous whitespace and restrained UI chrome ensure imagery breathes without visual clutter.

## 2. Proposed Color Palette (Semantic Tokens)
Designed for warm elegance and WCAG 2.1 AA contrast compliance, with light mode as the primary experience and optional dark mode via CSS variables.

### Light Mode (Primary)
- **Canvas Background (`--background`):** Warm Alabaster `#FAF8F5`
- **Card / Elevated Surface (`--card`):** Soft White `#FFFFFF`
- **Muted Surface (`--muted`):** Warm Stone `#F1EDE6`
- **Primary Text (`--foreground`):** Deep Charcoal `#1C1B19`
- **Secondary Text (`--muted-foreground`):** Warm Slate `#66615B`
- **Primary CTA (`--primary`):** Architectural Espresso `#2A2622`
- **Brand Accent (`--accent-terracotta`):** Clay Terracotta `#C26D4E` (used sparingly for active highlights, tags, and key accents)
- **Success / Under-Budget (`--accent-sage`):** Muted Sage `#6E7F6B`
- **Borders (`--border`):** Hairline Sand `#E4DFD7`
- **Destructive / Over-Budget (`--destructive`):** Muted Brick `#B84A39`

### Dark Mode (Secondary)
- **Canvas Background:** Deep Warm Obsidian `#141311`
- **Card Surface:** `#1E1C19`
- **Primary Text:** `#F5F2EC`
- **Borders:** `#2E2B26`

## 3. Typography Direction
- **Display / Editorial Headings:** Refined serif (e.g., *Instrument Serif* or *Fraunces*) for hero titles, style names, and editorial moments.
- **UI & Body:** Clean humanist sans-serif (e.g., *Plus Jakarta Sans* or *Inter*) for navigation, forms, labels, and product specs.
- **Tabular Numerals:** Enforce `tabular-nums` on all prices, budget totals, and furniture dimensions so financial columns align cleanly.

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
