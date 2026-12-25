"""아이 동반 숙소 안내 + 맨 위 영상 카드 (2026-12-25).
글 정본 = scripts/family_picks.json, 영상 정본 = scripts/videos.json. generate.py가 import해 첫 화면·/best/family에 넣는다.
실망 확률·가격·사진은 generate.py가 사이트 값으로 넘겨준다(이 파일과 JSON에는 숫자를 적지 않는다)."""
import html, json, os, re
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
E = lambda s: html.escape(str(s), quote=True)
YT_RX = re.compile(r'(?:youtu\.be/|[?&]v=|/embed/|/live/)([\w-]{11})(?![\w-])')


def _load(name):
    with open(os.path.join(HERE, name), encoding='utf-8') as f:
        return json.load(f)


def video_for(page):
    """그 화면에 보일 영상 1개(videos.json 위에서부터). 주소가 비었으면 건너뛰고, 못 읽는 주소면 빌드를 멈춘다."""
    for v in _load('videos.json')['videos']:
        url = (v.get('url') or '').strip()
        if not url or page not in v['pages']:
            continue
        m = YT_RX.search(url)
        if not m:
            raise SystemExit(f'빌드 중단: scripts/videos.json 주소에서 유튜브 영상 번호를 못 찾았어요 — {url}')
        return {**v, 'id': m.group(1)}
    return None


def video_card(v, ga=''):
    """맨 위 영상 카드: 누르면 그 자리에서 재생(js/common.js .yt-card). 모바일은 위아래, PC는 영상 왼쪽·글 오른쪽(pc.css)."""
    if not v:
        return ''
    vid, t = E(v['id']), E(v['title'])
    img = f'https://i.ytimg.com/vi/{vid}/'
    pts = ''.join(f'<li>{E(p)}</li>' for p in v.get('points') or [])
    return f'''<div class="social-video fg-video">
                <div class="yt-card" data-vid="{vid}" data-title="{t}" role="button" tabindex="0" aria-label="{t} 영상 재생"{f' data-ga="{ga}"' if ga else ''}>
                    <div class="yt-thumb"><picture><source media="(min-width:1100px)" srcset="{img}maxresdefault.jpg"><img src="{img}sddefault.jpg" width="640" height="480" alt="" loading="lazy"></picture><span class="yt-play"></span></div>
                </div>
                <div class="fg-vbody">
                    <div class="fg-vt">{t}</div>
                    <div class="fg-vm">{E(v['len'])} · 누르면 여기서 바로 볼 수 있어요</div>
                    {f'<ul class="fg-vpts">{pts}</ul>' if pts else ''}
                </div>
            </div>'''


def picks(slug2pid, ok):
    """family_picks.json에서 지금 보여도 되는 호텔만 [(pid, 글)…]. ok(pid) = 채점됐고 위험 등급이 아님. 3곳 미만이면 []."""
    out = [(slug2pid[k['slug']], k) for k in _load('family_picks.json')['picks']
           if k['slug'] in slug2pid and ok(slug2pid[k['slug']])]
    return out if len(out) >= 3 else []


def home_notes(rows):
    """첫 화면 카드 아래 한 줄: 나이 + 이유."""
    return {pid: f'<span class="seg"><b>{E(k["age"])}</b></span> <span class="seg">{E(k["home"])}</span>' for pid, k in rows}


def faqs():
    return [(q, E(a), a) for q, a in _load('family_picks.json')['faq']]


def hub_html(rows, info, today=None):
    """/best/family 맨 위 안내 3블록: 나이별 추천 → 아이 규정·침대 폭 표 → 예약할 때 적을 일본어.
    info(pid) = {'url','img','name','p','price'} — 실망 확률·가격은 사이트 값."""
    if not rows:
        return ''
    d, today = _load('family_picks.json'), today or date.today().isoformat()
    items, trs = [], []
    for pid, k in rows:
        x, n = info(pid), k.get('note')
        note = f' {E(n["t"])}' if n and today <= n['until'] else ''
        price = f'<span class="seg">{x["price"]}</span> · ' if x['price'] else ''
        items.append(f'''<li class="hrow hrow--photo">
            <span class="hrow-photo"><img src="{x['img']}" alt="" width="600" height="450" loading="lazy"></span>
            <div class="hrow-body"><span class="tag fg-age">{E(k['age'])}</span>
                <a class="hrow-name" href="{x['url']}">{E(x['name'])}</a>
                <span class="hrow-meta">{price}<span class="seg">실망 확률 <b>{x['p']}%</b></span></span></div>
            <p class="fg-why">{E(k['why'])}<span>{E(k['do'])}{note}</span></p>
        </li>''')
        trs.append(f'<tr><th scope="row">{E(k["short"])}</th><td>{E(k["sleep"])}</td><td>{E(k["crib"])}</td><td class="fg-num">{k["width"]}cm</td></tr>')
    says = ''.join(f'<li><span class="fg-say-t"><span lang="ja">{E(ja)}</span><small>{E(ko)}</small></span>'
                   f'<button type="button" class="btn-gray btn-sm" data-copy="{E(ja)}" aria-label="{E(ko)} 일본어 복사">복사</button></li>' for ja, ko in d['phrases'])
    return f'''<div class="hub-sect">
        <h2 class="hub-h2">아이 나이로 고른 {len(rows)}곳</h2>
        <div class="hub-sub">호텔 공식 안내와 아이와 묵은 분들의 최근 1년 리뷰를 보고 골랐어요</div>
        <ul class="hrows">{''.join(items)}</ul>
    </div>
    <div class="hub-sect">
        <h2 class="hub-h2">아이와 같이 잘 때 규정과 침대 폭</h2>
        <div class="hub-sub">{E(d['checked'])} 호텔 공식 안내에서 확인했어요</div>
        <table class="fg-t"><thead><tr><th scope="col">호텔</th><th scope="col">같이 자는 나이</th><th scope="col">아기침대</th><th scope="col" class="fg-num">셋이 잘 때 한 사람 폭</th></tr></thead><tbody>{''.join(trs)}</tbody></table>
        <p class="fg-note">{E(d['table_note'])}</p>
    </div>
    <div class="hub-sect">
        <h2 class="hub-h2">예약 요청란에 적을 일본어</h2>
        <div class="hub-sub">아이 나이는 숫자만 바꿔 적으세요</div>
        <ul class="fg-say">{says}</ul>
    </div>
    <script>$(function(){{   // 일본어 문장 복사
        $(document).on('click', '[data-copy]', function(){{
            var t = this.getAttribute('data-copy');
            if (navigator.clipboard) navigator.clipboard.writeText(t).then(function(){{ CF.toast('복사했어요'); }});
            if (typeof gtag === 'function') gtag('event', 'copy_phrase', {{phrase: t.slice(0, 40)}});
        }});
    }});</script>'''
