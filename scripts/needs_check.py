"""把還不能進轉盤的店整理成 reports/needs-check.md（有電話的排前面）。用法：python scripts/needs_check.py"""
import json, re, sys, urllib.parse
from discover import ROOT

V = ROOT / 'data' / 'verified'


def load():
    out = []
    for f in sorted(V.glob('*.json')):
        for s in json.loads(f.read_text('utf-8')):
            out.append(dict(s, batch=f.stem))
    return out


def phone(p):
    d = re.sub(r'\D', '', p or '')
    if d.startswith('886'):
        d = '0' + d[3:]
    return f'{d[:4]}-{d[4:7]}-{d[7:]}' if len(d) == 10 and d.startswith('09') else f'{d[:2]}-{d[2:]}' if d else ''


def manual():
    return {(s['name'], s['address']) for s in json.loads((ROOT / 'data' / 'manual.json').read_text('utf-8'))['stores']}


def old_hours(s):
    """沒採用的舊時間，讓使用者打電話時直接核對。"""
    if s.get('oldHours'):
        t = '；'.join(f"{'每天' if len(d) == 7 else '週' + d} {r}" for d, r in s['oldHours'])
        n = s.get('oldHoursNote') or ''
        why = '沒寫公休日' if '公休' in n and '沒寫' in n else (re.search(r'約 ?\d+ ?(?:年|個月)前', n) or re.search(r'20\d\d', n) or [''])[0]
        return t + (f'，{why}' if why else '')
    m = next((re.search(r'舊時間.*', i) for i in s['issues'] if '舊時間' in i), None)
    return re.sub('^舊時間[：:]?', '', m[0])[:80] if m else ''


def row(s):
    lack = []
    if s.get('hoursLabel'):
        lack.append(s['hoursLabel'])
    elif s['status'] == 'B':
        ds = [e['date'] for e in s['evidence'] if e['field'] == 'status' and e.get('date') and '9400' not in (e.get('url') or '')]
        lack.append('是否還在營業' + (f'（最後線索 {max(ds)}）' if ds else '（沒有近期線索）'))
    old = old_hours(s)
    if not s.get('hoursLabel'):
        lack.append(('營業時間' + (f'（舊資料：{old}）' if old else '')) if not s['hours'] else f"時間對不對：{s['hoursText']}")
    q = urllib.parse.quote(f"{s['name']} {s['address']}")
    return f"| {s['name']} | {s['address'].replace('台南市善化區', '')} | {phone(s['phone'])} | {'；'.join(lack)} | [地圖](https://www.google.com/maps/search/?api=1&query={q}) |"


def main():
    done = manual()
    todo = [s for s in load() if not s.get('hoursLabel') and (s['status'] == 'B' or s['status'] == 'A' and not s['hours']) and (s['name'], s['address']) not in done]
    key = lambda s: (re.sub(r'\d.*', '', s['address']), int((re.search(r'\d+', s['address'].replace('台南市善化區', '')) or [0])[0]))
    H = ['| 店名 | 地址 | 電話 | 要問什麼 | 連結 |', '|---|---|---|---|---|']
    groups = [('一、確定有營業，只缺營業時間（有電話）', lambda s: s['status'] == 'A' and phone(s['phone'])),
              ('二、確定有營業，只缺營業時間（沒電話，看現場）', lambda s: s['status'] == 'A' and not phone(s['phone'])),
              ('三、不確定是否營業（有電話，可直接打）', lambda s: s['status'] == 'B' and phone(s['phone'])),
              ('四、不確定是否營業（沒電話，請朋友沿路看）', lambda s: s['status'] == 'B' and not phone(s['phone']))]
    old = sorted((s for s in load() if (s.get('hoursLabel') or s['status'] == 'A' and s['hours'] and s.get('hoursRecheck', {}).get('result') in ('none', 'partial'))
                  and (s['name'], s['address']) not in done), key=key)
    L = ['# 待查清單', '', f'共 {len(todo)} 間。問到之後寫進 `data/manual.json`，格式在該檔開頭。先打第一組最划算：問到時間就能上轉盤。', '']
    for t, f in groups:
        g = sorted(filter(f, todo), key=key)
        L += [f'## {t}：{len(g)} 間', ''] + H + [row(s) for s in g] + ['']
    L += [f'## 五、已上轉盤並加註提醒，或時間來源較舊（有空再確認）：{len(old)} 間', ''] + H + [row(s) for s in old] + ['']
    (ROOT / 'reports' / 'needs-check.md').write_text('\n'.join(L), 'utf-8')
    print('待查', len(todo), [len(list(filter(f, todo))) for _, f in groups], '時間較舊', len(old))


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    main()
