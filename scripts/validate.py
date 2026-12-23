"""檢查 index.html 的 STORES。用法：python scripts/validate.py（需要 Node；有錯誤時結束碼為 1）"""
import json, re, subprocess, sys
from build_stores import HTML, collect, hours_text
from check_batch import MEALS, hours_errors
from discover import CFG, ROOT, norm
from merge import simple

NODE = ("const h=require('fs').readFileSync(process.argv[1],'utf8');"
        "const s=new Function(h.slice(h.indexOf('const STORES'),h.indexOf('</script>'))+';return STORES')();"
        "process.stdout.write(JSON.stringify(s))")
# 原有店家（沒有 address）查詢時還沒有查證紀錄，只檢查格式
REQUIRED = ['name', 'type', 'dishes', 'hoursText', 'hours', 'holidays']


def times(text):
    """取出文字裡的所有時間（隔天、凌晨都換成 24 以上），用來比對 hours 與 hoursText。"""
    out = set()
    for pre, h, m in re.findall(r'(隔天 ?|翌日 ?|凌晨 ?)?(\d{1,2}):(\d\d)', text):
        out.add((int(h) + (24 if pre and int(h) < 24 else 0)) * 60 + int(m))
    return out


def main():
    stores = json.loads(subprocess.run(['node', '-e', NODE, str(HTML)], capture_output=True, check=True, encoding='utf-8').stdout)
    source = {(norm(s['address']), json.dumps(s['hours'], ensure_ascii=False)): s for s in collect()}
    errs = []
    seen = {}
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
    return 1 if errs else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
