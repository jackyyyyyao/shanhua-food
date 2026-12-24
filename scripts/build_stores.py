"""把確認營業且有營業時間的新店寫進 index.html 的 STORES。用法：python scripts/build_stores.py

優先順序：data/manual.json → 熟店名單（data/known-stores.json）→ 查證結果（data/verified/*.json）。
只重寫兩個 BUILD 標記之間的內容；原有店家不會動到，要改請直接編輯 index.html。
"""
import json, re, sys
from discover import CFG, ROOT, norm
from merge import simple
from needs_check import load

HTML = ROOT / 'index.html'
START = '  /* ==== BUILD:START 新增店家（由 scripts/build_stores.py 產生，請勿手改） ==== */'
END = '  /* ==== BUILD:END ==== */'
DAYS = '一二三四五六日'


def read_json(p, default):
    return json.loads(p.read_text('utf-8')) if p.exists() else default


def read_html():
    with open(HTML, encoding='utf-8', newline='') as f:
        return f.read()


def label(days):
    """'一二三五' -> '一至三、五'"""
    idx, out = [DAYS.index(d) for d in days], []
    while idx:
        n = 1
        while n < len(idx) and idx[n] == idx[0] + n:
            n += 1
        out.append(DAYS[idx[0]] + ('至' + DAYS[idx[n - 1]] if n > 2 else ''.join('、' + DAYS[i] for i in idx[1:n])))
        idx = idx[n:]
    return '、'.join(out)


def clock(t):
    h, m = t.split(':')
    return t if int(h) < 24 or t == '24:00' else f'隔天 {int(h) - 24:02d}:{m}'


def hours_text(hours):
    """由 hours 產生顯示文字，確保兩者永遠一致。"""
    by = {}
    for days, ranges in hours:
        for d in days:
            by[d] = ','.join(sorted(filter(None, [by.get(d), ranges])))
    groups = {}
    for d in DAYS:
        if d in by:
            groups.setdefault(by[d], []).append(d)
    fmt = lambda rs: '、'.join('–'.join(clock(t) for t in r.split('-')) for r in rs.split(','))
    off = [d for d in DAYS if d not in by]
    parts = [('每天' if len(ds) == 7 else '週' + label(ds)) + ' ' + fmt(r) for r, ds in groups.items()]
    return '；'.join(parts) + (f'，週{label(off)}休' if off else '')


def price_text(s):
    a, b = s.get('priceMin'), s.get('priceMax')
    if a is None or b is None:
        return None
    m = re.match(r'\$\d+–\d+', s.get('price') or '')
    return m.group(0) if m else f'${a}–{b}' if a != b else f'約 ${a}'


def existing_keys():
    """原有店家的（門牌, 店名）與店名，避免重複收錄。"""
    e = read_json(ROOT / 'scripts' / 'existing-stores.json', {})
    html = read_html()
    head = html[:html.index(START)] if START in html else html[:html.index('</script>')]
    names = {simple(a or b) for a, b in re.findall(r"""name: (?:'([^']+)'|"([^"]+)")""", head)}
    return names, {k for k in e.values() if k}


def collect():
    stores = {}
    key = lambda s: (simple(s['name']), norm(s['address']))
    for s in load():
        # hoursLabel：採用舊時間或未確認營業的店，網頁會顯示這段提醒
        if s['status'] == 'A' or s['status'] == 'B' and s.get('hoursLabel'):
            stores[key(s)] = dict(s, hours=s['hours'] or s.get('hoursLabel') and s.get('oldHours'))
    for k in read_json(ROOT / 'data' / 'known-stores.json', {'stores': []})['stores']:
        if not k.get('confirmedOpen'):
            continue
        s = stores.setdefault(key(k), dict(k, status='A', evidence=[]))
        for f in ('hours', 'meals'):
            if k.get(f):
                s[f] = k[f]
                if f == 'hours':
                    s.pop('hoursLabel', None)
    skip = set()
    for m in read_json(ROOT / 'data' / 'manual.json', {'stores': []})['stores']:
        base = stores.get(key(m)) or next((s for s in load() if key(s) == key(m)), {})
        if not m['open']:
            skip.add(key(m))
            continue
        s = dict(base, **{f: v for f, v in m.items() if v is not None}, status='A', checkedAt=m['confirmedAt'], manual=True)
        if m.get('hours'):
            s.pop('hoursLabel', None)
        stores[key(m)] = s
    names, addrs = existing_keys()
    out, dup = [], []
    for k, s in stores.items():
        if k in skip or not s.get('hours'):
            continue
        short = re.sub('^台南市善化區', '', norm(s['address']))
        same = short in map(norm, addrs)
        (dup if same or k[0] in names else out).append(s)
    if dup:
        print('和原有店家重複，不收：', '、'.join(s['name'] for s in dup))
    order = {t: i for i, t in enumerate(CFG['types'])}
    out.sort(key=lambda s: (order.get(s.get('type'), 99), s['address'], s['name']))
    return out


def js(v):
    if isinstance(v, str):
        return "'" + v.replace('\\', '\\\\').replace("'", "\\'") + "'"
    if isinstance(v, list):
        return '[' + ', '.join(map(js, v)) + ']'
    return 'null' if v is None else str(v)


def render(s):
    name = CFG['displayNames'].get(s['name'], s['name'])
    text = hours_text(s['hours'])
    if '售完' in (s.get('hoursText') or ''):
        text += '（售完為止）'
    price = price_text(s)
    days = [h for h in s.get('holidays') or [] if re.fullmatch(r'\d{4}-\d\d-\d\d(~\d{4}-\d\d-\d\d)?', h)]
    meals = f", meals: {js(s['meals'])}" if s.get('meals') else ''
    nums = f"priceMin: {js(s['priceMin'])}, priceMax: {js(s['priceMax'])}" if price else 'priceMin: null, priceMax: null'
    if price and s.get('priceNote'):
        nums += f", priceNote: {js(s['priceNote'])}"
    loc = read_json(ROOT / 'data' / 'locations.json', {}).get(s['address'])
    extra = (f' loc: {js(loc)},' if loc else '') + (' unsure: true,' if s.get('unsure') else '')
    note = f" hoursNote: {js(s['hoursLabel'])}," if s.get('hoursLabel') else ''
    return '\n'.join([
        f"  {{ name: {js(name)}, type: {js(s.get('type'))}{meals}, rating: null,{extra}",
        f"    address: {js(s['address'])},",
        f"    dishes: {js((s.get('dishes') or [])[:3])}, order: {js(s.get('order'))},",
        f"    price: {js(price)}, {nums},",
        f"    hoursText: {js(text)},{note}",
        f"    hours: {js(s['hours'])}, holidays: {js(days)}, checkedAt: {js(s.get('checkedAt') or s.get('confirmedOpen'))} }},"])


def main():
    html = read_html()
    nl = '\r\n' if '\r\n' in html else '\n'
    stores = collect()
    block = '\n'.join([START, '\n\n'.join(render(s) for s in stores), END]).replace('\n', nl)
    if START in html:
        html = html[:html.index(START)] + block + html[html.index(END) + len(END):]
    else:
        i = html.index('];', html.index('const STORES = ['))
        html = html[:i] + nl + block + nl + html[i:]
    with open(HTML, 'w', encoding='utf-8', newline='') as f:
        f.write(html)
    print('寫入新店', len(stores), '間')


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
