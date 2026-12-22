"""Best-effort public offers snapshot. Never publish stale offers as current."""
import json, re, datetime, pathlib, requests
from bs4 import BeautifulSoup
ROOT=pathlib.Path(__file__).parent
SOURCES={
 'Dirk':'https://www.dirk.nl/aanbiedingen',
 'Hoogvliet':'https://hoogvliet.nl/aanbiedingen',
 'Jumbo':'https://www.jumbo.com/aanbiedingen/nu',
 'Albert Heijn':'https://www.ah.nl/bonus'
}
# Scraping markup is fragile. Extract only explicit structured Product/Offer JSON-LD.
# If a source does not expose structured prices, report it as unavailable rather than inventing offers.
def nodes(obj):
 if isinstance(obj,list):
  for x in obj: yield from nodes(x)
 elif isinstance(obj,dict):
  yield obj
  for k in ('@graph','itemListElement','item','mainEntity'):
   if k in obj: yield from nodes(obj[k])
def extract(html,store,url):
 soup=BeautifulSoup(html,'html.parser'); results=[]
 for script in soup.select('script[type="application/ld+json"]'):
  try: payload=json.loads(script.string or script.get_text())
  except (ValueError,TypeError): continue
  for obj in nodes(payload):
   typ=obj.get('@type',[]); typ=[typ] if isinstance(typ,str) else typ
   if 'Product' not in typ or not obj.get('name'): continue
   offers=obj.get('offers',[]); offers=[offers] if isinstance(offers,dict) else offers
   for offer in offers:
    if not isinstance(offer,dict): continue
    try: price=float(str(offer.get('price','')).replace(',','.'))
    except ValueError: continue
    if not (0<price<10000): continue
    valid=offer.get('priceValidUntil')
    if valid:
     try:
      if datetime.date.fromisoformat(valid[:10])<datetime.date.today(): continue
     except ValueError: continue
    name=re.sub(r'\s+',' ',str(obj['name'])).strip()[:160]
    if not name: continue
    results.append(dict(name=name,brand=(obj.get('brand',{}).get('name','') if isinstance(obj.get('brand'),dict) else str(obj.get('brand',''))),size='',store=store,cat='Overig',price=price,old=None,icon='🛒',url=str(obj.get('url') or url),deal='Prijs uit gestructureerde productdata; controleer of dit een aanbieding is',validUntil=valid))
 return results

def main():
 alloffers=[]; status={}; today=datetime.datetime.now(datetime.timezone.utc).isoformat()
 for store,url in SOURCES.items():
  try:
   r=requests.get(url,timeout=25,headers={'User-Agent':'Mozilla/5.0 (compatible; personal-offers-dashboard/1.0)'})
   r.raise_for_status(); found=extract(r.text,store,url)
   # A product price alone is NOT proof of a discount. Don't publish it as an offer.
   status[store]=f'Pagina bereikbaar; {len(found)} productprijzen gevonden, maar geen betrouwbare aanbiedingsextractie geconfigureerd'
  except Exception as e: status[store]='Niet beschikbaar: '+type(e).__name__
 data={'updatedAt':today,'offers':alloffers,'sources':SOURCES,'status':status,'note':'Geen aanbiedingen gepubliceerd totdat per supermarkt een betrouwbare extractor met actieperiode en kortingsvoorwaarden is gevalideerd.'}
 (ROOT/'offers.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(json.dumps(status,ensure_ascii=False))
if __name__=='__main__':main()
