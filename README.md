<p align="center">
  <img src="docs/images/icon.png" alt="CTM Cagliari Bus" width="110">
</p>

<h1 align="center">CTM Cagliari Bus</h1>

<p align="center">
  <strong>Fermate, linee, orari programmati (GTFS) e arrivi in tempo reale (GTFS-RT)<br>
  del trasporto pubblico CTM Cagliari per Home Assistant.</strong>
</p>

<p align="center">
  <a href="https://github.com/stardev-lab/ha-ctm/releases/latest"><img alt="Release" src="https://img.shields.io/github/v/release/stardev-lab/ha-ctm?label=Release&color=0B2C5D"></a>
  <a href="https://hacs.xyz/docs/faq/custom_repositories"><img alt="HACS Custom" src="https://img.shields.io/badge/HACS-Custom-41BDF5?logo=homeassistantcommunitystore&logoColor=fff"></a>
  <a href="https://www.home-assistant.io/"><img alt="Home Assistant 2025.1+" src="https://img.shields.io/badge/Home_Assistant-2025.1%2B-18BCF2?logo=homeassistant&logoColor=fff"></a>
  <a href="LICENSE"><img alt="MIT License" src="https://img.shields.io/badge/License-MIT-5CB85C"></a>
</p>

---

Integrazione custom per **Home Assistant** (HACS) dedicata al trasporto pubblico **CTM Cagliari**.
Acquisisce fermate, linee e orari programmati dal feed **GTFS statico ufficiale di CTM SpA** e — opzionalmente — gli arrivi in **tempo reale (GTFS-RT)** tramite **BusOne Proxy**, con fallback automatico agli orari programmati.

> **Disclaimer:** Questo è un progetto comunitario **non ufficiale** e non affiliato a CTM SpA o al Comune di Cagliari. Tutti i dati provengono dal feed pubblico Open Data GTFS di CTM SpA e, opzionalmente, dal proxy open data BusOne.

## Caratteristiche

- **Configurazione da UI (Config Flow):** cerca qualsiasi fermata CTM per nome (es. *Matteotti*, *Diaz*) o codice palina (es. *2168*), seleziona la fermata e filtra opzionalmente le linee da monitorare.
- **Un Device per fermata, sensori completi per corsa `#1` e `#2`:**
  - **Attivi di default:** sensore aggregato **Prossima partenza** (tabellone cronologico dell'intera fermata), più **Linea X** (`#1`) e **Linea X — Corsa successiva** (`#2`) come `TIMESTAMP` (Home Assistant mostra *"tra X minuti"* senza scrivere nel recorder ogni minuto).
  - **Attivabili con 1 click (disabilitati di default):** *Orario pianificato* (`#1` e `#2`), *Destinazione / headsign* (`#1` e `#2`) e *Ritardo* (`min`).
- **Split-Flap Timetable Card integrata (`custom:ctm-timetable-card`):** registrata automaticamente all'avvio di Home Assistant con editor visuale, stile tabellone a palette Solari, colori ufficiali delle linee CTM, animazione 3D meccanica e countdown live in secondi sotto al minuto (`59S`, `58S`...).
- **Cache GTFS SQLite condivisa:** un solo download del feed ufficiale CTM (~3 MB) ogni 24 ore con supporto `ETag`/`Last-Modified`, condiviso tra tutte le fermate configurate.
- **Real-Time opzionale via BusOne:** una singola richiesta JSON condivisa tra tutte le fermate configurate (intervallo configurabile, default 60s), con fallback trasparente al GTFS statico in caso di indisponibilità.
- **Sensori diagnostici:** stato sorgente dati (`realtime`, `static_fallback`, `static_only`) e data/ora dell'ultimo aggiornamento GTFS.
- **Traduzioni:** Italiano e Inglese.

## Scheda Lovelace Split-Flap

La scheda **`CTM Cagliari Split-Flap Timetable`** viene registrata automaticamente in Home Assistant (nessuna risorsa manuale da aggiungere) ed è configurabile direttamente dall'editor visuale oppure via YAML:

```yaml
type: custom:ctm-timetable-card
entity: sensor.2168_diaz_cronta_prossima_partenza
max_rows: 6
show_clock: true
show_canceled: true
animate_flaps: true
```

Puoi anche filtrare solo alcune linee (`routes: ["1", "10"]`) oppure combinare più fermate vicine passando `entities: [...]`.

## Installazione tramite HACS

1. Apri **HACS** → **Integrazioni** → menu in alto a destra → **Repository personalizzati**.
2. Aggiungi `https://github.com/stardev-lab/ha-ctm` con categoria **Integrazione**.
3. Installa **CTM Cagliari Bus** e riavvia Home Assistant.
4. Vai su **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → CTM Cagliari Bus**.

## Fonti dati e attribuzione

- **GTFS Statico:** [CTM SpA Open Data](https://www.ctmcagliari.it/open_data/GTFS.zip) (licenza Creative Commons Attribuzione 3.0 Italia).
- **GTFS-RT (opzionale):** [BusOne Proxy](https://proxy.busone.app/) (`trip-updates.json`, uso personale/non-profit).

## Sviluppo e test

```bash
pip install aiohttp pytest ruff
pytest -m "not live"
ruff check .
```

Per eseguire anche i test sui feed live:

```bash
pytest -m live
```
