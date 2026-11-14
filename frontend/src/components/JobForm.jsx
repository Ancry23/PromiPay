import { useState } from "react";
import api, { apiErrorMessage } from "../api/axios";
import { amountTypeOptions, contractOptions } from "../utils/constants";
import { formatCurrency } from "../utils/formatters";
import { buildPayload, emptyForm, formFromJob, hasDetails } from "../utils/jobForm";


export default function JobForm({ job, agencies, clients, campaigns, onSaved, onCancel }) {
  const [form, setForm] = useState(() => formFromJob(job));
  const [detailed, setDetailed] = useState(() => hasDetails(formFromJob(job)));
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const isEditing = Boolean(job);

  const setField = (key, value) => setForm((current) => ({ ...current, [key]: value }));

  const computed =
    form.expected_amount === "" && form.work_days !== "" && form.daily_pay !== ""
      ? Number(form.work_days) * Number(form.daily_pay)
      : null;

  const handleSubmit = async (event) => {
    event.preventDefault();
    try {
      setSaving(true);
      setError("");
      const payload = buildPayload(form);
      const response = isEditing
        ? await api.put(`jobs/${job.id}/`, payload)
        : await api.post("jobs/", payload);
      if (!isEditing) {
        setForm(emptyForm);
      }
      await onSaved(response.data, { created: !isEditing, detailed });
    } catch (err) {
      console.error("Errore salvataggio lavoro:", err);
      setError(apiErrorMessage(err, "Salvataggio non riuscito. Controlla i dati inseriti."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="form-grid two-columns" onSubmit={handleSubmit}>
      <label className="field">
        <span>Chi deve pagare</span>
        <select value={form.agency_id} onChange={(event) => setField("agency_id", event.target.value)}>
          <option value="">Non in rubrica (scrivo il nome)</option>
          {agencies.map((agency) => (
            <option key={agency.id} value={agency.id}>
              {agency.name}
            </option>
          ))}
        </select>
      </label>

      {form.agency_id === "" ? (
        <label className="field">
          <span>Committente</span>
          <input
            type="text"
            value={form.client_name}
            maxLength={200}
            placeholder="Es. Bar Centrale (facoltativo)"
            onChange={(event) => setField("client_name", event.target.value)}
          />
        </label>
      ) : (
        <div className="field">
          <span>Committente</span>
          <p className="muted compact-line field-static">Agenzia selezionata dalla rubrica.</p>
        </div>
      )}

      <label className="field">
        <span>Quanto deve pagare (importo netto atteso)</span>
        <input
          type="number"
          min="0"
          step="0.01"
          value={form.expected_amount}
          placeholder={computed !== null ? `Calcolato: ${formatCurrency(computed)}` : "0.00"}
          onChange={(event) => setField("expected_amount", event.target.value)}
        />
      </label>

      <label className="field">
        <span>Scadenza del pagamento</span>
        <input
          type="date"
          value={form.due_date}
          disabled={form.payment_months !== "" && form.first_day !== ""}
          onChange={(event) => setField("due_date", event.target.value)}
        />
        <small className="muted">Lascia vuoto se non la conosci: il lavoro resta &laquo;da pianificare&raquo;.</small>
      </label>

      <label className="field full-width">
        <span>Nota</span>
        <textarea
          rows={2}
          value={form.notes}
          placeholder="Facoltativa"
          onChange={(event) => setField("notes", event.target.value)}
        />
      </label>

      {!job?.paid ? (
        <label className="field checkbox-field full-width">
          <input
            type="checkbox"
            checked={form.mark_paid}
            onChange={(event) => setField("mark_paid", event.target.checked)}
          />
          <span>Gia pagato (registra il saldo dell'importo residuo)</span>
        </label>
      ) : (
        <p className="muted compact-line full-width">
          Lavoro saldato. Per riaprirlo elimina un pagamento da &laquo;Dettagli&raquo;.
        </p>
      )}

      <div className="full-width">
        <button
          className="link-text"
          type="button"
          aria-expanded={detailed}
          onClick={() => setDetailed((current) => !current)}
        >
          {detailed ? "Nascondi i dettagli" : "Aggiungi dettagli (giorni, tariffa, contratto, dati fiscali...)"}
        </button>
      </div>

      {detailed ? (
        <>
          <label className="field">
            <span>Data del lavoro</span>
            <input type="date" value={form.first_day} onChange={(event) => setField("first_day", event.target.value)} />
          </label>
          <label className="field">
            <span>Scadenza: mesi dopo il lavoro</span>
            <input
              type="number"
              min="1"
              value={form.payment_months}
              placeholder="In alternativa alla data"
              onChange={(event) => setField("payment_months", event.target.value)}
            />
            {form.payment_months !== "" && form.first_day === "" ? (
              <small className="muted">Serve anche la data del lavoro per calcolare la scadenza.</small>
            ) : null}
          </label>

          <label className="field">
            <span>Giorni lavorati</span>
            <input type="number" min="1" value={form.work_days} onChange={(event) => setField("work_days", event.target.value)} />
          </label>
          <label className="field">
            <span>Tariffa giornaliera</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={form.daily_pay}
              onChange={(event) => setField("daily_pay", event.target.value)}
            />
            <small className="muted">Se lasci vuoto l'importo, viene calcolato come giorni &times; tariffa.</small>
          </label>

          <label className="field">
            <span>Tipo di contratto</span>
            <select value={form.contract_type} onChange={(event) => setField("contract_type", event.target.value)}>
              {contractOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>L'importo indicato e</span>
            <select value={form.amount_type} onChange={(event) => setField("amount_type", event.target.value)}>
              {amountTypeOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>

          <label className="field">
            <span>Lordo (facoltativo)</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={form.gross_amount}
              onChange={(event) => setField("gross_amount", event.target.value)}
            />
          </label>
          <label className="field">
            <span>Ritenuta (facoltativa)</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={form.withholding_amount}
              onChange={(event) => setField("withholding_amount", event.target.value)}
            />
          </label>

          <label className="field">
            <span>Cliente finale</span>
            <select value={form.end_client_id} onChange={(event) => setField("end_client_id", event.target.value)}>
              <option value="">Nessuno</option>
              {clients.map((client) => (
                <option key={client.id} value={client.id}>
                  {client.name}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Campagna o evento</span>
            <select value={form.campaign_id} onChange={(event) => setField("campaign_id", event.target.value)}>
              <option value="">Nessuna</option>
              {campaigns.map((campaign) => (
                <option key={campaign.id} value={campaign.id}>
                  {campaign.name}
                </option>
              ))}
            </select>
          </label>

          <label className="field full-width">
            <span>Localita</span>
            <input type="text" value={form.location} maxLength={200} onChange={(event) => setField("location", event.target.value)} />
          </label>

          <p className="muted compact-line full-width">
            Spese, rimborsi e documenti si aggiungono da &laquo;Dettagli&raquo;
            {isEditing ? "." : ": si apre da solo dopo il salvataggio."}
          </p>
        </>
      ) : null}

      {error ? <p className="error-text compact full-width">{error}</p> : null}

      <div className="actions-row full-width">
        <button className="primary-button" type="submit" disabled={saving}>
          {saving ? "Salvataggio..." : isEditing ? "Aggiorna lavoro" : "Crea lavoro"}
        </button>
        {isEditing ? (
          <button className="secondary-button" type="button" onClick={onCancel} disabled={saving}>
            Annulla
          </button>
        ) : null}
      </div>
    </form>
  );
}
