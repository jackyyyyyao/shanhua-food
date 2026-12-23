"""用 Overture Maps 與 OpenStreetMap 補招牌店名，和登記資料依門牌合併，並切成搜尋分區。

需先跑 discover.py。用法：python scripts/supplement.py
輸出（不進版控）：data/candidates/places.json、data/candidates/input/area-XX.json
下載失敗的來源會跳過並印出訊息。
"""
import json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from collections import defaultdict
from discover import CFG, ROOT, TMP, norm, parse, infer

CAND = ROOT / 'data' / 'candidates'
BBOX = '120.278,23.122,120.310,23.140'
ROADS = {'Zhongshan': '中山路', 'Zhongzheng': '中正路', 'Guangfu': '光復路', 'Minquan': '民權路', 'Dacheng': '大成路',
         'Minsheng': '民生路', 'Wenchang': '文昌路', 'Datong': '大同路', 'Zhongxing': '中興路', 'Jianguo': '建國路',
         'Jinxue': '進學路', 'Sanmin': '三民路', "Ren'ai": '仁愛路', 'Zhonghua': '中華路', 'Zhongxiao': '忠孝路',
         'Daxin': '大信路', 'Xingnong': '興農路', 'Xinyi': '信義路', 'Xinghua': '興華路', 'Shuren': '樹人路',
         'Guangming': '光明路', 'Qingnian': '青年路', 'Yongfu': '永福路', 'Minzu': '民族路', 'Chenggong': '成功路',
         "Yong'an": '永安路', 'Zili': '自立路', 'Ziqiang': '自強路', 'Heping': '和平路', 'Jianye': '建業路'}
STREETS = {'Zhonghe': '中和街', 'Wenxian': '文賢街'}


def zh_address(a):
    if not a:
        return ''
    m = re.search(r"([A-Z][A-Za-z']+) (Rd|St)\b", a)
    if not m:
        return re.sub(r'^\d+(?=台)', '', a)
    road = ROADS.get(m.group(1)) if m.group(2) == 'Rd' else STREETS.get(m.group(1))
    if re.search(r'Guangfu 1st St', a):
        road = '光復一街'
    n = re.search(r'(\d+)(?:(?:之|-)(\d+))?', a.replace(m.group(0), ''))
    lane = re.search(r'Lane (\d+)', a)
    if not road or not n or lane:
        return a
    return f"{road}{n.group(1)}{'之' + n.group(2) if n.group(2) else ''}號"


def overture():
    f = TMP / 'overture.geojson'
    if not f.exists() or time.time() - f.stat().st_mtime > 30 * 86400:
        env = dict(os.environ, PYTHONPATH=str(TMP / 'py'))
        subprocess.run([sys.executable, '-m', 'overturemaps.cli', 'download', f'--bbox={BBOX}', '-f', 'geojson',
                        '--type=place', '-o', str(f)], check=True, env=env, timeout=300)
    for x in json.loads(f.read_text('utf-8'))['features']:
        p = x['properties']
        tax = p.get('taxonomy') or {}
        if (tax.get('hierarchy') or [''])[0] != 'food_and_drink':
            continue
        yield dict(source='overture', name=p['names']['primary'], category=tax.get('primary'),
                   address=zh_address((p.get('addresses') or [{}])[0].get('freeform')),
                   phone=(p.get('phones') or [None])[0], links=(p.get('socials') or []) + (p.get('websites') or []),
                   confidence=round(p['confidence'], 2), lonlat=x['geometry']['coordinates'])


def osm():
    f = TMP / 'osm.json'
    if not f.exists() or time.time() - f.stat().st_mtime > 30 * 86400:
        w, s, e, n = BBOX.split(',')
        box = f'({s},{w},{n},{e})'
        q = ('[out:json][timeout:60];(nwr["amenity"~"restaurant|fast_food|cafe|ice_cream|bar|pub|food_court"]' + box +
             ';nwr["shop"~"bakery|pastry|confectionery|deli|coffee|tea"]' + box + ';);out center tags;')
        req = urllib.request.Request('https://overpass-api.de/api/interpreter', data=urllib.parse.urlencode({'data': q}).encode(),
                                     headers={'User-Agent': 'osm-place-query/1.0', 'Accept': 'application/json'})
        f.write_bytes(urllib.request.urlopen(req, timeout=120).read())
    for x in json.loads(f.read_text('utf-8'))['elements']:
        t = x.get('tags') or {}
        if not t.get('name'):
            continue
        c = x.get('center') or x
        street = t.get('addr:street')
        yield dict(source='osm', name=t['name'], category=t.get('cuisine') or t.get('amenity') or t.get('shop'),
                   address=f"{street}{t['addr:housenumber']}號" if street and t.get('addr:housenumber') else '',
                   phone=t.get('phone'), links=[t['website']] if t.get('website') else [], confidence=None,
                   lonlat=[c['lon'], c['lat']], openingHours=t.get('opening_hours'))


FOOD_WORD = re.compile(r'早|餐|食|麵|飯|粥|湯|鍋|滷|魯|燒|烤|炸|雞|鴨|牛|羊|豬|魚|蝦|冰|豆|餅|糕|粿|粽|包|餃|咖|茶|甜|小吃|便當|壽司|吃|味|圓|粉|排骨')


def main():
    ref = json.loads((CAND / 'village-ref.json').read_text('utf-8'))
    area = set(CFG['villages'])
    spots = defaultdict(lambda: dict(registry=[], maps=[]))
    for m in json.loads((CAND / 'registry.json').read_text('utf-8'))['places']:
        if m['skip'] or m['village'] not in area or not (m['core'] or (m['codes'] and FOOD_WORD.search(m['regName']))):
            continue
        s = spots[m['key'] or norm(m['address'])]
        s.update(village=m['village'], road=m['road'], num=m['num'])
        s['registry'].append(dict(name=m['regName'], address=m['address'], type=[c[1] for c in m['codes'][:2]], sources=m['sources']))
    loose = []
    for get in (overture, osm):
        try:
            items = list(get())
        except Exception as e:
            print(f'{get.__name__} 跳過：{e}')
            continue
        for p in items:
            a = parse(p['address'])
            v = a['village'] if a['village'] in area else infer(a, ref)
            if a['key'] and v:
                if v in area:
                    spots[a['key']].update(village=v, road=a['road'], num=a['num'])
                    spots[a['key']]['maps'].append(p)
            else:
                loose.append(p)
    out = [dict(key=k, **s) for k, s in spots.items()]
    zones = CFG['areas']
    groups = defaultdict(list)
    for s in out:
        for z in zones:
            if any(s['road'] == r['road'] and r.get('from', 0) <= (s['num'] or 0) <= r.get('to', 9999) for r in z['roads']):
                groups[z['id']].append(s)
                s['area'] = z['id']
                break
        else:
            groups[zones[-1]['id']].append(s)
            s['area'] = zones[-1]['id']
    (CAND / 'input').mkdir(exist_ok=True)
    (CAND / 'places.json').write_text(json.dumps(dict(spots=out, loose=loose), ensure_ascii=False, indent=1), 'utf-8')
    for z in zones:
        g = sorted(groups[z['id']], key=lambda s: (s['road'] or '', s['num'] or 0))
        (CAND / 'input' / f"area-{z['id']}.json").write_text(json.dumps(dict(
            area=z['id'], name=z['name'], spots=[{k: s[k] for k in ('key', 'village', 'registry', 'maps')} for s in g]),
            ensure_ascii=False, indent=1), 'utf-8')
        print(z['id'], z['name'], len(g), '其中地圖有招牌名', sum(bool(s['maps']) for s in g))
    (CAND / 'input' / 'area-12.json').write_text(json.dumps(dict(area='12', name='地圖有店名但沒有完整地址', spots=[
        dict(key=None, village=None, registry=[], maps=[p]) for p in loose]), ensure_ascii=False, indent=1), 'utf-8')
    print('門牌', len(out), '；無法定位門牌的地圖資料', len(loose))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
