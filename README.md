# MachineViz — Monitoring zkušebny v reálném čase

> Interní monitorovací dashboard pro zkušebnu zátěžových testů.
> Zobrazuje stanice (`zkusobna-st01..st10`) s testovacími kanály — stav testu, DUT, progress, ETA.

---

## Co systém řeší

Technici a vedoucí zkušebny chtějí vidět **bez osobní přítomnosti u stanice**, v jakém stavu jsou probíhající zátěžové testy:

### Stav stanice (`StationStatus`)

| Stav          | Barva LED     | Popis                                           |
|---------------|---------------|-------------------------------------------------|
| `ONLINE`      | 🟢 zelená     | Stanice komunikuje, testy mohou běžet           |
| `MAINTENANCE` | 🟡 žlutá      | Stanice plánovaně mimo provoz                   |
| `OFFLINE`     | ⚫ tmavá šedá | Stanice nedostupná / agent neběží / timeout     |

### Stav kanálu (`ChannelStatus`)

| Stav        | Barva LED     | Popis                                              |
|-------------|---------------|-------------------------------------------------|
| `RUNNING`   | 🟢 zelená     | Test aktivně běží, cykly přibývají                 |
| `STOPPED`   | 🔘 šedá       | Test pozastaven nebo čeká na spuštění              |
| `FAULT`     | 🔴 červená    | Chyba testu — vyžaduje fyzický zásah na stanici    |
| `COMPLETED` | 🔵 modrá      | Test úspěšně dokončen (dosažen cílový počet cyklů) |

---

## Přehled architektury

```
╔══════════════════════════════════════════════════════════════╗
║              ZKUŠEBNA — Stanice zkusobna-st01..st10          ║
║                                                              ║
║  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐ ║
║  │  st01 (2 kan.) │  │  st02 (3 kan.) │  │  st10 (1 kan.) │ ║
║  │  ┌──────────┐  │  │  ┌──────────┐  │  │  ┌──────────┐  │ ║
║  │  │  Agent   │  │  │  │  Agent   │  │  │  │  Agent   │  │ ║
║  │  │ (budouc) │  │  │  │ (budouc) │  │  │  │ (budouc) │  │ ║
║  │  └─────┬────┘  │  │  └─────┬────┘  │  │  └─────┬────┘  │ ║
║  └────────┼───────┘  └────────┼───────┘  └────────┼───────┘ ║
║           └──────────────┬────┘                   │         ║
║                          │  MQTT / Simulátor       │         ║
║                          └─────────┬───────────────┘         ║
║                                    ▼                         ║
║                    ┌───────────────────────────┐             ║
║                    │       Backend server       │             ║
║                    │  ┌─────────────────────┐  │             ║
║                    │  │  Simulátor / MQTT   │  │             ║
║                    │  │  (MQTTClientInterface) │             ║
║                    │  └──────────┬──────────┘  │             ║
║                    │             │             │             ║
║                    │  ┌──────────▼──────────┐  │             ║
║                    │  │  FastAPI + WebSocket │  │             ║
║                    │  └──────────┬──────────┘  │             ║
║                    │             │             │             ║
║                    │  ┌──────────▼──────────┐  │             ║
║                    │  │   SQLite (aiosqlite) │  │             ║
║                    │  └─────────────────────┘  │             ║
║                    └──────────────┬────────────┘             ║
║                                   │  WebSocket + HTTP        ║
║                    ┌──────────────▼────────────┐             ║
║                    │      Web Dashboard         │             ║
║                    │  (HTML/CSS/JS, dark theme) │             ║
║                    └───────────────────────────┘             ║
╚══════════════════════════════════════════════════════════════╝
```

---

## Funkce systému (dokončené fáze)

### Fáze 1 & 2 — MVP (v1.0)
- 10 stanic (`zkusobna-st01..st10`), každá 1–3 testovací kanály
- Industriální dark theme — vanilla CSS, žádné frameworky
- Karty stanic s LED indikátory a mini-tečkami kanálů
- Drag & drop přemístění karet na mapě haly — pozice perzistentní v DB
- Detail modal — kanály s progress bary, ETA, DUT jménem, projektem
- Real-time WebSocket aktualizace (bez pollování)
- Statistiky v headeru: ONLINE / PORUCHA / ÚDRŽBA / OFFLINE

### Fáze 3 — Alerting & UX (v1.5)
- Blikající titulek stránky při FAULT kanálu (viditelný i ve skryté záložce)
- Push notifikace prohlížeče (Web Notifications API) při prvním FAULT
- Badge „Hotovo" v headeru — počet kanálů ve stavu COMPLETED
- Zámek poloh — tlačítko zabraňuje nechtěnému přetažení karet
- Sledování testovacích běhů v DB (test_runs + test_run_events)
- Záložka „Historie" v detailu stanice — přehled dokončených i probíhajících běhů

### Fáze 4 — Globální pohled Historie (v2.0)
- Přepínač pohledu v headeru: Mapa ↔ Historie (bez reload stránky)
- Chronologická tabulka běhů ze všech 10 stanic
- Probíhající běhy zvýrazněny a řazeny před dokončené
- Filtr dle stanice, stránkování (50 záznamů/stránka, akumulativní)
- Nový endpoint `GET /api/runs` s filtrem, limit a offset

---

## Komponenty systému

### 1. `backend/simulation/` — simulátor stanic *(aktivní nyní)*
- Generuje realistická stavová data pro 10 stanic
- Každá stanice má 1–3 testovací kanály s DUT, progress a ETA
- Implementuje `MQTTClientInterface` — swap za reálného agenta bez dotyku API

### 2. Reálný MQTT agent *(Fáze 5 — budoucnost)*
- Daemon na stanici zkušebny
- Čte stav testu ze stanice (soubor / TCP socket / named pipe)
- Publikuje `MQTTStatusPayload` na centrální server
- Odesílá heartbeat každých 30 sekund

### 3. `backend/` — FastAPI server (Python 3.13)
- Přijímá data od simulátoru / MQTT agenta
- Ukládá historii přechodů a testovacích běhů do SQLite
- Poskytuje REST API a **WebSocket** pro real-time push
- Servíruje statický frontend

### 4. `frontend/` — webový dashboard (vanilla HTML/CSS/JS)
- Pohled Mapa: karty stanic na mapě haly, drag & drop
- Pohled Historie: tabulka všech testovacích běhů
- Real-time aktualizace přes WebSocket
- Industriální dark theme, bez externích CSS frameworků

---

## Technologický stack

| Komponenta          | Technologie              | Zdůvodnění                                      |
|---------------------|--------------------------|-------------------------------------------------|
| Backend             | **Python 3.13 / FastAPI**| Rychlý vývoj, async, Pydantic validace          |
| Databáze (MVP)      | **SQLite / aiosqlite**   | Nulová instalace, WAL mode pro async přístup    |
| Databáze (produkce) | **PostgreSQL** (plán)    | Škálovatelnost, lepší dotazy nad historií       |
| Simulátor           | **Python (interní)**     | Swap za reálný MQTT agent bez dotyku API        |
| Frontend            | **Vanilla HTML/CSS/JS**  | Žádné závislosti, snazší auditování, rychlé     |
| Reverse proxy       | **nginx** (plánováno)    | HTTPS terminace, statický obsah                 |

---

## Bezpečnostní principy

1. **Frontend nekomunikuje přímo s DB** — výhradně přes REST API a WebSocket
2. **Žádná citlivá data** v kódu — konfigurace přes ENV proměnné
3. **UI nikdy nezobrazí stack trace** — přívětivé chybové hlášky
4. **Každá chyba je zalogována** s kontextem na serveru
5. Autentizace plánována v Fázi 6 (JWT + nginx HTTPS)

---

## Struktura repozitáře

```
machine_control_vizual/
├── backend/
│   ├── core/              # Doménové modely, schémata, run_tracker
│   ├── simulation/        # Simulátor stanic a kanálů
│   ├── mqtt/              # MQTTClientInterface (kontrakt pro swap)
│   ├── db/                # database.py, repository.py, run_repository.py
│   ├── api/               # machines.py (REST), websocket.py
│   ├── config.py
│   └── main.py
├── frontend/
│   ├── index.html
│   ├── css/               # variables.css, layout.css, components.css
│   └── js/                # api.js, state.js, components.js, history.js, dashboard.js
├── tests/
│   ├── unit/              # modely, simulátor, MQTT interface, run_tracker
│   └── integration/       # API endpointy (101 testů)
├── docs/
│   └── ARCHITECTURE.md
├── requirements.txt
├── pyproject.toml
└── ROADMAP.md
```

---

## Rychlý start

### Varianta A — UV (doporučeno)

```powershell
# 1. Synchronizace prostředí (vytvoří .venv a nainstaluje závislosti)
uv sync --extra dev

# 2. Spuštění vývojového serveru
uv run uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# 3. Otevři dashboard
# http://localhost:8000

# Spuštění testů
uv run pytest tests/ -v
```

### Varianta B — pip (alternativa bez UV)

```powershell
# 1. Vytvoření a aktivace virtuálního prostředí
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Instalace závislostí
pip install -r requirements.txt

# 3. Spuštění vývojového serveru
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# 4. Otevři dashboard
# http://localhost:8000

# Spuštění testů
pytest tests/ -v
```

---

## Licence

Interní firemní projekt — pouze pro interní použití.
