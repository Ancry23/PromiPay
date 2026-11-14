import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import api, { apiErrorMessage, fetchAll } from "../api/axios";
import Toast from "../components/Toast";
import { invoiceKindOptions, invoiceStatusOptions, labelOf } from "../utils/constants";
import { downloadFile } from "../utils/download";
import { formatCurrency, formatDate } from "../utils/formatters";

const emptyForm = {
  kind: "invoice",
  number: "",
  status: "draft",
  issue_date: "",
  due_date: "",
  amount: "",
  jobs: [],
  notes: "",
};

const orNull = (value) => (value === "" ? null : value);

function statusTone(invoice) {
  if (invoice.is_overdue) return "danger";
  return invoiceStatusOptions.find((option) => option.value === invoice.status)?.tone ?? "neutral";
}

export default function Invoices() {
  const [invoices, setInvoices] = useState([]);
  const [jobs, setJobs] = useState([]);
  const [form, setForm] = useState(emptyForm);
  const [editingId, setEditingId] = useState(null);
  const [file, setFile] = useState(null);
  const [fileKey, setFileKey] = useState(0);
  const [jobSearch, setJobSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [busy, setBusy] = useState(false);
  const [toDelete, setToDelete] = useState(null);
  const [toast, setToast] = useState(null);
  const clearToast = useCallback(() => setToast(null), []);

  const load = useCallback(async () => {
    try {
      const [invoiceList, jobList] = await Promise.all([fetchAll("invoices/"), fetchAll("jobs/")]);
      setInvoices(invoiceList);
      setJobs(jobList);
      setError("");
    } catch (err) {
      console.error("Errore fatture:", err);
      setError("Impossibile caricare fatture e ricevute.");
    }
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  const setField = (key, value) => setForm((current) => ({ ...current, [key]: value }));

  const reset = () => {
    setForm(emptyForm);
    setEditingId(null);
    setFile(null);
    setFileKey((key) => key + 1);
    setFormError("");
    setJobSearch("");
  };

  const toggleJob = (id) =>
    setForm((current) => ({
      ...current,
      jobs: current.jobs.includes(id) ? current.jobs.filter((jobId) => jobId !== id) : [...current.jobs, id],
    }));

  const selectableJobs = useMemo(() => {
    const term = jobSearch.trim().toLowerCase();
    return jobs.filter(
      (job) => form.jobs.includes(job.id) || term === "" || job.payer_name.toLowerCase().includes(term)
    );
  }, [jobs, jobSearch, form.jobs]);

  const selectedTotal = jobs
    .filter((job) => form.jobs.includes(job.id))
    .reduce((sum, job) => sum + Number(job.total), 0);

  const submit = async (event) => {
    event.preventDefault();
    const payload = {
      ...form,
      number: form.number.trim(),
      notes: form.notes.trim(),
      issue_date: orNull(form.issue_date),
      due_date: orNull(form.due_date),
      amount: orNull(form.amount),
    };
    try {
      setBusy(true);
      setFormError("");
      const response = editingId
        ? await api.put(`invoices/${editingId}/`, payload)
        : await api.post("invoices/", payload);
      if (file) {
        const body = new FormData();
        body.append("file", file);
        await api.post(`invoices/${response.data.id}/file/`, body);
      }
      setToast({ type: "success", message: editingId ? "Documento aggiornato." : "Documento creato." });
      reset();
      await load();
    } catch (err) {
      setFormError(apiErrorMessage(err, "Salvataggio non riuscito."));
    } finally {
      setBusy(false);
    }
  };

  const startEdit = (invoice) => {
    setEditingId(invoice.id);
    setForm({
      kind: invoice.kind,
      number: invoice.number ?? "",
      status: invoice.status,
      issue_date: invoice.issue_date ?? "",
      due_date: invoice.due_date ?? "",
      amount: invoice.amount ?? "",
      jobs: invoice.jobs,
      notes: invoice.notes ?? "",
    });
    setFile(null);
    setFileKey((key) => key + 1);
    setFormError("");
    window.scrollTo({ top: 0, behavior: "smooth" });
  };

  const act = async (request, message) => {
    try {
      setBusy(true);
      await request();
      setToast({ type: "success", message });
      await load();
    } catch (err) {
      setToast({ type: "error", message: apiErrorMessage(err, "Operazione non riuscita.") });
    } finally {
      setBusy(false);
    }
  };

  const visible = statusFilter ? invoices.filter((invoice) => invoice.status === statusFilter) : invoices;

  return (
    <section className="page-grid">
      <Toast toast={toast} onDone={clearToast} />

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>{editingId ? "Modifica documento" : "Nuova fattura o ricevuta"}</h2>
            <p className="muted">
              Facoltativo: se lavori senza fattura puoi ignorare questa pagina. Ogni campo puo restare vuoto.
            </p>
          </div>
        </div>

        <form className="form-grid two-columns" onSubmit={submit}>
          <label className="field">
            <span>Tipo</span>
            <select value={form.kind} onChange={(event) => setField("kind", event.target.value)}>
              {invoiceKindOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Numero</span>
            <input type="text" value={form.number} maxLength={50} placeholder="Es. 2026/014" onChange={(event) => setField("number", event.target.value)} />
          </label>
          <label className="field">
            <span>Stato</span>
            <select value={form.status} onChange={(event) => setField("status", event.target.value)}>
              {invoiceStatusOptions.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <label className="field">
            <span>Importo</span>
            <input
              type="number"
              min="0"
              step="0.01"
              value={form.amount}
              placeholder={selectedTotal > 0 ? `Lavori collegati: ${formatCurrency(selectedTotal)}` : "0.00"}
              onChange={(event) => setField("amount", event.target.value)}
            />
          </label>
          <label className="field">
            <span>Data di emissione</span>
            <input type="date" value={form.issue_date} onChange={(event) => setField("issue_date", event.target.value)} />
          </label>
          <label className="field">
            <span>Scadenza</span>
            <input type="date" value={form.due_date} onChange={(event) => setField("due_date", event.target.value)} />
          </label>

          <fieldset className="field full-width job-picker">
            <legend>Lavori collegati ({form.jobs.length})</legend>
            {jobs.length > 8 ? (
              <input
                type="search"
                value={jobSearch}
                placeholder="Cerca per committente"
                aria-label="Cerca tra i lavori"
                onChange={(event) => setJobSearch(event.target.value)}
              />
            ) : null}
            {jobs.length === 0 ? (
              <p className="muted compact-line">Non hai ancora lavori registrati.</p>
            ) : (
              <div className="job-picker-list">
                {selectableJobs.map((job) => (
                  <label key={job.id} className="checkbox-field">
                    <input type="checkbox" checked={form.jobs.includes(job.id)} onChange={() => toggleJob(job.id)} />
                    <span>
                      {job.payer_name}
                      {job.first_day ? ` · ${formatDate(job.first_day)}` : ""} &middot; {formatCurrency(job.total)}
                    </span>
                  </label>
                ))}
              </div>
            )}
          </fieldset>

          <label className="field">
            <span>File PDF (facoltativo)</span>
            <input key={fileKey} type="file" accept=".pdf,.jpg,.jpeg,.png" onChange={(event) => setFile(event.target.files?.[0] ?? null)} />
          </label>
          <label className="field">
            <span>Note</span>
            <input type="text" value={form.notes} onChange={(event) => setField("notes", event.target.value)} />
          </label>

          {formError ? <p className="error-text compact full-width">{formError}</p> : null}
          <div className="actions-row full-width">
            <button className="primary-button" type="submit" disabled={busy}>
              {busy ? "Attendere..." : editingId ? "Salva modifiche" : "Crea documento"}
            </button>
            {editingId ? (
              <button className="secondary-button" type="button" onClick={reset} disabled={busy}>
                Annulla
              </button>
            ) : null}
          </div>
        </form>
      </section>

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Fatture e ricevute</h2>
            <p className="muted">Lo stato lo aggiorni tu; una scadenza superata viene comunque evidenziata.</p>
          </div>
          <span className="badge">{visible.length} elementi</span>
        </div>

        <div className="filter-row" role="group" aria-label="Filtra per stato">
          <button type="button" className={statusFilter === "" ? "filter-chip active" : "filter-chip"} onClick={() => setStatusFilter("")}>
            Tutte
          </button>
          {invoiceStatusOptions.map((option) => (
            <button
              key={option.value}
              type="button"
              className={statusFilter === option.value ? "filter-chip active" : "filter-chip"}
              onClick={() => setStatusFilter(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>

        {error ? <p className="error-text">{error}</p> : null}
        {!error && visible.length === 0 ? <p className="muted">Nessun documento.</p> : null}

        {visible.length > 0 ? (
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Documento</th>
                  <th>Stato</th>
                  <th>Emissione</th>
                  <th>Scadenza</th>
                  <th>Importo</th>
                  <th>Lavori</th>
                  <th>Azioni</th>
                </tr>
              </thead>
              <tbody>
                {visible.map((invoice) => (
                  <tr key={invoice.id}>
                    <td>
                      <strong>
                        {labelOf(invoiceKindOptions, invoice.kind)} {invoice.number || "senza numero"}
                      </strong>
                      {invoice.notes ? <p className="muted compact-line small-note">{invoice.notes}</p> : null}
                    </td>
                    <td>
                      <span className={`mini-badge tone-${statusTone(invoice)}`}>
                        {labelOf(invoiceStatusOptions, invoice.status)}
                        {invoice.is_overdue && invoice.status !== "overdue" ? " · scaduta" : ""}
                      </span>
                    </td>
                    <td>{formatDate(invoice.issue_date)}</td>
                    <td>{formatDate(invoice.due_date)}</td>
                    <td>{invoice.amount === null ? "-" : formatCurrency(invoice.amount)}</td>
                    <td>
                      {invoice.jobs_detail.length === 0
                        ? "-"
                        : invoice.jobs_detail.map((job) => (
                            <Link key={job.id} className="link-text block-link" to={`/jobs?job=${job.id}`}>
                              {job.payer_name}
                            </Link>
                          ))}
                    </td>
                    <td>
                      <div className="inline-actions">
                        {invoice.has_file ? (
                          <button
                            className="ghost-button"
                            type="button"
                            onClick={() =>
                              downloadFile(`invoices/${invoice.id}/download/`, invoice.file_name || "documento.pdf").catch(() =>
                                setToast({ type: "error", message: "Download non riuscito." })
                              )
                            }
                          >
                            PDF
                          </button>
                        ) : null}
                        {invoice.status !== "paid" ? (
                          <button
                            className="secondary-button"
                            type="button"
                            disabled={busy}
                            onClick={() => act(() => api.patch(`invoices/${invoice.id}/`, { status: "paid" }), "Segnata come saldata.")}
                          >
                            Saldata
                          </button>
                        ) : null}
                        <button className="ghost-button" type="button" onClick={() => startEdit(invoice)}>
                          Modifica
                        </button>
                        <button className="danger-button" type="button" disabled={busy} onClick={() => setToDelete(invoice)}>
                          Elimina
                        </button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </section>

      {toDelete ? (
        <div className="modal-backdrop" role="presentation">
          <section className="modal-card" aria-labelledby="invoice-delete-title">
            <h3 id="invoice-delete-title">Eliminare questo documento?</h3>
            <p className="muted">
              {labelOf(invoiceKindOptions, toDelete.kind)} {toDelete.number || "senza numero"}: verra eliminato anche il
              file allegato. I lavori collegati non vengono toccati.
            </p>
            <div className="actions-row">
              <button
                className="danger-button"
                type="button"
                disabled={busy}
                onClick={async () => {
                  const target = toDelete;
                  setToDelete(null);
                  if (editingId === target.id) reset();
                  await act(() => api.delete(`invoices/${target.id}/`), "Documento eliminato.");
                }}
              >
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
