"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

import { WorkspaceProvider } from "@/lib/state/WorkspaceContext";

export function Providers({ children }: { children: ReactNode }) {
  // TanStack Query owns only request-lifecycle bookkeeping for each mutation (loading/success/
  // error, retry/cancellation) -- it is never a second source of business truth
  // (docs/specs/frontend.md section 6). One client per browser session is sufficient; no
  // persistence/cache-sharing across tabs is added.
  const [queryClient] = useState(() => new QueryClient());

  return (
    <QueryClientProvider client={queryClient}>
      <WorkspaceProvider>{children}</WorkspaceProvider>
    </QueryClientProvider>
  );
}
