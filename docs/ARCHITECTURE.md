# ARCHITECTURE — MachineViz

> Technická specifikace systému. Tento dokument je živý — aktualizuj ho při každém zásadním rozhodnutí.

---

## 1. Způsob čtení stavu řídicí aplikace

Toto je **klíčové rozhodnutí**, které musíš udělat jako první. Agent na PLC stanici musí nějak zjistit, v jakém stavu je řídicí aplikace. Máš několik možností:

### Možnost A — Stav jako soubor (doporučeno pro začátek)
Řídicí aplikace zapíše stav do souboru, agent soubor čte.

```
C:\ProgramData\PlantApp\status.json
```
```json
{
  "state": "RUNNING",
  "program_name": "Linka_1_v2.3",
  "updated_at": "2026-04-15T08:23:11Z",
  "operator": "Jan Novak"
}
```

**Výhody:** Minimální zásah do řídicí aplikace, jednoduché.  
**Nevýhody:** Riziko zastaralých dat pokud aplikace zamrzne bez aktualizace souboru.

---

### Možnost B — Lokální TCP socket (robustní)
Řídicí aplikace naslouchá na `127.0.0.1:9999`, agent se připojí a pošle dotaz.

```
Agent → "GET_STATUS\n"
Aplikace → {"state": "RUNNING", "program": "Linka_1", ...}
```

**Výhody:** Čerstvá data vždy, detekce zamrznutí (timeout = problém).  
**Nevýhody:** Vyžaduje úpravu řídicí aplikace.

---

### Možnost C — Named Pipe (Windows-only, spolehlivé)
Řídicí aplikace otevře named pipe `\\.\pipe\MachineStatus`, agent čte.

**Výhody:** Nativní Windows IPC, velmi rychlé.  
**Nevýhody:** Pouze Windows, složitější implementace.

---

### Možnost D — Monitoring procesu (fallback)
Agent jen kontroluje, zda řídicí proces (EXE) běží. Bez stavu, jen RUNNING/OFFLINE.

**Výhody:** Nevyžaduje žádné úpravy řídicí aplikace.  
**Nevýhody:** Nerozlišuje FAULT, MAINTENANCE, STOPPED — pouze zda EXE existuje.

---

### Doporučení
**Začni s Možností D** (monitoring procesu) pro okamžitý výsledek.  
**Cíl je Možnost A nebo B** pro plnou funkcionalitu stavů.  
Kombinace: D jako fallback, A/B jako primární zdroj.

---

## 2. MQTT topic struktura

```
machines/
├── {machine_id}/
│   ├── status          ← aktuální stav (JSON)
│   ├── heartbeat       ← timestamp posledního ping
│   └── info            ← metadata stroje (jméno, verze agenta...)
```

### Příklady témat
```
machines/linkaA-pc01/status
machines/linkaA-pc01/heartbeat
machines/hala3-pc07/status
```

### Formát zprávy `status`
```json
{
  "machine_id": "linkaA-pc01",
  "state": "RUNNING",
  "program_name": "Program_v2.3",
  "state_since": "2026-04-15T06:00:00Z",
  "agent_version": "1.2.0",
  "extra": {
    "operator": "Jan Novak"
  }
}
```

### Formát zprávy `heartbeat`
```json
{
  "machine_id": "linkaA-pc01",
  "timestamp": "2026-04-15T08:23:11Z",
  "agent_uptime_secs": 3721
}
```

---

## 3. Databázové schéma (SQLite/PostgreSQL)

### Tabulka `machines`
```sql
CREATE TABLE machines (
    id          TEXT PRIMARY KEY,       -- "linkaA-pc01"
    display_name TEXT NOT NULL,          -- "Linka A - Stanice 1"
    location    TEXT,                   -- "Hala 3"
    group_name  TEXT,                   -- "Linka A"
    created_at  TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
```

### Tabulka `machine_states`
```sql
CREATE TABLE machine_states (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    machine_id  TEXT NOT NULL REFERENCES machines(id),
    state       TEXT NOT NULL,          -- RUNNING|STOPPED|FAULT|MAINTENANCE|OFFLINE
    program_name TEXT,
    operator    TEXT,
    recorded_at TIMESTAMP NOT NULL,
    agent_version TEXT
);
CREATE INDEX idx_machine_states_machine_id ON machine_states(machine_id);
CREATE INDEX idx_machine_states_recorded_at ON machine_states(recorded_at);
```

### Tabulka `machine_current` (snapshot pro rychlý přístup)
```sql
CREATE TABLE machine_current (
    machine_id      TEXT PRIMARY KEY REFERENCES machines(id),
    state           TEXT NOT NULL,
    program_name    TEXT,
    operator        TEXT,
    last_seen       TIMESTAMP NOT NULL,   -- poslední heartbeat
    state_since     TIMESTAMP NOT NULL,   -- kdy začal aktuální stav
    agent_version   TEXT
);
```

---

## 4. REST API endpoints

### Stroje
| Method | Endpoint                          | Popis                              |
|--------|-----------------------------------|------------------------------------|
| GET    | `/api/v1/machines`                | Seznam strojů s aktuálním stavem   |
| GET    | `/api/v1/machines/{id}`           | Detail jednoho stroje              |
| GET    | `/api/v1/machines/{id}/history`   | Historie stavů (s paginací)        |
| POST   | `/api/v1/machines`                | Přidat nový stroj (admin)          |
| PATCH  | `/api/v1/machines/{id}`           | Upravit metadata stroje (admin)    |

### WebSocket
| Endpoint          | Popis                                          |
|-------------------|------------------------------------------------|
| `ws://host/ws`    | Push notifikace při každé změně stavu stroje   |

### Příklad WebSocket zprávy (server → klient)
```json
{
  "event": "state_changed",
  "machine_id": "linkaA-pc01",
  "display_name": "Linka A - Stanice 1",
  "state": "FAULT",
  "previous_state": "RUNNING",
  "state_since": "2026-04-15T09:47:22Z"
}
```

---

## 5. Konfigurační soubor agenta (`config.toml`)

```toml
[agent]
machine_id = "linkaA-pc01"          # Unikátní ID stroje
display_name = "Linka A - Stanice 1"
publish_interval_secs = 30          # Jak často odesílat stav
heartbeat_interval_secs = 30        # Jak často odesílat heartbeat

[mqtt]
broker_host = "192.168.1.100"       # IP centrálního serveru
broker_port = 1883
client_id = "agent-linkaA-pc01"
keepalive_secs = 60
reconnect_delay_secs = 5

[state_reader]
method = "file"                     # "file" | "tcp" | "process"

[state_reader.file]
path = "C:\\ProgramData\\PlantApp\\status.json"
stale_after_secs = 120              # Pokud soubor starší → OFFLINE

# [state_reader.tcp]
# host = "127.0.0.1"
# port = 9999
# timeout_secs = 5

# [state_reader.process]
# executable_name = "PlantControl.exe"

[logging]
level = "info"                      # "debug" | "info" | "warn" | "error"
file = "C:\\ProgramData\\MachineAgent\\agent.log"
max_size_mb = 50
```

---

## 6. Konfigurační soubor serveru (`config.toml`)

```toml
[server]
host = "0.0.0.0"
port = 8080
static_dir = "./machine-dashboard"

[mqtt]
broker_host = "127.0.0.1"          # Mosquitto běží na stejném serveru
broker_port = 1883
client_id = "machine-server"

[database]
url = "sqlite://./data/machinewatch.db"
# url = "postgres://user:pass@localhost/machinewatch"

[watchdog]
offline_after_secs = 90             # Bez heartbeatu → OFFLINE

[auth]
jwt_secret_env = "JWT_SECRET"       # Načíst z env proměnné, ne z config!
token_expiry_secs = 86400           # 24 hodin
```

---

## 7. Stavový automat agenta

```
             ┌─────────────────────────────┐
             │          UNKNOWN             │
             │    (start, čtení stavu)      │
             └──────────────┬──────────────┘
                            │
              ┌─────────────┼──────────────┐
              │             │              │
              ▼             ▼              ▼
          RUNNING        STOPPED        FAULT
              │             │              │
              └──────┬───── ┘──────────────┘
                     │
                 MAINTENANCE
                     │
              ┌──────┴──────┐
              │   OFFLINE    │ ← agent ztratí spojení / heartbeat timeout
              └─────────────┘
```

Přechody z/do jakéhokoli stavu jsou povoleny — řídicí aplikace rozhoduje.

---

## 8. Sequence diagram: normální operace

```
PLC-PC (Agent)          MQTT Broker         Backend Server      Dashboard (Browser)
      │                      │                     │                    │
      │──── CONNECT ─────────▶│                     │                    │
      │◀─── CONNACK ──────────│                     │                    │
      │                      │◀──── SUBSCRIBE ──────│                    │
      │                      │                     │                    │
      │──── PUBLISH status ──▶│                     │                    │
      │                      │──── DELIVER ────────▶│                    │
      │                      │                     │── Uložit do DB ──▶ │
      │                      │                     │── WS push ──────────▶│
      │                      │                     │                    │◀── LED aktualizace
      │                      │                     │                    │
      │──── PUBLISH heartbeat▶│                     │                    │
      │                      │──── DELIVER ────────▶│                    │
      │                      │                     │── Reset watchdog    │
```

---

## 9. Detekce výpadku (watchdog)

Backend server sleduje čas posledního heartbeatu od každého agenta.  
Spustí se timer per-machine. Pokud uplyne `offline_after_secs` sekund bez heartbeatu:

1. Stav stroje se nastaví na `OFFLINE`
2. Uloží se záznam do `machine_states`
3. Aktualizuje se `machine_current`
4. WebSocket push na všechny připojené klienty
5. (Fáze 3) Odesle se alert notifikace

---

## 10. Frontend LED komponenta (CSS)

```css
.led {
    width: 20px;
    height: 20px;
    border-radius: 50%;
    display: inline-block;
}

.led.running    { background: #22c55e; box-shadow: 0 0 8px #22c55e; }
.led.stopped    { background: #6b7280; }
.led.fault      { background: #ef4444; animation: blink 0.8s infinite; }
.led.maintenance{ background: #f59e0b; }
.led.offline    { background: #1f2937; border: 2px solid #374151; }

@keyframes blink {
    0%, 100% { opacity: 1; }
    50%       { opacity: 0.2; }
}
```

---

## 11. Bezpečnostní model

### Interní síť
- MQTT bez TLS (interní LAN, akceptovatelné riziko v1.0)
- MQTT bez autentizace nebo s username/password per-agent (Mosquitto ACL)
- Backend API bez autentizace pro GET endpointy z interní sítě (volitelné)

### Office přístup (Fáze 2)
- VPN tunel = šifrovaný kanál
- HTTPS + JWT pro všechny endpointy
- **Nikdy neexponovat MQTT broker přímo na internet**
- **Nikdy neexponovat databázi přímo na internet**

### Doporučení pro produkci (Fáze 5)
- MQTT přes TLS (port 8883) s klientskými certifikáty
- IP whitelist na MQTT broker (pouze PLC stanice)
- Pravidelná rotace JWT secret

---

## 12. Rust crate závislosti

### machine-agent (`Cargo.toml`)
```toml
[dependencies]
tokio          = { version = "1", features = ["full"] }
rumqttc        = "0.24"
serde          = { version = "1", features = ["derive"] }
serde_json     = "1"
toml           = "0.8"
tracing        = "0.1"
tracing-subscriber = "0.3"
windows-service = "0.6"   # Pouze pro Windows Service wrapper
anyhow         = "1"
```

### machine-server (`Cargo.toml`)
```toml
[dependencies]
tokio          = { version = "1", features = ["full"] }
axum           = { version = "0.7", features = ["ws"] }
rumqttc        = "0.24"
sqlx           = { version = "0.7", features = ["sqlite", "runtime-tokio", "chrono"] }
serde          = { version = "1", features = ["derive"] }
serde_json     = "1"
toml           = "0.8"
tracing        = "0.1"
tracing-subscriber = "0.3"
chrono         = { version = "0.4", features = ["serde"] }
tower-http     = { version = "0.5", features = ["fs", "cors"] }
jsonwebtoken   = "9"
anyhow         = "1"
```

---

## 13. IT checklist — kompletní seznam požadavků

Tento seznam předej IT oddělení.

### Fáze 1 (interní monitoring)

```
□ Přidělit statickou IP adresu pro centrální server
  Doporučeno: 192.168.x.50 nebo jiná volná adresa

□ Centrální server (fyzický PC nebo VM):
  - OS: Ubuntu 22.04 LTS nebo Debian 12 (doporučeno)
  - CPU: min. 2 jádra
  - RAM: min. 4 GB
  - Disk: min. 50 GB
  - Přístup SSH pro administraci

□ Firewall - pravidlo INBOUND na centrálním serveru:
  - Port 1883/TCP (MQTT) - zdroj: pouze IP adresy PLC stanic
  - Port 8080/TCP (HTTP dashboard) - zdroj: interní síť (volitelně celá LAN)

□ PLC stanice - oprávnění:
  - Možnost nainstalovat Windows Service (lokální admin)
  - Přístup k internetu NENÍ potřeba
  - Firewall OUTBOUND: povolit port 1883/TCP na IP centrálního serveru
```

### Fáze 2 (office přístup)

```
□ Office server nebo DMZ server:
  - OS: Ubuntu 22.04 LTS
  - CPU: min. 2 jádra, RAM: min. 2 GB
  - Veřejná nebo office IP adresa

□ WireGuard VPN tunel:
  - Propojení: interní server ↔ office server
  - Síť tunelu: 10.200.0.0/24 (příklad)
  - Interní server: 10.200.0.1
  - Office server: 10.200.0.2

□ DNS záznam pro dashboard:
  - Příklad: machinewatch.firma.cz → IP office serveru
  - Nebo interní DNS: machinewatch.firma.local → IP interního serveru

□ SSL certifikát:
  - Pro interní: self-signed nebo interní CA
  - Pro office: Let's Encrypt (pokud dostupný) nebo certifikát od IT

□ Firewall INBOUND na office serveru:
  - Port 443/TCP (HTTPS) - zdroj: office síť / dle potřeby
```
