import Image from "next/image";
import Link from "next/link";
import {
  ArrowRightIcon,
  DashboardIcon,
} from "@/components/dashboard/dashboard-icons";
import { Badge, Card, buttonVariants } from "@/components/ui";
import { cn } from "@/lib/cn";

/**
 * Editorial hero workspace card introducing Ruumivo's upcoming AI room design experience.
 */
export function StartDesigningCard() {
  return (
    <section aria-labelledby="start-designing-heading">
      <Card
        as="div"
        padding="none"
        elevation="sm"
        className="overflow-hidden bg-surface"
      >
        <div className="grid lg:grid-cols-12">
          <div className="flex flex-col justify-between gap-6 p-6 sm:p-8 lg:col-span-7 lg:p-10">
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <Badge variant="neutral">AI Interior Design</Badge>
                <Badge variant="accent">Coming Soon</Badge>
              </div>

              <h2
                id="start-designing-heading"
                className="type-h2 text-foreground"
              >
                Your next beautiful space starts here.
              </h2>

              <p className="type-body max-w-xl text-muted-foreground">
                Upload a room photo, discover your style, and imagine the
                possibilities.
              </p>
            </div>

            <div className="space-y-3">
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  aria-disabled="true"
                  title="AI Room Designer (/studio) coming in an upcoming phase"
                  aria-label="Design My Room — Coming soon"
                  className={cn(
                    buttonVariants({ variant: "primary", size: "md" }),
                    "cursor-not-allowed gap-2.5 opacity-90",
                  )}
                >
                  <DashboardIcon name="designer" />
                  <span>Design My Room</span>
                  <span className="rounded-full bg-primary-foreground/18 px-2 py-0.5 text-[11px] font-medium text-primary-foreground">
                    Pending
                  </span>
                </button>

                <Link
                  href="/#explore-styles"
                  className={buttonVariants({ variant: "outline", size: "md" })}
                >
                  <span>Explore Styles</span>
                  <ArrowRightIcon />
                </Link>
              </div>

              <p className="type-caption text-muted-foreground">
                AI room uploads and makeover generation are not yet active and
                will open in a dedicated studio release.
              </p>
            </div>
          </div>

          <div className="relative min-h-[230px] border-t border-border bg-secondary sm:min-h-[280px] lg:col-span-5 lg:min-h-full lg:border-l lg:border-t-0">
            <Image
              src="/images/furniture/shop-room.jpg"
              alt="Sunlit living room furnished with a warm upholstered sofa, natural oak coffee table, brass floor lamp, and organic linen textures"
              fill
              priority
              sizes="(max-width: 1024px) 100vw, 42vw"
              className="object-cover"
            />
            <div
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 bg-gradient-to-t from-foreground/20 via-transparent to-transparent lg:bg-gradient-to-l"
            />
            <div className="absolute bottom-3 left-3 right-3 flex justify-end">
              <span className="rounded-full border border-border bg-surface/92 px-3 py-1 font-sans text-xs font-medium text-foreground shadow-[var(--shadow-subtle)]">
                Studio Vision Preview
              </span>
            </div>
          </div>
        </div>
      </Card>
    </section>
  );
}
