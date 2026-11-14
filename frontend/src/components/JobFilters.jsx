import { useState } from "react";
import api, { apiErrorMessage } from "../api/axios";
import { contractOptions, jobStatusOptions } from "../utils/constants";
import { activeParams, emptyFilters, filtersFromParams, sameParams } from "../utils/jobFilters";

const ADVANCED_KEYS = ["first_from", "first_to", "due_from", "due_to", "has_due_date", "amount_min", "amount_max", "payer"];


export default function JobFilters({ filters, onChange, agencies, savedFilters, onSavedFiltersChange }) {
  const [expanded, setExpanded] = useState(false);
  // Always show the advanced filters when one of them is in use (e.g. after applying a saved view).
  const advanced = expanded || ADVANCED_KEYS.some((key) => filters[key] !== "");
  const [naming, setNaming] = useState(false);
  const [name, setName] = useState("");
  const [error, setError] = useState("");
  const current = activeParams(filters);
  const hasFilters = Object.keys(current).length > 0;

  const setField = (key, value) => onChange({ ...filters, [key]: value });

  const run = async (request) => {
    try {
      setError("");
      await request();
      await onSavedFiltersChange();
    } catch (err) {
      setError(apiErrorMessage(err, "Operazione non riuscita."));
    }
  };

  const saveView = async (event) => {
    event.preventDefault();
    if (!name.trim()) return;
    await run(() => api.post("saved-filters/", { name: name.trim(), params: current }));
    setName("");
    setNaming(false);
  };

  return (
    <div className="filters">
      <div className="saved-views" aria-label="Viste salvate">
        <span className="stat-label">Viste</span>
        <button
          type="button"
          className={!hasFilters ? "filter-chip active" : "filter-chip"}
          onClick={() => onChange(emptyFilters)}
        >
          Tutti i lavori
        </button>
        {savedFilters.map((saved) => {
          const selected = hasFilters && sameParams(saved.params, current);
          return (
            <span key={saved.id} className={selected ? "view-chip active" : "view-chip"}>
              <button type="button" className="view-chip-main" onClick={() => onChange(filtersFromParams(saved.params))}>
                {saved.name}
              </button>
              <button
                type="button"
                className="view-chip-icon"
                title={saved.is_default ? "Vista predefinita: clicca per toglierla" : "Imposta come vista predefinita"}
                aria-label={saved.is_default ? `Togli ${saved.name} come predefinita` : `Imposta ${saved.name} come predefinita`}
                aria-pressed={saved.is_default}
                onClick={() => run(() => api.patch(`saved-filters/${saved.id}/`, { is_default: !saved.is_default }))}
              >
                {saved.is_default ? "★" : "☆"}
              </button>
              <button
                type="button"
                className="view-chip-icon"
                title="Elimina vista"
                aria-label={`Elimina la vista ${saved.name}`}
                onClick={() => run(() => api.delete(`saved-filters/${saved.id}/`))}
              >
                &times;
              </button>
            </span>
          );
        })}
        {naming ? (
          <form className="inline-form" onSubmit={saveView}>
            <input
              type="text"
              value={name}
              maxLength={80}
              autoFocus
              placeholder="Nome della vista"
              aria-label="Nome della vista"
              onChange={(event) => setName(event.target.value)}
            />
            <button className="primary-button" type="submit" disabled={!name.trim()}>
              Salva
            </button>
            <button className="secondary-button" type="button" onClick={() => setNaming(false)}>
              Annulla
            </button>
          </form>
        ) : hasFilters ? (
          <button className="link-text" type="button" onClick={() => setNaming(true)}>
            Salva questi filtri come vista
          </button>
        ) : null}
      </div>
      {error ? <p className="error-text compact">{error}</p> : null}

      <div className="filters-bar four">
        <label className="field">
          <span>Stato</span>
          <select value={filters.status} onChange={(event) => setField("status", event.target.value)}>
            {jobStatusOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Contratto</span>
          <select value={filters.contract_type} onChange={(event) => setField("contract_type", event.target.value)}>
            <option value="">Tutti i contratti</option>
            {contractOptions.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Agenzia</span>
          <select value={filters.agency} onChange={(event) => setField("agency", event.target.value)}>
            <option value="">Tutte le agenzie</option>
            {agencies.map((agency) => (
              <option key={agency.id} value={agency.id}>
                {agency.name}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Cerca</span>
          <input
            type="search"
            value={filters.search}
            placeholder="Committente, nota, campagna..."
            onChange={(event) => setField("search", event.target.value)}
          />
        </label>
      </div>

      <button className="link-text" type="button" aria-expanded={advanced} onClick={() => setExpanded(!advanced)}>
        {advanced ? "Nascondi i filtri avanzati" : "Altri filtri (periodo, scadenza, importo)"}
      </button>

      {advanced ? (
        <div className="filters-bar four">
          <label className="field">
            <span>Lavoro dal</span>
            <input type="date" value={filters.first_from} onChange={(event) => setField("first_from", event.target.value)} />
          </label>
          <label className="field">
            <span>Lavoro al</span>
            <input type="date" value={filters.first_to} onChange={(event) => setField("first_to", event.target.value)} />
          </label>
          <label className="field">
            <span>Scadenza dal</span>
            <input type="date" value={filters.due_from} onChange={(event) => setField("due_from", event.target.value)} />
          </label>
          <label className="field">
            <span>Scadenza al</span>
            <input type="date" value={filters.due_to} onChange={(event) => setField("due_to", event.target.value)} />
          </label>
          <label className="field">
            <span>Scadenza</span>
            <select value={filters.has_due_date} onChange={(event) => setField("has_due_date", event.target.value)}>
              <option value="">Con o senza</option>
              <option value="true">Solo con scadenza</option>
              <option value="false">Solo senza scadenza</option>
            </select>
          </label>
          <label className="field">
            <span>Importo minimo</span>
            <input type="number" min="0" step="0.01" value={filters.amount_min} onChange={(event) => setField("amount_min", event.target.value)} />
          </label>
          <label className="field">
            <span>Importo massimo</span>
            <input type="number" min="0" step="0.01" value={filters.amount_max} onChange={(event) => setField("amount_max", event.target.value)} />
          </label>
          <label className="field">
            <span>Committente (nome)</span>
            <input type="text" value={filters.payer} placeholder="Agenzia o scritto a mano" onChange={(event) => setField("payer", event.target.value)} />
          </label>
        </div>
      ) : null}
    </div>
  );
}
