"use client";

import { useEffect } from "react";

import { Alert } from "@/components/ui/Alert";
import { Button } from "@/components/ui/Button";
import { Card } from "@/components/ui/Card";
import { useProposalUrl } from "@/lib/state/useProposalUrl";
import { useWorkspace } from "@/lib/state/useWorkspace";

import { ApprovalPanel } from "./ApprovalPanel";
import { ComparisonPicker } from "./ComparisonPicker";
import { ComparisonView } from "./ComparisonView";
import { ExportPanel } from "./ExportPanel";
import { ImportErrorTable } from "./ImportErrorTable";
import { ImportPanel } from "./ImportPanel";
import { ImportSummary } from "./ImportSummary";
import { OverrideChangeFacts } from "./OverrideChangeFacts";
import { OverrideForm } from "./OverrideForm";
import { ProposalActions } from "./ProposalActions";
import { ApprovedBadge, ProposalBadge, ProposalIdentity } from "./ProposalBadge";
import { ProposalHistory } from "./ProposalHistory";
import { ProposalTabs } from "./ProposalTabs";
import { ScheduleView } from "./ScheduleView";
import { StoredProposalFacts } from "./StoredProposalFacts";
import { UnscheduledView } from "./UnscheduledView";

const NOT_FOUND_CODES = new Set(["PROPOSAL_NOT_FOUND", "REQUEST_SCHEMA_INVALID"]);

/** The single operator workspace (docs/specs/frontend.md sections 3-4). No route-per-step
 * navigation -- every step is a progressive section of this one page. On refresh, import state
 * is gone by design (section 17), but a persisted proposal named by `?proposal=<id>` in the URL
 * is re-fetched from the backend and reopened exactly as stored (docs/specs/proposal-history.md
 * section 12) -- never regenerated, never read from browser storage. */
export function Workspace() {
  const workspace = useWorkspace();
  const { state, loadHistory, reopenProposal, selectInspected } = workspace;
  const { urlProposalId, urlReady, setUrlProposalId } = useProposalUrl();

  const inspectedProposal =
    state.proposals.find((p) => p.proposal_id === state.inspectedProposalId) ?? null;
  const inspectedDetail = state.inspectedProposalId
    ? (state.proposalDetails[state.inspectedProposalId] ?? null)
    : null;

  // Previous proposals: loaded once on mount, refreshed by the hook after every operation that
  // creates or approves a proposal.
  useEffect(() => {
    loadHistory();
    // eslint-disable-next-line react-hooks/exhaustive-deps -- mount only
  }, []);

  // URL -> workspace: reacts ONLY to the URL changing (direct link, refresh, back/forward):
  // selects the proposal if already held, otherwise fetches the persisted record. Never
  // generates. Deliberately not keyed on workspace state, so a state change that is about to be
  // reflected into the URL by the effect below can never be overridden by the stale URL.
  useEffect(() => {
    if (!urlReady || urlProposalId === null) return;
    if (state.proposals.some((p) => p.proposal_id === urlProposalId)) {
      if (state.inspectedProposalId !== urlProposalId) selectInspected(urlProposalId);
      return;
    }
    if (state.requestStatus.reopen === "loading" && state.reopenTargetId === urlProposalId) return;
    if (state.requestStatus.reopen === "error" && state.reopenTargetId === urlProposalId) return;
    reopenProposal(urlProposalId);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the URL id only
  }, [urlReady, urlProposalId]);

  // Workspace -> URL: whichever proposal is being inspected is the one the URL names, so a
  // refresh or a shared link reopens exactly it. Only the identifier goes into the URL.
  useEffect(() => {
    if (!urlReady || state.inspectedProposalId === null) return;
    if (state.inspectedProposalId !== urlProposalId) {
      setUrlProposalId(state.inspectedProposalId, "push");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- keyed on the inspected id
  }, [urlReady, state.inspectedProposalId]);

  const reopenFailed = state.requestStatus.reopen === "error" && state.reopenError !== null;
  const reopenNotFound = reopenFailed && NOT_FOUND_CODES.has(state.reopenError!.code);

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6">
      <header>
        <h1 className="text-lg font-semibold text-ink-900">Dispatch Systems — Operator Workspace</h1>
        <p className="text-sm text-ink-500">Import data, generate a schedule, and compare alternatives.</p>
      </header>

      {reopenFailed && state.reopenError ? (
        <Card>
          <Alert
            tone="warning"
            title={
              reopenNotFound
                ? "Proposal not found"
                : "The proposal could not be loaded"
            }
          >
            <p className="mt-1 text-xs">
              {reopenNotFound
                ? "This link does not point to a known proposal. It may have been created in another environment, or the link may be incomplete."
                : state.reopenError.message}
            </p>
            {state.reopenError.correlationId ? (
              <p className="mt-1 text-xs">
                Correlation ID: <span className="font-mono">{state.reopenError.correlationId}</span>
              </p>
            ) : null}
            <div className="mt-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => {
                  setUrlProposalId(null, "replace");
                  workspace.dismissReopenError();
                }}
              >
                Back to workspace
              </Button>
            </div>
          </Alert>
        </Card>
      ) : null}

      {state.requestStatus.reopen === "loading" ? (
        <Card>
          <p className="text-sm text-ink-500">Loading stored proposal…</p>
        </Card>
      ) : null}

      <Card title="1. Import data">
        <ImportPanel onImport={workspace.importFiles} isLoading={state.requestStatus.import === "loading"} />
        {state.importResult ? (
          state.importResult.success ? (
            <div className="mt-3">
              <ImportSummary result={state.importResult} />
            </div>
          ) : (
            <div className="mt-3">
              <ImportErrorTable result={state.importResult} />
            </div>
          )
        ) : null}
        {state.requestStatus.import === "error" && state.lastError ? (
          <div className="mt-3">
            <ErrorAlert error={state.lastError} />
          </div>
        ) : null}
      </Card>

      <Card title="2. Generate or simulate">
        {!state.currentSchedulingRequest ? (
          <p className="text-sm text-ink-500">Import data first.</p>
        ) : (
          <ProposalActions
            disabled={!state.currentSchedulingRequest}
            generateStatus={state.requestStatus.generate}
            simulateStatus={state.requestStatus.simulate}
            onGenerate={workspace.generate}
            onSimulate={workspace.simulate}
          />
        )}
        {(state.requestStatus.generate === "error" || state.requestStatus.simulate === "error") && state.lastError ? (
          <div className="mt-3">
            <ErrorAlert error={state.lastError} />
          </div>
        ) : null}
      </Card>

      {state.proposals.length > 0 ? (
        <Card title="3. Inspect">
          {state.proposals.length > 1 && state.inspectedProposalId ? (
            <div className="mb-3">
              <ProposalTabs
                proposals={state.proposals}
                inspectedProposalId={state.inspectedProposalId}
                onSelect={workspace.selectInspected}
              />
            </div>
          ) : null}
          {inspectedProposal ? (
            <div className="flex flex-col gap-4">
              <div className="flex items-center justify-between gap-2">
                <ProposalBadge proposal={inspectedProposal} />
                {state.approvals[inspectedProposal.proposal_id] ? <ApprovedBadge /> : null}
              </div>
              <ProposalIdentity proposal={inspectedProposal} />
              {inspectedDetail ? <StoredProposalFacts detail={inspectedDetail} /> : null}
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink-900">Scheduled trips</h3>
                <ScheduleView proposal={inspectedProposal} />
              </div>
              <div>
                <h3 className="mb-2 text-sm font-semibold text-ink-900">Unscheduled trips</h3>
                <UnscheduledView proposal={inspectedProposal} />
              </div>
              <div>
                <ApprovalPanel
                  proposal={inspectedProposal}
                  approval={state.approvals[inspectedProposal.proposal_id] ?? null}
                  status={state.requestStatus.approve}
                  onSubmit={workspace.submitApproval}
                />
                {state.requestStatus.approve === "error" && state.lastError ? (
                  <div className="mt-3">
                    <ErrorAlert error={state.lastError} />
                  </div>
                ) : null}
              </div>
              {state.approvals[inspectedProposal.proposal_id] ? (
                <div>
                  <ExportPanel
                    proposal={inspectedProposal}
                    status={state.requestStatus.export}
                    onSubmit={workspace.submitExport}
                  />
                  {state.requestStatus.export === "error" && state.lastError ? (
                    <div className="mt-3">
                      <ErrorAlert error={state.lastError} />
                    </div>
                  ) : null}
                </div>
              ) : null}
              <div>
                <OverrideForm
                  schedulingRequest={state.currentSchedulingRequest}
                  baselineProposal={inspectedProposal}
                  status={state.requestStatus.override}
                  onSubmit={workspace.submitOverride}
                />
                {state.requestStatus.override === "error" && state.lastError ? (
                  <div className="mt-3">
                    <ErrorAlert error={state.lastError} />
                  </div>
                ) : null}
                {state.requestStatus.override === "success" && state.lastOverrideResult ? (
                  <div className="mt-3">
                    <OverrideChangeFacts facts={state.lastOverrideResult.change_facts} />
                  </div>
                ) : null}
              </div>
            </div>
          ) : null}
        </Card>
      ) : null}

      <Card title="Previous proposals">
        <ProposalHistory
          history={state.history}
          truncated={state.historyTruncated}
          status={state.requestStatus.history}
          error={state.historyError}
          inspectedProposalId={state.inspectedProposalId}
          reopenStatus={state.requestStatus.reopen}
          reopenTargetId={state.reopenTargetId}
          onReopen={reopenProposal}
          onRetry={loadHistory}
        />
      </Card>

      {state.proposals.length > 1 ? (
        <Card title="4. Compare">
          <ComparisonPicker
            proposals={state.proposals}
            baselineProposalId={state.baselineProposalId}
            candidateProposalId={state.candidateProposalId}
            compareStatus={state.requestStatus.compare}
            onSelectBaseline={workspace.selectBaseline}
            onSelectCandidate={workspace.selectCandidate}
            onCompare={workspace.compare}
          />
          {state.requestStatus.compare === "error" && state.lastError ? (
            <div className="mt-3">
              <ErrorAlert error={state.lastError} />
            </div>
          ) : null}
          {state.comparison ? (
            <div className="mt-4">
              <ComparisonView comparison={state.comparison} />
            </div>
          ) : (
            <p className="mt-3 text-sm text-ink-500">Pick a baseline and a candidate to compare.</p>
          )}
        </Card>
      ) : null}
    </div>
  );
}

function ErrorAlert({ error }: { error: { code: string; message: string; correlationId: string } }) {
  const friendlyMessage =
    error.code === "SCHEDULE_COMMAND_INVALID"
      ? "The imported data failed validation."
      : error.code === "PERSISTENCE_FAILED"
        ? "The schedule was computed but could not be saved — try again."
        : error.code === "NETWORK_UNAVAILABLE"
          ? error.message
          : error.message;

  return (
    <Alert tone="danger" title={friendlyMessage}>
      {error.correlationId ? (
        <details className="mt-1">
          <summary className="cursor-pointer text-xs">Support details</summary>
          <p className="mt-1 text-xs">
            Code: <span className="font-mono">{error.code}</span>
            <br />
            Correlation ID: <span className="font-mono">{error.correlationId}</span>
          </p>
        </details>
      ) : null}
    </Alert>
  );
}
