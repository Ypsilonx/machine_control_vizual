# ROADMAP — MachineViz

> Plan vyvoje rozdeleny do fazi. Kazda faze je samostatne funkcni celek.
>
> **Aktualni stack:** Python 3.13 / FastAPI / aiosqlite / Pydantic v2
> **Simulator** nahradi realny MQTT agent ve Fazi 5.

---

## Faze 1 — MVP Backend (DOKONCENO, duben 2026)

**Cil:** Plne funkcni backend — domenovy model, databaze, REST API, WebSocket, simulator, testy.

### Domenovy model (backend/core/)
- [x] StationStatus: ONLINE | OFFLINE | MAINTENANCE
- [x] ChannelStatus: RUNNING | STOPPED | FAULT | COMPLETED
- [x] Schemata MQTTStatusPayload (station_status + channels[]) a MQTTHeartbeatPayload
- [x] MQTTClientInterface — kontrakt pro swap simulator vs realny MQTT klient

### Databaze (backend/db/)
- [x] Tabulky: machines, machine_current, machine_states, test_channels
- [x] Repository pattern — MachineRepository, StateRepository
- [x] WAL mode, aiosqlite, migrace pri startu

### Simulator (backend/simulation/)
- [x] 10 stanic: zkusobna-st01 az zkusobna-st10, kazda 1-3 kanaly
- [x] ChannelSim — simuluje pribeh testu (cykly, progress, ETA)
- [x] MachineSimulator — implementuje MQTTClientInterface, async tick smycka

### API (backend/api/)
- [x] GET /api/machines — seznam stanic s kanaly
- [x] GET /api/machines/{id}/history — historie prechodu stavu
- [x] PATCH /api/machines/{id}/position — ulozeni pozice na mape (drag and drop)
- [x] WebSocket /ws — real-time push (station_status + channels[])

### Testy
- [x] 84 testu — 100% pruchod
- [x] Unit: modely, simulator, MQTT interface
- [x] Integracni: API endpointy (happy path + error cases)

---

## Faze 2 — MVP Frontend (DOKONCENO, duben 2026)

**Cil:** Dashboard zobrazujici stanice a kanaly v realnem case na mape haly.

- [x] Industrialni dark theme — vanilla CSS, zadne frameworky
- [x] Karty stanic s LED indikatory a mini-teckami kanalu
- [x] Drag and drop premisteni karet na mape haly + persistentni pozice
- [x] Detail modal — zalozky Detail / Historie, tabulka kanalu s progress bary a ETA
- [x] Real-time WebSocket aktualizace (state.js, api.js)
- [x] Statistiky v headeru: ONLINE / PORUCHA / UDRZBA / OFFLINE

---

## Faze 3 — Alerting a UX (DOKONCENO, duben 2026)

**Cil:** System aktivne upozorni na poruchu i bez neustaeleho sledovani dashboardu.

- [x] Blikajici titulek stranky pri FAULT kanalu (viditelny v zalozce prohlizece)
- [x] Push notifikace prohlizece (Web Notifications API) pri prvnim vyskytu FAULT
- [x] Badge Hotovo v headeru — pocet kanalu ve stavu COMPLETED (modra)
- [x] Zamek poloh — tlacitko v headeru zaranuje nechtanemu pretazeni karet
- [x] Sledovani testovacich behu — tabulky test_runs + test_run_events v DB
- [x] RunRepository — CRUD nad behy; RunTracker — cista detekce prechodu
- [x] GET /api/machines/{id}/channels/{ch}/runs — historie behu per kanal
- [x] Zalozka Historie v detailu stanice — prehled ukoncenych i probihajicich behu
- [x] 96 testu — 100% pruchod (+ 12 unit testu RunTracker)

---

## Faze 4 — Globalni pohled Historie (DOKONCENO, duben 2026)

**Cil:** Celostrankoby prehled testovacich behu ze vsech stanic bez nutnosti otevirat detail kazde stanice.

- [x] Prepinac pohledu v headeru — Mapa vs Historie (bez reload stranky)
- [x] Pohled Historie — chronologicka tabulka behu ze vsech 10 stanic
- [x] Probiehajici behy zvyrazneny a razeny pred ukoncene
- [x] Filtr dle stanice — dropdown pro zobrazeni jedne nebo vsech stanic
- [x] Strankovani — tlacitko Nacist dalsi (50 zaznamu/stranka, akumulativni)
- [x] GET /api/runs — novy endpoint s filtrem machine_id, limit, offset
- [x] history.js — novy frontend modul (lazy init, XSS-safe renderovani)
- [x] 101 testu — 100% pruchod (+ 5 integracnich testu pro /api/runs)

---

## Faze 5 — Realny MQTT agent

**Cil:** Nahradit simulator realnym agentem bezicim na stanici zkusobny.

### Ukoly
- [ ] Rozhodnout o zpusobu cteni stavu ze stanice: JSON soubor / TCP socket / named pipe
- [ ] Napsat agenta — publikuje MQTTStatusPayload na topic machines/{id}/status
- [ ] Heartbeat kazde 30 s — topic machines/{id}/heartbeat
- [ ] Automaticky reconnect MQTT klienta
- [ ] Watchdog na serveru: bez heartbeatu >90 s -> OFFLINE
- [ ] Swap simulatoru za realny MQTT klient (viz MQTTClientInterface)

---

## Faze 6 — Autentizace a pristup

**Cil:** Dashboard za prihlasenim, role admin/read-only.

### Ukoly
- [ ] JWT autentizace — login endpoint, token middleware
- [ ] Role: admin (zapis pozic, konfigurace), viewer (jen cteni)
- [ ] Audit log prihlaseni
- [ ] HTTPS (nginx reverse proxy, certifikat)

---

## Faze 7 — Rozsirena diagnostika

**Cil:** System pomaha reportovat a analyzovat vysledky testu.

### Ukoly
- [ ] Graf prubenu testu (cykly v case)
- [ ] Export vysledku do CSV / Excel
- [ ] Konfigurace stanic pres UI (pocet kanalu, cilove cykly)
- [ ] Mobilni / tabletovy pohled (responsivni layout)

---

## Faze 8 — Provozni vyspelost

**Cil:** System je produkne robustni a nasaditelny.

### Ukoly
- [ ] Prechod z SQLite na PostgreSQL
- [ ] Docker Compose deployment (server + nginx)
- [ ] Zalohovani databaze (automatizovany skript)
- [ ] Penetracni test / bezpecnostni audit
- [ ] Dokumentace pro administratory a uzivatele

---

## Technic dluh & backlog

- MQTT pres TLS (mTLS mezi agenty a brokerem)
- OPC-UA podpora (prime cteni z ridici jednotky)
- Multi-tenant (vice zavodu v jedne instalaci)

---

## Verzovani

| Verze | Obsah                                         | Stav       |
|-------|-----------------------------------------------|------------|
| v1.0  | Faze 1+2 — MVP backend + frontend            | Vydano     |
| v1.5  | Faze 3 — Alerting, test runs, UX             | Vydano     |
| v2.0  | Faze 4 — Globalni pohled Historie            | Vydano     |
| v2.5  | Faze 5 — Realny MQTT agent                   | Planovano  |
| v3.0  | Faze 6 — Autentizace                         | Planovano  |
| v4.0  | Faze 7+8 — Diagnostika + provozni vyspelost  | Planovano  |
