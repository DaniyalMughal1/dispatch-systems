"use client";

import { useId, type ChangeEvent, type DragEvent } from "react";

/** A real <input type="file"> is always present and keyboard/screen-reader reachable -- drag and
 * drop is an enhancement, never the only way in (docs/specs/frontend.md section 15). */
export function FileDropzone({
  label,
  required,
  file,
  onChange,
}: {
  label: string;
  required: boolean;
  file: File | null;
  onChange: (file: File | null) => void;
}) {
  const inputId = useId();

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    onChange(event.target.files?.[0] ?? null);
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault();
    const dropped = event.dataTransfer.files?.[0];
    if (dropped) {
      onChange(dropped);
    }
  }

  return (
    <div
      onDragOver={(event) => event.preventDefault()}
      onDrop={handleDrop}
      className="flex flex-col gap-1 rounded-md border border-dashed border-ink-300 p-3"
    >
      <label htmlFor={inputId} className="flex items-center justify-between text-sm font-medium text-ink-900">
        <span>
          {label} {required ? <span aria-hidden="true" className="text-danger-700">*</span> : null}
          {required ? <span className="sr-only"> (required)</span> : <span className="text-ink-500"> (optional)</span>}
        </span>
        {file ? <span className="text-xs text-ok-700">{file.name}</span> : null}
      </label>
      <input
        id={inputId}
        type="file"
        accept=".csv,text/csv"
        onChange={handleInputChange}
        className="text-xs text-ink-500 file:mr-2 file:rounded file:border-0 file:bg-ink-100 file:px-2 file:py-1"
      />
    </div>
  );
}
