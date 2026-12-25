"""호텔 편 영상에서 정리한 내용을 상세에 넣는다 (2026-12-25). 글 정본 = scripts/hotel_guides.json, generate.py가 import한다.
① '묵기 전에 알아 둘 것' 섹션(영상 · 방 고르기와 넓이 그림 · 때별 할 일 · 일본어 문장)  ② 실전 정보 답을 호텔 안내로 바로잡기  ③ 영상 구조화 데이터.
실망 확률·가격은 여기서 만들지 않는다(사이트 값이 매주 바뀐다).

영상을 유튜브에 공개한 뒤:  python scripts/hotel_guide.py --video E34 https://youtu.be/…
  → 공개된 영상인지 확인하고 제목·길이·장면 시각을 업로드 문구에서 읽어 hotel_guides.json에 적는다. 그다음 빌드·배포하면 상세 가운데에 영상이 나온다."""
import glob, html, json, math, os, re, subprocess, sys, urllib.parse, urllib.request
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, 'hotel_guides.json')
E = lambda s: html.escape(str(s), quote=True)
YT_RX = re.compile(r'(?:youtu\.be/|[?&]v=|/embed/|/live/)([\w-]{11})(?![\w-])')
SEP = '<span class="dsep"> · </span>'
_DATA = None


def data():
    global _DATA
    if _DATA is None:
        with open(PATH, encoding='utf-8') as f:
            _DATA = json.load(f)
    return _DATA


def _dot(d):
    return d.replace('-', '.')


def get(slug):
    return data()['hotels'].get(slug)


def video(slug):
    """공개된 영상 정보 + id. 주소가 비었으면 None, 못 읽는 주소면 빌드를 멈춘다."""
    v = (get(slug) or {}).get('video') or {}
    url = (v.get('url') or '').strip()
    if not url:
        return None
    m = YT_RX.search(url)
    if not m:
        raise SystemExit(f'빌드 중단: scripts/hotel_guides.json {slug} 주소에서 유튜브 영상 번호를 못 찾았어요 — {url}')
    return {**v, 'id': m.group(1)}


def _sec(t):
    n = 0
    for x in t.split(':'):
        n = n * 60 + int(x)
    return n


# ───────── ① 섹션 ─────────
def _video_html(v):
    vid, title = E(v['id']), E(v['title'].split(' | ')[0])
    img = f'https://i.ytimg.com/vi/{vid}/'
    chs = ''.join(f'<button type="button" class="chip-filter chip-filter--sm" data-yt-at="{_sec(t)}"><span class="g-at">{E(t)}</span>{E(l)}</button>'
                  for t, l in v.get('ch') or [])
    return f'''<div class="social-video fg-video g-video">
                <div class="yt-card" data-vid="{vid}" data-title="{title}" role="button" tabindex="0" aria-label="{title} 영상 재생" data-ga="guide_video">
                    <div class="yt-thumb"><img src="{img}sddefault.jpg" width="640" height="480" alt="" loading="lazy"><span class="yt-play"></span></div>
                </div>
                <div class="fg-vbody">
                    <div class="fg-vt">{title}</div>
                    <div class="fg-vm"><span class="seg">{E(v['len'])} 영상</span>{SEP}<span class="seg">궁금한 장면부터 볼 수 있어요</span></div>
                </div>
                {f'<div class="g-chs">{chs}</div>' if chs else ''}
            </div>'''


def _size(g):
    """방 넓이를 같은 비율로 그린 그림. 롱폼 E18 '제일 작은 2인실, 같은 비율로 그리면'(stage_real size)과 같은 모양:
    네모 = 방(정사각형으로 바꿔 그림), 안의 작은 네모 = 폭 1.4×길이 2m 침대. 칸 폭이 방의 한 변에 비례해 화면 폭을 채운다.
    size = [[방 이름, ㎡(이어진 방은 [㎡, ㎡]), 적을 글(없으면 'N㎡'), 'ref'(비교용 점선)], …]"""
    rows = [(r[0], r[1] if isinstance(r[1], list) else [r[1]], r[2] if len(r) > 2 else f'{r[1]:g}㎡', len(r) > 3) for r in g.get('size') or []]
    if not rows:
        return ''
    P, li, cols, need = 46, '', [], []          # 46 = 영상에서 1m의 크기
    for name, areas, label, ref in rows:
        sides = [math.sqrt(a) * P for a in areas]
        w, h, x, box = sum(sides), max(sides), 0, ''
        for s in sides:
            bx, y = x + s - 14 - 1.4 * P, h - s
            box += (f'<rect class="g-room-chart" x="{x + 3:.0f}" y="{y + 3:.0f}" width="{s - 6:.0f}" height="{s - 6:.0f}" rx="9"/>'
                    f'<rect class="g-bed-chart" x="{bx:.0f}" y="{y + 15:.0f}" width="{1.4 * P:.0f}" height="{2 * P}" rx="7"/>'
                    f'<rect class="g-pillow-chart" x="{bx + 12:.0f}" y="{y + 23:.0f}" width="{1.4 * P - 24:.0f}" height="12" rx="4"/>')
            x += s
        cols.append(f'minmax(0,{w / P:.2f}fr)')
        py = f'{round(sum(areas) / 3.3058, 1):g}평'
        need.append((w / P, sum({'㎡': 16, '.': 4, ' ': 4}.get(c, 8 if c.isdigit() else 13) for c in f'{label} {py}')))
        li += (f'<li{' class="is-ref"' if ref else ""}><svg viewBox="0 0 {w:.0f} {h:.0f}" aria-hidden="true">{box}</svg>'
               f'<div><b>{E(name)}</b><strong class="g-m2-chart">{E(label)}</strong> <span class="seg">{py}</span></div></li>')
    total = sum(math.sqrt(a) for _, m, _, _ in rows for a in m)
    tight = any(m / total * (min(312, total * 22) - 8 * (len(rows) - 1)) < px + 2 for m, px in need)   # 360px에서 한 칸이라도 좁으면 모든 칸의 평을 아랫줄로
    return (f'<p class="g-cap"><span class="seg">같은 비율로 그렸어요.</span> <span class="seg">안의 작은 네모는 폭 1.4m 침대예요</span></p>'
            f'<ul class="g-size{" is-tight" if tight else ""}" style="--s:{total:.2f};grid-template-columns:{" ".join(cols)}">{li}</ul>'
            + (f'<p class="g-cap g-cap--b">{E(g["size_note"])}</p>' if g.get('size_note') else ''))


def _rows(tips):
    return '<ul class="g-tips">' + ''.join(f'<li><b>{E(t[0])}</b><span>{E(t[1])}</span></li>' for t in tips) + '</ul>'


def _fold(title, meta, body, ga, is_open=False):
    return (f'<details class="g-fold"{" open" if is_open else ""}><summary data-ga="{ga}"><h3 class="g-h">{E(title)}</h3>'
            f'<span class="g-n">{E(meta)}</span><span class="g-arrow"></span></summary>{body}</details>')


def section(slug, today=None):
    """상세 '묵기 전에 알아 둘 것'. 정리한 글이 없는 호텔은 ''. 첫 묶음만 펼쳐 두고 나머지는 접는다."""
    g = get(slug)
    if not g:
        return ''
    today, v = today or date.today().isoformat(), video(slug)
    rooms = ''.join(f'<li><span class="g-who">{E(who)}</span><b>{E(room)}</b> <span class="seg">{E(size)}</span>{f'<span class="g-note">{E(note)}</span>' if note else ''}</li>'
                    for who, room, size, note in g['rooms'])
    folds = []
    for stage, tips in g['tips']:
        tips = [t for t in tips if len(t) < 3 or today <= t[2]]   # 날짜가 지난 휴관·정전 안내는 뺀다
        if tips:
            folds.append(_fold(stage, f'{len(tips)}가지', _rows(tips), 'guide_tips', not folds))
    says = ''.join(f'<li><span class="fg-say-t"><span lang="ja">{E(ja)}</span><small>{E(ko)}</small></span>'
                   f'<button type="button" class="btn-gray btn-sm" data-copy="{E(ja)}" aria-label="{E(ko)} 일본어 복사">복사</button></li>' for ja, ko in g['say'])
    if says:
        folds.append(_fold('호텔에서 보여 줄 일본어', f'{len(g["say"])}문장', f'<ul class="fg-say">{says}</ul>', 'guide_say'))
    return f'''<div class="sect guide" id="sec-guide">
            <div class="head"><h2 class="title">묵기 전에 알아 둘 것</h2>
            <div class="desc"><span class="seg">리뷰 {g['read']}건과 호텔 안내를 읽고 정리했어요</span> · <span class="seg">{_dot(data()['checked'])} 확인</span></div></div>
            {_video_html(v) if v else ''}
            <h3 class="g-h">방 고르기</h3>
            {_size(g)}
            <ul class="g-rooms">{rooms}</ul>
            {''.join(folds)}
        </div>'''


# ───────── ② 실전 정보 ─────────
def apply_faq(faq, pid_of):
    """faq(pid → 항목들)의 답·키워드를 호텔 안내로 바로잡는다. 리뷰 근거(e·n·nt)는 그대로. pid_of = 슬러그 → pid. 바꾼 개수를 돌려준다."""
    like, n = {}, 0
    for its in faq.values():
        for it in its:
            like.setdefault(it.get('t'), it)
    for slug, g in data()['hotels'].items():
        pid = pid_of.get(slug)
        if not pid:
            raise SystemExit(f'빌드 중단: scripts/hotel_guides.json의 {slug}가 scripts/slugs.json에 없어요')
        its = faq.setdefault(pid, [])
        for topic, o in (g.get('faq') or {}).items():
            it = next((x for x in its if x.get('t') == topic), None)
            if it is None:
                if topic not in like:
                    raise SystemExit(f'빌드 중단: scripts/hotel_guides.json {slug}의 모르는 실전 정보 토픽 — {topic}')
                it = {'t': topic, 'g': like[topic].get('g'), 'q': like[topic].get('q'), 'e': [], 'n': 0}
                its.append(it)
            it['a'], it['c'] = o['a'], list(o['c'])
            if o.get('src'):
                it['src'] = f'{o["src"]}에서 확인 · {_dot(data()["checked"])}'
            n += 1
    return n


# ───────── ③ 구조화 데이터 ─────────
def video_ld(slug, name, url):
    v = video(slug)
    if not v:
        return None
    m, s = re.fullmatch(r'(\d+)분 (\d+)초', v['len']).groups()
    return {'@context': 'https://schema.org', '@type': 'VideoObject', 'name': v['title'],
            'description': f'{name} 구글 지도 글 리뷰 {get(slug)["read"]}건과 가격을 정리한 영상 — ' + ' · '.join(l for _, l in v.get('ch') or []),
            'thumbnailUrl': [f'https://i.ytimg.com/vi/{v["id"]}/maxresdefault.jpg', f'https://i.ytimg.com/vi/{v["id"]}/sddefault.jpg'],
            'uploadDate': v['date'], 'duration': f'PT{m}M{s}S', 'embedUrl': f'https://www.youtube.com/embed/{v["id"]}', 'url': url}


# ───────── 영상 주소 넣기 ─────────
def set_video(ep, url):
    m = YT_RX.search(url)
    if not m:
        raise SystemExit(f'유튜브 영상 번호를 못 찾았어요 — {url}')
    url = f'https://youtu.be/{m.group(1)}'
    try:   # 비공개·예약 영상이면 여기서 걸린다(공개 전 주소가 사이트에 올라가지 않게)
        urllib.request.urlopen('https://www.youtube.com/oembed?format=json&url=' + urllib.parse.quote(url, safe=''), timeout=20).read()
    except Exception as x:
        raise SystemExit(f'아직 공개되지 않은 영상이거나 주소가 틀렸어요 — {url} ({x})')
    slug = next((s for s, g in data()['hotels'].items() if g['video']['ep'] == ep), None)
    if not slug:
        raise SystemExit(f'{ep}에 맞는 호텔이 scripts/hotel_guides.json에 없어요')
    main = os.path.dirname(subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=HERE, text=True).strip())
    d = glob.glob(os.path.join(main, 'content', 'longform', 'episodes', ep + '_*'))[0]
    read = lambda n: open(os.path.join(d, 'upload', n), encoding='utf-8').read()
    ch = [[t, l.split(':')[0].strip()] for t, l in re.findall(r'^(\d+:\d\d(?::\d\d)?) (.+)$', read('유튜브_설명.txt'), re.M) if _sec(t)]
    mp4 = max(glob.glob(os.path.join(d, 'out', ep + '_v*_bgm.mp4')), key=os.path.getmtime)
    n = round(float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', mp4], text=True)))
    v = {'ep': ep, 'url': url, 'date': date.today().isoformat(), 'len': f'{n // 60}분 {n % 60}초', 'title': read('유튜브_제목.txt').splitlines()[0].strip(), 'ch': ch}
    t = open(PATH, encoding='utf-8').read()
    t, k = re.subn(r'"video": \{"ep": "%s".*?\}(?=,\n   "rooms")' % ep, lambda _: '"video": ' + json.dumps(v, ensure_ascii=False), t, flags=re.S)
    assert k == 1, k
    json.loads(t)
    with open(PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write(t)
    print(f'{slug}: {v["title"]} · {v["len"]} · 장면 {len(ch)}개. 이제 빌드하고 배포하면 상세에 나와요.')


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == '--video':
        set_video(sys.argv[2], sys.argv[3])
    else:
        print(__doc__)
