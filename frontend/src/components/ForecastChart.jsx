import { useEffect, useState } from "react";
import TableScroll from "./TableScroll";
import api from "../api/axios";
import { contractColors } from "../utils/constants";
import { formatCurrency } from "../utils/formatters";

const CHART_HEIGHT = 190;

function niceMax(value) {
  if (value <= 0) return 100;
  const magnitude = 10 ** Math.floor(Math.log10(value));
  const step = [1, 2, 2.5, 5, 10].find((s) => s * magnitude >= value) ?? 10;
  return step * magnitude;
}

export default function ForecastChart() {
  const [months, setMonths] = useState(6);
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [hovered, setHovered] = useState(null);

  useEffect(() => {
    let active = true;
    api
      .get("jobs/forecast/", { params: { months } })
      .then((response) => {
        if (!active) return;
        setData(response.data);
        setError("");
      })
      .catch((err) => {
        console.error("Errore previsioni:", err);
        if (active) setError("Impossibile caricare le previsioni.");
      });
    return () => {
      active = false;
    };
  }, [months]);

  if (error) return <p className="error-text">{error}</p>;
  if (!data) return <p className="muted">Caricamento previsioni...</p>;

  const max = niceMax(Math.max(...data.buckets.map((bucket) => Number(bucket.total))));
  const ticks = [max, max / 2, 0];
  const usedContracts = data.contracts.filter((c) => Number(data.totals_by_contract[c.key]) > 0);
  const legend = usedContracts.length > 0 ? usedContracts : data.contracts;
  const hasData = Number(data.scheduled_total) > 0;
  const active = hovered !== null ? data.buckets[hovered] : null;

  return (
    <div className="forecast">
      <div className="forecast-toolbar">
        <div className="filter-row compact-row" role="group" aria-label="Periodo delle previsioni">
          {[6, 12].map((value) => (
            <button
              key={value}
              type="button"
              className={months === value ? "filter-chip active" : "filter-chip"}
              aria-pressed={months === value}
              onClick={() => setMonths(value)}
            >
              {value} mesi
            </button>
          ))}
        </div>
        <ul className="chart-legend" aria-label="Tipo di contratto">
          {legend.map((contract) => (
            <li key={contract.key}>
              <span className="legend-swatch" style={{ background: contractColors[contract.key] }} />
              {contract.label}
            </li>
          ))}
        </ul>
      </div>

      <div className="forecast-stats">
        <div>
          <span className="stat-label">Previsto nei prossimi {months} mesi</span>
          <strong className="stat-value">{formatCurrency(data.scheduled_total)}</strong>
        </div>
        <div>
          <span className="stat-label">Da pianificare (senza scadenza)</span>
          <strong className="stat-value">{formatCurrency(data.unscheduled_total)}</strong>
          <span className="muted small-note">{data.unscheduled_count} lavori, non inclusi nel grafico</span>
        </div>
        <div>
          <span className="stat-label">Gia in ritardo</span>
          <strong className="stat-value">{formatCurrency(data.overdue_total)}</strong>
          <span className="muted small-note">scaduti, non inclusi nel grafico</span>
        </div>
        {Number(data.beyond_total) > 0 ? (
          <div>
            <span className="stat-label">Oltre i {months} mesi</span>
            <strong className="stat-value">{formatCurrency(data.beyond_total)}</strong>
          </div>
        ) : null}
      </div>

      {hasData ? (
        <div className="stacked-chart" style={{ "--chart-height": `${CHART_HEIGHT}px` }}>
          <div className="chart-axis" aria-hidden="true">
            {ticks.map((tick) => (
              <span key={tick}>{formatCurrency(tick).replace(",00", "")}</span>
            ))}
          </div>
          <div className="chart-plot" onMouseLeave={() => setHovered(null)}>
            <div className="chart-gridlines" aria-hidden="true">
              <span />
              <span />
              <span />
            </div>
            {data.buckets.map((bucket, index) => {
              const total = Number(bucket.total);
              return (
                <button
                  key={bucket.month}
                  type="button"
                  className={hovered === index ? "chart-column is-active" : "chart-column"}
                  onMouseEnter={() => setHovered(index)}
                  onFocus={() => setHovered(index)}
                  onBlur={() => setHovered(null)}
                  aria-label={`${bucket.label}: ${formatCurrency(total)}`}
                >
                  <span className="chart-stack">
                    {data.contracts
                      .filter((contract) => Number(bucket.by_contract[contract.key]) > 0)
                      .reverse()
                      .map((contract) => (
                        <span
                          key={contract.key}
                          className="chart-segment"
                          style={{
                            height: `${(Number(bucket.by_contract[contract.key]) / max) * CHART_HEIGHT}px`,
                            background: contractColors[contract.key],
                          }}
                        />
                      ))}
                  </span>
                  <span className="chart-label">{bucket.label}</span>
                </button>
              );
            })}
          </div>
        </div>
      ) : (
        <p className="muted">Nessun incasso con scadenza nei prossimi {months} mesi.</p>
      )}

      <div className="chart-tooltip" aria-live="polite">
        {active ? (
          <>
            <strong>
              {active.label}: {formatCurrency(active.total)}
            </strong>
            {data.contracts
              .filter((contract) => Number(active.by_contract[contract.key]) > 0)
              .map((contract) => (
                <span key={contract.key}>
                  <span className="legend-swatch" style={{ background: contractColors[contract.key] }} />
                  {contract.label} {formatCurrency(active.by_contract[contract.key])}
                </span>
              ))}
          </>
        ) : hasData ? (
          <span className="muted">Passa sopra una barra per il dettaglio del mese.</span>
        ) : null}
      </div>

      <details className="chart-table">
        <summary>Mostra i dati in tabella</summary>
        <TableScroll label="Previsioni mensili per contratto">
          <table className="data-table compact-table">
            <thead>
              <tr>
                <th>Mese</th>
                {data.contracts.map((contract) => (
                  <th key={contract.key}>{contract.label}</th>
                ))}
                <th>Totale</th>
              </tr>
            </thead>
            <tbody>
              {data.buckets.map((bucket) => (
                <tr key={bucket.month}>
                  <td>{bucket.label}</td>
                  {data.contracts.map((contract) => (
                    <td key={contract.key}>{formatCurrency(bucket.by_contract[contract.key])}</td>
                  ))}
                  <td>
                    <strong>{formatCurrency(bucket.total)}</strong>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </TableScroll>
      </details>
      <p className="muted small-note">
        Calcolato sul residuo ancora da incassare (gli acconti gia ricevuti sono sottratti), nel mese della scadenza.
      </p>
    </div>
  );
}
