"""檢查 index.html 的 STORES。用法：python scripts/validate.py（需要 Node；有錯誤時結束碼為 1）"""
import json, re, subprocess, sys
from build_stores import HTML, collect, hours_text
from check_batch import MEALS, hours_errors
from discover import CFG, ROOT, norm, parse
from merge import simple

NODE = ("const h=require('fs').readFileSync(process.argv[1],'utf8');"
        "const s=new Function(h.slice(h.indexOf('const STORES'),h.indexOf('</script>'))+';return STORES')();"
        "process.stdout.write(JSON.stringify(s))")
# 原有店家（沒有 address）查詢時還沒有查證紀錄，只檢查格式
REQUIRED = ['name', 'type', 'dishes', 'hoursText', 'hours', 'holidays']

# 推薦點法不該出現的內容：網址、電話、LINE 帳號
CONTACT = re.compile(r'https?://|www\.|line\.me|@\w{4,}|0\d{1,3}[- ]?\d{3,4}[- ]?\d{3,4}', re.I)
AREA = (23.09, 23.18, 120.26, 120.34)   # 善化區大致範圍，用來抓打錯的座標


def door(s):
    """門牌（去掉攤位、樓層、後方等補充），抓同一間店重複收錄用。"""
    return parse(s['address'])['key'] if s.get('address') else None


def same_shop(a, b):
    """括號裡的分店名不算，一個店名包含另一個就當作同一間。"""
    a, b = (simple(re.sub(r'（.*?）|\(.*?\)', '', x)) for x in (a, b))
    return min(len(a), len(b)) >= 2 and (a in b or b in a)


def times(text):
    """取出文字裡的所有時間（隔天、凌晨都換成 24 以上），用來比對 hours 與 hoursText。"""
    out = set()
    for pre, h, m in re.findall(r'(隔天 ?|翌日 ?|凌晨 ?)?(\d{1,2}):(\d\d)', text):
        out.add((int(h) + (24 if pre and int(h) < 24 else 0)) * 60 + int(m))
    return out


def main():
    stores = json.loads(subprocess.run(['node', '-e', NODE, str(HTML)], capture_output=True, check=True, encoding='utf-8').stdout)
    source = {(norm(s['address']), json.dumps(s['hours'], ensure_ascii=False)): s for s in collect()}
    errs, notes = [], []
    seen, doors = {}, {}
    old = json.loads((ROOT / 'scripts' / 'existing-stores.json').read_text('utf-8'))
    for name, ad in old.items():
        doors.setdefault(parse(ad)['key'] if ad else None, []).append(name)
    for s in stores:
        e = lambda msg: errs.append(f"{s.get('name')}：{msg}")
        new = bool(s.get('address'))
        for f in REQUIRED + (['address', 'checkedAt'] if new else ['rating', 'price', 'order']):
            if s.get(f) is None or s.get(f) == '' or f == 'hours' and not s[f]:
                e(f'缺 {f}')
        if s.get('type') not in CFG['types']:
            e(f"type 不在清單：{s.get('type')}")
        if set(s.get('meals') or []) - MEALS:
            e(f"meals 不在清單：{s['meals']}")
        if s.get('type') == '咖啡甜點冰品' and not s.get('meals'):
            e('甜點、冰品、點心類沒有填 meals')
        if new and CONTACT.search(s.get('order') or ''):
            e(f"推薦點法像是電話或網址：{s['order']}")
        p = s.get('loc')
        if p and not (len(p) == 2 and AREA[0] < p[0] < AREA[1] and AREA[2] < p[1] < AREA[3]):
            e(f'座標不在善化：{p}')
        if not p:
            notes.append(f"{s['name']}：沒有座標，選「離我多遠」時抽不到（補在 data/locations.json）")
        if new:
            twin = next((n for n in doors.get(door(s)) or [] if door(s) and same_shop(n, s['name'])), None)
            if twin:
                e(f'和「{twin}」同門牌、店名相近，疑似同一間')
            doors.setdefault(door(s), []).append(s['name'])
        a, b = s.get('priceMin'), s.get('priceMax')
        if (a is None) != (b is None) or (a is not None and a > b):
            e(f'價位範圍錯誤 {a}–{b}')
        for x in hours_errors(s.get('hours')):
            e(x)
        for h in s.get('holidays') or []:
            if not re.fullmatch(r'\d{4}-\d\d-\d\d(~\d{4}-\d\d-\d\d)?', h):
                e(f'holidays 格式 {h}')
        if new:
            if not s['hoursText'].startswith(hours_text(s['hours'])):
                e('hoursText 和 hours 不一致')
            src = source.get((norm(s['address']), json.dumps(s['hours'], ensure_ascii=False)))
            if not src:
                e('找不到對應的查證或人工確認紀錄（資料改過要重跑 build_stores）')
            else:
                if not src.get('evidence') and not src.get('manual'):
                    e('沒有 evidence')
                if src.get('village') and src['village'] not in CFG['villages']:
                    e(f"不在選定的里：{src['village']}")
        else:
            want = {int(t[:2]) * 60 + int(t[3:]) for _, r in s['hours'] for t in re.findall(r'\d\d:\d\d', r)}
            if want != times(s['hoursText']):
                e(f"hoursText 和 hours 的時間不一致：{sorted(want ^ times(s['hoursText']))}")
        k = (simple(s['name']), norm(s.get('address') or ''))
        if k in seen or any(k[0] == n and (not k[1] or not ad) for n, ad in seen):
            e('疑似重複')
        seen[k] = True
    print(f'共 {len(stores)} 間（新店 {sum(bool(s.get("address")) for s in stores)}），錯誤 {len(errs)}')
    print('\n'.join('  ' + x for x in errs))
    if notes:
        print('提醒（不算錯誤）：')
        print('\n'.join('  ' + x for x in notes))
    return 1 if errs else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
