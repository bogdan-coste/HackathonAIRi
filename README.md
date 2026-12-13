# ROSPIN Platform – Modulul 1: Contracte de voluntariat și adeverințe

Implementare MVP pentru **Tema 1** din cadrul **Code & Cookies 2026** (ROSPIN Platform), conform cerințelor din **Legea 78/2014**, folosind **SQLite (WAL + FTS5) + FastAPI + Pydantic v2 + ReportLab / pypdfium2 + Streamlit**.

Licență: **MIT** (vezi [LICENSE](LICENSE)).

---

## Pornire rapidă (o singură comandă)

### Varianta 1: Local cu `uv`

```bash
uv sync
uv run hackathon
```

Această comandă inițializează baza de date SQLite, generează cele 5 șabloane PDF inițiale ROSPIN, rulează seed-ul idempotent cu utilizatorii de test și pornește simultan:
- **FastAPI Backend**: <http://localhost:8000/docs>
- **Streamlit UI**: <http://localhost:8501>

### Varianta 2: Docker Compose

```bash
docker compose up --build
```

### Varianta 3: Interfața React (`frontend/`) — recomandat

Interfața Streamlit este înlocuită de un workspace React + TypeScript + Tailwind +
React Three Fiber în `frontend/`, care consumă **aceleași** rute FastAPI.

```bash
# 1. Backend (port 8001 — .env rezervă 8000 pentru altă aplicație)
$env:PYTHONPATH="src"; .venv\Scripts\python.exe -m uvicorn hackathon.api.main:app --port 8001 --reload

# 2. Frontend
cd frontend
npm install
npm run dev        # http://localhost:5173
```

`npm run build` produce bundle-ul de producție în `frontend/dist/`. Detalii în
[`frontend/README.md`](frontend/README.md).

---

## Structura proiectului

```
Hackathon/
├── app.py                  # Punctul de intrare Streamlit
├── frontend/               # Workspace React (înlocuiește UI-ul Streamlit)
│   └── src/
│       ├── lib/            # Client API tipizat, i18n RO/EN, hook-uri
│       ├── state/          # Sesiune, limbă, notificări
│       ├── components/     # Rail, mission bar, chat drawer, kit UI
│       ├── views/          # Câte un panou pentru fiecare rol
│       └── three/          # Rachetă procedurală, panglică tricoloră, cameră cinematică
├── src/hackathon/
│   ├── api/
│   │   ├── main.py         # Aplicația FastAPI și lifespan
│   │   ├── core/           # Config, baza de date, securitate, dependențe
│   │   ├── models/         # Enumerări de domeniu + modele Pydantic
│   │   ├── routers/        # Rute HTTP: auth, admin, documents/, platform/, ...
│   │   └── services/       # Motor PDF, motor layout/OCR, seed
│   ├── ui/                 # Componente și vizualizări Streamlit
│   ├── locales/            # Traduceri RO / EN
│   ├── chatbot.py          # Asistentul conversațional (/chat)
│   └── find_user.py        # Rezolvarea unui token în cont (utilitar)
├── tests/                  # Suita de teste de acceptare (unittest)
├── scripts/                # Unelte standalone de layout / randare PDF
├── assets/
│   ├── forms/              # Formulare de referință (PDF/PNG/JPG)
│   └── templates/          # Șabloanele sursă .docx (Legea 78/2014)
├── docs/                   # Note interne
├── data/                   # DB SQLite, PDF-uri generate și layout-uri (git-ignored)
├── Dockerfile
├── compose.yaml
└── pyproject.toml
```

Directorul `data/` este generat la runtime și nu este versionat: conține baza de
date SQLite, șabloanele PDF implicite, documentele generate și rezultatele
extragerii de layout.

---

## Unelte de dezvoltare (`scripts/`)

Aceste scripturi nu fac parte din aplicația web și se rulează manual:

```bash
# Reconstruiește layout-ul într-un singur layout.json + fields.json pentru toate paginile
uv run python -m hackathon.api.services.layout_engine assets/forms/formular_inscriere_aspero.png

# Randează un PDF completat dintr-un layout combinat, pe baza unui token
uv run python scripts/render_user_pdf.py \
  --document-dir data/layout_output/sablon_1_contract_voluntariat-v3

# Randează layout-ul combinat înapoi în PDF (formular gol)
uv run python -m hackathon.api.services.pdf_decompose \
  --render data/layout_output/<document>/layout.json
```

---

## Configurare (`.env.example`)

Copiază `.env.example` în `.env` dacă dorești să suprascrii valorile implicite (fișierul `.env` este ignorat de Git):

| Variabilă | Implicit | Rol |
| --- | --- | --- |
| `DATABASE_PATH` | `data/hackathon.db` | Calea către baza de date SQLite. |
| `SESSION_TTL_DAYS` | `7` | Durata de viață a token-ului Bearer (zile). |
| `DEMO_MODE` | `true` | Activează selectorul rapid „Intră ca...” din ecranul de login. |
| `ALLOWED_ORIGINS` | `*` | Origini CORS permise (separate prin virgulă). |
| `API_URL` | `http://localhost:8000` | URL-ul backend-ului folosit de Streamlit. |

---

## Utilizatori de test (seed)

Toate conturile de test au adrese `@example.com` și parola `Parola12345` (sau pot fi selectate direct din tab-ul **Intră ca... (Demo)**):

| Email | Rol | Filială | Note |
| --- | --- | --- | --- |
| `admin@example.com` | `ADMIN` | `CLUJ_NAPOCA` (rol global) | Administrează roluri, șabloane PDF și politici |
| `responsabil.voluntari@example.com` | `RESPONSABIL_VOLUNTARI` | `CLUJ_NAPOCA` (rol global) | Adaugă voluntari, generează contracte/adeverințe |
| `coordonator.cluj@example.com` | `COORDONATOR_FILIALA` | `CLUJ_NAPOCA` (doar Cluj) | Voluntarii, orele și documentele filialei Cluj-Napoca |
| `voluntar@example.com` | `VOLUNTAR` | `CLUJ_NAPOCA` | Își vede și descarcă propriile documente și ore |
| `minor17@example.com` | `VOLUNTAR` | `CLUJ_NAPOCA` | Minor 17 ani (blocat până la acordul părintelui) |
| `minor15@example.com` | `PARTICIPANT` | `CLUJ_NAPOCA` | Minor 15 ani (GDPR art. 8) |
| `financiar@example.com`, `editor.curs@example.com`, `editor.stiri@example.com`, `staff.eveniment@example.com`, `participant@example.com` | Rolurile corespunzătoare | `CLUJ_NAPOCA` | Date de test pentru modelul comun |

---

## Endpoint-uri adăugate pentru interfața React

Interfața Streamlit existentă nu a fost modificată. Backend-ul a primit trei
schimbări strict aditive, plus o corecție de concurență:

| Rută | Efect |
| --- | --- |
| `POST /documents/self-generate` | Utilizatorul autentificat își generează **singur** anexele, certificatul și raportul de activitate. Contractul rămâne exclusiv în sarcina responsabilului de voluntari (necesită semnatar ROSPIN) și este respins cu `403`. |
| `POST /documents/{doc_id}/signed-upload` | Încarcă scanul semnat (PDF, max 20 MB). Fișierul devine artefactul oficial, hash-ul SHA-256 este recalculat, statusul trece în `SIGNED`, iar hash-ul anterior este păstrat în `AuditLog`. |
| `DEFAULT_ALLOWED_ORIGINS` | CORS permite implicit `http://localhost:5173` și `http://127.0.0.1:5173` (lângă originile Streamlit), fără a fi nevoie de `ALLOWED_ORIGINS`. |
| `core/database.py::connect` | Conexiunea SQLite folosește `check_same_thread=False`. FastAPI rulează dependențele sincrone și endpoint-urile pe fire diferite din threadpool, iar conexiunea creată de `get_db` era folosită din alt fir — cererile concurente eșuau intermitent cu `SQLite objects created in a thread can only be used in that same thread`. |

---

## Testul de acceptare („Cum testăm”, pas cu pas)

1. **Adăugare voluntar + generare contract cu numărul 1 din registru**:
   - Autentifică-te ca `responsabil.voluntari` (din **Intră ca...**).
   - Deschide tab-ul **Voluntari & Registru** → **Adaugă voluntar nou (Fișa voluntarului)**.
   - Adaugă voluntarul de test **Ana Popescu** (date inventate, email `@example.com`, CNP de 13 cifre fals) și apasă **Salvează voluntarul**.
   - Selectează **Ana Popescu**, alege **Contract de voluntariat** (cu anexele obligatorii bifate) și apasă **Generează PDF completat**.
   - Descarcă PDF-ul: conține toate câmpurile completate și numărul `2026/001` din registru (plus Anexa 1 și Anexa 2).

2. **Înregistrare 10 ore + generare certificat**:
   - Autentifică-te ca `coordonator.cluj`.
   - În **Voluntari & Registru**, selectează **Ana Popescu**, completează **10** ore în secțiunea **2. Înregistrează ore de voluntariat** și apasă **Adaugă ore**.
   - Generează **Certificat (Adeverință) de voluntariat** + **Raport de activitate**.
   - Descarcă PDF-ul certificatului: afișează `10 ore` și numărul contractului (`2026/001`).

3. **Voluntar minor (17 ani) blocat până la acordul părintelui**:
   - Ca `responsabil.voluntari`, selectează **Minor Seventeen** (`minor17`) și încearcă generarea contractului → backend-ul blochează cererea (`400`) conform politicii configurabile (`parental_consent_under_age = 18`).
   - Completează secțiunea **Acord părinte**, apasă **Salvează acordul părintelui**, apoi generează din nou contractul → PDF-ul se generează cu succes și include blocul de semnătură al părintelui.

4. **Control de acces (`403 Forbidden`)**:
   - Ca `voluntar` (`voluntar@example.com`), un request direct către documentul altui voluntar (`GET /documents/{id}/download`) primește `403 Forbidden`.
   - Un `COORDONATOR_FILIALA` limitat la `CLUJ_NAPOCA` nu poate accesa voluntari sau documente din altă filială (`403`).

5. **AuditLog**:
   - Ca `admin`, apelează `GET /admin/audit-logs`: fiecare generare (`document.generated`), adăugare voluntar (`volunteer.created`), înregistrare ore (`volunteer.hours_logged`), acord părinte (`volunteer.parental_consent_updated`), modificare status (`document.status_updated`) și încărcare șablon (`template.uploaded`) apare în `AuditLog`, scrisă în aceeași tranzacție.

6. **Funcționalități suplimentare**:
   - **Substituire layout PDF (`ADMIN`)**: în **Admin: Layout & Setări**, încarcă un PDF nou pentru orice tip de document; următoarele generări folosesc versiunea nouă (`v2`, `v3`, ...).
   - **Căutare full-text în PDF-uri + evidențiere vizuală**: în **Voluntari & Registru**, caută cuvinte cheie (fără diacritice, fraze `"10 ore"`, prefixe `admin@`) → previzualizează sau descarcă PDF-ul cu termenii evidențiați galben.
   - **Interfață bilingvă RO / EN**: comutator de limbă în bara laterală (română implicit, fișiere JSON în `src/hackathon/locales/`).

---

## Rulare teste automate

```bash
uv run python -m unittest discover -s tests -v
uv run ruff check app.py src/hackathon scripts tests
```

---

## Limitări și probleme cunoscute

- **Stocare locală SQLite + fișiere PDF**: potrivit pentru MVP și utilizare single-node; pentru scalare multi-instanță se recomandă migrarea la PostgreSQL + S3/MinIO.
- **Șabloane personalizate PDF**: înlocuirea unui layout cu un PDF încărcat de `ADMIN` aplică ștampila de registru pe pagina 1 și anexează o pagină structurată cu datele completate ale voluntarului (în loc de editare HTML/Handlebars inline).
- **Funcționalități opționale neincluse în MVP**: cod QR de verificare publică, încărcarea PDF-ului semnat olograf, adeverințe de participare din Modulul 7 (Evenimente).

---

## Biblioteci terțe și licențe

| Bibliotecă | Licență | Utilizare |
| --- | --- | --- |
| FastAPI | MIT | Backend REST API & OpenAPI |
| Pydantic | MIT | Validare strictă server-side (echivalent Zod) |
| Uvicorn | BSD-3-Clause | Server ASGI |
| Streamlit | Apache-2.0 | Interfață web responsivă |
| HTTPX | BSD-3-Clause | Client HTTP pooled (Streamlit → FastAPI) |
| ReportLab | BSD | Generare PDF-uri (Legea 78/2014) și evidențiere |
| pypdfium2 | Apache-2.0 / BSD-3-Clause | Extragere text (FTS5), coordonate cuvinte, randare pagini PDF |
| Pillow (PIL) | MIT-CMU | Randare previzualizări PNG cu highlights |
| python-dotenv | BSD-3-Clause | Încărcare variabile din `.env` |
| Ruff | MIT | Linter Python |
