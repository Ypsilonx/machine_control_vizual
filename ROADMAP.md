# ROADMAP — MachineViz

> Plán vývoje rozdělen do fází. Každá fáze je samostatně funkční celek — nepotřebuješ mít hotové vše najednou.
>
> **Stack:** Python 3.13 / FastAPI / aiosqlite / Pydantic v2 — simulátor místo reálného MQTT agenta dokud není hardware.

---

## ✅ Fáze 1 — MVP Backend (DOKONČENO)

**Cíl:** Plně funkční backend — doménový model, databáze, REST API, WebSocket, simulátor, testy.

### Dokončeno (duben 2026)

#### Doménový model (`backend/core/`)
- [x] `StationStatus`: `ONLINE` | `DEGRADED` | `OFFLINE` — stav celé stanice
- [x] `ChannelStatus`: `RUNNING` | `IDLE` | `FAULT` | `PAUSED` | `DONE` | `EMPTY` — stav jednoho kanálu
- [x] `TestChannel`: model kanálu s `dut_name`, `project_number`, `cycle_count`, `cycle_target`, `progress_pct`, `eta_seconds`
- [x] Stavové automaty `STATION_TRANSITIONS` a `CHANNEL_TRANSITIONS`
- [x] Schémata `MQTTStatusPayload` (station_status + channels[]) a `MQTTHeartbeatPayload`

#### Databáze (`backend/db/`)
- [x] Tabulky: `machines`, `machine_current` (s `channels_json`), `machine_history`, `test_channels`
- [x] Repository pattern — `MachineRepository` + `HistoryRepository`
- [x] WAL mode, aiosqlite, migrace při startu

#### Simulátor (`backend/simulation/`)
- [x] 10 stanic: `zkusobna-st01` .. `zkusobna-st10`
- [x] `ChannelSim` — simuluje průběh testu (cykly, progress, ETA)
- [x] `MachineSim` — orchestruje N kanálů per stanice, tick-based update
- [x] `MachineSimulator` — implementuje `MQTTClientInterface`, async smyčka

#### API (`backend/api/`)
- [x] `GET /api/machines` — seznam stanic s kanály
- [x] `GET /api/machines/{id}/history` — historie přechodů
- [x] `PUT /api/machines/{id}/position` — uložení pozice na mapě
- [x] `WebSocket /ws` — real-time push (station_status + channels[])

#### Testy
- [x] 84 testů — 100 % průchod
- [x] Unit: modely, simulátor, MQTT interface
- [x] Integrační: všechny API endpointy (happy path + error cases)

---

## ✅ Fáze 2 — MVP Frontend (DOKONČENO)

**Cíl:** Dashboard zobrazující nový doménový model — stanice + kanály v reálném čase.

### Dokončeno (duben 2026)

#### `frontend/js/state.js`
- [x] Nový typedef `MachineData` s `station_status` a `channels[]`
- [x] `applyStatusUpdate()` čte `wsPayload.station_status` (ne `status`)
- [x] `DEFAULT_POSITIONS` aktualizovány pro `zkusobna-st01..st10`
- [x] `getStateCounts()` počítá FAULT z kanálů (stanice s FAULT kanálem = FAULT v statistice)
- [x] `loadSnapshot()` normalizuje `state` → `station_status` (REST API vrací `state` z DB sloupce)

#### `frontend/js/components.js`
- [x] LED mapování pro stavy stanic: `ONLINE` | `OFFLINE` | `MAINTENANCE`
- [x] Kanálové mini-indikátory na kartě — tečka + název DUT + progress bar per kanál
- [x] Odstraněno `program_name` (v novém modelu neexistuje)
- [x] Nová funkce `showDetailModal()` — detail stanice s plnou tabulkou kanálů
- [x] Třída `has-fault` na kartě při FAULT kanálu (červený border bez změny station_status LED)

#### `frontend/js/dashboard.js`
- [x] Kliknutí na kartu otevře detail modal pro všechny stanice (nejen FAULT)
- [x] Header statistiky aktualizovány na nová ID: `stat-online`, `stat-fault`, `stat-maintenance`, `stat-offline`
- [x] `_onStatusUpdate` správně předává `station_status` a `channels[]` z WS payloadu

#### `frontend/css/`
- [x] Nová proměnná `--state-online`, `--glow-online`, kanálové barvy (`--channel-*`)
- [x] Výška karty zvětšena `90px → 150px` pro zobrazení kanálů
- [x] Nové třídy: `led--online`, `has-fault`, `.channel-dot`, `.channel-row`, `.channel-progress`
- [x] Plný design detailního modalu: `.modal--detail`, `.channel-table`, `.channel-badge`, `.progress-cell`
- [x] Header stats: 5 badges (RUNNING/STOPPED/...) → 4 badges (ONLINE/FAULT/MAINTENANCE/OFFLINE)

---

## Fáze 3 — Alerting a notifikace

**Cíl:** Systém aktivně upozorní na poruchu i bez otevřeného dashboardu.

### Úkoly
- [ ] Email notifikace při přechodu kanálu do `FAULT`
- [ ] Webhook (Teams / Slack) pro týmové notifikace
- [ ] Konfigurovatelné prahy: kolik minut ve stavu FAULT před alertem
- [ ] Tiché hodiny (noční směna vs. denní směna)
- [ ] Potvrzení alarmu z dashboardu (acknowledge)

---

## Fáze 4 — Autentizace a přístup

**Cíl:** Dashboard za přihlášením, role admin/read-only.

### Úkoly
- [ ] JWT autentizace — login endpoint, token middleware
- [ ] Role: `admin` (zápis pozic, konfigurace), `viewer` (jen čtení)
- [ ] Audit log přihlášení
- [ ] HTTPS (nginx reverse proxy, certifikát)

---

## Fáze 5 — Reálný MQTT agent

**Cíl:** Nahradit simulátor reálným agentem běžícím na stanici zkušebny.

### Úkoly
- [ ] Rozhodnout o způsobu čtení stavu testu ze stanice (soubor / TCP socket / named pipe)
- [ ] Napsat agenta — publikuje `MQTTStatusPayload` na topic `machines/{id}/status`
- [ ] Heartbeat každých 30 s — topic `machines/{id}/heartbeat`
- [ ] Automatický reconnect
- [ ] Watchdog na serveru: bez heartbeatu >90 s → `OFFLINE`
- [ ] Swap simulátoru za reálný MQTT klient (viz `MQTTClientInterface`)

---

## Fáze 6 — Rozšířená diagnostika

**Cíl:** Systém pomáhá reportovat a analyzovat výsledky testů.

### Úkoly
- [ ] Graf průběhu testu (cykly v čase) — Chart.js nebo D3
- [ ] Export výsledků do CSV / Excel
- [ ] Konfigurace stanic přes UI (počet kanálů, cílové cykly)
- [ ] Mobilní pohled (responzivní layout pro tablet)
- [ ] Podpora více závodů / lokalit

---

## Fáze 7 — Provozní vyspělost

**Cíl:** Systém je produkčně robustní.

### Úkoly
- [ ] Přechod z SQLite na PostgreSQL (migrace dat)
- [ ] Zálohování databáze (automatizovaný skript)
- [ ] Docker Compose deployment (server + nginx)
- [ ] Dokumentace pro administrátory a uživatele
- [ ] Penetrační test / bezpečnostní audit

---

## Technický dluh & backlog

- MQTT přes TLS (mTLS mezi agenty a brokerem)
- OPC-UA podpora (přímé čtení z řídicí jednotky)
- Multi-tenant (více závodů v jedné instalaci)
- Grafana integrace jako alternativní vizualizace

---

## Verzování

| Verze | Obsah                        |
|-------|------------------------------|
| v0.1  | Fáze 0 — PoC                 |
| v1.0  | Fáze 1 — MVP interní         |
| v1.5  | Fáze 2 — Office přístup      |
| v2.0  | Fáze 3 — Alerting            |
| v3.0  | Fáze 4 — Rozšířená diagnostika |
| v4.0  | Fáze 5 — Produkční vyspělost |
