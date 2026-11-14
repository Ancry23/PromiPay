import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { fetchAll } from "../api/axios";
import { formatCurrency } from "../utils/formatters";

const WEEKDAYS = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"];

const EVENT_TYPES = {
  work: { label: "Lavoro", order: 0 },
  due: { label: "Scadenza da incassare", order: 1 },
  "due-paid": { label: "Scadenza gia pagata", order: 2 },
  payment: { label: "Pagamento ricevuto", order: 3 },
};

function iso(date) {
  const y = date.getFullYear();
  const m = String(date.getMonth() + 1).padStart(2, "0");
  const d = String(date.getDate()).padStart(2, "0");
  return `${y}-${m}-${d}`;
}

function parse(value) {
  return new Date(`${value}T00:00:00`);
}

function describe(event) {
  if (event.type === "work") {
    return event.job.daily_pay ? `${formatCurrency(event.job.daily_pay)} al giorno` : "giornata di lavoro";
  }
  if (event.type === "payment") return `incassati ${formatCurrency(event.amount)}`;
  if (event.type === "due-paid") return `scadenza, gia pagato ${formatCurrency(event.job.total)}`;
  return `scadenza, da incassare ${formatCurrency(event.job.amount_due)}`;
}

function EventChip({ event }) {
  const prefix = event.type === "payment" ? "+ " : event.type === "work" ? "" : "€ ";
  return (
    <Link
      to={`/jobs?job=${event.jobId}`}
      className={`chip chip-${event.type}`}
      title={`${event.label}: ${describe(event)}`}
    >
      {prefix}
      {event.label}
    </Link>
  );
}

export default function Calendar() {
  const [cursor, setCursor] = useState(() => {
    const now = new Date();
    return new Date(now.getFullYear(), now.getMonth(), 1);
  });
  const [view, setView] = useState("month");
  const [workJobs, setWorkJobs] = useState([]);
  const [dueJobs, setDueJobs] = useState([]);
  const [payments, setPayments] = useState([]);
  const [error, setError] = useState("");

  const monthStart = cursor;
  const monthEnd = useMemo(() => new Date(cursor.getFullYear(), cursor.getMonth() + 1, 0), [cursor]);
  const monthPrefix = iso(monthStart).slice(0, 7);

  useEffect(() => {
    let active = true;
    // Jobs can span several days, so also fetch the ones that started shortly before this month.
    const lookback = new Date(monthStart);
    lookback.setDate(lookback.getDate() - 60);

    Promise.all([
      fetchAll("jobs/", { first_from: iso(lookback), first_to: iso(monthEnd) }),
      fetchAll("jobs/", { due_from: iso(monthStart), due_to: iso(monthEnd) }),
      fetchAll("payments/", { date_from: iso(monthStart), date_to: iso(monthEnd) }),
    ])
      .then(([work, due, received]) => {
        if (!active) return;
        setWorkJobs(work);
        setDueJobs(due);
        setPayments(received);
        setError("");
      })
      .catch((err) => {
        console.error("Errore calendario:", err);
        if (active) setError("Impossibile caricare il calendario.");
      });

    return () => {
      active = false;
    };
  }, [monthStart, monthEnd]);

  const eventsByDay = useMemo(() => {
    const map = {};
    const add = (key, event) => {
      if (!key.startsWith(monthPrefix)) return;
      (map[key] ??= []).push(event);
    };

    for (const job of workJobs) {
      const start = parse(job.first_day);
      // The app stores first day + number of days: assume consecutive days (one day when unknown).
      for (let i = 0; i < (job.work_days || 1); i += 1) {
        const day = new Date(start);
        day.setDate(start.getDate() + i);
        add(iso(day), { type: "work", job, jobId: job.id, label: job.payer_name });
      }
    }
    for (const job of dueJobs) {
      add(job.due_date, { type: job.paid ? "due-paid" : "due", job, jobId: job.id, label: job.payer_name });
    }
    for (const payment of payments) {
      add(payment.date, {
        type: "payment",
        jobId: payment.job,
        amount: payment.amount,
        label: payment.job_label,
        id: payment.id,
      });
    }
    for (const events of Object.values(map)) {
      events.sort((a, b) => EVENT_TYPES[a.type].order - EVENT_TYPES[b.type].order);
    }
    return map;
  }, [workJobs, dueJobs, payments, monthPrefix]);

  const cells = useMemo(() => {
    const leading = (monthStart.getDay() + 6) % 7; // Monday-first grid
    const days = [];
    for (let i = 0; i < leading; i += 1) days.push(null);
    for (let d = 1; d <= monthEnd.getDate(); d += 1) {
      days.push(new Date(monthStart.getFullYear(), monthStart.getMonth(), d));
    }
    while (days.length % 7 !== 0) days.push(null);
    return days;
  }, [monthStart, monthEnd]);

  const monthLabel = new Intl.DateTimeFormat("it-IT", { month: "long", year: "numeric" }).format(monthStart);
  const dayLabel = new Intl.DateTimeFormat("it-IT", { weekday: "long", day: "numeric", month: "long" });
  const todayKey = iso(new Date());
  const days = Object.keys(eventsByDay).sort();
  const workedDays = days.filter((key) => eventsByDay[key].some((event) => event.type === "work")).length;
  const expected = dueJobs.filter((job) => !job.paid).reduce((sum, job) => sum + Number(job.amount_due), 0);
  const received = payments.reduce((sum, payment) => sum + Number(payment.amount), 0);

  const move = (delta) => setCursor((current) => new Date(current.getFullYear(), current.getMonth() + delta, 1));

  return (
    <section className="page-grid">
      <section className="panel">
        <div className="section-head">
          <div>
            <h2 className="capitalize">{monthLabel}</h2>
            <p className="muted">{workedDays} giorni lavorati</p>
          </div>
          <div className="inline-actions">
            <button className="ghost-button" type="button" onClick={() => move(-1)}>
              &larr; Mese prec.
            </button>
            <button
              className="secondary-button"
              type="button"
              onClick={() => setCursor(new Date(new Date().getFullYear(), new Date().getMonth(), 1))}
            >
              Oggi
            </button>
            <button className="ghost-button" type="button" onClick={() => move(1)}>
              Mese succ. &rarr;
            </button>
          </div>
        </div>

        <div className="stats-grid three">
          <article className="stat-card">
            <span className="stat-label">Previsto nel mese</span>
            <strong className="stat-value">{formatCurrency(expected)}</strong>
            <span className="muted small-note">residuo con scadenza in questo mese</span>
          </article>
          <article className="stat-card">
            <span className="stat-label">Incassato nel mese</span>
            <strong className="stat-value">{formatCurrency(received)}</strong>
            <span className="muted small-note">{payments.length} pagamenti ricevuti</span>
          </article>
          <article className="stat-card">
            <span className="stat-label">Scadenze nel mese</span>
            <strong className="stat-value">{dueJobs.length}</strong>
            <span className="muted small-note">{dueJobs.filter((job) => !job.paid).length} ancora da incassare</span>
          </article>
        </div>

        <div className="calendar-toolbar">
          <div className="filter-row compact-row" role="group" aria-label="Tipo di vista">
            <button
              type="button"
              className={view === "month" ? "filter-chip active" : "filter-chip"}
              aria-pressed={view === "month"}
              onClick={() => setView("month")}
            >
              Mese
            </button>
            <button
              type="button"
              className={view === "agenda" ? "filter-chip active" : "filter-chip"}
              aria-pressed={view === "agenda"}
              onClick={() => setView("agenda")}
            >
              Agenda
            </button>
          </div>
          <p className="muted calendar-legend">
            {Object.entries(EVENT_TYPES).map(([type, info]) => (
              <span key={type} className={`chip chip-${type}`}>
                {info.label}
              </span>
            ))}
          </p>
        </div>

        {error ? <p className="error-text">{error}</p> : null}

        {view === "month" ? (
          <div className="calendar-grid">
            {WEEKDAYS.map((day) => (
              <div key={day} className="calendar-weekday">
                {day}
              </div>
            ))}
            {cells.map((date, index) => {
              if (!date) return <div key={`empty-${index}`} className="calendar-cell is-empty" />;
              const key = iso(date);
              const events = eventsByDay[key] ?? [];
              return (
                <div key={key} className={key === todayKey ? "calendar-cell is-today" : "calendar-cell"}>
                  <span className="calendar-day">{date.getDate()}</span>
                  {events.map((event, i) => (
                    <EventChip key={`${event.type}-${event.jobId}-${event.id ?? i}`} event={event} />
                  ))}
                </div>
              );
            })}
          </div>
        ) : (
          <ul className="agenda">
            {days.map((key) => (
              <li key={key} className={key === todayKey ? "agenda-day is-today" : "agenda-day"}>
                <strong className="capitalize agenda-date">{dayLabel.format(parse(key))}</strong>
                <ul className="agenda-events">
                  {eventsByDay[key].map((event, i) => (
                    <li key={`${event.type}-${event.jobId}-${event.id ?? i}`}>
                      <span className={`chip chip-${event.type} chip-inline`}>{EVENT_TYPES[event.type].label}</span>
                      <Link to={`/jobs?job=${event.jobId}`}>
                        <strong>{event.label}</strong>
                      </Link>
                      <span className="muted"> &middot; {describe(event)}</span>
                    </li>
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        )}

        {days.length === 0 && !error ? <p className="muted">Nessun lavoro, scadenza o pagamento in questo mese.</p> : null}
        <p className="muted small-note">
          I lavori senza data o senza scadenza non compaiono qui: li trovi nella pagina Lavori come &laquo;da pianificare&raquo;.
        </p>
      </section>
    </section>
  );
}
