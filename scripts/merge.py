"""合併各分區候選（data/candidates/area-XX.json）並去重，輸出 data/candidates/merged.json。

同門牌且店名相同（或互相包含）才自動合併；只有店名相同或只有門牌相同的，寫進 flags 交給人判斷。
"""
import collections, json, re, sys
from discover import CFG, ROOT, norm, parse, infer, PARK

CAND = ROOT / 'data' / 'candidates'


def simple(n):
    n = re.sub(r'[（(【［|｜~\-－].*', '', norm(n)) or norm(n)
    n = re.sub(r'(台南)?善化.{0,4}?(分?店|門市|總店)$|^善化(?=.{3})', '', n)
    return re.sub(r'[·・&.,、\s]', '', n).lower()


def main():
    ref = json.loads((CAND / 'village-ref.json').read_text('utf-8'))
    area = set(CFG['villages'])
    drop = {(d['name'], d['area']) for d in json.loads((CAND / 'drop.json').read_text('utf-8'))} if (CAND / 'drop.json').exists() else set()
    raw = []
    for f in sorted(CAND.glob('area-*.json')):
        d = json.loads(f.read_text('utf-8'))
        for s in d['stores']:
            if (s.get('name'), d['area']) in drop:
                continue
            a = parse(s.get('address') or '')
            s['area'] = d['area']
            s['akey'] = a['key'] or norm(s.get('address'))
            s['village'] = a['village'] or infer(a, ref)
            if s['akey'] and PARK.search(s['akey']):
                s['village'] = '南科園區'
            raw.append(s)
    out, unmatched = [], []
    for s in sorted(raw, key=lambda s: not s['akey']):
        if s.get('exclude') or (not s['akey'] and s['area'] == '12' and not s.get('name')):
            continue
        if not s.get('name'):
            unmatched.append(s)
            continue
        n = simple(s['name'])
        for t in out:
            m = t['simple']
            # 沒有門牌的店，若已有同名店就併入（連鎖多分店也視為已收錄）
            if (not s['akey'] and n == m) or s['akey'] and s['akey'] == t['akey'] and (n == m or (min(len(n), len(m)) >= 2 and (n in m or m in n))):
                t['issues'] += [i for i in s.get('issues') or [] if i not in t['issues']] + ([f"併入同門牌：{s['name']}"] if s['name'] != t['name'] else [])
                t['meals'] = sorted(set((t['meals'] or []) + (s.get('meals') or [])))
                for k in ('phone', 'sourceUrl', 'sourceDate'):
                    t[k] = t.get(k) or s.get(k)
                break
        else:
            out.append(dict(s, simple=n, issues=list(s.get('issues') or []), flags=[]))
    # 標記網頁原有店家與熟店名單（完整度檢查做完後才併入）
    for f, label in (('../../scripts/existing-stores.json', 'existing'), ('../known-stores.json', 'known')):
        if not (CAND / f).exists():
            continue
        d = json.loads((CAND / f).read_text('utf-8'))
        items = d.items() if label == 'existing' else [(x['name'], parse(x['address'])['key']) for x in d['stores']]
        for name, key in items:
            n = simple(name)
            hit = [t for t in out if key and t['akey'] == key and t['simple'][:2] == n[:2]] or [t for t in out if t['simple'] == n and not key]
            if hit:
                hit[0][label] = name
            else:
                a = parse(key or '')
                out.append(dict(key=key, name=name, address=key and '台南市善化區' + key, kind='', meals=None, akey=key or '', area=label,
                                nameFrom=label, village=infer(a, ref), simple=n, issues=[], flags=[], phone=None, sourceUrl=None, **{label: name}))
    byname, bykey, byphone = (collections.defaultdict(list) for _ in range(3))
    for t in out:
        byname[t['simple']].append(t)
        if t['akey'] and re.search(r'\d號$', t['akey']):
            bykey[t['akey']].append(t)
        if t.get('phone'):
            byphone[re.sub(r'\D', '', t['phone'])[-8:]].append(t)
    for label, g in (('同名不同址', byname), ('同門牌不同店', bykey), ('同電話', byphone)):
        for ts in g.values():
            for t in ts if len(ts) > 1 else []:
                t['flags'].append(label + '：' + '；'.join(f"{x['name']}＠{x['akey']}" for x in ts if x is not t)[:200])
    for t in out:
        t['inScope'] = t['village'] in area if t['village'] else None
    (CAND / 'merged.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), 'utf-8')
    (CAND / 'unmatched.json').write_text(json.dumps(unmatched, ensure_ascii=False, indent=1), 'utf-8')
    c = collections.Counter(t['inScope'] for t in out)
    print(f'原始 {len(raw)}，去重後 {len(out)}（市區內 {c[True]}、市區外 {c[False]}、地址不明 {c[None]}），對不出招牌 {len(unmatched)}')
    live = [t for t in out if t['inScope']]
    print('餐別概略', collections.Counter(m for t in live for m in t.get('meals') or []))
    print('旗標', collections.Counter(f.split('：')[0] for t in live for f in t['flags']))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
