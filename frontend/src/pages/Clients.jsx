import { useCallback, useEffect, useState } from "react";
import TableScroll from "../components/TableScroll";
import api, { fetchAll } from "../api/axios";
import EntityManager from "../components/EntityManager";
import Toast from "../components/Toast";
import { formatCurrency, formatDate } from "../utils/formatters";

const DIMENSIONS = [
  { key: "client", label: "Cliente finale" },
  { key: "agency", label: "Agenzia / committente" },
  { key: "campaign", label: "Campagna o evento" },
];

const contactFields = [
  { name: "contact_name", label: "Contatto di riferimento" },
  { name: "contact_email", label: "Email del contatto", type: "email" },
  { name: "contact_phone", label: "Telefono del contatto" },
];

function contactLine(item) {
  return [item.contact_name, item.contact_email, item.contact_phone].filter(Boolean).join(" · ");
}

export default function Clients() {
  const [clients, setClients] = useState([]);
  const [campaigns, setCampaigns] = useState([]);
  const [agencies, setAgencies] = useState([]);
  const [dimension, setDimension] = useState("client");
  const [earnings, setEarnings] = useState([]);
  const [toast, setToast] = useState(null);
  const [error, setError] = useState("");
  const clearToast = useCallback(() => setToast(null), []);

  const [reloadKey, setReloadKey] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.all([fetchAll("clients/"), fetchAll("campaigns/"), fetchAll("agencies/")])
      .then(([clientList, campaignList, agencyList]) => {
        if (!active) return;
        setClients(clientList);
        setCampaigns(campaignList);
        setAgencies(agencyList);
        setError("");
      })
      .catch((err) => {
        console.error("Errore rubrica:", err);
        if (active) setError("Impossibile caricare clienti e campagne.");
      });
    return () => {
      active = false;
    };
  }, [reloadKey]);

  useEffect(() => {
    let active = true;
    api
      .get("jobs/earnings/", { params: { by: dimension } })
      .then((response) => active && setEarnings(response.data))
      .catch((err) => console.error("Errore analisi guadagni:", err));
    return () => {
      active = false;
    };
  }, [dimension, reloadKey]);

  const changed = async (message) => {
    setToast({ type: "success", message });
    setReloadKey((key) => key + 1);
  };

  return (
    <section className="page-grid">
      <Toast toast={toast} onDone={clearToast} />
      {error ? <p className="error-text">{error}</p> : null}

      <section className="panel">
        <div className="section-head">
          <div>
            <h2>Analisi dei guadagni</h2>
            <p className="muted">Quanto hai maturato, incassato e quanto resta, raggruppato come preferisci.</p>
          </div>
          <div className="filter-row compact-row" role="group" aria-label="Raggruppa per">
            {DIMENSIONS.map((item) => (
              <button
                key={item.key}
                type="button"
                className={dimension === item.key ? "filter-chip active" : "filter-chip"}
                aria-pressed={dimension === item.key}
                onClick={() => setDimension(item.key)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        {earnings.length === 0 ? (
          <p className="muted">Nessun lavoro registrato.</p>
        ) : (
          <TableScroll label="Analisi dei guadagni">
            <table className="data-table compact-table">
              <thead>
                <tr>
                  <th>{DIMENSIONS.find((item) => item.key === dimension).label}</th>
                  <th>Lavori</th>
                  <th>Maturato</th>
                  <th>Incassato</th>
                  <th>Da incassare</th>
                </tr>
              </thead>
              <tbody>
                {earnings.map((row) => (
                  <tr key={`${row.id}-${row.name}`}>
                    <td>{row.id === null ? <span className="muted">{row.name}</span> : row.name}</td>
                    <td>{row.jobs}</td>
                    <td>{formatCurrency(row.total)}</td>
                    <td>{formatCurrency(row.received)}</td>
                    <td>{formatCurrency(row.outstanding)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </TableScroll>
        )}
      </section>

      <EntityManager
        title="Clienti finali"
        subtitle="Il marchio o l'azienda per cui lavori davvero, anche quando ti paga un'agenzia."
        endpoint="clients/"
        items={clients}
        fields={[{ name: "name", label: "Nome", required: true }, ...contactFields, { name: "notes", label: "Note", type: "textarea", wide: true }]}
        describe={contactLine}
        onChanged={changed}
        emptyText="Nessun cliente finale. E facoltativo: aggiungilo solo se ti e utile."
      />

      <EntityManager
        title="Campagne ed eventi"
        subtitle="Raggruppa piu lavori dello stesso progetto (un tour, una fiera, una promozione)."
        endpoint="campaigns/"
        items={campaigns}
        fields={[
          { name: "name", label: "Nome", required: true },
          { name: "location", label: "Localita" },
          { name: "client", label: "Cliente finale", type: "select", options: clients },
          { name: "agency", label: "Agenzia intermediaria", type: "select", options: agencies },
          { name: "start_date", label: "Dal", type: "date" },
          { name: "end_date", label: "Al", type: "date" },
          { name: "notes", label: "Note", type: "textarea", wide: true },
        ]}
        describe={(campaign) =>
          [
            campaign.client_name && `Cliente: ${campaign.client_name}`,
            campaign.agency_name && `Agenzia: ${campaign.agency_name}`,
            campaign.location,
            campaign.start_date && `dal ${formatDate(campaign.start_date)}`,
            campaign.end_date && `al ${formatDate(campaign.end_date)}`,
          ]
            .filter(Boolean)
            .join(" · ")
        }
        onChanged={changed}
        emptyText="Nessuna campagna o evento."
      />
    </section>
  );
}
