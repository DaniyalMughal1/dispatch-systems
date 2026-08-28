"use client";

import { useState } from "react";

import { Button } from "@/components/ui/Button";
import { FileDropzone } from "@/components/ui/FileDropzone";
import { Spinner } from "@/components/ui/Spinner";
import {
  OPTIONAL_CSV_SLOTS,
  REQUIRED_CSV_SLOTS,
  type CsvFileSelection,
  type CsvSlot,
} from "@/lib/api/imports";

const SLOT_LABELS: Record<CsvSlot, string> = {
  metadata: "metadata.csv",
  trips: "trips.csv",
  vehicles: "vehicles.csv",
  drivers: "drivers.csv",
  pairings: "pairings.csv",
  vehicle_type_compatibility: "vehicle_type_compatibility.csv",
};

/** Six labeled drop slots; the slot an operator drops a file into determines its multipart field
 * name, not the file's own on-disk name (docs/specs/frontend.md section 8). Import is disabled
 * until all 5 required slots are filled. */
export function ImportPanel({
  onImport,
  isLoading,
}: {
  onImport: (files: CsvFileSelection) => void;
  isLoading: boolean;
}) {
  const [files, setFiles] = useState<CsvFileSelection>({});

  const allRequiredFilled = REQUIRED_CSV_SLOTS.every((slot) => files[slot] != null);

  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {REQUIRED_CSV_SLOTS.map((slot) => (
          <FileDropzone
            key={slot}
            label={SLOT_LABELS[slot]}
            required
            file={files[slot] ?? null}
            onChange={(file) => setFiles((prev) => ({ ...prev, [slot]: file ?? undefined }))}
          />
        ))}
        {OPTIONAL_CSV_SLOTS.map((slot) => (
          <FileDropzone
            key={slot}
            label={SLOT_LABELS[slot]}
            required={false}
            file={files[slot] ?? null}
            onChange={(file) => setFiles((prev) => ({ ...prev, [slot]: file ?? undefined }))}
          />
        ))}
      </div>
      <Button
        type="button"
        disabled={!allRequiredFilled || isLoading}
        onClick={() => onImport(files)}
        className="self-start"
      >
        {isLoading ? <Spinner /> : null}
        Import
      </Button>
    </div>
  );
}
