import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import type { ScheduleProposalResponseDTO } from "@/lib/api/schedules";

function latenessLabel(
  tripId: string,
  explanation: ScheduleProposalResponseDTO["explanation"],
): string {
  const facts = explanation.assignment_explanations.find((a) => a.trip_id === tripId)?.facts ?? [];
  const latenessFact = facts.find((f) => f.code === "appointment_lateness");
  if (!latenessFact) {
    return "—";
  }
  const seconds = latenessFact.lateness_seconds ?? 0;
  if (seconds <= 0) {
    return "On time";
  }
  return `+${Math.round(seconds / 60)}m late`;
}

function factsFor(tripId: string, explanation: ScheduleProposalResponseDTO["explanation"]): string[] {
  return explanation.assignment_explanations.find((a) => a.trip_id === tripId)?.facts.map((f) => f.code) ?? [];
}

/** One table, grouped by driver/vehicle pairing, ordered by pickup time within each group -- the
 * simplest operationally useful V1 view (docs/specs/frontend.md section 9). No timeline/gantt/
 * drag-drop. */
export function ScheduleView({ proposal }: { proposal: ScheduleProposalResponseDTO }) {
  const { assignments } = proposal.schedule;

  if (assignments.length === 0) {
    return <p className="text-sm text-ink-500">No trips were scheduled in this proposal.</p>;
  }

  const grouped = new Map<string, typeof assignments>();
  for (const assignment of assignments) {
    const key = `${assignment.driver_id} / ${assignment.vehicle_id}`;
    const group = grouped.get(key) ?? [];
    group.push(assignment);
    grouped.set(key, group);
  }
  for (const group of grouped.values()) {
    group.sort((a, b) => a.scheduled_pickup_time.localeCompare(b.scheduled_pickup_time));
  }

  return (
    <div className="flex flex-col gap-4">
      {[...grouped.entries()].map(([groupKey, groupAssignments]) => (
        <div key={groupKey}>
          <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-ink-500">{groupKey}</h3>
          <Table caption={`Scheduled trips for ${groupKey}`}>
            <Thead>
              <Tr>
                <Th>Trip</Th>
                <Th>Pickup</Th>
                <Th>Dropoff</Th>
                <Th>Lateness</Th>
                <Th>Facts</Th>
              </Tr>
            </Thead>
            <Tbody>
              {groupAssignments.map((assignment) => (
                <Tr key={assignment.trip_id}>
                  <Td className="font-mono text-xs">{assignment.trip_id}</Td>
                  <Td>{new Date(assignment.scheduled_pickup_time).toLocaleTimeString()}</Td>
                  <Td>{new Date(assignment.scheduled_dropoff_time).toLocaleTimeString()}</Td>
                  <Td>{latenessLabel(assignment.trip_id, proposal.explanation)}</Td>
                  <Td>
                    <details>
                      <summary className="cursor-pointer text-xs text-accent-700">
                        {factsFor(assignment.trip_id, proposal.explanation).length} fact(s)
                      </summary>
                      <ul className="mt-1 list-disc pl-4 text-xs text-ink-500">
                        {factsFor(assignment.trip_id, proposal.explanation).map((fact) => (
                          <li key={fact}>{fact}</li>
                        ))}
                      </ul>
                    </details>
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </div>
      ))}
    </div>
  );
}
