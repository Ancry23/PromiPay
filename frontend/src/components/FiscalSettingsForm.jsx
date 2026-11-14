import { useEffect, useState } from "react";
import api, { apiErrorMessage } from "../api/axios";

const empty = { occasional_withholding_rate: "", other_tax_rate: "", occasional_threshold: "", tax_regime: "", notes: "" };

export default function FiscalSettingsForm({ onSaved }) {
  const [values, setValues] = useState(empty);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    api
      .get("fiscal/settings/")
      .then((response) => {
        if (!active) return;
        const data = response.data;
        setValues(Object.fromEntries(Object.keys(empty).map((key) => [key, data[key] ?? ""])));
      })
      .catch((err) => console.error("Errore impostazioni fiscali:", err));
    return () => {
      active = false;
    };
  }, []);

  const setField = (key, value) => setValues((current) => ({ ...current, [key]: value }));
  const orNull = (value) => (value === "" ? null : value);

  const save = async (event) => {
    event.preventDefault();
    try {
      setSaving(true);
      setError("");
      await api.put("fiscal/settings/", {
        occasional_withholding_rate: orNull(values.occasional_withholding_rate),
        other_tax_rate: orNull(values.other_tax_rate),
        occasional_threshold: orNull(values.occasional_threshold),
        tax_regime: values.tax_regime.trim(),
        notes: values.notes.trim(),
      });
      await onSaved();
    } catch (err) {
      setError(apiErrorMessage(err, "Salvataggio non riuscito."));
    } finally {
      setSaving(false);
    }
  };

  return (
    <form className="form-grid two-columns" onSubmit={save}>
      <label className="field">
        <span>Ritenuta sulle prestazioni occasionali (%)</span>
        <input
          type="number"
          min="0"
          max="99"
          step="0.01"
          value={values.occasional_withholding_rate}
          placeholder="Predefinita: 20"
          onChange={(event) => setField("occasional_withholding_rate", event.target.value)}
        />
      </label>
      <label className="field">
        <span>Trattenute stimate sugli altri contratti (%)</span>
        <input
          type="number"
          min="0"
          max="99"
          step="0.01"
          value={values.other_tax_rate}
          placeholder="Vuoto: nessuna stima"
          onChange={(event) => setField("other_tax_rate", event.target.value)}
        />
      </label>
      <label className="field">
        <span>Soglia annua prestazioni occasionali (EUR)</span>
        <input
          type="number"
          min="1"
          step="0.01"
          value={values.occasional_threshold}
          placeholder="Predefinita: 5000"
          onChange={(event) => setField("occasional_threshold", event.target.value)}
        />
      </label>
      <label className="field">
        <span>Regime fiscale (promemoria per te)</span>
        <input type="text" value={values.tax_regime} maxLength={120} onChange={(event) => setField("tax_regime", event.target.value)} />
      </label>
      <label className="field full-width">
        <span>Note per il commercialista</span>
        <textarea rows={2} value={values.notes} onChange={(event) => setField("notes", event.target.value)} />
      </label>
      {error ? <p className="error-text compact full-width">{error}</p> : null}
      <div className="actions-row full-width">
        <button className="primary-button" type="submit" disabled={saving}>
          {saving ? "Salvataggio..." : "Salva impostazioni"}
        </button>
      </div>
    </form>
  );
}
