import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import JobForm from "./JobForm";

const apiMocks = vi.hoisted(() => ({ post: vi.fn() }));

vi.mock("../api/axios", () => ({
  default: { post: apiMocks.post },
  apiErrorMessage: () => "Salvataggio non riuscito.",
}));

describe("JobForm", () => {
  it("saves a quick job with only payer and expected amount", async () => {
    apiMocks.post.mockResolvedValueOnce({ data: { id: 42 } });
    const onSaved = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();

    render(<JobForm agencies={[]} clients={[]} campaigns={[]} onSaved={onSaved} onCancel={vi.fn()} />);

    await user.type(screen.getByLabelText("Committente"), "Bar Centrale");
    await user.type(screen.getByLabelText("Quanto deve pagare (importo netto atteso)"), "150");
    await user.click(screen.getByRole("button", { name: "Crea lavoro" }));

    expect(apiMocks.post).toHaveBeenCalledWith(
      "jobs/",
      expect.objectContaining({
        agency_id: null,
        client_name: "Bar Centrale",
        expected_amount: "150",
        due_date: null,
        contract_type: "unspecified",
      })
    );
    expect(onSaved).toHaveBeenCalledWith({ id: 42 }, { created: true, detailed: false });
  });
});
