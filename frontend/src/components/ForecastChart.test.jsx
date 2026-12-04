import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import ForecastChart from "./ForecastChart";

const apiMocks = vi.hoisted(() => ({ get: vi.fn() }));

vi.mock("../api/axios", () => ({
  default: apiMocks,
}));

const forecast = {
  scheduled_total: "450.00",
  unscheduled_total: "75.00",
  unscheduled_count: 1,
  overdue_total: "50.00",
  beyond_total: "0.00",
  contracts: [
    { key: "fixed", label: "Determinato" },
    { key: "occasional", label: "Occasionale" },
  ],
  totals_by_contract: { fixed: "300.00", occasional: "150.00" },
  buckets: [
    { month: "2026-12", label: "Dic 26", total: "450.00", by_contract: { fixed: "300.00", occasional: "150.00" } },
  ],
};

describe("ForecastChart", () => {
  it("shows scheduled, unscheduled and overdue amounts, then reloads for 12 months", async () => {
    apiMocks.get.mockResolvedValue({ data: forecast });
    const user = userEvent.setup();

    render(<ForecastChart />);

    expect(await screen.findByText("Previsto nei prossimi 6 mesi")).toBeInTheDocument();
    expect(screen.getByText("Da pianificare (senza scadenza)")).toBeInTheDocument();
    expect(screen.getByText("Gia in ritardo")).toBeInTheDocument();
    expect(screen.getAllByText("Determinato").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Occasionale").length).toBeGreaterThan(0);

    await user.click(screen.getByRole("button", { name: "12 mesi" }));
    expect(apiMocks.get).toHaveBeenLastCalledWith("jobs/forecast/", { params: { months: 12 } });
  });
});
