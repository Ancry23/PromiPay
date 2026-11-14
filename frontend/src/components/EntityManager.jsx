import { useState } from "react";
import api, { apiErrorMessage } from "../api/axios";

function emptyValues(fields) {
  return Object.fromEntries(fields.map((field) => [field.name, ""]));
}

function valuesFrom(item, fields) {
  return Object.fromEntries(fields.map((field) => [field.name, item[field.name] ?? ""]));
}

/**
 * Small create / edit / delete manager for a simple list (clients, campaigns...).
 * `fields`: [{ name, label, type?: "text" | "email" | "date" | "select" | "textarea", options?, required?, wide? }]
 */
export default function EntityManager({ title, subtitle, endpoint, items, fields, describe, onChanged, emptyText }) {
  const [values, setValues] = useState(() => emptyValues(fields));
  const [editingId, setEditingId] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [toDelete, setToDelete] = useState(null);

  const reset = () => {
    setValues(emptyValues(fields));
    setEditingId(null);
    setError("");
  };

  const submit = async (event) => {
    event.preventDefault();
    const payload = {};
    for (const field of fields) {
      const raw = typeof values[field.name] === "string" ? values[field.name].trim() : values[field.name];
      // Selects and dates must send null, not an empty string, when left blank.
      payload[field.name] = raw === "" && (field.type === "select" || field.type === "date") ? null : raw;
    }
    try {
      setBusy(true);
      setError("");
      if (editingId) {
        await api.put(`${endpoint}${editingId}/`, payload);
      } else {
        await api.post(endpoint, payload);
      }
      reset();
      await onChanged(editingId ? "Modifica salvata." : "Aggiunto.");
    } catch (err) {
      setError(apiErrorMessage(err, "Salvataggio non riuscito."));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    try {
      setBusy(true);
      await api.delete(`${endpoint}${toDelete.id}/`);
      if (editingId === toDelete.id) reset();
      await onChanged("Eliminato.");
    } catch (err) {
      setError(apiErrorMessage(err, "Eliminazione non riuscita."));
    } finally {
      setToDelete(null);
      setBusy(false);
    }
  };

  return (
    <section className="panel">
      <div className="section-head">
        <div>
          <h2>{title}</h2>
          {subtitle ? <p className="muted">{subtitle}</p> : null}
        </div>
        <span className="badge">{items.length} elementi</span>
      </div>

      <form className="form-grid two-columns" onSubmit={submit}>
        {fields.map((field) => (
          <label key={field.name} className={field.wide ? "field full-width" : "field"}>
            <span>{field.label}</span>
            {field.type === "select" ? (
              <select
                value={values[field.name] ?? ""}
                onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
              >
                <option value="">Nessuno</option>
                {field.options.map((option) => (
                  <option key={option.id} value={option.id}>
                    {option.name}
                  </option>
                ))}
              </select>
            ) : field.type === "textarea" ? (
              <textarea
                rows={2}
                value={values[field.name] ?? ""}
                onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
              />
            ) : (
              <input
                type={field.type ?? "text"}
                required={field.required}
                value={values[field.name] ?? ""}
                onChange={(event) => setValues({ ...values, [field.name]: event.target.value })}
              />
            )}
          </label>
        ))}
        {error ? <p className="error-text compact full-width">{error}</p> : null}
        <div className="actions-row full-width">
          <button className="primary-button" type="submit" disabled={busy}>
            {editingId ? "Salva modifiche" : "Aggiungi"}
          </button>
          {editingId ? (
            <button className="secondary-button" type="button" onClick={reset} disabled={busy}>
              Annulla
            </button>
          ) : null}
        </div>
      </form>

      {items.length === 0 ? (
        <p className="muted">{emptyText}</p>
      ) : (
        <ul className="agency-list list-spaced">
          {items.map((item) => (
            <li key={item.id} className="agency-item">
              <div>
                <strong>{item.name}</strong>
                {describe(item) ? <p className="muted compact-line">{describe(item)}</p> : null}
              </div>
              <div className="inline-actions">
                <button
                  className="ghost-button"
                  type="button"
                  onClick={() => {
                    setEditingId(item.id);
                    setValues(valuesFrom(item, fields));
                    setError("");
                  }}
                >
                  Modifica
                </button>
                <button className="danger-button" type="button" disabled={busy} onClick={() => setToDelete(item)}>
                  Elimina
                </button>
              </div>
            </li>
          ))}
        </ul>
      )}

      {toDelete ? (
        <div className="modal-backdrop" role="presentation">
          <section className="modal-card" aria-labelledby="entity-delete-title">
            <h3 id="entity-delete-title">Eliminare {toDelete.name}?</h3>
            <p className="muted">I lavori collegati restano, ma perdono questo collegamento.</p>
            <div className="actions-row">
              <button className="danger-button" type="button" onClick={remove} disabled={busy}>
                Conferma eliminazione
              </button>
              <button className="secondary-button" type="button" onClick={() => setToDelete(null)} disabled={busy}>
                Annulla
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </section>
  );
}
