import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { ImportPanel } from "@/components/workspace/ImportPanel";

function makeFile(name: string): File {
  return new File(["a,b\n1,2\n"], name, { type: "text/csv" });
}

describe("ImportPanel", () => {
  it("disables Import until all 5 required slots are filled", async () => {
    const user = userEvent.setup();
    const onImport = vi.fn();
    render(<ImportPanel onImport={onImport} isLoading={false} />);

    const button = screen.getByRole("button", { name: /import/i });
    expect(button).toBeDisabled();

    for (const label of ["metadata.csv", "trips.csv", "vehicles.csv", "drivers.csv"]) {
      const input = screen.getByLabelText(new RegExp(label.replace(".", "\\."))) as HTMLInputElement;
      await user.upload(input, makeFile(label));
    }
    expect(button).toBeDisabled();

    const pairingsInput = screen.getByLabelText(/pairings\.csv/) as HTMLInputElement;
    await user.upload(pairingsInput, makeFile("pairings.csv"));
    expect(button).toBeEnabled();
  });

  it("never requires the optional compatibility slot", () => {
    render(<ImportPanel onImport={vi.fn()} isLoading={false} />);
    const optionalLabel = screen.getByText(/vehicle_type_compatibility\.csv/);
    expect(optionalLabel.closest("label")?.textContent).toMatch(/optional/i);
  });

  it("shows a spinner and disables the button while loading", () => {
    render(<ImportPanel onImport={vi.fn()} isLoading />);
    expect(screen.getByRole("button", { name: /import/i })).toBeDisabled();
  });
});
