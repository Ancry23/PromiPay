import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import api, { listResults } from "../api/axios";

const PAGE_SIZE = 30;

const ENTITIES = [
  { value: "", label: "Tutto" },
  { value: "lavoro", label: "Lavori" },
  { value: "pagamento", label: "Pagamenti" },
  { value: "spesa", label: "Spese" },
  { value: "allegato", label: "Allegati" },
  { value: "fattura", label: "Fatture" },
];

const TONES = { create: "success", update: "warning", delete: "danger" };
const dateTime = new Intl.DateTimeFormat("it-IT", { dateStyle: "short", timeStyle: "short" });

export default function Activity() {
  const [rows, setRows] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [entity, setEntity] = useState("");
  const [search, setSearch] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    const timeoutId = window.setTimeout(() => {
      api
        .get("activity/", {
          params: { page, page_size: PAGE_SIZE, entity: entity || undefined, search: search.trim() || undefined },
        })
        .then((response) => {
          if (!active) return;
          setRows(listResults(response.data));
          setCount(response.data.count ?? 0);
          setError("");
        })
        .catch((err) => {
          console.error("Errore registro attivita:", err);
          if (active) setError("Impossibile caricare il registro.");
        });
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timeoutId);
    };
  }, [page, entity, search]);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));

  return (
    <section className="page-grid">
      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Registro attivita</h2>
            <p className="muted">Lo storico di ogni modifica ai tuoi dati: cosa e cambiato e quando.</p>
          </div>
          <span className="badge">{count} eventi</span>
        </div>

        <div className="filters-bar">
          <div className="filter-row compact-row" role="group" aria-label="Tipo di dato">
            {ENTITIES.map((item) => (
              <button
                key={item.value}
                type="button"
                className={entity === item.value ? "filter-chip active" : "filter-chip"}
                aria-pressed={entity === item.value}
                onClick={() => {
                  setEntity(item.value);
                  setPage(1);
                }}
              >
                {item.label}
              </button>
            ))}
          </div>
          <label className="field">
            <span className="visually-hidden">Cerca nel registro</span>
            <input
              type="search"
              value={search}
              placeholder="Cerca nel registro"
              onChange={(event) => {
                setSearch(event.target.value);
                setPage(1);
              }}
            />
          </label>
        </div>

        {error ? <p className="error-text">{error}</p> : null}
        {!error && rows.length === 0 ? <p className="muted">Nessuna attivita registrata.</p> : null}

        <ul className="activity-list">
          {rows.map((row) => (
            <li key={row.id} className="activity-item">
              <span className={`mini-badge tone-${TONES[row.action] ?? "neutral"}`}>{row.action_label}</span>
              <span className="activity-text">
                {row.summary}
                {row.job ? (
                  <>
                    {" "}
                    <Link className="link-text" to={`/jobs?job=${row.job}`}>
                      apri il lavoro
                    </Link>
                  </>
                ) : null}
              </span>
              <time className="muted small-note" dateTime={row.created_at}>
                {dateTime.format(new Date(row.created_at))}
              </time>
            </li>
          ))}
        </ul>

        {totalPages > 1 ? (
          <div className="pagination">
            <button className="ghost-button" type="button" disabled={page <= 1} onClick={() => setPage(page - 1)}>
              Precedente
            </button>
            <span className="muted compact-line">
              Pagina {page} di {totalPages}
            </span>
            <button className="ghost-button" type="button" disabled={page >= totalPages} onClick={() => setPage(page + 1)}>
              Successiva
            </button>
          </div>
        ) : null}
      </section>
    </section>
  );
}
