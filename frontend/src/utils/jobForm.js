export const emptyForm = {
  agency_id: "",
  client_name: "",
  expected_amount: "",
  due_date: "",
  mark_paid: false,
  notes: "",
  // Detailed mode
  first_day: "",
  work_days: "",
  daily_pay: "",
  payment_months: "",
  contract_type: "unspecified",
  amount_type: "unspecified",
  gross_amount: "",
  withholding_amount: "",
  end_client_id: "",
  campaign_id: "",
  location: "",
};

const DETAIL_FIELDS = [
  "first_day", "work_days", "daily_pay", "payment_months", "gross_amount",
  "withholding_amount", "end_client_id", "campaign_id", "location",
];

export function formFromJob(job) {
  if (!job) return emptyForm;
  const text = (value) => (value === null || value === undefined ? "" : String(value));
  return {
    agency_id: text(job.agency?.id),
    client_name: job.client_name ?? "",
    expected_amount: text(job.expected_amount),
    // When the due date comes from "N months after the work", show the rule rather than the date.
    due_date: job.payment_months ? "" : text(job.due_date),
    mark_paid: false,
    notes: job.notes ?? "",
    first_day: text(job.first_day),
    work_days: text(job.work_days),
    daily_pay: text(job.daily_pay),
    payment_months: text(job.payment_months),
    contract_type: job.contract_type ?? "unspecified",
    amount_type: job.amount_type ?? "unspecified",
    gross_amount: text(job.gross_amount),
    withholding_amount: text(job.withholding_amount),
    end_client_id: text(job.end_client?.id),
    campaign_id: text(job.campaign?.id),
    location: job.location ?? "",
  };
}

export function hasDetails(form) {
  return (
    DETAIL_FIELDS.some((key) => form[key] !== "") ||
    form.contract_type !== "unspecified" ||
    form.amount_type !== "unspecified"
  );
}

const orNull = (value) => (value === "" ? null : value);
const numberOrNull = (value) => (value === "" ? null : Number(value));

export function buildPayload(form) {
  const usesMonths = form.payment_months !== "" && form.first_day !== "";
  return {
    agency_id: numberOrNull(form.agency_id),
    client_name: form.agency_id ? "" : form.client_name.trim(),
    expected_amount: orNull(form.expected_amount),
    notes: form.notes.trim(),
    mark_paid: form.mark_paid,
    first_day: orNull(form.first_day),
    work_days: numberOrNull(form.work_days),
    daily_pay: orNull(form.daily_pay),
    contract_type: form.contract_type,
    amount_type: form.amount_type,
    gross_amount: orNull(form.gross_amount),
    withholding_amount: orNull(form.withholding_amount),
    end_client_id: numberOrNull(form.end_client_id),
    campaign_id: numberOrNull(form.campaign_id),
    location: form.location.trim(),
    // Either the "N months after the work" rule or a date typed by hand (or nothing: to be scheduled).
    payment_months: usesMonths ? Number(form.payment_months) : null,
    due_date: usesMonths ? null : orNull(form.due_date),
  };
}
