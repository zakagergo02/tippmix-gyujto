"""
Próba: mennyire friss az OddsPapi ingyenes Pinnacle-ára kezdés ELŐTT?

Két lekérés (a havi keretből 2), néhány perc különbséggel, több bajnokságra egyszerre.
Kiírja az 1X2-árakat és az időbélyegeket, majd két meccsnél összeveti az árelőzménnyel.
Semmit nem ment; csak a naplóba ír. Kell hozzá: ODDSPAPI_KEY.
"""
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone

import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ.get("ODDSPAPI_KEY", "")
BAJNOKSAGOK = os.environ.get("BAJNOKSAGOK", "24,25,173,358,808,955,171,562,206")
VARAKOZAS = int(os.environ.get("VARAKOZAS", "420"))


def most():
    return datetime.now(timezone.utc)


def api(path, **params):
    """Egy kérés; csak 429 esetén próbálja újra. A kulcsot soha nem írja ki."""
    for _ in range(4):
        try:
            r = requests.get(f"{BASE}/{path}", params={**params, "apiKey": KEY}, timeout=90)
        except requests.RequestException as e:
            print(f"! {path}: {type(e).__name__}")
            return None
        fej = {k: v for k, v in r.headers.items() if any(s in k.lower() for s in ("limit", "remain", "quota", "cache", "age"))}
        print(f"{path} -> HTTP {r.status_code}, {len(r.content)} bájt, fejlécek: {fej}")
        if r.status_code == 429:
            time.sleep(4)
            continue
        if r.status_code != 200:
            print("  ", r.text[:300].replace(KEY, "***"))
            return None
        return r.json()
    return None


def egyikszketto(f):
    """1X2 kimenetenként: (ár, utolsó változás)"""
    m = f.get("bookmakerOdds", {}).get("pinnacle", {}).get("markets", {}).get("101", {})
    ki = {}
    for oid, o in m.get("outcomes", {}).items():
        p = o.get("players", {}).get("0", {})
        ki[oid] = {k: v for k, v in p.items() if k in ("price", "active", "limit") or "At" in k}
    return ki


def kor(n):
    print(f"\n=== {n}. lekérés: {most():%H:%M:%S} UTC")
    d = api("odds-by-tournaments", tournamentIds=BAJNOKSAGOK, bookmaker="pinnacle") or []
    veg = most() + timedelta(hours=8)
    d = [f for f in d if most() < datetime.fromisoformat(f["startTime"].replace("Z", "+00:00")) < veg]
    print(len(d), "meccs a következő 8 órában; bajnokságok:", sorted({f["tournamentId"] for f in d}))
    for f in sorted(d, key=lambda x: x["startTime"]):
        print(f["startTime"][11:16], f["tournamentId"], f["fixtureId"], "updatedAt", f.get("updatedAt"), json.dumps(egyikszketto(f)))
    return d


def main():
    if not KEY:
        sys.exit("Hiányzik az ODDSPAPI_KEY.")
    d = kor(1)
    if not d:
        return
    minta = json.dumps(d[0])
    print("\nSzerkezet (részlet):", minta[:1500])
    for f in [x for x in d if egyikszketto(x)][:2]:
        print(f"\n--- előzmény kezdés előtt: {f['fixtureId']} ({most():%H:%M:%S} UTC)")
        h = api("historical-odds", fixtureId=f["fixtureId"], bookmakers="pinnacle")
        m = (h or {}).get("bookmakers", {}).get("pinnacle", {}).get("markets", {}).get("101", {})
        for oid, o in m.get("outcomes", {}).items():
            t = sorted(o.get("players", {}).get("0", []), key=lambda x: x["createdAt"])
            print("  ", oid, "árak száma:", len(t), "utolsó 3:", [(x["createdAt"], x["price"]) for x in t[-3:]])
        time.sleep(6)
    time.sleep(VARAKOZAS)
    kor(2)


if __name__ == "__main__":
    main()
