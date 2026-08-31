"use client";

import { Alert } from "@/components/ui/Alert";
import { Card } from "@/components/ui/Card";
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
import { ProposalTabs } from "./ProposalTabs";
import { ScheduleView } from "./ScheduleView";
import { UnscheduledView } from "./UnscheduledView";

/** The single operator workspace (docs/specs/frontend.md sections 3-4). No route-per-step
 * navigation -- every step is a progressive section of this one page. On refresh, this
 * component simply remounts with fresh, empty state (section 17) -- there is nothing to
 * recover, so no "restoring your session..." message is shown. */
export function Workspace() {
  const workspace = useWorkspace();
  const { state } = workspace;

  const inspectedProposal =
    state.proposals.find((p) => p.proposal_id === state.inspectedProposalId) ?? null;

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-6 p-6">
      <header>
        <h1 className="text-lg font-semibold text-ink-900">Dispatch Systems — Operator Workspace</h1>
        <p className="text-sm text-ink-500">Import data, generate a schedule, and compare alternatives.</p>
      </header>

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
