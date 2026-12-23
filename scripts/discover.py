"""從政府開放資料找出善化區的餐飲候選店家（免費、不需金鑰）。

用法：python scripts/discover.py            使用暫存檔（超過 1 天才重新下載）
      python scripts/discover.py --refresh  強制重新下載，並和上次結果比較，列出新登記與消失的店

輸出（都不進版控）：
  data/candidates/registry.json   候選資料（含統一編號與登記名稱，不可公開）
  reports/density.md              各里、各路段家數
  reports/registry-diff.md        和上次相比的新增／消失（市區）
大型原始檔只放在系統暫存資料夾。
"""
import collections, concurrent.futures, csv, datetime, io, json, pathlib, re, sys, tempfile, time, unicodedata, urllib.request, zipfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
TMP = pathlib.Path(tempfile.gettempdir()) / 'shanhua-food'
OUT = ROOT / 'data' / 'candidates' / 'registry.json'
CFG = json.loads((ROOT / 'scripts' / 'config.json').read_text('utf-8'))
TAX_URL = 'https://eip.fia.gov.tw/data/BGMOPEN1.zip'
FOOD_URL = 'https://data.fda.gov.tw/data/opendata/export/97/csv'

# 56 開頭之外，也可能是早餐店、點心攤的零售／製造登記
RELATED = {'472911', '472914', '472918', '472921', '472922', '472926', '472927', '472928', '472999',
           '083016', '089111', '089199', '089212', '089799', '089912', '089999'}
STORE_CHAINS = re.compile(r'統一超商|全家便利|萊爾富|來來超商|全聯|家福|美廉社|三商家購|富達零售|統一速邁|加水站')
NIGHT_MARKET = re.compile(r'夜市|牛墟|牛[虚虛]|善化生墟|興華路.*建國路|建國路.*(?:興華路|自立路)')
PARK = re.compile(r'南科.{1,2}路|環[東西]路|三抱竹路|安順一路|北園[一二三]路|西善一路|科學園區|台積電|豐華168')


def norm(s):
    s = unicodedata.normalize('NFKC', s or '').replace('臺', '台')
    s = re.sub(r'[\s　]', '', s)
    return re.sub(r'[―‐-―−－]', '-', s)


CN = '零一二三四五六七八九'


def cn_number(s):
    """「一段」以外的中文門牌不多見，只處理號、巷、弄前的一到九十九。"""
    def f(m):
        t = m.group(1)
        if '十' in t:
            a, b = t.split('十', 1)
            n = (CN.index(a) if a else 1) * 10 + (CN.index(b) if b else 0)
        else:
            n = int(''.join(str(CN.index(c)) for c in t))
        return f'{n}{m.group(2)}'
    return re.sub(r'([一二三四五六七八九十]{1,3})(號|巷|弄)', f, s)


def parse(addr):
    a = cn_number(norm(addr))
    a = re.sub(r'^(?:台灣)?(?:\d{1,6})?(?:(?:台灣)?(?:台南[市縣])?善化[區鎮])+區?(?:\d{3}(?=\D))?', '', a)
    m = re.match(r'(?:([^\d路]{1,2}里))?(?:\d+鄰)?(.*)', a)
    village, rest = m.group(1), m.group(2)
    rest = re.sub(r'^\d+鄰', '', rest)
    if re.search(r'善化(?:第一)?公有(?:零售)?市場|^善化市場', rest) and '中山路' not in rest:
        rest, village = '中山路377號' + rest, village or '東關里'   # 善化第一公有零售市場
    r = re.match(r'(.+?(?:路|街|大道)(?:[一二三四五六七八九]段)?)(.*)', rest)
    road, tail = (r.group(1), r.group(2)) if r else (None, rest)
    n = re.search(r'(?:(\d+)巷)?(?:(\d+)弄)?(\d+)(?:-(\d+))?(?:號(?:之(\d+))?|之(\d+)號)', tail)
    lane = num = sub = None
    if n:
        lane, num = n.group(1), int(n.group(3))
        sub = n.group(4) or n.group(5) or n.group(6)
    key = None
    if road and num is not None:
        key = f'{road}{lane + "巷" if lane else ""}{num}{"之" + sub if sub else ""}號'
    return dict(norm=a, village=village, road=road, lane=lane, num=num, key=key)


def download(url, path, refresh):
    if path.exists() and not refresh and time.time() - path.stat().st_mtime < 86400:
        return
    TMP.mkdir(parents=True, exist_ok=True)
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    part = path.with_suffix('.part')
    with urllib.request.urlopen(req, timeout=300) as r, open(part, 'wb') as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    zipfile.ZipFile(part).close()   # 不是 zip 就在這裡失敗，不覆蓋舊檔
    part.replace(path)


def rows(path):
    with zipfile.ZipFile(path) as z:
        with z.open(z.namelist()[0]) as f:
            yield from csv.reader(io.TextIOWrapper(f, encoding='utf-8-sig', errors='replace'))


def infer(p, ref):
    """用同路段最接近的門牌（同側優先）推定里。ref：路名 -> [(門牌, 里)]"""
    lane = f"{p['road']}|{p['lane'] or ''}"
    near = ref.get(lane) or ref.get(f"{p['road']}|")
    if not near or p['num'] is None:
        return None
    base = p['num'] if lane in ref else int(p['lane'] or p['num'])
    best = sorted(near, key=lambda x: (abs(x[0] - base) + (x[0] % 2 != base % 2) * 4))[:3]
    return collections.Counter(v for _, v in best).most_common(1)[0][0]


def main():
    refresh = '--refresh' in sys.argv
    tax_zip, food_zip = TMP / 'BGMOPEN1.zip', TMP / 'fda97.zip'
    with concurrent.futures.ThreadPoolExecutor() as ex:
        list(ex.map(lambda a: download(*a, refresh), [(TAX_URL, tax_zip), (FOOD_URL, food_zip)]))

    ref = collections.defaultdict(list)   # 路名 -> [(門牌, 里)]，所有行業都拿來推定里
    tax, total = [], 0
    seen = collections.Counter()   # 稅籍資料中各里出現次數（含沒有路名的鄉間地址）
    for r in rows(tax_zip):
        if len(r) < 16 or '善化區' not in r[0]:
            continue
        p = parse(r[0])
        total += 1
        seen[p['village']] += 1
        if p['road'] and p['village'] and p['num'] is not None:
            ref[f"{p['road']}|{p['lane'] or ''}"].append((p['num'], p['village']))
        codes = [(r[i], r[i + 1]) for i in range(8, 16, 2) if r[i]]
        food = [c for c in codes if c[0].startswith('56')]
        related = [c for c in codes if c[0] in RELATED]
        if food or related:
            tax.append(dict(p, source='tax', taxId=r[1], regName=r[3], address=r[0], since=r[5],
                            codes=codes, core=bool(food)))

    fda = []
    for r in rows(food_zip):
        if len(r) >= 5 and '善化區' in r[2] and r[4] in ('餐飲場所', '販售場所'):
            fda.append(dict(parse(r[2]), source='fda', taxId=r[1], regName=r[0], address=r[2],
                            fdaType=r[4], core=r[4] == '餐飲場所'))

    # 食品登錄是業者自填，會有舊里名或錯字；只承認稅籍資料中常見的里
    for p in tax + fda:
        p['villageInferred'] = False
        if p['source'] == 'fda' and seen[p['village']] < 5:
            p['village'] = None
        if not p['village']:
            p['village'] = infer(p, ref)
            p['villageInferred'] = p['village'] is not None

    # 合併：同一地址同一統編（或同名）視為同一筆；同統編不同地址則都保留並互相標記
    merged = {}
    for p in tax + fda:
        k = (p['key'] or p['norm'], p['taxId'] or p['regName'])
        m = merged.setdefault(k, dict(
            regName=p['regName'], taxId=p['taxId'], address=p['address'], key=p['key'], road=p['road'], num=p['num'],
            village=p['village'], villageInferred=p['villageInferred'], sources=[], codes=[], fdaTypes=[], core=False))
        if p['source'] not in m['sources']:
            m['sources'].append(p['source'])
        m['core'] = m['core'] or p['core']
        if p['source'] == 'tax':
            m['codes'], m['since'] = p['codes'], p['since']
        elif p['fdaType'] not in m['fdaTypes']:
            m['fdaTypes'].append(p['fdaType'])
    out = list(merged.values())
    by_id = collections.defaultdict(list)
    for m in out:
        if m['taxId']:
            by_id[m['taxId']].append(m)
    for m in out:
        codes = {c[0] for c in m['codes']}
        m['otherPlaces'] = [x['address'] for x in by_id.get(m['taxId'], []) if x is not m][:5]
        if NIGHT_MARKET.search(m['address']):
            m['skip'] = '夜市'
        elif PARK.search(norm(m['address'])):
            m['skip'] = '南科園區'
        elif STORE_CHAINS.search(m['regName']) or any(c.startswith('4711') for c in codes):
            m['skip'] = '超商超市'
        elif codes and 'fda' not in m['sources'] and codes & {'563115'} and not any(c.startswith('56') and c != '563115' for c in codes):
            m['skip'] = '純手搖飲'
        elif codes and all(c in ('562011', '562012', '562099') for c in codes if c.startswith('56')) and m['core'] and codes and any(c.startswith('56') for c in codes):
            m['skip'] = '純外燴'
        else:
            m['skip'] = None
    out.sort(key=lambda m: (m['village'] or '～', m['road'] or '～', m['num'] or 0))

    area = set(CFG['villages'])
    old = json.loads(OUT.read_text('utf-8'))['places'] if OUT.exists() else None
    if refresh and old is not None:
        diff(old, out, area)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps({'date': datetime.date.today().isoformat(), 'places': out}, ensure_ascii=False, indent=1), 'utf-8')
    (OUT.parent / 'village-ref.json').write_text(json.dumps(ref, ensure_ascii=False), 'utf-8')
    density(out, area, total)


def diff(old, new, area):
    ident = lambda m: (m['key'] or m['address'], m['taxId'] or m['regName'])
    a = {ident(m): m for m in old if m['village'] in area and m['core'] and not m['skip']}
    b = {ident(m): m for m in new if m['village'] in area and m['core'] and not m['skip']}
    lines = [f'# 市區餐飲登記變動（{datetime.date.today()}）', '']
    for title, xs in (('新登記，該去查證', [b[k] for k in b.keys() - a.keys()]),
                      ('已消失，可能歇業或搬家', [a[k] for k in a.keys() - b.keys()])):
        lines += [f'## {title}（{len(xs)}）', ''] + [f"- {m['regName']}｜{m['address']}" for m in xs] + ['']
    (ROOT / 'reports' / 'registry-diff.md').write_text('\n'.join(lines), 'utf-8')
    print('已輸出 reports/registry-diff.md')


def density(out, area, total):
    live = [m for m in out if not m['skip']]
    core = [m for m in live if m['core']]
    # 家數用不重複門牌算，避免同一家的兩份登記重複計
    def places(ms):
        return len({m['key'] or m['address'] for m in ms})
    L = ['# 善化區餐飲登記密度', '', f'產生日期：{datetime.date.today()}；稅籍登記善化區共 {total} 筆（所有行業）。',
         '家數以不重複門牌計算，已扣掉超商超市、純手搖飲、純外燴、夜市與南科園區廠區商場。登記數不等於實際營業店數。', '',
         '## 各里', '', '| 里 | 餐飲門牌 | 其中只有稅籍 | 只有食品登錄 | 相關零售（非餐飲） | 範圍 |', '|---|--:|--:|--:|--:|---|']
    vs = collections.Counter(m['village'] for m in live)
    for v, _ in sorted(vs.items(), key=lambda x: -places([m for m in core if m['village'] == x[0]])):
        c = [m for m in core if m['village'] == v]
        L.append(f"| {v or '無法判定'} | {places(c)} | {places([m for m in c if m['sources'] == ['tax']])} | "
                 f"{places([m for m in c if m['sources'] == ['fda']])} | {places([m for m in live if m['village'] == v and not m['core']])} | "
                 f"{'第一期' if v in area else '第二期' if v in CFG['phase2Villages'] else '待決定'} |")
    L += ['', '## 市區各路段', '', '| 路段 | 餐飲門牌 | 門牌範圍 |', '|---|--:|---|']
    roads = collections.defaultdict(list)
    for m in core:
        if m['village'] in area:
            roads[m['road'] or '無路名'].append(m)
    for r, ms in sorted(roads.items(), key=lambda x: -places(x[1])):
        ns = [m['num'] for m in ms if m['num'] is not None]
        L.append(f"| {r} | {places(ms)} | {f'{min(ns)}–{max(ns)}' if ns else ''} |")
    (ROOT / 'reports').mkdir(exist_ok=True)
    (ROOT / 'reports' / 'density.md').write_text('\n'.join(L) + '\n', 'utf-8')
    print(f'候選 {len(live)} 筆，市區餐飲門牌 {places([m for m in core if m["village"] in area])}')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
