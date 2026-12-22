# Mijn aanbiedingen

## GitHub Pages
1. Maak een openbare GitHub-repository, bijvoorbeeld `mijn-aanbiedingen`.
2. Upload **alle bestanden inclusief `.github/workflows/update.yml`** in dezelfde mappenstructuur.
3. Ga naar **Settings > Pages > Build and deployment > Deploy from a branch**, kies `main` en `/ (root)` en klik **Save**.
4. Ga naar **Actions > Aanbiedingen controleren > Run workflow** om de eerste controle te starten.
5. Controleer **Settings > Actions > General > Workflow permissions**: voor automatische commits is `Read and write permissions` nodig, tenzij repositorybeleid dit blokkeert.
6. Open `https://GEBRUIKERSNAAM.github.io/mijn-aanbiedingen/`.

## Status en beperking
De site bevat een **historische, handmatig gecontroleerde selectie uit december 2026**. `update_offers.py` controleert elke nacht de vier officiële aanbiedingspagina's en schrijft de status naar `offers.json`, maar haalt **nog geen complete gevalideerde aanbiedingen** op. Het script publiceert bewust geen onbevestigde prijzen als aanbiedingen. Een automatische bronkoppeling is dus nog **niet productierijp**. Gebruik de prijzen in het HTML-bestand niet als actueel.

Voor echte live data zijn per supermarkt robuuste extractors of geautoriseerde feeds nodig, met geldigheidsdata, actievoorwaarden en productidentificatie. GitHub Actions is niet gegarandeerd exact om 02:15 UTC gestart.

Favorieten staan lokaal in de browser (`localStorage`) en synchroniseren niet tussen apparaten.
