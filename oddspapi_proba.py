"""OddsPapi próba: mit ad a Pinnacle-re (csak felderítés, ~6 kérés a havi keretből)."""
import json
import os
import time

import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ["ODDSPAPI_KEY"]


def get(path, **params):
    params["apiKey"] = KEY
    r = requests.get(f"{BASE}/{path}", params=params, timeout=60)
    print(f"\n=== {path} {({k: v for k, v in params.items() if k != 'apiKey'})} -> HTTP {r.status_code}")
    print("   fejlécek:", {k: v for k, v in r.headers.items() if "limit" in k.lower() or "quota" in k.lower() or "remaining" in k.lower()})
    time.sleep(1.2)
    try:
        return r.json()
    except Exception:
        print("   nem JSON:", r.text[:300])
        return None


def show(x, n=1500):
    print("  ", json.dumps(x, ensure_ascii=False)[:n])


bms = get("bookmakers")
lst = bms if isinstance(bms, list) else (bms or {}).get("data", bms)
print("   irodák száma:", len(lst) if isinstance(lst, list) else "?")
print("   pinnacle:", [b for b in (lst or []) if "pinnacle" in json.dumps(b).lower()][:5])
print("   tippmix:", [b for b in (lst or []) if "tippmix" in json.dumps(b).lower()][:5])

tours = get("tournaments", sportId=10)
tl = tours if isinstance(tours, list) else (tours or {}).get("data", [])
print("   bajnokságok:", len(tl) if isinstance(tl, list) else tl)
if isinstance(tl, list) and tl:
    show(tl[0], 600)
    pl = [t for t in tl if "premier league" in json.dumps(t).lower() and "england" in json.dumps(t).lower()]
    print("   PL jelöltek:", json.dumps(pl[:3], ensure_ascii=False)[:800])
    tid = (pl[0].get("tournamentId") or pl[0].get("id")) if pl else 17
else:
    tid = 17

fx = get("fixtures", tournamentId=tid)
fl = fx if isinstance(fx, list) else (fx or {}).get("data", [])
print("   meccsek:", len(fl) if isinstance(fl, list) else fl)
if isinstance(fl, list) and fl:
    show(fl[0], 1200)
    fid = fl[0].get("fixtureId") or fl[0].get("id")
    od = get("odds", fixtureId=fid)
    show(od, 3000)
    if isinstance(od, dict):
        bk = od.get("bookmakerOdds") or od.get("bookmakers") or {}
        print("   irodák a meccsen:", list(bk.keys())[:40] if isinstance(bk, dict) else type(bk))
    h = get("historical-odds", fixtureId=fid, bookmakers="pinnacle")
    show(h, 2500)

mk = get("markets", sportId=10)
show(mk, 2500)
