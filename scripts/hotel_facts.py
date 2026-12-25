# -*- coding: utf-8 -*-
"""호텔 안내(홈페이지)로 확인한 값으로 바로잡기(2026-12-25). 정본 = scripts/hotel_facts.json(형식 설명은 그 파일 맨 위).

구글 지도·리뷰 요약·기계 번역에서 온 값이 틀렸을 때 DB는 그대로 두고 빌드 때 덮어쓴다. 실망 확률은 건드리지 않는다.
  apply_meta  이름·주소·좌표·편의시설, 역까지 걸리는 시간(호텔이 안내하는 값)
  apply_text  틀리게 번역된 리뷰 문장(상세 인용·실전 정보 근거). R2에서 받는 전체 리뷰는 page_js → js/detail-page.js가 같은 표로 바꾼다
  apply_faq   실전 정보 답·키워드, 근거 숨기기. hotel_guides.json에 답이 있으면 그쪽이 먼저다
  notice      휴관·정전 안내(날짜가 지나면 사라진다)
"""
import json, os, re
import hotel_guide

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, 'hotel_facts.json')
_DATA = None


def data():
    """{'checked', 'hotels': {슬러그: {...}}}. 슬러그가 scripts/slugs.json에 없으면 빌드를 멈춘다."""
    global _DATA
    if _DATA is None:
        _DATA = json.load(open(PATH, encoding='utf-8'))
        known = set(json.load(open(os.path.join(HERE, 'slugs.json'), encoding='utf-8')).values())
        bad = sorted(set(_DATA['hotels']) - known)
        if bad:
            raise SystemExit(f'빌드 중단: scripts/hotel_facts.json의 {bad}가 scripts/slugs.json에 없어요')
    return _DATA


def _by_pid():
    pid_of = {s: p for p, s in json.load(open(os.path.join(HERE, 'slugs.json'), encoding='utf-8')).items()}
    return {pid_of[s]: f for s, f in data()['hotels'].items()}


def apply_meta(hotels_meta, stations):
    """이름·주소·좌표·편의시설을 고치고, 역 값이 있는 호텔의 {(위도, 경도): (역, 분)}을 돌려준다. stations = 아는 역 이름."""
    fix = {}
    for pid, f in _by_pid().items():
        m = hotels_meta.get(pid)
        if not m:
            continue
        m.update({k: f[k] for k in ('title', 'sub_title', 'address') if f.get(k)})
        if f.get('lat'):
            m['latitude'], m['longitude'] = f['lat'], f['lng']
        if f.get('amen'):
            m['amenities'] = {**(m.get('amenities') or {}), **f['amen']}
        if f.get('station'):
            ko, walk = f['station']
            if ko not in stations or not m.get('latitude'):
                raise SystemExit(f'빌드 중단: scripts/hotel_facts.json 역 이름·좌표를 확인하세요 — {m.get("title")} {ko}')
            fix[(float(m['latitude']), float(m['longitude']))] = (ko, int(walk))
    return fix


def _swap(s, pairs):
    for old, new in pairs:
        s = s.replace(old, new)
    return s


def apply_text(quotes, faq):
    """틀린 번역을 바꾼다. quotes = quotes.json의 줄들. 바꾼 문장 수와, 어디에도 없는 문장(정리할 것)을 돌려준다."""
    facts = {pid: f['text'] for pid, f in _by_pid().items() if f.get('text')}
    n, seen = 0, set()

    def fix(row, keys, pid):
        nonlocal n
        for k in keys:
            t = row.get(k)
            if isinstance(t, str):
                hit = [o for o, _ in facts[pid] if o in t]
                if hit:
                    row[k] = _swap(t, facts[pid])
                    seen.update((pid, o) for o in hit)
                    n += 1
    for q in quotes:
        if q['place_id'] in facts:
            fix(q, ('quote', 'tfull', 'summary'), q['place_id'])
    for pid in facts:
        for it in faq.get(pid) or []:
            for e in it.get('e') or []:
                fix(e, ('q', 'tf'), pid)
    return n, [o for pid, ps in facts.items() for o, _ in ps if (pid, o) not in seen]


def apply_faq(faq, pid_of):
    n = hotel_guide.apply_faq(faq, pid_of, data())
    for slug, f in data()['hotels'].items():
        for topic, o in (f.get('faq') or {}).items():
            it = next(x for x in faq[pid_of[slug]] if x.get('t') == topic)
            if o.get('ev') == 0:
                it['e'], it['nt'] = [], 0
            elif o.get('drop'):
                it['e'] = [e for e in it.get('e') or [] if not any(d in (e.get('q') or '') for d in o['drop'])]
    return n


def shown_photos(slug, urls):
    """구글 지도 사진 주소에서 보이면 안 되는 번호(hide_photos)를 뺀 것."""
    hide = set((data()['hotels'].get(slug) or {}).get('hide_photos') or [])
    return [u for i, u in enumerate(urls) if i not in hide]


def notice(slug, today=None):
    return hotel_guide.notice_html((data()['hotels'].get(slug) or {}).get('notice'), today)


def page_js(slug):
    """R2에서 받는 전체 리뷰에도 같은 고침을 하도록 상세 페이지에 넘기는 값. 없으면 ''."""
    f = data()['hotels'].get(slug) or {}
    drop = [d for o in (f.get('faq') or {}).values() for d in o.get('drop') or []]
    js = lambda x: json.dumps(x, ensure_ascii=False).replace('</', '<\\/')
    return (f"window.CF_TXFIX = {js(f['text'])};" if f.get('text') else '') + (f'window.CF_FAQDROP = {js(drop)};' if drop else '')
