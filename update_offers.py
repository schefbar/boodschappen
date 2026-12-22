"""Dirk weekaanbiedingen: productkaarten, actieprijzen, beelden en geldigheid.

Bron is de publieke aanbiedingenpagina. Onzekere prijzen blijven ongepubliceerd.
"""
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urljoin
import requests
from bs4 import BeautifulSoup

BASE='https://www.dirk.nl'
PAGES=[BASE+'/aanbiedingen',BASE+'/aanbiedingen/vanaf-woensdag',BASE+'/aanbiedingen/vanaf-zondag']
OUT=Path(__file__).with_name('offers.json')
MONTHS={'januari':1,'februari':2,'maart':3,'april':4,'mei':5,'juni':6,'juli':7,'augustus':8,'september':9,'oktober':10,'november':11,'december':12}
ACTION=re.compile(r'\b(?:actie|aanbieding|feestprijs|stuntprijs|extreem goedkoop|korting|gratis|voor|van|weekend|op=op|kanskoop|per stuk|per kilo)\b',re.I)
OLDNEW=re.compile(r'\bvan\s+(\d{1,3}[.,]\d{2})(?:\s*-\s*\d{1,3}[.,]\d{2})?\s+(?:(\d{1,3})\s+)?(\d{2})(?!\d)',re.I)
EXPLICIT=re.compile(r'(?<!\d)(\d{1,3})[.,](\d{2})(?!\d)')
CENTS=re.compile(r'(?<!\d)(\d{2})(?!\d)')


def parse_price_prefix(prefix):
    """Only interpret text *before* the product title; never scan size/description.

    Returns (price, old). If the price cannot be identified unambiguously,
    return (None, None), rather than publishing a fabricated price.
    """
    prefix=re.sub(r'\s+',' ',prefix).strip()
    m=OLDNEW.search(prefix)
    if m:
        old=money(m[1])
        price=money((m[2] or '0')+'.'+m[3])
        if old and price and price<old:return price,old
    # Without a reference price, require a recognizable offer marker and
    # a single price at the end of the price block.
    if not re.search(r'\b(?:actie|feestprijs|stuntprijs|per stuk|per zak|per net|per bak|per schaal|per kilo|per pak|per fles|op=op|extreem goedkoop|voor)\b',prefix,re.I):
        return None,None
    # Strip quantities like 1 KILO and 250 GRAM, which aren't prices.
    prefix=re.sub(r'\b\d+(?:[.,]\d+)?\s*(?:kg|kilo|gram|g|ml|liter|cl|stuks)\b',' ',prefix,flags=re.I)
    # Price with explicit decimal point/comma.
    m=re.search(r'(?:^|\s)(\d{1,3}[.,]\d{2})\s*$',prefix)
    if m:return money(m[1]),None
    # Split euro/cents format, only at the very end.
    m=re.search(r'(?:^|\s)(\d{1,2})\s+(\d{2})\s*$',prefix)
    if m:return money(m[1]+'.'+m[2]),None
    # Standalone cents (99 -> EUR 0.99), only with an action marker.
    m=re.search(r'(?:^|\s)(\d{2})\s*$',prefix)
    if m:return money('0.'+m[1]),None
    return None,None


def money(value):
 try:
  n=float(str(value).replace(',','.'))
  return round(n,2) if 0<n<10000 else None
 except (ValueError,TypeError):return None

def clean(s):
 s=re.sub(r'\s+',' ',str(s or '')).strip()
 s=re.sub(r'^foto\s+van\s+','',s,flags=re.I)
 s=re.split(r'\bvan\s+\d+[.,]\d{2}\b',s,maxsplit=1,flags=re.I)[0]
 return s.strip()

def image(img):
 if not img:return None
 if isinstance(img,dict):return image(img.get('url') or img.get('contentUrl'))
 if isinstance(img,list):return next((v for x in img if (v:=image(x))),None)
 if hasattr(img,'get'):
  raw=img.get('data-src') or img.get('src') or img.get('data-original')
  if not raw and img.get('srcset'):raw=img['srcset'].split(',')[0].strip().split(' ')[0]
 else:raw=img
 if not isinstance(raw,str) or not raw.strip() or raw.startswith('data:'):return None
 url=urljoin(BASE,raw.strip())
 return url if url.startswith('https://') else None

def date_from_text(text,now):
 # Dates shown on Dirk's offer page e.g. 'tot en met za 26 december'.
 m=re.search(r'(?:tot\s+en\s+met|t/m)\s+(?:(?:ma|di|wo|do|vr|za|zo)(?:ndag)?\s+)?(\d{1,2})\s+('+ '|'.join(MONTHS)+r')(?:\s+(20\d{2}))?',text,re.I)
 if not m:return None
 day=int(m[1]);month=MONTHS[m[2].lower()];year=int(m[3]) if m[3] else now.year
 try:date=dt.date(year,month,day)
 except ValueError:return None
 if not m[3] and date<now-dt.timedelta(days=60):date=dt.date(year+1,month,day)
 return date.isoformat()

def card_offer(a,valid_until):
 href=a.get('href','')
 if '/boodschappen/' not in href:return None
 url=urljoin(BASE,href)
 # Restrict the text to a product tile; don't mix neighboring products.
 card=a
 for _ in range(5):
  parent=card.parent
  if parent is None or len(parent.get_text(' ',strip=True))>500:break
  card=parent
 text=' '.join(card.stripped_strings)
 if not text:return None
 name=clean(' '.join(a.stripped_strings))
 img=a.find('img') or card.find('img')
 if not name and img:name=clean(img.get('alt',''))
 # Remove trailing prices/offer labels from the product title.
 name=re.split(r'\b(?:actie|van\s+\d+[.,]\d{2}|voeg toe)\b',name,maxsplit=1,flags=re.I)[0].strip()
 if not 3<=len(name)<=150:return None
 # Only parse the price block before the product title.
 # This prevents "1 kg 99" or product IDs from becoming EUR 19.99.
 match=re.search(re.escape(name),text,re.I)
 prefix=text[:match.start()] if match else ''
 price,old=parse_price_prefix(prefix)
 if not price:return None
 # High single prices without a reference price are frequently merged digits.
 # Skip them until a structured price element confirms the amount.
 if old is None and price > 15:return None
 if old is not None and old<=price:old=None
 size=re.search(r'\b\d+(?:[.,]\d+)?\s*(?:gram|kg|g|ml|liter|stuks|cl)\b',text,re.I)
 deal='Actieprijs' if old else 'Aanbieding, normale prijs niet vermeld'
 if re.search(r'\d\s*\+\s*\d\s*gratis',text,re.I):deal=re.search(r'\d\s*\+\s*\d\s*gratis',text,re.I)[0]
 return {'id':url,'name':name,'brand':'','size':size[0] if size else '', 'store':'Dirk','cat':'Overig','price':price,'old':old,'image':image(img),'url':url,'deal':deal,'validFrom':None,'validUntil':valid_until}

def scrape(html,now):
 soup=BeautifulSoup(html,'html.parser')
 heading=' '.join(soup.stripped_strings)[:800]
 until=date_from_text(heading,now)
 found={}
 for a in soup.select('a[href*="/boodschappen/"]'):
  p=card_offer(a,until)
  if not p:continue
  # Prefer entries with old price or image when the same product occurs twice.
  prior=found.get(p['id'])
  if prior is None or (bool(p['old']),bool(p['image']))>(bool(prior['old']),bool(prior['image'])):found[p['id']]=p
 return list(found.values()),until

def inventory(html, parsed_offers):
    """Phase 1: inventory every linked product and unlinked offer image.

    This is an audit, not an additional price parser. Unrecognized cards are
    recorded for later inspection without putting uncertain prices on the site.
    """
    soup=BeautifulSoup(html,'html.parser')
    recognized={p['url'].split('?')[0] for p in parsed_offers}
    candidates={}

    def category_for(node):
        # Find nearest preceding section heading, with a bounded traversal.
        for heading in node.find_all_previous(['h2','h3'],limit=12):
            text=heading.get_text(' ',strip=True)
            if text and len(text)<90:return text
        return 'Onbekend'

    def tile(node):
        current=node
        for _ in range(5):
            parent=current.parent
            if parent is None or len(parent.get_text(' ',strip=True))>550:break
            current=parent
        return current

    for a in soup.select('a[href*="/boodschappen/"]'):
        url=urljoin(BASE,a.get('href','')).split('?')[0]
        card=tile(a)
        name=clean(' '.join(a.stripped_strings))
        img=a.find('img') or card.find('img')
        if not name and img:name=clean(img.get('alt',''))
        if not name:continue
        candidates[url]={
            'key':url,'name':name[:160],'category':category_for(card),
            'hasProductLink':True,'url':url,'image':image(img),
            'recognized':url in recognized,
            'reason':None if url in recognized else 'Prijs of actievoorwaarden niet betrouwbaar herkend',
            'sample':card.get_text(' ',strip=True)[:250]
        }

    # Offer images without a product URL are often grouped or promotional deals.
    for img in soup.find_all('img'):
        src=image(img)
        if not src or not re.search(r'offers(?:%2f|/)',src,re.I):continue
        if img.find_parent('a',href=re.compile('/boodschappen/')):continue
        card=tile(img)
        text=card.get_text(' ',strip=True)
        name=clean(img.get('alt','')) or clean(text[:100])
        if not name and not text:continue
        key='unlinked:'+src.split('?')[0]
        if key in candidates:continue
        candidates[key]={
            'key':key,'name':name[:160],'category':category_for(card),
            'hasProductLink':False,'url':None,'image':src,
            'recognized':False,'reason':'Actie zonder productlink; prijs nog niet gevalideerd',
            'sample':text[:250]
        }

    categories={}
    for item in candidates.values():
        cat=item['category']
        counts=categories.setdefault(cat,{'found':0,'recognized':0,'unrecognized':0})
        counts['found']+=1
        counts['recognized' if item['recognized'] else 'unrecognized']+=1
    all_items=list(candidates.values())
    return {
        'candidateCount':len(all_items),
        'recognizedCount':sum(x['recognized'] for x in all_items),
        'unrecognizedCount':sum(not x['recognized'] for x in all_items),
        'unlinkedCount':sum(not x['hasProductLink'] for x in all_items),
        'byCategory':categories,
        'unrecognized':[x for x in all_items if not x['recognized']]
    }


def main():
 now=dt.datetime.now(dt.timezone.utc)
 session=requests.Session();session.headers.update({'User-Agent':'Mozilla/5.0'})
 offers={};status={};periods={};audit=None
 for url in PAGES:
  try:
   r=session.get(url,timeout=30);r.raise_for_status()
   items,until=scrape(r.text,now.date())
   # Avoid mixing future offers into current results.
   if url!=PAGES[0]:
    status[url]='Pagina gecontroleerd; toekomstige acties niet toegevoegd ('+str(len(items))+')'
    continue
   audit=inventory(r.text,items)
   for p in items:offers[p['id']]=p
   periods[url]=until
   status[url]=f'{len(items)} aanbiedingen herkend; einddatum {until or "onbekend"}'
  except requests.RequestException as e:status[url]='Ophalen mislukt: '+type(e).__name__
 data={'updatedAt':now.isoformat(),'offers':list(offers.values()),'sources':{'Dirk':PAGES[0]},'audit':audit,'status':{'Dirk':status.get(PAGES[0],'Niet gecontroleerd'),'details':status},'note':'Aanbiedingen zonder oude prijs hebben old=null. Geldigheid alleen indien herkenbaar op bronpagina; controleer prijzen bij Dirk.'}
 OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(data['status']['Dirk'])
 if audit:print('INVENTARISATIE:',audit['candidateCount'],'kandidaten,',audit['unrecognizedCount'],'nog niet herkend,',audit['unlinkedCount'],'zonder productlink')
if __name__=='__main__':main()
