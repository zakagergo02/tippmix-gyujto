"""OddsPapi próba 2: Pinnacle történeti odds egy már lejátszott meccsre."""
import json
import os
import time
from datetime import datetime, timedelta, timezone

import requests

BASE = "https://api.oddspapi.io/v4"
KEY = os.environ["ODDSPAPI_KEY"]


def get(path, **params):
    params["apiKey"] = KEY
    r = requests.get(f"{BASE}/{path}", params=params, timeout=60)
    print(f"\n=== {path} {({k: v for k, v in params.items() if k != 'apiKey'})} -> HTTP {r.status_code}")
    time.sleep(1.2)
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else r.text[:300]


bms = get("bookmakers")
print("   pinnacle slugok:", [b["slug"] for b in bms if "pinnacle" in b["slug"] or b.get("cloneOf") == "pinnacle" and "pin" in b["slug"]])

fl = get("fixtures", tournamentId=17)
now = datetime.now(timezone.utc)
kesz = [f for f in fl if now - timedelta(days=8) < datetime.fromisoformat(f["startTime"].replace("Z", "+00:00")) < now - timedelta(hours=3)]
print("   elmúlt 8 nap PL-meccsei:", [(f["fixtureId"], f["participant1Name"], f["participant2Name"], f["startTime"], f["hasOdds"]) for f in kesz][:12])

for f in kesz[:2]:
    for slug in ["pinnacle", "pinnacle+30"]:
        h = get("historical-odds", fixtureId=f["fixtureId"], bookmakers=slug)
        s = json.dumps(h, ensure_ascii=False)
        print("   méret:", len(s))
        print("  ", s[:1500])
        if isinstance(h, dict):
            bk = h.get("bookmakers", {})
            for b, data in bk.items():
                mk = data.get("markets", {})
                print(f"   {b}: {len(mk)} piac, piac-azonosítók: {list(mk.keys())[:80]}")
                # zárás előtti utolsó ár az 1X2-re
                m = mk.get("101", {})
                for oid, o in m.get("outcomes", {}).items():
                    ticks = o.get("players", {}).get("0", [])
                    if ticks:
                        print(f"     1X2 kimenet {oid}: {len(ticks)} árváltozás, első {ticks[0]}, utolsó {ticks[-1]}")
