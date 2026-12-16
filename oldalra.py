"""Tippek küldése az OddsLens oldalra. A kulcs titok: TIPP_KULCS környezeti változó (GitHub secret).

Ugyanaz a tipp többször is elküldhető: az oldal az elsőt tartja meg. Kezdés után nem fogad el tippet.
A napló nyilvános, ezért csak darabszámot és hibát írunk ki, tippet nem.
"""
import os
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

CIM = "https://www.oddslens.hu/api/uj/tippek"  # www nélkül átirányít, és a kulcs elveszne
BP = ZoneInfo("Europe/Budapest")


def tipp(azonosito, lista, kezdes, meccs, liga, szoveg, odds, hatar):
    """kezdes: 'ÉÉÉÉ-HH-NN ÓÓ:PP' magyar idő szerint"""
    ido = datetime.strptime(kezdes[:16], "%Y-%m-%d %H:%M").replace(tzinfo=BP)
    return {"id": azonosito, "lista": lista, "kezdes": ido.isoformat(), "meccs": meccs.replace(" - ", " – ", 1),
            "liga": liga, "tipp": szoveg, "odds": float(odds), "hatar": float(hatar)}


def kuld_oldalra(tippek):
    """Igaz, ha minden tipp az oldalon van (vagy nincs mit küldeni). Hibánál nem áll le."""
    kulcs = os.environ.get("TIPP_KULCS", "").strip()
    if not tippek:
        return True
    if not kulcs:
        print("(nincs TIPP_KULCS, az oldalra küldés kihagyva)")
        return True
    hiba = ""
    for i in range(3):
        try:
            r = requests.post(CIM, json={"tippek": tippek}, headers={"Authorization": f"Bearer {kulcs}"}, timeout=20)
            if r.status_code in (200, 207):
                sorok = r.json()["tippek"]
                rossz = [s.get("ok", "?") for s in sorok if s["allapot"] == "elutasitva"]
                print(f"oldal: {len(sorok) - len(rossz)} tipp rendben, {len(rossz)} elutasítva", *sorted(set(rossz)))
                return not rossz
            hiba = f"HTTP {r.status_code}"
            if r.status_code in (400, 401):
                break
        except (requests.RequestException, ValueError, KeyError) as e:
            hiba = type(e).__name__
        if i < 2:
            time.sleep(3 * (i + 1))
    print("! oldal:", hiba)
    return False


if __name__ == "__main__":  # kapcsolatpróba: üres küldés, az adatbázisba nem ír
    v = requests.post(CIM, json={}, headers={"Authorization": f"Bearer {os.environ.get('TIPP_KULCS', '').strip()}"},
                      timeout=20, allow_redirects=False)
    print("HTTP", v.status_code)
    raise SystemExit(v.status_code != 200)
