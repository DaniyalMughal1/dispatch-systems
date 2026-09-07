"use client";

import { useCallback, useSyncExternalStore } from "react";

export const PROPOSAL_QUERY_PARAM = "proposal";

/** Reads `?proposal=<id>` from a search string. Only the identifier ever lives in the URL --
 * never any operational payload (docs/specs/proposal-history.md section 12). */
export function readProposalIdFromSearch(search: string): string | null {
  const value = new URLSearchParams(search).get(PROPOSAL_QUERY_PARAM);
  return value && value.trim() ? value.trim() : null;
}

const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  window.addEventListener("popstate", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("popstate", listener);
  };
}

function getSnapshot(): string | null {
  return readProposalIdFromSearch(window.location.search);
}

function getServerSnapshot(): string | null {
  return null;
}

function buildUrl(proposalId: string | null): string {
  const params = new URLSearchParams(window.location.search);
  if (proposalId === null) {
    params.delete(PROPOSAL_QUERY_PARAM);
  } else {
    params.set(PROPOSAL_QUERY_PARAM, proposalId);
  }
  const query = params.toString();
  return `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
}

/** The one place the workspace touches the browser URL. Uses the History API directly on the
 * existing single page -- no new routing framework, no route-per-step (docs/specs/frontend.md
 * section 4 stays true). `urlProposalId` is `null` and `urlReady` is `false` during server
 * rendering, so hydration never mismatches; on the client the real URL is read synchronously.
 * Back/forward re-read the URL via `popstate`. Nothing is written to localStorage/sessionStorage. */
export function useProposalUrl(): {
  urlProposalId: string | null;
  urlReady: boolean;
  setUrlProposalId: (proposalId: string | null, mode?: "push" | "replace") => void;
} {
  const urlProposalId = useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
  const urlReady = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );

  const setUrlProposalId = useCallback(
    (proposalId: string | null, mode: "push" | "replace" = "push") => {
      if (typeof window === "undefined") return;
      if (readProposalIdFromSearch(window.location.search) === proposalId) return;
      const url = buildUrl(proposalId);
      if (mode === "replace") {
        window.history.replaceState(window.history.state, "", url);
      } else {
        window.history.pushState(window.history.state, "", url);
      }
      for (const listener of listeners) listener();
    },
    [],
  );

  return { urlProposalId, urlReady, setUrlProposalId };
}
