# Hoogvliet toevoegen aan de bestaande boodschappenwebsite

Upload naar de root van `schefbar/boodschappen`:
- `index.html` (behoudt Dirk, categorieën, favorieten en boodschappenlijst)
- `update_hoogvliet.py` (nieuwe, afzonderlijke scraper)
- `hoogvliet_offers.json` (startbestand)
- `hoogvliet_audit.json` (startbestand)

Vervang daarnaast `.github/workflows/update.yml` door de inhoud van `update.yml` uit dit pakket. Zet `update.yml` dus **niet** in de root.

Start daarna in GitHub **Actions > Supermarkt aanbiedingen ophalen > Run workflow**.

Bekijk `hoogvliet_audit.json`: `recognized` geeft de herkende aanbiedingen en `unrecognized` de onzekere productkaarten. Als er geen betrouwbare aanbieding wordt gevonden, blijft `hoogvliet_offers.json` leeg en worden er geen verzonnen prijzen gepubliceerd. De Dirk-scraper `update_offers.py` blijft ongewijzigd.

**Status:** experimentele eerste versie. De live HTML van Hoogvliet kon niet rechtstreeks in de ontwikkelomgeving worden getest. De officiële aanbiedingenpagina bevat ook 1+1 gratis, prijsranges en gecombineerde aanbiedingen. Deze worden nog niet allemaal verwerkt. De eerste GitHub-run dient om de exacte structuur te onderzoeken.
