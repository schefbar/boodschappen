"""Experimentele Hoogvliet-koppeling. Publiceert alleen controleerbare aanbiedingen.
Voert een audit uit als de HTML niet betrouwbaar te interpreteren is.
"""
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlparse
import requests
from bs4 import BeautifulSoup

BASE='https://hoogvliet.nl'
URL=BASE+'/aanbiedingen'
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'hoogvliet_offers.json'
AUDIT=ROOT/'hoogvliet_audit.json'
MONTHS={'januari':1,'februari':2,'maart':3,'april':4,'mei':5,'juni':6,'juli':7,'augustus':8,'september':9,'oktober':10,'november':11,'december':12}

def amount(value):
    if value is None:return None
    s=str(value).replace('€','').replace(',','.').strip()
    try:
        n=float(s)
        return round(n,2) if 0.05<=n<=250 else None
    except ValueError:return None

def clean(value):
    return re.sub(r'\s+',' ',str(value or '')).strip()

def image_url(value):
    if isinstance(value,dict):value=value.get('url') or value.get('contentUrl')
    if isinstance(value,list):value=next((x for x in value if isinstance(x,str)),None)
    if not isinstance(value,str) or not value.strip() or value.startswith('data:'):return None
    result=urljoin(BASE,value)
    return result if urlparse(result).scheme=='https' else None

def end_date(s,today):
    m=re.search(r'(?:t/m|tot en met)\s+(?:[a-z]{2,10}\s+)?(\d{1,2})\s+('+'|'.join(MONTHS)+r')(?:\s+(20\d{2}))?',s,re.I)
    if not m:return None
    year=int(m[3]) if m[3] else today.year
    try:d=dt.date(year,MONTHS[m[2].lower()],int(m[1]))
    except ValueError:return None
    if not m[3] and d<today-dt.timedelta(days=60):d=d.replace(year=d.year+1)
    return d.isoformat()

def nodes(obj):
    if isinstance(obj,list):
        for x in obj:yield from nodes(x)
    elif isinstance(obj,dict):
        yield obj
        for key in ('@graph','itemListElement','item','mainEntity'):
            if key in obj:yield from nodes(obj[key])

def structured_offers(soup,until):
    offers=[]
    for script in soup.select('script[type="application/ld+json"]'):
        try:doc=json.loads(script.string or script.get_text())
        except (ValueError,TypeError):continue
        for p in nodes(doc):
            typ=p.get('@type',[])
            if isinstance(typ,str):typ=[typ]
            if 'Product' not in typ:continue
            name=clean(p.get('name'))
            if not name:continue
            entries=p.get('offers') or []
            if isinstance(entries,dict):entries=[entries]
            for entry in entries:
                if not isinstance(entry,dict):continue
                price=amount(entry.get('price'))
                old=next((v for k in ('highPrice','regularPrice','originalPrice','listPrice') if (v:=amount(entry.get(k))) and price and v>price),None)
                if not price or not old:continue # a plain product price is not an offer
                link=urljoin(BASE,str(p.get('url') or entry.get('url') or URL))
                offers.append(make_offer(name,price,old,link,image_url(p.get('image')),until))
    return offers

def make_offer(name,price,old,url,img,until,deal='Actieprijs',category='Overig'):
    return {'id':'hoogvliet:'+url+'|'+name,'name':name,'brand':'','size':'','store':'Hoogvliet','cat':category,
            'price':price,'old':old,'image':img,'url':url,'deal':deal,'validFrom':None,'validUntil':until}

def card_candidates(soup,until):
    """Conservative DOM extraction: product links + bounded tile with clear price pair."""
    offers=[];audit=[]
    for a in soup.select('a[href*="/product/"]'):
        link=urljoin(BASE,a.get('href',''))
        name=clean(a.get('title') or a.get_text(' ',strip=True))
        img=a.find('img')
        if not name and img:name=clean(img.get('alt'))
        if not name or len(name)>150:continue
        card=a
        for _ in range(6):
            parent=card.parent
            if parent is None or len(parent.get_text(' ',strip=True))>420 or len(parent.select('a[href*="/product/"]'))>1:break
            card=parent
        text=card.get_text(' ',strip=True)
        pic=img or card.find('img')
        src=image_url(pic.get('data-src') or pic.get('src')) if pic else None
        # Require explicitly marked old and new price, not two arbitrary numbers.
        match=re.search(r'\bvan\s+(\d{1,3}[.,]\d{2})\s+(?:voor\s+)?(\d{1,3}[.,]\d{2})\b',text,re.I)
        old=amount(match[1]) if match else None
        price=amount(match[2]) if match else None
        if price and old and price<old:
            offers.append(make_offer(name,price,old,link,src,until))
        else:
            audit.append({'name':name,'url':link,'image':src,'sample':text[:220],'reason':'Geen ondubbelzinnige oude en actieprijs in dezelfde kaart'})
    return offers,audit

def html_diagnostics(response, soup):
    """Metadata only: no cookies, headers, raw HTML, or embedded scripts."""
    from collections import Counter
    links=[a.get('href','') for a in soup.select('a[href]')]
    scripts=soup.select('script')
    text=clean(soup.get_text(' ',strip=True))
    return {
        'httpStatus':response.status_code,
        'finalUrl':response.url,
        'htmlBytes':len(response.content),
        'pageTitle':clean(soup.title.get_text(' ',strip=True))[:120] if soup.title else None,
        'textLength':len(text),
        'textPreview':text[:350],
        'tagCounts':dict(Counter(tag.name for tag in soup.find_all(True)).most_common(12)),
        'linksTotal':len(links),
        'productLinks':sum('/product/' in x for x in links),
        'images':len(soup.select('img')),
        'scripts':len(scripts),
        'jsonLdScripts':len(soup.select('script[type="application/ld+json"]')),
        'nextDataScripts':len(soup.select('script#__NEXT_DATA__')),
        'priceWordOccurrences':len(__import__('re').findall(r'\b(?:prijs|gratis|voor)\b',text,__import__('re').I)),
        'possibleDynamicPage':len(text)<400 and len(scripts)>5,
    }

def run():
    now=dt.datetime.now(dt.timezone.utc)
    report={'checkedAt':now.isoformat(),'source':URL,'status':'','candidates':0,'recognized':0,'unrecognized':[]}
    try:
        r=requests.get(URL,timeout=30,headers={'User-Agent':'Mozilla/5.0'})
        soup=BeautifulSoup(r.text,'html.parser')
        report['htmlDiagnostics']=html_diagnostics(r,soup)
        r.raise_for_status()
        heading=clean(soup.get_text(' ',strip=True)[:600])
        until=end_date(heading,now.date())
        offers=structured_offers(soup,until)
        dom,missing=card_candidates(soup,until)
        offers+=dom
        unique={}
        for p in offers:
            key=p['url']+'|'+p['name'].lower()
            if key not in unique:unique[key]=p
        offers=list(unique.values())
        report.update({'status':'parsed','candidates':len(offers)+len(missing),'recognized':len(offers),'unrecognized':missing[:200],'validUntil':until})
        # Do not overwrite a good snapshot with zero or very low results.
        previous=json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
        previous_count=len(previous.get('offers',[]))
        if not offers or (previous_count>=20 and len(offers)<previous_count*0.6):
            report['status']='blocked: insufficient validated offers'
        else:
            OUT.write_text(json.dumps({'updatedAt':now.isoformat(),'offers':offers,'status':{'Hoogvliet':f'{len(offers)} aanbiedingen gecontroleerd'},'sources':{'Hoogvliet':URL}},ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    except (requests.RequestException,ValueError) as e:
        report['status']='fetch failed: '+type(e).__name__
    AUDIT.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Hoogvliet:',report['status'],'recognized:',report['recognized'],'candidates:',report['candidates'])
    print('HTML diagnostics:',json.dumps(report.get('htmlDiagnostics',{}),ensure_ascii=False))
if __name__=='__main__':run()
