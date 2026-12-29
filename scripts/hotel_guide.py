"""호텔 편 영상에서 정리한 내용을 상세에 넣는다 (2026-12-25). 글 정본 = scripts/hotel_guides.json, generate.py가 import한다.
① '묵기 전에 알아 둘 것' 섹션(영상 · 방 고르기와 넓이 그림 · 때별 할 일 · 일본어 문장)  ② 맨 위 사진에 손님 사진 더하기
③ 실전 정보 답을 호텔 안내로 바로잡기  ④ 영상 구조화 데이터. 실망 확률·가격은 여기서 만들지 않는다(사이트 값이 매주 바뀐다).

호텔 편 영상을 하나 만들 때마다 이 순서로 그 호텔 상세가 채워진다(다른 호텔도 같은 형식):
  1. python scripts/hotel_guide.py --new E36 <슬러그>      빈 칸이 있는 틀을 hotel_guides.json 끝에 넣는다("draft": true인 동안은 사이트에 안 나옴)
  2. python scripts/hotel_guide.py --sheet E36            영상 만들며 모은 손님 사진을 파일 이름과 함께 한 장에 모아 보여 준다 → 골라서 photos·top에 적는다
  3. python scripts/hotel_guide.py --photos E36           고른 사진을 줄여(위치 정보 등 삭제) R2에 올리고 주소를 hotel_photos.json에 적는다
  4. python scripts/hotel_guide.py --check                호텔마다 무엇이 비었는지 표로 본다 → "draft" 줄을 지우고 빌드·배포
  5. 유튜브에 공개한 뒤 python scripts/hotel_guide.py --video E36 https://youtu.be/…   공개된 영상인지 확인하고 제목·길이·장면 시각을 업로드 문구에서 읽어 적는다"""
import glob, hashlib, html, io, json, math, os, re, subprocess, sys, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date

HERE = os.path.dirname(os.path.abspath(__file__))
PATH = os.path.join(HERE, 'hotel_guides.json')
PHOTO_PATH = os.path.join(HERE, 'hotel_photos.json')   # 올린 사진 주소·크기(--photos가 적는다, 손으로 고치지 않는다)
R2_PUB = 'https://pub-33003031288947c5a134ef8d12819213.r2.dev'
E = lambda s: html.escape(str(s), quote=True)
YT_RX = re.compile(r'(?:youtu\.be/|[?&]v=|/embed/|/live/)([\w-]{11})(?![\w-])')
SEP = '<span class="dsep"> · </span>'
_DATA = _PHOTOS = None


def data():
    global _DATA
    if _DATA is None:
        with open(PATH, encoding='utf-8') as f:
            _DATA = json.load(f)
    return _DATA


def _dot(d):
    return d.replace('-', '.')


def get(slug):
    g = data()['hotels'].get(slug)
    return None if g and g.get('draft') else g


def _uploaded():
    global _PHOTOS
    if _PHOTOS is None:
        _PHOTOS = {}
        if os.path.exists(PHOTO_PATH):
            with open(PHOTO_PATH, encoding='utf-8') as f:
                _PHOTOS = json.load(f)
    return _PHOTOS


# ───────── 사진(한 번 적어 맨 위 사진·방 고르기·할 일 세 곳에서 같이 쓴다) ─────────
def _pic(slug, pid, google):
    """photos의 사진 하나 → {u 큰 사진, s 작은 사진, w, h, cap 설명, by 출처}. google = 원래 있던 구글 지도 사진 주소들."""
    g, stop = get(slug), lambda m: SystemExit(f'빌드 중단: scripts/hotel_guides.json {slug} 사진 "{pid}" — {m}')
    if pid not in (g.get('photos') or {}):
        raise stop('photos에 없어요')
    src, cap = g['photos'][pid]
    if isinstance(src, int):
        if src >= len(google):
            raise stop(f'구글 지도 사진 {src}번이 없어요(지금 {len(google)}장)')
        return {'u': google[src], 's': google[src][:-5] + '_s.webp', 'w': 480, 'h': 360, 'cap': cap, 'by': '구글 지도 사진'}
    up = (_uploaded().get(slug) or {}).get(pid)
    if not up or up['src'] != src:
        raise stop(f'아직 안 올렸어요. python scripts/hotel_guide.py --photos {g["video"]["ep"]}')
    return {'u': f'{R2_PUB}/{up["key"]}.webp', 's': f'{R2_PUB}/{up["key"]}_s.webp', 'w': up['w'], 'h': up['h'], 'cap': cap, 'by': f'구글 지도 리뷰 · {_dot(src[:10])}'}


def gallery(slug, google):
    """상세 맨 위 사진 차례. top = [숫자(원래 있던 구글 지도 사진 번호) 또는 사진 이름, …]. 정리한 글이나 top이 없으면 None(구글 지도 사진 그대로)."""
    g = get(slug)
    if not g or not g.get('top'):
        return None
    return [_pic(slug, x, google) if isinstance(x, str) else {'u': google[x], 'cap': '', 'by': '구글 지도 사진'} for x in g['top'] if isinstance(x, str) or x < len(google)]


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


def notice_html(rows, today=None):
    today = today or date.today().isoformat()
    return ''.join(f'<p class="is-note">{E(n)}</p>' for n, until in rows or [] if today <= until)


def notice(slug, today=None):
    """첫 화면 요약 행 아래 한 줄씩(전관 공사·휴관처럼 숫자를 읽기 전에 알아야 할 것). notice = [[글, 이날까지], …]."""
    return notice_html((get(slug) or {}).get('notice'), today)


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


def _split(row, n):
    """줄 끝의 '#사진 이름'을 떼어 (앞 칸들, 사진 이름 또는 None). 앞 칸이 n개보다 적으면 빈 칸으로 채운다."""
    ref = next((x[1:] for x in row[1:] if x.startswith('#')), None)
    row = [x for x in row if not x.startswith('#')]
    return row + [''] * (n - len(row)), ref


def _js(x):
    return json.dumps(x, ensure_ascii=False).replace('</', '<\\/')


def _fold(title, meta, body, ga, is_open=False):
    return (f'<details class="g-fold"{" open" if is_open else ""}><summary data-ga="{ga}"><h3 class="g-h">{E(title)}</h3>'
            f'<span class="g-n">{E(meta)}</span><span class="g-arrow"></span></summary>{body}</details>')


def section(slug, name='', google=(), today=None):
    """상세 '묵기 전에 알아 둘 것'. 정리한 글이 없는 호텔은 ''. 첫 묶음만 펼쳐 두고 나머지는 접는다.
    사진은 글 오른쪽에 작게 붙고, 누르면 이 섹션의 사진들만 크게 넘겨 본다(js/lightbox.js, CF_GPH)."""
    g = get(slug)
    if not g:
        return ''
    today, v, pics = today or date.today().isoformat(), video(slug), []

    def row(text, ref):
        if not ref:
            return f'<li>{text}</li>'
        p = _pic(slug, ref, google)
        pics.append(p)
        return (f'<li class="has-ph"><div class="g-tx">{text}</div><button type="button" class="g-ph" data-ph="{len(pics) - 1}" data-ga="guide_photo" aria-label="{E(p["cap"])} 사진 크게 보기">'
                f'<img src="{E(p["s"])}" width="{p["w"]}" height="{p["h"]}" alt="{E(name)} {E(p["cap"])}" loading="lazy" decoding="async"></button></li>')

    rooms = ''
    for r in g['rooms']:
        (who, room, size, note), ref = _split(r, 4)
        rooms += row(f'<span class="g-who">{E(who)}</span><b>{E(room)}</b> <span class="seg">{E(size)}</span>{f'<span class="g-note">{E(note)}</span>' if note else ""}', ref)
    folds = []
    for stage, tips in g['tips']:
        tips = [_split(t, 3) for t in tips]
        tips = [x for x in tips if not x[0][2] or today <= x[0][2]]   # 날짜가 지난 휴관·정전 안내는 뺀다
        if tips:
            body = ''.join(row(f'<b>{E(t[0])}</b><span>{E(t[1])}</span>', ref) for t, ref in tips)
            folds.append(_fold(stage, f'{len(tips)}가지', f'<ul class="g-tips">{body}</ul>', 'guide_tips', not folds))
    says = ''.join(f'<li><span class="fg-say-t"><span lang="ja">{E(ja)}</span><small>{E(ko)}</small></span>'
                   f'<button type="button" class="btn-gray btn-sm" data-copy="{E(ja)}" aria-label="{E(ko)} 일본어 복사">복사</button></li>' for ja, ko in g['say'])
    if says:
        folds.append(_fold('호텔에서 보여 줄 일본어', f'{len(g["say"])}문장', f'<ul class="fg-say">{says}</ul>', 'guide_say'))
    return f'''<div class="sect guide" id="sec-guide">
            <div class="head"><h2 class="title">묵기 전에 알아 둘 것</h2>
            <div class="desc"><span class="seg">리뷰 {g['read']}건과 호텔 안내를 읽고 정리했어요</span> · <span class="seg">{_dot(g.get('checked') or data()['checked'])} 확인</span></div></div>
            {_video_html(v) if v else ''}
            <h3 class="g-h">방 고르기</h3>
            {_size(g)}
            <ul class="g-rooms">{rooms}</ul>
            {''.join(folds)}
            {'<p class="g-by">사진은 묵은 분들이 구글 지도에 올린 거예요. 같은 이름의 방도 조금씩 다를 수 있어요.</p>' if pics else ''}
            <script>window.CF_GPH={_js([[p['u'], p['cap'], p['by']] for p in pics])};</script>
        </div>'''


# ───────── ③ 실전 정보 ─────────
def apply_faq(faq, pid_of, src=None):
    """faq(pid → 항목들)의 답·키워드를 호텔 안내로 바로잡는다. 리뷰 근거(e·n·nt)는 그대로. pid_of = 슬러그 → pid. 바꾼 개수를 돌려준다.
    src = 같은 모양의 다른 자료(scripts/hotel_facts.json). 없으면 hotel_guides.json."""
    src = src or data()
    like, n = {}, 0
    for its in faq.values():
        for it in its:
            like.setdefault(it.get('t'), it)
    for slug, g in src['hotels'].items():
        if g.get('draft'):
            continue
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
                it['src'] = f'{o["src"]}에서 확인 · {_dot(g.get("checked") or src["checked"])}'
            n += 1
    return n


# ───────── ④ 구조화 데이터 ─────────
def video_ld(slug, name, url):
    v = video(slug)
    if not v:
        return None
    m, s = re.fullmatch(r'(\d+)분 (\d+)초', v['len']).groups()
    return {'@context': 'https://schema.org', '@type': 'VideoObject', 'name': v['title'],
            'description': f'{name} 구글 지도 글 리뷰 {get(slug)["read"]}건과 가격을 정리한 영상 — ' + ' · '.join(l for _, l in v.get('ch') or []),
            'thumbnailUrl': [f'https://i.ytimg.com/vi/{v["id"]}/maxresdefault.jpg', f'https://i.ytimg.com/vi/{v["id"]}/sddefault.jpg'],
            'uploadDate': v['date'], 'duration': f'PT{m}M{s}S', 'embedUrl': f'https://www.youtube.com/embed/{v["id"]}', 'url': url}


# ───────── 도구: 새 호텔 틀 · 사진 고르기 · 사진 올리기 · 빈 칸 보기 ─────────
def _main():
    """영상 폴더와 비밀 키가 있는 원래 폴더(worktree에서 돌려도 같은 곳)."""
    return os.path.dirname(subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'], cwd=HERE, text=True).strip())


def _episode(ep):
    d = glob.glob(os.path.join(_main(), 'content', 'longform', 'episodes', ep + '_*'))
    if not d:
        raise SystemExit(f'{ep} 영상 폴더가 없어요')
    return d[0]


def _slug(ep):
    slug = next((s for s, g in data()['hotels'].items() if ep in (g['video']['ep'], s)), None)
    if not slug:
        raise SystemExit(f'{ep}에 맞는 호텔이 scripts/hotel_guides.json에 없어요')
    return slug


def _sources(ep, extra=''):
    """손님 사진 파일들: 이름이 '날짜_리뷰 번호_순서'인 것만(합성한 그림·호텔 홈페이지 사진은 이름이 달라 안 걸린다)."""
    out = {}
    for d in [os.path.join(_episode(ep), 'assets')] + ([extra] if extra else []):
        for f in sorted(glob.glob(os.path.join(d, '**', '*.*'), recursive=True)):
            stem, x = os.path.splitext(os.path.basename(f))
            if re.fullmatch(r'20\d\d-\d\d-\d\d_[\w-]+_\d+', stem) and x.lower() in ('.jpg', '.jpeg', '.png', '.webp'):
                out.setdefault(stem, f)
    return out


def new_hotel(ep, slug):
    with open(os.path.join(HERE, 'slugs.json'), encoding='utf-8') as f:
        if slug not in json.load(f).values():
            raise SystemExit(f'{slug}는 scripts/slugs.json에 없는 주소예요')
    if slug in data()['hotels']:
        raise SystemExit(f'{slug}는 이미 있어요')
    t = open(PATH, encoding='utf-8').read().rstrip()
    assert t.endswith('}\n }\n}'), '파일 끝 모양이 달라요'
    t = t[:-len('\n }\n}')] + f""",
  "{slug}": {{
   "draft": true,
   "checked": "{date.today().isoformat()}",
   "read": 0,
   "video": {{"ep": "{ep}", "url": ""}},
   "rooms": [
    ["둘", "방 이름", "00㎡ (약 0평)", "덧붙임", "#room"]
   ],
   "size": [["방 이름", 20]],
   "tips": [
    ["예약할 때", [
     ["할 일을 '~하세요'로", "이유 한두 문장."]
    ]],
    ["도착하는 날", [
     ["할 일", "이유."]
    ]],
    ["묵는 동안", [
     ["할 일", "이유."]
    ]]
   ],
   "photos": {{
    "room": ["2026-01-01_리뷰번호_0", "방 이름"]
   }},
   "top": [0, "room", 1, 2],
   "say": [
    ["日本語の文章", "한국어 뜻"]
   ],
   "faq": {{}}
  }}
 }}
}}
"""
    json.loads(t)
    with open(PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write(t)
    print(f'{slug} 틀을 넣었어요. 다음: python scripts/hotel_guide.py --sheet {ep}')


def sheet(ep, extra=''):
    from PIL import Image, ImageDraw, ImageOps
    src, W, C, N = _sources(ep, extra), 300, 8, 40
    names, out = sorted(src, reverse=True), os.path.join(_episode(ep), 'out')
    os.makedirs(out, exist_ok=True)
    for s in range(0, len(names), N):
        part = names[s:s + N]
        im = Image.new('RGB', (W * C, (W + 24) * math.ceil(len(part) / C)), 'white')
        d = ImageDraw.Draw(im)
        for k, n in enumerate(part):
            a = ImageOps.contain(ImageOps.exif_transpose(Image.open(src[n])).convert('RGB'), (W - 6, W - 6))
            im.paste(a, (k % C * W + 3, k // C * (W + 24) + 3))
            d.text((k % C * W + 4, k // C * (W + 24) + W), n, fill='black')
        f = os.path.join(out, f'_photos_{s // N}.jpg')
        im.save(f, quality=82)
        print(f, len(part))
    print('얼굴·아이가 나온 사진, 이름이 보이는 사진, 호텔 밖 음식 사진은 고르지 않는다. 방 이름은 그 리뷰에 적힌 말로 확인한다.')


def upload_photos(ep, extra=''):
    """긴 변 960(q75)·480(_s, q72) webp로 다시 저장해(촬영 위치 등은 지워짐) R2 guide/{슬러그}/ 아래에 올린다. 이름에 내용 해시가 붙어 이미 있는 파일을 덮어쓰지 않는다."""
    import boto3
    from PIL import Image, ImageOps
    slug, env = _slug(ep), {}
    g, up = data()['hotels'][slug], _uploaded()
    with open(os.path.join(_main(), '.env'), encoding='utf-8') as f:
        for line in f:
            k, _, v = line.strip().partition('=')
            env[k] = v.strip().strip('"\'')
    s3 = boto3.client('s3', endpoint_url=env['R2_S3_ENDPOINT'], aws_access_key_id=env['R2_ACCESS_KEY_ID'], aws_secret_access_key=env['R2_SECRET_ACCESS_KEY'], region_name='auto')
    src, old = _sources(g['video']['ep'], extra), up.get(slug) or {}
    want = {pid: stem for pid, (stem, _) in (g.get('photos') or {}).items() if isinstance(stem, str)}
    lost = [f'{pid} {stem}' for pid, stem in want.items() if old.get(pid, {}).get('src') != stem and stem not in src]
    if lost:
        raise SystemExit(f'{slug}: 사진 파일을 못 찾았어요 — ' + ', '.join(lost))

    def put(item):
        pid, stem = item
        if old.get(pid, {}).get('src') == stem:
            return pid, old[pid], 0
        im = ImageOps.exif_transpose(Image.open(src[stem])).convert('RGB')

        def enc(side, q):
            a = im.copy()
            a.thumbnail((side, side), Image.LANCZOS)
            b = io.BytesIO()
            a.save(b, 'WEBP', quality=q, method=6)
            return b.getvalue(), a.size
        big, _ = enc(960, 75)
        for q in (65, 55):   # 상세 사진은 장당 160KB 안(pipeline/images.py와 같은 기준)
            if len(big) > 160 * 1024:
                big, _ = enc(960, q)
        small, (w, h) = enc(480, 72)
        key = f'guide/{slug}/{pid}-{hashlib.sha1(big).hexdigest()[:8]}'
        for k, b in ((key + '.webp', big), (key + '_s.webp', small)):
            s3.put_object(Bucket=env['R2_BUCKET'], Key=k, Body=b, ContentType='image/webp', CacheControl='public,max-age=31536000')
        return pid, {'src': stem, 'key': key, 'w': w, 'h': h}, 1

    with ThreadPoolExecutor(5) as ex:
        done = list(ex.map(put, want.items()))
    up[slug] = {pid: v for pid, v, _ in done}
    _save_photos(up)
    print(f'{slug}: 새로 올린 사진 {sum(n for *_, n in done)}장, 모두 {len(done)}장')


def _save_photos(up):
    body = ',\n'.join(f' {json.dumps(s)}: {{\n' + ',\n'.join(f'  {json.dumps(k)}: {json.dumps(v)}' for k, v in p.items()) + '\n }' for s, p in sorted(up.items()) if p)
    with open(PHOTO_PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write('{\n' + body + '\n}\n')


def check():
    """호텔마다 채운 것과 빈 것. '방'·'할 일'은 사진이 붙은 줄 수 / 전체 줄 수."""
    print('편   맨 위 사진  방 사진  할 일 사진  넓이 그림  영상  확인한 날     호텔')
    for s, g in data()['hotels'].items():
        n = lambda rows: f'{sum(any(x.startswith("#") for x in r[1:]) for r in rows)}/{len(rows)}'
        miss = [k for k, (v, _) in (g.get('photos') or {}).items() if isinstance(v, str) and (_uploaded().get(s) or {}).get(k, {}).get('src') != v]
        print(f"{g['video']['ep']:<5}{len(g.get('top') or []):>6}장{n(g['rooms']):>10}{n([t for _, ts in g['tips'] for t in ts]):>10}{'있음' if g.get('size') else '없음':>10}"
              f"{'있음' if g['video'].get('url') else '없음':>6}  {g.get('checked') or data()['checked']}  {s}{' (작성 중)' if g.get('draft') else ''}{' · 안 올린 사진: ' + ', '.join(miss) if miss else ''}")


def _length(url, ep, d):
    """영상 길이(초). 공개된 유튜브 화면 → 영상 폴더의 완성본 → 이미 적어 둔 값 차례(공개된 편의 완성본은 SSD로 옮겨져 폴더에 없을 수 있다)."""
    try:
        q = urllib.request.Request(url.replace('youtu.be/', 'www.youtube.com/watch?v='), headers={'User-Agent': 'Mozilla/5.0', 'Accept-Language': 'ko'})
        m = re.search(r'"lengthSeconds":"(\d+)"', urllib.request.urlopen(q, timeout=20).read().decode('utf-8', 'replace'))
        if m:
            return int(m.group(1))
    except OSError:
        pass
    mp4 = sorted(glob.glob(os.path.join(d, 'out', ep + '_v*_bgm.mp4')), key=os.path.getmtime)
    if mp4:
        return round(float(subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', mp4[-1]], text=True)))
    v = data()['hotels'][_slug(ep)]['video']
    if v.get('url') == url and v.get('len'):
        return _sec(':'.join(re.findall(r'\d+', v['len'])))
    raise SystemExit(f'{ep}: 영상 길이를 못 읽었어요(유튜브 화면·영상 폴더 모두). 잠시 뒤 다시 돌려 주세요')


def set_video(ep, url):
    m = YT_RX.search(url)
    if not m:
        raise SystemExit(f'유튜브 영상 번호를 못 찾았어요 — {url}')
    url = f'https://youtu.be/{m.group(1)}'
    try:   # 비공개·예약 영상이면 여기서 걸린다(공개 전 주소가 사이트에 올라가지 않게)
        urllib.request.urlopen('https://www.youtube.com/oembed?format=json&url=' + urllib.parse.quote(url, safe=''), timeout=20).read()
    except Exception as x:
        raise SystemExit(f'아직 공개되지 않은 영상이거나 주소가 틀렸어요 — {url} ({x})')
    slug, d = _slug(ep), _episode(ep)
    read = lambda n: open(os.path.join(d, 'upload', n), encoding='utf-8').read()
    ch = [[t, l.split(':')[0].strip()] for t, l in re.findall(r'^(\d+:\d\d(?::\d\d)?) (.+)$', read('유튜브_설명.txt'), re.M) if _sec(t)]
    n = _length(url, ep, d)
    v = {'ep': ep, 'url': url, 'date': date.today().isoformat(), 'len': f'{n // 60}분 {n % 60}초', 'title': read('유튜브_제목.txt').splitlines()[0].strip(), 'ch': ch}
    t = open(PATH, encoding='utf-8').read()
    want, head = json.loads(t), '"video": {"ep": "%s"' % ep   # 다음 줄이 rooms가 아닐 수 있다(휴관·공사 안내 notice). 이 칸만 정확히 바꾼다
    assert t.count(head) == 1, t.count(head)
    i = t.index(head) + len('"video": ')
    t = t[:i] + json.dumps(v, ensure_ascii=False) + t[json.JSONDecoder().raw_decode(t, i)[1]:]
    want['hotels'][slug]['video'] = v
    assert json.loads(t) == want, '다른 호텔 글이 바뀌었어요'
    with open(PATH, 'w', encoding='utf-8', newline='\n') as f:
        f.write(t)
    print(f'{slug}: {v["title"]} · {v["len"]} · 장면 {len(ch)}개. 이제 빌드하고 배포하면 상세에 나와요.')


if __name__ == '__main__':
    cmd, arg = (sys.argv[1:2] or [''])[0], sys.argv[2:]
    run = {'--video': (set_video, 2, 2), '--new': (new_hotel, 2, 2), '--sheet': (sheet, 1, 2), '--photos': (upload_photos, 1, 2), '--check': (check, 0, 0)}.get(cmd)
    if run and run[1] <= len(arg) <= run[2]:
        run[0](*arg)
    else:
        print(__doc__)
