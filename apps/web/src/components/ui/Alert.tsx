import { cva, type VariantProps } from "class-variance-authority";
import type { ReactNode } from "react";

const alertVariants = cva("rounded-md border p-3 text-sm flex items-start gap-2", {
  variants: {
    tone: {
      info: "bg-accent-100 border-accent-700 text-accent-700",
      success: "bg-ok-100 border-ok-700 text-ok-700",
      warning: "bg-warn-100 border-warn-700 text-warn-700",
      danger: "bg-danger-100 border-danger-700 text-danger-700",
    },
  },
  defaultVariants: { tone: "info" },
});

/** role="status"/"alert" so status is announced to assistive tech, never communicated by color
 * alone (docs/specs/frontend.md section 15). */
export interface AlertProps extends VariantProps<typeof alertVariants> {
  title?: string;
  children: ReactNode;
  className?: string;
}

export function Alert({ tone, title, children, className }: AlertProps) {
  return (
    <div
      role={tone === "danger" || tone === "warning" ? "alert" : "status"}
      className={`${alertVariants({ tone })} ${className ?? ""}`}
    >
      <div>
        {title ? <p className="font-semibold">{title}</p> : null}
        <div>{children}</div>
      </div>
    </div>
  );
}
