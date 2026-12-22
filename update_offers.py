"""Dirk aanbiedingen naar offers.json. Geen korting zonder aantoonbare oude prijs."""
import datetime as dt
import json
import re
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

DIRK = 'https://www.dirk.nl/aanbiedingen'
OUTPUT = Path(__file__).with_name('offers.json')


def euro(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        value = str(value).replace('€', '').strip().replace(',', '.')
        result = float(value)
        return round(result, 2) if 0 < result < 10000 else None
    except (ValueError, TypeError):
        return None


def graph_nodes(value):
    if isinstance(value, list):
        for item in value:
            yield from graph_nodes(item)
    elif isinstance(value, dict):
        yield value
        for field in ('@graph', 'itemListElement', 'item', 'mainEntity'):
            if field in value:
                yield from graph_nodes(value[field])


def clean_name(value):
    name = re.sub(r'\s+', ' ', str(value or '')).strip()
    name = re.sub(r'^(?:foto\s+van\s+)+', '', name, flags=re.I)
    name = re.split(r'\bvan\s+\d{1,3}[.,]\d{2}\b', name, maxsplit=1, flags=re.I)[0].strip()
    return name


def image_url(value):
    if isinstance(value, list):
        value = next((v for v in value if isinstance(v, str)), '')
    if isinstance(value, dict):
        value = value.get('url') or value.get('contentUrl')
    if not isinstance(value, str) or not value.strip():
        return None
    url = urljoin(DIRK, value.strip())
    return url if url.startswith('https://') else None


def add_unique(result, offer):
    # Product page URL is more reliable than text when deduplicating.
    url = offer['url'].split('?', 1)[0].rstrip('/')
    key = url if '/boodschappen/' in url else clean_name(offer['name']).casefold()
    old = result.get(key)
    if not old or (offer.get('image') and not old.get('image')):
        result[key] = offer


def parse_dirk(html):
    soup = BeautifulSoup(html, 'html.parser')
    offers = {}
    product_prices = 0

    # JSON-LD: alleen een echte aanbieding als expliciet een referentieprijs bestaat.
    for script in soup.select('script[type="application/ld+json"]'):
        try:
            document = json.loads(script.string or script.get_text())
        except (ValueError, TypeError):
            continue
        for product in graph_nodes(document):
            types = product.get('@type', [])
            if isinstance(types, str):
                types = [types]
            if 'Product' not in types:
                continue
            name = clean_name(product.get('name', ''))
            if not name:
                continue
            entries = product.get('offers') or []
            if isinstance(entries, dict):
                entries = [entries]
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                price = euro(entry.get('price'))
                if price is None:
                    continue
                product_prices += 1
                old = None
                for field in ('highPrice', 'listPrice', 'originalPrice', 'regularPrice', 'wasPrice'):
                    old = euro(entry.get(field))
                    if old and old > price:
                        break
                    old = None
                for spec in entry.get('priceSpecification', []) if isinstance(entry.get('priceSpecification'), list) else [entry.get('priceSpecification')]:
                    if isinstance(spec, dict):
                        candidate = euro(spec.get('price'))
                        if candidate and candidate > price:
                            old = candidate
                if not old:
                    continue
                until = entry.get('priceValidUntil')
                if until:
                    try:
                        if dt.date.fromisoformat(str(until)[:10]) < dt.date.today():
                            continue
                    except ValueError:
                        continue
                url = urljoin(DIRK, str(product.get('url') or entry.get('url') or DIRK))
                add_unique(offers, make_offer(name, price, old, url, until, image_url(product.get('image'))))

    # Alternatief: herken oude/nieuwe prijs binnen dezelfde Dirk-productkaart.
    for anchor in soup.select('a[href*="/boodschappen/"]'):
        url = urljoin(DIRK, anchor.get('href', ''))
        card = anchor
        for _ in range(4):
            parent = card.parent
            if parent is None or len(parent.get_text(' ', strip=True)) > 450:
                break
            card = parent
        text = ' '.join(card.stripped_strings)
        match = re.search(r'\bvan\s+(\d{1,3}[.,]\d{2})\s+(\d{1,3})\s+(\d{2})\b', text, re.I)
        if not match:
            continue
        old = euro(match.group(1))
        price = euro(match.group(2) + '.' + match.group(3))
        name = ' '.join(anchor.stripped_strings).strip()
        if not name:
            image = anchor.find('img')
            name = image.get('alt', '').strip() if image else ''
        name = clean_name(name)
        if not (3 <= len(name) <= 140 and price and old and old > price):
            continue
        img = anchor.find('img') or card.find('img')
        src = None
        if img:
            src = img.get('data-src') or img.get('src') or img.get('data-original')
            if not src and img.get('srcset'):
                src = img['srcset'].split(',')[0].strip().split(' ')[0]
        add_unique(offers, make_offer(name, price, old, url, image=image_url(src)))

    return list(offers.values()), product_prices


def make_offer(name, price, old, url, until=None, image=None):
    return {
        'id': url + '|' + name, 'name': name, 'brand': '', 'size': '',
        'store': 'Dirk', 'cat': 'Overig', 'category': 'Overig',
        'price': price, 'old': old, 'icon': '🛒', 'url': url,
        'image': image, 'validUntil': until, 'deal': 'Controleer actievoorwaarden bij Dirk'
    }


def main():
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    data = {'updatedAt': now, 'offers': [], 'sources': {'Dirk': DIRK}, 'status': {}, 'note': 'Alleen aanbiedingen met herkenbare oude en nieuwe prijs. Controleer geldigheid bij Dirk.'}
    try:
        response = requests.get(DIRK, timeout=30, headers={'User-Agent': 'Mozilla/5.0 (compatible; boodschappen-dashboard/1.0)'})
        response.raise_for_status()
        offers, prices = parse_dirk(response.text)
        data['offers'] = offers
        data['status']['Dirk'] = f'{len(offers)} aanbiedingen herkend; {prices} JSON-LD productprijzen bekeken'
    except requests.RequestException as error:
        data['status']['Dirk'] = f'Ophalen mislukt: {type(error).__name__}: {error}'
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(data['status']['Dirk'])


if __name__ == '__main__':
    main()
