# -*- coding: utf-8 -*-
"""
상세 페이지가 늦게 읽는 호텔별 파일 docs/data/pc/{pid}.json 만들기 (빌드 뒤 실행, js/detail-page.js가 그린다).

① 날짜별 1박 가격: data-src/price_calendar.json(구글 호텔 달력 330일, 매월 7일 수집 → pipeline/export_pg.py)
   {"o": 확인일, "s": 첫 숙박일, "b": 대표값을 낸 앞쪽 날수(90), "p": [원 | null, …]}
   사이트 대표값(평일·주말)도 같은 달력의 앞 90일이라 그림과 숫자가 맞는다.
② 비교해 볼 만한 호텔 3곳: "sim": [{id, u, n, img, km: 이 호텔과의 직선 거리(좌표 없으면 null → at: 역 도보), st: 성급, pt: 평일 가격, p: 실망 확률}]
   손님이 실제로 바꿔 묵을 만한 곳 = 위치·가격·급이 비슷하고, 이 호텔보다 나쁘지 않은 곳.
   가격은 **같은 날짜끼리** 비교한다(앞 90일, 두 곳 다 값이 있는 날 20일 이상). 자료 = docs/data/compare.js(빌드 산출물) + hotels.json 성급.
③ 맞춤 추천 주말 예산 구간: docs/data/index.js의 pbw를 화면에 보이는 주말 가격(ptw, 만원)으로 다시 매긴다(WE_CUTS).

사용: python scripts/price_pages.py [--check]   (--check = 고른 결과 요약만 출력, 파일은 안 씀)
"""
import json, math, re, sys
from datetime import date, timedelta
from pathlib import Path
from statistics import median
sys.stdout.reconfigure(encoding='utf-8')
ROOT = Path(__file__).resolve().parents[1]
SRC, OUT = ROOT / 'data-src' / 'price_calendar.json', ROOT / 'docs' / 'data' / 'pc'
CMP, HOTELS, PAIRS = ROOT / 'docs' / 'data' / 'compare.js', ROOT / 'data-src' / 'hotels.json', ROOT / 'scripts' / 'compare_pairs.json'
INDEX, REC_JS = ROOT / 'docs' / 'data' / 'index.js', ROOT / 'js' / 'recommend.js'
BASE_DAYS, MIN_DAYS, MIN_COMMON = 90, 10, 20
WE_CUTS = (15, 20, 25)      # 주말 예산 구간 경계(만원) — js/recommend.js 문구와 같아야 한다
HOSTEL_RX = re.compile(r'캡슐|호스텔|캐빈|게스트\s?하우스|도미토리|나인아워스|사우나|cabin|capsule|hostel', re.I)
# 조건을 단계로 푼다: (거리 km, 가격 배율 아래, 위, 성급 차이). 3곳이 차면 멈춘다
#   마지막 단계는 가격을 보지 않는다 — 비슷한 값이 없는 최고급·외곽 호텔, 구글에 가격이 없는 캡슐·레지던스용
STEPS = [(1.0, .80, 1.25, 1), (1.6, .75, 1.35, 1), (2.5, .65, 1.5, 1), (5.0, .5, 2.0, 1), (12.0, 0, math.inf, 1)]


def load_calendar():
    """→ {pid: (확인일, 첫 숙박일, [원|None])}. 수집은 월 1회라 지난 숙박일은 떼어 낸다."""
    if not SRC.exists():
        return {}
    J = json.loads(SRC.read_text(encoding='utf-8'))
    first = date.fromisoformat(J['from']) if J.get('from') else None      # 대표값(prices.json)과 같은 첫날부터
    out = {}
    for pid, h in J['hotels'].items():
        s, p = date.fromisoformat(h['s']), list(h['p'])
        if first and first > s:
            p, s = p[(first - s).days:], first
        while p and p[-1] is None:
            p.pop()
        if sum(v is not None for v in p[:BASE_DAYS]) >= MIN_DAYS:
            out[pid] = (h['o'], s, p)
    return out


def km(a, b):
    dx = (a['lo'] - b['lo']) * 111.32 * math.cos(math.radians(a['la']))
    return math.hypot((a['la'] - b['la']) * 110.57, dx)


def stars(h):
    m = re.match(r'(\d)성급', h.get('hotel_stars') or '')
    return int(m.group(1)) if m else None


def price_pair(cal, a, b, C):
    """같은 날짜끼리 비교 → (b/a 배율 중앙값, 같은 날짜로 비교했는지). 겹치는 날이 적으면 평일 대표값."""
    if a in cal and b in cal:
        (_, sa, pa), (_, sb, pb) = cal[a], cal[b]
        k = (sa - sb).days
        both = [(x, pb[i + k]) for i, x in enumerate(pa[:BASE_DAYS]) if x and 0 <= i + k < len(pb) and pb[i + k]]
        if len(both) >= MIN_COMMON:
            return median(y / x for x, y in both), True
    x, y = C[a].get('krw'), C[b].get('krw')
    return (y / x, False) if x and y else (None, False)


def similar(pid, C, H, cal, pairs):
    me, kind = C[pid], bool(HOSTEL_RX.search(C[pid]['n'] + (H.get(pid, {}).get('hotel_stars') or '')))
    s0 = stars(H.get(pid, {}))
    pool = []
    for q, c in C.items():
        if q == pid or c.get('p') is None or c.get('lr') or c.get('b') == 'danger' or c.get('la') is None or not c.get('u'):
            continue                                   # 리뷰가 적거나 위험 판정인 곳은 권하지 않는다
        if bool(HOSTEL_RX.search(c['n'] + (H.get(q, {}).get('hotel_stars') or ''))) != kind:
            continue                                   # 캡슐·호스텔과 일반 호텔은 섞지 않는다
        r, same = price_pair(cal, pid, q, C)
        s1 = stars(H.get(q, {}))
        pool.append({'q': q, 'c': c, 'd': km(me, c) if me.get('la') is not None else 0, 'r': r, 'same': same,
                     'sd': abs(s0 - s1) if s0 and s1 else .5, 's': s1})
    got = []
    for step, (dmax, lo, hi, smax) in enumerate(STEPS):
        worse = 1 if step < 2 else 3 if step == 2 else 99     # 실망 확률이 이 호텔보다 이만큼(%p) 넘게 높으면 뺀다
        cand = [x for x in pool if x not in got and x['d'] <= dmax and (lo == 0 or (x['r'] and lo <= x['r'] <= hi)) and x['sd'] <= smax
                and (me.get('p') is None or x['c']['p'] <= me['p'] + worse)]
        for x in cand:
            near = 1 - x['d'] / dmax
            price = max(0, 1 - abs(math.log(x['r'])) / math.log(max(hi, 1 / lo) if lo else 4)) if x['r'] else 0
            better = min(1, max(0, ((me.get('p') or 0) - x['c']['p']) / 6))
            x['score'] = (.28 * near + .27 * price + .10 * (1 - min(1, x['sd'])) + .20 * (x['c'].get('rs') or 0)
                          + .15 * better + (.08 if frozenset((pid, x['q'])) in pairs else 0))
        for x in sorted(cand, key=lambda x: -x['score']):
            if len(got) < 3:
                x['step'] = step; got.append(x)
        if len(got) == 3:
            break
    return got


def build_sim(cal):
    if not CMP.exists():
        return {}
    m = re.search(r'window\.CF_CMP=(\{.*?\});?\s*(?:window|$)', CMP.read_text(encoding='utf-8'), re.S)
    C = json.loads(m.group(1))
    H = {h['place_id']: h for h in json.loads(HOTELS.read_text(encoding='utf-8'))}
    for pid, c in C.items():                          # 빌드가 좌표를 뺀 곳은 원자료에서 채운다
        if c.get('la') is None and H.get(pid, {}).get('latitude'):
            c['la'], c['lo'] = float(H[pid]['latitude']), float(H[pid]['longitude'])
    pairs = set()
    if PAIRS.exists():
        for a, b in json.loads(PAIRS.read_text(encoding='utf-8')).get('pairs', []):      # 카페에서 함께 고민한 쌍(이름 정규식 → 1:1일 때만)
            pa, pb = ([p for p in C if re.search(rx, C[p]['n'])] for rx in (a, b))
            if len(pa) == len(pb) == 1:
                pairs.add(frozenset((pa[0], pb[0])))
    out = {}
    for pid, me in C.items():
        got = similar(pid, C, H, cal, pairs)
        if len(got) < 2:
            continue                                   # 고를 곳이 없으면 빌드가 넣은 목록을 그대로 둔다
        out[pid] = (got, [{'id': x['q'], 'u': x['c']['u'], 'n': x['c'].get('sn') or x['c']['n'], 'img': x['c'].get('img') or '',
                           'km': round(x['d'], 2) if me.get('la') is not None else None, 'at': x['c'].get('st') or '', 'st': f"{x['s']}성급" if x['s'] else '',
                           'pt': x['c'].get('pt') or '', 'p': x['c']['p']} for x in got])
    return out


def weekend_bands(index=INDEX):
    """검색 화면이 주말 예산을 거르는 값(pbw) 다시 매기기. 고를 때 보는 문구(recommend.js)와 다르면 멈춘다."""
    a, b, c = WE_CUTS
    js = REC_JS.read_text(encoding='utf-8')
    for code, label in zip(('w1', 'w2', 'w3', 'w4'), (f'{a}만원 미만', f'{a}~{b}만원', f'{b}~{c}만원', f'{c}만원 이상')):
        if f"['{code}', '{label}']" not in js:
            sys.exit(f"[price_pages] js/recommend.js의 주말 구간 문구가 WE_CUTS와 다름: {code} '{label}' 없음")
    t = index.read_text(encoding='utf-8')
    i, j = t.index('['), t.rindex(']') + 1
    H, n = json.loads(t[i:j]), [0] * 4
    for h in H:
        m = re.search(r'([\d,]+)만원', h.get('ptw') or '')
        k = sum(int(m.group(1).replace(',', '')) >= x for x in WE_CUTS) if m else None
        h['pbw'] = None if k is None else f'w{k + 1}'
        if k is not None:
            n[k] += 1
    index.write_text(t[:i] + json.dumps(H, ensure_ascii=False) + t[j:], encoding='utf-8', newline='')
    print(f'[price_pages] 주말 예산 구간 {WE_CUTS}만원 → {n}')


def main():
    cal, check = load_calendar(), '--check' in sys.argv
    sim = build_sim(cal)
    if check:
        G = [x for got, _ in sim.values() for x in got]
        print(f'[추천] {len(sim)}곳 · 단계별 {[sum(x["step"] == i for x in G) for i in range(len(STEPS))]} · 거리 중앙 {median(x["d"] for x in G):.2f}km'
              f' · 걸어서 20분 안 {sum(x["d"] <= 1.03 for x in G) / len(G):.0%} · 가격 배율 25% 안 {sum(.8 <= (x["r"] or 0) <= 1.25 for x in G) / len(G):.0%} · 같은 날짜로 비교 {sum(x["same"] for x in G) / len(G):.0%}')
        return
    weekend_bands()
    if not cal and not sim:
        print('[price_pages] 자료 없음 — 건너뜀'); return
    OUT.mkdir(parents=True, exist_ok=True)
    keep = set()
    for pid in cal.keys() | sim.keys():
        d = {}
        if pid in cal:
            o, s, p = cal[pid]
            d = {'o': o, 's': str(s), 'b': BASE_DAYS, 'p': p}
        if pid in sim:
            d['sim'] = sim[pid][1]
            d['near'] = int(all(x['step'] < 3 for x in sim[pid][0]) and sim[pid][1][0]['km'] is not None)      # 1 = 세 곳 모두 위치·가격이 비슷 → 제목 아래 문구가 갈린다
        keep.add(f'{pid}.json')
        (OUT / f'{pid}.json').write_text(json.dumps(d, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')
    gone = [f for f in OUT.glob('*.json') if f.name not in keep]     # 이 스크립트가 만든 폴더 — 목록에서 빠진 호텔 정리
    for f in gone:
        f.unlink()
    print(f'[price_pages] 가격 {len(cal)}곳 · 추천 {len(sim)}곳 · 정리 {len(gone)}')


if __name__ == '__main__':
    main()
