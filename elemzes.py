"""
Tippmix vs. Pinnacle összevetés egy napra.

Minden olyan Tippmix-oddsra, amelynek van Pinnacle-megfelelője:
  - a Pinnacle árrés nélküli ("valódi") esélye zárókor és a Tippmix-mentés pillanatában,
  - érték = Tippmix odds × valódi esély − 1   (pozitív = a Tippmix drágábban adja a piacnál).

Kimenet:
  elemzes/ertek_ÉÉÉÉ-HH-NN.csv.gz   – soronként minden párosított odds
  elemzes/napi_osszesito.csv        – naponta piactípusonként: darab, átlagos érték, pozitív arány
                                      (csak a reggeli, 24 órás gyűjtésből, hogy a napok összevethetők maradjanak)
  elemzes/idosav_osszesito.csv      – naponta kezdésig hátralévő idősávonként és piactípusonként:
                                      átlagos érték mentéskor és zárókor, pozitív arány mentéskor
                                      (az óránkénti "közeli" gyűjtésekkel együtt)
Futtatás:  python elemzes.py [--datum ÉÉÉÉ-HH-NN]   (alap: tegnap)
"""
import argparse
import csv
import glob
import gzip
from collections import defaultdict
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

BP = ZoneInfo("Europe/Budapest")
GYOKER = Path(__file__).parent
KI = GYOKER / "elemzes"

SZAKASZ = {"Rendes játékidő": "fulltime", "1. félidő": "p1", "2. félidő": "p2"}
SZAKASZ_HU = {"fulltime": "", "p1": " – 1. félidő", "p2": " – 2. félidő"}
VONALAS = {"totals", "teamtotals-team1", "teamtotals-team2", "totals-corners", "teamtotals-corners-team1",
           "teamtotals-corners-team2", "totals-bookings", "teamtotals-bookings-team1", "teamtotals-bookings-team2"}
KATEGORIA = {
    "1x2": "1X2", "totals": "Gólszám", "teamtotals-team1": "Csapat gólszám", "teamtotals-team2": "Csapat gólszám",
    "bothteamsscore": "Mindkét csapat szerez gólt", "doublechance": "Kétesély", "drawnobet": "Döntetlennél visszajár",
    "totals-corners": "Szögletszám", "teamtotals-corners-team1": "Csapat szögletszám",
    "teamtotals-corners-team2": "Csapat szögletszám", "totals-bookings": "Lapok (számolás eltérhet)",
    "teamtotals-bookings-team1": "Csapat lapok (számolás eltérhet)",
    "teamtotals-bookings-team2": "Csapat lapok (számolás eltérhet)", "oddeven": "Gólszám páros/páratlan",
}


def vonal_str(x):
    try:
        return f"{float(x):g}"
    except (TypeError, ValueError):
        return ""


def tippmix_kulcs(r):
    """Tippmix-sor -> (pinnacle_tipus, szakasz, vonal, kimenet) vagy None."""
    t, k, cs = r.get("tipus_en", ""), r.get("kulcs", ""), r.get("csapat", "")
    sz = SZAKASZ.get(r.get("szakasz", ""))
    if not t or not sz:
        return None
    v = vonal_str(r.get("param1"))
    ou = {"over": "Over", "under": "Under"}.get(k)
    team = {"home": "team1", "away": "team2"}.get(cs)
    if t == "Winner" and k in ("home", "away"):
        return ("1x2", sz, "", "1" if k == "home" else "2")
    if t == "Draw" and k == "draw":
        return ("1x2", sz, "", "X")
    if t == "Total Score Over":
        return ("totals", sz, v, "Over")
    if t == "Total Score Under":
        return ("totals", sz, v, "Under")
    if t == "Team Score Over/Under" and ou and team:
        return (f"teamtotals-{team}", sz, v, ou)
    if t == "Both Teams To Score" and k in ("yes", "no"):
        return ("bothteamsscore", sz, "", "Yes" if k == "yes" else "No")
    if t == "Double Chance" and k in ("home_draw", "home_away", "away_draw"):
        return ("doublechance", sz, "", {"home_draw": "1X", "home_away": "12", "away_draw": "2X"}[k])
    if t == "Winner with money back on draw" and k in ("home", "away"):
        return ("drawnobet", sz, "", "1" if k == "home" else "2")
    if t == "Corners Over/Under" and ou:
        return ("totals-corners", sz, v, ou)
    if t == "Team Corners Over/Under" and ou and team:
        return (f"teamtotals-corners-{team}", sz, v, ou)
    if t == "Cards Over/Under" and ou:
        return ("totals-bookings", sz, v, ou)
    if t == "Team Cards Over/Under" and ou and team:
        return (f"teamtotals-bookings-{team}", sz, v, ou)
    if t == "Score Odd":
        return ("oddeven", sz, "", "Odd")
    if t == "Score Even":
        return ("oddeven", sz, "", "Even")
    return None


IDOSAVOK = [(1, "0–1 óra"), (2, "1–2 óra"), (3, "2–3 óra"), (6, "3–6 óra"), (12, "6–12 óra"), (99, "12+ óra")]


def idosav(orak):
    return next(nev for hatar, nev in IDOSAVOK if orak <= hatar)


def olvas(utvonal):
    nyit = gzip.open if str(utvonal).endswith(".gz") else open
    with nyit(utvonal, "rt", encoding="utf-8-sig", newline="") as fh:
        yield from csv.DictReader(fh, delimiter=";")


def arres_nelkul(sorok, mezo, osszeg=1.0):
    """Egy piac kimenetei -> árrés nélküli esélyek (csak ha minden kimenetnek van ára).
    osszeg: a kimenetek valódi esélyeinek összege (kétesélynél 2, mert minden eredményt két kimenet fed le)."""
    arak = [float(r[mezo]) if r.get(mezo) not in ("", None) else None for r in sorok]
    if any(a is None or a <= 1 for a in arak):
        return {}
    s = sum(1 / a for a in arak)
    return {r["kimenet"]: osszeg * (1 / a) / s for r, a in zip(sorok, arak)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--datum")
    p.add_argument("--ujra", action="store_true", help="akkor is lefut, ha erre a napra már kész az elemzés")
    a = p.parse_args()
    nap = datetime.strptime(a.datum, "%Y-%m-%d").date() if a.datum else (datetime.now(BP) - timedelta(days=1)).date()
    pin_fajl = GYOKER / "pinnacle_adatok" / f"pinnacle_{nap}.csv.gz"
    if not pin_fajl.exists():
        print(f"Nincs Pinnacle-adat erre a napra: {nap}")
        return
    if not a.ujra and (KI / f"ertek_{nap}.csv.gz").exists():
        print(f"Erre a napra ({nap}) már kész az elemzés – kihagyva. Újra: --ujra")
        return

    # Pinnacle: (tippmix_meccs_id, gyujtes_ido, tipus, szakasz, vonal, kimenet) -> valódi esély zárókor / mentéskor
    piacok = defaultdict(list)
    for r in olvas(pin_fajl):
        if r["szakasz"] not in ("fulltime", "p1", "p2"):
            continue
        piacok[(r["tippmix_meccs_id"], r["gyujtes_ido"], r["piac_id"])].append(r)
    pin = {}
    for (mid, gy, _), sorok in piacok.items():
        osszeg = 2.0 if sorok[0]["piac_tipus"] == "doublechance" else 1.0
        zaro, most = arres_nelkul(sorok, "zaro_ar", osszeg), arres_nelkul(sorok, "ar_gyujteskor", osszeg)
        for r in sorok:
            v = vonal_str(r["vonal"]) if r["piac_tipus"] in VONALAS else ""
            kulcs = (mid, gy, r["piac_tipus"], r["szakasz"], v, r["kimenet"])
            pin[kulcs] = (zaro.get(r["kimenet"]), most.get(r["kimenet"]), r["zaro_ar"], r["fixture_id"])

    # Tippmix-sorok erre a napra
    fajlok = []
    for d in (nap - timedelta(days=1), nap):
        fajlok += [f for f in glob.glob(str(GYOKER / "tippmix_adatok" / f"tippmix_{d:%Y-%m-%d}_*.csv*")) if "_proba" not in f]
    KI.mkdir(exist_ok=True)
    mezok = ["kezdes", "bajnoksag", "meccs", "gyujtes_ido", "forras", "orak_kezdesig", "kategoria", "piac", "kimenet", "tippmix_odds",
             "pinnacle_zaro_ar", "valodi_esely_zaro", "ertek_zaro", "valodi_esely_mentéskor", "ertek_mentéskor",
             "fixture_id"]
    stat = defaultdict(lambda: [0, 0.0, 0, 0])  # db, érték összeg, >0 db, >5% db
    legjobbak = []
    sav = defaultdict(lambda: [0, 0.0, 0, 0.0, 0])  # db, érték zárókor összeg, mentéskori db, mentéskori összeg, mentéskor >0
    with gzip.open(KI / f"ertek_{nap}.csv.gz", "wt", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=mezok, delimiter=";")
        w.writeheader()
        for f in sorted(fajlok):
            forras = "kozeli" if "_kozeli" in f else "napi"
            for r in olvas(f):
                if not r.get("kezdes", "").startswith(str(nap)):
                    continue
                k = tippmix_kulcs(r)
                if not k:
                    continue
                talalat = pin.get((r["meccs_id"], r["gyujtes_ido"], *k))
                if not talalat or talalat[0] is None:
                    continue
                zaro_p, most_p, zaro_ar, fid = talalat
                odds = float(r["odds"])
                ert_z = odds * zaro_p - 1
                ert_m = odds * most_p - 1 if most_p else None
                kat = KATEGORIA[k[0]] + SZAKASZ_HU[k[1]]
                orak = (datetime.strptime(r["kezdes"], "%Y-%m-%d %H:%M")
                        - datetime.strptime(r["gyujtes_ido"], "%Y-%m-%d %H:%M")).total_seconds() / 3600
                w.writerow({"kezdes": r["kezdes"], "bajnoksag": r["bajnoksag"], "meccs": r["meccs"],
                            "gyujtes_ido": r["gyujtes_ido"], "forras": forras, "orak_kezdesig": round(orak, 2),
                            "kategoria": kat, "piac": r["piac"],
                            "kimenet": r["kimenet"], "tippmix_odds": odds, "pinnacle_zaro_ar": zaro_ar,
                            "valodi_esely_zaro": round(zaro_p, 4), "ertek_zaro": round(ert_z, 4),
                            "valodi_esely_mentéskor": round(most_p, 4) if most_p else "",
                            "ertek_mentéskor": round(ert_m, 4) if ert_m is not None else "", "fixture_id": fid})
                b = sav[(idosav(orak), kat)]
                b[0] += 1; b[1] += ert_z
                if ert_m is not None:
                    b[2] += 1; b[3] += ert_m; b[4] += ert_m > 0
                if forras != "napi":
                    continue
                s = stat[kat]
                s[0] += 1; s[1] += ert_z; s[2] += ert_z > 0; s[3] += ert_z > 0.05
                legjobbak.append((ert_z, r["meccs"], r["piac"], r["kimenet"], odds, zaro_p))

    osszesito = KI / "napi_osszesito.csv"
    uj = not osszesito.exists()
    regi = [] if uj else [x for x in olvas(osszesito) if x["nap"] != str(nap)]
    with open(osszesito, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(["nap", "kategoria", "db", "atlagos_ertek_%", "pozitiv_%", "5%_feletti_%"])
        for x in regi:
            w.writerow([x["nap"], x["kategoria"], x["db"], x["atlagos_ertek_%"], x["pozitiv_%"], x["5%_feletti_%"]])
        for kat, (db, osz, poz, ot) in sorted(stat.items()):
            w.writerow([nap, kat, db, round(100 * osz / db, 2), round(100 * poz / db, 1), round(100 * ot / db, 1)])

    sav_fajl = KI / "idosav_osszesito.csv"
    regi = [] if not sav_fajl.exists() else [x for x in olvas(sav_fajl) if x["nap"] != str(nap)]
    fej = ["nap", "idosav", "kategoria", "db", "atl_ertek_mentéskor_%", "pozitiv_mentéskor_%", "atl_ertek_zaro_%"]
    sorrend = {nev: i for i, (_, nev) in enumerate(IDOSAVOK)}
    with open(sav_fajl, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh, delimiter=";")
        w.writerow(fej)
        for x in regi:
            w.writerow([x[m] for m in fej])
        for (sv, kat), (db, oz, dm, om, pm) in sorted(sav.items(), key=lambda x: (sorrend[x[0][0]], x[0][1])):
            w.writerow([nap, sv, kat, db, round(100 * om / dm, 2) if dm else "",
                        round(100 * pm / dm, 2) if dm else "", round(100 * oz / db, 2)])

    print(f"{nap}: {sum(s[0] for s in stat.values())} párosított Tippmix-odds (reggeli gyűjtés)\n")
    print(f"{'Kategória':45} {'db':>6} {'átl. érték':>10} {'pozitív':>8} {'>5%':>6}")
    for kat, (db, osz, poz, ot) in sorted(stat.items(), key=lambda x: -x[1][0]):
        print(f"{kat:45} {db:6} {100 * osz / db:9.1f}% {100 * poz / db:7.1f}% {100 * ot / db:5.1f}%")
    print(f"\nIdősávok (kezdésig hátralévő idő, minden gyűjtés):")
    print(f"{'Idősáv':10} {'db':>7} {'mentéskor':>10} {'zárókor':>9}")
    for _, nev in IDOSAVOK:
        t = [v for (sv, _), v in sav.items() if sv == nev]
        db, dm = sum(v[0] for v in t), sum(v[2] for v in t)
        if db:
            ment = f"{100 * sum(v[3] for v in t) / dm:9.1f}%" if dm else f"{'–':>10}"
            print(f"{nev:10} {db:7} {ment} {100 * sum(v[1] for v in t) / db:8.1f}%")
    print("\nLegnagyobb eltérések (gyanús párosításra is utalhat!):")
    for e, m, pi, ki, o, pz in sorted(legjobbak, reverse=True)[:15]:
        print(f"  {100 * e:+6.1f}%  {m} | {pi} | {ki} @ {o}  (Pinnacle valódi: {1 / pz:.2f})")


if __name__ == "__main__":
    main()
