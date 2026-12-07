"""
Pinnacle-árak a Tippmix-meccsekhez (OddsPapi, ingyenes csomag).

Egy adott nap (alapból: tegnap) lejátszott Tippmix-meccseire:
  1. lekéri az OddsPapi meccslistáját arra a napra (1 kérés a havi keretből),
  2. csapatnév + kezdési idő alapján párosítja a Tippmix-meccsekkel,
  3. letölti a Pinnacle teljes árelőzményét (a havi keretet NEM fogyasztja),
  4. piaconként/kimenetenként elmenti:
       - az árat a Tippmix-mentés pillanatában,
       - a záróoddsot (utolsó ár kezdés előtt),
       - a nyitó oddsot.

Kimenet:
  pinnacle_adatok/pinnacle_ÉÉÉÉ-HH-NN.csv.gz   – az árak
  pinnacle_adatok/parositas_ÉÉÉÉ-HH-NN.csv      – melyik Tippmix-meccs melyik OddsPapi-meccs lett

Futtatás:
  python pinnacle_gyujto.py                      (tegnapi nap)
  python pinnacle_gyujto.py --datum 2026-11-29   (adott nap)
  python pinnacle_gyujto.py --csak-parositas     (csak a párosítást nézi, árakat nem tölt le)
Kell hozzá: ODDSPAPI_KEY környezeti változó.
"""
import argparse
import csv
import glob
import gzip
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ.get("ODDSPAPI_KEY", "")
BP = ZoneInfo("Europe/Budapest")
GYOKER = Path(__file__).parent
TIPPMIX_MAPPA = GYOKER / "tippmix_adatok"
KI_MAPPA = GYOKER / "pinnacle_adatok"
PIAC_KATALOGUS = GYOKER / "pinnacle_piacok.json"
IRODA = "pinnacle"
IDO_TURES_PERC = 20  # ennyi perc eltérés lehet a két oldal kezdési ideje között


# ---------------------------------------------------------------- OddsPapi

def api(path, **params):
    params["apiKey"] = KEY
    for proba in range(6):
        r = requests.get(f"{BASE}/{path}", params=params, timeout=120)
        if r.status_code == 429:
            try:
                var = r.json()["error"].get("retryMs", 2500) / 1000 + 0.3
            except Exception:
                var = 3
            time.sleep(var)
            continue
        if r.status_code != 200:
            print(f"   ! {path} -> HTTP {r.status_code}: {r.text[:200]}")
            return None
        return r.json()
    print(f"   ! {path}: túl sok újrapróbálás")
    return None


def piac_katalogus():
    if PIAC_KATALOGUS.exists():
        return json.loads(PIAC_KATALOGUS.read_text(encoding="utf-8"))
    print("Piackatalógus letöltése (egyszeri, 1 kérés)...")
    mk = api("markets", sportId=10) or []
    kat = {str(m["marketId"]): {
        "nev": m.get("marketName"), "tipus": m.get("marketType"), "szakasz": m.get("period"),
        "vonal": m.get("handicap"), "kimenetek": {str(o["outcomeId"]): o["outcomeName"] for o in m.get("outcomes", [])},
    } for m in mk if not m.get("playerProp")}
    PIAC_KATALOGUS.write_text(json.dumps(kat, ensure_ascii=False), encoding="utf-8")
    return kat


# ---------------------------------------------------------------- Párosítás

KITOLTO = {
    "fc", "afc", "cf", "sc", "ac", "fk", "sk", "bk", "if", "ss", "us", "as", "cd", "ud", "sd", "rc", "club",
    "de", "the", "calcio", "sv", "vfb", "vfl", "tsv", "fsv", "ssc", "acf", "sporting", "cp", "ca", "nk", "hnk",
    "ks", "kks", "mks", "gks", "aik", "ik", "ifk", "bsc", "1", "u", "olympique", "cs", "fcsb", "kv", "kvc", "krc", "rsc", "sbv", "sv.", "ec", "se", "sad", "ae", "pae", "ofi",
}


# tartalék/fiókcsapat jelölők – ezeket elhagyjuk (a kezdési idő és az ellenfél úgyis eldönti)
TARTALEK = {"2", "ii", "b", "u23", "u21", "u19", "jong", "futuro", "amateure", "res", "reserves"}
# magyar rövidítések, becenevek
ALIAS = {
    "ftc": "ferencvaros", "zte": "zalaegerszeg", "dvsc": "debrecen", "dvtk": "diosgyor", "mtk": "mtk budapest",
    "ujpest": "ujpest", "nyiregyhaza": "nyiregyhaza spartacus", "eto": "gyor", "mol fehervar": "fehervar",
    "koebenhavn": "copenhagen", "kobenhavn": "copenhagen", "antwerpen": "antwerp", "rennes": "rennais",
    "bld": "belediyespor",
}


def magyarit(s: str) -> str:
    """Magyar átírás közelítése az angolhoz: Olympiakosz -> olympiakos, Levadiakosz -> levadiakos."""
    s = re.sub(r"sz\b", "s", s)
    s = s.replace("c", "k")
    return s


def norm(nev: str) -> str:
    nev = unicodedata.normalize("NFKD", nev).encode("ascii", "ignore").decode().lower()
    nev = re.sub(r"[^a-z0-9 ]", " ", nev)
    szavak = [ALIAS.get(s, s) for s in nev.split()]
    szavak = [s for s in " ".join(szavak).split() if s not in KITOLTO and s not in TARTALEK]
    return magyarit(" ".join(szavak) or nev.strip())


def hasonlo(a: str, b: str) -> float:
    a, b = norm(a), norm(b)
    if not a or not b:
        return 0.0
    if a == b or (min(len(a), len(b)) >= 4 and (a in b or b in a)):
        return 1.0
    sa, sb = set(a.split()), set(b.split())
    atfedes = len(sa & sb) / max(1, min(len(sa), len(sb)))
    return max(SequenceMatcher(None, a, b).ratio(), atfedes)


def szetvalaszt(meccs: str):
    """'Hazai - Vendég' szétbontása; ha többféle bontás lehet, mindet visszaadja."""
    reszek = meccs.split(" - ")
    return [(" - ".join(reszek[:i]), " - ".join(reszek[i:])) for i in range(1, len(reszek))]


def parosit(tm_meccsek, fixtures):
    eredmeny = []
    for m in tm_meccsek:
        kezd = m["kezdes_utc"]
        jeloltek = [f for f in fixtures
                    if abs((f["_kezd"] - kezd).total_seconds()) <= IDO_TURES_PERC * 60]
        legjobb, pont = None, 0.0
        for f in jeloltek:
            for h, v in szetvalaszt(m["meccs"]):
                ph, pv = hasonlo(h, f["participant1Name"]), hasonlo(v, f["participant2Name"])
                p = min(ph, pv)
                if max(ph, pv) >= 0.95 and p >= 0.4:  # az egyik csapat biztos, a másik nagyjából
                    p = max(p, 0.6)
                if p > pont:
                    legjobb, pont = f, p
        eredmeny.append((m, legjobb if pont >= 0.6 else None, round(pont, 2), legjobb))
    return eredmeny


# ---------------------------------------------------------------- Tippmix-adatok

def tippmix_meccsek(nap):
    """A 'nap' napon (magyar idő) kezdődő meccsek, mentési időpontokkal."""
    fajlok = []
    for d in (nap - timedelta(days=1), nap):
        fajlok += glob.glob(str(TIPPMIX_MAPPA / f"tippmix_{d:%Y-%m-%d}_*.csv*"))
    meccsek = {}
    for f in sorted(fajlok):
        if "_proba" in f:
            continue
        nyit = gzip.open if f.endswith(".gz") else open
        with nyit(f, "rt", encoding="utf-8-sig", newline="") as fh:
            for r in csv.DictReader(fh, delimiter=";"):
                kezd = datetime.strptime(r["kezdes"], "%Y-%m-%d %H:%M").replace(tzinfo=BP)
                if kezd.date() != nap:
                    continue
                m = meccsek.setdefault(r["meccs_id"], {
                    "meccs_id": r["meccs_id"], "meccs": r["meccs"], "bajnoksag": r["bajnoksag"],
                    "kezdes": r["kezdes"], "kezdes_utc": kezd.astimezone(timezone.utc), "gyujtesek": set()})
                m["gyujtesek"].add(r["gyujtes_ido"])
    return list(meccsek.values())


# ---------------------------------------------------------------- Árak kinyerése

def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def ar_ekkor(ticks, ido):
    """Az utolsó aktív ár az adott időpontban (vagy előtte)."""
    utolso = None
    for t in ticks:
        if t["_ido"] > ido:
            break
        utolso = t
    return utolso if utolso and utolso.get("active", True) else None


def arak_kinyerese(hist, fixture, m, kat):
    kezd = ts(fixture.get("trueStartTime") or fixture["startTime"])
    gyujtesek = sorted(datetime.strptime(g, "%Y-%m-%d %H:%M").replace(tzinfo=BP).astimezone(timezone.utc)
                       for g in m["gyujtesek"])
    sorok = []
    markets = (hist or {}).get("bookmakers", {}).get(IRODA, {}).get("markets", {})
    for mid, mdata in markets.items():
        info = kat.get(mid)
        if not info:
            continue  # játékos-piac vagy ismeretlen
        for oid, odata in mdata.get("outcomes", {}).items():
            ticks = odata.get("players", {}).get("0")
            if not ticks:
                continue
            for t in ticks:
                t["_ido"] = ts(t["createdAt"])
            ticks.sort(key=lambda t: t["_ido"])
            elott = [t for t in ticks if t["_ido"] < kezd]
            if not elott:
                continue
            zaro = ar_ekkor(elott, kezd)
            for g in gyujtesek:
                most = ar_ekkor(elott, g)
                sorok.append({
                    "tippmix_meccs_id": m["meccs_id"], "fixture_id": fixture["fixtureId"], "meccs": m["meccs"],
                    "bajnoksag": m["bajnoksag"], "kezdes": m["kezdes"],
                    "gyujtes_ido": g.astimezone(BP).strftime("%Y-%m-%d %H:%M"),
                    "piac_id": mid, "piac": info["nev"], "piac_tipus": info["tipus"], "szakasz": info["szakasz"],
                    "vonal": info["vonal"], "kimenet_id": oid, "kimenet": info["kimenetek"].get(oid, oid),
                    "ar_gyujteskor": most["price"] if most else "",
                    "zaro_ar": zaro["price"] if zaro else "",
                    "zaro_ido": zaro["_ido"].astimezone(BP).strftime("%Y-%m-%d %H:%M") if zaro else "",
                    "nyito_ar": elott[0]["price"],
                })
    return sorok


# ---------------------------------------------------------------- Fő program

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--datum", help="ÉÉÉÉ-HH-NN (alap: tegnap, magyar idő)")
    p.add_argument("--csak-parositas", action="store_true")
    p.add_argument("--ujra", action="store_true", help="akkor is lekéri, ha erre a napra már van adat")
    p.add_argument("--teszt-fixture", help="fejlesztői teszt: egy lejátszott OddsPapi-meccs árainak kinyerése")
    a = p.parse_args()
    if not KEY:
        sys.exit("Hiányzik az ODDSPAPI_KEY.")
    if a.teszt_fixture:
        kat = piac_katalogus()
        hist = api("historical-odds", fixtureId=a.teszt_fixture, bookmakers=IRODA)
        mk = hist["bookmakers"][IRODA]["markets"]
        elso = min(t["createdAt"] for m in mk.values() for o in m["outcomes"].values() for t in o["players"].get("0", []))
        utolso = max(t["createdAt"] for m in mk.values() for o in m["outcomes"].values() for t in o["players"].get("0", []))
        print("árak időtartama:", elso, "->", utolso)
        fx = {"fixtureId": a.teszt_fixture, "startTime": utolso}  # kezdés helyett: a kinyerés logikájának tesztje
        kezd = ts(utolso) - timedelta(hours=2)
        fx["startTime"] = kezd.strftime("%Y-%m-%dT%H:%M:%S.000Z")
        m = {"meccs_id": "teszt", "meccs": "teszt", "bajnoksag": "", "kezdes": "",
             "gyujtesek": {(kezd - timedelta(hours=6)).astimezone(BP).strftime("%Y-%m-%d %H:%M")}}
        sorok = arak_kinyerese(hist, fx, m, kat)
        from collections import Counter
        print(len(sorok), "sor;", Counter(r["piac_tipus"] for r in sorok).most_common(25))
        for r in sorok[:3] + [r for r in sorok if "corner" in (r["piac_tipus"] or "")][:4] + [r for r in sorok if "card" in (r["piac_tipus"] or "") or "booking" in (r["piac_tipus"] or "")][:4]:
            print(r)
        return
    nap = datetime.strptime(a.datum, "%Y-%m-%d").date() if a.datum else (datetime.now(BP) - timedelta(days=1)).date()
    print(f"Nap: {nap}")
    if not a.ujra and not a.csak_parositas and (KI_MAPPA / f"pinnacle_{nap}.csv.gz").exists():
        print("Erre a napra már van Pinnacle-adat (egy korábbi futás letöltötte) – kihagyva. Újra: --ujra")
        return

    tm = tippmix_meccsek(nap)
    print(f"{len(tm)} Tippmix-meccs ezen a napon.")
    if not tm:
        return

    kezdet = datetime.combine(nap, datetime.min.time(), BP).astimezone(timezone.utc) - timedelta(hours=1)
    veg = kezdet + timedelta(hours=26)
    fixtures = api("fixtures", sportId=10, **{"from": kezdet.strftime("%Y-%m-%dT%H:%M:%SZ"),
                                             "to": veg.strftime("%Y-%m-%dT%H:%M:%SZ")}) or []
    KI_MAPPA.mkdir(exist_ok=True)
    with gzip.open(KI_MAPPA / f"oddspapi_meccsek_{nap}.json.gz", "wt", encoding="utf-8") as fh:
        json.dump(fixtures, fh, ensure_ascii=False)
    for f in fixtures:
        f["_kezd"] = ts(f["startTime"])
    print(f"{len(fixtures)} OddsPapi-meccs ebben az időablakban.")

    par = parosit(tm, fixtures)
    talalt = [(m, f) for m, f, _, _ in par if f]
    print(f"Párosítva: {len(talalt)}/{len(tm)}")

    KI_MAPPA.mkdir(exist_ok=True)
    with open(KI_MAPPA / f"parositas_{nap}.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["tippmix_meccs", "bajnoksag", "kezdes", "pont", "oddspapi_meccs", "oddspapi_bajnoksag", "fixture_id"])
        for m, f, pont, jelolt in par:
            g = f or jelolt
            w.writerow([m["meccs"], m["bajnoksag"], m["kezdes"], pont,
                        f"{g['participant1Name']} - {g['participant2Name']}" if g else "",
                        f"{g['categoryName']} / {g['tournamentName']}" if g else "",
                        f["fixtureId"] if f else ""])
    if a.csak_parositas:
        return

    kat = piac_katalogus()
    mezok = ["tippmix_meccs_id", "fixture_id", "meccs", "bajnoksag", "kezdes", "gyujtes_ido", "piac_id", "piac",
             "piac_tipus", "szakasz", "vonal", "kimenet_id", "kimenet", "ar_gyujteskor", "zaro_ar", "zaro_ido",
             "nyito_ar"]
    osszes, pinnacle_van, start = 0, 0, time.time()
    with gzip.open(KI_MAPPA / f"pinnacle_{nap}.csv.gz", "wt", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=mezok, delimiter=";")
        w.writeheader()
        for i, (m, f) in enumerate(talalt, 1):
            hist = api("historical-odds", fixtureId=f["fixtureId"], bookmakers=IRODA)
            sorok = arak_kinyerese(hist, f, m, kat)
            if sorok:
                pinnacle_van += 1
            w.writerows(sorok)
            osszes += len(sorok)
            if i % 20 == 0 or i == len(talalt):
                print(f"  {i}/{len(talalt)} meccs ({time.time() - start:.0f} mp), Pinnacle-ár {pinnacle_van} meccsen")
    print(f"\nKész: {osszes} Pinnacle-ár {pinnacle_van} meccsre -> pinnacle_adatok/pinnacle_{nap}.csv.gz")


if __name__ == "__main__":
    main()
