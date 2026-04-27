# ROADMAP — MachineViz

> Plán vývoje rozdělen do fází. Každá fáze je samostatně funkční celek — nepotřebuješ mít hotové vše najednou.

---

## Fáze 0 — Příprava a proof of concept
**Cíl:** Ověřit, že celá komunikační linka funguje — od agenta přes broker až po zobrazení.  
**Odhadovaný rozsah:** 1–2 týdny

### Úkoly
- [ ] Nastavit MQTT broker Mosquitto lokálně na vývojovém PC
- [ ] Napsat minimální Rust agent: čte pevně daný stav, publikuje na MQTT
- [ ] Napsat minimální Rust server: subscribuje MQTT, tiskne do konzole
- [ ] Ověřit komunikaci agenta ↔ broker ↔ server na jednom PC
- [ ] Rozhodnout o způsobu čtení stavu z řídicí aplikace (viz ARCHITECTURE.md)
- [ ] Zvolit formát zpráv (JSON, MessagePack...)
- [ ] Definovat MQTT topic strukturu

### Výstup
Funkční pipeline: `agent → MQTT → server → výpis stavu v konzoli`

---

## Fáze 1 — MVP: Interní monitoring
**Cíl:** Systém běží v interní síti, zobrazuje stavy strojů v prohlížeči.  
**Závislosti na IT:** Centrální server se statickou IP, porty 1883 a 8080

### Úkoly

#### machine-agent
- [ ] Windows Service wrapper (`windows-service` crate)
- [ ] Konfigurace přes soubor `config.toml` (MQTT IP, port, machine ID, interval)
- [ ] Robustní čtení stavu řídicí aplikace (file / TCP / named pipe)
- [ ] MQTT publish se QoS 1
- [ ] Automatický reconnect při výpadku sítě
- [ ] Heartbeat zpráva každých 30 sekund
- [ ] Logování do souboru (ne do konzole — je to service)
- [ ] Instalátor / uninstaller service (PowerShell skript)

#### machine-server
- [ ] MQTT subscriber (všechny stroje najednou)
- [ ] SQLite databáze — migrace schématu (viz ARCHITECTURE.md)
- [ ] REST API: `GET /api/machines` — seznam strojů a jejich aktuální stav
- [ ] REST API: `GET /api/machines/{id}/history` — historie stavů
- [ ] WebSocket endpoint: push aktualizace při změně stavu
- [ ] Watchdog: pokud agent nepošle heartbeat >90s → stav `OFFLINE`
- [ ] Servírování statického frontendu ze složky `machine-dashboard/`

#### machine-dashboard
- [ ] Mřížka strojů s LED indikátory (CSS animace)
- [ ] Real-time aktualizace přes WebSocket (bez refreshe stránky)
- [ ] Název stroje, poslední aktualizace, uplynulý čas v aktuálním stavu
- [ ] Kliknutím na stroj → modal s historií stavů

#### Nasazení
- [ ] Dokumentace: instalace Mosquitto na Linux server
- [ ] Dokumentace: instalace machine-server jako systemd service
- [ ] Dokumentace: instalace machine-agent jako Windows Service na PLC PC

### Výstup
Dashboard dostupný na `http://<server-ip>:8080` z interní sítě

---

## Fáze 2 — Office přístup
**Cíl:** Dashboard dostupný z office sítě (s internetem) přes HTTPS.  
**Závislosti na IT:** WireGuard VPN tunel, server v office síti nebo DMZ, DNS záznam, SSL certifikát

### Úkoly

#### Síťová infrastruktura (IT oddělení)
- [ ] Konfigurace WireGuard tunelu: interní server ↔ office server
- [ ] DNS záznam pro office přístup (např. `machinewatch.firma.local`)
- [ ] SSL certifikát (interní CA nebo Let's Encrypt)

#### machine-bridge
- [ ] nginx konfigurace: reverse proxy na interní server přes VPN
- [ ] HTTPS terminace
- [ ] Základní autentizace (HTTP Basic Auth nebo JWT login stránka)
- [ ] Rate limiting na přihlašovací endpoint
- [ ] Logování přístupů

#### machine-server — rozšíření
- [ ] Uživatelské účty (admin, read-only)
- [ ] JWT autentizace pro API a WebSocket
- [ ] Audit log: kdo a kdy se přihlásil, kdo změnil konfiguraci

### Výstup
Dashboard dostupný na `https://machinewatch.firma.cz` s přihlášením

---

## Fáze 3 — Alerting a notifikace
**Cíl:** Systém aktivně upozorní na poruchu i bez otevřeného dashboardu.

### Úkoly
- [ ] Email notifikace při změně stavu na `FAULT`
- [ ] Webhook (Teams / Slack) pro týmové notifikace
- [ ] Konfigurovatelné prahy: kolik minut ve stavu FAULT před alertem
- [ ] Tiché hodiny (noční směna vs. denní směna)
- [ ] Potvrzení alarmu z dashboardu (acknowledge)
- [ ] Eskalace: pokud nikdo nepotvrdí do X minut → eskalovat

### Výstup
Technik dostane notifikaci na telefon/email bez nutnosti sledovat dashboard

---

## Fáze 4 — Rozšířená diagnostika
**Cíl:** Systém nejen zobrazuje stav, ale pomáhá diagnostikovat problémy.

### Úkoly
- [ ] Agenti reportují i systémové metriky (CPU, RAM, disk, teplota)
- [ ] Graf dostupnosti stroje (uptime za posledních 7/30 dní)
- [ ] Export dat do CSV/Excel (pro reporty managementu)
- [ ] Konfigurace skupin strojů (výrobní linky, haly)
- [ ] Zobrazení na půdorysu haly (mapa strojů)
- [ ] Podpora pro více závodů / lokalit
- [ ] Mobilní pohled (responzivní dashboard)

### Výstup
Plnohodnotný SCADA-lite monitoring systém

---

## Fáze 5 — Provozní vyspělost
**Cíl:** Systém je robustní, udržovatelný a bezpečný pro produkci.

### Úkoly
- [ ] Přechod z SQLite na PostgreSQL (migrace dat)
- [ ] Zálohování databáze (automatizovaný skript)
- [ ] Monitoring samotného monitorovacího systému (meta-health check)
- [ ] Automatické aktualizace agentů (centrálně spravovaná verze)
- [ ] Dokumentace pro administrátory
- [ ] Dokumentace pro uživatele dashboardu
- [ ] Penetrační test / bezpečnostní audit
- [ ] Disaster recovery plán

---

## Technický dluh & budoucí možnosti (backlog)

- Podpora Linux agentů (pro non-Windows PLC PC)
- MQTT přes TLS (mTLS mezi agenty a brokerem)
- Grafana integrace (alternativní vizualizace)
- OPC-UA podpora (přímé čtení z PLC bez řídicího PC)
- Multi-tenant (více závodů v jedné instalaci)
- Docker Compose deployment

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
