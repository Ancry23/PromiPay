import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import api, { fetchAll, listResults } from "../api/axios";
import JobDetailsModal from "../components/JobDetailsModal";
import JobFilters from "../components/JobFilters";
import JobForm from "../components/JobForm";
import Toast from "../components/Toast";
import { amountTypeOptions, contractOptions, labelOf } from "../utils/constants";
import { downloadFile } from "../utils/download";
import { daysUntil } from "../utils/dueTone";
import { formatCurrency, formatDate, todayIso } from "../utils/formatters";
import { activeParams, emptyFilters, filtersFromParams } from "../utils/jobFilters";

const PAGE_SIZE = 20;

function getRowTone(job) {
  if (job.paid) return "is-paid";
  const diff = daysUntil(job.due_date);
  if (diff === null) return "";
  if (diff < 0) return "is-overdue";
  if (diff <= 5) return "is-soon";
  return "";
}

function statusLabel(job) {
  if (job.paid) return `Pagato ${formatDate(job.paid_on)}`;
  if (Number(job.amount_paid) > 0) return "Parziale";
  return "Da pagare";
}

export default function Jobs() {
  const [searchParams, setSearchParams] = useSearchParams();
  // Filters arriving in the URL (links from the dashboard) win over the saved default view.
  const urlFilters = useMemo(() => filtersFromParams(Object.fromEntries(searchParams)), [searchParams]);
  const hasUrlFilters = Object.keys(activeParams(urlFilters)).length > 0;

  const [filters, setFilters] = useState(urlFilters);
  const [appliedFilters, setAppliedFilters] = useState(urlFilters);
  const [ready, setReady] = useState(hasUrlFilters);
  const [savedFilters, setSavedFilters] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [count, setCount] = useState(0);
  const [page, setPage] = useState(1);
  const [agencies, setAgencies] = useState([]);
  const [clients, setClients] = useState([]);
  const [campaigns, setCampaigns] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [toast, setToast] = useState(null);
  const [editingJob, setEditingJob] = useState(null);
  const [formKey, setFormKey] = useState(0);
  const [deletingId, setDeletingId] = useState(null);
  const [jobToDelete, setJobToDelete] = useState(null);
  const [exporting, setExporting] = useState(false);
  const [detailsJob, setDetailsJob] = useState(null);
  const [settlingId, setSettlingId] = useState(null);

  const totalPages = Math.max(1, Math.ceil(count / PAGE_SIZE));
  const clearToast = useCallback(() => setToast(null), []);

  const loadSavedFilters = useCallback(async () => {
    const response = await api.get("saved-filters/");
    setSavedFilters(response.data);
    return response.data;
  }, []);

  // First load: address book, saved views, and the default view when the URL has no filters.
  useEffect(() => {
    let active = true;
    fetchAll("agencies/").then((data) => active && setAgencies(data)).catch(console.error);
    fetchAll("clients/").then((data) => active && setClients(data)).catch(console.error);
    fetchAll("campaigns/").then((data) => active && setCampaigns(data)).catch(console.error);
    loadSavedFilters()
      .then((saved) => {
        if (!active || hasUrlFilters) return;
        const preferred = saved.find((item) => item.is_default);
        if (preferred) {
          const initial = filtersFromParams(preferred.params);
          setFilters(initial);
          setAppliedFilters(initial);
        }
      })
      .catch(console.error)
      .finally(() => active && setReady(true));
    return () => {
      active = false;
    };
    // Runs once on mount: later URL changes are handled by the user's own filter edits.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // Debounce: typing in a text filter should not hit the API at every keystroke.
  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      setAppliedFilters(filters);
      setPage(1);
    }, 300);
    return () => window.clearTimeout(timeoutId);
  }, [filters]);

  const queryParams = useMemo(
    () => ({ ...activeParams(appliedFilters), page, page_size: PAGE_SIZE }),
    [appliedFilters, page]
  );

  const loadJobs = useCallback(async () => {
    try {
      setLoading(true);
      setError("");
      const response = await api.get("jobs/", { params: queryParams });
      setJobs(listResults(response.data));
      setCount(response.data.count ?? 0);
    } catch (err) {
      // A page beyond the end (e.g. after deleting the last row) returns 404: step back.
      if (err.response?.status === 404 && queryParams.page > 1) {
        setPage((current) => current - 1);
        return;
      }
      console.error("Errore nel fetch jobs:", err);
      setError("Impossibile caricare i lavori. Verifica che il backend Django sia avviato.");
    } finally {
      setLoading(false);
    }
  }, [queryParams]);

  useEffect(() => {
    if (ready) loadJobs();
  }, [ready, loadJobs]);

  // /jobs?job=12 opens that job's details (links from the dashboard and the calendar).
  const jobParam = searchParams.get("job");
  useEffect(() => {
    if (!jobParam) return undefined;
    let active = true;
    api
      .get(`jobs/${jobParam}/`)
      .then((response) => active && setDetailsJob(response.data))
      .catch(() => active && setToast({ type: "error", message: "Lavoro non trovato." }));
    return () => {
      active = false;
    };
  }, [jobParam]);

  const closeDetails = () => {
    setDetailsJob(null);
    if (jobParam) {
      const next = new URLSearchParams(searchParams);
      next.delete("job");
      setSearchParams(next, { replace: true });
    }
  };

  const refreshDetails = async (message) => {
    setToast({ type: "success", message });
    const [response] = await Promise.all([api.get(`jobs/${detailsJob.id}/`), loadJobs()]);
    setDetailsJob(response.data);
  };

  const handleSaved = async (job, { created, detailed }) => {
    setToast({ type: "success", message: created ? "Lavoro creato." : "Lavoro aggiornato." });
    setEditingJob(null);
    setFormKey((key) => key + 1);
    await loadJobs();
    // In detailed mode the next step is usually adding expenses and documents.
    if (created && detailed) setDetailsJob(job);
  };

  const startEdit = (job) => {
    setEditingJob(job);
    setFormKey((key) => key + 1);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const handleDelete = async () => {
    if (!jobToDelete) return;
    try {
      setDeletingId(jobToDelete.id);
      await api.delete(`jobs/${jobToDelete.id}/`);
      if (editingJob?.id === jobToDelete.id) {
        setEditingJob(null);
        setFormKey((key) => key + 1);
      }
      setToast({ type: "success", message: "Lavoro eliminato." });
      await loadJobs();
    } catch (err) {
      console.error("Errore eliminazione lavoro:", err);
      setToast({ type: "error", message: "Eliminazione non riuscita." });
    } finally {
      setJobToDelete(null);
      setDeletingId(null);
    }
  };

  const handleSettle = async (job) => {
    try {
      setSettlingId(job.id);
      await api.post(`jobs/${job.id}/settle/`);
      setToast({ type: "success", message: `Saldo di ${formatCurrency(job.amount_due)} registrato.` });
      await loadJobs();
    } catch (err) {
      console.error("Errore saldo:", err);
      setToast({ type: "error", message: "Registrazione saldo non riuscita." });
    } finally {
      setSettlingId(null);
    }
  };

  const handleExport = async () => {
    try {
      setExporting(true);
      await downloadFile("jobs/export/", `promipay_lavori_${todayIso()}.csv`, activeParams(appliedFilters));
    } catch (err) {
      console.error("Errore export:", err);
      setToast({ type: "error", message: "Export non riuscito." });
    } finally {
      setExporting(false);
    }
  };

  return (
    <section className="page-grid">
      <Toast toast={toast} onDone={clearToast} />

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>{editingJob ? `Modifica lavoro: ${editingJob.payer_name}` : "Nuovo lavoro"}</h2>
            <p className="muted">
              Bastano chi deve pagare e quanto. Tutto il resto e facoltativo e si puo aggiungere dopo.
            </p>
          </div>
        </div>
        <JobForm
          key={formKey}
          job={editingJob}
          agencies={agencies}
          clients={clients}
          campaigns={campaigns}
          onSaved={handleSaved}
          onCancel={() => {
            setEditingJob(null);
            setFormKey((key) => key + 1);
          }}
        />
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Lavori</h2>
            <p className="muted">Scadenze evidenziate in base allo stato del pagamento.</p>
          </div>
          <div className="inline-actions">
            <span className="badge">{count} elementi</span>
            <button className="ghost-button" type="button" onClick={handleExport} disabled={exporting || count === 0}>
              {exporting ? "Esportazione..." : "Esporta CSV"}
            </button>
          </div>
        </div>

        <JobFilters
          filters={filters}
          onChange={setFilters}
          agencies={agencies}
          savedFilters={savedFilters}
          onSavedFiltersChange={loadSavedFilters}
        />

        {loading && jobs.length === 0 ? <p className="muted">Caricamento in corso...</p> : null}
        {error ? <p className="error-text">{error}</p> : null}
        {!loading && !error && jobs.length === 0 ? (
          <p className="muted">
            Nessun lavoro trovato.{" "}
            {Object.keys(activeParams(appliedFilters)).length > 0 ? (
              <button className="link-text" type="button" onClick={() => setFilters(emptyFilters)}>
                Togli i filtri
              </button>
            ) : null}
          </p>
        ) : null}

        {!error && jobs.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Committente</th>
                  <th>Data lavoro</th>
                  <th>Contratto</th>
                  <th>Importo</th>
                  <th>Residuo</th>
                  <th>Scadenza</th>
                  <th>Stato</th>
                  <th>Azioni</th>
                </tr>
              </thead>

              <tbody>
                {jobs.map((job) => {
                  const extras = [job.campaign?.name, job.end_client?.name, job.location].filter(Boolean);
                  return (
                    <tr key={job.id} className={getRowTone(job)}>
                      <td>
                        <strong>{job.payer_name}</strong>
                        {extras.length ? <p className="muted compact-line small-note">{extras.join(" · ")}</p> : null}
                        {job.notes ? <p className="muted compact-line small-note note-line">{job.notes}</p> : null}
                      </td>
                      <td>
                        {formatDate(job.first_day)}
                        {job.work_days ? <p className="muted compact-line small-note">{job.work_days} giorni</p> : null}
                      </td>
                      <td>{labelOf(contractOptions, job.contract_type)}</td>
                      <td>
                        {formatCurrency(job.total)}
                        {job.amount_type !== "unspecified" ? (
                          <p className="muted compact-line small-note">
                            {labelOf(amountTypeOptions, job.amount_type).toLowerCase()}
                          </p>
                        ) : null}
                      </td>
                      <td>
                        {formatCurrency(job.amount_due)}
                        {Number(job.expenses_to_reimburse) > 0 ? (
                          <p className="muted compact-line small-note">
                            + {formatCurrency(job.expenses_to_reimburse)} spese
                          </p>
                        ) : null}
                      </td>
                      <td>
                        {job.due_date ? (
                          formatDate(job.due_date)
                        ) : (
                          <button className="link-text" type="button" onClick={() => startEdit(job)}>
                            Da pianificare
                          </button>
                        )}
                      </td>
                      <td>
                        <span className={job.paid ? "status status-paid" : "status status-open"}>{statusLabel(job)}</span>
                      </td>
                      <td>
                        <div className="inline-actions">
                          <button className="ghost-button" type="button" onClick={() => setDetailsJob(job)}>
                            Dettagli
                          </button>
                          {!job.paid && Number(job.total) > 0 ? (
                            <button
                              className="secondary-button"
                              type="button"
                              disabled={settlingId === job.id}
                              onClick={() => handleSettle(job)}
                            >
                              {settlingId === job.id ? "..." : "Salda"}
                            </button>
                          ) : null}
                          <button className="ghost-button" type="button" onClick={() => startEdit(job)}>
                            Modifica
                          </button>
                          <button
                            className="danger-button"
                            type="button"
                            disabled={deletingId === job.id}
                            onClick={() => setJobToDelete(job)}
                          >
                            Elimina
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}

        {totalPages > 1 ? (
          <div className="pagination">
            <button
              className="ghost-button"
              type="button"
              disabled={page <= 1 || loading}
              onClick={() => setPage((current) => current - 1)}
            >
              Precedente
            </button>
            <span className="muted compact-line">
              Pagina {page} di {totalPages}
            </span>
            <button
              className="ghost-button"
              type="button"
              disabled={page >= totalPages || loading}
              onClick={() => setPage((current) => current + 1)}
            >
              Successiva
            </button>
          </div>
        ) : null}
      </section>

      {detailsJob ? (
        <JobDetailsModal key={detailsJob.id} job={detailsJob} onClose={closeDetails} onChanged={refreshDetails} />
      ) : null}

      {jobToDelete ? (
        <div className="modal-backdrop" role="presentation">
          <section className="modal-card" aria-labelledby="job-delete-title">
            <h3 id="job-delete-title">Eliminare questo lavoro?</h3>
            <p className="muted">
              Stai per rimuovere il lavoro di <strong>{jobToDelete.payer_name}</strong>
              {jobToDelete.first_day ? (
                <>
                  {" "}
                  del <strong>{formatDate(jobToDelete.first_day)}</strong>
                </>
              ) : null}
              . Verranno eliminati anche pagamenti, spese e documenti.
            </p>
            <div className="actions-row">
              <button className="danger-button" type="button" onClick={handleDelete} disabled={deletingId !== null}>
                Conferma eliminazione
              </button>
              <button
                className="secondary-button"
                type="button"
                onClick={() => setJobToDelete(null)}
                disabled={deletingId !== null}
              >
                Annulla
              </button>
            </div>
          </section>
        </div>
      ) : null}
    </section>
  );
}
