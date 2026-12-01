# CTM Cagliari Bus (`ha-ctm`)

Integrazione custom per **Home Assistant** (HACS) dedicata al trasporto pubblico **CTM Cagliari**.
Acquisisce fermate, linee e orari programmati dal feed **GTFS statico ufficiale di CTM SpA** e — opzionalmente — gli arrivi in **tempo reale (GTFS-RT)** tramite **BusOne Proxy**, con fallback automatico agli orari programmati.

## Caratteristiche

- **Configurazione da UI (Config Flow):** cerca qualsiasi fermata CTM per nome (es. *Matteotti*, *Diaz*) o codice palina (es. *2168*), seleziona la fermata e filtra opzionalmente le linee da monitorare.
- **Un Device per fermata, un sensore per linea:** ogni linea che transita in quella fermata ha un sensore dedicato `timestamp` (Home Assistant mostra nativamente *"tra X minuti"* senza scrivere nel recorder ogni minuto).
- **Attributi ricchi:** `minutes_to_arrival`, `is_realtime`, `delay_seconds`, `headsign` (destinazione), `route_short_name`, `route_long_name`, `route_color`, `stop_id`, `stop_code`, `stop_name` e `upcoming` (lista dei prossimi passaggi con stato eventuali corse cancellate/saltate).
- **Cache GTFS SQLite condivisa:** un solo download del feed ufficiale CTM (~3 MB) ogni 24 ore con supporto `ETag`/`Last-Modified`, condiviso tra tutte le fermate configurate.
- **Real-Time opzionale via BusOne:** una singola richiesta JSON condivisa tra tutte le fermate configurate (intervallo configurabile, default 60s), con fallback trasparente al GTFS statico in caso di indisponibilità.
- **Sensori diagnostici:** stato sorgente dati (`realtime`, `static_fallback`, `static_only`) e data/ora dell'ultimo aggiornamento GTFS.
- **Traduzioni:** Italiano e Inglese.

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
