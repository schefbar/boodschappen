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
REPORT=Path(__file__).with_name('validation.json')
MONTHS={'januari':1,'februari':2,'maart':3,'april':4,'mei':5,'juni':6,'juli':7,'augustus':8,'september':9,'oktober':10,'november':11,'december':12}
ACTION=re.compile(r'\b(?:actie|aanbieding|feestprijs|stuntprijs|extreem goedkoop|korting|gratis|voor|van|weekend|op=op|kanskoop|per stuk|per kilo)\b',re.I)
OLDNEW=re.compile(r'\bvan\s+(\d{1,3}[.,]\d{2})(?:\s*-\s*\d{1,3}[.,]\d{2})?\s+(?:(\d{1,3})\s+)?(\d{2})(?!\d)',re.I)
EXPLICIT=re.compile(r'(?<!\d)(\d{1,3})[.,](\d{2})(?!\d)')
CENTS=re.compile(r'(?<!\d)(\d{2})(?!\d)')


def parse_price_prefix(prefix):
    """Read the price before a product title in a Dirk offer tile.

    The offer listing itself is evidence that the tile is an offer; an extra
    word such as ACTIE is not required. Reject ambiguous digit sequences.
    """
    prefix=re.sub(r'\s+',' ',prefix).strip()
    m=OLDNEW.search(prefix)
    if m:
        old=money(m[1]);price=money((m[2] or '0')+'.'+m[3])
        if old and price and price<old:return price,old
    # Strip quantity badges, including 6-PACK, 200 GRAM and 15 STUKS.
    prefix=re.sub(r'\b\d+(?:[.,]\d+)?\s*[- ]\s*(?:pack|stuks|kg|kilo|gram|g|ml|liter|cl)\b',' ',prefix,flags=re.I)
    prefix=re.sub(r'\b\d+(?:[.,]\d+)?\s*(?:pack|stuks|kg|kilo|gram|g|ml|liter|cl)\b',' ',prefix,flags=re.I)
    prefix=re.sub(r'\s+',' ',prefix).strip()
    # Price must be at the END of the prefix, directly before the title.
    m=re.search(r'(?:^|\s)(\d{1,3}[.,]\d{2})$',prefix)
    if m:return money(m[1]),None
    m=re.search(r'(?:^|\s)(\d{1,2})\s+(\d{2})$',prefix)
    if m:return money(m[1]+'.'+m[2]),None
    m=re.search(r'(?:^|\s)(\d{2})$',prefix)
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

    def unlinked_tile(img):
        """Select the smallest card containing this image and its own price/name.

        Refuse category-sized containers with several offer images.
        """
        alt=clean(img.get('alt',''))
        node=img
        for _ in range(9):
            node=node.parent
            if node is None or node.name in ('body','html'):
                break
            text=' '.join(node.stripped_strings)
            if len(text)>650:
                break
            pictures=[im for im in node.find_all('img') if image(im) and re.search(r'offers(?:%2f|/)',image(im),re.I)]
            if len(pictures)>1:
                break
            if alt and alt.casefold() not in text.casefold():
                continue
            if alt:
                m=re.search(re.escape(alt),text,re.I)
                if m and parse_price_prefix(text[:m.start()])[0] is not None:
                    return node,text
        return None,''

    # Offer images without a product URL are often grouped or promotional deals.
    for img in soup.find_all('img'):
        src=image(img)
        if not src or not re.search(r'offers(?:%2f|/)',src,re.I):continue
        if img.find_parent('a',href=re.compile('/boodschappen/')):continue
        card,text=unlinked_tile(img)
        name=clean(img.get('alt','')) or clean(text[:100])
        if not name and not text:continue
        key='unlinked:'+src.split('?')[0]
        if key in candidates:continue
        candidates[key]={
            'key':key,'name':name[:160],'category':category_for(card or img),
            'hasProductLink':False,'url':None,'image':src,
            'recognized':False,'reason':'Actie zonder productlink; prijs nog niet gevalideerd',
            'sample':text[:500],
            'cardLocated':card is not None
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


def parse_unlinked(candidate, valid_until):
    """Turn an audited, unlinked Dirk offer tile into a priced group offer.

    The sample must have a price immediately before the product/offer name.
    Never infer a discount or expand an 'of' group into separate products.
    """
    if candidate.get('hasProductLink') or not candidate.get('image'):
        return None
    name=clean(candidate.get('name'))
    text=re.sub(r'\s+',' ',candidate.get('sample','')).strip()
    if not name or not text:
        return None
    match=re.search(re.escape(name),text,re.I)
    if not match:
        return None
    prefix=text[:match.start()].strip()
    price,old=parse_price_prefix(prefix)
    if not price or (old is None and price>15):
        return None
    # The original image URL identifies a promotion even without a product URL.
    key='dirk-group:'+candidate['image'].split('?')[0]
    suffix=text[match.end():].strip()
    return {
        'id':key,'name':name,'brand':'','size':suffix[:100],
        'store':'Dirk','cat':candidate.get('category') or 'Overig',
        'price':price,'old':old,'image':candidate['image'],
        'url':BASE+'/aanbiedingen',
        'deal':'Groepsaanbieding / meerdere varianten' if re.search(r'\bof\b',name,re.I) else ('Actieprijs' if old else 'Aanbieding zonder normale prijs'),
        'validFrom':None,'validUntil':valid_until
    }


def quality_check(offers, audit, previous, now, source_ok):
    """Validate before publication; return accepted offers and a readable report."""
    problems=[];warnings=[];accepted=[];seen=set()
    for item in offers:
        reasons=[]
        ident=str(item.get('id') or '').strip()
        name=str(item.get('name') or '').strip()
        try:
            price=float(item.get('price'))
        except (ValueError,TypeError):price=0
        old=item.get('old')
        try:old=float(old) if old is not None else None
        except (ValueError,TypeError):old=-1
        if not ident or ident in seen:reasons.append('dubbel of ontbrekend ID')
        if len(name)<3 or len(name)>160:reasons.append('ongeldige productnaam')
        if not 0.05<=price<=250:reasons.append('onwaarschijnlijke actieprijs')
        if old is not None and (old<=price or old>500):reasons.append('ongeldige normale prijs')
        if not item.get('image'):warnings.append({'id':ident,'warning':'productfoto ontbreekt'})
        until=item.get('validUntil')
        if until:
            try:
                if dt.date.fromisoformat(until)<now.date():reasons.append('aanbieding verlopen')
            except ValueError:reasons.append('ongeldige einddatum')
        else:warnings.append({'id':ident,'warning':'einddatum onbekend'})
        if reasons:problems.append({'id':ident,'name':name,'reasons':reasons})
        else:accepted.append(item);seen.add(ident)
    previous_count=len(previous.get('offers',[])) if isinstance(previous,dict) else 0
    new_count=len(accepted)
    blocked=[]
    if not source_ok:blocked.append('Dirk-bron kon niet worden opgehaald')
    if new_count==0:blocked.append('geen geldige aanbiedingen gevonden')
    if previous_count>=30 and new_count<previous_count*0.6:
        blocked.append(f'grote daling: {previous_count} naar {new_count} aanbiedingen (>40%)')
    if audit and audit.get('candidateCount',0)>=30 and new_count<audit['candidateCount']*0.6:
        blocked.append('minder dan 60% van de gevonden kandidaten gevalideerd')
    return accepted,{
        'checkedAt':now.isoformat(),'sourceAvailable':source_ok,
        'candidateCount':audit.get('candidateCount') if audit else None,
        'previousPublishedCount':previous_count,'rawOfferCount':len(offers),
        'acceptedCount':new_count,'rejectedCount':len(problems),
        'rejected':problems,'warnings':warnings[:100],
        'blocked':bool(blocked),'blockReasons':blocked,
        'publication':'blocked' if blocked else 'approved'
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
   extra=[]
   for candidate in audit['unrecognized']:
    offer=parse_unlinked(candidate,until)
    if offer:extra.append(offer)
   for p in items+extra:offers[p['id']]=p
   audit['unlinkedRecognizedCount']=len(extra)
   audit['unlinkedStillUnrecognizedCount']=audit['unlinkedCount']-len(extra)
   accepted={o['id'].removeprefix('dirk-group:') for o in extra}
   audit['unrecognized']=[x for x in audit['unrecognized'] if x['image'].split('?')[0] not in accepted]
   audit['recognizedCount']+=len(extra)
   audit['unrecognizedCount']-=len(extra)
   for offer in extra:
    cat=audit['byCategory'].get(offer['cat'])
    if cat:
     cat['recognized']+=1
     cat['unrecognized']-=1
   periods[url]=until
   status[url]=f'{len(items)} productaanbiedingen + {len(extra)} aanbiedingen zonder productlink; einddatum {until or "onbekend"}'
  except requests.RequestException as e:status[url]='Ophalen mislukt: '+type(e).__name__
 data={'updatedAt':now.isoformat(),'offers':list(offers.values()),'sources':{'Dirk':PAGES[0]},'audit':audit,'status':{'Dirk':status.get(PAGES[0],'Niet gecontroleerd'),'details':status},'note':'Aanbiedingen zonder oude prijs hebben old=null. Geldigheid alleen indien herkenbaar op bronpagina; controleer prijzen bij Dirk.'}
 # Keep the last good offers.json if validation detects a broken scrape.
 try:
  previous=json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
 except (OSError,ValueError):previous={}
 accepted,report=quality_check(data['offers'],audit,previous,now,PAGES[0] in status and not status[PAGES[0]].startswith('Ophalen mislukt'))
 REPORT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 if report['blocked']:
  print('PUBLICATIE GEBLOKKEERD:', '; '.join(report['blockReasons']))
 else:
  data['offers']=accepted
  data['quality']={'acceptedCount':report['acceptedCount'],'rejectedCount':report['rejectedCount']}
  OUT.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 print(data['status']['Dirk'])
 if audit:print('INVENTARISATIE:',audit['candidateCount'],'kandidaten,',audit['unrecognizedCount'],'nog niet herkend,',audit['unlinkedCount'],'zonder productlink')
if __name__=='__main__':main()
