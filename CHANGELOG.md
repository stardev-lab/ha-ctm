# Changelog

Tutte le modifiche rilevanti a questo progetto sono documentate in questo file.

## [0.2.5] - 2026-12-16

### Improved
- **Layout Split-Flap Card perfezionato (`ctm-timetable-card.js`):**
  - Sostituite le `@media` query con **`@container` query** sulla card e aggiunta **misurazione reale della colonna `DESTINAZIONE`** (`getBoundingClientRect` + `ResizeObserver`) per mostrare sempre un numero esatto di palette intere senza tagli a metà a nessuna larghezza (incluso 460px su dashboard HA desktop).
  - Palette rese più compatte (**`16×21px`**, `-25%` altezza e `-10%` larghezza) mantenendo il font a `14px` e il badge linea allineato a `21px`, così entrano più righe e più caratteri di destinazione per schermata.
  - Intestazione prima colonna aggiornata da `LIN` a **`LINEA`** e titoli di colonna ingranditi (`11.5px` bold) per una migliore leggibilità.

## [0.2.4] - 2026-12-16

### Fixed
- **Rilevamento feed BusOne vuoto (`entity: []`):** quando BusOne Proxy risponde HTTP 200 ma con 0 corse attive su tutta la rete, il sensore diagnostico `data_source` passa automaticamente a `static_fallback` (con log singolo `WARNING` e `INFO` al ripristino).
- **Indicatore `STATIC` giallo nella Split-Flap Card:** in modalità `static_fallback` l'intestazione della card mostra un pallino fisso giallo e la scritta gialla `STATIC` invece del pallino verde `LIVE`.

## [0.2.3] - 2026-12-14

### Improved (Home Assistant Best Practices / Quality Scale)
- **Recorder leggero (`_unrecorded_attributes`):** esclusi dal database storico Recorder gli attributi ad alta frequenza di aggiornamento (`departures`, `upcoming`, `minutes_to_arrival`) senza alterare il funzionamento live di card, template e automazioni.
- **API HA 2025+ (`entry.runtime_data` e `config_entry`):** passaggio esplicito di `config_entry=entry` a `DataUpdateCoordinator` e migrazione del coordinator della singola fermata su `entry.runtime_data`.
- **Zero I/O bloccante sull'event loop:** caricamento lazy dei metadati GTFS e controlli filesystem in `gtfs.py` e `frontend.py` eseguiti esclusivamente in thread executor.
- **Log puliti (`log-when-unavailable`):** in caso di indisponibilità di BusOne GTFS-RT viene scritto un solo `WARNING` all'ingresso in fallback e un `INFO` al ripristino, evitando spam nei log ogni 60 secondi.
- **Cache fuori dai backup (`hass.config.cache_path`) + `PARALLEL_UPDATES = 0`:** il database SQLite rigenerabile viene salvato nella directory cache di Home Assistant invece che in `.storage`.

## [0.2.2] - 2026-12-14

### Fixed (HACS Default Readiness)
- **Sicurezza HTML (XSS) nella Lovelace card:** aggiunto escaping HTML (`escapeHtml`) su tutti i valori interpolati in `innerHTML` nella Split-Flap Card e nel relativo editor visuale (`ctm-timetable-card.js`).
- **Privacy nella diagnostica:** aggiunta redazione automatica (`async_redact_data`) di `title`, `stop_id`, `stop_code` e `stop_name` in `diagnostics.py` per non esporre la posizione della fermata nei report diagnostici.
- **Localizzazione IT/EN della card:** intestazioni di colonna, stato vuoto, badge (`PROGR.`/`SCHED.`, `SALT.`/`SKIP.`) ed editor visuale si adattano automaticamente alla lingua di Home Assistant (`hass.language`).

## [0.2.1] - 2026-12-03

### Fixed
- **Deduplicazione corse GTFS con `service_id` sovrapposti:** risolto il bug che duplicava le corse (generando coppie LIVE + `PROGR.` nella Split-Flap Card e facendo coincidere corsa attuale e corsa successiva) quando il feed GTFS di CTM conteneva più `service_id` attivi sullo stesso giorno/orario.
- **Deduplicazione di sicurezza nella Split-Flap Card:** in caso di entità multiple/sovrapposte, la card deduplica per `(linea, orario pianificato, tabellone)` privilegiando sempre il dato real-time.
- **Calcolo dinamico palette destinazione (`ResizeObserver`):** evita il taglio a metà dell'ultima paletta sul bordo destro nelle card strette.

### Changed
- Rinominati i sensori di testa corsa in italiano da `destinazione` a **`tabellone`** (`Linea {route} tabellone` e `Linea {route} tabellone corsa successiva`).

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
