import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import type { OverrideChangeFactDTO } from "@/lib/api/overrides";

function changeCodeLabel(code: string): string {
  return code
    .toLowerCase()
    .split("_")
    .map((word) => word.charAt(0).toUpperCase() + word.slice(1))
    .join(" ");
}

/** Renders ManualOverrideResponseDTO.change_facts verbatim -- old -> new, one row per applied
 * change (docs/specs/manual-overrides.md's frontend UX decision). No re-derived summary. */
export function OverrideChangeFacts({ facts }: { facts: OverrideChangeFactDTO[] }) {
  return (
    <Table caption="Changes applied by this override">
      <Thead>
        <Tr>
          <Th>Change</Th>
          <Th>Entity</Th>
          <Th>Old value</Th>
          <Th>New value</Th>
        </Tr>
      </Thead>
      <Tbody>
        {facts.map((fact, index) => (
          <Tr key={`${fact.entity_type}-${fact.entity_id}-${index}`}>
            <Td>{changeCodeLabel(fact.change_code)}</Td>
            <Td className="font-mono text-xs">
              {fact.entity_type}:{fact.entity_id}
            </Td>
            <Td className="font-mono text-xs">{fact.old_value}</Td>
            <Td className="font-mono text-xs">{fact.new_value ?? "excluded"}</Td>
          </Tr>
        ))}
      </Tbody>
    </Table>
  );
}
