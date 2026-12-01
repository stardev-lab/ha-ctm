# Changelog

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.

## [0.1.0] - 2026-12-01

### Added
- Prima release dell'integrazione **CTM Cagliari Bus** (`ctm_cagliari`) per Home Assistant.
- Acquisizione del feed GTFS statico ufficiale di CTM SpA (`ctmcagliari.it/open_data/GTFS.zip`) con cache SQLite locale condivisa e aggiornamento automatico ogni 24 ore (`ETag` / `Last-Modified`).
- Supporto opzionale agli orari in tempo reale tramite **BusOne GTFS-RT** (`trip-updates.json`) con client condiviso e fallback automatico allo statico.
- Config Flow guidato (ricerca fermata per nome o codice palina, selezione fermata, filtro linee e attivazione real-time) e Options Flow.
- Un Device per fermata con un sensore `timestamp` dedicato per ciascuna linea (con minuti rimanenti, destinazione, ritardo e lista prossimi passaggi negli attributi) più sensori diagnostici (sorgente dati e ultimo aggiornamento GTFS).
- Traduzioni complete in italiano e inglese, diagnostica HA e suite di test unitari e live.
