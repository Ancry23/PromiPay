# PromiPay

Monitor di compensi e scadenze per chi lavora a giornata con più agenzie (promoter, hostess, eventi, fiere).
Registri i lavori svolti; PromiPay calcola il totale dovuto e la data di scadenza del pagamento, tiene traccia
degli incassi (anche parziali), delle spese e dei documenti, e ti avvisa dei pagamenti in ritardo.

Funzioni principali:
- **Inserimento rapido**: per registrare un lavoro bastano chi deve pagare e quanto. Data, scadenza, contratto,
  giorni, tariffa, dati fiscali, cliente finale e campagna sono facoltativi e si possono aggiungere dopo
- **Dashboard**: totale atteso, gia ricevuto, residuo, ritardi, incassi previsti a 7/30/90 giorni,
  lavori senza scadenza ("da pianificare") e senza contratto
- **Previsioni**: entrate dei prossimi 6 o 12 mesi per tipo di contratto, calcolate sul residuo e sulla scadenza
- **Lavori**: filtri completi (stato, contratto, committente, periodi, importo, presenza della scadenza),
  viste salvate con vista predefinita, export CSV
- **Pagamenti**: acconti, saldi e pagamenti multipli con data di incasso e nota; il residuo e sempre aggiornato
- **Spese, rimborsi e documenti** allegati a ogni lavoro
- **Fatture e ricevute** facoltative, collegate a uno o piu lavori, con PDF
- **Clienti, campagne ed eventi**, con analisi dei guadagni per cliente, agenzia o campagna
- **Calendario** mensile o ad agenda: giorni di lavoro, scadenze, pagamenti ricevuti e totali del mese
- **Agenzie** con contatti e indice di affidabilita nei pagamenti
- **Riepilogo fiscale** con stime separate per prestazioni occasionali e altri contratti, impostazioni personali
  ed export per il commercialista (sempre indicate come stime, non dati contabili)
- **Promemoria** via email configurabili per utente, con storico degli invii
- **Registro attivita**: lo storico di ogni modifica ai dati
- **Account**: registrazione, cambio email/password, recupero password via email

## Avvio rapido

### Backend

Il backend usa Python 3.12 e Django 5.2 LTS.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp backend/.env.example backend/.env   # poi imposta DJANGO_SECRET_KEY
cd backend
python manage.py migrate
python manage.py createsuperuser        # oppure registrati dall'interfaccia
python manage.py runserver              # http://127.0.0.1:8000
```

Genera una chiave segreta con:

```bash
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

### Frontend

```bash
nvm install                             # installa la versione indicata in .nvmrc
nvm use
cd frontend
npm ci
npm run dev                             # http://localhost:5173
```

L'URL dell'API si cambia con `VITE_API_BASE_URL` (default `http://127.0.0.1:8000/api/`).

## Configurazione (`backend/.env`)

| Variabile | Default | Descrizione |
|---|---|---|
| `DJANGO_SECRET_KEY` | — (obbligatoria se `DEBUG` è off) | Chiave segreta Django |
| `DJANGO_DEBUG` | `False` | Modalità debug |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Host consentiti |
| `CORS_ALLOWED_ORIGINS` | `http://127.0.0.1:5173,http://localhost:5173` | Origini del frontend |
| `DJANGO_ENVIRONMENT` | `development` | Nome dell'ambiente (`staging`, `production`): mostrato da `/api/health/` e inviato a Sentry |
| `DJANGO_TIME_ZONE` | `Europe/Rome` | Fuso orario usato per "oggi" (ritardi, promemoria, previsioni) |
| `DJANGO_DB_PATH` | `backend/db.sqlite3` | Percorso del database SQLite |
| `DATABASE_URL` | — | Se impostata (es. PostgreSQL) sostituisce SQLite |
| `FRONTEND_URL` | `http://localhost:5173` | Usato nei link di reset password |
| `DJANGO_MEDIA_ROOT` | `backend/media` | Dove salvare i documenti caricati |
| `MAX_ATTACHMENT_SIZE_MB` | `10` | Dimensione massima dei documenti |
| `DJANGO_BACKUP_DIR` | `backend/backups` | Cartella dei backup |
| `OCCASIONAL_WITHHOLDING_RATE` | `0.20` | Ritenuta d'acconto stimata sulle prestazioni occasionali |
| `OCCASIONAL_INPS_THRESHOLD` | `5000` | Soglia annua delle prestazioni occasionali |
| `DJANGO_ADMINS` | — | Chi riceve le email di errore e dei controlli di salute (`Nome <email>, ...`) |
| `DJANGO_LOG_FILE` / `DJANGO_LOG_LEVEL` | — / `INFO` | Log su file a rotazione (oltre alla console) e livello |
| `SENTRY_DSN` | — | Se impostata, invia gli errori a Sentry (richiede `requirements-prod.txt`) |
| `S3_BUCKET_NAME`, `S3_ACCESS_KEY_ID`, ... | — | Storage esterno compatibile S3 per allegati e fatture |
| `BACKUP_MAX_AGE_HOURS` | `0` (spento) | Eta massima dell'ultimo backup prima che `check_health` segnali un problema |
| `THROTTLE_LOGIN` / `THROTTLE_REGISTER` / `THROTTLE_PASSWORD_RESET` | `10/min`, `5/hour`, `5/hour` | Limiti ai tentativi |
| `EMAIL_BACKEND`, `EMAIL_HOST`, ... | backend console | Invio email dei promemoria |

## API

Tutte le rotte (tranne registrazione e login) richiedono `Authorization: Bearer <access token>`.
Ogni utente vede solo i propri dati.

| Metodo | Endpoint | Descrizione |
|---|---|---|
| POST | `/api/auth/register/` | Registrazione (`username`, `email`, `password`) |
| POST | `/api/auth/token/` | Login: restituisce `access` e `refresh` |
| POST | `/api/auth/token/refresh/` | Rinnova i token (il vecchio refresh viene invalidato) |
| POST | `/api/auth/logout/` | Invalida il refresh token (`{"refresh": ...}`) |
| GET / PATCH | `/api/auth/me/` | Utente corrente, modifica email |
| POST | `/api/auth/password/change/` | Cambio password (disconnette gli altri dispositivi) |
| POST | `/api/auth/password/reset/` | Invia per email il link di reset |
| POST | `/api/auth/password/reset/confirm/` | Imposta la nuova password (`uid`, `token`, `new_password`) |
| GET | `/api/health/` | Stato del servizio (database, storage); pubblico, per i monitor |
| CRUD | `/api/agencies/`, `/api/clients/`, `/api/campaigns/` | Agenzie, clienti finali, campagne/eventi (`?search=`) |
| GET | `/api/agencies/stats/` | Affidabilita: lavori, puntualita, ritardo medio, residuo |
| CRUD | `/api/jobs/` | Lavori. Tutti i campi sono facoltativi. Filtri: `status=open\|paid\|partial\|overdue\|due_soon`, `contract_type`, `agency`, `payer`, `end_client`, `campaign`, `first_from/to`, `due_from/to`, `has_due_date`, `amount_min/max`, `search`, `ordering`, `page`, `page_size` |
| POST | `/api/jobs/{id}/settle/` | Registra un pagamento pari al residuo |
| GET | `/api/jobs/summary/` | Numeri della dashboard |
| GET | `/api/jobs/forecast/?months=6\|12` | Entrate previste per mese e contratto, piu "da pianificare" e "in ritardo" |
| GET | `/api/jobs/contract-stats/` | Storico per tipo di contratto |
| GET | `/api/jobs/earnings/?by=client\|agency\|campaign` | Analisi dei guadagni |
| GET | `/api/jobs/fiscal/?year=` | Stime fiscali annuali |
| GET | `/api/jobs/fiscal-export/?year=` | CSV per il commercialista (una riga per incasso) |
| GET | `/api/jobs/export/` | Export CSV dei lavori (stessi filtri dell'elenco) |
| CRUD | `/api/payments/` | Pagamenti (`job`, `amount`, `date`, `kind=payment\|advance\|balance`, `note`; filtri `date_from/to`) |
| CRUD | `/api/expenses/` | Spese (`job`, `date`, `category`, `amount`, `reimbursable`, `reimbursed`, `note`) |
| POST / GET / DELETE | `/api/attachments/` | Documenti (upload multipart `job` + `file`); download da `/api/attachments/{id}/download/` |
| CRUD | `/api/invoices/` | Fatture e ricevute (`kind`, `number`, `status`, date, `amount`, `jobs`); file su `/api/invoices/{id}/file/` e `/download/` |
| CRUD | `/api/saved-filters/` | Viste salvate della pagina Lavori (`name`, `params`, `is_default`) |
| GET | `/api/activity/` | Registro attivita (`?entity=`, `?job=`, `?search=`) |
| GET / PUT | `/api/reminders/settings/` | Preferenze dei promemoria |
| GET | `/api/reminders/history/` | Storico delle email inviate |
| GET / PUT | `/api/fiscal/settings/` | Impostazioni fiscali personali (facoltative) |

Le liste sono paginate (20 elementi, `page_size` fino a 500).

Regole di calcolo:
- **importo** (`total`) = `expected_amount` se indicato, altrimenti `daily_pay × work_days`, altrimenti 0
- **scadenza** = data del lavoro + `payment_months` mesi di calendario quando entrambi sono presenti;
  altrimenti la data scritta a mano; altrimenti vuota (lavoro "da pianificare")
- lo stato `paid` dipende solo dai pagamenti: quando la loro somma copre l'importo il lavoro e saldato e `paid_on`
  prende la data dell'ultimo pagamento; eliminando un pagamento torna aperto
- **previsioni**: contano solo il residuo (acconti sottratti), nel mese della scadenza; i lavori senza scadenza e
  quelli gia scaduti non entrano nel grafico e sono riportati a parte
- **stime fiscali**: se il lavoro indica una ritenuta viene usata quella (in proporzione all'incasso); se l'importo e
  netto il lordo viene ricostruito dalla percentuale; altrimenti la percentuale si applica all'incassato

## Comandi di gestione

```bash
python manage.py seed_demo_data --user <username>   # dati demo per un utente
python manage.py assign_owner <username>            # assegna i dati creati prima dell'autenticazione
python manage.py send_payment_reminders             # promemoria secondo le preferenze di ogni utente
python manage.py send_payment_reminders --dry-run   # anteprima senza inviare
python manage.py backup_db --keep 14                # backup SQLite con test di ripristino
python manage.py verify_backup [file]               # test di ripristino di un backup (default: l'ultimo)
python manage.py check_health --notify              # controlla database, storage e backup; avvisa gli ADMINS
```

I promemoria si possono lanciare ogni giorno senza creare doppioni: ogni lavoro riceve un solo avviso di scadenza,
e quelli in ritardo vengono ripetuti secondo l'intervallo scelto dall'utente. Esempio di pianificazione con cron:

```
0 8 * * *    cd /percorso/PromiPay/backend && ../.venv/bin/python manage.py send_payment_reminders
30 2 * * *   cd /percorso/PromiPay/backend && ../.venv/bin/python manage.py backup_db
*/10 * * * * cd /percorso/PromiPay/backend && ../.venv/bin/python manage.py check_health --notify
```

## Test

```bash
cd backend && python manage.py test jobs    # backend
cd frontend && npm test                     # frontend (Vitest)
```

A ogni push su GitHub la pipeline in `.github/workflows/ci.yml` esegue test, lint e build.

## Messa in produzione (Docker)

```bash
cp deploy/.env.production.example deploy/.env.production   # compila i valori
docker compose up -d --build                              # http://localhost:8080
docker compose exec backend python manage.py createsuperuser
```

Lo stack avvia PostgreSQL, Django con gunicorn e nginx, che serve il frontend e inoltra `/api` e `/admin` al
backend. Per l'HTTPS mettilo dietro un proxy (es. Caddy o Traefik) e imposta `DJANGO_SSL_REDIRECT=True`.

**Ambiente di test separato.** Con database, volumi, porta e impostazioni propri:

```bash
cp deploy/.env.staging.example deploy/.env.staging
docker compose -p promipay-staging -f docker-compose.yml -f docker-compose.staging.yml up -d --build   # http://localhost:8081
```

**Backup.** Con SQLite `backup_db` fa la copia ed esegue subito un test di ripristino (apre la copia, controlla
integrita, tabelle e migrazioni): un backup che non supera il test viene scartato. Con PostgreSQL usa `pg_dump`
(vedi `deploy/crontab.example`) e prova periodicamente il ripristino nell'ambiente di staging.

**Monitoraggio.**
- `GET /api/health/` risponde 200 se database e storage funzionano, 503 altrimenti: collegalo a un servizio di
  uptime (UptimeRobot, Better Stack, ...). Il container del backend usa lo stesso controllo come healthcheck.
- `check_health --notify` manda una email a `DJANGO_ADMINS` se qualcosa non va, anche un backup troppo vecchio.
- Gli errori non gestiti arrivano per email agli `ADMINS` e, se imposti `SENTRY_DSN`, a Sentry.
- I log applicativi (accessi alle modifiche, promemoria, errori) vanno in console e, con `DJANGO_LOG_FILE`, su file.

**Allegati su storage esterno.** Imposta le variabili `S3_*` per salvare documenti e fatture su un bucket
compatibile S3 invece che sul disco del server. I file restano privati e si scaricano solo dall'API autenticata.

## Pannello admin

`/admin/` (con un superuser) permette di gestire agenzie, lavori e pagamenti.

## Note

Progetto realizzato a scopo di studio. Parte del codice e stata sviluppata con l'aiuto di un assistente AI
(Claude), usato per scrivere, rivedere e spiegare le singole funzionalita.
