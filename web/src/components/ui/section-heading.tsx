import type { HTMLAttributes } from "react";
import { cn } from "@/lib/cn";

export type SectionHeadingAlign = "left" | "center";
export type SectionHeadingLevel = "h1" | "h2" | "h3";

export interface SectionHeadingProps extends HTMLAttributes<HTMLDivElement> {
  readonly eyebrow?: string;
  readonly title: string;
  readonly description?: string;
  readonly align?: SectionHeadingAlign;
  readonly as?: SectionHeadingLevel;
}

const HEADING_CLASSES: Record<SectionHeadingLevel, string> = {
  h1: "type-h1 text-foreground",
  h2: "type-h2 text-foreground",
  h3: "type-h3 text-foreground",
};

/**
 * Editorial section header with optional eyebrow label, semantic heading, and description.
 */
export function SectionHeading({
  eyebrow,
  title,
  description,
  align = "left",
  as: HeadingTag = "h2",
  className,
  ...props
}: SectionHeadingProps) {
  const isCentered = align === "center";

  return (
    <div
      className={cn(
        "space-y-3",
        isCentered ? "mx-auto max-w-2xl text-center" : "max-w-2xl text-left",
        className,
      )}
      {...props}
    >
      {eyebrow ? (
        <p className="type-label text-primary">{eyebrow}</p>
      ) : null}
      <HeadingTag className={HEADING_CLASSES[HeadingTag]}>{title}</HeadingTag>
      {description ? (
        <p className="type-body text-muted-foreground">{description}</p>
      ) : null}
    </div>
  );
}
