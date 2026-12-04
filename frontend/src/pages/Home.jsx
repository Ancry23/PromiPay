import { useEffect, useState } from "react";
import TableScroll from "../components/TableScroll";
import { Link } from "react-router-dom";
import api, { listResults } from "../api/axios";
import ForecastChart from "../components/ForecastChart";
import { formatCurrency, formatDate } from "../utils/formatters";
import { getDueTone } from "../utils/dueTone";

const dashboardFilters = [
  { key: "all", label: "Tutti" },
  { key: "open", label: "Aperti" },
  { key: "partial", label: "Parziali" },
  { key: "overdue", label: "In ritardo" },
  { key: "due_soon", label: "7 giorni" },
  { key: "paid", label: "Pagati" },
];

export default function Home() {
  const [summary, setSummary] = useState(null);
  const [history, setHistory] = useState([]);
  const [error, setError] = useState("");
  const [activeFilter, setActiveFilter] = useState("all");
  const [filteredJobs, setFilteredJobs] = useState([]);
  const [filteredCount, setFilteredCount] = useState(0);
  const [upcomingJobs, setUpcomingJobs] = useState([]);
  const [listError, setListError] = useState("");

  useEffect(() => {
    let active = true;
    Promise.all([api.get("jobs/summary/"), api.get("jobs/contract-stats/")])
      .then(([summaryResponse, historyResponse]) => {
        if (!active) return;
        setSummary(summaryResponse.data);
        setHistory(historyResponse.data);
      })
      .catch((err) => {
        console.error("Errore dashboard:", err);
        if (active) setError("Impossibile caricare la dashboard.");
      });
    return () => {
      active = false;
    };
  }, []);

  useEffect(() => {
    let active = true;
    const status = activeFilter === "all" ? undefined : activeFilter;

    Promise.all([
      api.get("jobs/", { params: { status, page_size: 8 } }),
      api.get("jobs/", {
        params: { status: status ?? "open", has_due_date: true, page_size: 5, ordering: "due_date" },
      }),
    ])
      .then(([previewResponse, upcomingResponse]) => {
        if (!active) return;
        setFilteredJobs(listResults(previewResponse.data));
        setFilteredCount(previewResponse.data.count ?? 0);
        setUpcomingJobs(listResults(upcomingResponse.data));
        setListError("");
      })
      .catch((err) => {
        console.error("Errore filtro dashboard:", err);
        if (active) setListError("Impossibile applicare il filtro.");
      });

    return () => {
      active = false;
    };
  }, [activeFilter]);

  if (error) {
    return (
      <section className="panel">
        <h2>Dashboard</h2>
        <p className="error-text">{error}</p>
      </section>
    );
  }

  if (!summary) {
    return (
      <section className="panel">
        <h2>Dashboard</h2>
        <p className="muted">Caricamento in corso...</p>
      </section>
    );
  }

  return (
    <section className="page-grid">
      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Dashboard</h2>
            <p className="muted">
              {summary.total_jobs} lavori, {summary.open_count} ancora da incassare.
            </p>
          </div>
          <Link className="primary-button link-button" to="/jobs">
            + Nuovo lavoro
          </Link>
        </div>

        <div className="stats-grid">
          <article className="stat-card">
            <span className="stat-label">Totale atteso</span>
            <strong className="stat-value">{formatCurrency(summary.expected_total)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Gia ricevuto</span>
            <strong className="stat-value">{formatCurrency(summary.received_total)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Residuo da incassare</span>
            <strong className="stat-value">{formatCurrency(summary.outstanding_total)}</strong>
          </article>
          <article className={summary.overdue_count > 0 ? "stat-card stat-danger" : "stat-card"}>
            <span className="stat-label">In ritardo</span>
            <strong className="stat-value">{formatCurrency(summary.overdue_amount)}</strong>
            <span className="muted small-note">{summary.overdue_count} pagamenti scaduti</span>
          </article>
        </div>

        <h3 className="subhead">Incassi previsti</h3>
        <div className="stats-grid three">
          <article className="stat-card">
            <span className="stat-label">Prossimi 7 giorni</span>
            <strong className="stat-value">{formatCurrency(summary.expected_7_days)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Prossimi 30 giorni</span>
            <strong className="stat-value">{formatCurrency(summary.expected_30_days)}</strong>
          </article>
          <article className="stat-card">
            <span className="stat-label">Prossimi 90 giorni</span>
            <strong className="stat-value">{formatCurrency(summary.expected_90_days)}</strong>
          </article>
        </div>

        <div className="alert-stack two">
          <Link className="alert-row alert-neutral" to="/jobs?status=open&has_due_date=false">
            <span className="alert-label">
              Lavori senza scadenza <span className="muted">(da pianificare)</span>
            </span>
            <strong>
              {summary.unscheduled_count} &middot; {formatCurrency(summary.unscheduled_amount)}
            </strong>
          </Link>
          <Link className="alert-row alert-neutral" to="/jobs?contract_type=unspecified">
            <span className="alert-label">Lavori senza contratto definito</span>
            <strong>{summary.no_contract_count}</strong>
          </Link>
        </div>
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Previsioni</h2>
            <p className="muted">Entrate previste per mese e per tipo di contratto.</p>
          </div>
        </div>
        <ForecastChart />
      </section>

      <div className="dashboard-grid">
        <section className="panel">
          <div className="section-head">
            <div>
              <h2>Scadenze vicine</h2>
              <p className="muted">Le prossime posizioni con scadenza, ordinate per data.</p>
            </div>
            <Link className="ghost-button link-button" to="/calendar">
              Calendario
            </Link>
          </div>

          <div className="filter-row" aria-label="Filtri dashboard">
            {dashboardFilters.map((filter) => (
              <button
                key={filter.key}
                type="button"
                className={activeFilter === filter.key ? "filter-chip active" : "filter-chip"}
                aria-pressed={activeFilter === filter.key}
                onClick={() => setActiveFilter(filter.key)}
              >
                {filter.label}
              </button>
            ))}
          </div>

          {upcomingJobs.length === 0 ? (
            <p className="muted">Nessun lavoro con scadenza corrisponde al filtro selezionato.</p>
          ) : (
            <ul className="summary-list">
              {upcomingJobs.map((job) => (
                <li key={job.id} className="summary-item">
                  <div>
                    <Link to={`/jobs?job=${job.id}`}>
                      <strong>{job.payer_name}</strong>
                    </Link>
                    <p className="muted compact-line">
                      {job.first_day ? `Lavoro ${formatDate(job.first_day)} • ` : ""}Scadenza{" "}
                      {formatDate(job.due_date)}
                    </p>
                  </div>
                  <div className="summary-meta">
                    <span className={`mini-badge tone-${getDueTone(job.due_date, job.paid)}`}>
                      {job.paid ? "Pagato" : Number(job.amount_paid) > 0 ? "Parziale" : "Aperto"}
                    </span>
                    <strong>{formatCurrency(job.paid ? job.total : job.amount_due)}</strong>
                  </div>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="panel">
          <div className="section-head">
            <div>
              <h2>Storico per contratto</h2>
              <p className="muted">Quanto hai maturato e incassato per tipo di contratto.</p>
            </div>
          </div>
          <TableScroll label="Lavori filtrati">
            <table className="data-table compact-table">
              <thead>
                <tr>
                  <th>Contratto</th>
                  <th>Lavori</th>
                  <th>Maturato</th>
                  <th>Incassato</th>
                  <th>Media</th>
                  <th>Ritardo medio</th>
                </tr>
              </thead>
              <tbody>
                {history.map((row) => (
                  <tr key={row.contract_type}>
                    <td>{row.label}</td>
                    <td>{row.jobs}</td>
                    <td>{formatCurrency(row.accrued)}</td>
                    <td>{formatCurrency(row.received)}</td>
                    <td>{row.average_amount === null ? "-" : formatCurrency(row.average_amount)}</td>
                    <td>
                      {row.avg_delay_days === null
                        ? "-"
                        : row.avg_delay_days > 0
                          ? `${row.avg_delay_days} gg`
                          : row.avg_delay_days === 0
                            ? "puntuale"
                            : `${Math.abs(row.avg_delay_days)} gg in anticipo`}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        </section>
      </div>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Anteprima filtrata</h2>
            <p className="muted">Elenco rapido dei lavori inclusi nel filtro attivo.</p>
          </div>
          <span className="badge">{filteredCount} elementi</span>
        </div>

        {listError ? <p className="error-text">{listError}</p> : null}

        {!listError && filteredJobs.length === 0 ? (
          <p className="muted">Nessun risultato per il filtro corrente.</p>
        ) : (
          <TableScroll label="Storico per contratto">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Committente</th>
                  <th>Data lavoro</th>
                  <th>Scadenza</th>
                  <th>Importo</th>
                  <th>Residuo</th>
                  <th>Stato</th>
                </tr>
              </thead>
              <tbody>
                {filteredJobs.map((job) => (
                  <tr key={job.id}>
                    <td>
                      <Link to={`/jobs?job=${job.id}`}>{job.payer_name}</Link>
                    </td>
                    <td>{formatDate(job.first_day)}</td>
                    <td>{job.due_date ? formatDate(job.due_date) : "Da pianificare"}</td>
                    <td>{formatCurrency(job.total)}</td>
                    <td>{formatCurrency(job.amount_due)}</td>
                    <td>
                      <span className={`status ${job.paid ? "status-paid" : "status-open"}`}>
                        {job.paid ? "Pagato" : Number(job.amount_paid) > 0 ? "Parziale" : "Da pagare"}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        )}
      </section>
    </section>
  );
}
