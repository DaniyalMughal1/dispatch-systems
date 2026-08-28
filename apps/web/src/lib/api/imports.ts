import { apiRequest } from "./client";
import type { components } from "./types";

export type CsvImportResponseDTO = components["schemas"]["CsvImportResponseDTO"];

/** The connector's fixed multipart field names (docs/specs/csv-import.md section 2) -- the slot
 * an operator drops a file into determines this key, never the file's own on-disk name. */
export const REQUIRED_CSV_SLOTS = ["metadata", "trips", "vehicles", "drivers", "pairings"] as const;
export const OPTIONAL_CSV_SLOTS = ["vehicle_type_compatibility"] as const;
export type CsvSlot = (typeof REQUIRED_CSV_SLOTS)[number] | (typeof OPTIONAL_CSV_SLOTS)[number];

export type CsvFileSelection = Partial<Record<CsvSlot, File>>;

export function importCsvBundle(files: CsvFileSelection): Promise<CsvImportResponseDTO> {
  const formData = new FormData();
  for (const [slot, file] of Object.entries(files)) {
    if (file) {
      formData.append(slot, file);
    }
  }
  return apiRequest<CsvImportResponseDTO>("/v1/imports/csv", { method: "POST", body: formData });
}
