"use client";

import * as RadixTabs from "@radix-ui/react-tabs";
import type { ReactNode } from "react";

/** Thin Tailwind styling over Radix's tabs primitive -- keyboard navigation, ARIA roles, and
 * focus management come from Radix, not hand-rolled (docs/specs/frontend.md section 2/15). */
export const Tabs = RadixTabs.Root;

export function TabsList({ children }: { children: ReactNode }) {
  return <RadixTabs.List className="flex gap-1 border-b border-ink-300">{children}</RadixTabs.List>;
}

export function TabsTrigger({ value, children }: { value: string; children: ReactNode }) {
  return (
    <RadixTabs.Trigger
      value={value}
      className="px-3 py-2 text-sm font-medium text-ink-500 border-b-2 border-transparent data-[state=active]:border-accent-600 data-[state=active]:text-accent-700 hover:text-ink-900"
    >
      {children}
    </RadixTabs.Trigger>
  );
}

export function TabsContent({ value, children }: { value: string; children: ReactNode }) {
  return (
    <RadixTabs.Content value={value} className="pt-4">
      {children}
    </RadixTabs.Content>
  );
}
