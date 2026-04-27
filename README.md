# MachineViz — Centralizovaný monitoring stavu strojů

> Interní monitorovací systém pro průmyslové sítě: sledování stavu PLC řídicích stanic v reálném čase, s volitelným přemostěním do office sítě a zobrazením přes webový prohlížeč.

---

## Co systém řeší

Firma provozuje PC stanice, které řídí PLC. Technik nebo vedoucí výroby chce vědět **bez osobní přítomnosti u stroje**, v jakém stavu stroj je:

| Stav         | Barva LED | Popis                                  |
|--------------|-----------|----------------------------------------|
| `RUNNING`    | 🟢 zelená | Program běží, stroj vyrábí             |
| `STOPPED`    | ⚫ šedá   | Program zastaven (plánovaně)           |
| `FAULT`      | 🔴 červená (bliká) | Porucha, vyžaduje zásah         |
| `MAINTENANCE`| 🟡 žlutá  | Plánovaná údržba                       |
| `OFFLINE`    | 🔵 tmavá  | Stanice nedostupná / agent neběží      |

---

## Přehled architektury

```
╔══════════════════════════════════════════════════════════════╗
║                    INTERNÍ SÍŤ (LAN)                         ║
║                                                              ║
║  ┌─────────────┐   ┌─────────────┐   ┌─────────────┐        ║
║  │ PLC-PC #1   │   │ PLC-PC #2   │   │ PLC-PC #N   │        ║
║  │ ┌─────────┐ │   │ ┌─────────┐ │   │ ┌─────────┐ │        ║
║  │ │  Agent  │ │   │ │  Agent  │ │   │ │  Agent  │ │        ║
║  │ │ (Rust)  │ │   │ │ (Rust)  │ │   │ │ (Rust)  │ │        ║
║  │ └────┬────┘ │   │ └────┬────┘ │   │ └────┬────┘ │        ║
║  └──────┼──────┘   └──────┼──────┘   └──────┼──────┘        ║
║         └────────────┬────┘                 │               ║
║                      │  MQTT (TCP 1883)      │               ║
║                      └──────────┬────────────┘               ║
║                                 ▼                            ║
║                    ┌─────────────────────┐                   ║
║                    │    Central Server    │                   ║
║                    │  ┌───────────────┐  │                   ║
║                    │  │ MQTT Broker   │  │                   ║
║                    │  │ (Mosquitto)   │  │                   ║
║                    │  └───────┬───────┘  │                   ║
║                    │          │          │                   ║
║                    │  ┌───────▼───────┐  │                   ║
║                    │  │  Backend API  │  │                   ║
║                    │  │  (Rust/Axum)  │  │                   ║
║                    │  └───────┬───────┘  │                   ║
║                    │          │          │                   ║
║                    │  ┌───────▼───────┐  │                   ║
║                    │  │   Database    │  │                   ║
║                    │  │  (SQLite/PG)  │  │                   ║
║                    │  └───────────────┘  │                   ║
║                    └─────────┬───────────┘                   ║
║                              │  WebSocket + HTTP             ║
║                    ┌─────────▼───────────┐                   ║
║                    │   Web Dashboard     │                   ║
║                    │ (interní přístup)   │                   ║
║                    └─────────────────────┘                   ║
╚══════════════════════════════════════════════════════════════╝
                              │
                    ══════════╪══════════
                    WireGuard VPN Tunnel
                    ══════════╪══════════
                              │
╔══════════════════════════════════════════════════════════════╗
║                   OFFICE SÍŤ (internet)                      ║
║                              │                               ║
║                    ┌─────────▼───────────┐                   ║
║                    │    Office Bridge    │                   ║
║                    │  (nginx / Rust)     │                   ║
║                    └─────────┬───────────┘                   ║
║                              │  HTTPS                        ║
║                    ┌─────────▼───────────┐                   ║
║                    │   Web Dashboard     │                   ║
║                    │  (office přístup)   │                   ║
║                    └─────────────────────┘                   ║
╚══════════════════════════════════════════════════════════════╝
```

---

## Komponenty systému

### 1. `machine-agent` — agent na každé PLC stanici
- Tiny Rust daemon (Windows Service)
- Čte stav řídicí aplikace (soubor / TCP socket / named pipe / ENV)
- Publikuje stav přes **MQTT** na centrální server
- Odesílá heartbeat každých N sekund
- Pokud agent selže → centrální server to pozná jako `OFFLINE`

### 2. `machine-broker` — MQTT broker (Mosquitto)
- Běží na centrálním serveru
- Standardní open-source broker, nulová licence
- Přijímá zprávy od agentů
- Perzistentní session, QoS 1 (doručení garantováno)

### 3. `machine-server` — backend server (Rust / Axum)
- Subscribuje se na MQTT broker
- Ukládá historii stavů do databáze
- Poskytuje REST API a **WebSocket** pro dashboard
- Detekuje výpadek agenta (timeout heartbeatu → stav `OFFLINE`)
- Případně odesílá notifikace (email, Webhook)

### 4. `machine-dashboard` — webový dashboard
- Přístupný z interní sítě i z office sítě
- LED indikátory pro každý stroj (CSS animace)
- Real-time aktualizace přes WebSocket
- Historie stavů, časové grafy
- Konfigurační panel (názvy strojů, skupiny, prahy alertů)

### 5. `machine-bridge` — přemostění do office sítě
- WireGuard VPN tunel (nastaví IT oddělení)
- nginx nebo Rust reverse proxy na office straně
- HTTPS + autentizace (JWT / Basic Auth)

---

## Technologický stack

| Komponenta          | Technologie           | Zdůvodnění                                         |
|---------------------|-----------------------|----------------------------------------------------|
| Agent               | **Rust** + `rumqttc`  | Malá binárka, nulový overhead, Windows Service     |
| MQTT Broker         | **Mosquitto**         | Průmyslový standard, open-source, spolehlivý       |
| Backend             | **Rust** + `axum`     | Výkon, bezpečnost paměti, async I/O                |
| Databáze (MVP)      | **SQLite** + `sqlx`   | Nulová instalace, pro začátek ideální              |
| Databáze (produkce) | **PostgreSQL**        | Škálovatelnost, lepší dotazy nad historií          |
| Frontend            | **HTML/CSS/JS** nebo **Svelte** | Jednoduché LED indikátory, real-time WS  |
| VPN tunel           | **WireGuard**         | Moderní, rychlý, minimální konfigurace             |
| Reverse proxy       | **nginx**             | Standardní řešení, SSL terminace                   |

---

## Co budeš potřebovat od IT oddělení

### Povinné (fáze 1 — interní monitoring)

- [ ] **Jeden dedikovaný server** (nebo VM) na interní síti
  - Linux (Ubuntu/Debian doporučeno) nebo Windows Server
  - Min. 2 CPU, 4 GB RAM, 50 GB disk
  - Statická IP adresa v interní síti
- [ ] **Otevřený port 1883** (MQTT) na interním firewallu
  - Pouze pro komunikaci z PLC stanic na centrální server
  - Pouze interní, ne přes internet
- [ ] **Otevřený port 8080** (nebo 80/443) pro webový dashboard
  - Přístup z interní sítě pro prohlížeč
- [ ] **Oprávnění instalovat software** na PLC stanice
  - Instalace Windows Service (Rust agent binárka)
  - Spuštění jako SYSTEM nebo dedikovaný účet

### Volitelné (fáze 2 — office přístup)

- [ ] **WireGuard VPN tunel** mezi interní a office sítí
  - Propojení dvou serverů (interní ↔ office)
  - Nebo L2TP/IPSec pokud WireGuard není možný
- [ ] **Server v office síti** (nebo DMZ)
  - Nginx/proxy server
  - Statická veřejná/office IP nebo hostname
- [ ] **SSL certifikát** pro HTTPS (Let's Encrypt pokud je internet)
- [ ] **DNS záznam** pro přístup přes název (`machinewatch.firma.cz`)

---

## Bezpečnostní principy

1. **MQTT broker** v interní síti — žádný přístup z internetu
2. **Agenti** komunikují pouze jednosměrně (publish), nenaslouchají
3. **Backend API** je chráněn autentizací (JWT tokeny)
4. **VPN tunel** šifruje veškerý traffic mezi sítěmi
5. **Dashboard** je za HTTPS a přihlášením
6. Žádná citlivá data (hesla, klíče) nejsou v kódu — konfigurace přes ENV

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
│   ├── style.css
│   ├── app.js              # WebSocket + LED logika
│   └── assets/
│
├── machine-bridge/         # (fáze 2) Office proxy
│   ├── src/
│   └── Cargo.toml
│
├── deploy/                 # Konfigurace nasazení
│   ├── mosquitto.conf
│   ├── nginx.conf
│   ├── wireguard/
│   └── systemd/
│
├── docs/                   # Dokumentace
│   ├── ARCHITECTURE.md
│   └── IT_CHECKLIST.md
│
├── README.md
└── ROADMAP.md
```

---

## Rychlý start (bude doplněno)

```bash
# 1. Naklonuj repozitář
git clone ...

# 2. Postav agenta
cd machine-agent && cargo build --release

# 3. Naklonuj konfiguraci
cp machine-agent/config.example.toml machine-agent/config.toml
# Edituj: MQTT broker IP, Machine ID, port řídicí aplikace

# 4. Spusť server
cd machine-server && cargo run

# 5. Otevři dashboard
# http://<server-ip>:8080
```

---

## Licence

Interní firemní projekt — pouze pro interní použití.
