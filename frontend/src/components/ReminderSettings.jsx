import { useEffect, useState } from "react";
import api, { apiErrorMessage, listResults } from "../api/axios";

const dateTime = new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short" });

export default function ReminderSettings({ hasEmail, onSaved }) {
  const [prefs, setPrefs] = useState(null);
  const [history, setHistory] = useState([]);
  const [openId, setOpenId] = useState(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    let active = true;
    Promise.all([api.get("reminders/settings/"), api.get("reminders/history/", { params: { page_size: 20 } })])
      .then(([settingsResponse, historyResponse]) => {
        if (!active) return;
        setPrefs(settingsResponse.data);
        setHistory(listResults(historyResponse.data));
      })
      .catch((err) => {
        console.error("Errore promemoria:", err);
        if (active) setError("Impossibile caricare i promemoria.");
      });
    return () => {
      active = false;
    };
  }, []);

  const setField = (key, value) => setPrefs((current) => ({ ...current, [key]: value }));

  const save = async (event) => {
    event.preventDefault();
    try {
      setSaving(true);
      setError("");
      const response = await api.put("reminders/settings/", {
        ...prefs,
        days_before: Number(prefs.days_before),
        overdue_repeat_days: Number(prefs.overdue_repeat_days),
      });
      setPrefs(response.data);
      onSaved("Promemoria aggiornati.");
    } catch (err) {
      setError(apiErrorMessage(err, "Salvataggio non riuscito."));
    } finally {
      setSaving(false);
    }
  };

  if (!prefs) {
    return (
      <section className="panel">
        <h2>Promemoria</h2>
        {error ? <p className="error-text">{error}</p> : <p className="muted">Caricamento...</p>}
      </section>
    );
  }

  return (
    <section className="panel">
      <div className="section-head">
        <div>
          <h2>Promemoria</h2>
          <p className="muted">Email automatiche sui pagamenti in scadenza e in ritardo.</p>
        </div>
        <span className={`mini-badge tone-${prefs.enabled ? "success" : "neutral"}`}>
          {prefs.enabled ? "Attivi" : "Disattivati"}
        </span>
      </div>

      {!hasEmail ? (
        <p className="error-text compact">Aggiungi un'email qui sopra: senza non possiamo inviarti i promemoria.</p>
      ) : null}

      <form className="form-grid two-columns" onSubmit={save}>
        <label className="field checkbox-field full-width">
          <input type="checkbox" checked={prefs.enabled} onChange={(event) => setField("enabled", event.target.checked)} />
          <span>Inviami i promemoria via email</span>
        </label>

        <label className="field checkbox-field">
          <input
            type="checkbox"
            checked={prefs.notify_upcoming}
            disabled={!prefs.enabled}
            onChange={(event) => setField("notify_upcoming", event.target.checked)}
          />
          <span>Avvisami prima della scadenza</span>
        </label>
        <label className="field">
          <span>Quanti giorni prima</span>
          <input
            type="number"
            min="1"
            max="60"
            value={prefs.days_before}
            disabled={!prefs.enabled || !prefs.notify_upcoming}
            onChange={(event) => setField("days_before", event.target.value)}
          />
        </label>

        <label className="field checkbox-field">
          <input
            type="checkbox"
            checked={prefs.notify_overdue}
            disabled={!prefs.enabled}
            onChange={(event) => setField("notify_overdue", event.target.checked)}
          />
          <span>Ricordami i pagamenti in ritardo</span>
        </label>
        <label className="field">
          <span>Ripeti ogni (giorni)</span>
          <input
            type="number"
            min="1"
            max="60"
            value={prefs.overdue_repeat_days}
            disabled={!prefs.enabled || !prefs.notify_overdue}
            onChange={(event) => setField("overdue_repeat_days", event.target.value)}
          />
        </label>

        {error ? <p className="error-text compact full-width">{error}</p> : null}
        <div className="actions-row full-width">
          <button className="primary-button" type="submit" disabled={saving}>
            {saving ? "Salvataggio..." : "Salva promemoria"}
          </button>
        </div>
      </form>

      <h3 className="subhead">Storico delle email inviate</h3>
      {history.length === 0 ? (
        <p className="muted">Nessun promemoria inviato finora.</p>
      ) : (
        <ul className="activity-list">
          {history.map((item) => (
            <li key={item.id} className="activity-item history-item">
              <span className={`mini-badge tone-${item.success ? (item.category === "overdue" ? "danger" : "warning") : "neutral"}`}>
                {item.category_label}
              </span>
              <span className="activity-text">
                {item.subject}
                {!item.success ? <span className="error-text"> &middot; invio fallito</span> : null}{" "}
                <button
                  className="link-text"
                  type="button"
                  aria-expanded={openId === item.id}
                  onClick={() => setOpenId(openId === item.id ? null : item.id)}
                >
                  {openId === item.id ? "nascondi" : "leggi"}
                </button>
                {openId === item.id ? <pre className="email-body">{item.body}</pre> : null}
              </span>
              <time className="muted small-note" dateTime={item.sent_at}>
                {dateTime.format(new Date(item.sent_at))}
              </time>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
