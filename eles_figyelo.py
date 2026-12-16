"""
Élő Pinnacle-jel (tét nélküli teszt): kezdés előtt összeveti a Tippmix és a Pinnacle pillanatnyi oddsait.

Rögzített szabály (ugyanaz, mint az utólagos "Pinnacle-jel" tesztnél):
  1 < Tippmix odds x Pinnacle árrés nélküli esély <= 1,15; csak 1X2 és x,5-es gólszám, rendes játékidő;
  meccsenként egy jel (az első, azon belül a legnagyobb értékű). Csak a lenti ligák, kezdés előtt 8-50 perccel.

Lépések: Tippmix-oddsok -> 1 Pinnacle-lekérés (legfeljebb 5 bajnokság) -> jelek azonnali mentése (GitHub)
         -> a jelek Tippmix-oddsának újbóli megnézése 3, 6 és 10 perc múlva -> mentés.
Keret: havi 200 és naponta 14 (hétvége) / 4 (hétköznap) lekérés; e fölött leáll.

Kimenet (eles_adatok/): terv.json (közelgő meccsek), keret.json, jelek_ÉÉÉÉ-HH-NN.json, naplo.csv
Futtatás: python eles_figyelo.py [--teszt "Anglia – Angol Liga 1.=24" --perc 300]   (a teszt semmit nem ment)
"""
import argparse
import asyncio
import csv
import glob
import gzip
import json
import math
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pinnacle_gyujto as pg
import tippmix_gyujto as tg
from ertesito import kuld, sz
from oldalra import kuld_oldalra, tipp
from elemzes import arres_nelkul, tippmix_kulcs, vonal_str

BP = ZoneInfo("Europe/Budapest")
GYOKER = Path(__file__).parent
KI = GYOKER / "eles_adatok"
LIGAK = {  # Tippmix-név eleje -> OddsPapi bajnokság-azonosító (fontossági sorrendben)
    "Anglia – Premier Liga 2": 17, "Olaszország – Olasz A ": 23, "Spanyolország – Spanyol bajnokság": 8,
    "Németország – Bundesliga 1.": 35, "Franciaország – Francia bajnokság": 34, "Anglia – Angol Liga bajnokság": 18,
    "Olaszország – Olasz B ": 53, "Portugália – Portugál bajnokság": 238, "Hollandia – Holland bajnokság": 37,
    "Magyarország – NB I ": 187,
}
LIGANEV = {  # ahogy az oldalon megjelenik
    17: "Premier League", 23: "Serie A", 8: "La Liga", 35: "Bundesliga", 34: "Ligue 1", 18: "Championship",
    53: "Serie B", 238: "Portugál első osztály", 37: "Holland első osztály", 187: "NB I",
}
MIN_PERC, MAX_PERC = 8, 50
HAVI_KERET, NAPI_HETVEGE, NAPI_HETKOZNAP, ISMETLES_HATAR = 200, 14, 4, 8
VISSZANEZES = (3, 6, 10)  # perc
FORMA = "%Y-%m-%d %H:%M"


def most():
    return datetime.now(BP)


def olvas(nev, alap):
    f = KI / nev
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else alap


def ir(nev, adat):
    KI.mkdir(exist_ok=True)
    (KI / nev).write_text(json.dumps(adat, ensure_ascii=False, indent=1), encoding="utf-8")


def feltolt(uzenet):
    """Az eles_adatok mentése a tárolóba; ütközésnél újrapróbálja."""
    def git(*a):
        return subprocess.run(["git", *a], cwd=GYOKER, capture_output=True, text=True)
    git("add", "eles_adatok")
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    git("-c", "user.name=tippmix-bot", "-c", "user.email=tippmix-bot@users.noreply.github.com", "commit", "-m", uzenet)
    for _ in range(5):
        if git("pull", "--rebase", "-q").returncode == 0 and git("push", "-q").returncode == 0:
            return
    sys.exit("Hiba: nem sikerült menteni a tárolóba.")


# ------------------------------------------------------------------ Tippmix

def oldal_tipp(j):
    """Egy jel az OddsLens oldal formájában."""
    tipus, vonal, knev = j["kulcs"]
    if tipus == "1x2":
        szoveg = "Döntetlen" if knev == "X" else f"{j['kimenet']} győzelem"
    else:
        szoveg = f"{vonal.replace('.', ',')} gól {'felett' if knev == 'Over' else 'alatt'}"
    return tipp(f"elojel__{j['kezdes'][:10]}__{j['meccs_id']}", "elo", j["kezdes"], j["meccs"],
                LIGANEV.get(liga_azonosito(j["bajnoksag"] + " ", LIGAK), j["bajnoksag"].split(" – ")[-1]), szoveg, j["odds"], j["min_odds"])


def liga_azonosito(nev, ligak):
    return next((i for eleje, i in ligak.items() if nev.startswith(eleje)), None)


async def tippmix_meccsek(w, ligak, vege):
    tornak = [r for r in await w.dump(f"{tg.BASE}/tournaments/{tg.FOCI}") if r.get("_type") == "TOURNAMENT" and tg.kell_e(r)]
    ki = []

    async def egy(t, nev, tid):
        for r in await w.dump(f"{tg.BASE}/tournament-aggregator-groups-overview/{t['id']}/default-event-info/BOTH/3196,3197,3198"):
            if r.get("_type") != "MATCH":
                continue
            k = datetime.fromtimestamp(int(r["startTime"]) / 1000, BP)
            if most() < k <= vege:
                ki.append({"meccs_id": str(r["id"]), "meccs": r.get("name", ""), "bajnoksag": nev, "tid": tid,
                           "kezdes": k.strftime(FORMA), "kezdes_utc": k.astimezone(timezone.utc)})
    feladat = []
    for t in tornak:
        nev = f"{t.get('venueName', '')} – {t.get('name', '')}"
        tid = liga_azonosito(nev + " ", ligak)
        if tid:
            feladat.append(egy(t, nev, tid))
    await asyncio.gather(*feladat)
    return sorted(ki, key=lambda m: m["kezdes"])


async def tippmix_oddsok(w, meccs_id):
    """(típus, vonal, kimenet) -> {odds, piac, kimenet}; csak a szabályban szereplő piacok."""
    ki = {}
    for recs in await asyncio.gather(*(w.dump(f"{tg.BASE}/{meccs_id}/match-odds/market-group/{c}") for c in ("NEPSZERU", "Golok"))):
        for r in tg.oddsok_kinyerese(recs):
            k = tippmix_kulcs(r)
            if k and k[1] == "fulltime" and (k[0] == "1x2" or (k[0] == "totals" and k[2].endswith(".5"))) and r["odds"]:
                ki.setdefault((k[0], k[2], k[3]), {"odds": float(r["odds"]), "piac": r["piac"].strip(), "kimenet": r["kimenet"].strip()})
    return ki


# ------------------------------------------------------------------ Pinnacle

def csapatnevek():
    nev = {}
    for f in sorted(glob.glob(str(GYOKER / "pinnacle_adatok" / "oddspapi_meccsek_*.json.gz")))[-60:]:
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            for x in json.load(fh):
                nev[x["participant1Id"]], nev[x["participant2Id"]] = x["participant1Name"], x["participant2Name"]
    return nev


def pinnacle_eselyek(fixture, kat):
    """(típus, vonal, kimenet) -> árrés nélküli esély; felfüggesztett vagy hiányos piac kimarad."""
    p = fixture.get("bookmakerOdds", {}).get("pinnacle", {})
    if p.get("suspended") or not p.get("bookmakerIsActive", True):
        return {}
    ki = {}
    for mid, m in p.get("markets", {}).items():
        i = kat.get(mid)
        if not i or i["szakasz"] != "fulltime" or i["tipus"] not in ("1x2", "totals") or not m.get("marketActive", True):
            continue
        v = vonal_str(i["vonal"]) if i["tipus"] == "totals" else ""
        if i["tipus"] == "totals" and not v.endswith(".5"):
            continue
        sorok = []
        for oid, knev in i["kimenetek"].items():
            a = m.get("outcomes", {}).get(oid, {}).get("players", {}).get("0", {})
            sorok.append({"kimenet": knev, "ar": a.get("price") if a.get("active") else None})
        for knev, e in arres_nelkul(sorok, "ar").items():
            ki[(i["tipus"], v, knev)] = e
    return ki


# ------------------------------------------------------------------ Fő program

async def main(a):
    teszt = bool(a.teszt)
    ligak = {x.split("=")[0]: int(x.split("=")[1]) for x in a.teszt.split(";")} if teszt else LIGAK
    t0 = most()
    nap, ho = t0.strftime("%Y-%m-%d"), t0.strftime("%Y-%m")
    w = await tg.Wamp.connect()
    try:
        meccsek = await tippmix_meccsek(w, ligak, t0 + timedelta(hours=36))
        if not teszt:
            ir("terv.json", {"keszult": t0.strftime(FORMA), "meccsek": [
                {k: m[k] for k in ("kezdes", "bajnoksag", "meccs")} for m in meccsek]})
        ablak = [m for m in meccsek if MIN_PERC <= (m["kezdes_utc"] - t0).total_seconds() / 60 <= (a.perc or MAX_PERC)]
        print(f"{len(meccsek)} figyelt meccs 36 órán belül, {len(ablak)} az ablakban.")

        jelek = olvas(f"jelek_{nap}.json", {"ellenorzott": {}, "jelek": []})
        keret = olvas("keret.json", {})
        volt_jel = {j["meccs_id"] for j in jelek["jelek"]}
        ablak = [m for m in ablak if m["meccs_id"] not in volt_jel]
        havi, napi = keret.get(ho, 0), keret.get(nap, 0)
        uj = [m for m in ablak if m["meccs_id"] not in jelek["ellenorzott"]]
        napi_max = NAPI_HETVEGE if t0.weekday() >= 5 else NAPI_HETKOZNAP
        ok = ""
        if not ablak:
            ok = "nincs meccs az ablakban"
        elif not teszt and (havi >= HAVI_KERET or napi >= napi_max):
            ok = "elfogyott a keret"
        elif not teszt and not uj and napi >= ISMETLES_HATAR:
            ok = "minden meccset néztünk már, spórolunk a kerettel"
        if ok:
            print("Nincs lekérés:", ok)
            if not teszt:
                ir("utolso.json", {"ido": t0.strftime(FORMA), "allapot": ok, "uj_jelek": []})
                feltolt(f"Élő figyelő {t0:%Y-%m-%d %H:%M}: {ok}")
            return

        # legfeljebb 5 bajnokság: elöl, ahol még nem nézett meccs van, azon belül a fontosabb liga
        sorrend = list(ligak.values())
        ujak = {m["tid"] for m in uj}
        tidk = sorted({m["tid"] for m in ablak}, key=lambda t: (t not in ujak, sorrend.index(t)))[:5]
        ablak = [m for m in ablak if m["tid"] in tidk]

        tm = dict(zip([m["meccs_id"] for m in ablak], await asyncio.gather(*(tippmix_oddsok(w, m["meccs_id"]) for m in ablak))))
        ido = most()
        fx = pg.api("odds-by-tournaments", tournamentIds=",".join(map(str, tidk)), bookmaker="pinnacle")
        if not teszt:
            keret[ho], keret[nap] = havi + 1, napi + 1
            ir("keret.json", {k: v for k, v in keret.items() if k >= ho or len(k) == 7})
        if fx is None:
            if not teszt:
                ir("utolso.json", {"ido": t0.strftime(FORMA), "allapot": "HIBA: a Pinnacle-lekérés nem sikerült", "uj_jelek": []})
                feltolt(f"Élő figyelő {t0:%Y-%m-%d %H:%M}: hiba")
            sys.exit("Hiba: a Pinnacle-lekérés nem sikerült.")
        nevek, kat = csapatnevek(), pg.piac_katalogus()
        for f in fx:
            f["_kezd"] = pg.ts(f["startTime"])
            f["participant1Name"], f["participant2Name"] = nevek.get(f["participant1Id"], ""), nevek.get(f["participant2Id"], "")

        ujjelek, parositott, osszes = [], 0, []
        for m in ablak:
            # párosítás csak a saját bajnokságán belül
            f = pg.parosit([m], [x for x in fx if x["tournamentId"] == m["tid"]])[0][1]
            e = pinnacle_eselyek(f, kat) if f else {}
            print(f"{m['kezdes'][11:]} {m['meccs']} -> {f['participant1Name'] + ' - ' + f['participant2Name'] if f else 'NINCS PÁR'} | Tippmix {len(tm[m['meccs_id']])}, Pinnacle {len(e)} kimenet")
            if not e or not tm[m["meccs_id"]]:
                continue
            parositott += 1
            jelek["ellenorzott"][m["meccs_id"]] = ido.strftime(FORMA)
            jo = []
            for k, r in tm[m["meccs_id"]].items():
                if k in e:
                    ertek = r["odds"] * e[k] - 1
                    osszes.append((ertek, m["meccs"], r["piac"], r["kimenet"], r["odds"], round(1 / e[k], 2)))
                    if 0 < ertek <= 0.15:
                        jo.append((ertek, k, r))
            if jo:
                ertek, k, r = max(jo, key=lambda x: x[0])
                ujjelek.append({"meccs_id": m["meccs_id"], "fixture_id": f["fixtureId"], "kezdes": m["kezdes"], "bajnoksag": m["bajnoksag"],
                                "meccs": m["meccs"], "piac": r["piac"], "kimenet": r["kimenet"], "kulcs": list(k), "odds": r["odds"],
                                "pin_esely": round(e[k], 4), "min_odds": math.ceil(100 / e[k] - 1e-9) / 100, "ertek": round(ertek, 4),
                                "ido": ido.strftime("%Y-%m-%d %H:%M:%S"), "perc": round((m["kezdes_utc"] - ido).total_seconds() / 60), "kesobb": []})
        print("\nLegjobb értékek:")
        for x in sorted(osszes, reverse=True)[:10]:
            print(f"  {100 * x[0]:+5.1f}%  {x[1]} | {x[2]} | {x[3]} @ {x[4]} (Pinnacle tiszta: {x[5]})")
        if osszes:
            print(f"  átlag: {100 * sum(x[0] for x in osszes) / len(osszes):+.1f}% ({len(osszes)} odds)")
        print(f"{len(ujjelek)} jel.")
        if teszt:
            return

        for j in ujjelek:  # először az értesítés, mert a jel percekig él
            tipp = j["kimenet"] if j["kulcs"][0] == "1x2" else f"{j['kulcs'][1].replace('.', ',')} gól {'felett' if j['kulcs'][2] == 'Over' else 'alatt'}"
            kuld(f"{j['meccs']}: {tipp} @ {sz(j['odds'])}",
                 f"Legalább {sz(j['min_odds'])} oddsig jó. "
                 + f"Kezdés {j['kezdes'][11:]} ({j['perc']} perc múlva). {j['bajnoksag'].split(' – ')[-1]}. Tét nélküli teszt.", 5, ["zap"])

        kuld_oldalra([oldal_tipp(j) for j in ujjelek])

        jelek["jelek"] += ujjelek
        ir(f"jelek_{nap}.json", jelek)
        ir("utolso.json", {"ido": t0.strftime(FORMA), "allapot": f"kész: {len(ablak)} meccs, ebből párosítva {parositott}", "uj_jelek": ujjelek})
        naplo = KI / "naplo.csv"
        fej = not naplo.exists()
        with open(naplo, "a", newline="", encoding="utf-8") as fh:
            c = csv.writer(fh, delimiter=";")
            if fej:
                c.writerow(["ido", "meccsek", "parositva", "oddsok", "atlagos_ertek_%", "jelek"])
            c.writerow([ido.strftime(FORMA), len(ablak), parositott, len(osszes),
                        round(100 * sum(x[0] for x in osszes) / len(osszes), 2) if osszes else "", len(ujjelek)])
        feltolt(f"Élő figyelő {t0:%Y-%m-%d %H:%M}: {len(ujjelek)} jel")

        # meddig marad meg a jó odds?
        for p in VISSZANEZES if ujjelek else ():
            await asyncio.sleep(max(0, (ido + timedelta(minutes=p) - most()).total_seconds()))
            for j in ujjelek:
                if most() >= datetime.strptime(j["kezdes"], FORMA).replace(tzinfo=BP):
                    continue
                try:
                    r = (await tippmix_oddsok(w, j["meccs_id"])).get(tuple(j["kulcs"]))
                except ConnectionError:
                    continue
                j["kesobb"].append({"perc": p, "odds": r["odds"] if r else None, "megvan": bool(r and r["odds"] >= j["min_odds"])})
        if ujjelek:
            ir(f"jelek_{nap}.json", jelek)  # ugyanazok az objektumok, már a "kesobb" adatokkal
            feltolt(f"Élő figyelő {t0:%Y-%m-%d %H:%M}: visszanézés")
    finally:
        await w.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--teszt", default="", help='pl. "Anglia – Angol Liga 1.=24"; nem ment semmit')
    p.add_argument("--perc", type=int, default=0, help="tesztnél: hány percen belül kezdődő meccsek")
    asyncio.run(main(p.parse_args()))
