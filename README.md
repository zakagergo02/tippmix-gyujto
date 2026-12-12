# tippmix-gyujto

Napi automatikus odds-gyűjtés (GitHub Actions; az indítást Claude ütemezett feladatai végzik: napi futás 09:26, közeli gyűjtés óránként):

1. **Tippmix** (`tippmix_gyujto.py`): a következő 24 óra focimeccsei, minden piac (népszerű, gólok, szögletek, lapok, félidő) → `tippmix_adatok/`
2. **Pinnacle** (`pinnacle_gyujto.py`, OddsPapi ingyenes csomag): a tegnapi meccsek Pinnacle-árai a Tippmix-mentés pillanatában + záróodds → `pinnacle_adatok/`
   - `parositas_*.csv`: melyik Tippmix-meccs melyik OddsPapi-meccsel lett párosítva

3. **Elemzés** (`elemzes.py`): minden párosított Tippmix-oddsra kiszámolja, mennyivel drágább/olcsóbb a Pinnacle árrés nélküli záróáránál → `elemzes/ertek_*.csv.gz`, napi összesítő: `elemzes/napi_osszesito.csv`
   - érték = Tippmix odds × Pinnacle valódi esély − 1 (pozitív = a Tippmix ad többet a piacnál)
   - lapoknál a két iroda számolása eltérhet (piros lap), ezt óvatosan kell kezelni

4. **Közeli gyűjtés** (`kozeli.yml`, óránként, egész nap – Claude ütemezett feladata indítja): a következő 3 órában kezdődő meccsek Tippmix-oddsai, csak a Pinnacle-lel párosítható piacok → `tippmix_adatok/tippmix_*_kozeli.csv.gz`
   - célja: látszik-e előny kezdés előtt 1–3 órával, és késik-e a Tippmix, amikor a Pinnacle mozdul
   - az elemzés idősávonként összesít: `elemzes/idosav_osszesito.csv`; a `napi_osszesito.csv` továbbra is csak a reggeli gyűjtésből készül

Kézi futtatás: Actions fül → „Tippmix gyűjtés” vagy „Pinnacle kézi futtatás” → Run workflow.
A `ODDSPAPI_KEY` titkos változóként van beállítva (Settings → Secrets → Actions).
