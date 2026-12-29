# dabei · Kultur in Hamburg

Private WebApp, die täglich das Programm Hamburger Spielstätten einsammelt (Musik, Bühne,
Vorträge & Lesungen, Comedy, Party, Ausstellungen) und nach Zeitraum, Kategorie und persönlichem Geschmack filtert.

## Wie es funktioniert (ohne laufende Kosten)

- **Sammeln:** `.github/workflows/scrape.yml` läuft täglich auf GitHub Actions und ruft
  `scraper/run.py` auf. Die Spielstätten stehen in `scraper/venues.yaml` (große Häuser und kleine Bühnen).
- **Erkennen:** Zuerst strukturierte Daten (schema.org JSON-LD, Microdata, iCal), sonst eine
  Heuristik für Listen mit Datum + Titel. Für schwierige Seiten gibt es eigene Parser in `scraper/adapters/`.
- **Anzeigen:** `docs/` ist eine statische WebApp (kein Build-Schritt), ausgeliefert über GitHub Pages.
  Ergebnis liegt in `docs/data/events.json`, der Abrufstatus je Spielstätte in `docs/data/status.json`.
- **Geschmack:** Profil, 👍/👎-Bewertungen und Merkliste liegen im localStorage des Browsers
  und lassen sich als JSON exportieren.

## Funktionen

- Zeiträume: heute, diese Woche, nächstes Wochenende, 4 Wochen, langfristig, konkretes Datum
- Last Minute: heute & morgen, mit Links zu Restkarten (Ticketbörse der Spielstätte, TicketSwap, Websuche)
- Sortierung „Passt zu mir“: Kategorien, Stile, Lieblingsorte, Künstler-Stichworte und gelernte Bewertungen
- Ausstellungen mit Laufzeit statt Termin: „Läuft gerade“, „Endet bald“, „Demnächst“ und „Letzte Chance“ im Überblick
- Filter nach Größe der Spielstätte, Volltextsuche, Merkliste

## Lokal entwickeln

```bash
pip install -r scraper/requirements.txt
python scraper/run.py --only knust,logo      # einzelne Spielstätten abrufen
python scraper/run.py --offline              # aus debug/snapshots parsen
cd docs && python -m http.server 8000        # App unter http://localhost:8000
```

Neue Spielstätte: Eintrag in `scraper/venues.yaml` ergänzen. Klappt die automatische Erkennung nicht,
einen Adapter `scraper/adapters/<name>.py` mit `scrape(venue, fetch) -> list[dict]` anlegen.

## Später geplant

Wöchentlicher Newsletter, Push-Benachrichtigungen, Spotify-Geschmacksprofil, weitere Städte,
Ticketkauf. Die Datenstruktur (`events.json` mit stabilen Event-IDs) ist dafür ausgelegt.
