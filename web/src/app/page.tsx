import { RuumivoWordmark } from "@/components/brand/ruumivo-wordmark";
import {
  Badge,
  Button,
  Card,
  CardContent,
  CardDescription,
  CardFooter,
  CardHeader,
  CardTitle,
  Container,
  Input,
  Section,
  SectionHeading,
} from "@/components/ui";

interface ColorSwatchItem {
  readonly name: string;
  readonly token: string;
  readonly hex: string;
  readonly role: string;
  readonly swatchClass: string;
}

const CORE_PALETTE: ReadonlyArray<ColorSwatchItem> = [
  {
    name: "Background",
    token: "--background",
    hex: "#F8F6F0",
    role: "Primary warm alabaster canvas",
    swatchClass: "bg-background border border-border",
  },
  {
    name: "Secondary Background",
    token: "--secondary",
    hex: "#EFE9DF",
    role: "Soft stone section contrast",
    swatchClass: "bg-secondary border border-border",
  },
  {
    name: "Surface",
    token: "--surface",
    hex: "#FFFFFF",
    role: "Elevated cards & inputs",
    swatchClass: "bg-surface border border-border",
  },
  {
    name: "Primary Text",
    token: "--foreground",
    hex: "#222521",
    role: "Deep charcoal ink (14.35:1 on bg)",
    swatchClass: "bg-foreground",
  },
  {
    name: "Primary Accent",
    token: "--primary",
    hex: "#465442",
    role: "Sage olive CTAs & focus ring (8.05:1)",
    swatchClass: "bg-primary",
  },
  {
    name: "Secondary Accent",
    token: "--accent",
    hex: "#C58B70",
    role: "Warm terracotta highlight (dark ink 5.39:1)",
    swatchClass: "bg-accent",
  },
  {
    name: "Muted Palette / Text",
    token: "--palette-muted / --muted-foreground",
    hex: "#74766F / #5D5F59",
    role: "Brand swatch + AA accessible small text (5.99:1)",
    swatchClass: "bg-palette-muted",
  },
  {
    name: "Border",
    token: "--border / --border-strong",
    hex: "#DDD8CE / #858279",
    role: "Hairline dividers & >=3:1 input borders",
    swatchClass: "bg-border border border-border-strong",
  },
];

const SEMANTIC_STATUS_SWATCHES: ReadonlyArray<ColorSwatchItem> = [
  {
    name: "Success",
    token: "--success / --success-surface",
    hex: "#2F5238 / #EBF2EC",
    role: "Under-budget & verified states (7.73:1)",
    swatchClass: "bg-success-surface border border-success-border",
  },
  {
    name: "Warning",
    token: "--warning / --warning-surface",
    hex: "#7A4E12 / #FAF0DF",
    role: "Near-budget & pending notices (6.35:1)",
    swatchClass: "bg-warning-surface border border-warning-border",
  },
  {
    name: "Error",
    token: "--error / --error-surface",
    hex: "#8E2F23 / #FCECE9",
    role: "Validation & over-budget alerts (7.10:1)",
    swatchClass: "bg-error-surface border border-error-border",
  },
];

const TYPOGRAPHY_SAMPLES = [
  {
    label: "Display Heading",
    spec: "Playfair Display · clamp(40px, 4vw + 16px, 64px) · 1.08",
    className: "type-display",
    sample: "Warm architectural interiors.",
  },
  {
    label: "H1",
    spec: "Playfair Display · clamp(32px, 2.5vw + 16px, 48px) · 1.12",
    className: "type-h1",
    sample: "Curated Indian & global living spaces",
  },
  {
    label: "H2",
    spec: "Playfair Display · clamp(26px, 1.5vw + 16px, 36px) · 1.18",
    className: "type-h2",
    sample: "Tactile materials, natural light, honest craft",
  },
  {
    label: "H3",
    spec: "Playfair Display · clamp(22px, 0.8vw + 16px, 28px) · 1.25",
    className: "type-h3",
    sample: "Indian Contemporary & Japandi Studio",
  },
  {
    label: "H4",
    spec: "Playfair Display · clamp(19px, 0.4vw + 16px, 22px) · 1.30",
    className: "type-h4",
    sample: "Teakwood Console & Linen Accent Chair",
  },
  {
    label: "Body Large",
    spec: "Manrope · 18px · 1.65",
    className: "type-body-lg",
    sample:
      "Upload a photo of your room to explore photorealistic redesign concepts paired with real, customizable furniture.",
  },
  {
    label: "Body Regular",
    spec: "Manrope · 16px · 1.60",
    className: "type-body",
    sample:
      "Every piece on your project board tracks live pricing against your room budget while preserving architectural warmth.",
  },
  {
    label: "Body Small",
    spec: "Manrope · 14px · 1.55",
    className: "type-body-sm text-muted-foreground",
    sample:
      "Solid Burma teak frame · Handwoven cotton upholstery · Lead time 2–3 weeks.",
  },
  {
    label: "Label & Caption",
    spec: "Manrope · 12px · uppercase 0.08em / caption 1.45",
    className: "type-label text-primary",
    sample: "INTERNAL DESIGN SYSTEM PREVIEW · PHASE 0 FOUNDATION",
  },
] as const;

export default function DesignSystemPreviewPage() {
  return (
    <main className="min-h-screen bg-background text-foreground">
      {/* Temporary Internal Verification Header (not a public navbar or landing hero) */}
      <Section spacing="sm" background="secondary" bordered>
        <Container>
          <div className="flex flex-col gap-6 sm:flex-row sm:items-end sm:justify-between">
            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="accent">Internal Dev Preview</Badge>
                <Badge variant="neutral">Temporary Shell</Badge>
              </div>
              <RuumivoWordmark size="lg" showTagline as="div" />
            </div>

            <div className="flex flex-wrap gap-3 sm:justify-end">
              <RuumivoWordmark size="sm" />
              <RuumivoWordmark size="md" />
            </div>
          </div>
        </Container>
      </Section>

      {/* Color Palette */}
      <Section spacing="md" background="default">
        <Container className="space-y-10">
          <SectionHeading
            as="h1"
            eyebrow="01 · Color System"
            title="Warm editorial palette & semantic tokens"
            description="CSS custom properties mapped into Tailwind CSS utilities with verified WCAG 2.1 AA contrast pairings."
          />

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {CORE_PALETTE.map((swatch) => (
              <Card key={swatch.name} padding="sm" elevation="sm">
                <div
                  className={`h-20 w-full rounded-lg ${swatch.swatchClass}`}
                  aria-hidden="true"
                />
                <div className="mt-3 space-y-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="type-body-sm font-semibold text-foreground">
                      {swatch.name}
                    </p>
                    <code className="type-caption tabular-nums text-muted-foreground">
                      {swatch.hex}
                    </code>
                  </div>
                  <p className="type-caption text-muted-foreground">
                    {swatch.token}
                  </p>
                  <p className="type-caption text-muted-foreground">
                    {swatch.role}
                  </p>
                </div>
              </Card>
            ))}
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            {SEMANTIC_STATUS_SWATCHES.map((swatch) => (
              <Card key={swatch.name} padding="sm" elevation="none">
                <div
                  className={`h-12 w-full rounded-lg ${swatch.swatchClass}`}
                  aria-hidden="true"
                />
                <div className="mt-3 space-y-1">
                  <div className="flex items-baseline justify-between gap-2">
                    <p className="type-body-sm font-semibold text-foreground">
                      {swatch.name}
                    </p>
                    <code className="type-caption tabular-nums text-muted-foreground">
                      {swatch.hex}
                    </code>
                  </div>
                  <p className="type-caption text-muted-foreground">
                    {swatch.role}
                  </p>
                </div>
              </Card>
            ))}
          </div>
        </Container>
      </Section>

      {/* Typography Scale */}
      <Section spacing="md" background="surface" bordered>
        <Container className="space-y-10">
          <SectionHeading
            eyebrow="02 · Typography System"
            title="Playfair Display & Manrope hierarchy"
            description="Responsive editorial headings paired with legible humanist sans-serif body and interface text."
          />

          <div className="divide-y divide-border rounded-xl border border-border bg-background">
            {TYPOGRAPHY_SAMPLES.map((item) => (
              <div
                key={item.label}
                className="grid grid-cols-1 gap-3 p-5 sm:p-6 lg:grid-cols-12 lg:items-baseline lg:gap-6"
              >
                <div className="space-y-1 lg:col-span-4">
                  <p className="type-body-sm font-semibold text-foreground">
                    {item.label}
                  </p>
                  <p className="type-caption text-muted-foreground">
                    {item.spec}
                  </p>
                </div>
                <div className="lg:col-span-8">
                  <p className={item.className}>{item.sample}</p>
                </div>
              </div>
            ))}
            <div className="grid grid-cols-1 gap-3 p-5 sm:p-6 lg:grid-cols-12 lg:items-baseline lg:gap-6">
              <div className="space-y-1 lg:col-span-4">
                <p className="type-body-sm font-semibold text-foreground">
                  Caption
                </p>
                <p className="type-caption text-muted-foreground">
                  Manrope · 12px · 1.45 · tabular-nums ready
                </p>
              </div>
              <div className="lg:col-span-8">
                <p className="type-caption tabular-nums text-muted-foreground">
                  Estimated room budget: ₹1,45,000 / ₹1,80,000 · Dimensions:
                  210 × 92 × 78 cm
                </p>
              </div>
            </div>
          </div>
        </Container>
      </Section>

      {/* Buttons & Badges */}
      <Section spacing="md" background="default">
        <Container className="space-y-10">
          <SectionHeading
            eyebrow="03 · Actions & Status"
            title="Button variants, sizes & semantic badges"
            description="Keyboard-focusable controls with clear hover, active, focus-visible, and disabled states."
          />

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-7" padding="lg">
              <CardHeader>
                <CardTitle>Button Variants & Sizes</CardTitle>
                <CardDescription>
                  Primary, secondary, outline, and ghost variants across small,
                  medium, and large sizes.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-6">
                <div className="flex flex-wrap items-center gap-3">
                  <Button variant="primary">Primary Action</Button>
                  <Button variant="secondary">Secondary</Button>
                  <Button variant="outline">Outline</Button>
                  <Button variant="ghost">Ghost</Button>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <Button variant="primary" size="sm">
                    Small
                  </Button>
                  <Button variant="primary" size="md">
                    Medium
                  </Button>
                  <Button variant="primary" size="lg">
                    Large
                  </Button>
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <Button variant="primary" disabled>
                    Disabled Primary
                  </Button>
                  <Button variant="outline" disabled>
                    Disabled Outline
                  </Button>
                </div>
              </CardContent>
            </Card>

            <Card className="lg:col-span-5" padding="lg">
              <CardHeader>
                <CardTitle>Semantic Badges</CardTitle>
                <CardDescription>
                  Minimal category and budget status indicators with AA-verified
                  contrast.
                </CardDescription>
              </CardHeader>
              <CardContent className="flex flex-wrap gap-2.5">
                <Badge variant="neutral">Indian Contemporary</Badge>
                <Badge variant="primary">Curated Pick</Badge>
                <Badge variant="accent">Terracotta Finish</Badge>
                <Badge variant="success">Within Budget</Badge>
                <Badge variant="warning">Near Limit</Badge>
                <Badge variant="error">Over Budget</Badge>
              </CardContent>
            </Card>
          </div>
        </Container>
      </Section>

      {/* Inputs & Cards */}
      <Section spacing="md" background="secondary" bordered>
        <Container className="space-y-10">
          <SectionHeading
            eyebrow="04 · Forms & Surfaces"
            title="Accessible inputs & reusable card elevations"
            description="Native labels, focus rings, ARIA error binding, and subtle card surface hierarchy."
          />

          <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
            <Card className="lg:col-span-6" padding="lg">
              <CardHeader>
                <CardTitle>Input States</CardTitle>
                <CardDescription>
                  Default, helper hint, validation error, and disabled input
                  states.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-4">
                <Input
                  label="Project name"
                  placeholder="e.g. Indiranagar Living Room"
                  hint="Visible only in your private workspace."
                  required
                />
                <Input
                  label="Target room budget (INR)"
                  defaultValue="25000000"
                  error="Enter a realistic room budget between ₹10,000 and ₹50,00,000."
                />
                <Input
                  label="Room dimensions"
                  defaultValue="14 ft × 18 ft (auto-detected later)"
                  disabled
                />
              </CardContent>
            </Card>

            <div className="grid grid-cols-1 gap-6 lg:col-span-6">
              <Card elevation="none" bordered padding="md">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>Flat Bordered Surface</CardTitle>
                    <Badge variant="neutral">elevation=&quot;none&quot;</Badge>
                  </div>
                  <CardDescription>
                    Hairline border with zero shadow for dense configuration
                    groups.
                  </CardDescription>
                </CardHeader>
              </Card>

              <Card elevation="sm" bordered padding="md">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>Subtle Elevated Card</CardTitle>
                    <Badge variant="primary">elevation=&quot;sm&quot;</Badge>
                  </div>
                  <CardDescription>
                    Default surface card balancing warm border definition and
                    soft depth.
                  </CardDescription>
                </CardHeader>
                <CardFooter>
                  <Button variant="outline" size="sm">
                    Inspect Specs
                  </Button>
                </CardFooter>
              </Card>

              <Card elevation="md" bordered={false} padding="md">
                <CardHeader>
                  <div className="flex items-center justify-between gap-2">
                    <CardTitle>Borderless Elevated Surface</CardTitle>
                    <Badge variant="accent">elevation=&quot;md&quot;</Badge>
                  </div>
                  <CardDescription>
                    Higher elevation without border for featured studio panels.
                  </CardDescription>
                </CardHeader>
              </Card>
            </div>
          </div>
        </Container>
      </Section>

      {/* SectionHeading Alignments & Responsive 12-Column Container Behavior */}
      <Section spacing="md" background="default">
        <Container className="space-y-12">
          <div className="space-y-8">
            <SectionHeading
              eyebrow="05 · Heading & Layout Rules"
              title="Left-aligned editorial section heading"
              description="Default alignment for studio controls, catalog sections, and structured forms."
              align="left"
            />
            <div className="border-t border-border pt-8">
              <SectionHeading
                eyebrow="Centered Variant"
                title="Center-aligned editorial section heading"
                description="Balanced 672px max measure for curated collections and focused empty states."
                align="center"
              />
            </div>
          </div>

          <Card padding="md" elevation="none">
            <CardHeader>
              <CardTitle>
                Responsive Container (1280px Max) & 12-Column Grid
              </CardTitle>
              <CardDescription>
                Stacks to 1 column on mobile (375px), 6 columns on tablet
                (768px), and 12 columns on desktop (1440px reference) without
                horizontal overflow.
              </CardDescription>
            </CardHeader>
            <CardContent className="space-y-4">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-6 lg:grid-cols-12">
                {Array.from({ length: 12 }, (_, index) => (
                  <div
                    key={index}
                    className="flex h-10 items-center justify-center rounded-md border border-border bg-secondary type-caption tabular-nums font-medium text-secondary-foreground"
                  >
                    {index + 1}
                  </div>
                ))}
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-6 lg:grid-cols-12">
                <div className="rounded-lg border border-border bg-secondary p-4 type-body-sm md:col-span-4 lg:col-span-8">
                  8-col primary canvas region (desktop) / 4-col (tablet)
                </div>
                <div className="rounded-lg border border-border bg-surface p-4 type-body-sm md:col-span-2 lg:col-span-4">
                  4-col inspector panel
                </div>
              </div>
            </CardContent>
          </Card>
        </Container>
      </Section>
    </main>
  );
}
