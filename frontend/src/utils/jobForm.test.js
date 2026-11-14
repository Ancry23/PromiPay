import { describe, expect, it } from "vitest";
import { buildPayload, emptyForm, formFromJob, hasDetails } from "./jobForm";

describe("buildPayload", () => {
  it("quick mode sends only what was typed, with nulls for the rest", () => {
    const payload = buildPayload({ ...emptyForm, client_name: " Bar Centrale ", expected_amount: "150", notes: " serata " });
    expect(payload).toMatchObject({
      agency_id: null,
      client_name: "Bar Centrale",
      expected_amount: "150",
      notes: "serata",
      due_date: null,
      payment_months: null,
      first_day: null,
      work_days: null,
      contract_type: "unspecified",
      amount_type: "unspecified",
    });
  });

  it("drops the hand-written payer when an agency is selected", () => {
    const payload = buildPayload({ ...emptyForm, agency_id: "3", client_name: "ignorato" });
    expect(payload.agency_id).toBe(3);
    expect(payload.client_name).toBe("");
  });

  it("uses the months rule only when the work date is known", () => {
    const withDate = buildPayload({ ...emptyForm, first_day: "2026-03-01", payment_months: "2", due_date: "2026-09-09" });
    expect(withDate).toMatchObject({ payment_months: 2, due_date: null });

    const withoutDate = buildPayload({ ...emptyForm, payment_months: "2", due_date: "2026-09-09" });
    expect(withoutDate).toMatchObject({ payment_months: null, due_date: "2026-09-09" });
  });
});

describe("formFromJob", () => {
  it("round-trips a detailed job and opens the detailed section", () => {
    const form = formFromJob({
      agency: { id: 2, name: "A" },
      client_name: "",
      expected_amount: "300.00",
      due_date: "2026-05-01",
      payment_months: 1,
      first_day: "2026-04-01",
      work_days: 3,
      daily_pay: "100.00",
      contract_type: "occasional",
      amount_type: "net",
      notes: null,
    });
    expect(form.agency_id).toBe("2");
    // Due date is derived from the rule, so the date field stays empty.
    expect(form.due_date).toBe("");
    expect(form.notes).toBe("");
    expect(hasDetails(form)).toBe(true);
  });

  it("treats a quick job as not detailed", () => {
    expect(hasDetails(formFromJob({ client_name: "X", expected_amount: "10.00", contract_type: "unspecified", amount_type: "unspecified" }))).toBe(false);
    expect(hasDetails(emptyForm)).toBe(false);
  });
});
