# Changelog

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.

## [0.2.0] - 2026-12-02

### Added
- **Split-Flap Timetable Card (`custom:ctm-timetable-card`):** scheda Lovelace integrata e auto-registrata in stile tabellone a palette Solari, con editor visuale nativo, animazione meccanica 3D, badge colori ufficiali linee CTM, countdown live in secondi sotto al minuto (`59S`, `58S`...) e supporto singola fermata o multi-entità.
- **Sensore aggregato "Prossima partenza"** (`{stop_id}_next_departure`) per ogni fermata, con l'elenco cronologico unificato di tutte le linee (`departures`) pronto per alimentare la card con 1 sola entità.
- **Nuovi sensori per corsa `#1` e corsa `#2`:**
  - Attivo di default: **Corsa successiva (`#2`)** (`TIMESTAMP`) per ogni linea monitorata.
  - Disabilitati di default (attivabili con 1 click dal Device): **Orario pianificato (`#1`)**, **Destinazione (`#1`)**, **Ritardo in minuti (`#1`)**, **Corsa successiva pianificata (`#2`)** e **Destinazione successiva (`#2`)**.
- Attributi arricchiti sul sensore principale di linea (`scheduled_time`, `delay_minutes`, `next_time`, `next_scheduled_time`, `next_headsign`, `next_is_realtime`, `next_delay_minutes`, `route_text_color`).

## [0.1.0] - 2026-12-01

### Added
- Prima release dell'integrazione **CTM Cagliari Bus** (`ctm_cagliari`) per Home Assistant.
- Acquisizione del feed GTFS statico ufficiale di CTM SpA (`ctmcagliari.it/open_data/GTFS.zip`) con cache SQLite locale condivisa e aggiornamento automatico ogni 24 ore (`ETag` / `Last-Modified`).
- Supporto opzionale agli orari in tempo reale tramite **BusOne GTFS-RT** (`trip-updates.json`) con client condiviso e fallback automatico allo statico.
- Config Flow guidato (ricerca fermata per nome o codice palina, selezione fermata, filtro linee e attivazione real-time) e Options Flow.
- Un Device per fermata con un sensore `timestamp` dedicato per ciascuna linea (con minuti rimanenti, destinazione, ritardo e lista prossimi passaggi negli attributi) più sensori diagnostici (sorgente dati e ultimo aggiornamento GTFS).
- Traduzioni complete in italiano e inglese, diagnostica HA e suite di test unitari e live.
