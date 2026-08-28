import { Alert } from "@/components/ui/Alert";
import { Table, Tbody, Td, Th, Thead, Tr } from "@/components/ui/Table";
import type { CsvImportResponseDTO } from "@/lib/api/imports";

/** No partial-success state is ever rendered: every row/import error is shown, matching
 * CsvImportResult's own all-or-nothing contract exactly (docs/specs/frontend.md section 8). */
export function ImportErrorTable({ result }: { result: CsvImportResponseDTO }) {
  return (
    <div className="flex flex-col gap-3">
      <Alert tone="danger" title="Import failed">
        This CSV bundle could not be imported. Fix the issues below and try again.
      </Alert>
      {result.import_errors.length > 0 ? (
        <Table caption="Import-level errors">
          <Thead>
            <Tr>
              <Th>File</Th>
              <Th>Code</Th>
              <Th>Message</Th>
            </Tr>
          </Thead>
          <Tbody>
            {result.import_errors.map((error, index) => (
              <Tr key={index}>
                <Td>{error.source_file}</Td>
                <Td className="font-mono text-xs">{error.error_code}</Td>
                <Td>{error.message}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      ) : null}
      {result.row_errors.length > 0 ? (
        <Table caption="Row-level errors">
          <Thead>
            <Tr>
              <Th>File</Th>
              <Th>Row</Th>
              <Th>Source ID</Th>
              <Th>Field</Th>
              <Th>Code</Th>
              <Th>Message</Th>
            </Tr>
          </Thead>
          <Tbody>
            {result.row_errors.map((error, index) => (
              <Tr key={index}>
                <Td>{error.source_file}</Td>
                <Td>{error.source_row_number}</Td>
                <Td className="font-mono text-xs">{error.source_entity_id ?? "—"}</Td>
                <Td>{error.field ?? "—"}</Td>
                <Td className="font-mono text-xs">{error.error_code}</Td>
                <Td>{error.message}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      ) : null}
    </div>
  );
}
