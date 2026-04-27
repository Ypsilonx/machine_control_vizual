# MachineViz — Monitoring zkušebny v reálném čase

> Interní monitorovací dashboard pro zkušebnu zátěžových testů.
> Zobrazuje stanice (`zkusobna-st01..st10`) s testovacími kanály — stav testu, DUT, progress, ETA.

---

## Co systém řeší

Technici a vedoucí zkušebny chtějí vidět **bez osobní přítomnosti u stanice**, v jakém stavu jsou probíhající zátěžové testy:

### Stav stanice (`StationStatus`)

| Stav       | Barva LED  | Popis                                       |
|------------|------------|---------------------------------------------|
| `ONLINE`   | 🟢 zelená  | Stanice komunikuje, vše v pořádku           |
| `DEGRADED` | 🟡 žlutá   | Stanice dostupná, ale část kanálů má problém |
| `OFFLINE`  | 🔵 tmavá   | Stanice nedostupná / agent neběží           |

### Stav kanálu (`ChannelStatus`)

| Stav      | Popis                                     |
|-----------|-------------------------------------------|
| `RUNNING` | Test aktivně běží                         |
| `IDLE`    | DUT vložen, test čeká na spuštění         |
| `FAULT`   | Chyba testu — vyžaduje zásah             |
| `PAUSED`  | Test pozastaven operátorem                |
| `DONE`    | Test dokončen (splněn cílový počet cyklů) |
| `EMPTY`   | Kanál prázdný                             |

---

## Přehled architektury

```
╔══════════════════════════════════════════════════════════════╗
║              ZKUŠEBNA — Stanicea zkusobna-st01..st10         ║
║                                                              ║
║  ┌────────────────┐  ┌────────────────┐  ┌────────────────┐ ║
║  │  st01 (4 kan.) │  │  st02 (4 kan.) │  │  st10 (2 kan.) │ ║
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

## Komponenty systému

### 1. `backend/simulation/` — simulátor stanic *(aktivní nyní)*
- Generuje realistická stavová data pro 10 stanic
- Každá stanice má 2–5 testovacích kanálů s DUT, progress a ETA
- Implementuje `MQTTClientInterface` — swap za reálného agenta bez dotyku API

### 2. `machine-agent` — reálný agent *(Fáze 5 — budoucnost)*
- Daemon na stanici zkušebny (Python nebo jiný jazyk)
- Čte stav testu ze stanice (soubor / TCP socket / named pipe)
- Publikuje `MQTTStatusPayload` na centrální server
- Odesílá heartbeat každých 30 sekund

### 3. `backend/` — FastAPI server (Python 3.13)
- Přijímá data od simulátoru / MQTT agenta
- Ukládá historii přechodů do SQLite databáze
- Poskytuje REST API a **WebSocket** pro real-time push
- Servíruje statický frontend

### 4. `frontend/` — webový dashboard (vanilla HTML/CSS/JS)
- Karty stanic s LED indikátory
- Real-time aktualizace přes WebSocket
- Drag & drop přemístění karet na mapě haly
- Detail stanice — kanály s progress bary a ETA
- Industriální dark theme, bez externích CSS frameworků

---

## Technologický stack

| Komponenta        | Technologie              | Zdůvodnění                                      |
|-------------------|--------------------------|-------------------------------------------------|
| Backend           | **Python 3.13 / FastAPI**| Rychlý vývoj, async, Pydantic validace          |
| Databáze (MVP)    | **SQLite / aiosqlite**   | Nulová instalace, WAL mode pro async přístup    |
| Databáze (produkce) | **PostgreSQL**         | Škálovatelnost, lepší dotazy nad historií       |
| Simulátor         | **Python (interní)**     | Swap za reálný MQTT agent bez dotyku API        |
| Frontend          | **Vanilla HTML/CSS/JS**  | Žádné závislosti, snazší auditování, rychlé     |
| Reverse proxy     | **nginx** (plánováno)    | HTTPS terminace, statický obsah                 |

---

## Bezpečnostní principy

1. **Frontend nekomunikuje přímo s DB** — výhradně přes REST API a WebSocket
2. **Žádná citlivá data** v kódu — konfigurace přes ENV proměnné
3. **UI nikdy nezobrazí stack trace** — přívětivé chybové hlášky
4. **Každá chyba je zalogována** s kontextem na serveru
5. Autentizace plánována v Fázi 4 (JWT + nginx HTTPS)

---

## Struktura repozitáře

```
machine_control_vizual/
├── machine-agent/          # Rust: agent na PLC stanicích
│   ├── src/
│   │   ├── main.rs
│   │   ├── config.rs       # Konfigurace agenta (IP brokeru, ID stroje...)
│   │   ├── state_reader.rs # Čtení stavu řídicí aplikace
│   │   ├── mqtt_client.rs  # MQTT publish logika
│   │   └── service.rs      # Windows Service wrapper
│   └── Cargo.toml
│
├── machine-server/         # Rust: backend server
│   ├── src/
│   │   ├── main.rs
│   │   ├── config.rs
│   │   ├── mqtt_subscriber.rs
│   │   ├── db/             # SQLx migrace a dotazy
│   │   ├── api/            # Axum handlery (REST + WS)
│   │   └── watchdog.rs     # Detekce OFFLINE strojů
│   └── Cargo.toml
│
├── machine-dashboard/      # Web frontend
│   ├── index.html
## Struktura repozitáře

```
machine_control_vizual/
├── backend/
│   ├── core/           # Doménové modely, stavové automaty, schémata
│   ├── simulation/     # Simulátor stanic a kanálů
│   ├── mqtt/           # MQTTClientInterface (kontrakt pro swap za reálný klient)
│   ├── db/             # Databázová vrstva (repository pattern)
│   ├── api/            # REST endpointy + WebSocket
│   ├── config.py
│   └── main.py
├── frontend/
│   ├── index.html
│   ├── css/            # variables.css, layout.css, components.css
│   └── js/             # api.js, state.js, components.js, dashboard.js
├── tests/
│   ├── unit/
│   └── integration/
├── docs/
│   └── ARCHITECTURE.md
├── requirements.txt
├── pyproject.toml
└── ROADMAP.md
```

---

## Rychlý start

```powershell
# 1. Aktivace virtuálního prostředí
.\.venv\Scripts\Activate.ps1

# 2. Instalace závislostí
.\.venv\Scripts\pip install -r requirements.txt

# 3. Spuštění vývojového serveru
.\.venv\Scripts\uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000

# 4. Otevři dashboard
# http://localhost:8000

# Testy
.\.venv\Scripts\pytest tests/ -v
```

---

## Licence

Interní firemní projekt — pouze pro interní použití.
