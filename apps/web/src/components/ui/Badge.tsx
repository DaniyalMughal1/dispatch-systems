import { cva, type VariantProps } from "class-variance-authority";
import type { ReactNode } from "react";

const badgeVariants = cva("inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium", {
  variants: {
    tone: {
      neutral: "bg-ink-100 text-ink-700",
      accent: "bg-accent-100 text-accent-700",
      accentOutline: "border border-accent-700 text-accent-700",
      ok: "bg-ok-100 text-ok-700",
      warn: "bg-warn-100 text-warn-700",
      danger: "bg-danger-100 text-danger-700",
    },
  },
  defaultVariants: { tone: "neutral" },
});

export interface BadgeProps extends VariantProps<typeof badgeVariants> {
  children: ReactNode;
  className?: string;
}

export function Badge({ tone, children, className }: BadgeProps) {
  return <span className={`${badgeVariants({ tone })} ${className ?? ""}`}>{children}</span>;
}
