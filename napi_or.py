"""
Egész nap futó "őr": elvégzi az óránkénti munkákat, hogy ne kelljen mindegyiket kívülről indítani.

  :50 (8-21 óra)        Tippmix közeli gyűjtés, majd a Korai kifizetés "Fő lista" új meccseinek értesítése
  :12 (12-21), :42 (11-20)  élő Pinnacle-jel figyelő (eles_figyelo.py; a jelet az küldi ki)

Reggel egyszer kell elindítani. Egy GitHub-futás legfeljebb 6 óráig tarthat, ezért kb. 5 óra után
elindítja a saját folytatását, este 21:55-kor leáll. A két munka két külön mappában (a/ és b/) fut,
hogy a mentések ne zavarják egymást.

Környezet: NTFY_TOPIC, ODDSPAPI_KEY, TIPP_KULCS, GH_TOKEN, GITHUB_REPOSITORY; PROBA = "" | "1" | "2"
"""
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import requests

from ertesito import kuld, sz
from oldalra import kuld_oldalra, tipp

BP = ZoneInfo("Europe/Budapest")
A = Path(__file__).resolve().parent            # közeli gyűjtés + korai kifizetés
B = A.parent / "b"                             # élő figyelő
FD = A.parent / "fd"                           # eredmények a csillaghoz (nem kerül a tárolóba)
VEGE = (21, 55)
MAX_FUTAS = timedelta(hours=5, minutes=10)
PY = sys.executable
CSAK_FOLYTATAS = "napi_or.yml"
hibak = {}


def most():
    return datetime.now(BP)


def log(*x):
    print(f"[{most():%H:%M:%S}]", *x, flush=True)


def git(mappa, *a):
    return subprocess.run(["git", *a], cwd=mappa, capture_output=True, text=True)


def frissit(mappa):
    git(mappa, "pull", "--rebase", "--autostash", "-q")


def eredmeny(munka, sikeres):
    """Két egymás utáni hibánál szól, javulásnál nulláz."""
    hibak[munka] = 0 if sikeres else hibak.get(munka, 0) + 1
    if hibak[munka] == 2:
        kuld("Hiba a figyelésben", f"{munka}: kétszer egymás után nem sikerült. A következő időpontban újra próbálom.", 4, ["warning"])


# ------------------------------------------------------------------ munkák

def kozeli():
    frissit(A)
    r = subprocess.run([PY, "tippmix_gyujto.py", "--orak", "3", "--kozeli", "--tomorites"], cwd=A, timeout=900)
    ok = r.returncode == 0
    if ok:
        git(A, "add", "tippmix_adatok")
        if git(A, "diff", "--cached", "--quiet").returncode != 0:
            git(A, "-c", "user.name=tippmix-bot", "-c", "user.email=tippmix-bot@users.noreply.github.com",
                "commit", "-m", f"Közeli gyűjtés {most():%Y-%m-%d %H:%M}")
            ok = feltolt(A)
    eredmeny("Tippmix közeli gyűjtés", ok)
    log("közeli gyűjtés:", "kész" if ok else "HIBA")
    if ok:
        korai()


def feltolt(mappa):
    for i in range(5):
        if git(mappa, "-c", "user.name=tippmix-bot", "-c", "user.email=tippmix-bot@users.noreply.github.com",
               "pull", "--rebase", "-q").returncode == 0 and git(mappa, "push", "-q").returncode == 0:
            return True
        time.sleep(3 * (i + 1))
    return False


def eredmenyadat():
    """Naponta egyszer: a négy liga eredményei a csillaghoz. Ha nem megy, csillag nélkül folytatjuk."""
    FD.mkdir(exist_ok=True)
    for c in ("E0", "SP1", "I1", "D1"):
        f = FD / f"{c}.csv"
        if f.exists() and datetime.fromtimestamp(f.stat().st_mtime, BP).date() == most().date():
            continue
        for u in ("oguzkazankaya/mactahmin-data/main/data/2627", "maparan1903-bit/futbol-veri-deposu/main/data/fd/2627"):
            try:
                r = requests.get(f"https://raw.githubusercontent.com/{u}/{c}.csv", timeout=30)
                if r.status_code == 200 and b"HomeTeam" in r.content[:400]:
                    f.write_bytes(r.content)
                    break
            except requests.RequestException:
                pass


def korai():
    """A Fő lista (1,50-1,90) új, még el nem kezdődött meccsei -> értesítés, meccsenként egyszer."""
    nap = most().strftime("%Y-%m-%d")
    try:
        eredmenyadat()
        r = subprocess.run([PY, "korai_szabaly.py", nap], cwd=A, capture_output=True, text=True, timeout=300)
        talalat = json.loads(r.stdout)
    except Exception as e:
        eredmeny("Korai kifizetés figyelő", False)
        log("korai: HIBA", type(e).__name__)
        return
    eredmeny("Korai kifizetés figyelő", True)
    f = A / "eles_adatok" / "korai_ertesitve.json"
    volt = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    mai = {k: v for k, v in talalat.items() if v["date"] == nap and 1.495 <= v["odds"] < 1.905
           and v["kickoff"] > most().strftime("%H:%M")}
    uj = {k: v for k, v in mai.items() if k not in volt}
    log(f"korai: {len(talalat)} meccs felel meg, {len(uj)} új a Fő listán")
    # Minden mai meccset újraküldünk: ha egyszer nem sikerült, a következő órában pótlódik.
    eredmeny("Fő lista küldése az oldalra", kuld_oldalra([
        tipp(k, "fo", f"{nap} {v['kickoff']}", v["match"], v["league"], f"{v['pick']} győzelem", v["odds"], 1.50) for k, v in mai.items()]))
    if not uj:
        return
    sorok = [f"{'★ ' if v['csalodott'] else ''}{v['kickoff']} {v['match']}: {v['pick']} @ {sz(v['odds'])}"
             for v in sorted(uj.values(), key=lambda v: (not v["csalodott"], v["kickoff"]))]
    if kuld("Fő lista – korai kifizetés", "\n".join(sorok) + "\n\nNézd meg: ott a Korai kifizetés jelölés, és 1,50–1,90 az odds? Tét nélküli teszt.", 3, ["soccer"]):
        f.parent.mkdir(exist_ok=True)
        hatar = (most() - timedelta(days=7)).strftime("%Y-%m-%d")
        volt = {k: d for k, d in volt.items() if d >= hatar} | {k: nap for k in uj}
        f.write_text(json.dumps(volt, ensure_ascii=False, indent=1), encoding="utf-8")
        git(A, "add", "eles_adatok/korai_ertesitve.json")
        git(A, "-c", "user.name=tippmix-bot", "-c", "user.email=tippmix-bot@users.noreply.github.com", "commit", "-m", f"Korai kifizetés értesítve {most():%Y-%m-%d %H:%M}")
        feltolt(A)


def elo():
    """Külön folyamatként indul, mert jel esetén még 10 percig visszanézi az oddsot."""
    frissit(B)
    return subprocess.Popen([PY, "eles_figyelo.py"], cwd=B)


# ------------------------------------------------------------------ időzítés

def esemenyek(nap):
    e = [(nap.replace(hour=h, minute=50, second=0, microsecond=0), "kozeli") for h in range(8, 22)]
    e += [(nap.replace(hour=h, minute=12, second=0, microsecond=0), "elo") for h in range(12, 22)]
    e += [(nap.replace(hour=h, minute=42, second=0, microsecond=0), "elo") for h in range(11, 21)]
    return sorted(e)


def folytatas(proba=""):
    r = requests.post(f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/actions/workflows/{CSAK_FOLYTATAS}/dispatches",
                      headers={"Authorization": f"Bearer {os.environ['GH_TOKEN']}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"proba": proba}}, timeout=30)
    log("folytatás indítása: HTTP", r.status_code)
    return r.status_code in (200, 204)


def proba(p):
    if p == "2":
        kuld("Próba 2/2", "A program el tudta indítani a saját folytatását. Minden működik.", 3, ["white_check_mark"])
        return
    elment = kuld("Próba 1/2", "Ha ezt látod, az értesítés működik. Mindjárt jön a második.", 4, ["white_check_mark"])
    log("értesítés elment:", elment)
    f = elo()
    kozeli()
    log("élő figyelő kilépési kód:", f.wait(timeout=900))
    if not folytatas("2"):
        kuld("Próba 2/2", "A folytatás indítása NEM sikerült.", 4, ["warning"])
        sys.exit(1)


def main():
    p = os.environ.get("PROBA", "").strip()
    if p:
        return proba(p)
    kezdet = most()
    vege = kezdet.replace(hour=VEGE[0], minute=VEGE[1], second=0, microsecond=0)
    if kezdet >= vege:
        return log("Mára vége, nincs dolog.")
    terv = [e for e in esemenyek(kezdet) if e[0] > kezdet - timedelta(minutes=4)]
    log(f"Őr elindult, {len(terv)} feladat van hátra ma.")
    if kezdet.hour < 12:
        kuld("A mai figyelés elindult", "Egész nap fut. Csak akkor írok, ha van jel vagy hiba.", 2, ["eyes"])
    futo = None
    for ido, munka in terv:
        while (v := (ido - most()).total_seconds()) > 0:
            if most() - kezdet > MAX_FUTAS and v > 180 and (futo is None or futo.poll() is not None):
                for _ in range(3):
                    if folytatas():
                        return
                    time.sleep(20)
                kuld("Hiba a figyelésben", "A délutáni folytatás nem indult el. Holnap reggel újraindul.", 4, ["warning"])
                return
            time.sleep(min(v, 30))
        if futo is not None and futo.poll() is not None:
            eredmeny("Élő Pinnacle-jel", futo.returncode == 0)
            futo = None
        try:
            if munka == "kozeli":
                kozeli()
            elif futo is None:
                futo = elo()
                log("élő figyelő elindítva")
        except Exception as e:
            eredmeny(munka, False)
            log(munka, "HIBA", type(e).__name__, e)
    if futo is not None:
        futo.wait(timeout=900)
    log("Mára kész.")


if __name__ == "__main__":
    main()
