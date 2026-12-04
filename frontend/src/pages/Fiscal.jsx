import { useCallback, useEffect, useState } from "react";
import TableScroll from "../components/TableScroll";
import api from "../api/axios";
import FiscalSettingsForm from "../components/FiscalSettingsForm";
import Toast from "../components/Toast";
import { downloadFile } from "../utils/download";
import { formatCurrency } from "../utils/formatters";

function EstimateCard({ title, values, note }) {
  return (
    <article className="stat-card">
      <span className="stat-label">{title}</span>
      <dl className="estimate-list">
        <div>
          <dt>Incassato</dt>
          <dd>{formatCurrency(values.received)}</dd>
        </div>
        <div>
          <dt>Lordo stimato</dt>
          <dd>{formatCurrency(values.gross)}</dd>
        </div>
        <div>
          <dt>Trattenute stimate</dt>
          <dd>{formatCurrency(values.withholding)}</dd>
        </div>
        <div>
          <dt>Netto stimato</dt>
          <dd>
            <strong>{formatCurrency(values.net)}</strong>
          </dd>
        </div>
      </dl>
      <span className="muted small-note">{note}</span>
    </article>
  );
}

const MONTHS = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"];

export default function Fiscal() {
  const [year, setYear] = useState(() => new Date().getFullYear());
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [reloadKey, setReloadKey] = useState(0);
  const [showSettings, setShowSettings] = useState(false);
  const [toast, setToast] = useState(null);
  const clearToast = useCallback(() => setToast(null), []);

  useEffect(() => {
    let active = true;
    api
      .get("jobs/fiscal/", { params: { year } })
      .then((response) => {
        if (!active) return;
        setData(response.data);
        setError("");
      })
      .catch((err) => {
        console.error("Errore riepilogo fiscale:", err);
        if (active) setError("Impossibile caricare il riepilogo.");
      });
    return () => {
      active = false;
    };
  }, [year, reloadKey]);

  if (error) {
    return (
      <section className="panel">
        <h2>Riepilogo fiscale</h2>
        <p className="error-text">{error}</p>
      </section>
    );
  }

  if (!data) {
    return (
      <section className="panel">
        <h2>Riepilogo fiscale</h2>
        <p className="muted">Caricamento in corso...</p>
      </section>
    );
  }

  const { totals, occasional, estimates, parameters } = data;
  const otherRate = parameters.other_tax_rate;
  const maxMonth = Math.max(1, ...data.by_month.flatMap((m) => [Number(m.gross), Number(m.received)]));
  const thresholdTone = occasional.over_threshold ? "danger" : occasional.percent >= 80 ? "warning" : "success";

  return (
    <section className="page-grid">
      <Toast toast={toast} onDone={clearToast} />
      <p className="notice" role="note">
        <strong>Sono stime, non dati contabili.</strong> {data.disclaimer}
      </p>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Riepilogo fiscale {data.year}</h2>
            <p className="muted">Maturato per data di lavoro, incassato per data di pagamento.</p>
          </div>
          <div className="inline-actions">
            <button
              className="ghost-button"
              type="button"
              onClick={() =>
                downloadFile("jobs/fiscal-export/", `promipay_commercialista_${data.year}.csv`, { year: data.year }).catch(
                  () => setToast({ type: "error", message: "Export non riuscito." })
                )
              }
            >
              Esporta per il commercialista
            </button>
          </div>
          <label className="field inline-field">
            <span>Anno</span>
            <select value={year} onChange={(event) => setYear(Number(event.target.value))}>
              {data.years_available.map((y) => (
                <option key={y} value={y}>
                  {y}
                </option>
              ))}
            </select>
          </label>
        </div>

        <div className="stats-grid">
          <article className="stat-card">
            <span className="stat-label">Maturato (lavori dell'anno)</span>
            <strong className="stat-value">{formatCurrency(totals.gross)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Incassato nell'anno</span>
            <strong className="stat-value">{formatCurrency(totals.received)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Trattenute stimate</span>
            <strong className="stat-value">{formatCurrency(totals.withholding_estimate)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Netto stimato</span>
            <strong className="stat-value">{formatCurrency(totals.net_estimate)}</strong>
          </article>
        </div>
        <p className="muted small-note">
          Ancora da incassare sui lavori dell'anno: {formatCurrency(totals.outstanding)} &middot; Spese registrate:{" "}
          {formatCurrency(totals.expenses)} (da rimborsare {formatCurrency(totals.expenses_to_reimburse)})
          {data.undated_jobs > 0 ? ` \u00b7 ${data.undated_jobs} lavori senza data non rientrano nel maturato` : ""}
        </p>
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Stime separate</h2>
            <p className="muted">Le prestazioni occasionali e gli altri contratti seguono regole diverse.</p>
          </div>
          <button className="ghost-button" type="button" aria-expanded={showSettings} onClick={() => setShowSettings((v) => !v)}>
            {showSettings ? "Chiudi impostazioni" : "Impostazioni fiscali personali"}
          </button>
        </div>

        {showSettings ? (
          <div className="settings-box">
            <p className="muted compact-line">
              Facoltative: lascia vuoto per usare i valori predefiniti. Cambiano solo le stime mostrate qui.
            </p>
            <FiscalSettingsForm
              onSaved={async () => {
                setReloadKey((key) => key + 1);
                setToast({ type: "success", message: "Impostazioni fiscali salvate." });
              }}
            />
          </div>
        ) : null}

        <div className="stats-grid two">
          <EstimateCard
            title="Prestazioni occasionali"
            values={estimates.occasional}
            note={`Ritenuta d'acconto al ${Math.round(occasional.withholding_rate * 100)}%${parameters.personalized ? " (impostazione personale)" : ""}`}
          />
          <EstimateCard
            title="Altri contratti"
            values={estimates.other}
            note={
              otherRate === null
                ? "Nessuna percentuale impostata: non viene stimata alcuna trattenuta."
                : `Trattenute stimate al ${Math.round(otherRate * 100)}% (impostazione personale)`
            }
          />
        </div>
        {parameters.tax_regime ? <p className="muted small-note">Regime indicato: {parameters.tax_regime}</p> : null}
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Prestazioni occasionali</h2>
            <p className="muted">
              Oltre {formatCurrency(occasional.threshold)} incassati nell'anno scatta l'iscrizione alla Gestione Separata INPS.
            </p>
          </div>
          <span className={`mini-badge tone-${thresholdTone}`}>{occasional.percent}%</span>
        </div>
        <div className="progress" role="progressbar" aria-label="Percentuale della soglia per prestazioni occasionali" aria-valuenow={Math.min(occasional.percent, 100)} aria-valuemin={0} aria-valuemax={100}>
          <div className={`progress-bar tone-bar-${thresholdTone}`} style={{ width: `${Math.min(occasional.percent, 100)}%` }} />
        </div>
        <p className="muted">
          Lordo stimato incassato {formatCurrency(occasional.received)} &middot;{" "}
          {occasional.over_threshold
            ? "Soglia superata: verifica la tua posizione con un commercialista."
            : `Margine residuo ${formatCurrency(occasional.remaining)}`}
        </p>
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Andamento mensile</h2>
            <p className="muted">
              <span className="legend legend-gross" /> Lordo maturato <span className="legend legend-received" /> Incassato
            </p>
          </div>
        </div>
        <div className="month-chart">
          {data.by_month.map((m) => (
            <div key={m.month} className="month-col" title={`${MONTHS[m.month - 1]}: lordo ${formatCurrency(m.gross)}, incassato ${formatCurrency(m.received)}`}>
              <div className="month-bars">
                <div className="bar bar-gross" style={{ height: `${(Number(m.gross) / maxMonth) * 100}%` }} />
                <div className="bar bar-received" style={{ height: `${(Number(m.received) / maxMonth) * 100}%` }} />
              </div>
              <span className="month-label">{MONTHS[m.month - 1]}</span>
            </div>
          ))}
        </div>
      </section>

      <div className="dashboard-grid">
        <section className="panel">
          <h2>Per committente</h2>
          {data.by_agency.length === 0 ? (
            <p className="muted">Nessun dato per l'anno selezionato.</p>
          ) : (
            <TableScroll label="Riepilogo per agenzia">
              <table className="data-table compact-table">
                <thead>
                  <tr>
                    <th>Committente</th>
                    <th>Lavori</th>
                    <th>Lordo</th>
                    <th>Incassato</th>
                  </tr>
                </thead>
                <tbody>
                  {data.by_agency.map((row) => (
                    <tr key={row.name}>
                      <td>{row.name}</td>
                      <td>{row.jobs}</td>
                      <td>{formatCurrency(row.gross)}</td>
                      <td>{formatCurrency(row.received)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </TableScroll>
          )}
        </section>

        <section className="panel">
          <h2>Per contratto</h2>
          {data.by_contract.length === 0 ? (
            <p className="muted">Nessun dato.</p>
          ) : (
            <ul className="summary-list">
              {data.by_contract.map((row) => (
                <li key={row.contract_type} className="summary-item">
                  <div>
                    <strong>{row.label}</strong>
                    <p className="muted compact-line">{row.jobs} lavori</p>
                  </div>
                  <div className="summary-meta">
                    <strong>{formatCurrency(row.gross)}</strong>
                    <span className="muted compact-line">incassato {formatCurrency(row.received)}</span>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

    </section>
  );
}
