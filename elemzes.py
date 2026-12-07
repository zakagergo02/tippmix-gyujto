"""
Tippmix vs. Pinnacle összevetés egy napra.

Minden olyan Tippmix-oddsra, amelynek van Pinnacle-megfelelője:
  - a Pinnacle árrés nélküli ("valódi") esélye zárókor és a Tippmix-mentés pillanatában,
  - érték = Tippmix odds × valódi esély − 1   (pozitív = a Tippmix drágábban adja a piacnál).

Kimenet:
  elemzes/ertek_ÉÉÉÉ-HH-NN.csv.gz   – soronként minden párosított odds
  elemzes/napi_osszesito.csv        – naponta piactípusonként: darab, átlagos érték, pozitív arány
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
    mezok = ["kezdes", "bajnoksag", "meccs", "gyujtes_ido", "kategoria", "piac", "kimenet", "tippmix_odds",
             "pinnacle_zaro_ar", "valodi_esely_zaro", "ertek_zaro", "valodi_esely_mentéskor", "ertek_mentéskor",
             "fixture_id"]
    stat = defaultdict(lambda: [0, 0.0, 0, 0])  # db, érték összeg, >0 db, >5% db
    legjobbak = []
    with gzip.open(KI / f"ertek_{nap}.csv.gz", "wt", newline="", encoding="utf-8-sig") as fh:
        w = csv.DictWriter(fh, fieldnames=mezok, delimiter=";")
        w.writeheader()
        for f in sorted(fajlok):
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
                w.writerow({"kezdes": r["kezdes"], "bajnoksag": r["bajnoksag"], "meccs": r["meccs"],
                            "gyujtes_ido": r["gyujtes_ido"], "kategoria": kat, "piac": r["piac"],
                            "kimenet": r["kimenet"], "tippmix_odds": odds, "pinnacle_zaro_ar": zaro_ar,
                            "valodi_esely_zaro": round(zaro_p, 4), "ertek_zaro": round(ert_z, 4),
                            "valodi_esely_mentéskor": round(most_p, 4) if most_p else "",
                            "ertek_mentéskor": round(ert_m, 4) if ert_m is not None else "", "fixture_id": fid})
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

    print(f"{nap}: {sum(s[0] for s in stat.values())} párosított Tippmix-odds\n")
    print(f"{'Kategória':45} {'db':>6} {'átl. érték':>10} {'pozitív':>8} {'>5%':>6}")
    for kat, (db, osz, poz, ot) in sorted(stat.items(), key=lambda x: -x[1][0]):
        print(f"{kat:45} {db:6} {100 * osz / db:9.1f}% {100 * poz / db:7.1f}% {100 * ot / db:5.1f}%")
    print("\nLegnagyobb eltérések (gyanús párosításra is utalhat!):")
    for e, m, pi, ki, o, pz in sorted(legjobbak, reverse=True)[:15]:
        print(f"  {100 * e:+6.1f}%  {m} | {pi} | {ki} @ {o}  (Pinnacle valódi: {1 / pz:.2f})")


if __name__ == "__main__":
    main()
