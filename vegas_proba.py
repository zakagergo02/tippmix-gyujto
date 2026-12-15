"""Próba: elérhetők-e a Vegas.hu nyilvános sportfogadási oddsai? Megnyitja az oldalt bejelentkezés nélkül,
és kiírja, milyen címekről töltődnek az adatok. Ha az oldal tiltja a hozzáférést, nem próbálja megkerülni. Nem ment semmit."""
import json
import re
from urllib.parse import urlsplit

import requests
from playwright.sync_api import sync_playwright

for u in ("https://www.vegas.hu/robots.txt", "https://www.vegas.hu/"):
    try:
        r = requests.get(u, timeout=30)
        print(u, "-> HTTP", r.status_code, len(r.content), "bájt", r.url)
        if u.endswith("robots.txt"):
            print(r.text[:1500])
        else:
            print("linkek:", sorted(set(re.findall(r'href="([^"]*sport[^"]*)"', r.text)))[:15])
            print("altenar:", sorted(set(re.findall(r'[^"\'\s]*(?:altenar|biahosted)[^"\'\s]*', r.text)))[:15])
    except requests.RequestException as e:
        print(u, type(e).__name__)

with sync_playwright() as p:
    b = p.chromium.launch()
    o = b.new_context(locale="hu-HU", timezone_id="Europe/Budapest")
    for u in ("https://www.vegas.hu/sport", "https://www.vegas.hu/sports", "https://www.vegas.hu/sportfogadas"):
        g = o.new_page()
        latott, mintak = {}, []

        def valasz(r):
            h = urlsplit(r.url)
            latott.setdefault(h.netloc, [0, set()])
            latott[h.netloc][0] += 1
            latott[h.netloc][1].add(r.status)
            if r.request.resource_type in ("xhr", "fetch", "websocket") and len(mintak) < 40:
                mintak.append((r.status, r.url[:330]))
        g.on("response", valasz)
        g.on("websocket", lambda w: print("websocket:", w.url[:200]))
        try:
            r = g.goto(u, timeout=45000, wait_until="domcontentloaded")
            g.wait_for_timeout(15000)
            print("\n==", u, "-> HTTP", r.status if r else None, "|", g.url, "|", g.title())
            print("szöveg:", re.sub(r"\s+", " ", g.inner_text("body"))[:500])
            print("címek:", json.dumps({k: [v[0], sorted(v[1])] for k, v in sorted(latott.items())}))
            for m in mintak:
                print("  ", *m)
        except Exception as e:
            print("\n==", u, type(e).__name__, str(e)[:200])
        g.close()
    b.close()
