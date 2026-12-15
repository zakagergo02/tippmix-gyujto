"""Telefonos értesítés az ntfy alkalmazáson át. A csatorna neve titok: NTFY_TOPIC környezeti változó (GitHub secret)."""
import os

import requests


def sz(x):
    """4.1 -> '4,10'"""
    return f"{x:.2f}".replace(".", ",")


def kuld(cim, szoveg, fontossag=3, cimkek=()):
    """fontossag: 1 (néma) - 5 (sürgős). Hibánál nem áll le, csak kiírja. Igaz, ha elment."""
    csatorna = os.environ.get("NTFY_TOPIC", "").strip()
    if not csatorna:
        print("(nincs NTFY_TOPIC, értesítés kihagyva)", cim)
        return False
    for _ in range(3):
        try:
            r = requests.post("https://ntfy.sh/", timeout=15, json={
                "topic": csatorna, "title": cim, "message": szoveg, "priority": fontossag, "tags": list(cimkek)})
            if r.status_code == 200:
                return True
            print("! értesítés: HTTP", r.status_code)
        except requests.RequestException as e:
            print("! értesítés:", type(e).__name__)
    return False
