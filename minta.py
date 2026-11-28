import asyncio, json, collections
import tippmix_gyujto as t
async def main():
    w = await t.Wamp.connect()
    recs = await w.dump(f"{t.BASE}/tournament-aggregator-groups-overview/304261874774142976/default-event-info/BOTH/3196,3197,3198")
    m = [r for r in recs if r.get("_type") == "MATCH"][0]
    print("MATCH:", json.dumps(m, ensure_ascii=False)[:2500])
    for c in t.PIACCSOPORTOK:
        rr = await w.dump(f"{t.BASE}/{m['id']}/match-odds/market-group/{c}")
        oc = [r for r in rr if r["_type"] == "OUTCOME"]
        types = collections.Counter((o.get("typeName"), o.get("eventPartName"), o.get("headerNameKey")) for o in oc)
        print(f"\n== {c}: {len(oc)} outcome; típusok:", types.most_common(40))
        mk = [r for r in rr if r["_type"] == "MARKET"]
        print("  piac kulcsok:", sorted(mk[0].keys()))
        print("  outcome kulcsok:", sorted(oc[0].keys()))
        for o in oc[:2]: print("  ", json.dumps({k: v for k, v in o.items() if not isinstance(v, (dict, list))}, ensure_ascii=False)[:700])
    await w.close()
asyncio.run(main())
