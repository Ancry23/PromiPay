export const emptyFilters = {
  status: "",
  contract_type: "",
  agency: "",
  payer: "",
  search: "",
  first_from: "",
  first_to: "",
  due_from: "",
  due_to: "",
  has_due_date: "",
  amount_min: "",
  amount_max: "",
};

export function filtersFromParams(params) {
  const filters = { ...emptyFilters };
  for (const key of Object.keys(emptyFilters)) {
    const value = params[key];
    if (value !== undefined && value !== null && value !== "") filters[key] = String(value);
  }
  return filters;
}

export function activeParams(filters) {
  return Object.fromEntries(Object.entries(filters).filter(([, value]) => value !== ""));
}

export function sameParams(a, b) {
  const left = activeParams(filtersFromParams(a));
  const right = activeParams(filtersFromParams(b));
  const keys = new Set([...Object.keys(left), ...Object.keys(right)]);
  return [...keys].every((key) => left[key] === right[key]);
}
