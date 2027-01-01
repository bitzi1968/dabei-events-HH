def scrape(venue, fetch):
    for u in ["https://www.shmh.de/ausstellungen/standort/alle/aktuell/", "https://www.shmh.de/ausstellungen/standort/alle/ausblick/",
              "https://markk-hamburg.de/ausstellungen/", "https://markk-hamburg.de/",
              "https://www.barlach-haus.de/ausstellungen/", "https://www.barlach-haus.de/"]:
        try:
            fetch.get(u, strip=True)
        except Exception as e:
            print(u, e)
    return []
