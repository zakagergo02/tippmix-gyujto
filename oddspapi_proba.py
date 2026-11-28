"""OddsPapi próba 3: meccslista dátum szerint, egy kéréssel?"""
import json, os, time
from collections import Counter
import requests
BASE = "https://api.oddspapi.io/v4"; KEY = os.environ["ODDSPAPI_KEY"]
def get(path, **params):
    params["apiKey"] = KEY
    r = requests.get(f"{BASE}/{path}", params=params, timeout=90)
    print(f"\n=== {path} {({k: v for k, v in params.items() if k != 'apiKey'})} -> HTTP {r.status_code}, {len(r.content)} bájt")
    time.sleep(1.5)
    try: return r.json()
    except Exception: print(r.text[:300]); return None
for params in [dict(sportId=10, **{"from": "2026-11-27", "to": "2026-11-28"}),
               dict(sportId=10, **{"from": "2026-11-27T00:00:00Z", "to": "2026-11-28T00:00:00Z"})]:
    fl = get("fixtures", **params)
    if isinstance(fl, list):
        print("   db:", len(fl), " dátumok:", Counter(f["startTime"][:10] for f in fl).most_common(5))
        print("   tornák:", Counter(f["tournamentName"] + " / " + f["categoryName"] for f in fl).most_common(15))
        print("   status:", Counter(str(f.get("statusId")) for f in fl), "hasOdds:", Counter(f.get("hasOdds") for f in fl))
        print("  ", json.dumps(fl[0])[:400])
    else:
        print("  ", json.dumps(fl)[:500])
mk = get("markets", sportId=10)
json.dump(mk, open("/tmp/markets.json", "w"))
types = Counter((m.get("marketType"), m.get("period")) for m in mk)
print("   piactípusok:", types.most_common(60))
print("   szöglet/lap példák:", [ (m["marketId"], m["marketName"], m.get("handicap"), m.get("period")) for m in mk if any(w in m["marketName"].lower() for w in ["corner", "card", "booking"])][:30])
