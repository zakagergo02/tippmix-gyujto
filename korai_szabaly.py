import csv,gzip,glob,json,sys,unicodedata,re
from datetime import datetime as D
start=sys.argv[1]
LIG=[('Anglia – Premier Liga 2','Premier League'),('Spanyolország – Spanyol bajnokság 2','La Liga'),('Olaszország – Olasz A 2','Serie A'),('Németország – Bundesliga 1. 2','Bundesliga')]
T='1X2 - Rendes játékidő';F='%Y-%m-%d %H:%M'
def rd(f): return csv.DictReader(gzip.open(f,'rt',encoding='utf-8-sig'),delimiter=';')
def slug(s): return re.sub('[^a-z0-9]+','-',unicodedata.normalize('NFKD',s).encode('ascii','ignore').decode().lower()).strip('-')
M={}
for f in sorted(glob.glob('tippmix_adatok/tippmix_*_kozeli.csv.gz')):
    if f.split('tippmix_')[-1][:10]<start: continue
    for r in rd(f):
        l=[b for a,b in LIG if r['bajnoksag'].startswith(a)]
        if r['piac']!=T or not l: continue
        p=(D.strptime(r['kezdes'][:16],F)-D.strptime(r['gyujtes_ido'][:16],F)).total_seconds()/60
        if 60<=p<=180: M.setdefault((r['gyujtes_ido'],r['kezdes'],r['meccs'],l[0]),{})[r['kulcs']]=(float(r['odds']),r['kimenet'])
NEV={'Hull City':'Hull','Manchester City':'Man City','Manchester Utd.':'Man United','Nottingham':"Nott'm Forest",'Alavés':'Alaves','Ath. Bilbao':'Ath Bilbao','Atl. Madrid':'Ath Madrid','Celta Vigo':'Celta','Deportivo A Coruna':'La Coruna','Espanyol':'Espanol','R. Santander':'Santander','Real Sociedad':'Sociedad','Rayo Vallecano':'Vallecano','Internazionale':'Inter','1. FC Köln':'FC Koln','Bayern München':'Bayern Munich','Bremen':'Werder Bremen','E. Frankfurt':'Ein Frankfurt','Mönchengladbach':"M'gladbach",'Schalke':'Schalke 04','VfB Stuttgart':'Stuttgart'}
KOD={'Premier League':'E0','La Liga':'SP1','Serie A':'I1','Bundesliga':'D1'}
FD={}
for li,c in KOD.items():
    FD[li]=[]
    try:
        for r in csv.DictReader(open('../fd/%s.csv'%c,encoding='latin1')):
            if not r.get('FTHG') or not r.get('AvgH'): continue
            q=[1/float(r['Avg'+x]) for x in 'HDA'];lo,hi=.5,3.
            for _ in range(50):
                m=(lo+hi)/2
                if sum(x**m for x in q)<1: hi=m
                else: lo=m
            p=[x**m for x in q];h,a=int(float(r['FTHG'])),int(float(r['FTAG']))
            FD[li].append((D.strptime(r['Date'],'%d/%m/%Y').strftime('%Y-%m-%d'),r['HomeTeam'],r['AwayTeam'],(3 if h>a else h==a)-3*p[0]-p[1],(3 if a>h else h==a)-3*p[2]-p[1]))
    except (FileNotFoundError,KeyError,ValueError) as e: print('FD HIBA',li,repr(e),file=sys.stderr)
JATSZOTT={}   # a Tippmixen latott korabbi bajnokik csapatonkent: ha az eredmenyadatbol hianyzik egy, nincs jeloles
for f in [x for x in sorted(glob.glob('tippmix_adatok/tippmix_*.csv.gz')) if 'kozeli' not in x][-30:] if M else []:
    for r in rd(f):
        l=[b for a,b in LIG if r['bajnoksag'].startswith(a)]
        if l and r['piac']==T and ' - ' in r['meccs']:
            for x in r['meccs'].split(' - ',1): JATSZOTT.setdefault((l[0],NEV.get(x,x)),set()).add(r['kezdes'][:10])
def forma(li,csapat,nap):   # szerzett pont - oddsok szerint vart pont, utolso 5 bajnoki atlaga
    n=NEV.get(csapat,csapat);M5=sorted((d,x if h==n else y) for d,h,a,x,y in FD.get(li,[]) if n in(h,a) and d<nap)
    if len(M5)<5: return None
    latott=[d for d in JATSZOTT.get((li,n),()) if d<nap]
    if latott and max(latott)>M5[-1][0]: return None
    return round(sum(x for _,x in M5[-5:])/5,3)
out={};nem={}
for (gy,kz,me,li),v in sorted(M.items()):
    if not all(x in v for x in('home','draw','away')): continue
    k='korai-kifizetes__'+kz[:10]+'__'+slug(me)
    if k in out: continue
    arr=sum(1/v[x][0] for x in('home','draw','away'))-1
    fav=min(('home','away'),key=lambda x:v[x][0]);o,n=v[fav]
    if 1.30<=round(o,2)<=2.40 and arr<0.05:
        out[k]=dict(szabaly='korai-kifizetes',date=kz[:10],kickoff=kz[11:16],match=me,league=li,pick=n,odds=o,arres=round(arr,4),savedAt=gy);nem.pop(k,None);fo=forma(li,n,kz[:10]);out[k]['forma5']=fo;out[k]['csalodott']=None if fo is None else fo<=-0.325
    else: nem[k]='%s %s: favorit %s %.2f, arres %.1f%%'%(kz,me,n,o,100*arr)
for k,v in out.items():
    for f in glob.glob('elemzes/ertek_%s.csv.gz'%v['date']):
        for r in rd(f):
            if r['meccs']==v['match'] and r['piac']==T and r['kimenet']==v['pick'] and r['gyujtes_ido']==v['savedAt'] and r['valodi_esely_zaro']:
                v['pinCloseProb']=float(r['valodi_esely_zaro']);v['clv']=round(v['odds']*v['pinCloseProb']-1,4)
print(json.dumps(out,ensure_ascii=False,indent=1));print('NEM FELELT MEG:',*nem.values(),sep='\n',file=sys.stderr)
