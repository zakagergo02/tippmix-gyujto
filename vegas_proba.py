"""Próba: szerepel-e a Vegas.hu az OddsPapi irodái között? (1 lekérés.) A Vegas.hu-t közvetlenül nem hívja,
mert az oldal a külföldi gépeket letiltja. Nem ment semmit."""
import pinnacle_gyujto as pg

d = pg.api("bookmakers") or []
d = d if isinstance(d, list) else list(d.values())
print(len(d), "iroda. Minta:", str(d[:2])[:400])
print("Találatok:", [x for x in d if any(s in str(x).lower() for s in ("vegas", "tippmix", ".hu", "-hu", "hungar", "altenar"))][:20])
