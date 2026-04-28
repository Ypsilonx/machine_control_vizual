# ARCHITECTURE — MachineViz

> Technická specifikace systému. Tento dokument je živý — aktualizuj ho při každém zásadním rozhodnutí.
>
> **Aktuální stack:** Python 3.13 / FastAPI / aiosqlite / Pydantic v2  
> **Doména:** Zkušebna — monitorování zátěžových testů na stanicích `zkusobna-st01..st10`

---

## 1. Způsob čtení stavu řídicí aplikace (budoucnost — Fáze 5)

Tato sekce se týká budoucího reálného agenta. Aktuálně běží **simulátor** (`backend/simulation/`), který generuje stavy stanic autonomně bez reálného hardware.

Až přijde čas nasadit reálného agenta na stanici zkušebny, zvažuj:

### Možnost A — Stav jako soubor *(doporučeno pro začátek)*
Řídicí SW stanice zapisuje stav do JSON souboru, agent čte periodicky.
- **Výhody:** Minimální zásah do řídicí aplikace.
- **Nevýhody:** Riziko zastaralých dat pokud aplikace zamrzne.

### Možnost B — Lokální TCP socket *(robustní)*
Řídicí SW naslouchá na `127.0.0.1:9999`, agent pošle dotaz a dostane odpověď.
- **Výhody:** Čerstvá data, detekce zamrznutí (timeout = problém).
- **Nevýhody:** Vyžaduje úpravu řídicí aplikace.

### Možnost C — Named Pipe *(Windows-only)*
- **Výhody:** Nativní Windows IPC, rychlé.
- **Nevýhody:** Složitější, pouze Windows.

**Doporučení:** Začni s Možností A pro rychlý výsledek, cílem je Možnost B pro plnou diagnostiku.

---

## 2. MQTT topic struktura

```
machines/
├── {machine_id}/
│   ├── status          ← aktuální stav stanice + kanály (JSON)
│   └── heartbeat       ← timestamp posledního ping
```

### Příklady témat
```
machines/zkusobna-st01/status
machines/zkusobna-st01/heartbeat
machines/zkusobna-st10/status
```

### Formát zprávy `status` — kontrakt (`backend/core/schemas.py`)
```json
{
  "machine_id": "zkusobna-st01",
  "station_status": "ONLINE",
  "note": null,
  "state_since": "2026-04-27T06:00:00Z",
  "timestamp": "2026-04-27T08:23:11Z",
  "channels": [
    {
      "channel_id": "slot-1",
      "status": "RUNNING",
      "dut_name": "Seat System A4-Pro",
      "project_number": "PRJ-2026-047",
      "cycle_count": 14500,
      "cycle_target": 50000,
      "progress_pct": 29.0,
      "eta_seconds": 82800
    },
    {
      "channel_id": "slot-2",
      "status": "EMPTY",
      "dut_name": null,
      "project_number": null,
      "cycle_count": 0,
      "cycle_target": 0,
      "progress_pct": 0.0,
      "eta_seconds": null
    }
  ]
}
```

### Formát zprávy `heartbeat`
```json
{
  "machine_id": "zkusobna-st01",
  "timestamp": "2026-04-27T08:23:11Z",
  "agent_uptime_secs": 3721
}
```

---

## 3. Doménový model — stavové hodnoty

### `StationStatus` — stav celé stanice
| Hodnota       | Popis                                                 |
|---------------|-------------------------------------------------------|
| `ONLINE`      | Stanice komunikuje, testy mohou běžet                 |
| `OFFLINE`     | Stanice nedostupná — agent neběží nebo watchdog timeout |
| `MAINTENANCE` | Stanice plánovaně mimo provoz                         |

Přechody: `OFFLINE ↔ ONLINE ↔ MAINTENANCE`

### `ChannelStatus` — stav jednoho testovacího kanálu
| Hodnota     | Popis                                                   |
|-------------|----------------------------------------------------------|
| `RUNNING`   | Test aktivně běží, cykly přibývají                      |
| `STOPPED`   | Test pozastaven nebo čeká na spuštění                   |
| `FAULT`     | Chyba testu — vyžaduje fyzický zásah na stanici         |
| `COMPLETED` | Test úspěšně dokončen (dosažen `cycle_target`)          |

---

## 4. Databázové schéma (SQLite — aktuální)

Migrace probíhá automaticky při startu serveru v `backend/db/database.py`.

### Tabulka `machines`
```sql
CREATE TABLE machines (
    id           TEXT PRIMARY KEY,    -- "zkusobna-st01"
    display_name TEXT NOT NULL,       -- "Zkušebna — Stanice 01"
    pos_x        REAL,                -- Pozice na mapě dashboardu (%)
    pos_y        REAL,
    created_at   TEXT NOT NULL
);
```

### Tabulka `machine_current` *(snapshot pro rychlý přístup)*
```sql
CREATE TABLE machine_current (
    machine_id   TEXT PRIMARY KEY REFERENCES machines(id),
    state        TEXT NOT NULL,       -- StationStatus hodnota
    note         TEXT,
    state_since  TEXT NOT NULL,       -- ISO 8601 UTC
    last_seen    TEXT NOT NULL        -- ISO 8601 UTC
);
```

### Tabulka `machine_states` *(historie přechodů stavů)*
```sql
CREATE TABLE machine_states (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id    TEXT NOT NULL REFERENCES machines(id),
    state         TEXT NOT NULL,
    note          TEXT,
    channels_json TEXT,               -- JSON snapshot kanálů při přechodu
    recorded_at   TEXT NOT NULL
);
CREATE INDEX idx_states_machine_id  ON machine_states(machine_id);
CREATE INDEX idx_states_recorded_at ON machine_states(recorded_at);
```

### Tabulka `test_runs` *(každý testovací běh na kanálu)*
```sql
CREATE TABLE test_runs (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id           TEXT NOT NULL REFERENCES machines(id),
    channel_id           TEXT NOT NULL,
    project_number       TEXT,
    dut_name             TEXT,
    started_at           TEXT NOT NULL,
    ended_at             TEXT,
    final_status         TEXT,                 -- ChannelStatus při ukončení
    duration_running_s   REAL NOT NULL DEFAULT 0,
    duration_stopped_s   REAL NOT NULL DEFAULT 0,
    duration_fault_s     REAL NOT NULL DEFAULT 0,
    cycle_count_start    INTEGER NOT NULL DEFAULT 0,
    cycle_count_end      INTEGER
);
```

### Tabulka `test_run_events` *(přechody stavů uvnitř běhu)*
```sql
CREATE TABLE test_run_events (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id     INTEGER NOT NULL REFERENCES test_runs(id),
    status     TEXT NOT NULL,
    started_at TEXT NOT NULL,
    ended_at   TEXT
);
```

### Tabulka `test_channels`
```sql
CREATE TABLE test_channels (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id      TEXT NOT NULL REFERENCES machines(id),
    channel_id      TEXT NOT NULL,    -- "slot-1", "slot-2", ...
    status          TEXT NOT NULL,    -- ChannelStatus hodnota
    dut_name        TEXT,
    project_number  TEXT,
    cycle_count     INTEGER DEFAULT 0,
    cycle_target    INTEGER DEFAULT 0,
    progress_pct    REAL DEFAULT 0.0,
    eta_seconds     INTEGER,
    updated_at      TEXT NOT NULL,
    UNIQUE(machine_id, channel_id)
);
```

---

## 5. REST API endpoints *(aktuální)*

### Stanice
| Method | Endpoint                                        | Popis                                             |
|--------|-------------------------------------------------|---------------------------------------------------|
| GET    | `/api/machines`                                 | Seznam stanic s aktuálním stavem + kanály         |
| GET    | `/api/machines/{id}/history`                    | Historie přechodů stavů stanice (`limit`)         |
| PATCH  | `/api/machines/{id}/position`                   | Uložení pozice na mapě — drag & drop              |
| GET    | `/api/machines/{id}/channels/{ch}/runs`         | Historie testovacích běhů pro kanál               |
| GET    | `/api/runs`                                     | Globální přehled běhů — všechny stanice, filtr    |

### Parametry `GET /api/runs`
| Parametr     | Typ    | Výchozí | Popis                                  |
|--------------|--------|---------|----------------------------------------|
| `machine_id` | string | —       | Filtrovat na konkrétní stanici         |
| `limit`      | int    | 50      | Počet záznamů na stránku               |
| `offset`     | int    | 0       | Přeskočit prvních N záznamů            |

### WebSocket
| Endpoint       | Popis                                               |
|----------------|-----------------------------------------------------|
| `ws://host/ws` | Push notifikace při každé změně stavu stanice       |

### Příklad WebSocket zprávy (server → klient)
```json
{
  "type": "status_update",
  "data": {
    "machine_id": "zkusobna-st01",
    "station_status": "ONLINE",
    "note": null,
    "state_since": "2026-04-27T06:00:00Z",
    "timestamp": "2026-04-27T08:23:11Z",
    "channels": [
      {
        "channel_id": "slot-1",
        "status": "RUNNING",
        "dut_name": "Seat System A4-Pro",
        "project_number": "PRJ-2026-047",
        "cycle_count": 14500,
        "cycle_target": 50000,
        "progress_pct": 29.0,
        "eta_seconds": 82800
      }
    ]
  }
}
```

### Příklad odpovědi GET `/api/machines`
```json
{
  "data": [
    {
      "id": "zkusobna-st01",
      "display_name": "Zkušebna — Stanice 01",
      "pos_x": 15.0,
      "pos_y": 20.0,
      "state": "ONLINE",
      "note": null,
      "state_since": "2026-04-27T06:00:00Z",
      "last_seen": "2026-04-27T08:23:11Z",
      "channels": [...]
    }
  ],
  "error": null
}
```


---

## 6. Konfigurace serveru (`backend/config.py`)

```python
# Nastavení přes environment proměnné nebo .env soubor
DB_PATH          = "machinviz.db"
TICK_INTERVAL    = 5.0      # sekund — jak často simulátor aktualizuje stavy
OFFLINE_TIMEOUT  = 90.0     # sekund — bez heartbeatu → OFFLINE
HOST             = "0.0.0.0"
PORT             = 8000
```

---

## 7. Stavový automat

### Stanice (`StationStatus`)
```
OFFLINE ←→ ONLINE ←→ MAINTENANCE
```

### Kanál (`ChannelStatus`)
```
STOPPED → RUNNING → COMPLETED
             ↓
           FAULT
             ↓
          STOPPED (po zásahu operátora)
```

### Logika sledování testovacích běhů (`backend/core/run_tracker.py`)
- Nový RUNNING s project_number → otevře se nový `test_run`
- Přechod RUNNING → STOPPED / FAULT → zaznamená event, běh zůstane otevřený
- Přechod do COMPLETED → uzavře běh s `final_status = COMPLETED`
- Změna `project_number` → uzavře starý běh, otevře nový
- OFFLINE → běh zůstane otevřený (neuzavírá se automaticky)

---

## 8. Sequence diagram: normální operace (simulátor)

```
Simulator (tick)          Backend (main.py)       Database         Dashboard (Browser)
      │                         │                    │                    │
      │── on_status callback ──▶│                    │                    │
      │                         │── upsert_current ─▶│                    │
      │                         │── insert_history ──▶│                    │
      │                         │── ws.broadcast ────────────────────────▶│
      │                         │                    │                    │◀── LED update
      │                         │                    │                    │
                    HTTP GET /api/machines ──────────────────────────────▶│
                         │◀── SELECT machines + machine_current ──────────│
                         │── JSON response ────────────────────────────▶ │
```

---

## 9. Bezpečnostní model

### Aktuální (MVP — interní síť)
- Backend bez autentizace (interní LAN, akceptovatelné riziko v1.0)
- CORS omezit na origin dashboardu pokud nasazeno na dedikovaném serveru
- Žádné citlivé vstupy přes API (pouze pozice stanic)

### Plánované (Fáze 4)
- JWT autentizace pro všechny endpointy
- HTTPS přes nginx reverse proxy
- MQTT přes TLS (port 8883) s klientskými certifikáty
- **Nikdy neexponovat SQLite soubor přímo**

---

## 10. Struktura repozitáře

```
machine_control_vizual/
├── backend/
│   ├── core/
│   │   ├── models.py        # StationStatus, ChannelStatus, TestChannel
│   │   ├── schemas.py       # MQTTStatusPayload, MQTTHeartbeatPayload
│   │   └── run_tracker.py   # Čistá logika detekce přechodů běhů (bez I/O)
│   ├── simulation/
│   │   ├── machine_sim.py   # ChannelSim + MachineSim
│   │   └── simulator.py     # MachineSimulator (MQTTClientInterface)
│   ├── mqtt/
│   │   └── interface.py     # MQTTClientInterface — kontrakt pro swap
│   ├── db/
│   │   ├── database.py      # Inicializace, migrace, 6 tabulek
│   │   ├── repository.py    # MachineRepository, StateRepository
│   │   └── run_repository.py # RunRepository — CRUD nad test_runs/events
│   ├── api/
│   │   ├── machines.py      # REST endpointy (+ GET /api/runs)
│   │   └── websocket.py     # WebSocket správce + endpoint
│   ├── config.py
│   └── main.py              # Kompozice, lifespan, startup
├── frontend/
│   ├── index.html
│   ├── css/
│   │   ├── variables.css    # CSS custom properties (barvy, rozměry)
│   │   ├── layout.css       # Header, mapa, modal, history-view
│   │   └── components.css   # Karty stanic, kanálové indikátory
│   └── js/
│       ├── api.js           # WebSocket + REST volání (jediný síťový modul)
│       ├── state.js         # In-memory stav stanic, normalizace dat
│       ├── components.js    # DOM: karty, modal, záložky, história kanálu
│       ├── history.js       # Pohled Historie — lazy load, filtr, stránkování
│       └── dashboard.js     # Inicializace, drag & drop, přepínání pohledů
├── tests/
│   ├── unit/
│   │   ├── test_core_models.py
│   │   ├── test_simulator.py
│   │   ├── test_mqtt_interface.py
│   │   └── test_run_tracker.py
│   └── integration/
│       └── test_api_machines.py
└── docs/
    └── ARCHITECTURE.md
```
