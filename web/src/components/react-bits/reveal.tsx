"use client";

import { motion, useReducedMotion } from "motion/react";
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface EditorialRevealProps {
  readonly children: ReactNode;
  readonly delay?: number;
  readonly y?: number;
  readonly className?: string;
}

const ARCHITECTURAL_EASE: [number, number, number, number] = [0.22, 1, 0.36, 1];

/**
 * Calm architectural scroll-reveal wrapper powered by motion/react.
 * Respects prefers-reduced-motion automatically.
 */
export function EditorialReveal({
  children,
  delay = 0,
  y = 20,
  className,
}: EditorialRevealProps) {
  const prefersReduced = useReducedMotion();

  if (prefersReduced) {
    return <div className={className}>{children}</div>;
  }

  return (
    <motion.div
      initial={{ opacity: 0, y }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.14 }}
      transition={{ duration: 0.72, delay, ease: ARCHITECTURAL_EASE }}
      className={cn(className)}
    >
      {children}
    </motion.div>
  );
}
