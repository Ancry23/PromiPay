import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import JobDetailsModal from "./JobDetailsModal";

const apiMocks = vi.hoisted(() => ({ post: vi.fn(), delete: vi.fn(), patch: vi.fn() }));

vi.mock("../api/axios", () => ({
  default: apiMocks,
  apiErrorMessage: () => "Operazione non riuscita.",
}));

const job = {
  id: 7,
  payer_name: "Bar Centrale",
  total: "150.00",
  amount_paid: "0.00",
  amount_due: "150.00",
  payments: [],
  expenses: [],
  attachments: [],
  invoices: [],
  expenses_total: "0.00",
  expenses_to_reimburse: "0.00",
};

describe("JobDetailsModal", () => {
  it("records a partial payment with its kind and note", async () => {
    apiMocks.post.mockResolvedValueOnce({ data: { id: 1 } });
    const onChanged = vi.fn().mockResolvedValue(undefined);
    const user = userEvent.setup();

    render(<JobDetailsModal job={job} onClose={vi.fn()} onChanged={onChanged} />);

    await user.selectOptions(screen.getByLabelText("Tipo"), "advance");
    await user.clear(screen.getByLabelText("Importo"));
    await user.type(screen.getByLabelText("Importo"), "50");
    await user.type(screen.getByLabelText("Nota (opzionale)"), "Primo acconto");
    await user.click(screen.getByRole("button", { name: "Registra pagamento" }));

    expect(apiMocks.post).toHaveBeenCalledWith(
      "payments/",
      expect.objectContaining({ job: 7, amount: "50", kind: "advance", note: "Primo acconto" })
    );
    expect(onChanged).toHaveBeenCalledWith("Pagamento registrato.");
  });
});
