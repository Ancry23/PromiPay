export const contractOptions = [
  { value: "unspecified", label: "Non specificato" },
  { value: "fixed", label: "Determinato" },
  { value: "occasional", label: "Occasionale" },
  { value: "other", label: "Altro" },
];

export const amountTypeOptions = [
  { value: "unspecified", label: "Non specificato" },
  { value: "net", label: "Netto" },
  { value: "gross", label: "Lordo" },
];

export const jobStatusOptions = [
  { value: "", label: "Tutti gli stati" },
  { value: "open", label: "Aperti" },
  { value: "partial", label: "Parzialmente pagati" },
  { value: "overdue", label: "In ritardo" },
  { value: "due_soon", label: "In scadenza (7 giorni)" },
  { value: "paid", label: "Pagati" },
];

export const paymentKindOptions = [
  { value: "payment", label: "Pagamento" },
  { value: "advance", label: "Acconto" },
  { value: "balance", label: "Saldo" },
];

export const invoiceStatusOptions = [
  { value: "draft", label: "Bozza", tone: "neutral" },
  { value: "issued", label: "Emessa", tone: "neutral" },
  { value: "sent", label: "Inviata", tone: "warning" },
  { value: "overdue", label: "Scaduta", tone: "danger" },
  { value: "paid", label: "Saldata", tone: "success" },
];

export const invoiceKindOptions = [
  { value: "invoice", label: "Fattura" },
  { value: "receipt", label: "Ricevuta" },
];

export function labelOf(options, value) {
  return options.find((option) => option.value === value)?.label ?? value ?? "-";
}

// Fixed colour per contract type (colour follows the entity, never its rank in the chart).
// Validated for colour-vision deficiencies; identity is also carried by legend, tooltip and table.
export const contractColors = {
  fixed: "#2a78d6",
  occasional: "#eb6834",
  other: "#1baf7a",
  unspecified: "#eda100",
};
