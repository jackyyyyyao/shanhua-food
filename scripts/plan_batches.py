"""挑出要查證的店並分批。用法：python scripts/plan_batches.py 起始批號 間數（填 all 就是剩下的全部，午餐和晚餐優先）
條件：市區內、有招牌、門牌有粉專連結、還沒查過、不是原有店或熟店。優先早餐／下午茶／宵夜，其次地圖資料信心值高的。"""
import json, re, sys
from discover import ROOT, norm
from merge import simple

CAND = ROOT / 'data' / 'candidates'


def choose(pool, total):
    pick = []
    share = {'late': .33, 'breakfast': .37, 'tea': .30}
    for meal, r in share.items():
        c = [t for t in pool if meal in (t['meals'] or []) and t not in pick]
        pick += c[:round(total * r)]
    pick += [t for t in pool if t not in pick and {'breakfast', 'tea', 'late'} & set(t['meals'] or [])][:total - len(pick)]
    pick = pick[:total]
    pick.sort(key=lambda t: (t['akey'].rstrip('0123456789之號'), t['akey']))
    return pick


def main(first, total, size=15, listing=False):
    merged = json.loads((CAND / 'merged.json').read_text('utf-8'))
    spots = {s['key']: s for s in json.loads((CAND / 'places.json').read_text('utf-8'))['spots']}
    seen = set()
    for f in (CAND / 'verify').glob('batch-*.json'):
        seen |= {(s['name'], s['address']) for s in json.loads(f.read_text('utf-8'))}
    done = {(simple(s['name'])[:3], norm(s['address'])) for f in (ROOT / 'data' / 'verified').glob('*.json') for s in json.loads(f.read_text('utf-8'))}
    pool = []
    for t in merged:
        if not t['inScope'] or t['nameFrom'] == 'registry' or 'existing' in t or 'known' in t or (t['name'], t['address']) in seen or (t['simple'][:3], norm(t['address'])) in done:
            continue
        maps = (spots.get(t['akey']) or {}).get('maps', [])
        n = t['simple']
        same = [m for m in maps if simple(m['name'])[:3] == n[:3] or n in simple(m['name']) or simple(m['name']) in n]
        fb = [(m['confidence'] or 0, l) for m in same for l in m['links'] if 'facebook.com' in l]
        if fb:
            conf, url = max(fb)
            pool.append(dict(t, fb=url, others=[l for _, l in fb if l != url], conf=conf, tax=any('tax' in r['sources'] for r in spots[t['akey']]['registry'])))
    pool.sort(key=lambda t: -t['conf'])
    if total == 'all':
        main_meal = lambda t: not {'lunch', 'dinner'} & set(t['meals'] or [])
        street = lambda t: (main_meal(t), re.sub(r'\d.*', '', t['akey']), t['akey'])
        pick = sorted(pool, key=street)
        if listing:
            for t in pick:
                print(t['name'], t['akey'], '/'.join(t['meals'] or []), sep='|')
            print(len(pick))
            return
    else:
        pick = choose(pool, total)
    for i in range(0, len(pick), size):
        b = first + i // size
        (CAND / 'verify' / f'batch-{b:02d}.json').write_text(json.dumps([dict(
            name=t['name'], address=t['address'], village=t['village'], kind=t['kind'], mealsGuess=t['meals'], phone=t.get('phone'),
            fbUrl=t['fb'], otherFbUrls=t['others'], taxRegisteredAtAddress=t['tax'], sourceUrl=t.get('sourceUrl'),
            sourceDate=t.get('sourceDate'), issues=t['issues'], flags=t['flags']) for t in pick[i:i + size]], ensure_ascii=False, indent=1), 'utf-8')
        print(f'batch-{b:02d}', len(pick[i:i + size]), pick[i]['akey'], '～', pick[min(i + size, len(pick)) - 1]['akey'])
    print('可選', len(pool), '挑出', len(pick), '最低信心值', min(t['conf'] for t in pick))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main(int(sys.argv[1]), sys.argv[2] if sys.argv[2] == 'all' else int(sys.argv[2]), listing='--list' in sys.argv)
