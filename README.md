# tippmix-gyujto

Napi automatikus odds-gyűjtés (GitHub Actions, minden nap 10:00 magyar idő):

1. **Tippmix** (`tippmix_gyujto.py`): a következő 24 óra focimeccsei, minden piac (népszerű, gólok, szögletek, lapok, félidő) → `tippmix_adatok/`
2. **Pinnacle** (`pinnacle_gyujto.py`, OddsPapi ingyenes csomag): a tegnapi meccsek Pinnacle-árai a Tippmix-mentés pillanatában + záróodds → `pinnacle_adatok/`
   - `parositas_*.csv`: melyik Tippmix-meccs melyik OddsPapi-meccsel lett párosítva

3. **Elemzés** (`elemzes.py`): minden párosított Tippmix-oddsra kiszámolja, mennyivel drágább/olcsóbb a Pinnacle árrés nélküli záróáránál → `elemzes/ertek_*.csv.gz`, napi összesítő: `elemzes/napi_osszesito.csv`
   - érték = Tippmix odds × Pinnacle valódi esély − 1 (pozitív = a Tippmix ad többet a piacnál)
   - lapoknál a két iroda számolása eltérhet (piros lap), ezt óvatosan kell kezelni

Kézi futtatás: Actions fül → „Tippmix gyűjtés” vagy „Pinnacle kézi futtatás” → Run workflow.
A `ODDSPAPI_KEY` titkos változóként van beállítva (Settings → Secrets → Actions).
