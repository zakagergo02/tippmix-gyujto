"""
Tippmix (TippmixPro) odds-gyűjtő – foci, meccs előtti oddsok, niche piacokkal.

Mit csinál:
  1. Lekéri a TippmixPro összes foci-bajnokságát.
  2. Kiválasztja a következő X órában kezdődő meccseket.
  3. Meccsenként lementi ezeket a piaccsoportokat:
     Népszerű, Gólok, Szögletek, Lapok, Félidő.
  4. Az eredményt CSV-be írja: tippmix_adatok/tippmix_ÉÉÉÉ-HH-NN_ÓÓPP.csv

Futtatás (próba, csak 3 meccs):   python tippmix_gyujto.py --proba
Futtatás (teljes, 24 óra előre):  python tippmix_gyujto.py
Futtatás (közeli, óránkénti):      python tippmix_gyujto.py --orak 3 --kozeli
  (csak a Pinnacle-lel párosítható piacokat menti, a fájlnév végén "_kozeli")
Telepítés egyszer:                 pip install websockets
"""
import argparse
import asyncio
import csv
import gzip
import json
import time
from datetime import datetime
from pathlib import Path

import websockets

try:  # magyar idő akkor is, ha a gép (pl. GitHub szerver) más időzónában fut
    from zoneinfo import ZoneInfo
    TZ = ZoneInfo("Europe/Budapest")
except Exception:
    TZ = None


def ido(ms=None):
    return datetime.fromtimestamp(ms / 1000, TZ) if ms is not None else datetime.now(TZ)

URL = "wss://sportsapi.tippmixpro.hu/v2"
REALM = "www.tippmixpro.hu"
ORIGIN = "https://sports2.tippmixpro.hu"
BASE = "/sports/2901/hu"
FOCI = "1"
PIACCSOPORTOK = ["NEPSZERU", "Golok", "Szogletek", "Lapok", "Felido"]
SZUNET = 0.1      # kis szünet kérésenként
PARHUZAMOS = 5    # egyszerre ennyi kérés lehet úton (ne terheljük túl az oldalt)

# Ezeket kihagyjuk: női, utánpótlás, válogatott, barátságos, kupák (az OddsLensből is kivettük őket)
KIZART_SZAVAK = [
    "női", "noi", "u17", "u18", "u19", "u20", "u21", "u23", "ifjúsági", "utánpótlás", "tartalék",
    "válogatott", "barátságos", "felkészülési", "selejtező", "vb", "eb ", "nemzetek ligája",
    "kupa", "kupája", "cup", "pokal", "copa", "coppa", "coupe", "taça",
    "bajnokok ligája", "európa-liga", "európa liga", "konferencia", "libertadores", "sudamericana",
    "szuperkupa", "speciális", "virtuális",
    "trophy", "premier liga 2.", "diski challenge",
]
KIZART_ORSZAGOK = ["Világ", "Európa", "Afrika", "Dél-Amerika", "Észak-Amerika", "Ázsia", "Speciális"]


def kell_e(t):
    nev = f" {t.get('name', '')} ".lower()
    if t.get("venueName", "") in KIZART_ORSZAGOK:
        return False
    return not any(sz in nev for sz in KIZART_SZAVAK)


class Wamp:
    """Egyszerű WAMP-kliens: több kérés mehet egyszerre, a válaszokat azonosító alapján párosítja.
    Ha a TippmixPro bontja a kapcsolatot, magától újrakapcsolódik és megismétli a félbemaradt kéréseket."""
    UJRAKAPCSOLODAS = 5   # ennyiszer próbál újra kapcsolódni egy megszakadás után
    KERES_PROBA = 4       # egy kérést legfeljebb ennyiszer küld el (megszakadásonként újra)

    def __init__(self):
        self.ws = None
        self.req = 0
        self.var = {}            # kérés-azonosító -> (future, kapcsolat sorszáma)
        self.korlat = asyncio.Semaphore(PARHUZAMOS)
        self.zar = asyncio.Lock()
        self.szam = 0            # hányadik kapcsolatnál tartunk
        self.olvaso = None
        self.halott = False      # végleg nem sikerült újrakapcsolódni

    @classmethod
    async def connect(cls):
        w = cls()
        await w._kapcsolodj()
        return w

    async def _kapcsolodj(self):
        ws = await websockets.connect(
            URL, subprotocols=["wamp.2.json"], origin=ORIGIN,
            max_size=50 * 1024 * 1024, open_timeout=30,
        )
        await ws.send(json.dumps([1, REALM, {"roles": {"caller": {}, "subscriber": {}}}]))
        msg = json.loads(await asyncio.wait_for(ws.recv(), 30))
        if msg[0] != 2:
            await ws.close()
            raise RuntimeError(f"Nem sikerült a kapcsolódás: {msg}")
        self.ws = ws
        self.szam += 1
        self.olvaso = asyncio.create_task(self._olvas(ws, self.szam))

    async def _olvas(self, ws, szam):
        try:
            async for raw in ws:
                msg = json.loads(raw)
                if msg[0] in (50, 8) and msg[1] in self.var:
                    fut, _ = self.var.pop(msg[1])
                    if not fut.done():
                        fut.set_result(msg)
        except websockets.ConnectionClosed:
            pass
        finally:
            # a kapcsolat megszűnt: az ezen várakozó kéréseket azonnal értesítjük, hogy újrapróbálhassák
            for rid, (fut, s) in list(self.var.items()):
                if s == szam:
                    self.var.pop(rid, None)
                    if not fut.done():
                        fut.set_exception(ConnectionError("a kapcsolat megszakadt"))

    async def _ujrakapcsolodas(self, regi_szam):
        async with self.zar:
            if self.halott:
                raise ConnectionError("a TippmixPro nem elérhető")
            if self.szam != regi_szam:
                return  # egy másik kérés közben már újrakapcsolódott
            print("   ! a TippmixPro bontotta a kapcsolatot, újrakapcsolódás...")
            try:
                await self.ws.close()
            except Exception:
                pass
            for proba in range(1, self.UJRAKAPCSOLODAS + 1):
                await asyncio.sleep(5 * proba)
                try:
                    await self._kapcsolodj()
                    print(f"   OK, újra kapcsolódva ({proba}. próbálkozás).")
                    return
                except Exception as e:
                    print(f"   ! újrakapcsolódás sikertelen ({proba}/{self.UJRAKAPCSOLODAS}): {e}")
            self.halott = True
            raise ConnectionError("nem sikerült újrakapcsolódni a TippmixPro-hoz")

    async def dump(self, topic):
        """Egy 'témát' kér le (mint az oldal), visszaadja a rekordok listáját."""
        for _ in range(self.KERES_PROBA):
            if self.halott:
                raise ConnectionError("a TippmixPro nem elérhető")
            async with self.korlat:
                szam, ws = self.szam, self.ws
                self.req += 1
                rid = self.req
                fut = asyncio.get_running_loop().create_future()
                self.var[rid] = (fut, szam)
                try:
                    await ws.send(json.dumps([48, rid, {}, "/sports#initialDump", [], {"topic": topic}]))
                    msg = await asyncio.wait_for(fut, 60)
                except asyncio.TimeoutError:
                    self.var.pop(rid, None)
                    print(f"   ! időtúllépés: {topic}")
                    return []
                except (websockets.ConnectionClosed, ConnectionError):
                    self.var.pop(rid, None)
                    msg = None
                else:
                    await asyncio.sleep(SZUNET)
            if msg is None:
                await self._ujrakapcsolodas(szam)  # hiba esetén kivételt dob
                continue
            if msg[0] == 50:
                return (msg[4] if len(msg) > 4 else {}).get("records", [])
            print(f"   ! hiba a(z) {topic} kérésnél: {str(msg)[:200]}")
            return []
        print(f"   ! többszöri megszakadás után kihagyva: {topic}")
        return []

    async def close(self):
        if self.olvaso:
            self.olvaso.cancel()
        try:
            await self.ws.close()
        except Exception:
            pass


def oddsok_kinyerese(records):
    """MARKET + OUTCOME + BETTING_OFFER rekordokból sorok: piac, kimenet, odds (+ angol típus, csapat, vonal)."""
    markets = {r["id"]: r for r in records if r.get("_type") == "MARKET"}
    outcomes = {r["id"]: r for r in records if r.get("_type") == "OUTCOME"}
    match = next((r for r in records if r.get("_type") == "MATCH"), {})
    csapat_szerep = {match.get("homeParticipantId"): "home", match.get("awayParticipantId"): "away"}
    rel = {}
    for r in records:
        if r.get("_type") == "MARKET_OUTCOME_RELATION":
            rel[r["outcomeId"]] = r["marketId"]
    rows = []
    for r in records:
        if r.get("_type") != "BETTING_OFFER" or not r.get("isAvailable", True):
            continue
        o = outcomes.get(r["outcomeId"])
        if not o:
            continue
        m = markets.get(rel.get(o["id"]), {})
        rows.append({
            "market_id": m.get("id", ""),
            "piac": m.get("name", ""),
            "piac_tipus_id": m.get("bettingTypeId", ""),
            "vonal": m.get("paramFloat1", o.get("paramFloat1", "")),
            "kimenet": o.get("translatedName", ""),
            "kimenet_id": o["id"],
            "odds": r.get("odds"),
            "utolso_valtozas": r.get("lastChangedTime", ""),
            # gépi feldolgozáshoz (Pinnacle-párosítás):
            "tipus_en": o.get("typeName", ""),
            "szakasz": (o.get("eventPartName") or "").strip(),
            "kulcs": o.get("headerNameKey") or "",
            "param1": o.get("paramFloat1", ""),
            "param2": o.get("paramFloat2", ""),
            "csapat": csapat_szerep.get(o.get("paramParticipantId1"), ""),
        })
    return rows


def parosithato(row):
    """Igaz, ha az elemzés tud ehhez a sorhoz Pinnacle-piacot párosítani (közeli módban csak ezeket mentjük)."""
    from elemzes import tippmix_kulcs
    return tippmix_kulcs(row) is not None


async def main(proba: bool, orak: int, tomorites: bool = False, kozeli: bool = False):
    most_ms = int(time.time() * 1000)
    hatar_ms = most_ms + orak * 3600 * 1000
    gyujtes_ido = ido().strftime("%Y-%m-%d %H:%M")

    print("Kapcsolódás a TippmixPro-hoz...")
    w = await Wamp.connect()
    print("OK, kapcsolódva.")

    tornak = [r for r in await w.dump(f"{BASE}/tournaments/{FOCI}") if r.get("_type") == "TOURNAMENT"]
    print(f"{len(tornak)} foci-bajnokság/kupa található.")
    tornak = [t for t in tornak if kell_e(t)]
    print(f"Szűrés után {len(tornak)} bajnokság marad (női, utánpótlás, válogatott, kupa kihagyva).")
    if not kozeli:  # a bajnokságlistát csak a napi teljes gyűjtés frissíti
        lista = Path(__file__).with_name("figyelt_bajnoksagok.txt")
        lista.write_text("\n".join(sorted(f"{t.get('venueName', '')} – {t.get('name', '')}" for t in tornak)),
                         encoding="utf-8")

    async def torna_meccsei(t):
        recs = await w.dump(
            f"{BASE}/tournament-aggregator-groups-overview/{t['id']}/default-event-info/BOTH/3196,3197,3198")
        return [{
            "meccs_id": r["id"], "meccs": r.get("name", ""),
            "bajnoksag": f"{t.get('venueName', '')} – {t.get('name', '')}",
            "kezdes": ido(int(r["startTime"])).strftime("%Y-%m-%d %H:%M"),
        } for r in recs if r.get("_type") == "MATCH" and most_ms < int(r.get("startTime", 0)) <= hatar_ms]

    if proba:
        tornak = tornak[:15]
    eredmeny = await asyncio.gather(*(torna_meccsei(t) for t in tornak))
    meccsek = [m for lst in eredmeny for m in lst]
    if proba:
        meccsek = meccsek[:3]
    print(f"{len(meccsek)} meccs kezdődik a következő {orak} órában.")

    mappa = Path(__file__).with_name("tippmix_adatok")
    mappa.mkdir(exist_ok=True)
    fajl = mappa / f"tippmix_{ido():%Y-%m-%d_%H%M}{'_kozeli' if kozeli else ''}{'_proba' if proba else ''}.csv{'.gz' if tomorites else ''}"
    mezok = ["gyujtes_ido", "bajnoksag", "meccs_id", "meccs", "kezdes", "piaccsoport",
             "market_id", "piac", "piac_tipus_id", "vonal", "kimenet", "kimenet_id", "odds", "utolso_valtozas",
             "tipus_en", "szakasz", "kulcs", "param1", "param2", "csapat"]
    osszes = 0
    nyit = (lambda p: gzip.open(p, "wt", newline="", encoding="utf-8-sig")) if tomorites else \
        (lambda p: open(p, "w", newline="", encoding="utf-8-sig"))
    with nyit(fajl) as f:
        wr = csv.DictWriter(f, fieldnames=mezok, delimiter=";")
        wr.writeheader()
        kesz = 0
        kihagyott = 0

        async def egy_meccs(m):
            nonlocal kesz, osszes, kihagyott
            try:
                csoportok = await asyncio.gather(
                    *(w.dump(f"{BASE}/{m['meccs_id']}/match-odds/market-group/{c}") for c in PIACCSOPORTOK))
            except ConnectionError as e:
                kihagyott += 1
                print(f"   ! kihagyva: {m['meccs']} ({e})")
                return
            latott = set()
            for csop, recs in zip(PIACCSOPORTOK, csoportok):
                for row in oddsok_kinyerese(recs):
                    if row["kimenet_id"] in latott:
                        continue
                    if kozeli and not parosithato(row):
                        continue
                    latott.add(row["kimenet_id"])
                    wr.writerow({"gyujtes_ido": gyujtes_ido, **m, "piaccsoport": csop, **row})
                    osszes += 1
            kesz += 1
            if kesz % 20 == 0 or kesz == len(meccsek):
                print(f"  {kesz}/{len(meccsek)} meccs kész ({time.time() - start:.0f} mp)")

        start = time.time()
        await asyncio.gather(*(egy_meccs(m) for m in meccsek))
    await w.close()
    print(f"\nKész: {osszes} odds mentve ide: {fajl}")
    if kihagyott:
        print(f"Figyelem: {kihagyott} meccs kimaradt, mert a TippmixPro nem volt elérhető.")
    if not meccsek and fajl.exists():
        fajl.unlink()  # nincs meccs az időablakban: üres fájlt nem mentünk
    if meccsek and osszes == 0:
        raise SystemExit("Hiba: egyetlen odds sem lett mentve.")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--proba", action="store_true", help="csak 3 meccs, gyors teszt")
    p.add_argument("--orak", type=int, default=24, help="hány órán belül kezdődő meccsek (alap: 24)")
    p.add_argument("--tomorites", action="store_true", help="tömörített (.csv.gz) mentés – GitHubhoz")
    p.add_argument("--kozeli", action="store_true", help="óránkénti kezdés előtti mentés, csak párosítható piacok")
    a = p.parse_args()
    asyncio.run(main(a.proba, a.orak, a.tomorites, a.kozeli))
