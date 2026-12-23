"""檢查查證批次的格式與必填欄位。用法：python scripts/check_batch.py data/verified/batch-01.json"""
import datetime, json, re, sys
from discover import CFG

FIELDS = ['name', 'address', 'village', 'type', 'meals', 'hours', 'hoursText', 'holidays', 'price', 'priceMin', 'priceMax',
          'dishes', 'order', 'rating', 'phone', 'status', 'checkedAt', 'evidence', 'issues']
MEALS = {'breakfast', 'lunch', 'tea', 'dinner', 'late'}


def hours_errors(hours):
    errs, days = [], {}
    for item in hours or []:
        if len(item) != 2 or not re.fullmatch('[一二三四五六日]+', item[0]):
            errs.append(f'星期格式 {item}')
            continue
        for r in item[1].split(','):
            m = re.fullmatch(r'(\d\d):(\d\d)-(\d\d):(\d\d)', r)
            if not m:
                errs.append(f'時段格式 {r}')
                continue
            a, b = int(m[1]) * 60 + int(m[2]), int(m[3]) * 60 + int(m[4])
            if b <= a or b > 48 * 60:
                errs.append(f'結束早於開始 {r}')
            for d in item[0]:
                if any(a < y and x < b for x, y in days.get(d, [])):
                    errs.append(f'時段重疊 週{d} {r}')
                days.setdefault(d, []).append((a, b))
    return errs


def store_errors(s):
    e = [f'缺欄位 {f}' for f in FIELDS if f not in s]
    if e:
        return e
    if s['status'] not in 'ABC':
        e.append('status')
    if s['type'] not in CFG['types'] and s['status'] == 'A':
        e.append(f"type {s['type']}")
    if set(s['meals'] or []) - MEALS:
        e.append(f"meals {s['meals']}")
    if s['type'] == '咖啡甜點冰品' and s['status'] == 'A' and not s['meals']:
        e.append('甜點類沒填 meals')
    if s['rating'] is not None:
        e.append('rating 應為 null')
    if s['priceMin'] is not None and s['priceMax'] is not None and s['priceMin'] > s['priceMax']:
        e.append('價位上下限顛倒')
    e += hours_errors(s['hours'])
    if s['hours'] and not s['hoursText']:
        e.append('缺 hoursText')
    have = {v['field'] for v in s['evidence']}
    if s['status'] == 'A' and 'status' not in have:
        e.append('A 級沒有 status 證據')
    if s['hours'] and 'hours' not in have:
        e.append('營業時間沒有來源')
    for v in s['evidence']:
        if not v.get('url') and '使用者確認' not in (v.get('note') or ''):
            e.append(f"證據沒有網址 {v['field']}")
    if s['status'] == 'A':
        # A 級至少要有一筆 180 天內的活動日期
        limit = datetime.date.fromisoformat(s['checkedAt']) - datetime.timedelta(days=180)
        ds = [v.get('date') for v in s['evidence'] if v['field'] == 'status' and '9400' not in v.get('url', '')]
        if not any(d and re.fullmatch(r'\d{4}-\d\d-\d\d', d) and datetime.date.fromisoformat(d) >= limit for d in ds):
            e.append(f'A 級沒有 180 天內的活動日期 {ds}')
    return e


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    for p in sys.argv[1:]:
        d = json.load(open(p, encoding='utf-8'))
        print(p, len(d), {g: sum(s.get('status') == g for s in d) for g in 'ABC'}, '缺營業時間', sum(not s.get('hours') for s in d))
        for s in d:
            for x in store_errors(s):
                print('  ', s.get('name'), x)
