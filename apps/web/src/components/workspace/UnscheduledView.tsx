import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import { unscheduledReasonLabel } from "@/lib/labels/unscheduledReasons";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";

/** Shows deterministic backend facts only -- the frontend performs zero inference beyond a fixed
 * code->label lookup, never combining codes or suggesting a fix (docs/specs/frontend.md section
 * 10). No LLM anywhere in this component. */
export function UnscheduledView({ proposal }: { proposal: ScheduleProposalResponseDTO }) {
  const { exception_explanations } = proposal.explanation;

  if (exception_explanations.length === 0) {
    return <p className="text-sm text-ok-700">All trips scheduled.</p>;
  }

  return (
    <Table caption="Unscheduled trips and reasons">
      <Thead>
        <Tr>
          <Th>Trip</Th>
          <Th>Reason</Th>
          <Th>Explanation</Th>
        </Tr>
      </Thead>
      <Tbody>
        {exception_explanations.flatMap((exception) =>
          exception.reasons.map((reason, index) => (
            <Tr key={`${exception.trip_id}-${index}`}>
              <Td className="font-mono text-xs">{exception.trip_id}</Td>
              <Td className="font-mono text-xs">{reason.code}</Td>
              <Td>
                {unscheduledReasonLabel(reason.code)}
                {reason.source_violation ? (
                  <details className="mt-1">
                    <summary className="cursor-pointer text-xs text-accent-700">Constraint detail</summary>
                    <p className="mt-1 text-xs text-ink-500">
                      {reason.source_violation.constraint_type}: {reason.source_violation.message}
                    </p>
                  </details>
                ) : null}
              </Td>
            </Tr>
          )),
        )}
      </Tbody>
    </Table>
  );
}
