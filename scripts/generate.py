# -*- coding: utf-8 -*-
"""캐치플로 정적 사이트 생성기 — data-src/*.json → docs/
사용: python scripts/generate.py
"""
import json, os, shutil, sys, html, re, time, math, statistics, unicodedata
from collections import defaultdict, Counter
from datetime import date, timedelta
from urllib.parse import quote as urlquote

BUILD = str(int(time.time()))  # 데이터 파일(data/*.js) 캐시버스터 — 매 빌드 바뀜
_VC = {}
def V(rel):
    """정적 자산(css·js·img) 버전 = 파일 내용 md5 앞 10자. 배포해도 안 바뀐 파일은 같은 URL → 엣지·브라우저 캐시 유지(2026-10-21).
       img/hotels/*는 원본이 assets/hotels/*. css/site.css(번들)는 main()이 만든 뒤 _VC에 넣는다. 파일이 없으면 BUILD."""
    if rel in _VC: return _VC[rel]
    import hashlib
    src = os.path.join(ROOT, 'assets', rel[4:]) if rel.startswith('img/hotels/') else os.path.join(ROOT, rel)
    try:
        v = hashlib.md5(open(src, 'rb').read()).hexdigest()[:10]
    except OSError:
        v = BUILD
    _VC[rel] = v
    return v

CAROUSEL_EAGER = 3   # 캐러셀 줄당 src를 바로 주는 카드 수(360px에서 2장 + 셋째 일부가 보임, PC 600px 칼럼도 252px 카드 2.4장). 나머지는 data-src → js/common.js가 채움(2026-10-21 PSI: loading=lazy로도 숨은 슬라이드 34장 483KB가 LCP 전에 요청됐다)
BLANK_GIF = 'data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw=='   # 1×1 투명(히어로 수달·data-src 자리)

def thumb(url):
    """R2 갤러리 원본(hotels/{pid}/{n}.webp, 긴 변 960·최대 160KB) → 카드용 썸네일(_s.webp, 긴 변 480·pipeline/images.py가 항상 같이 올림).
       카드·목록·비교·지도 팝업은 썸네일, 상세 갤러리·OG는 원본(2026-10-21 속도: 홈 호텔 사진 1.8MB → 약 0.5MB)."""
    if url and 'r2.dev/hotels/' in url and url.endswith('.webp') and not url.endswith('_s.webp'):
        return url[:-5] + '_s.webp'
    return url

sys.path.insert(0, os.path.dirname(__file__))
import og_card   # 공유 미리보기 카드(og:image) — scripts/og_card.py
import hotel_facts    # 호텔 안내로 확인해 바로잡는 이름·역·실전 정보·번역·휴관 공지 — 글 scripts/hotel_facts.json
import hotel_guide    # 호텔 편 영상에서 정리한 내용(상세 '묵기 전에 알아 둘 것'·실전 정보 바로잡기·영상) — 글 scripts/hotel_guides.json
import family_guide   # 아이 동반 안내·맨 위 영상 카드 — 글 scripts/family_picks.json · 영상 scripts/videos.json
from scoring import compute, CATS as ALL_CATS, SCORED_CATS, CHIP_ONLY_CATS, SUBS, SUB_KEYWORDS, RARE_SUBS, MIN_REVIEWS, RANK_MIN, rec_scores, bayes_rating, SAFE_MULT, DANGER_MULT
# 분류 v5: 점수로 보여주는 대분류(6)만 CATS로 쓴다. 칩 전용 대분류(안전)는 위험 칩·별도 펼침 항목으로만 표시
CATS = SCORED_CATS
CAT_INDEX = {c: i for i, c in enumerate(ALL_CATS)}   # 펼침 항목 id="risk-{i}" — 점수 대분류는 CATS.index와 같고 안전이 마지막

# ── 카테고리 표시명 (TAXONOMY v4: 명칭이 이미 중립적이라 순화층 불요). cat_ko는 identity로 유지해 호출부 보존. ──
def cat_ko(c): return c
# P1 한눈에 보기 문장 재료: 소분류 → 고객 언어 명사구 (SUBS 21개와 키 동일해야 함 — scoring.py SUBS 변경 시 동기화)
SUB_PHRASE = {
    '벌레': '벌레', '곰팡이': '곰팡이', '머리카락·얼룩': '머리카락·얼룩', '청소 안 됨': '청소 상태',
    '담배 냄새': '담배 냄새', '악취': '방 냄새',
    '실내 소음': '옆방·복도 소음', '바깥 소음': '도로·유흥가 소음',
    '좁은 방': '좁은 객실', '침대·베개': '침대·베개', '낡음·고장': '낡은 시설·고장', '실내 온도': '실내 온도',
    '온수·수압': '온수·수압', '와이파이·TV': '와이파이·TV',
    '불친절': '직원 응대', '대기·지연': '체크인·요청 대기', '대응 미흡': '문제 발생 시 대처',
    '역 거리': '역까지 거리', '주변 편의': '주변 편의시설', '동네 분위기': '밤길·동네 분위기',
    '객실 보안': '보안·안전사고',   # 무단 입실·잠금에 더해 대욕장·욕조 부상도 이 소분류(prompt_v5) — 화면 이름을 내용에 맞춤(2026-10-10)
}
assert set(SUB_PHRASE) == {s for v in SUBS.values() for s in v}, 'SUB_PHRASE ↔ scoring.SUBS 불일치'
# P3 누구와 가세요(1단계): 일행 구성별로 관련 깊은 소분류·FAQ 토픽만 모아 보여줌. 구성별 실망 확률은 동행 추출(파이프라인) 후.
# FEEDBACK-2610 §11 개정: 혼자=객실 보안(밤길과 함께 1인의 핵심), 커플=침대·베개, 친구=온수·수압. 동행 허브(best/solo·couple·group)도 이 소분류를 쓴다.
WHO_GROUPS = [
    ('solo', '혼자', ['객실 보안', '동네 분위기', '역 거리'], ['luggage', 'access']),
    ('two', '2인·커플', ['좁은 방', '침대·베개', '실내 소음'], ['beds']),
    ('group', '친구 3인 이상', ['좁은 방', '침대·베개', '온수·수압'], ['beds', 'luggage']),     # 친구: 침대 구성·짐 보관(§11)
    ('kids', '아이 동반', ['머리카락·얼룩', '벌레', '좁은 방'], ['family', 'beds', 'breakfast']),   # 아이: 조식 추가(§11)
]
WHO_FAQ_LABEL = {'luggage': '짐 보관', 'access': '역까지', 'beds': '침대 구성', 'family': '아이 동반', 'breakfast': '조식'}
SUB_CAT = {s: c for c, v in SUBS.items() for s in v}

# 카테고리 결론 라벨 (UI-STANDARDS §13): 위험도 숫자 대신 "평균보다 적은지 많은지"를 먼저 말한다.
# 위험도 = 50·비율(비율≤1) / 50+25·(비율-1) → 비율로 되돌려 사람 말로. 밴드는 grade_band와 동일(양호<45·주의<70·위험).
def cat_ratio(score):
    return score / 50 if score <= 50 else 1 + (score - 50) / 25

def cat_verdict(score):
    """(짧은 라벨, 문장, 밴드). 예) 32 → ('적은 편', '평균보다 적어요', 'safe')."""
    if score < 25: return '거의 없음', '불만이 거의 없어요', 'safe'
    if score < 45: return '적은 편', '평균보다 적어요', 'safe'
    if score < 55: return '평균 수준', '평균과 비슷해요', 'warning'
    if score < 70: return '많은 편', '평균보다 많아요', 'warning'
    return '많음', '평균보다 훨씬 많아요', 'danger'

def ratio_text(score):
    """후쿠오카 평균 대비 한 줄: '평균보다 36% 적어요' · '평균과 비슷해요' · '평균의 1.8배'.
    경계는 cat_verdict와 같다(45·55) — 예전엔 비율 기준(0.95·1.05)이라 '1.2배'인데 '평균 수준'처럼 어긋났다."""
    r = cat_ratio(score)
    if score < 45: return f'평균보다 {round((1 - r) * 100)}% 적어요'
    if score < 55: return '평균과 비슷해요'
    return f'평균의 {max(r, 1.2):.1f}배'

def ratio_html(score):
    """ratio_text의 HTML판 — 핵심 수치('36% 적어요'·'1.1배'·'비슷해요')만 굵게."""
    m = re.match(r'(평균보다 |평균의 |평균과 )(.+)$', ratio_text(score))
    return f'{m.group(1)}<b>{m.group(2)}</b>' if m else ratio_text(score)

def rank_text(pctl_worse):
    """도시 내 위치를 넉넉한 구간 문장으로 (pctl_worse = 위험도가 이 호텔 이상인 호텔 비율%, 리뷰 100개 이상 호텔끼리).
    정밀 백분위('78%보다 많아요')는 순위 오차가 커서 쓰지 않는다(2026-10 표본 공정성). None(리뷰 적음) → 빈 문자열."""
    if pctl_worse is None: return ''
    if pctl_worse >= 90: return f'{CITY["ko"]}에서 가장 적은 편'
    if pctl_worse >= 75: return f'{CITY["ko"]} 호텔 중 적은 편'
    if pctl_worse > 25: return f'{CITY["ko"]} 호텔 중 중간쯤'
    if pctl_worse > 10: return f'{CITY["ko"]} 호텔 중 많은 편'
    return f'{CITY["ko"]}에서 가장 많은 편'
def _contact_email():
    """정정·이의제기 창구 이메일(LEGAL-SOFTEN §2-a) = 사용자 환경 변수 CF_CONTACT_EMAIL (2026-12-25 코드에서 뺌, 값은 운영자가 직접 넣는다).
       창을 새로 열지 않아도 되게, 지금 프로세스에 없으면 Windows 사용자 환경 변수를 바로 읽는다. 없으면 docs/를 건드리기 전에 멈춘다."""
    v = os.environ.get('CF_CONTACT_EMAIL', '')
    if not v and sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k: v = winreg.QueryValueEx(k, 'CF_CONTACT_EMAIL')[0]
        except OSError: pass
    v = v.strip()
    if not re.fullmatch(r'[\w.+-]+@[\w-]+(\.[\w-]+)+', v):
        raise SystemExit('빌드 중단: 환경 변수 CF_CONTACT_EMAIL(사이트 문의 이메일)이 없거나 이메일 모양이 아니에요 — 넣는 법은 CLAUDE.md 배포 줄')
    return v
CONTACT_EMAIL = _contact_email()
# ── 구조화 데이터 공용 (SEO-GOOGLE-DESIGN §3-4): 운영 주체·사이트 @id, 호텔별 갱신일 ──
SOCIAL_LINKS = ['https://www.youtube.com/channel/UCoySmjKYzKxd_CjExL_asYw', 'https://www.instagram.com/catchflaw.ai/',
                'https://www.threads.com/@catchflaw.ai']   # 공식 채널(2026-11-05 사용자 확정) — Organization.sameAs
LASTMOD = {}   # pid → 사이트맵 lastmod(가장 최근 리뷰일) — main()이 hotel_lastmod()로 채움, 상세 WebPage.dateModified와 같은 값

def mask_name(s):
    """리뷰어 실명 마스킹 (LEGAL-SOFTEN §3): 첫 글자 + '**'. 빈값은 '투숙객'."""
    s = str(s or '').strip()
    return (s[0] + '**') if s else '투숙객'

# 클라이언트 JS 표시용 매핑 주입값 (내부키 → 표시명). head()에서 window.CAT_KO 로 주입.
CAT_KO_JSON = json.dumps({c: cat_ko(c) for c in ALL_CATS}, ensure_ascii=False)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, 'data-src')
OUT = os.path.join(ROOT, 'docs')

# ───────────────────────── 도시 설정 (변수화 — 신규 도시는 여기만 추가) ─────────────────────────
CITY = {'code': 'fukuoka', 'ko': '후쿠오카', 'en': 'Fukuoka', 'data_asof': '2026년 3월', 'asof': None, 'crit': 0.0}
# ── 추천순·수요 신호 (2026-10, RECOMMEND-PRICE-DESIGN §4 / HOME-CONCEPT-DESIGN) — main()에서 채움 ──
REC = {}      # pid → rec_score(0~1, scoring.rec_scores). 정렬 전용, 화면에 숫자로 노출 금지
KRN = {}      # pid → 최근 1년 한국인 리뷰 수 (kr_stats 1y kr_n) = 수요 신호
KRR = {}      # pid → 최근 1년 한국인 비율(%) = 한국인 리뷰 ÷ 글 리뷰. 한국인 리뷰 10건 이상일 때만 (표시용)
SV = {}       # pid → 네이버 월간 검색량(PC+모바일, 별칭 합산) = 인지도 신호. pipeline/kw_volume.py → data-src/search_volume.json.
              #       추천 순위엔 쓰지 않는다(알아보는 정도 ≠ 만족). 많이 찾는 호텔 칩·비교 쌍·사이트맵 우선순위에만
PAIRS = []    # [(pid_a, pid_b)] 카페에서 자주 같이 비교되는 쌍 (scripts/compare_pairs.json)
REC_SORT_DESC = '실망 확률이 낮고, 한국인 리뷰가 많고, 구글 평점이 높은 순'   # '추천순' 툴팁·설명 정본

# ── SEO 기반 상수 ──
BASE = 'https://catchflaw.com'   # canonical 기준 도메인 (apex). www/pages.dev 금지.
DEFAULT_OG = f'{BASE}/img/home_bg_pc.jpg'   # 대표 이미지 없는 페이지용 기본 OG (1600×900 — SEO-GOOGLE §3-5)
# 공유 아이콘(상세 헤더 원 버튼·'누구와 가세요' 끝 '같이 갈 사람에게 보내기' 공용)
SHARE_SVG = ('<svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 15V4m0 0L8.5 7.5M12 4l3.5 3.5M7 11H6a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-6a2 2 0 0 0-2-2h-1" '
             'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg>')
# 검색엔진 소유확인 메타 (전 페이지 head 공통 삽입). 구글은 Cloudflare DNS로 자동확인됨 → 태그 불요.
VERIFY_META = '<meta name="naver-site-verification" content="9b59c2e0175c1673a6091cbb5627e67a25b136e5" />'

R2_PUB = 'https://pub-33003031288947c5a134ef8d12819213.r2.dev'  # 폴백: 현행 R2 공개 버킷(리뷰 전체 JSON fetch 베이스)
def _load_asof():
    """data-src/meta.json(export_pg 생성)의 기준일로 data_asof 갱신 — 하드코딩 제거. 없으면 기존값.
    r2 공개베이스도 함께 읽어 리뷰 전체 더보기 fetch URL 조립에 사용(REVIEW-LAZYLOAD §C)."""
    global R2_PUB
    try:
        d = json.load(open(os.path.join(SRC, 'meta.json'), encoding='utf-8'))
        y, m, _ = str(d['asof']).split('-')
        CITY['data_asof'] = f'{int(y)}년 {int(m)}월'
        CITY['asof'] = str(d['asof'])   # 트렌드 차트 월 축 생성용 (YYYY-MM-DD)
        if d.get('r2'):
            R2_PUB = str(d['r2']).rstrip('/')
    except Exception:
        pass
_load_asof()
UNSUPPORTED_KEYWORDS = ['도쿄', 'tokyo', '오사카', 'osaka', '교토', 'kyoto', '삿포로', 'sapporo',
    '나고야', 'nagoya', '오키나와', 'okinawa', '서울', 'seoul', '부산', 'busan', '제주', 'jeju',
    '방콕', 'bangkok', '다낭', 'danang', '나트랑', '타이베이', 'taipei', '싱가포르', 'singapore',
    '홍콩', 'hongkong', 'hong kong', '괌', 'guam', '세부', 'cebu', '파리', 'paris', '런던', 'london',
    # 2026-11-04 규슈·근교(실검색 '뱃푸'가 '호텔을 찾지 못했어요'로 끝남) — 검색 결과가 0건일 때만 보므로 호텔 이름과 겹쳐도 안전
    '벳푸', '뱃푸', 'beppu', '유후인', 'yufuin', '기타큐슈', '키타큐슈', 'kitakyushu', '고쿠라', 'kokura', '나가사키', 'nagasaki',
    '구마모토', 'kumamoto', '가고시마', 'kagoshima', '오이타', 'oita', '미야자키', 'miyazaki', '사세보', 'sasebo', '우레시노', 'ureshino',
    '히로시마', 'hiroshima', '고베', 'kobe', '요코하마', 'yokohama', '하코네', 'hakone']

CAT_ICON = {c: '' for c in ALL_CATS}
BAND_KO = {'danger': '위험', 'warning': '주의', 'safe': '양호'}
GAUGE_MAX = 40.0  # 실망확률 게이지 상한(%)

# ── 인기 지역 (한국인 자주 검색, 좌표+반경km) — 신규 지역은 여기만 추가 ──
AREAS = [
    {'code': 'hakata', 'ko': '하카타역', 'lat': 33.5897, 'lng': 130.4207, 'r': 1.3},
    {'code': 'tenjin', 'ko': '텐진', 'lat': 33.5914, 'lng': 130.3986, 'r': 1.2},
    {'code': 'nakasu', 'ko': '나카스·캐널시티', 'lat': 33.5930, 'lng': 130.4085, 'r': 1.0},
    {'code': 'gion', 'ko': '기온·오호리', 'lat': 33.5915, 'lng': 130.4120, 'r': 1.0},
]

# ── 역 (가까운 역·노선·관광 동선 — HUB-NORMALIZE §2 + 2026-10-21 역 보강) ──
#   예전엔 4역뿐이라 와타나베도리·텐진미나미·구시다진자마에 옆 호텔이 '텐진역 도보 14분'처럼 멀게 나왔다(구글 도보 실측과 대조).
#   좌표: 구글 Places(와타나베도리·텐진미나미·구시다진자마에·아카사카·고후쿠마치·니시테츠후쿠오카), 나머지는 OSM 역 노드
#   (하카타·텐진·나카스카와바타·기온은 기존 값 유지 — 기온은 OSM 역 중심보다 하카타역 쪽 출구에 가까운 보정값이라 그대로 둔다).
#   line = 화면 노선 표기, go = 관광객 기준 한 줄 동선. 정거장 수·역 순서는 후쿠오카시 지하철 공식 노선도
#   (subway.city.fukuoka.lg.jp/eng/route/ — 공항선 K01 메이노하마~K13 후쿠오카공항, 하코자키선 H01 나카스카와바타~,
#   나나쿠마선 ~N16 텐진미나미·N17 구시다진자마에·N18 하카타)와 니시테츠 노선도(nishitetsu.jp/train/rosen/ — T01 후쿠오카(텐진)·
#   T02 야쿠인·T03 히라오·T05 오하시, 다자이후는 T13 후쓰카이치에서 갈아타기)로 확인. 관광지 도보는 각 시설 공식 교통 안내.
#   새 역은 공식 자료로 확인한 문장만 쓴다(덴진↔덴진미나미 걷는 시간·베이사이드 플레이스 도보처럼 공식 근거 없는 건 안 씀).
STATIONS = [
    # 공항선 (K)
    {'code': 'meinohama', 'ko': '메이노하마역', 'lat': 33.583698, 'lng': 130.325029, 'line': '공항선',
     'go': '텐진역까지 갈아타지 않고 7정거장, JR 지쿠히선과 바로 이어져요'},
    {'code': 'nishijin', 'ko': '니시진역', 'lat': 33.58373, 'lng': 130.35946, 'line': '공항선',
     'go': '텐진역 4정거장, 후쿠오카공항까지 갈아타지 않고 9정거장, 후쿠오카 타워는 걸어서 20분'},
    {'code': 'tojinmachi', 'ko': '도진마치역', 'lat': 33.59022, 'lng': 130.37024, 'line': '공항선',
     'go': '텐진역 3정거장, 후쿠오카공항까지 갈아타지 않고 8정거장, 페이페이돔은 걸어서 15분'},
    {'code': 'ohorikoen', 'ko': '오호리코엔역', 'lat': 33.59011, 'lng': 130.37876, 'line': '공항선',
     'go': '오호리 공원 바로 앞, 텐진역 2정거장, 후쿠오카공항까지 갈아타지 않고 7정거장'},
    {'code': 'akasaka', 'ko': '아카사카역', 'lat': 33.5890681, 'lng': 130.3906318, 'line': '공항선',
     'go': '텐진역 1정거장, 후쿠오카공항까지 갈아타지 않고 6정거장, 후쿠오카성터는 걸어서 8분'},
    {'code': 'tenjin', 'ko': '텐진역', 'lat': 33.5914, 'lng': 130.3989, 'line': '공항선',
     'go': '텐진 쇼핑가 한가운데, 후쿠오카공항까지 갈아타지 않고 5정거장, 하카타역 3정거장'},
    {'code': 'nakasu', 'ko': '나카스카와바타역', 'lat': 33.5946, 'lng': 130.4064, 'line': '공항선·하코자키선',
     'go': '나카스 포장마차·하카타 리버레인 가까이, 후쿠오카공항까지 갈아타지 않고 4정거장'},
    {'code': 'gion', 'ko': '기온역', 'lat': 33.5924, 'lng': 130.4157, 'line': '공항선',
     'go': '하카타역 1정거장, 후쿠오카공항까지 갈아타지 않고 3정거장, 도초지는 걸어서 1분'},
    {'code': 'hakata', 'ko': '하카타역', 'lat': 33.5897, 'lng': 130.4207, 'line': '공항선·나나쿠마선·JR',
     'go': '후쿠오카공항까지 2정거장, 신칸센·JR 타는 역, 캐널시티는 걸어서 10분'},
    {'code': 'higashihie', 'ko': '히가시히에역', 'lat': 33.58983, 'lng': 130.43129, 'line': '공항선',
     'go': '후쿠오카공항·하카타역 모두 1정거장'},
    # 하코자키선 (H) — 공항은 나카스카와바타역에서 공항선으로 갈아탄다
    {'code': 'gofukumachi', 'ko': '고후쿠마치역', 'lat': 33.5979025, 'lng': 130.4096023, 'line': '하코자키선',
     'go': '나카스카와바타역 1정거장, 거기서 공항선으로 갈아타요'},
    {'code': 'chiyo', 'ko': '지요켄초구치역', 'lat': 33.60223, 'lng': 130.41408, 'line': '하코자키선',
     'go': '나카스카와바타역 2정거장, 거기서 공항선으로 갈아타요'},
    # 나나쿠마선 (N) — 2023-03 하카타 연장. 공항은 하카타역에서 공항선으로 갈아탄다
    {'code': 'kushida', 'ko': '구시다진자마에역', 'lat': 33.5916517, 'lng': 130.4109756, 'line': '나나쿠마선',
     'go': '캐널시티 걸어서 3분·구시다 신사 2분, 하카타역 1정거장'},
    {'code': 'tenjinminami', 'ko': '텐진미나미역', 'lat': 33.5885459, 'lng': 130.4023766, 'line': '나나쿠마선',
     'go': '텐진 쇼핑가 남쪽, 캐널시티 앞 역 1정거장·하카타역 2정거장을 갈아타지 않고 가요'},
    {'code': 'watanabedori', 'ko': '와타나베도리역', 'lat': 33.5838745, 'lng': 130.4049918, 'line': '나나쿠마선',
     'go': '텐진미나미역 1정거장, 캐널시티·하카타역까지 갈아타지 않고 가요'},
    {'code': 'yakuin', 'ko': '야쿠인역', 'lat': 33.5817, 'lng': 130.40181, 'line': '나나쿠마선·니시테츠 전철',
     'go': '다자이후 방면 니시테츠 전철 타는 역, 하카타역까지 갈아타지 않고 4정거장'},
    {'code': 'yakuinodori', 'ko': '야쿠인오도리역', 'lat': 33.58054, 'lng': 130.39676, 'line': '나나쿠마선',
     'go': '텐진미나미역 3정거장, 하카타역까지 갈아타지 않고 5정거장'},
    {'code': 'sakurazaka', 'ko': '사쿠라자카역', 'lat': 33.57727, 'lng': 130.38686, 'line': '나나쿠마선',
     'go': '텐진미나미역 4정거장, 하카타역까지 갈아타지 않고 6정거장'},
    # 니시테츠 텐진오무타선 (T) — 지하철 텐진역과 별개 역(다자이후·야나가와 출발역이라 따로 둔다)
    {'code': 'nishitetsu', 'ko': '니시테츠후쿠오카(텐진)역', 'lat': 33.5886887, 'lng': 130.3999665, 'line': '니시테츠 전철',
     'go': '다자이후·야나가와 가는 전철 출발역, 지하철 텐진역·텐진미나미역과 이어져요'},
    {'code': 'hirao', 'ko': '니시테츠히라오역', 'lat': 33.573599, 'lng': 130.406277, 'line': '니시테츠 전철',
     'go': '니시테츠후쿠오카(텐진)역 2정거장, 다자이후 방면 전철'},
    {'code': 'ohashi', 'ko': '오하시역', 'lat': 33.559203, 'lng': 130.426344, 'line': '니시테츠 전철',
     'go': '니시테츠후쿠오카(텐진)역 4정거장, 다자이후 방면 전철'},
]
STATION_BY_KO = {s['ko']: s for s in STATIONS}

# ── 시설 표준키 → 한글 칩 라벨 (허브 카드 텍스트 칩용, 이모지 금지) ──
AMENITY_LABEL = {
    'breakfast': '조식', 'pool': '수영장', 'spa_bath': '온천·사우나', 'parking': '주차',
    'kitchen': '주방', 'fitness': '피트니스', 'laundry': '세탁', 'bar': '바',
    'restaurant': '레스토랑', 'room_service': '룸서비스', 'aircon': '에어컨',
    'airport_shuttle': '공항셔틀', 'wheelchair': '휠체어', 'kids_ok': '유아동반',
    'nonsmoking': '금연', 'pet': '반려동물',
}
AMENITY_CHIP_ORDER = ['breakfast', 'pool', 'spa_bath', 'kitchen', 'parking', 'fitness',
                      'restaurant', 'room_service', 'laundry', 'airport_shuttle']

STATION_MAX_WALK = 30   # 도보 30분 넘으면 가까운 역으로 안내하지 않음
STATION_FIX = {}        # (위도, 경도) → (역, 분). 호텔이 안내하는 값(scripts/hotel_facts.json) — 직선거리 계산보다 먼저, load()가 채운다

def nearest_station(lat, lng):
    """호텔 좌표 → (역이름, 도보분, 직선m). 좌표 없으면 None. 도보분 = ceil(거리m/67)."""
    if lat is None or lng is None:
        return None
    try:
        la, lo = float(lat), float(lng)
    except (TypeError, ValueError):
        return None
    if (la, lo) in STATION_FIX:
        ko, walk = STATION_FIX[(la, lo)]
        s = STATION_BY_KO[ko]
        return (ko, walk, int(round(haversine_km(la, lo, s['lat'], s['lng']) * 1000.0)))
    best = None
    for s in STATIONS:
        d = haversine_km(la, lo, s['lat'], s['lng']) * 1000.0    # m
        if best is None or d < best[1]:
            best = (s['ko'], d)
    ko, dist_m = best
    walk = max(1, math.ceil(dist_m / 67.0))
    if walk > STATION_MAX_WALK:   # 역 목록(STATIONS)에 없는 외곽 호텔 — '텐진역 도보 105분' 같은 의미 없는 표기 대신 미표시
        return None
    return (ko, walk, int(round(dist_m)))

def station_info(ns):
    """nearest_station 결과 → STATIONS 항목(노선 line·동선 go). 없으면 None."""
    return STATION_BY_KO.get(ns[0]) if ns else None

# ── 피드백 저장 (Supabase anon key: 공개용, INSERT 전용 RLS) ──
SUPABASE_URL = 'https://iixztaazwpjvxnpgegod.supabase.co'
SUPABASE_ANON = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImlpeHp0YWF6d3BqdnhucGdlZ29kIiwicm9sZSI6ImFub24iLCJpYXQiOjE3Njk3NTM2MzQsImV4cCI6MjA4NTMyOTYzNH0.SJSDMieyC7CLMowW04ArmFcaQxGhG2gzPi5b3FQzpmg'

# ── 가격 (2026-10 개편: 날짜별 표본 → 평일 중앙값이 대표, 주말은 따로. 통화 혼재 → 원화 환산 후 밴드) ──
# 표본 = data-src/prices.json (pipeline hotel_prices): 주간 구글 지도 가격(구글이 고른 숙박일 1개) +
#        price_sample.py 날짜 지정 수집(앞으로 8주의 수·토, 2인 1박 원화). 둘 다 2인 기준(같은 날 대조 확인).
# 10/9 수집 실측: 주말(금·토 밤)은 평일의 중앙 2.65배라 둘을 한 범위로 묶으면 '11~42만원'처럼 쓸모없이 넓다.
# 평일 중앙값은 사용자가 직접 찾은 실제 가격 17곳과 배율 0.99(평균 1.04)로 일치 → 대표값·가격대·정렬 = 평일.
# prices.json이 아예 없을 때만 기존 price_raw 한 개로 '약 N만원'. prices.json이 있으면 근거 없는 호텔은 가격 비표시
# (10/9 빌드: 10곳 — 상세·검색 카드는 가격 줄 생략, 비교표·홈 비교 카드는 '정보 없음').
FX = {'US$': 1400, '£': 1750, '€': 1500, 'SCR': 100, '₩': 1, 'KRW': 1, '¥': 9.5}
PRICE_WINDOW_DAYS = 56          # 최근 8주 수집분만 사용
WEEKEND_NIGHTS = (4, 5)         # 금·토 밤 (date.weekday)
# 가격대 = 실제 분포에 맞춘 구간 (2026-10-10). 평일 20·40·60·80% 지점 9·11·13·17만원 → 4구간(43/72/27/24곳 — 5구간은 촘촘해 10~15 합침),
# 주말(금·토 밤) 28·32·38·48만원 → 4구간(37/48/24/26곳). 예전 3구간은 평일 63%가 '10~20만원'에, 주말 96%가 '20만원 이상'에 몰렸다.
# 코드 b1(10만원 미만)은 가성비 허브 FAQ 등이 그대로 쓴다. 주말 코드는 w1~w4 (AI 추천 '주말 기준' 예산)
PRICE_BANDS_WE = [
    ('w1', '30만원 미만', 0, 300_000),
    ('w2', '30~40만원', 300_000, 400_000),
    ('w3', '40~50만원', 400_000, 500_000),
    ('w4', '50만원 이상', 500_000, 10**10),
]
PRICE_BANDS = [
    ('b1', '10만원 미만', 0, 100_000),
    ('b2', '10~15만원', 100_000, 150_000),   # 10~12·12~15를 합침 — 구간이 촘촘하면 고르기 어려움 (2026-10-10 사용자 결정)
    ('b3', '15~20만원', 150_000, 200_000),
    ('b4', '20만원 이상', 200_000, 10**10),
]

def parse_price(price_str):
    """'US$98' → (원화 int, '약 14만원') / 파싱 불가 → (None, '')"""
    if not price_str: return None, ''
    m = re.match(r'^([^\d]*)([\d,\.]+)', str(price_str).strip())
    if not m: return None, ''
    cur = m.group(1).strip() or 'US$'
    try: val = float(m.group(2).replace(',', ''))
    except ValueError: return None, ''
    rate = FX.get(cur)
    if rate is None: return None, ''
    krw = int(val * rate)
    man = max(1, round(krw / 10_000))
    return krw, f'약 {man}만원'

def price_band(krw, bands=None):
    """가격대는 화면에 보이는 만원 단위(반올림)로 정한다 — '약 10만원'이 '10만원 미만'에 들어가는 어긋남 방지."""
    if krw is None: return None
    shown = max(1, round(krw / 10_000)) * 10_000
    for code, label, lo, hi in (bands or PRICE_BANDS):
        if lo <= shown < hi: return code, label
    return None

def price_stats(rows):
    """한 호텔의 가격 표본(prices.json 행들) → (평일 원화|None, 표시 문구, 확인일 'YYYY-MM-DD', 주말 원화|None, {'wd','we': 숙박일 목록}) / 근거 없으면 None.
    같은 숙박일은 가장 최근 수집 1건만(같은 날이면 날짜 지정 수집 우선). 대표 = 평일 밤 중앙값('평일 약 13만원').
    평일 근거 = 날짜 지정 수집 1건 이상 또는 평일 표본 2건 이상 — 구글 지도가 고른 연초 비수기 하루뿐인 호텔은
    실제보다 반값으로 보여 제외(몬토레 9만 vs 실측 17만). 평일 근거가 없고 주말만 있으면 '주말 약 N만원'(가격대·정렬 제외)."""
    by_day = {}
    for r in rows:
        rate = FX.get(r['currency'])
        if rate is None or r['stay_date'] < r['observed_on']:
            continue
        rank = (r['observed_on'], r['source'] == 'ghotels')
        if r['stay_date'] not in by_day or rank > by_day[r['stay_date']][0]:
            by_day[r['stay_date']] = (rank, float(r['amount']) * rate)
    if not by_day:
        return None
    seen = max(rank[0] for rank, _ in by_day.values())
    wd = [(rank[1], v) for d, (rank, v) in by_day.items() if date.fromisoformat(d).weekday() not in WEEKEND_NIGHTS]
    we = [v for d, (_, v) in by_day.items() if date.fromisoformat(d).weekday() in WEEKEND_NIGHTS]
    we_mid = int(statistics.median(we)) if we else None
    days = {'wd': sorted(d for d in by_day if date.fromisoformat(d).weekday() not in WEEKEND_NIGHTS),
            'we': sorted(d for d in by_day if date.fromisoformat(d).weekday() in WEEKEND_NIGHTS)}   # 가격 기준 시트 '언제 숙박 요금인지'
    if wd and (len(wd) >= 2 or any(g for g, _ in wd)):
        mid = statistics.median(v for _, v in wd)
        return int(mid), f'평일 약 {max(1, round(mid / 10_000))}만원', seen, we_mid, days
    if we_mid:
        return None, f'주말 약 {max(1, round(we_mid / 10_000))}만원', seen, None, days
    return None

MASCOT_DIMS = {'wave': (400, 433), 'peek': (400, 429), 'report': (400, 405), 'look': (400, 459), 'jump': (400, 409)}   # = js/backnav.js CF.MASCOT

def mascot_scene(pose, root='./', img_cls='', scene_cls='', lazy=False, small=False):
    """캐치플로 수달(로딩·빈 화면·완료 전용, ds.css §v3) — 보라 원 받침 + 그림. 장식이라 alt="" · aria-hidden.
       lazy: 첫 화면 아래(홈 안내 카드)면 True — 로딩·빈 화면은 보이는 순간 바로 떠야 하니 False.
       small: 104px로 보이는 자리(홈 안내 카드)는 240px 판 otter-{pose}_s.webp(400px 판 35KB → 15KB, 2026-10-21 PSI)."""
    w, h = MASCOT_DIMS[pose]
    if small: w, h = 240, round(h * 240 / w)
    fn = f'otter-{pose}_s.webp' if small else f'otter-{pose}.webp'
    lz = ' loading="lazy"' if lazy else ''
    return (f'<div class="mascot-scene{(" " + scene_cls) if scene_cls else ""}" aria-hidden="true"><img class="mascot{(" " + img_cls) if img_cls else ""}" '
            f'src="{root}img/mascot/{fn}?v={V(f"img/mascot/{fn}")}" width="{w}" height="{h}" alt="" decoding="async"{lz}></div>')

def md_ko(iso):
    """'2026-10-09' → '10월 9일'"""
    d = date.fromisoformat(str(iso)[:10])
    return f'{d.month}월 {d.day}일'

def stay_days_ko(days, ref_year=None):
    """숙박일 목록 → 가격 기준 시트 문구. 1~3일은 날짜를 모두('10월 21일(수)·1월 3일(일)'), 4일 이상은 범위+일수.
    기준 연도와 다른 해는 연도를 붙인다('2027년 1월 3일')."""
    if not days: return ''
    ds = [date.fromisoformat(d) for d in sorted(days)]
    ref_year = ref_year or ds[0].year
    f = lambda d: (f'{d.year}년 ' if d.year != ref_year else '') + f'{d.month}월 {d.day}일'
    if len(ds) <= 3:
        return '·'.join(f'{f(d)}({"월화수목금토일"[d.weekday()]})' for d in ds) + ' 숙박'
    return f'{f(ds[0])}~{f(ds[-1])} 숙박 중 {len(ds)}일'

E = lambda s: html.escape(str(s or ''), quote=True)

def emph(s):
    """리뷰 인용문의 **강조** → <span> (퍼블리싱 표준: 보라+굵게). 남는 ** 는 제거."""
    t = html.escape(str(s or ''), quote=True)
    t = re.sub(r'\*\*(.+?)\*\*', r'<span>\1</span>', t)
    return t.replace('**', '')

def pct(x): return round(x * 100)

# ── 최근 1년 구글 별점 (SCORE-LOWSTAR §4, 2026-10-26) — 구글 평점은 몇 년치 누적이라 실망 확률(최근 1년)과 어긋나 보이는 호텔이 있다.
#    상세 첫 화면 줄 '최근 1년 구글 ★4.1 · 1~2점 리뷰 7%'·PC 결정 카드 행·산출 기준 '구글 평점과 왜 다른가' 문답이 같은 숫자를 쓴다 ──
def g1y(st):
    """이 호텔 최근 1년 구글 별점 요약. avg = 평균(소수 둘째 자리에서 반올림한 한 자리) · low/three = 1~2점·3점 비율(%, 반올림 전)
       · low_txt = 화면 정수 %(별점 분포 섹션과 같은 반올림). 최근 1년 별점이 MIN_REVIEWS(실망 확률 노출 게이트와 같은 수) 미만이면 None."""
    if not st or st['total_1y'] < MIN_REVIEWS: return None
    t = st['total_1y']
    return {'avg': math.floor(st['avg_1y'] * 10 + 0.5) / 10, 'low': st['low_1y'] / t * 100,
            'three': st['three_1y'] / t * 100, 'low_txt': round(st['low_1y'] / t * 100)}

def city_g1y(stars, H, hotels_meta):
    """도시 비교값 → CITY: low_share·three_share = 순위 모수(최근 1년 리뷰 100건+) 호텔의 최근 1년 구글 별점 합으로 낸 1~2점·3점 비율(%),
       g_q1·g_q3 = 같은 모수 구글 평점의 25%·75% 분위. 하드코딩하지 않는다(매주 바뀜). 2026-10-18 기준 9.4%·10.2%·★3.9·★4.2."""
    pool = [p for p in hotels_meta if p in H and H[p]['scored'] and H[p]['ranked']]
    t = sum(stars[p]['total_1y'] for p in pool if p in stars)
    CITY['low_share'] = sum(stars[p]['low_1y'] for p in pool if p in stars) / t * 100 if t else None
    CITY['three_share'] = sum(stars[p]['three_1y'] for p in pool if p in stars) / t * 100 if t else None
    g = sorted(float(hotels_meta[p]['total_score']) for p in pool if hotels_meta[p].get('total_score'))
    CITY['g_q1'], _, CITY['g_q3'] = statistics.quantiles(g, n=4, method='inclusive') if len(g) >= 4 else (None, None, None)

GGAP_LOW_MULT = 0.6    # A '왜 낮나요?' 문턱: 실망 확률이 도시 평균의 0.6배 이하 (양호 경계 0.8배는 9곳이라 2026-10-25 사용자 결정으로 좁힘 — 근거 분석 mismatch.py와 같은 기준)
GGAP_HIGH_MULT = 1.2   # B '왜 높나요?' 문턱: 도시 평균의 1.2배 이상 (SCORE-LOWSTAR §4-6)

def google_gap_q(h, meta, g, city_crit):
    """산출 기준(?) '구글 평점은 ★G인데 왜 실망 확률이 낮나요/높나요?' 문답 (SCORE-LOWSTAR §4-6) — 참인 조각만 이어 붙이고, 없으면 None.
       A = 구글 하위 25%인데 평균의 0.6배 이하 · B = 구글 상위 25%인데 평균의 1.2배 이상. 숫자에는 비교값을 같이 쓴다(화면 문구 원칙)."""
    try: G = float(meta.get('total_score') or 0)
    except (TypeError, ValueError): G = 0
    if not (g and G and CITY.get('low_share') and CITY.get('g_q1') is not None): return None
    cl, ct, pc = round(CITY['low_share']), CITY['three_share'], h['p_crit']
    a1y = f'★{g["avg"]:.1f}'
    if G <= CITY['g_q1'] and pc <= GGAP_LOW_MULT * city_crit:
        q, a = f'구글 평점은 ★{G:.1f}인데 왜 실망 확률이 낮나요?', []
        if round(g['avg'] - G, 1) >= 0.2:
            a.append(f'구글 평점은 몇 년치 리뷰의 평균이에요. 최근 1년만 보면 {a1y}이에요.')
        if g['low_txt'] < cl:
            a.append(f'최근 1년 1~2점은 {g["low_txt"]}%로 {CITY["ko"]} 평균({cl}%)보다 적어요.')
            if g['three'] >= 1.2 * ct:
                a.append(f'대신 3점이 {round(g["three"])}%로 많아요. 아쉬운 점은 있어도 크게 실망한 사람은 적다는 뜻이에요.')
    elif G >= CITY['g_q3'] and pc >= GGAP_HIGH_MULT * city_crit:
        q, a = f'구글 평점은 ★{G:.1f}인데 왜 실망 확률이 높나요?', []
        b1 = g['low'] >= 1.15 * CITY['low_share']
        if b1:
            a.append(f'최근 1년 1~2점이 {g["low_txt"]}%로 {CITY["ko"]} 평균({cl}%)보다 많아요. 별점 평균이 높아도 크게 실망한 사람이 그만큼 있어요.')
        if round(G - g['avg'], 1) >= 0.2:
            a.append(f'최근 1년만 보면 {a1y}이에요.')
        if not b1:
            a.append(f'1~2점은 평균 수준이지만, 글 리뷰 중 심각한 문제를 겪었거나 다시 안 가겠다고 한 리뷰가 {h.get("crit_1y", 0)}건이에요.')
    else:
        return None
    return (q, ' '.join(a)) if a else None

def josa_eun(word):
    """받침 유무로 '은'/'는' 선택 (F13). 한글 음절 종성 기준. 예: 냄새→는, 위생/소음/시설/불친절/위치·안전→은."""
    w = str(word or '').rstrip()
    if not w:
        return '은'
    ch = w[-1]
    if '가' <= ch <= '힣':
        return '은' if (ord(ch) - 0xAC00) % 28 else '는'
    return '은'

def josa_iga(word):
    """받침 유무로 '이'/'가' 선택. 예: 하카타역→이, 텐진→이, 나카스→가."""
    w = str(word or '').rstrip()
    ch = w[-1] if w else ''
    if '가' <= ch <= '힣':
        return '이' if (ord(ch) - 0xAC00) % 28 else '가'
    return '이'

_JONG_DIGIT = {'0': 1, '1': 1, '2': 0, '3': 1, '4': 0, '5': 0, '6': 1, '7': 1, '8': 1, '9': 0}   # 영·일·이·삼·사·오·육·칠·팔·구 (10·20·100은 십·백 → 받침)

def josa(word, with_jong, without_jong):
    """받침에 따라 조사 고르기 — 상세 답 문단용(SEO-CRAWL §4-2). josa_eun과 같지만 호텔 이름 끝의 숫자·로마자·괄호까지 읽는다:
       '레지던스 호텔 하카타 19' → 구 → 는 · '호텔 XYZ' → 제트 → 는 · '하카타(구 텐자…)' → 괄호 앞 '하카타' → 는 · '8%' → 퍼센트 → 예요."""
    w = str(word or '').rstrip()
    while True:                                   # 끝 괄호는 떼고 본다(조사는 괄호 앞 말에 맞춘다)
        w2 = re.sub(r'\s*\([^()]*\)$', '', w).rstrip()
        if w2 == w or not w2: break
        w = w2
    w = unicodedata.normalize('NFKC', w)          # Ⅱ → II, 전각 숫자 → 반각
    ch = w[-1] if w else ''
    if '가' <= ch <= '힣': jong = (ord(ch) - 0xAC00) % 28 != 0
    elif ch in _JONG_DIGIT: jong = bool(_JONG_DIGIT[ch])
    elif ch.isascii() and ch.isalpha(): jong = ch.lower() in 'lmnr'   # 글자 이름: 엘·엠·엔·알만 받침
    elif ch == '%': jong = False
    else: jong = True
    return with_jong if jong else without_jong

# ── 모바일 줄바꿈 다듬기 (UI-STANDARDS §15) ──
# 좁은 화면에서 "많은 / 편이에요", "4.2% / (3건)", "다른 도시는 / 준비 중이에요"처럼 뜻이 갈리는 줄바꿈을 막는다.
# W()가 모든 .html을 쓰기 직전에 본문 텍스트(스크립트·스타일·속성 제외)에만 적용 → 새 문구도 자동으로 같은 규칙.
NB = ' '                                    # 줄바꿈 없는 공백
DSEP = '<span class="dsep"> · </span>'           # 문장 사이 구분점: 모바일에선 줄바꿈으로(ds.css ⑦)
_GLUE = [
    # 소분류 이름은 한 덩어리(v3 §2-4-8): '객실 / 보안', '옆방·복도 / 소음'처럼 제목 balance가 이름을 가르지 않게
    (re.compile('|'.join(sorted({re.escape(n) for v in list(SUBS.values()) + [list(SUB_PHRASE.values())] for n in v if ' ' in n},
                                key=len, reverse=True))), lambda m: m.group(0).replace(' ', NB)),
    (re.compile(r'못 (참아|자|넘어가)|(?<=[가-힣]) (실망이야)'), lambda m: ('못' + NB + m.group(1)) if m.group(1) else NB + m.group(2)),
    (re.compile(r'실망 확률'), '실망' + NB + '확률'),
    (re.compile(r'(많은|적은|낮은|높은|좋은) (편|순|곳|숙소|호텔)'), r'\1' + NB + r'\2'),
    (re.compile(r'가장 (많음|적음|낮음|높음|낮은|높은|많은|적은|좋은|가까운)'), '가장' + NB + r'\1'),
    (re.compile(r'(폭|약|총) (\d)'), r'\1' + NB + r'\2'),
    (re.compile(r'침대 폭'), '침대' + NB + '폭'),
    # 띄어쓰기 없는 가운뎃점(냉난방·수압, 리뷰·실전)은 점 뒤에서 끊지 않음 — 단어 결합자(U+2060)
    (re.compile(r'(?<=[^\s\u00a0·])·(?=[^\s\u00a0·])'), '\u2060·\u2060'),
    (re.compile(r'준비 중'), '준비' + NB + '중'),
    (re.compile(r'최근 (\d+)(년|개월)'), '최근' + NB + r'\1\2'),
    (re.compile(r'도보 (약 )?(\d+)분'), lambda m: '도보' + NB + (('약' + NB) if m.group(1) else '') + m.group(2) + '분'),
    (re.compile(r'(\d[\d.,]*%) (\(\d[\d,]*건\))'), r'\1' + NB + r'\2'),
    (re.compile(r'(\d[\d.,]*만?) (건|곳|개|명)(?=[\s.,·)]|$)'), r'\1' + NB + r'\2'),
    # 라벨과 건수는 한 덩어리: "실망 리뷰 / 27건" "벌레 / 2건" 처럼 숫자만 다음 줄로 떨어지지 않게 (360px 상세 근거 줄 실측)
    (re.compile(r'(?<=[가-힣]) (\d[\d,]*건)'), NB + r'\1'),
    # 날짜는 한 덩어리: "10월 18일 기준" (상세 답 문단 끝 '(2026년 10월 18일 기준, 캐치플로)'에서 '18일 / 기준'으로 갈리던 것)
    (re.compile(r'(\d+월) (\d+일)'), r'\1' + NB + r'\2'),
    (re.compile(r'(\d+일) (기준|확인)'), r'\1' + NB + r'\2'),
    # 짧은 괄호 묶음은 통째로: "(직선 199m)" "(가격 2026년 10월 기준)" "(트립닷컴 등은 별점 미제공)"
    (re.compile(r'\(([^()<>]{1,16})\)'), lambda m: '(' + m.group(1).replace(' ', NB) + ')'),
]
_DESC_RE = re.compile(r'(<div class="desc">)(.*?)(</div>)', re.S)
_H1_DASH_RE = re.compile(r'(<h1 class="hub-h1">)(.*?)(</h1>)', re.S)


def hub_h1_html(h1):
    """허브 h1(v3 §2-4-7·§7-6): '후쿠오카 커플·2인 호텔 — 좁은 방·침대·옆방 소음 기준'
       → <h1>[눈썹 '후쿠오카'] 커플·2인 호텔</h1> + 16 회색 부제. h1 글자에 도시명이 남아 검색 랜딩에 손해 없음(JSON-LD는 원문 그대로)"""
    main, _, sub = str(h1).partition(' — ')
    city = CITY['ko'] + ' '
    if main.startswith(city):
        main = f'<span class="h1-eyebrow">{E(CITY["ko"])}</span> {E(main[len(city):])}'
    else:
        main = E(main)
    return f'<h1 class="hub-h1">{main}</h1>' + (f'\n            <p class="hub-h1-sub">{E(sub)}</p>' if sub else '')


def _glue(t):
    for rx, rep in _GLUE:
        t = rx.sub(rep, t)
    return t


def polish_breaks(page):
    head, sep, body = page.partition('<body')
    if not sep:
        return page
    parts = re.split(r'(<script\b.*?</script>|<style\b.*?</style>)', body, flags=re.S)
    for i in range(0, len(parts), 2):                     # 짝수 = 스크립트·스타일 밖
        s = parts[i]
        s = _DESC_RE.sub(lambda m: m.group(1) + m.group(2).replace(' · ', DSEP) + m.group(3), s)
        s = _H1_DASH_RE.sub(lambda m: m.group(1) + m.group(2).replace(' — ', '<span class="dsep"> — </span>') + m.group(3), s)
        s = re.sub(r'>([^<>]+)<', lambda m: '>' + _glue(m.group(1)) + '<', s)
        parts[i] = s
    return head + sep + ''.join(parts)


EXCL_RX = re.compile(r'ラブホテル|レジャーホテル|ネットカフェ|インターネットカフェ|漫画喫茶|マンガ喫茶|まんが喫茶|メディアカフェ|快活CLUB|コミックバスター|ブックカフェ')

def load():
    J = lambda f: json.load(open(os.path.join(SRC, f), encoding='utf-8'))
    hotels_meta = {h['place_id']: h for h in J('hotels.json')}
    # rec_excluded(러브호텔·넷카페·북카페)는 사이트 전면 제외 — 상세 미생성·검색·자동완성·지도·목록 전부 (DETAIL-FIXES-260706 §5)
    #   표시(rec_excluded)가 빠진 채 편입돼도 구글 장소 부제가 러브호텔·넷카페·만화카페면 같이 뺀다(2026-10-10 '완전 배제' 결정)
    hotels_meta = {pid: m for pid, m in hotels_meta.items() if not m.get('rec_excluded') and not EXCL_RX.search(m.get('sub_title') or '')}
    STATION_FIX.clear(); STATION_FIX.update(hotel_facts.apply_meta(hotels_meta, STATION_BY_KO))   # 호텔 안내로 확인한 이름·주소·좌표·역 시간
    # R2 호스팅 이미지 (images.py 로 수확) + 로컬 폴백 + 가격 파싱
    imgs = {r['place_id']: r for r in (J('images.json') if os.path.exists(os.path.join(SRC, 'images.json')) else [])}
    for pid, m in hotels_meta.items():
        im = imgs.get(pid, {})
        m['r2_imgs'] = im.get('imgs') or []          # R2 전체 사진 배열(seq순)
        m['r2_img'] = m['r2_imgs'][0] if m['r2_imgs'] else None
        m['local_img'] = os.path.exists(os.path.join(ROOT, 'assets', 'hotels', f'{pid}.jpg'))
        m['krw'], m['price_txt'] = parse_price(m.get('price'))
        m['price_seen'] = m['price_we'] = m['price_days'] = None
    # 가격 표본(최근 8주) → 대표값·범위·확인일. 기준 = 표본 중 가장 최근 수집일(빌드가 늦어도 창이 비지 않게)
    psamples = defaultdict(list)
    if os.path.exists(os.path.join(SRC, 'prices.json')):
        prows = J('prices.json')
        if prows:
            cut = str(date.fromisoformat(max(r['observed_on'] for r in prows)) - timedelta(days=PRICE_WINDOW_DAYS))
            for r in prows:
                if r['observed_on'] >= cut:
                    psamples[r['place_id']].append(r)
    for pid, m in hotels_meta.items():
        if psamples:                 # 표본이 있으면 근거 없는 호텔은 숫자 비표시 (옛 단일가로 채우지 않음)
            ps = price_stats(psamples.get(pid, []))
            m['krw'], m['price_txt'], m['price_seen'], m['price_we'], m['price_days'] = ps or (None, '', None, None, None)
        m['band'] = price_band(m['krw'])
    seen = [m['price_seen'] for m in hotels_meta.values() if m['price_seen']]
    CITY['price_seen'] = md_ko(max(seen)) if seen else CITY['data_asof']
    qrows = J('quotes.json')
    quotes = defaultdict(list)
    for q in qrows:
        quotes[(q['place_id'], q['mcat'])].append(q)
    stars = defaultdict(lambda: {'dist': {i: 0 for i in range(1, 6)}, 'dist_1y': {i: 0 for i in range(1, 6)},
                                 'total': 0, 'low_1y': 0, 'total_1y': 0})
    for s in J('stars.json'):
        st = stars[s['place_id']]
        st['dist'][int(s['stars'])] = s['n']
        st['dist_1y'][int(s['stars'])] = s['n_1y']   # 화면 분포는 최근 1년 (다른 숫자와 같은 기간)
        st['total'] += s['n']
        st['total_1y'] += s['n_1y']
        if int(s['stars']) <= 2: st['low_1y'] += s['n_1y']
    for st in stars.values():     # 최근 1년 구글 평균 별점·3점 수 (SCORE-LOWSTAR §4-1: 첫 화면 줄·PC 행·'구글 평점과 왜 다른가' 문답)
        st['avg_1y'] = (sum(i * st['dist_1y'][i] for i in range(1, 6)) / st['total_1y']) if st['total_1y'] else None
        st['three_1y'] = st['dist_1y'][3]
    kr = {}
    for r in (J('kr_stats.json') if os.path.exists(os.path.join(SRC, 'kr_stats.json')) else []):
        kr[(r['place_id'], r['period'])] = r
    # 월별 심각/주의 흐름 (트렌드 차트). 파일 없으면 빈 dict — 빌드 깨지지 않게.
    def _i(x):
        try: return int(float(x))
        except (TypeError, ValueError): return 0
    monthly = defaultdict(dict)   # {pid: {ym: (n, n_crit, n_warn)}}
    if os.path.exists(os.path.join(SRC, 'monthly.json')):
        for r in J('monthly.json'):
            monthly[r['place_id']][r['ym']] = (_i(r.get('n')), _i(r.get('n_crit')), _i(r.get('n_warn')))
    # 카테고리×월별 심각/주의 흐름 (아코디언 트렌드 차트). 파일 없으면 빈 dict — 빌드 안전.
    monthly_cat = defaultdict(dict)   # {pid: {(ym, cat): (n_crit, n_warn)}}
    if os.path.exists(os.path.join(SRC, 'monthly_cat.json')):
        for r in J('monthly_cat.json'):
            monthly_cat[r['place_id']][(r['ym'], r['cat'])] = (_i(r.get('n_crit')), _i(r.get('n_warn')))
    # B층 FAQ (faq_extract → export_pg). 파일 없으면 빈 dict — 빌드 안전(§3-d).
    faq = {}
    if os.path.exists(os.path.join(SRC, 'faq.json')):
        try: faq = json.load(open(os.path.join(SRC, 'faq.json'), encoding='utf-8')) or {}
        except Exception: faq = {}
    for its in faq.values():
        for it in its:
            it['a'] = re.sub(r'</?b>', '**', it.get('a') or '')   # 답에 섞인 <b>가 글자로 보이던 것(12곳)
    n_tx, dead = hotel_facts.apply_text(qrows, faq)   # 틀린 번역(원문 대조한 것만)
    print(f'번역 바로잡기: {n_tx}곳' + (f' · 이제 없는 문장 {len(dead)}개(scripts/hotel_facts.json에서 지워도 돼요): {dead}' if dead else ''))
    # 소셜 콘텐츠 (fetch_social — 네이버 블로그·유튜브 후기). 없으면 빈 dict → 섹션 미노출 (SOCIAL).
    social = {}
    if os.path.exists(os.path.join(SRC, 'social.json')):
        try: social = json.load(open(os.path.join(SRC, 'social.json'), encoding='utf-8')) or {}
        except Exception: social = {}
    return hotels_meta, quotes, stars, kr, monthly, monthly_cat, faq, social

# ───────────────────────── 공통 조각 ─────────────────────────
# P2 상세 섹션 탭 + 4A 상세 헤더 상태·앵커 이동. f-string 아님(JS 중괄호 보존). 모든 상세(채점 여부 무관)에 들어간다.
#  · 헤더: 늘 흰 바(2026-10-10 — 사진 위 투명·스크롤 숨김 폐지). 탭 48은 헤더 아래 고정.
#  · 이동(앵커·탭·아코디언·근거 줄) 오프셋 = 탭 높이 + (목적지가 아래면 0, 위면 헤더 높이). 헤더가 숨는/보이는 상태는 이동 전에 정해 두고
#    CF_HOLD 동안 common.js의 스크롤 방향 감지를 멈춘다(탭을 눌렀는데 목적지가 56px 어긋나던 문제).  PC는 헤더가 늘 보임(sticky 64).
DETAIL_TABS_JS = '''<script>
(function(){
    var root = document.documentElement, hd = document.querySelector('#detail .det-header'), vis = document.querySelector('#detail .visual');
    var nav = document.getElementById('det-tabs'), pcq = window.matchMedia('(min-width:1100px)');
    function hdH(){ return hd ? hd.offsetHeight : 0; }                       // 보이는 상태의 헤더 높이(transform으로 숨어도 같은 값)
    function hdState(){ if (hd) hd.classList.remove('is-top'); }   // 2026-10-10: 헤더는 늘 흰 바(사진 위 투명 상태 폐지)
    window.CF_hdState = hdState;
    window.addEventListener('scroll', hdState, {passive: true}); window.addEventListener('resize', hdState); hdState();
    // el 위치로 부드럽게 이동. pad = 목적지 위 추가 여백(예: 소분류 행 위 8)
    function jump(el, pad){
        var y0 = window.pageYOffset, ty = el.getBoundingClientRect().top + y0, navH = nav ? nav.offsetHeight : 0;
        window.CF_HOLD = Date.now() + 800;   // 헤더는 숨지 않으므로 오프셋 = 헤더 + 탭(2026-10-10)
        window.scrollTo({top: Math.max(0, ty - navH - hdH() - (pad || 0) + 1), behavior: 'smooth'});
    }
    window.CF_jump = jump;
    document.addEventListener('click', function(e){
        var a = e.target.closest && e.target.closest('#detail a[href^="#"]');
        if (!a || a.hasAttribute('data-target') || e.defaultPrevented) return;
        var el = document.getElementById(a.getAttribute('href').slice(1)); if (!el) return;
        e.preventDefault(); jump(el);
        if (a.closest('#det-tabs') && typeof gtag === 'function') gtag('event', 'detail_tab', {tab: a.textContent.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim()});
    });
    // 가격 기준 시트(하단 바 가격 탭)
    document.addEventListener('click', function(e){
        var b = e.target.closest && e.target.closest('[data-act="price-basis"]'), m = document.getElementById('ov-price');
        if (b && m && window.CF && CF.sheet) { e.preventDefault(); CF.sheet.open(m, {opener: b}); }
    });
    // 인용 리뷰 4줄 말줄임 → 넘칠 때만 '더 보기'(그 자리에서 펼침/접기). 닫힌 아코디언은 열릴 때 다시 잰다(CF_qmore)
    window.CF_qmore = function(scope){
        [].forEach.call((scope || document).querySelectorAll('#detail .item-bottom .text'), function(t){
            var b = t.parentNode.querySelector('.q-more'); if (!b || !t.offsetWidth || b.dataset.x) return;
            b.hidden = !(t.scrollHeight > t.clientHeight + 1);
        });
    };
    document.addEventListener('click', function(e){
        var b = e.target.closest && e.target.closest('#detail .q-more'); if (!b) return;
        var on = b.closest('.item').classList.toggle('is-expanded'); b.textContent = on ? '접기' : '더 보기'; b.dataset.x = '1';
    });
    window.addEventListener('load', function(){ window.CF_qmore(); });
    if (!nav) return;
    var links = [].slice.call(nav.querySelectorAll('a')), ticking = false;
    function target(a){ return document.getElementById(a.getAttribute('href').slice(1)); }
    function spy(){
        ticking = false;
        var cur = links[0], lim = nav.getBoundingClientRect().bottom + 24;
        links.forEach(function(a){ var s = target(a); if (s && s.getBoundingClientRect().top <= lim) cur = a; });
        // 맨 아래 섹션(대안)은 화면 위까지 못 올라온다 → 끝까지 내렸고 그 섹션이 보이면 마지막 탭
        var last = links[links.length - 1], ls = last && target(last);
        if (ls && window.innerHeight + window.pageYOffset >= document.documentElement.scrollHeight - 4 && ls.getBoundingClientRect().top < window.innerHeight) cur = last;
        links.forEach(function(a){ a.classList.toggle('is-on', a === cur); });
    }
    window.addEventListener('scroll', function(){ if (!ticking) { ticking = true; requestAnimationFrame(spy); } }, {passive: true});
})();
</script>'''

# P3 누구와 가세요: 칩 → 패널 전환 + GA4 who_select. f-string 아님(JS 중괄호 보존).
WHO_JS = '''<script>
(function(){
    var sec = document.getElementById('sec-who'); if (!sec) return;
    sec.addEventListener('click', function(e){
        var b = e.target.closest('.who-chip'); if (!b) return;
        var k = b.getAttribute('data-who');
        sec.querySelectorAll('.who-chip').forEach(function(x){ var on = x === b; x.classList.toggle('is-on', on); x.setAttribute('aria-pressed', on ? 'true' : 'false'); });
        sec.querySelectorAll('.who-panel').forEach(function(p){ p.hidden = p.getAttribute('data-who') !== k; });
        if (typeof gtag === 'function') gtag('event', 'who_select', {group: k});
    });
})();
</script>'''

# Microsoft Clarity (히트맵·세션 리플레이). f-string 아님 — JS 중괄호 리터럴 보존.
CLARITY = ''   # 2026-10-20: ANALYTICS(아래)에 합쳐 로드 뒤로 미룸

# Google Analytics 4 (전 페이지 head). gtag 로드 + 자동 페이지뷰.
GA4_ID = 'G-4M1BGXJZYQ'
CLARITY_ID = 'xi5o022ef1'
META_PIXEL_ID = '2124557868180355'   # Meta 픽셀(데이터 세트 'CatchFlaw') — 인스타·페이스북 광고 성과 측정·전환 최적화용(2026-11-11)
# 두 번째 픽셀(데이터 세트 'Nitpicker'): 지금 쓰는 광고 계정(858208527214268)은 스넛지 비즈니스 소유가 아니라 CatchFlaw 픽셀을 연결할 수 없고
# (비즈니스 설정 '자산 연결'에 광고 계정 0개), 그 계정에서 고를 수 있는 픽셀이 Nitpicker다. 같은 이벤트를 두 곳에 같이 보낸다.
# 광고 계정에 CatchFlaw가 연결되면 이 줄을 ''로 비우면 된다(2026-11-11).
META_PIXEL_ID_ADS = '1979642769286351'
# 2026-10-20 속도: gtag.js(176KB)·clarity(30KB)는 첫 화면이 끝난 뒤(load + 1.5초) 또는 첫 터치·키·스크롤 때 싣는다.
# gtag()·clarity() 호출은 그 전에도 큐(dataLayer·clarity.q)에 쌓여 로드되면 그대로 보내진다(페이지뷰 포함).
# 2026-11-10 광고·소셜 클릭 유입(utm_medium=paid|cpc…, fbclid, gclid, 네이버 n_media)은 기다리지 않고 바로 싣는다 —
# 인앱 브라우저에서 1~2초 보고 나가는 방문이 세션으로 안 남아 광고 이탈을 잴 수 없었다(2월 인스타 광고 클릭 132 → GA 36세션).
# 일반 방문·검색 유입·PSI 측정에는 이 주소 표시가 없어 속도(LCP)는 그대로.
# 2026-11-04 운영자 방문 표시: ?cf_internal=1로 한 번 들어온 기기는 localStorage cf_internal을 남기고, 그 뒤 모든 방문을
# traffic_type=internal로 보낸다 → GA 데이터 필터 'Internal Traffic'(활성)이 IP 규칙과 같이 걸러 낸다(휴대폰 데이터망 포함).
# ?cf_internal=0이면 표시를 지운다. 주소의 파라미터는 replaceState로 지워 page_location에 안 남긴다. Clarity는 태그로만 구분.
# 2026-11-11 Meta 픽셀: 인스타 광고를 '가격 버튼 누름' 쪽으로 최적화하려면 그 행동을 Meta가 받아야 한다. GA·Clarity와 같은 때에 싣고
# (광고 유입은 바로, 그 외는 load+1.5초·첫 조작), 그 전 호출은 fbq 큐에 쌓였다가 보내진다. 보내는 것 = cfPx()가 부르는 표준 이벤트 4개뿐:
# PageView(전 페이지) · ViewContent(상세, js/engage.js) · Search(검색 페이지) · InitiateCheckout(가격 버튼 = GA check_price_click, js/engage.js).
# autoConfig를 꺼서 버튼 글자·페이지 메타데이터 자동 수집을 막는다(보내겠다고 적은 것만 — privacy 페이지 문구와 맞춤).
# 운영자 기기(cf_internal)는 아무것도 안 보내고, catchflaw.com이 아닌 호스트(로컬 미리보기)는 큐에만 쌓고 스크립트를 싣지 않는다.
# 이벤트 관리자의 '자동 고급 매칭'은 켜지 말 것 — 피드백 창의 휴대폰 번호가 해시로 넘어간다.
# 2026-11-16 메신저 인앱 표시: GA4·Clarity 둘 다 카카오톡 브라우저를 따로 구분하지 않아(GA는 'Android Webview'·Clarity는 'Other')
# 공유받아 들어온 방문을 셀 수 없었다. UA에 KAKAOTALK·Line·BAND가 있으면 세션에 한 번 GA 이벤트 inapp_kakaotalk|inapp_line|inapp_band,
# Clarity 태그 inapp=앱 이름(녹화 목록 필터용). 이벤트 이름에 앱을 넣은 건 매개변수는 맞춤 측정기준 등록 없이는 API로 못 나누기 때문.
META_PIXEL_INIT = ' '.join(f"fbq('set', 'autoConfig', false, '{i}'); fbq('init', '{i}');" for i in (META_PIXEL_ID, META_PIXEL_ID_ADS) if i)
GA4 = f'''<script>
  window.dataLayer = window.dataLayer || [];
  function gtag(){{dataLayer.push(arguments);}}
  gtag('js', new Date());
  var cfIn = false;
  try {{
    var cfQ = new URLSearchParams(location.search), cfF = cfQ.get('cf_internal');
    if (cfF === '1') localStorage.setItem('cf_internal', '1');
    else if (cfF === '0') localStorage.removeItem('cf_internal');
    cfIn = localStorage.getItem('cf_internal') === '1';
    if (cfF !== null) {{
      cfQ.delete('cf_internal'); var cfS = cfQ.toString();
      history.replaceState(history.state, '', location.pathname + (cfS ? '?' + cfS : '') + location.hash);
      alert(cfIn ? '이 기기의 방문은 이제 운영자 방문으로 표시돼요(GA에서 제외).' : '이 기기의 운영자 표시를 지웠어요.');
    }}
  }} catch (e) {{}}
  gtag('config', '{GA4_ID}', cfIn ? {{traffic_type: 'internal'}} : {{}});
  window.clarity = window.clarity || function(){{(window.clarity.q = window.clarity.q || []).push(arguments);}};
  if (cfIn) clarity('set', 'traffic', 'internal');
  var cfApp = (navigator.userAgent.match(/KAKAOTALK| Line\\/|BAND\\//i) || [''])[0].toLowerCase().replace(/[^a-z]/g, '');
  if (cfApp) {{
    clarity('set', 'inapp', cfApp);
    try {{ if (!sessionStorage.getItem('cf_inapp')) {{ sessionStorage.setItem('cf_inapp', '1'); gtag('event', 'inapp_' + cfApp); }} }} catch (e) {{}}
  }}
  (function(f){{
    if (f.fbq) return;
    var n = f.fbq = function(){{ n.callMethod ? n.callMethod.apply(n, arguments) : n.queue.push(arguments); }};
    if (!f._fbq) f._fbq = n; n.push = n; n.loaded = true; n.version = '2.0'; n.queue = [];
  }})(window);
  window.cfPx = function(ev, p){{ if (!cfIn) fbq('track', ev, p || {{}}); }};
  if (!cfIn) {{ {META_PIXEL_INIT} cfPx('PageView'); }}
  (function(){{
    var done = false;
    function go(){{
      if (done) return; done = true;
      var g = document.createElement('script'); g.async = true; g.src = 'https://www.googletagmanager.com/gtag/js?id={GA4_ID}'; document.head.appendChild(g);
      var c = document.createElement('script'); c.async = true; c.src = 'https://www.clarity.ms/tag/{CLARITY_ID}'; document.head.appendChild(c);
      if (!cfIn && /(^|\\.)catchflaw\\.com$/.test(location.hostname)) {{
        var m = document.createElement('script'); m.async = true; m.src = 'https://connect.facebook.net/en_US/fbevents.js'; document.head.appendChild(m);
      }}
    }}
    function arm(){{ setTimeout(go, 1500); }}
    var cfAd = false;
    try {{ cfAd = /[?&](utm_medium=(paid|cpc|ppc|paid_social|display)|fbclid=|gclid=|gbraid=|wbraid=|n_media=)/i.test(location.search); }} catch (e) {{}}
    if (cfAd) go();
    else if (document.readyState === 'complete') arm(); else window.addEventListener('load', arm);
    ['pointerdown', 'keydown', 'scroll'].forEach(function(e){{ window.addEventListener(e, go, {{once: true, passive: true}}); }});
  }})();
</script>'''

def font_loader(p):
    """Pretendard(docs/css/fonts.css = css/vendor/pretendard.css, 92 @font-face·파일은 jsDelivr)를 site.css에서 빼고 싣는 때를 가른다
       (2026-10-21 PSI: 글꼴 14파일 370KB가 첫 화면 전에 요청돼 LCP 계산에 잡혔다. font-display만 바꿔선 요청 시점이 같아 점수 이득 없음).
       첫 방문(localStorage cf_fonts 없음): load 뒤에 싣는다 → 기본 글꼴로 먼저 보이고 Pretendard로 바뀜(swap — 느린 회선에선 지금도 그렇다). 글꼴이 다 오면 표시를 남긴다.
       재방문(표시 있음): head에서 바로 blocking=render로 싣는다 → 캐시에서 즉시, 처음부터 Pretendard(깜빡임·글꼴 섞임 없음)."""
    u = f'{p}css/fonts.css?v={V("css/fonts.css")}'
    return ('<script>(function(){var u="' + u + '",K="cf_fonts",ok=false;try{ok=localStorage.getItem(K)==="1";}catch(e){}'
            'function mark(){try{localStorage.setItem(K,"1");}catch(e){}}'
            'function add(b){var c=document.createElement("link");c.rel="preconnect";c.href="https://cdn.jsdelivr.net";c.crossOrigin="";document.head.appendChild(c);'
            'var l=document.createElement("link");l.rel="stylesheet";l.href=u;if(b)l.setAttribute("blocking","render");'
            'if(!b)l.onload=function(){setTimeout(function(){if(document.fonts&&document.fonts.ready)document.fonts.ready.then(mark);else mark();},100);};'
            'document.head.appendChild(l);}'
            'if(ok)add(true);else window.addEventListener("load",function(){add(false);});})();</script>')

def head(title, depth=0, description=None, canonical=None, og_image=None, extra_head='', sync_js=False, og_title=None, og_card_alt=None):
    """sync_js=True(검색 페이지만): 인라인이 파싱 시점에 $·CF·CFRec을 쓰므로 backnav·jQuery·recommend를 동기로. 그 외 페이지는 전부 defer —
       인라인의 $(function…)은 shim이 모아 두었다가 js/vendor/jq-flush.js가 jQuery.ready로 넘긴다(2026-10-20 속도).
       og_title = 공유 미리보기 제목(없으면 <title>), og_card_alt = og_image가 1200×630 공유 카드(scripts/og_card.py)일 때 그림 설명(2026-11-05)."""
    p = '../' * depth
    D = '' if sync_js else ' defer'
    seo = ['<meta name="robots" content="max-image-preview:large">']   # 큰 미리보기 허용(SEO-GOOGLE §3-5) — noindex 메타와 공존
    d = None
    if description:
        d = description if len(description) <= 150 else description[:149].rstrip() + '…'
        seo.append(f'<meta name="description" content="{E(d)}">')
    if canonical:
        seo.append(f'<link rel="canonical" href="{canonical}">')
        seo.append(f'<meta property="og:title" content="{E(og_title or title)}">')
        if d:
            seo.append(f'<meta property="og:description" content="{E(d)}">')
        seo.append(f'<meta property="og:url" content="{canonical}">')
        seo.append('<meta property="og:type" content="website">')
        seo.append('<meta property="og:site_name" content="캐치플로">')
        seo.append('<meta property="og:locale" content="ko_KR">')
        seo.append(f'<meta property="og:image" content="{og_image or DEFAULT_OG}">')
        if og_card_alt:   # 공유 카드(JPEG 1200×630) — 크기를 밝혀 두면 카톡·페이스북이 큰 미리보기로 바로 그린다
            seo.append('<meta property="og:image:type" content="image/jpeg">')
            seo.append('<meta property="og:image:width" content="1200">')
            seo.append('<meta property="og:image:height" content="630">')
            seo.append(f'<meta property="og:image:alt" content="{E(og_card_alt)}">')
        seo.append('<meta name="twitter:card" content="summary_large_image">')
    seo_block = '\n    '.join(seo)
    return f'''<!doctype html>
<html lang="ko">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1.0,minimum-scale=1.0,maximum-scale=1.0, user-scalable=yes">
    <title>{E(title)}</title>
    {seo_block}
    {VERIFY_META}
    {GA4}
    {CLARITY}
    {extra_head}
    <link rel="icon" type="image/svg+xml" href="{p}img/favicon.svg">
    <link rel="apple-touch-icon" href="{p}img/favicon.svg">
    {font_loader(p)}
    <link rel="stylesheet" href="{p}css/site.css?v={V("css/site.css")}">
    <link rel="stylesheet" href="{p}css/pc.css?v={V("css/pc.css")}" media="(min-width:770px)">
    <script>window.CF_BUILD='{BUILD}';window.CF_IMGV='{V("img/mascot")}';window.$=window.jQuery=function(f){{(window.__cfq=window.__cfq||[]).push(f);}};</script>
    <script src="{p}js/backnav.js?v={V("js/backnav.js")}"{D}></script>
    <script src="{p}js/common.js?v={V("js/common.js")}" defer></script>
    <script src="{p}js/vendor/jquery-3.7.1.min.js?v={V("js/vendor/jquery-3.7.1.min.js")}"{D}></script>
    <script src="{p}js/vendor/jq-flush.js?v={V("js/vendor/jq-flush.js")}" defer></script>
    <script src="{p}js/swiper.js?v={V("js/swiper.js")}" defer></script>
    <script>window.CF_SB={{url:'{SUPABASE_URL}',key:'{SUPABASE_ANON}'}};window.CF_PRICE_BANDS={json.dumps({'wd': [[c, l] for c, l, _, _ in PRICE_BANDS], 'we': [[c, l] for c, l, _, _ in PRICE_BANDS_WE]}, ensure_ascii=False)};window.CF_AREAS={json.dumps(AREAS, ensure_ascii=False)};window.CAT_KO={CAT_KO_JSON};</script>
    <script src="{p}js/engage.js?v={V("js/engage.js")}" defer></script>
    <script src="{p}js/recommend.js?v={V("js/recommend.js")}"{D}></script>
</head>
<body>
<div id="wrapper">'''

FOOT = '''</div>
</body>
</html>'''

def build_footer(depth=0, root=None):
    """공통 미니 푸터 (LEGAL-SOFTEN §2-b). 전 생성 페이지에 삽입. about·전체 호텔 목록(SEO-CRAWL §3-3)·정정창구 링크.
       root: 링크 접두사를 직접 줄 때(404는 어느 깊이에서도 서빙되므로 '/')."""
    p = root if root is not None else (('../' * depth) or './')
    return f'''
    <footer id="site-foot">
        <div class="foot-note" data-nosnippet>캐치플로의 실망 확률·항목 점수는 공개된 투숙객 리뷰를 AI로 분석한 <b>참고용 통계 의견</b>이에요. 특정 업소의 객관적 품질을 단정하지 않아요.</div>
        <div class="foot-links"><a href="{p}about">캐치플로 소개·산출 방법</a> · <a href="{p}hotels">전체 호텔 목록</a> · <a href="{p}privacy">개인정보 처리방침</a> · <a href="mailto:{CONTACT_EMAIL}">정정·이의제기</a></div>
        <div class="foot-copy">ⓒ 2026 CATCHFLAW</div>
    </footer>'''

# 메뉴 시트 아이콘 24(선 1.75, DESIGN-SYSTEM-V3 §6-5 아이콘 행) — 이모지 대신 SVG
_MI = '<svg width="24" height="24" viewBox="0 0 24 24" fill="none" aria-hidden="true">{}</svg>'
_MS = 'stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"'
MENU_ICO = {
    'home': _MI.format(f'<path d="M4 10.5 12 4l8 6.5V19a1 1 0 0 1-1 1h-4.5v-5.5h-5V20H5a1 1 0 0 1-1-1v-8.5Z" {_MS}/>'),
    'recommend': _MI.format(f'<path d="M12 4.5 13.9 9l4.6.4-3.5 3 1.1 4.6L12 14.6 7.9 17l1.1-4.6-3.5-3 4.6-.4L12 4.5Z" {_MS}/>'),
    'search': _MI.format(f'<circle cx="11" cy="11" r="6.5" {_MS}/><path d="m16 16 4 4" {_MS}/>'),
    'compare': _MI.format(f'<rect x="3.5" y="5" width="7" height="14" rx="1.5" {_MS}/><rect x="13.5" y="5" width="7" height="14" rx="1.5" {_MS}/>'),
    'recent': _MI.format(f'<circle cx="12" cy="12" r="8" {_MS}/><path d="M12 7.5V12l3 2" {_MS}/>'),
    'about': _MI.format(f'<circle cx="12" cy="12" r="8" {_MS}/><path d="M12 11v5M12 8h.01" {_MS}/>'),
}

def site_header(depth=1, back=None, search=True, is_home=False, menu=True, actions='', back_cls=''):
    """F36+F40+F45: 전 페이지 공통 헤더(좌 back·중앙 로고·우 햄버거)+메뉴 바텀 시트(PC 가로 메뉴와 같은 5링크, v3 §5-8 ⑨).
    back=None(홈)이면 back 아이콘 대신 스페이서 → 로고 중앙 유지. 메뉴 JS는 jQuery 비의존(CF.sheet, backnav.js)."""
    p = '../' * depth
    home = p or './'
    # PC 전용 헤더 검색(pc.css에서만 표시) — 상세·비교·허브 등에서 바로 다른 호텔을 찾게(Tripadvisor·Klook 헤더 패턴)
    dh_search = (f'<form class="dh-search" action="{p}search" method="get" role="search">'
                 f'<input type="search" name="q" placeholder="{CITY["ko"]} 호텔명 검색" aria-label="호텔 검색">'
                 '<button type="submit" aria-label="검색"><svg width="18" height="18" viewBox="0 0 20 20" fill="none"><circle cx="9" cy="9" r="6" stroke="currentColor" stroke-width="1.8"/><path d="m13.5 13.5 3.5 3.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg></button></form>'
                 if search else '')
    back_slot = (f'<a class="dh-back{back_cls}" href="{back}" aria-label="뒤로가기"><img src="{p}img/back_b.svg" alt="뒤로가기"></a>'
                 if back else '<span class="dh-back dh-back-empty" aria-hidden="true"></span>')
    if not menu:
        # 상세(v3 §6-7, 4A): 뒤로 · 로고 · 공유·비교(actions). 햄버거·메뉴 시트 없음 — 로고가 홈, PC는 dh-nav
        return f'''<div class="det-header det-header--detail">
                {back_slot}
                <a class="dh-logo" href="{home}" aria-label="CATCHFLAW 홈"><img src="{p}img/logo.svg" alt="CATCHFLAW"></a>
                {dh_search}
                <nav class="dh-nav" aria-label="주요 메뉴">
                    <a href="{home}">홈</a>
                    <a href="{p}recommend">맞춤형 추천</a>
                    <a href="{p}search">호텔 검색</a>
                    <a href="{p}compare">호텔 비교</a>
                    <a href="{p}recent">최근 본 호텔</a>
                    <a href="{p}about">산출 방법</a>
                </nav>
                <div class="dh-acts">{actions}</div>
            </div>'''
    if is_home: back_slot = ''   # 홈(v3 §6-7): 왼쪽 로고 + 오른쪽 메뉴 원 — 뒤로 자리 없음(.dh-home)
    return f'''<div class="det-header{' dh-home' if is_home else ''}">
                {back_slot}
                <a class="dh-logo" href="{home}" aria-label="CATCHFLAW 홈"><img src="{p}img/logo.svg" alt="CATCHFLAW"></a>
                {dh_search}
                <nav class="dh-nav" aria-label="주요 메뉴">
                    <a href="{home}">홈</a>
                    <a href="{p}recommend">맞춤형 추천</a>
                    <a href="{p}search">호텔 검색</a>
                    <a href="{p}compare">호텔 비교</a>
                    <a href="{p}recent">최근 본 호텔</a>
                    <a href="{p}about">산출 방법</a>
                </nav>
                <button type="button" class="dh-menu" aria-label="전체 메뉴" aria-haspopup="dialog" aria-controls="site-menu"><span></span><span></span><span></span></button>
            </div>
            <div class="ov" data-ov="bottom" id="site-menu" role="dialog" aria-modal="true" aria-labelledby="site-menu-t" hidden>
                <div class="ov-dim"></div>
                <section class="ov-panel ov-w-md">
                    <header class="ov-head ov-head--info"><button type="button" class="ov-close" aria-label="닫기"></button><h2 class="ov-title" id="site-menu-t">메뉴</h2></header>
                    <nav class="ov-body ov-menu" aria-label="전체 메뉴">
                        <a href="{home}">{MENU_ICO["home"]}<span>홈</span></a>
                        <a href="{p}recommend">{MENU_ICO["recommend"]}<span>맞춤형 추천</span></a>
                        <a href="{p}search">{MENU_ICO["search"]}<span>호텔 검색</span></a>
                        <a href="{p}compare">{MENU_ICO["compare"]}<span>호텔 비교</span></a>
                        <a href="{p}recent">{MENU_ICO["recent"]}<span>최근 본 호텔</span></a>
                        <a href="{p}about">{MENU_ICO["about"]}<span>산출 방법</span></a>
                    </nav>
                </section>
            </div>
            <script>
            (function(){{
                var m = document.getElementById('site-menu'), b = document.querySelector('.dh-menu');
                if (!m || !b) return;
                b.addEventListener('click', function(e){{ e.preventDefault(); CF.sheet.open(m, {{opener: b}}); }});
                // 메뉴에서 다른 페이지로: 시트가 쌓은 뒤로가기 버퍼를 새 페이지로 바꿔 끼움(뒤로가기 = 이 페이지)
                m.addEventListener('click', function(e){{
                    var a = e.target.closest('a[href]');
                    if (!a || e.metaKey || e.ctrlKey || e.shiftKey) return;
                    e.preventDefault(); location.replace(a.href);
                }});
            }})();
            </script>'''

def kr_n_map(kr_stats):
    """pid → 최근 1년 한국인 리뷰 수 (수요 신호). 없으면 0."""
    out = {}
    for (pid, period), r in kr_stats.items():
        if period != '1y': continue
        try: out[pid] = int(float(r.get('kr_n') or 0))
        except (TypeError, ValueError): pass
    return out

def man_txt(krw):
    """원화 → '약 34만원' (표시 만원 반올림). None이면 ''."""
    return f'약 {max(1, round(krw / 10_000))}만원' if krw else ''

def price_card_html(meta, weekend=False):
    """카드 가격 줄 정본 (DESIGN-SYSTEM-V3 §6-4): '평일 약 <b>13만원</b>' — 카드에선 '1박'을 뺀다(상세 하단 바·결정 카드엔 '2인 1박' 유지).
    weekend=True(와이드 카드)면 뒤에 ' · 주말 약 34만원'(.seg, 굵게 안 함). 평일만 있으면 평일만, 주말만('주말 약 …')이면 그대로. 근거 없으면 ''.
    홈·상세 대안·최근 본·허브 카드 공용, 검색 statLine(JS)은 같은 규칙(pt·ptw)."""
    pt = meta.get('price_txt') or ''
    if not pt: return ''
    base = re.sub(r'(\d[\d,]*만원)', r'<b>\1</b>', E(pt))
    we = man_txt(meta.get('price_we')) if (weekend and meta.get('price_we') and pt.startswith('평일')) else ''
    return base + (f' <span class="seg hcard-we">· 주말 {we}</span>' if we else '')

def area_tag(meta):
    """지역 태그 (FEEDBACK-2610 §1): AREAS 반경 안에 드는 지역 중 중심이 가장 가까운 곳의 짧은 이름
    (하카타역·텐진·나카스·기온). 반경 밖이면 ''."""
    lat, lng = meta.get('latitude'), meta.get('longitude')
    if not lat or not lng: return ''
    best = None
    for a in AREAS:
        d = haversine_km(float(lat), float(lng), a['lat'], a['lng'])
        if d <= a['r'] and (best is None or d < best[0]):
            best = (d, a['ko'].split('·')[0])
    return best[1] if best else ''

def station_short(meta):
    """카드용 역 도보 문구 '텐진역 도보 3분'. 도보 30분 초과·좌표 없음이면 ''."""
    ns = nearest_station(meta.get('latitude'), meta.get('longitude'))
    return f'{ns[0]} 도보 {ns[1]}분' if ns else ''

def worst_cat_of(h):
    """주의·위험 구간인 최다 불만 대분류(점수형 6개 중). 없으면 None."""
    c = max(SCORED_CATS, key=lambda c: h['cats'][c]['score'])
    return c if h['cats'][c]['band'] in ('warning', 'danger') else None

def why_line(pid, h):
    """와이드 카드 ③줄 사유 (§6-4): '한국인 리뷰 202건 (37%) · 주로 소음 불만'. 위험(위험 확실 포함)이면 한국인 건수 대신
       '● 위험 · 주로 소음 불만'(등급어 600). 평균 대비 말('평균의 절반 이하' 등)은 쓰지 않는다. 사유줄은 와이드 카드에만(캐러셀·그리드엔 없음)."""
    if not h.get('scored'): return ''
    c = CITY.get('crit') or 0
    wc = worst_cat_of(h) if (c and h['p_crit'] / c >= 1.2) else None
    worst = f'<span class="seg">주로 {E(cat_ko(wc))} 불만</span>' if wc else ''
    if badge_key(h) in ('danger', 'lowdanger'):
        parts = ['<span class="seg"><i class="sdot is-danger"></i><b class="hcard-grade">위험</b></span>'] + ([worst] if worst else [])
    else:
        n = KRN.get(pid, 0)
        parts = ([f'<span class="seg">한국인 리뷰 {n}건{(" (" + str(KRR[pid]) + "%)") if pid in KRR else ""}</span>'] if n >= 10 else []) + ([worst] if worst else [])
    if not parts: return ''
    return f'<div class="hcard-meta hcard-why">{" · ".join(parts[:2])}</div>'

def card_name(title):
    """좁은 자리(카드·비교 머리·최근 본)용 이름: 뒤에 붙은 영문 괄호 병기를 뺀다 — '더 로얄 파크 호텔 후쿠오카 (The Royal Park…'처럼
    잘리면 한글만 보이게(2026-10-10 사용자 결정). 상세 제목·검색 매칭은 원래 이름 그대로."""
    t = re.sub(r'\s*\([^)]*[A-Za-z][^)]*\)\s*$', '', str(title or '')).strip()
    return t if len(t) >= 3 else str(title or '')

def short_name(title):
    """칩·비교 카드용 짧은 이름: 앞 '호텔 '·뒤 ' 호텔'·도시명 제거 (3자 미만이 되면 원래 이름)."""
    t = re.sub(r'^호텔\s+', '', card_name(title))
    t2 = re.sub(r'\s*' + re.escape(CITY['ko']) + r'\s*', ' ', t).strip()
    t2 = re.sub(r'\s+호텔$', '', t2).strip()
    return t2 if len(t2) >= 3 else t

def load_pairs():
    f = os.path.join(ROOT, 'scripts', 'compare_pairs.json')
    try: return json.load(open(f, encoding='utf-8'))['pairs']
    except Exception: return []

def resolve_pairs(hotels_meta, H):
    """compare_pairs.json의 정규식 쌍 → [(pid_a, pid_b)] (둘 다 채점 호텔). 순서 유지·중복 제거."""
    out, seen = [], set()
    def find(rx):
        for p, m in hotels_meta.items():
            if p in H and H[p]['scored'] and re.search(rx, m['title']): return p
        return None
    for a, b in load_pairs():
        pa, pb = find(a), find(b)
        if pa and pb and pa != pb and (pa, pb) not in seen:
            seen.add((pa, pb)); out.append((pa, pb))
    return out

PAIR_SV_MIN = 1500     # 두 호텔 모두 월 검색 1,500회 이상 (상위 약 40%)
PAIR_KRN_MIN = 30      # 두 호텔 모두 최근 1년 한국인 리뷰 30건 이상
PAIR_PRICE_RATIO = 1.3 # 평일 가격 차이 1.3배 이내
PAIR_KM = 1.2          # 직선 1.2km 이내 (같은 동네)

def auto_pairs(hotels_meta, H, k=12):
    """검색량 기반 비교 쌍 (2026-10-10): 한국인이 많이 찾는(검색량·한국인 리뷰) 호텔 중 가격·위치가 비슷한 쌍.
       두 호텔의 검색량 중 작은 쪽이 큰 쌍부터 고르되 한 호텔은 한 쌍에만, 보여주는 순서는 실망 확률 차이가 큰 쌍부터
       (비슷한 두 곳 중 어디가 덜 실망스러운지가 고객에게 가장 쓸모 있는 정보). 검색량 파일이 없으면 빈 목록."""
    import itertools
    if not SV: return []
    pool = [p for p, m in hotels_meta.items()
            if p in H and H[p]['scored'] and H[p].get('ranked') and SV.get(p, 0) >= PAIR_SV_MIN
            and KRN.get(p, 0) >= PAIR_KRN_MIN and m.get('krw') and m.get('latitude')]
    cands = []
    for a, b in itertools.combinations(pool, 2):
        ma, mb = hotels_meta[a], hotels_meta[b]
        if max(ma['krw'], mb['krw']) / min(ma['krw'], mb['krw']) > PAIR_PRICE_RATIO: continue
        if haversine_km(float(ma['latitude']), float(ma['longitude']), float(mb['latitude']), float(mb['longitude'])) > PAIR_KM: continue
        cands.append((min(SV[a], SV[b]), a, b))
    cands.sort(reverse=True)
    used, sel = set(), []
    for _, a, b in cands:
        if a in used or b in used: continue
        used |= {a, b}
        sel.append((a, b) if H[a]['p_crit'] <= H[b]['p_crit'] else (b, a))   # 실망 확률 낮은 쪽을 왼쪽에
        if len(sel) >= k: break
    sel.sort(key=lambda ab: -abs(H[ab[0]]['p_crit'] - H[ab[1]]['p_crit']))
    return sel

def vs_verdict(pa, pb, hotels_meta, H):
    """비교 카드 결론 1줄 (HOME-CONCEPT §2.1 · FEEDBACK-2610 §2.2): 둘 다 위험 → '두 곳 다 평균보다 실망이 잦아요',
    차이 < 평균의 0.3배면 '비슷해요', 1.5배 이상이면 'N배 낮아요'. 반환 (문구 HTML, 낮은 쪽 pid|None)."""
    a, b = H[pa]['p_crit'], H[pb]['p_crit']
    c = CITY.get('crit') or 1e-9
    if H[pa]['badge'][0] == 'danger' and H[pb]['badge'][0] == 'danger':
        return '두 곳 다 평균보다 실망이 잦아요', None
    if abs(a - b) < 0.3 * c:
        return '실망 확률이 비슷해요', None
    lo = pa if a <= b else pb
    r = max(a, b) / max(min(a, b), 1e-9)
    name = E(short_name(hotels_meta[lo]['title']))
    if r >= 1.5:
        return f'<span class="seg">{name}{josa_iga(name)}</span> <span class="seg">실망 확률 {r:.1f}배 낮아요</span>', lo
    return f'<span class="seg">{name}{josa_iga(name)}</span> <span class="seg">실망 확률이 낮아요</span>', lo

def vs_sub(pa, pb, win, hotels_meta, H):
    """비교 카드 결론 상자의 보조 문장과 상자 톤 (FEEDBACK-2610 §2.2). 반환 (문장 HTML, 'ok'|'bad')."""
    c = CITY.get('crit') or 1e-9
    ha, hb = H[pa], H[pb]
    def nm(p): return E(short_name(hotels_meta[p]['title']))
    def worst(p): return worst_cat_of(H[p])
    if ha['badge'][0] == 'danger' and hb['badge'][0] == 'danger':
        cats = [x for x in dict.fromkeys([worst(pa), worst(pb)]) if x]
        return (f'주로 {"·".join(E(cat_ko(x)) for x in cats)} 불만이에요' if cats else ''), 'bad'
    if win is None:                                    # 차이가 평균의 0.3배 미만 — 비슷해요
        if ha['p_crit'] <= SAFE_MULT * c and hb['p_crit'] <= SAFE_MULT * c:
            return '둘 다 평균보다 실망이 적어요', 'ok'
        if ha['p_crit'] >= 1.2 * c and hb['p_crit'] >= 1.2 * c:   # 가정: 둘 다 평균보다 높으면 '평균 수준'이라 쓰지 않는다
            return '둘 다 평균보다 실망이 많은 편이에요', 'ok'
        return f'둘 다 {CITY["ko"]} 평균 수준이에요', 'ok'
    lose = pb if win == pa else pa
    ln, wc = nm(lose), worst(lose)
    if H[lose]['badge'][0] == 'danger':                # 한쪽만 위험 — 상자는 이긴 쪽 기준(ok), 진 쪽 주의 안내
        return (f'<span class="seg">{ln}{josa_eun(ln)} 주의가 필요해요</span>'
                + (f'{DSEP}<span class="seg">주로 {E(cat_ko(wc))} 불만</span>' if wc else '')), 'ok'
    if wc:
        return f'<span class="seg">{ln}{josa_eun(ln)}</span> <span class="seg">주로 {E(cat_ko(wc))} 불만이에요</span>', 'ok'
    if H[lose]['p_crit'] <= SAFE_MULT * c:
        return f'<span class="seg">{ln}도</span> <span class="seg">평균보다 실망이 적어요</span>', 'ok'
    return f'<span class="seg">{ln}도</span> <span class="seg">평균 수준이에요</span>', 'ok'

def vs_topic(pa, pb, hotels_meta):
    """비교 카드 주제 한 줄: 두 호텔의 지역(같으면 '텐진', 다르면 '하카타역 vs 텐진') + 같은 가격대면 밴드."""
    def area_of(p):   # 반경 안에 드는 지역 중 중심이 가장 가까운 곳 (나카스 호텔이 텐진 반경에도 걸려 '텐진'으로 붙던 문제)
        m = hotels_meta[p]
        if not m.get('latitude'): return None
        la, lo = float(m['latitude']), float(m['longitude'])
        hits = sorted((haversine_km(la, lo, a['lat'], a['lng']), a['ko'].split('·')[0]) for a in AREAS if _in_area(m, a))
        return hits[0][1] if hits else None
    a, b = area_of(pa), area_of(pb)
    if a and b and a != b: return f'{a} vs {b}'                 # 지역이 다르면 그 자체가 주제
    area = a or b
    ba, bb = hotels_meta[pa].get('band'), hotels_meta[pb].get('band')
    band = ba[1] if (ba and bb and ba[0] == bb[0]) else None
    parts = [x for x in (area, band) if x]
    return (' · '.join(parts) + ' 숙소') if parts else '숙소 비교'

# 도시 타일 사진 출처(위키미디어 공용, 전부 CC0·퍼블릭 도메인 — 출처 표기 의무 없음, 기록용). 480px 썸네일 → 4:3 크롭·채도 0.82·보라 톤 12% 보정
#   kyoto.jpg ← https://commons.wikimedia.org/wiki/File:20181110_Fushimi_Inari_Torii_1.jpg (CC0, Balon Greyjoy)
#   fukuoka.jpg ← https://commons.wikimedia.org/wiki/File:Clear_as_sky,sharp_as_light_(4727941548).jpg (CC0, Lmadcap from Tokyo, Japan)
#   okinawa.jpg ← https://commons.wikimedia.org/wiki/File:Okinawa_Emerald_Beach.JPG (Public domain, Abasaa)
#   osaka.jpg ← https://commons.wikimedia.org/wiki/File:Osaka-jo_Castle_Evening_2024-07.jpg (CC0, Mr.ちゅらさん)
#   sapporo.jpg ← https://commons.wikimedia.org/wiki/File:Sapporo_TV_Tower_20070812.jpg (Public domain, hwoarang17)
#   tokyo.jpg ← https://commons.wikimedia.org/wiki/File:Tokyo_Tower_and_Roppongi_Hills_Mori_Tower_seen_from_Hamamatsucho.jpg (CC0, Syced)
HOME_CITIES = [('후쿠오카', 'fukuoka', True), ('도쿄', 'tokyo', False), ('오사카', 'osaka', False), ('교토', 'kyoto', False), ('삿포로', 'sapporo', False), ('오키나와', 'okinawa', False)]   # 홈 도시 줄 — 열린 도시는 True. 사진 = img/city/{slug}.jpg(위키미디어 공용 CC0·퍼블릭 도메인, 2026-10-11 톤 보정)

def pop_row_html(hotels_meta, H, n=8):
    """홈 히어로 '많이 찾는 호텔' 칩 줄(UX-2611 D, 2026-11-05): 네이버 월간 검색량(SV, kw_volume.py) 상위 n곳 → 상세.
       예전 도시 줄(후쿠오카 + 준비 중 5칸 사진 타일, city_row_html)은 누를 데가 하나뿐이라 뺐다 — 사진 img/city/는 그대로 둔다."""
    pool = [p for p in hotels_meta if p in H and H[p]['scored'] and SV.get(p)]
    pool.sort(key=lambda p: -SV[p])
    chips = []
    for p in pool[:n]:
        nm = re.sub(r'\s*\(.*?\)', '', hotels_meta[p]['title']).strip()   # '더 로얄 파크 호텔 후쿠오카 (The Royal Park Hotel Fukuoka)' → 괄호 제거
        chips.append(f'<a class="pop-chip" href="{hotel_url(p)}" data-ga="home_pop">{E(nm)}</a>')
    if not chips: return ''
    return f'<div class="pop-row" role="group" aria-label="많이 찾는 호텔"><span class="pop-lab">많이 찾는</span>{"".join(chips)}</div>'

def vs_card(pa, pb, hotels_meta, H, depth=0):
    """홈 비교 카드 1장 (v3 §7-1): 주제(메타 글자) · 사진 2장 + VS · 이름·평점 2열 · 실망 확률 / 한국인 리뷰 / 1박 평일 행
    (A값 | 라벨 | B값) · 1px 선 아래 결론 16/600 + 보조 문장 14 → compare 프리셋 링크. 상자 안 상자 없음 — 이긴 쪽 '실망 확률' 값만 형광펜(--hl)."""
    root = '../' * depth
    verdict, win = vs_verdict(pa, pb, hotels_meta, H)
    sub, tone = vs_sub(pa, pb, win, hotels_meta, H)
    def w(p): return ' is-win' if p == win else ''
    def pic(p):
        m = hotels_meta[p]
        return f'<span class="vs-pic"><img src="{img_path(p, m, depth)}" alt="{E(m["title"])}" width="300" height="225" loading="lazy"></span>'
    def col(p):
        m = hotels_meta[p]
        return (f'<span class="vs-col"><span class="vs-n">{E(short_name(m["title"]))}</span>'
                f'<span class="vs-g"><img src="{root}img/star.svg" alt="" width="14" height="14">{fmt_score(m.get("total_score"))} ({m.get("reviews_count") or 0:,})</span></span>')
    def val(p, kind):
        h, m = H[p], hotels_meta[p]
        if kind == 'p': return f'<b class="vs-v vs-p{w(p)}">{pct(h["p_crit"])}%</b>'
        if kind == 'kr':
            n = KRN.get(p, 0)
            return (f'<span class="vs-v">{n}건{("<span class=vs-r>" + str(KRR[p]) + "%</span>") if p in KRR else ""}</span>'
                    if n >= 10 else '<span class="vs-v vs-none">리뷰 10건 미만</span>')
        pt = m.get('price_txt') or ''
        if not pt: return '<span class="vs-v vs-none">가격 정보 없음</span>'
        return f'<span class="vs-v">{E(pt[3:] if pt.startswith("평일 ") else pt)}</span>'
    def row(label, kind):
        return f'<div class="vs-r">{val(pa, kind)}<span class="vs-k">{label}</span>{val(pb, kind)}</div>'
    end_cls = ' is-bad' if tone == 'bad' else ''
    return f'''<a class="vs-card" data-ga="vs_card" href="{root}compare?ids={pa},{pb}">
        <div class="vs-topic">{E(vs_topic(pa, pb, hotels_meta))}</div>
        <div class="vs-pics">{pic(pa)}<span class="vs-badge">VS</span>{pic(pb)}</div>
        <div class="vs-heads">{col(pa)}{col(pb)}</div>
        <div class="vs-rows">
            {row('실망 확률', 'p')}
            {row('한국인 리뷰', 'kr')}
            {row('1박 평일', 'pr')}
        </div>
        <div class="vs-end{end_cls}"><b class="vs-verdict">{verdict}</b>{f'<span class="vs-sub">{sub}</span>' if sub else ''}</div>
    </a>'''

def stars_label(meta):
    """카드용 성급 표기: '3성급 호텔'·'캡슐 호텔'만. 구글이 그냥 '호텔'로 준 12곳은 빈 값(카드에 '· 호텔'이 떠서 어색)."""
    st = str(meta.get('hotel_stars') or '')
    return st if (any(ch.isdigit() for ch in st) or '캡슐' in st) else ''

# 배지 상태표 정본 (DESIGN-SYSTEM-V3 §6-3 · UI-STANDARDS §1·§5·§18). 사진 위 배지(.photo-badge)·글 속 태그(.tag)·검색 JS(bandChip, window.BADGE_STATES로 주입)가 공용.
#   dot = 상태 점 색 클래스(''=중립 --ink-3, None=점 없음) · photo = 사진 위 글자(점 + 13/700 --ink) · tag = 글 속 태그 · grade = 카드 글줄에 쓰는 등급어('위험'만) · sr = 읽어 주는 등급어
#   위험·주의·양호·리뷰 적음·분석 준비 중의 뜻은 그대로 — 등급어는 사진 위 배지에서 빠지는 대신 카드 글줄('● 위험 · …')·sr 텍스트·지도 범례가 맡는다.
BADGE_STATES = {
    'danger':    {'dot': 'is-danger',  'photo': '실망 확률 {p}%',  'tag': '위험 · 실망 확률 {p}%', 'grade': '위험', 'sr': '위험, '},
    'warning':   {'dot': 'is-warning', 'photo': '실망 확률 {p}%',  'tag': '주의 · 실망 확률 {p}%', 'grade': '',     'sr': '주의, '},
    'safe':      {'dot': 'is-safe',    'photo': '실망 확률 {p}%',  'tag': '양호 · 실망 확률 {p}%', 'grade': '',     'sr': '양호, '},
    'low':       {'dot': '',           'photo': '리뷰 적음',        'tag': '리뷰 적음',             'grade': '',     'sr': ''},
    'lowdanger': {'dot': 'is-danger',  'photo': '위험 · 리뷰 적음', 'tag': '위험 · 리뷰 적음',      'grade': '위험', 'sr': ''},   # 리뷰 적음이어도 위험이 확실하면(UI-STANDARDS §5 소비자 보호) 위험 유지
    'none':      {'dot': None,         'photo': '분석 준비 중',     'tag': '분석 준비 중',          'grade': '',     'sr': ''},
}

def badge_key(h):
    """호텔 → BADGE_STATES 키. 위험인데 최근 1년 리뷰 100건 미만(순위 제외)이면 'lowdanger'."""
    if not h['scored']: return 'none'
    band = h['badge'][0]
    return 'lowdanger' if (band == 'danger' and not h['ranked']) else band

def badge_html(h, kind='photo'):
    """kind='photo': 사진 위 흰 알약 1개(.photo-badge, 사진당 1개) · kind='tag': 글 속 상태 태그(.tag — 상세 제목 위·검색 목록)."""
    k = badge_key(h)
    st = BADGE_STATES[k]
    p = pct(h['p_crit']) if h['scored'] else ''
    dot = '' if st['dot'] is None else '<i class="sdot' + (' ' + st['dot'] if st['dot'] else '') + '"></i>'
    if kind == 'tag':
        return f'<span class="tag">{dot}{E(st["tag"].replace("{p}", str(p)))}</span>'
    sr = f'<span class="blind">{st["sr"]}</span>' if st['sr'] else ''
    return f'<span class="photo-badge">{dot}{sr}{E(st["photo"].replace("{p}", str(p)))}</span>'

def img_path(pid, meta, depth=0):
    p = '../' * depth
    if meta.get('r2_img'):
        return thumb(meta['r2_img'])                # R2 절대 URL — 카드는 썸네일(_s)
    if meta.get('local_img'):
        return f'{p}img/hotels/{pid}.jpg?v={V(f"img/hotels/{pid}.jpg")}'   # img/hotels/*·mascot·city·히어로는 _headers 1년 캐시 → 참조에 내용 해시
    return f'{p}img/placeholder.svg'

def fmt_score(v):
    try: return f'{float(v):.1f}'
    except (TypeError, ValueError): return '-'

def card_rating(meta):
    """'★ 4.5' — 평점이 없으면 ''. 건수는 와이드 카드만('★ 4.5 (1,537)', card_rate)."""
    try: g = float(meta.get('total_score') or 0)
    except (TypeError, ValueError): g = 0
    return f'★ {g:.1f}' if g > 0 else ''

def card_rate(meta):
    """와이드 카드 이름 오른쪽 '★ 4.5 (1,537)' (UI-STANDARDS §1 카드 평점)."""
    r = card_rating(meta)
    return f'{r} ({meta.get("reviews_count") or 0:,})' if r else ''

def hotel_card(pid, meta, h, depth=0, extra='', kind='carousel', rank=None, li_cls='swiper-slide', idx=None):
    """호텔 카드 .hcard (DESIGN-SYSTEM-V3 §6-4) — kind: carousel(홈·상세 대안, 20:19) · grid(최근 본, 1:1) · wide(허브, 4:3).
    글줄: ① 이름 15/600(최대 2줄) → ② 메타 15 --ink-3 → ③ 가격 15(숫자 700, 맨 아래 정렬).
      carousel·grid ② '★ 4.5 · 나카스'(위험이면 '● 위험 · ★ 4.5', 지역 생략 — 151px 카드 폭에 안 들어감)
      wide ① 오른쪽 '★ 4.5 (1,537)' · ② '하카타역 도보 5분 · 3성급' · ③ 사유(why_line) · ④ 가격 '평일 약 13만원 · 주말 약 34만원'
    extra: 글 맨 아래 한 줄(상세 '약점 맞춤 대안'의 비교 줄 등). rank: 허브 순위(잉크 원 24).
    idx: 캐러셀 안 순번 — CAROUSEL_EAGER(3) 이상이면 사진을 data-src로 미루고 js/common.js가 채운다(2026-10-21 속도). 세로 목록(wide·grid)은 loading=lazy로 충분."""
    p = '../' * depth
    wide = kind == 'wide'
    danger = badge_key(h) in ('danger', 'lowdanger')
    rating, area = card_rating(meta), area_tag(meta)
    if wide:
        sub = ' · '.join(x for x in (station_short(meta) or area, stars_label(meta)) if x)
        head = f'<div class="hcard-head"><h3 class="hcard-name">{E(card_name(meta["title"]))}</h3><span class="hcard-rate">{E(card_rate(meta))}</span></div>'
        meta_html = (f'<div class="hcard-meta">{E(sub)}</div>' if sub else '') + why_line(pid, h)
        price = price_card_html(meta, weekend=True)
    else:
        head = f'<h3 class="hcard-name">{E(card_name(meta["title"]))}</h3>'
        if danger: line = f'<i class="sdot is-danger"></i><b class="hcard-grade">위험</b>' + (f' · {rating}' if rating else '')
        else: line = ' · '.join(x for x in (rating, E(area)) if x)
        meta_html = f'<div class="hcard-meta">{line}</div>' if line else ''
        price = price_card_html(meta)
    rank_html = f'<span class="cnt">{rank}</span>' if rank else ''
    src = img_path(pid, meta, depth)
    img_attr = f'src="{BLANK_GIF}" data-src="{src}"' if (kind == 'carousel' and idx is not None and idx >= CAROUSEL_EAGER) else f'src="{src}"'
    return f'''<li class="{li_cls}" data-pid="{pid}">
        <a href="{hotel_url(pid, depth)}" class="hcard hcard--{kind}" data-ga="home_card">
            <div class="hcard-photo"><img {img_attr} alt="{E(meta['title'])}" width="600" height="450" loading="lazy">{badge_html(h)}{rank_html}</div>
            <div class="hcard-body">
                {head}
                {meta_html}
                {f'<div class="hcard-price">{price}</div>' if price else ''}
                {extra}
            </div>
        </a>
    </li>'''

# ── 상세 주소 슬러그 (SEO-CRAWL-DESIGN §2): /hotels/ChIJ… → /hotels/hotel-monterey-fukuoka. 옛 pid 주소는 _redirects 301 ──
#    바뀌는 건 '페이지 주소'뿐 — data/q·data/fe 파일명, CF_PID, data-cmp-id·cf_recent·compare?ids=, GA4 hotel_id는 pid 그대로
SLUG = {}          # pid → 슬러그. ensure_slugs()가 빌드 시작 때 scripts/slugs.json에서 채운다
SLUGS_FILE = os.path.join(ROOT, 'scripts', 'slugs.json')
AFFIL_FILE = os.path.join(ROOT, 'scripts', 'affiliate.json')   # 제휴 링크 정본(pid → {agoda: 세시간전 3ha.in 링크, name}, git 추적)
def load_affiliate():
    """2026-11-05 아고다 제휴(세시간전) — 사용자가 수기로 만든 호텔별 링크 94곳. 있으면 상세 CTA가 아고다로(rel=sponsored), 없으면 구글 지도 검색.
       링크를 더 만들면 이 파일에 pid 키로 추가하고 다시 빌드. 같은 호텔 링크가 둘이면 하나만 쓴다(수수료 추적 tag는 링크마다 다름)."""
    try:
        return json.load(open(AFFIL_FILE, encoding='utf-8'))
    except FileNotFoundError:
        return {}
AFFIL = load_affiliate()
SLUG_MIN = 8       # 자동 슬러그 최소 길이 — 이보다 짧으면(일본어 이름 → 'mk' 등) 빌드를 멈추고 사람이 정한다

def slugify(s):
    """영문 이름 → 슬러그: NFKD → ASCII 밖 제거(전각 '９'→'9', 'Ⅲ'→'III', 일본어·기호 제거) → 소문자 → [^a-z0-9]+ → '-' → 앞뒤 '-' 제거."""
    t = unicodedata.normalize('NFKD', str(s or '')).encode('ascii', 'ignore').decode('ascii').lower()
    return re.sub(r'[^a-z0-9]+', '-', t).strip('-')

def ensure_slugs(hotels_meta):
    """슬러그 정본 scripts/slugs.json(pid → slug, git 추적)을 읽고, 없는 호텔만 규칙대로 더해 파일을 다시 쓴다(SEO-CRAWL §2-1).
       이미 있는 pid는 절대 바꾸지 않는다(호텔명이 바뀌어도 — 색인·외부 링크 보존). 원문 = hotels_index.json의 en(s는 sub_title이라 쓰지 않음).
       결과가 비거나 8자 미만이면 자동으로 정하지 않고 빌드를 멈춘다 → slugs.json에 직접 적는다. 겹치면 나중 것에 -2, -3.
       새로 더해지면 빌드 산출물과 함께 커밋한다(주간 배치 편입 호텔)."""
    try:
        cur = json.load(open(SLUGS_FILE, encoding='utf-8'))
    except FileNotFoundError:
        cur = {}
    bad = sorted(s for s in cur.values() if not re.fullmatch(r'[a-z0-9]+(?:-[a-z0-9]+)*', str(s)))
    dup = sorted(s for s, k in Counter(cur.values()).items() if k > 1)
    if bad or dup:
        raise SystemExit(f'빌드 중단: scripts/slugs.json 형식 오류 — 허용 밖 글자 {bad} · 중복 {dup}')
    try:
        en = {r['id']: r.get('en') for r in json.load(open(os.path.join(SRC, 'hotels_index.json'), encoding='utf-8'))}
    except Exception:
        en = {}
    used, added, short = set(cur.values()), {}, []
    for pid in sorted(p for p in hotels_meta if p not in cur):   # 새 호텔끼리는 pid 순(빌드마다 같은 결과)
        s = slugify(en.get(pid))
        if len(s) < SLUG_MIN:
            short.append((pid, hotels_meta[pid].get('title'), en.get(pid), s))
            continue
        base, k = s, 2
        while s in used:
            s, k = f'{base}-{k}', k + 1
        used.add(s)
        added[pid] = s
    if short:
        print('슬러그를 자동으로 정할 수 없는 호텔 — scripts/slugs.json에 직접 적어 주세요(영문 소문자·숫자·하이픈):')
        for pid, t, e, s in short:
            print(f'  "{pid}": "…"   ← {t} · en={e!r} · 자동={s!r}')
        raise SystemExit(f'빌드 중단: 슬러그 미정 {len(short)}곳')
    if added:
        cur.update(added)
        with open(SLUGS_FILE, 'w', encoding='utf-8', newline='\n') as f:
            f.write(json.dumps(dict(sorted(cur.items())), ensure_ascii=False, indent=1) + '\n')
        print(f'슬러그 새로 정함 {len(added)}곳 → scripts/slugs.json (빌드 산출물과 함께 커밋)')
    SLUG.clear()
    SLUG.update(cur)

def hotel_url(pid, depth=0):
    """상세 페이지 상대 주소 — 상세로 가는 href는 전부 이 함수로 만든다."""
    return f'{"../" * depth}hotels/{SLUG[pid]}'

def hotel_abs(pid):
    """상세 페이지 절대 주소(canonical·og:url·JSON-LD·사이트맵·허브 ItemList)."""
    return f'{BASE}/hotels/{SLUG[pid]}'

def hotel_row(pid, meta, h, depth=0, ga=''):
    """한 줄 호텔 행 .hrow (SEO-CRAWL-DESIGN §3-1 · UI-STANDARDS §18-5 목록 행) — 허브 '나머지 N곳'·'리뷰가 적은 호텔'·전체 목록 공용.
       이름(링크, 행 전체가 눌림) + 메타 '텐진역 도보 3분 · 3성급 호텔 · 실망 확률 2% 적어요 · 평일 약 14만원'.
       상자·배지·보라 없음 — 등급은 색이 아니라 판정어 글자로(적어요·평균 수준·잦아요·많아요, 리뷰 적음·분석 준비 중)."""
    if not h['scored']:
        prob = '분석 준비 중'
    else:
        k, p = badge_key(h), pct(h['p_crit'])
        ratio = h['p_crit'] / (CITY.get('crit') or 1e-9)
        if k == 'safe': prob = f'실망 확률 <b>{p}%</b> 적어요'
        elif k == 'warning': prob = f'실망 확률 <b>{p}%</b> {"평균 수준" if ratio < 1.15 else "잦아요"}'
        elif k == 'danger': prob = f'실망 확률 <b>{p}%</b> 많아요'
        elif k == 'lowdanger': prob = f'실망 확률 <b>{p}%</b> 많아요 · 리뷰 적음'   # 리뷰 적음이어도 위험이 확실하면 위험 판정 유지(UI-STANDARDS §5)
        else: prob = f'실망 확률 <b>{p}%</b> · 리뷰 적음'
    # 메타 = [위치 · 성급] {DSEP} [실망 확률 판정 · 가격] — 모바일은 두 묶음이 두 줄(구분점이 줄 끝에 매달리지 않게, UI-STANDARDS §15), PC는 한 줄
    seg = lambda xs: ' · '.join(f'<span class="seg">{x}</span>' for x in xs if x)
    where = seg([E(station_short(meta) or area_tag(meta)), E(stars_label(meta))])
    what = seg([prob, E(meta.get('price_txt') or '')])
    _ga = f' data-ga="{ga}"' if ga else ''
    return (f'<li class="hrow"><a class="hrow-name" href="{hotel_url(pid, depth)}"{_ga}>{E(card_name(meta["title"]))}</a>'
            f'<span class="hrow-meta">{where + DSEP if where else ""}{what}</span></li>')

# ───────────────────────── index ─────────────────────────
def ai_reviews_total():
    """AI가 실제로 읽은 글 리뷰 수(agg_reviewlevel.analyzed 합) — 'AI가 N건 분석' 문구용. 별점만 리뷰는 제외."""
    return sum(r['analyzed'] for r in json.load(open(os.path.join(SRC, 'agg_reviewlevel.json'), encoding='utf-8')))

def build_index(hotels_meta, H, quotes, col_index=()):
    scored = [p for p in H if H[p]['scored'] and p in hotels_meta]  # hotels_meta가 rec_excluded 제외 → scored도 자동 제외
    ranked = [p for p in scored if H[p]['ranked']]   # 추천·랭킹 모수 = 최근 1년 리뷰 RANK_MIN 이상 (2026-10 표본 공정성)
    _total = sum(r['n'] for r in json.load(open(os.path.join(SRC, 'agg_denom.json'), encoding='utf-8')))
    total_reviews_txt = f"{round(_total/10000)}만"   # 동적: 수집 리뷰 총수 (별점만 리뷰 포함, 예: 6만)
    ai_reviews_txt = f"{round(ai_reviews_total()/10000)}만"   # AI가 읽은 글 리뷰 수 (예: 3만) — 'AI가 분석' 문구는 이 값


    # 추천순(rec_score) — 실망 확률 단독 정렬은 한국인이 안 가는 조용한 호텔을 1위에 올렸다(RECOMMEND-PRICE-DESIGN §2.4).
    rec_pool = sorted((p for p in ranked if p in REC), key=lambda p: -REC[p])
    best = [p for p in rec_pool if H[p]['badge'][0] != 'danger'][:8]              # 홈 추천은 위험 배지 제외
    # 숨겨진 보석: 한국인 비중이 낮지만(25% 미만 — 미야코·블라섬처럼 실망 확률 최저권인데 한국인 비중이 낮은 곳, 수요 혼합 신호에선 뒤로 밀리는 곳) 실망 확률·평점이 좋은 곳 (2026-10-10, 50건 미만 → 비율 기준)
    gems = [p for p in rec_pool if (KRN.get(p, 0) / max(H[p].get('text_1y') or 0, 1)) < 0.25 and H[p]['p_crit'] <= SAFE_MULT * (CITY.get('crit') or 0)
            and bayes_rating(hotels_meta[p].get('total_score'), hotels_meta[p].get('reviews_count')) >= 4.2][:8]   # 조용히 좋은 곳(인기 가중 상쇄)
    # 2026-10-10 '벌레·냄새 리뷰가 많은 숙소'(경고 목록) → 우리가 건수로 세는 안심 목록. 조건 = 최근 1년 0건(검색 '한 번도 없어야'와 같은 숫자),
    # 순서 = 추천순(위험 배지 제외). 카드 아래에 근거 한 줄
    _safe_pool = [p for p in rec_pool if H[p]['badge'][0] != 'danger']
    _rcs = {p: (rare_counts(p, H[p], quotes) or {}) for p in _safe_pool}
    no_roach = [p for p in _safe_pool if _rcs[p].get('roach', 1) == 0 and _rcs[p].get('bedbug', 1) == 0][:8]
    no_mold = [p for p in _safe_pool if H[p]['cats'][SUB_CAT['곰팡이']]['subs']['곰팡이'].get('count_1y', 1) == 0][:8]

    def slider(title, pids, href=None, note='', lead=''):   # note = 카드 아래 근거 한 줄(안심 목록), 호텔마다 다르면 {pid: 글} · lead = 카드 줄 위 영상
        """홈 캐러셀 섹션 (v3 §6-6): 18/700 제목(+ href가 있으면 셰브론, 줄 전체가 링크) → 12 → 카드. 설명 없음."""
        note_of = lambda p: note.get(p, '') if isinstance(note, dict) else note
        cards = '\n'.join(hotel_card(p, hotels_meta[p], H[p], extra=(f'<div class="hcard-note">{note_of(p)}</div>' if note_of(p) else ''), idx=i) for i, p in enumerate(pids))
        t = (f'<h2 class="title" data-ga-title><a class="head-link" href="{href}" data-ga="home_more">{title}</a></h2>' if href else
             f'<h2 class="title" data-ga-title>{title}</h2>')   # 섹션 제목은 h2(SEO-GOOGLE §3-2) — CSS는 .title/.head-link 클래스 기준
        return f'''<div class="hotel-list init" data-ga-block>
            <div class="head">{t}<span class="slider-nav"><button type="button" class="sn-prev" aria-label="이전 호텔"></button><button type="button" class="sn-next" aria-label="다음 호텔"></button></span></div>
            {lead}
            <div class="list hotel-slider"><ul class="swiper-wrapper">{cards}</ul></div>
        </div>'''

    # 아이와 함께 묵기 좋은 숙소(2026-12-25): 영상이 올라오면(videos.json) 히어로 바로 아래 맨 위로, 그 전에는 추천 줄 다음
    kids, kids_video = family_picks(hotels_meta, H), family_guide.video_for('home')
    kids_block = f'''<article class="section sec-2 sec-kids">
                {slider('아이와 함께 묵기 좋은 숙소', [p for p, _ in kids], './best/family', family_guide.home_notes(kids), family_guide.video_card(kids_video, ga='home_video'))}
            </article>''' if kids and any(s == 'best/family' for s, _ in col_index) else ''
    kids_top, kids_low = (kids_block, '') if kids_video else ('', kids_block)

    # 가격대별 추천: 구간이 5개로 늘어 슬라이더를 쌓지 않고 탭 하나로 (10만원 미만은 검색 가격 필터로 — 2026-10-10 사용자 결정 유지)
    tabs, panes = [], []
    for code, label, lo, hi in PRICE_BANDS:
        if code == 'b1': continue
        pids = sorted((p for p in ranked if hotels_meta[p].get('band') and hotels_meta[p]['band'][0] == code),
                      key=lambda p: -REC.get(p, 0))[:8]
        if len(pids) < 3: continue
        on = not tabs
        tabs.append(f'<button type="button" class="pt-tab{" on" if on else ""}" data-pt="{code}" aria-pressed="{"true" if on else "false"}">{label}</button>')
        cards = '\n'.join(hotel_card(p, hotels_meta[p], H[p], idx=i) for i, p in enumerate(pids))
        panes.append(f'<div class="list hotel-slider pt-pane" data-pt="{code}"{"" if on else " hidden"}><ul class="swiper-wrapper">{cards}</ul></div>')
    price_sliders = (f'''<div class="hotel-list price-tabs init" data-ga-block>
            <div class="head"><h2 class="title" data-ga-title>평일 가격대별 추천</h2></div>
            <div class="pt-tabs" role="group" aria-label="평일 가격대">{''.join(tabs)}</div>
            {''.join(panes)}
        </div>''' if tabs else '')

    # 동네·동행·테마별 허브 칩 (FEEDBACK-2610 §3): 3줄(라벨 + 가로 스크롤 칩), 홈 마지막 블록. 생성된 허브만 노출 — 순서는 COLLECTIONS
    col_chips = ''
    if col_index:
        rows = []
        for row, label in COL_ROWS:
            items = [(slug, name) for slug, name in col_index if COL_BY_SLUG.get(slug, {}).get('row') == row]
            if not items: continue
            chips = ''.join(f'<a class="chip-go hub-home-chip" data-ga="collection_chip" href="./{E(slug)}">{E(COL_BY_SLUG[slug].get("chip") or name)}</a>' for slug, name in items)
            rows.append(f'<div class="hub-home-row"><div class="hh-label">{label}</div><div class="hub-home-chips">{chips}</div></div>')
        _n_all = sum(1 for pid in hotels_meta if pid in H)
        col_chips = f'''<article class="section sec-collections">
                <div class="home-collections init" data-ga-block>
                    <div class="head"><h2 class="title" data-ga-title>동네·동행·테마별로 보기</h2></div>
                    {''.join(rows)}
                    <a class="btn-gray btn-block hl-all" data-ga="all_hotels" href="./hotels">호텔 전체 목록 {_n_all}곳</a>
                </div>
            </article>'''

    # 블록 2: 지금 한국인이 가장 많이 고민하는 비교 (카페 'A vs B' 151/1000건) — HOME-CONCEPT §2.1
    # 카페 최다 비교 4쌍은 그대로, 보여주는 순서만 '실망 확률 차이가 큰 쌍 먼저' — '비슷해요' 카드가 앞에 오면 비교할 거리가 없어 보임
    _gap = lambda pr: max(H[pr[0]]['p_crit'], H[pr[1]]['p_crit']) / max(min(H[pr[0]]['p_crit'], H[pr[1]]['p_crit']), 1e-6)
    vs_cards = ''.join(vs_card(pa, pb, hotels_meta, H) for pa, pb in sorted(PAIRS[:4], key=_gap, reverse=True))
    vs_block = f'''<article class="section sec-vs">
                <div class="home-vs init" data-ga-block>
                    <div class="head"><h2 class="title" data-ga-title><em>많이 찾는</em> 호텔끼리 <em>비교</em></h2>
                    </div>
                    <div class="vs-list">{vs_cards}</div>
                </div>
            </article>''' if vs_cards else ''
    gems_slider = slider('숨겨진 보석 같은 곳', gems) if len(gems) >= 3 else ''

    n_live = sum(1 for pid in hotels_meta if pid in H)   # 상세 생성되는 호텔 수
    home_ld = _jsonld({'@context':'https://schema.org','@graph':[
        {'@type':'WebSite','@id':WEBSITE_ID,'name':'캐치플로','alternateName':'CATCHFLAW','url':f'{BASE}/','inLanguage':'ko',
         'publisher':{'@id':ORG_ID}, 'potentialAction':{'@type':'SearchAction',
         'target':{'@type':'EntryPoint','urlTemplate':f'{BASE}/search?q={{search_term_string}}'},
         'query-input':'required name=search_term_string'}},
        org_ld()]})
    html_out = head('캐치플로 — 후쿠오카 호텔 후기·단점 분석과 실망 확률',   # 브랜드 검색이 느니 브랜드가 앞(SEO-GOOGLE §3-1)
        description=f'{CITY["ko"]} 호텔 {n_live}곳의 실제 리뷰를 AI로 분석해 실망 확률을 알려드려요. '
                    '청결·냄새·소음·객실·직원·위치 6개 항목과 안전 신호를 예약 전에 확인하세요.',
        canonical=f'{BASE}/', extra_head=home_ld) + f'''
    <link rel="preconnect" href="https://unpkg.com" crossorigin>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" media="print" onload="this.media='all'">
    <noscript><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"></noscript>''' + site_header(0, search=False, is_home=True) + f'''
    <main id="container">
        <section id="main">
            <article class="section sec-1">
                <div class="search-box init" data-ga-block>
                    <picture class="hero-bg" aria-hidden="true"><source media="(min-width:1100px)" srcset="./img/home_bg_pc.jpg?v={V("img/home_bg_pc.jpg")}"><img src="./img/home_bg_otter_m.webp?v={V("img/home_bg_otter_m.webp")}" srcset="./img/home_bg_otter_m_720.webp?v={V("img/home_bg_otter_m_720.webp")} 720w, ./img/home_bg_otter_m.webp?v={V("img/home_bg_otter_m.webp")} 960w" sizes="(min-width:390px) 390px, 100vw" width="960" height="1120" alt="" fetchpriority="high" decoding="async"></picture>
                    <div class="title" data-ga-title>
                        <h1 class="tit hero-title">리뷰 대신 다 읽고<br><span class="hero-key">실망 확률</span>로<br>알려드려요</h1>
                        <picture class="hero-mascot" aria-hidden="true"><source media="(min-width:1100px)" srcset="./img/mascot/otter-look-pc.webp"><img src="data:image/gif;base64,R0lGODlhAQABAAAAACH5BAEKAAEALAAAAAABAAEAAAICTAEAOw==" width="640" height="763" alt="" decoding="async"></picture>
                    </div>
                    <form class="input" action="./search" method="get" autocomplete="off">
                        <input type="text" name="q" id="hero-q" placeholder="{CITY['ko']} 호텔 이름으로 검색">
                        <button type="submit"><img src="./img/search.svg" alt="검색"></button>
                        <div class="ac-box" id="ac-box" hidden></div>
                    </form>
                    {pop_row_html(hotels_meta, H)}
                    <a href="./recommend" class="btn-airec btn-brand btn-block" data-ga="hero_rec"><span>내 성향에 딱 맞는 호텔 추천받기</span></a>
                </div>
            </article>
            {kids_top}
            {vs_block}
            <article class="section sec-2 sec-rec">
                {slider('한국인이 찾고 실망은 적은 숙소', best, href='./search')}
            </article>
            {kids_low}
            <article class="section sec-intro" id="home-intro" data-ga-block>
                <div class="intro-row">
                    <div class="intro-item" data-intro="calc">
                        <a class="intro-card" href="./about" data-ga="intro_calc">
                            <span class="ic-txt"><b class="ic-tit" data-ga-title>실망 확률은 어떻게 계산할까요?</b><span class="ic-sub">리뷰를 어떻게 읽고 세는지 알려드려요</span><span class="ic-link">산출 방법 보기</span></span>
                            <span class="ic-art">{mascot_scene('report', './', 'ic-mascot', 'ic-scene', lazy=True, small=True)}</span>
                        </a>
                        <button type="button" class="btn-icon btn-icon--photo ic-close" aria-label="안내 닫기"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
                    </div>
                    <div class="intro-item" data-intro="rec">
                        <a class="intro-card" href="./recommend" data-ga="intro_rec">
                            <span class="ic-txt"><b class="ic-tit">나에게 맞는 호텔을 찾고 있나요?</b><span class="ic-sub">못 참는 것만 고르면 리뷰로 골라 드려요</span><span class="ic-link">맞춤형 추천 받기</span></span>
                            <span class="ic-art">{mascot_scene('look', './', 'ic-mascot', 'ic-scene', lazy=True, small=True)}</span>
                        </a>
                        <button type="button" class="btn-icon btn-icon--photo ic-close" aria-label="안내 닫기"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
                    </div>
                </div>
            </article>
            <script>(function(){{   // 닫은 카드는 다시 안 띄움(cf_intro_x = 닫은 카드 목록, 예전 '1'은 산출 방법 카드). 둘 다 닫으면 줄째 숨김
                var sec = document.getElementById('home-intro'), K = 'cf_intro_x', x = [];
                try {{ var v = localStorage.getItem(K); x = v === '1' ? ['calc'] : JSON.parse(v || '[]'); }} catch(e) {{}}
                function sync(){{ var left = 0; [].forEach.call(sec.querySelectorAll('.intro-item'), function(it){{ it.hidden = x.indexOf(it.dataset.intro) >= 0; if (!it.hidden) left++; }}); sec.hidden = !left; sec.classList.toggle('is-single', left === 1); }}
                sync();
                sec.addEventListener('click', function(e){{
                    var b = e.target.closest('.ic-close'); if (!b) return;
                    var k = b.closest('.intro-item').dataset.intro; if (x.indexOf(k) < 0) x.push(k);
                    try {{ localStorage.setItem(K, JSON.stringify(x)); }} catch(e) {{}}
                    sync(); if (typeof gtag === 'function') gtag('event', 'intro_card_close', {{card: k}});
                }});
            }})();</script>
            <article class="section sec-map">
                <div class="home-map init">
                    <div class="head"><h2 class="title">지도로 한눈에</h2>
                    </div>
                    <div class="map-wrap"><div id="map"></div>
                        <div class="map-legend">
                            <span class="lg safe">양호</span><span class="lg warning">주의</span><span class="lg danger">위험</span><span class="lg none">준비 중</span>
                        </div>
                    </div>
                </div>
            </article>
            <article class="section sec-2">
                {price_sliders}
                {gems_slider}
                {slider('바퀴벌레 안심 숙소', no_roach, './search?no=roach,bedbug', '<span class="seg">바퀴벌레·빈대 0건</span> <span class="seg">최근 1년 기준</span>') if len(no_roach) >= 3 else ''}
                {slider('곰팡이 제로 숙소', no_mold, None, '<span class="seg">곰팡이 0건</span> <span class="seg">최근 1년 기준</span>') if len(no_mold) >= 3 else ''}
                <script>
                    $(function(){{
                        $(document).on('click', '.price-tabs .pt-tab', function(){{   // 가격대 탭 전환
                            var c = $(this).data('pt'), $w = $(this).closest('.price-tabs');
                            $w.find('.pt-tab').removeClass('on').attr('aria-pressed', 'false'); $(this).addClass('on').attr('aria-pressed', 'true');
                            $w.find('.pt-pane').prop('hidden', true).filter('[data-pt="'+c+'"]').prop('hidden', false);
                            var sw = $w.find('.pt-pane[data-pt="'+c+'"]').get(0); if (sw && sw.swiper) sw.swiper.update();
                            if (typeof gtag === 'function') gtag('event', 'price_tab', {{band: c}});
                        }});
                        $('.hotel-slider').each(function(i, el){{
                            new Swiper(el, {{slidesPerView:'auto', spaceBetween:12, observer:true, observeParents:true}});
                        }});
                        // PC(≥1100): 슬라이더가 가로 스크롤 줄이라 제목 오른쪽 이전·다음 원이 한 화면 폭만큼 넘긴다 (모바일은 버튼 숨김·터치 스와이프)
                        $('.hotel-list').each(function(){{
                            var $l = $(this), el = $l.find('.hotel-slider')[0], $p = $l.find('.sn-prev'), $n = $l.find('.sn-next');
                            if (!el || !$p.length) return;
                            function upd(){{ $p.prop('disabled', el.scrollLeft < 4); $n.prop('disabled', el.scrollLeft + el.clientWidth > el.scrollWidth - 4); }}
                            $p.add($n).on('click', function(){{ el.scrollBy({{left: (this === $n[0] ? 1 : -1) * el.clientWidth * 0.8, behavior: 'smooth'}}); }});
                            $(el).on('scroll', upd); $(window).on('resize', upd); upd();
                        }});
                    }});
                </script>
            </article>
            {col_chips}
        </section>
    </main>
    <script>
    function hurl(h){{ return './hotels/' + (h.u || h.id); }}   // 상세 주소 = 슬러그(u, SEO-CRAWL §2) — 데이터에 없으면 pid(301로 이어짐)
    // ───── 홈 데이터(호텔 199곳 JSON 83KB)·검색 자동완성·지도(leaflet 42KB)는 첫 화면 뒤에 — 검색창 터치/포커스, 지도 영역 600px 근접, 로드 뒤 2.5초 중 먼저 오는 때(2026-10-20 속도) ─────
    (function(){{
        var state = 0, cbs = [];   // 0 대기 · 1 받는 중 · 2 완료
        var SRC = ['./data/index.js?v={BUILD}', './data/search_index.js?v={BUILD}', './js/search-ac.js?v={V("js/search-ac.js")}', 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'];
        function flush(){{ state = 2; var c = cbs; cbs = []; c.forEach(function(f){{ try {{ f(); }} catch (e) {{ if (window.console) console.error(e); }} }}); }}
        window.cfHomeLoad = function(cb){{
            if (cb) cbs.push(cb);
            if (state === 2) {{ flush(); return; }}
            if (state === 1) return;
            state = 1;
            var left = SRC.length;
            SRC.forEach(function(src){{ var s = document.createElement('script'); s.src = src; s.async = false; s.onload = s.onerror = function(){{ if (--left === 0) flush(); }}; document.body.appendChild(s); }});
        }};
        var q = document.getElementById('hero-q');
        if (q) ['focus', 'pointerdown', 'touchstart'].forEach(function(e){{ q.addEventListener(e, function(){{ window.cfHomeLoad(); }}, {{once: true, passive: true}}); }});
        var m = document.getElementById('map');
        if (m && 'IntersectionObserver' in window) {{ var io = new IntersectionObserver(function(en){{ if (en.some(function(x){{ return x.isIntersecting; }})) {{ io.disconnect(); window.cfHomeLoad(); }} }}, {{rootMargin: '600px'}}); io.observe(m); }}
        function late(){{ setTimeout(function(){{ window.cfHomeLoad(); }}, 2500); }}
        if (document.readyState === 'complete') late(); else window.addEventListener('load', late);
    }})();
    // ───── 메인: 지도 (한국어 라벨 타일) ───── 데이터·leaflet이 받아진 뒤 실행(cfHomeLoad 콜백)
    window.cfHomeLoad(function(){{
        if (!window.L || !window.HOTELS || !document.getElementById('map')) return;
        var BAND_COLOR = {{safe:CF.tok('--safe'), warning:CF.tok('--warning'), danger:CF.tok('--danger')}};
        var map = L.map('map', {{scrollWheelZoom: false}}).setView([33.5902, 130.4017], 13);
        // 팝업이 열리면 범례를 숨긴다 — 범례(.map-legend)는 Leaflet 지도 판(z 400) 밖이라 z로는 팝업 아래에 둘 수 없음(P0a)
        map.on('popupopen popupclose', function(e){{ var w = map.getContainer().closest('.map-wrap'); if (w) w.classList.toggle('is-pop', e.type === 'popupopen'); }});
        L.tileLayer('https://{{s}}.google.com/vt/lyrs=m&x={{x}}&y={{y}}&z={{z}}&hl=ko',
            {{maxZoom: 19, subdomains: ['mt0','mt1','mt2','mt3'], attribution: '&copy; Google'}}).addTo(map);
        map.on('click', function(){{ map.scrollWheelZoom.enable(); }});
        var pts = [];
        HOTELS.forEach(function(h){{
            if (h.lat == null) return;
            var col = (h.band && BAND_COLOR[h.band]) || CF.tok('--ink-3');
            var mk = L.circleMarker([h.lat, h.lng], {{radius: 8, color: CF.tok('--surface-card'), weight: 2, fillColor: col, fillOpacity: 0.95}}).addTo(map);
            var chip = h.p != null
                ? '<span class="tag"><i class="sdot" style="background:' + col + '"></i>실망 확률 ' + h.p + '%</span>'
                : '<span class="tag">분석 준비 중</span>';
            mk.bindPopup('<div class="map-pop"><b>' + h.name + '</b>'
                + '<div class="pop-meta">★ ' + (h.g ? h.g.toFixed(1) : '-') + ' (' + h.rc.toLocaleString() + ')'
                + (h.pt ? ' · ' + h.pt : '') + '</div>' + chip
                + '<a class="pop-link" href="' + hurl(h) + '">상세 보기 →</a></div>');
            pts.push([h.lat, h.lng]);
        }});
        // 화면 맞춤은 도심 기준: 중앙값에서 5km 밖 외곽 호텔은 맞춤에서만 제외(마커는 그대로) — 검색 지도와 동일
        var med = function(a){{ a = a.slice().sort(function(x, y){{ return x - y; }}); return a[Math.floor(a.length / 2)]; }};
        var mLat = med(pts.map(function(p){{ return p[0]; }})), mLng = med(pts.map(function(p){{ return p[1]; }}));
        var core = pts.filter(function(p){{ return Math.abs(p[0] - mLat) * 111 <= 5 && Math.abs(p[1] - mLng) * 93 <= 5; }});
        var fit = core.length >= pts.length * 0.8 ? core : pts;
        if (fit.length) map.fitBounds(fit, {{padding: [24, 24], maxZoom: 14}});
    }});

    // ───── 메인 검색: 자동완성(CFAutocomplete) + 구글맵 URL 인식 ─────
    $(function(){{
        var $q = $('#hero-q'), $box = $('#ac-box');
        function norm(s){{ return (s||'').toLowerCase().replace(/\\s+/g,''); }}
        // 홈 블록별 클릭 측정 (HOME-CONCEPT §6: 2주 뒤 블록 순서 재조정 근거)
        // 훅은 클래스가 아니라 속성에 건다(DESIGN-SYSTEM-V3 §6-1): data-ga=placement · data-ga-block=블록 · data-ga-title=블록 이름 글자
        $(document).on('click', '[data-ga]', function(){{
            if (typeof gtag !== 'function') return;
            var pl = this.getAttribute('data-ga');
            // 라벨 정규화: 줄바꿈·연속 공백 → 한 칸, 단어 결합자(U+2060, polish_breaks) 제거
            var blk = $(this).closest('[data-ga-block]').find('[data-ga-title]').first().text().replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
            gtag('event', 'home_click', {{placement: pl, block: blk.slice(0, 40), link_url: this.getAttribute('href') || ''}});
        }});
        // 공용 자동완성 엔진 연결 (별칭 인덱스 매칭 · 키보드 · 미매칭 요청행) — 데이터·search-ac.js가 받아진 뒤(검색창 터치가 곧 로드 신호)
        window.cfHomeLoad(function(){{
            if (window.CFAutocomplete) window.CFAutocomplete.attach($q.get(0), {{ hrefPrefix: './hotels/', areaHref: './search?area=' }});
        }});

        $q.closest('form').on('submit', function(e){{
            var v = $q.val().trim();
            // 구글맵 링크: 공용 해석기(js/search-ac.js). 못 읽으면 검색 페이지로 넘기지 않고 드롭다운 안내 유지
            if (window.CFAutocomplete && window.CFAutocomplete.isMapsUrl(v)) {{
                e.preventDefault();
                window.CFAutocomplete.resolveLink(v).then(function(r){{ if (r.hit) location.href = hurl(r.hit); }});   // 공유 짧은 링크는 /api/find가 풀어 준다
            }}
        }});
    }});
    </script>''' + build_footer(0) + FOOT
    return html_out

# ───────────────────────── 404 ─────────────────────────
def build_404():
    """soft-404 해소용 독립 404 페이지. canonical/description 없이 noindex.
       링크는 절대경로(어느 깊이에서도 서빙되므로 상대경로 금지)."""
    return head('페이지를 찾을 수 없어요 | 캐치플로', depth=0,
        extra_head='<meta name="robots" content="noindex">') + site_header(0, back='./') + f'''
    <main id="container"><section class="page-empty">
        <h1 class="page-title">페이지를 찾을 수 없어요</h1>
        <p class="pe-txt">주소가 바뀌었거나 없는 페이지예요.</p>
        {mascot_scene('peek', '/', 'mascot--lg')}
        <div class="pe-btns">
            <a class="btn-brand" href="/">홈으로</a>
            <a class="btn-line" href="/hotels">호텔 전체 보기</a>
        </div>
    </section></main>''' + build_footer(0, root='/') + FOOT

# ───────────────────────── recent (F40) ─────────────────────────
def build_recent(hotels_meta, H):
    """F40-c: 최근 본 호텔 — localStorage(cf_recent 최신순 pid 배열 + cf_recent_ts {pid: 본 시각}, 기록은 js/engage.js) 기반 개인화 페이지.
       v3 §7-5: 큰 제목 + '편집' 알약 · '오늘/어제/이번 주/그 전' 묶음 · 그리드 카드 2열(1:1) · 편집 모드(카드 왼쪽 위 X → 지우면 '되돌리기' 스낵바).
       카드 = hotel_card 그리드(빌드시 전 호텔 숨김 풀 프리렌더 → JS가 기록 순서로 노출, 최대 20). sitemap 제외·noindex."""
    pool = '\n'.join(hotel_card(p, hotels_meta[p], H[p], depth=0, kind='grid', li_cls='recent-li') for p in hotels_meta if p in H)
    return head('최근 본 호텔 | 캐치플로', depth=0,
        extra_head='<meta name="robots" content="noindex">') + site_header(0, back='./') + f'''
    <main id="container">
        <section id="recent">
            <div class="rc-head">
                <h1 class="page-title">최근 본 호텔</h1>
                <button type="button" class="chip-view rc-edit" id="rc-edit" aria-pressed="false" hidden>편집</button>
            </div>
            <div id="recent-groups"></div>
            <div class="page-empty recent-empty" id="recent-empty" hidden>
                <p class="pe-txt">아직 본 호텔이 없어요</p>
                {mascot_scene('wave', './', 'mascot--lg')}
                <div class="pe-btns"><a class="btn-brand" href="./search">호텔 둘러보기</a></div>
            </div>
            <ul id="recent-pool" hidden>{pool}</ul>
        </section>
    </main>
    <script>
    $(function(){{
        var KEY = 'cf_recent', TS = 'cf_recent_ts', LABELS = ['오늘', '어제', '이번 주', '그 전'];
        function readIds(){{ var a = []; try {{ a = JSON.parse(localStorage.getItem(KEY) || '[]'); }} catch (e) {{}} return Array.isArray(a) ? a : []; }}
        function readTs(){{ var o = {{}}; try {{ o = JSON.parse(localStorage.getItem(TS) || '{{}}'); }} catch (e) {{}} return (o && typeof o === 'object') ? o : {{}}; }}
        function save(ids, ts){{ try {{ localStorage.setItem(KEY, JSON.stringify(ids)); localStorage.setItem(TS, JSON.stringify(ts)); }} catch (e) {{}} }}
        var cards = {{}};   // pid → 카드 <li> 마크업 (빌드 때 만들어 둔 숨김 풀)
        $('#recent-pool > li').each(function(){{   // 키 = data-pid(cf_recent의 pid) — href는 슬러그라 pid가 아니다(SEO-CRAWL §2-4)
            var id = this.getAttribute('data-pid');
            if (id) cards[id] = this.outerHTML.replace(/<\\/li>\\s*$/, '<button type="button" class="rc-x" data-rm="' + id + '" aria-label="최근 본 목록에서 지우기"></button></li>');
        }});
        $('#recent-pool').remove();
        var editing = false, $g = $('#recent-groups'), $edit = $('#rc-edit');
        function dayStart(t){{ var d = new Date(t); d.setHours(0, 0, 0, 0); return d.getTime(); }}
        function bucket(t){{ if (!t) return 3; var diff = Math.round((dayStart(Date.now()) - dayStart(t)) / 864e5); return diff <= 0 ? 0 : diff === 1 ? 1 : diff < 7 ? 2 : 3; }}
        function render(){{
            var ts = readTs(), items = readIds().slice(0, 20).filter(function(id){{ return cards[id]; }});
            $('#recent').toggleClass('is-editing', editing && items.length > 0);
            if (!items.length) {{ editing = false; $g.empty(); $edit.prop('hidden', true).text('편집').attr('aria-pressed', 'false').removeClass('on'); $('#recent-empty').prop('hidden', false); return; }}
            $('#recent-empty').prop('hidden', true);
            $edit.prop('hidden', false).text(editing ? '완료' : '편집').attr('aria-pressed', editing ? 'true' : 'false').toggleClass('on', editing);
            var stamped = items.some(function(id){{ return ts[id]; }}), groups = [[], [], [], []];   // 본 시각이 하나도 없으면(예전 기록) 묶음 머리 없이 한 덩어리
            items.forEach(function(id){{ groups[stamped ? bucket(ts[id]) : 3].push(id); }});
            $g.html(groups.map(function(g, i){{
                if (!g.length) return '';
                return '<section class="rc-grp">' + (stamped ? '<h2 class="rc-gt">' + LABELS[i] + '</h2>' : '') + '<ul class="rc-grid">' + g.map(function(id){{ return cards[id]; }}).join('') + '</ul></section>';
            }}).join(''));
        }}
        $edit.on('click', function(){{ editing = !editing; render(); }});
        $g.on('click', '.rc-x', function(){{
            var id = String($(this).data('rm')), ids = readIds(), ts = readTs(), at = ids.indexOf(id), t = ts[id];
            if (at < 0) return;
            ids.splice(at, 1); delete ts[id]; save(ids, ts); render();
            CF.toast('최근 본 목록에서 지웠어요', {{action: {{label: '되돌리기', fn: function(){{
                var a = readIds(), o = readTs(); a.splice(Math.min(at, a.length), 0, id); if (t) o[id] = t; save(a, o); render();
            }}}}}});
        }});
        render();
    }});
    </script>''' + build_footer(0) + FOOT

def abs_img(pid, meta):
    """페이지 깊이와 무관한 썸네일 URL (비교함 localStorage 공유용): R2 절대 → 루트 기준 로컬 → 빈값."""
    if meta.get('r2_img'): return thumb(meta['r2_img'])   # 비교함·비교표 썸네일
    if meta.get('local_img'): return f'/img/hotels/{pid}.jpg?v={V(f"img/hotels/{pid}.jpg")}'
    return ''

# ── '1년 안에 한 번도 없어야' 조건 (FEEDBACK-2610 §6.1) — 검색 인덱스 x·검색 필터·AI 추천이 같은 숫자를 쓴다 ──
ROACH_RX = re.compile(r'바퀴|cockroach|roach|ゴキブリ|蟑螂', re.I)
BEDBUG_RX = re.compile(r'빈대|bed ?bugs?|トコジラミ|南京虫|臭虫', re.I)
NO_KEYS = [('roach', '바퀴벌레'), ('bedbug', '빈대'), ('safe', '보안·안전사고')]   # URL no= 키 → 화면 라벨 (js/recommend.js MUSTS와 동일)

def rare_counts(pid, h, quotes):
    """최근 1년 심각 리뷰 건수: bug = 벌레 소분류 심각(scoring crit_1y, 표시용), safe = 객실 보안 심각(무단 입실·잠금·사생활·대욕장/욕조 부상, 화면 이름 '보안·안전사고'),
    roach·bedbug = 벌레 심각 인용(quotes.json, 호텔·카테고리별 40건 상한 — 하한값이지만 벌레 심각이 40건 넘는 호텔은 없다) 중
    본문에 바퀴벌레·빈대 언급. 동네 분위기는 심각 판정이 0건이라 '밤길'을 약속하지 않도록 safe에서 뺐다(2026-10-10). 채점 안 된 호텔은 None."""
    if not h.get('scored'): return None
    def crit(s): return int(h['cats'][SUB_CAT[s]]['subs'][s].get('crit_1y', 0) or 0)
    cut = str(date.fromisoformat(CITY['asof']) - timedelta(days=365)) if CITY.get('asof') else ''
    roach = bedbug = 0
    for q in quotes.get((pid, SUB_CAT['벌레']), []):
        if q.get('scat') != '벌레' or q.get('grade') != '심각' or str(q.get('pub') or '') < cut: continue
        txt = ' '.join(str(q.get(k) or '') for k in ('quote', 'summary', 'tfull', 'ofull'))
        if ROACH_RX.search(txt): roach += 1
        if BEDBUG_RX.search(txt): bedbug += 1
    bug = crit('벌레')
    cap = (lambda n: min(n, bug) if bug else n)
    return {'bug': bug, 'roach': cap(roach), 'bedbug': cap(bedbug), 'safe': crit('객실 보안')}

# ───────────────────────── compare (P5) ─────────────────────────
CMP_FAQ = [('luggage', '짐 보관'), ('breakfast', '조식'), ('bath', '대욕장·온천'), ('family', '아이 동반')]

def build_compare_data(hotels_meta, H, faq_data, monthly=None, quotes=None):
    """비교 페이지 전용 데이터(window.CF_CMP = {pid: {...}}). 채점 호텔만. 숫자는 전부 실측."""
    out = {}
    for pid, meta in hotels_meta.items():
        h = H.get(pid)
        if not h or not h['scored']: continue
        st = nearest_station(meta.get('latitude'), meta.get('longitude'))
        subs = []
        for c in CATS:
            for sname in SUBS[c]:
                if sname in RARE_SUBS: continue
                n1 = h['cats'][c]['subs'][sname].get('count_1y', 0)
                if n1 > 0 and h['analyzed']:
                    subs.append((n1, sname))
        top = [[SUB_PHRASE[sn], round(n1 / h['analyzed'] * 100, 1), n1] for n1, sn in sorted(subs, reverse=True)[:3]]
        fq = {it.get('t'): ' · '.join((it.get('c') or [])[:2]) for it in (faq_data.get(pid) or []) if it.get('c')}
        # 카테고리별 대표 불만(최근 1년 건수 최다 소분류) — 상단 '아쉬운 점'에 "주로 낡은 시설·고장"처럼 구체적으로
        cw = {}
        for c in CATS:
            best = max(((h['cats'][c]['subs'][sn].get('count_1y', 0), sn) for sn in SUBS[c] if sn not in RARE_SUBS), default=(0, None))
            cw[c] = SUB_PHRASE[best[1]] if best[0] > 0 else ''
        rc = rare_counts(pid, h, quotes or {}) or {}
        out[pid] = {
            'n': meta['title'], 'img': abs_img(pid, meta),
            'u': SLUG[pid],                                 # 상세 주소 슬러그(SEO-CRAWL §2) — 키는 pid 그대로
            'p': pct(h['p_crit']), 'b': h['badge'][0], 'l': h['badge'][1],
            'pt': meta.get('price_txt') or '', 'krw': meta.get('krw'),
            'pw': meta.get('price_we') if (meta.get('price_txt') or '').startswith('평일') else None,   # 주말(금·토 밤) 중앙값 — 가격 그래프
            'rr': {s: [int(h['cats'][SUB_CAT[s]]['subs'][s].get('count_1y', 0) or 0),
                       int(h['cats'][SUB_CAT[s]]['subs'][s].get('crit_1y', 0) or 0)] for s in RARE_SUBS} if h.get('scored') else None,   # 희소 4종 [최근 1년 리뷰, 심각]
            'g': float(meta.get('total_score') or 0), 'rc': meta.get('reviews_count') or 0, 'an': h['analyzed'],
            'lr': not h['ranked'],                          # 리뷰 적음(최근 1년 RANK_MIN 미만) — 순위 아닌 참고용
            'rs': round(REC.get(pid, 0.0), 3),              # 추천순 정렬값(추가 팝업 정렬용, 비노출)
            'la': float(meta['latitude']) if meta.get('latitude') else None,    # 추가 팝업 '비슷한 위치' 필터
            'lo': float(meta['longitude']) if meta.get('longitude') else None,
            'pd': period_label(h, (monthly or {}).get(pid)),   # 수치 기간 ('최근 1년' 또는 수집이 짧으면 '최근 N개월')
            'st': f'{st[0]} 도보 {st[1]}분' if st else '', 'sm': st[1] if st else None,
            'cs': {c: round(h['cats'][c]['score']) for c in CATS},
            'top': top,
            'fq': {k: fq.get(k, '') for k, _ in CMP_FAQ},
            'cn': card_name(meta['title']),                # 비교 머리·추가 목록용(영문 괄호 병기 뺌)
            'sn': short_name(meta['title']),               # 상단 요약용 짧은 이름
            'kn': KRN.get(pid, 0),                         # 최근 1년 한국인 리뷰 수
            'cw': cw,
            'x': {'bug': rc.get('bug', 0), 'safe': rc.get('safe', 0)},   # 최근 1년 심각 리뷰(벌레·객실 보안)
        }
    return out

def build_recommend(hotels_meta, H):
    """맞춤 추천 페이지 (2026-10-10, 바텀시트 마법사 → 페이지 · UI-STANDARDS §8).
       Airbnb 숙소 검색처럼 단계 카드가 쌓이고 지금 단계만 펼쳐진다: 1 도시(후쿠오카로 고른 채 접힘, UX-2611 D) → 2 못 참는 것(+1년 안 0건, 처음 펼침)
       → 3 동네 → 4 1박 예산. 카드는 js/recommend.js가 #rw-steps에 그린다.
       결과 = search.html?rec=1&pr=..(검색 rec 모드, URL 파라미터 불변). 아래 막대: 처음부터 · 추천 호텔 보기."""
    n_live = sum(1 for p in hotels_meta if p in H)
    desc = (f'못 참는 것과 동네·예산만 고르면 {CITY["ko"]} 호텔 {n_live}곳의 리뷰 분석으로 '
            '나에게 맞는 호텔을 골라 드려요.')
    hd = head(f'{CITY["ko"]} 호텔 맞춤형 추천 | 캐치플로', depth=0, description=desc,
              canonical=f'{BASE}/recommend').replace('<body>', '<body data-page="recommend">')
    sh = site_header(0, back='./').replace('href="recommend">', 'href="recommend" aria-current="page">')
    city_js = json.dumps({'code': CITY['code'], 'ko': CITY['ko'], 'n': n_live}, ensure_ascii=False)
    return hd + sh + f'''
    <main id="container">
        <section id="recp">
            <div class="rw-head">
                <h1 class="page-title">맞춤형 추천</h1>
                <p class="rw-desc">못 참는 것만 골라도 돼요{DSEP}<span class="seg">동네·예산까지 고르면 더 정확해요</span></p>
            </div>
            <ol class="rw-steps" id="rw-steps"></ol>
            <p class="rw-how">고른 항목의 불만이 {CITY["ko"]} 평균보다 <span class="nw">적은 호텔부터</span> 보여 드려요</p>
            <div class="rw-bar">
                <button type="button" class="rw-reset-btn">처음부터</button>
                <button type="button" class="rw-go-btn btn-brand">추천 호텔 보기</button>
            </div>
            <div class="rw-loading" hidden>
                {mascot_scene('peek', './', 'mascot--lg mascot--bob')}
                <div class="rw-loading-t">조건에 맞는 호텔을 찾고 있어요</div>
                <div class="rw-loading-d">리뷰 분석 결과로 순서를 매기는 중이에요</div>
            </div>
        </section>
    </main>
    <script>window.CF_REC_CITY = {city_js};</script>''' + build_footer(0) + FOOT

def build_compare():
    """P5 비교 페이지 — ?ids=a,b,c(공유 URL) 또는 localStorage 비교함. 개인화·동적이라 noindex·sitemap 제외."""
    return head('호텔 비교 | 캐치플로', depth=0, extra_head='<meta name="robots" content="noindex">').replace(
        '<body>', '<body data-page="compare">') + site_header(0, back='./search') + f'''
    <main id="container">
        <section id="cmp">
            <h1 class="page-title">호텔 비교</h1>
            <div id="cmp-root"><div class="cmp-empty">불러오는 중…</div></div>
        </section>
    </main>
    <script>window.CF_CMP_RARE = {json.dumps([[s, SUB_PHRASE[s]] for s in ('벌레', '곰팡이', '동네 분위기', '객실 보안') if s in RARE_SUBS], ensure_ascii=False)}; window.CF_CMP_FAQ = {json.dumps(CMP_FAQ, ensure_ascii=False)}; window.CF_CITY_KO = {json.dumps(CITY['ko'], ensure_ascii=False)}; window.CF_CITY_AVG = {pct(CITY.get('crit') or 0)};</script>
    <script src="./data/compare.js?v={BUILD}"></script>
    <script src="./js/compare.js?v={V("js/compare.js")}" data-root="./"></script>
    <script src="./js/compare-page.js?v={V("js/compare-page.js")}"></script>''' + build_footer(0) + FOOT

# ───────────────────────── search ─────────────────────────
def build_search_index(hotels_meta, H, quotes=None):
    items = []
    for pid, meta in hotels_meta.items():
        h = H.get(pid)
        if not h: continue
        # 카테고리별 등급/점수 (필터·정렬용): {대분류: band}, {대분류: 위험도점수}
        cb, cs = {}, {}
        if h['scored']:
            for c in CATS:
                cb[c] = h['cats'][c]['band']
                cs[c] = round(h['cats'][c]['score'])
        items.append({
            'id': pid, 'u': SLUG[pid],             # u = 상세 주소 슬러그(SEO-CRAWL §2). id(pid)는 비교함·필터 키로 그대로
            'name': meta['title'], 'en': meta.get('sub_title') or '',
            'stars': stars_label(meta), 'g': float(meta.get('total_score') or 0),
            'rc': meta.get('reviews_count') or 0,
            'img': thumb(meta.get('r2_img')) or (f'img/hotels/{pid}.jpg?v={V(f"img/hotels/{pid}.jpg")}' if meta.get('local_img') else ''),   # 검색 목록·지도 카드·자동완성 = 썸네일
            'scored': h['scored'],
            'lr': bool(h['scored'] and not h['ranked']),    # 리뷰 적음 → 실망 확률·안심순 정렬에서 뒤로
            'p': pct(h['p_crit']) if h['scored'] else None,
            'band': h['badge'][0] if h['scored'] else None,
            'label': h['badge'][1] if h['scored'] else '분석 준비 중',
            'lat': float(meta['latitude']) if meta.get('latitude') else None,
            'lng': float(meta['longitude']) if meta.get('longitude') else None,
            'pb': meta['band'][0] if meta.get('band') else None,
            'pbw': (price_band(meta['price_we'], PRICE_BANDS_WE) or (None,))[0] if meta.get('price_we') else None,   # 주말 가격대 w1~w4 (AI 추천 '주말 기준')
            'x': rare_counts(pid, h, quotes or {}),   # 1년 심각 건수 {bug, roach, bedbug, safe} — '한 번도 없어야' 조건
            'pt': meta.get('price_txt') or '',
            'ptw': man_txt(meta.get('price_we')) if (meta.get('price_txt') or '').startswith('평일') else '',   # 주말 '약 34만원'
            'ar': area_tag(meta),                # 지역 태그(하카타역·텐진·나카스·기온)
            'st': station_short(meta),           # '텐진역 도보 3분'
            'krw': meta.get('krw'),
            'rs': round(REC.get(pid, 0.0), 3),   # 추천순 정렬값 (화면 비노출)
            'krn': KRN.get(pid, 0),              # 한국인 리뷰 수(1년) — 사유줄
            'krr': KRR.get(pid),                 # 한국인 비율(%, 1년, 10건 이상만) — 사유줄 '(43%)'
            'cb': cb, 'cs': cs,
            'ai': abs_img(pid, meta),          # 비교함 썸네일(깊이 무관)
        })
    return items

def build_search_ac_index(hotels_meta, H):
    """자동완성용 슬림 인덱스 (§7-a): hotels_index.json(이름·토큰) + 계산된 실망확률/밴드. window.CF_IDX 로 노출.
       항목당 {id,u,t,en,al,ar,p,band,krn,pop,tok}. closed/미노출 제외.
       2026-11-04 SEARCH-2611: 표기 조합 keys(≤40)·초성 cho를 뺐다 — js/search-ac.js가 이름을 소리 키로 접어 검색 때 직접 비교한다(336KB → 약 1/4).
       al = scripts/search_aliases.json(사람이 확인한 별칭: 실제 검색어 → 이 호텔, pipeline/search_learn.py가 GA4 search_resolved에서 후보를 모음)."""
    src = os.path.join(SRC, 'hotels_index.json')
    if not os.path.exists(src):
        return '[]'
    raw = json.load(open(src, encoding='utf-8'))
    ap = os.path.join(ROOT, 'scripts', 'search_aliases.json')
    aliases = json.load(open(ap, encoding='utf-8')).get('aliases', {}) if os.path.exists(ap) else {}
    out = []
    for r in raw:
        pid = r['id']
        if r.get('st') == 'closed':
            continue
        h = H.get(pid)
        meta = hotels_meta.get(pid)
        if not h or not meta:            # 사이트 미노출(상세 페이지 없음) 제외
            continue
        al = [a for a in (aliases.get(pid) or []) if a]
        out.append({
            'id': pid,
            'u': SLUG[pid],                  # 상세 주소 슬러그 — 자동완성 링크(js/search-ac.js hrefPrefix + u)
            't': meta['title'],
            'en': r.get('en') or '',         # 영문 이름(로마자 검색)
            **({'al': al} if al else {}),
            'ar': area_tag(meta),            # 자동완성 컴팩트 행 메타 '나카스 · ● 실망 확률 4%'
            'p': pct(h['p_crit']) if h['scored'] else None,
            'band': h['badge'][0] if h['scored'] else None,
            'krn': KRN.get(pid, 0),          # 카드·사유줄과 같은 최근 1년 기준 (hotels_index의 krn은 전체 기간이라 숫자가 달라 보였음)
            'pop': r.get('pop') or 0,
            'tok': (r.get('tok') or [])[:60],   # 파이프라인 토큰(일본어 읽기·표기 사전, pipeline/build_index.py token_keys) — JS가 소리 키로 접는다
        })
    out.sort(key=lambda x: -x['pop'])
    return json.dumps(out, ensure_ascii=False, separators=(',', ':'))

SEARCH_JS = r"""(function(){
    var CITY_KO = '@@CITY_KO@@', CITY_AVG = @@CITY_AVG@@;
    var OTHER = @@KW@@;                       // 미지원 도시 검색어
    var CATS = @@CATS@@;                      // 점수 대분류 6개 [{ko}]
    var PRICE_LABEL = @@PRICES@@;             // {b1:'10만원 미만', …}
    var BADGE_STATES = @@BADGE@@;             // generate.BADGE_STATES(정본)를 주입 — 배지 상태표 1벌
    var AREAS = window.CF_AREAS || [];
    function catName(k){ return (window.CAT_KO && window.CAT_KO[k]) || k; }
    var MUSTS = (window.CFRec && window.CFRec.MUSTS) || [], MUST_BY = (window.CFRec && window.CFRec.mustBy) || {};
    function normNo(a){ return (window.CFRec && window.CFRec.normNo) ? window.CFRec.normNo(a) : []; }
    var $q = $('#q'), $res = $('#results'), $notice = $('#notice'), $lhead = $('#list-head'), $lcount = $('#lh-count');
    var sp = new URLSearchParams(location.search);

    // ───── 상태 ─────
    var F = {area:'', price:'', cats:[], no:[]};   // 적용된 필터 (필터 시트 'N곳 보기'로 확정 · URL ?area=&price=&cat=&no=)
    var sortBy = 'rs', sortCat = '';               // 정렬 (?sort=rs|p|krn|price|g|rc|cat:청결)
    var SORT_LABEL = {rs:'추천순', p:'실망 확률 낮은 순', krn:'한국인 리뷰 많은 순', price:'가격 낮은 순', g:'구글 평점 높은 순', rc:'구글 리뷰 많은 순'};
    var baseList = [];       // 검색+필터 결과 (지도 뷰포트 제외)
    var syncMap = true;      // 지도 이동 시 리스트 연동 on/off
    var mapOpen = false;     // 지도 기본 접힘 — 열렸을 때만 '지도 영역 내' 연동
    var lastQ = '';          // 검색어 측정 중복 방지
    var recMode = false, recShown = [];
    var CAT_KEYS = CATS.map(function(c){ return c.ko; });

    function esc(s){ return String(s == null ? '' : s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }
    function hurl(h){ return './hotels/' + (h.u || h.id); }   // 상세 주소 = 슬러그(u, SEO-CRAWL §2) — 없으면 pid(301로 이어짐)
    function norm(s){ return (s||'').toLowerCase().replace(/\s+/g,''); }
    function km(a1,o1,a2,o2){ var R=6371,p1=a1*Math.PI/180,p2=a2*Math.PI/180,dp=(a2-a1)*Math.PI/180,dl=(o2-o1)*Math.PI/180;
        var x=Math.sin(dp/2)*Math.sin(dp/2)+Math.cos(p1)*Math.cos(p2)*Math.sin(dl/2)*Math.sin(dl/2); return 2*R*Math.asin(Math.sqrt(x)); }
    function areaOf(code){ return AREAS.filter(function(x){ return x.code === code; })[0] || null; }
    function imgSrc(h){ return h.img ? (h.img.indexOf('http') === 0 ? h.img : './' + h.img) : './img/placeholder.svg'; }
    function ga(name, p){
        if (typeof gtag === 'function') gtag('event', name, p || {});
        if (name === 'search' && window.cfPx) cfPx('Search');   // Meta 픽셀 — 검색어는 보내지 않는다
    }

    // ───── 지도 ─────
    var BAND_COLOR = {safe:CF.tok('--safe'), warning:CF.tok('--warning'), danger:CF.tok('--danger')};
    var map = L.map('map', {scrollWheelZoom:false, zoomControl:true}).setView([33.5902,130.4017], 13);
    L.tileLayer('https://{s}.google.com/vt/lyrs=m&x={x}&y={y}&z={z}&hl=ko',
        {maxZoom:19, subdomains:['mt0','mt1','mt2','mt3'], attribution:'&copy; Google'}).addTo(map);
    map.on('click', function(){ map.scrollWheelZoom.enable(); hideCard(); });
    var markers = L.layerGroup().addTo(map), markerById = {}, selId = '';
    // 컨테이너 레이아웃 완료 후 크기 재계산 (초기 0폭 방지) + 리스트 재동기화
    setTimeout(function(){
        if (!mapOpen) return;             // 접힌 상태면 지도 그리기는 열 때(setMap)
        map.invalidateSize();
        if (recMode) return;              // rec 모드는 drawRecMap이 따로 처리
        if (!baseList.length) return;
        var a = areaOf(F.area);
        if (a) { map.setView([a.lat, a.lng], 15, {animate:false}); drawMap(baseList, false); renderVisible(); }
        else { drawMap(baseList, true); }
    }, 80);
    $(window).on('load', function(){ map.invalidateSize(); });

    // 지도 위 떠 있는 카드(핀을 누르면 아래에 뜸) — 호텔 카드 글줄(§6-4)과 같은 문법
    var $mc = $('#map-card'), $mw = $('#map-wrap');
    function bandText(h){
        var k = badgeKey(h), st = BADGE_STATES[k];
        return (st.dot === null ? '' : '<i class="sdot' + (st.dot ? ' ' + st.dot : '') + '"></i>') + st.photo.replace('{p}', h.p);
    }
    function showCard(h, rank){
        var rate = h.g ? '★ ' + h.g.toFixed(1) + ' (' + h.rc.toLocaleString() + ')' : '';
        $mc.html('<a class="hcard hcard--map" href="' + hurl(h) + '">'
            + '<div class="hcard-photo"><img src="' + imgSrc(h) + '" alt="" width="160" height="120"></div>'
            + '<div class="hcard-body"><h3 class="hcard-name">' + (rank ? rank + '위 ' : '') + esc(h.name) + '</h3>'
            + '<div class="hcard-meta">' + bandText(h) + '</div>'
            + '<div class="hcard-meta">' + [rate, h.pt].filter(Boolean).map(function(t){ return '<span class="seg">' + t + '</span>'; }).join(WHY_SEP) + '</div></div></a>'
            + '<button type="button" class="btn-icon btn-icon--photo mc-x" aria-label="닫기"><svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="m3.5 3.5 9 9m0-9-9 9" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>').prop('hidden', false);
        $mw.addClass('is-pop');
        pick(h.id);
    }
    function hideCard(){ $mc.prop('hidden', true).empty(); $mw.removeClass('is-pop'); pick(''); }
    function pick(id){   // 고른 핀은 크게 + 잉크 테두리
        if (selId && markerById[selId] && markerById[selId].setStyle) markerById[selId].setStyle({radius:8, weight:2, color:CF.tok('--surface-card')});
        selId = id;
        var mk = id && markerById[id];
        if (mk && mk.setStyle) { mk.setStyle({radius:12, weight:3, color:CF.tok('--ink')}); mk.bringToFront(); }
    }
    $mc.on('click', '.mc-x', hideCard);

    // 화면 맞춤용 좌표: 중앙값에서 5km 밖 외곽 호텔(시카노시마 등)은 맞춤에서만 제외 — 도심이 작게 보이는 문제 방지
    function fitPts(list){
        var pts = list.filter(function(h){ return h.lat != null; }).map(function(h){ return [h.lat, h.lng]; });
        if (pts.length < 5) return pts;
        var med = function(a){ a = a.slice().sort(function(x,y){ return x-y; }); return a[Math.floor(a.length/2)]; };
        var mLat = med(pts.map(function(p){ return p[0]; })), mLng = med(pts.map(function(p){ return p[1]; }));
        var core = pts.filter(function(p){ return km(mLat, mLng, p[0], p[1]) <= 5; });
        return core.length >= pts.length * 0.8 ? core : pts;
    }
    function drawMap(list, fit){
        markers.clearLayers(); markerById = {}; selId = ''; hideCard();
        list.forEach(function(h){
            if (h.lat == null) return;
            var col = (h.band && BAND_COLOR[h.band]) || CF.tok('--ink-3');
            var mk = L.circleMarker([h.lat,h.lng], {radius:8, color:CF.tok('--surface-card'), weight:2, fillColor:col, fillOpacity:0.95});
            mk.on('click', function(e){ L.DomEvent.stopPropagation(e); showCard(h); });
            markers.addLayer(mk); markerById[h.id] = mk;
        });
        var fp = fitPts(list);
        if (fit && fp.length) { syncMap = false; map.once('moveend', function(){ syncMap = true; renderVisible(); }); map.fitBounds(fp, {padding:[28,28], maxZoom:15}); }
    }

    // ───── 정렬 ─────
    function sortList(arr){
        var a = arr.slice();
        if (sortCat) {   // 항목별 걱정 적은 순 (해당 대분류 위험도 낮은 순)
            a.sort(function(x,y){
                var sx = (x.cs && x.cs[sortCat] != null) ? x.cs[sortCat] : 999;
                var sy = (y.cs && y.cs[sortCat] != null) ? y.cs[sortCat] : 999;
                return (x.lr?1:0)-(y.lr?1:0) || sx - sy;   // 리뷰 적은 호텔은 순위 정렬에서 뒤로
            });
        } else if (sortBy === 'price') a.sort(function(x,y){ return (x.krw==null)-(y.krw==null) || (x.krw||0)-(y.krw||0); });
        else if (sortBy === 'rc') a.sort(function(x,y){ return (y.rc||0)-(x.rc||0); });
        else if (sortBy === 'g') a.sort(function(x,y){ return (y.g||0)-(x.g||0); });
        else if (sortBy === 'krn') a.sort(function(x,y){ return (y.krn||0)-(x.krn||0) || (x.p==null)-(y.p==null) || (x.p||0)-(y.p||0); });   // 한국인 리뷰 많은 순(최근 1년)
        else if (sortBy === 'rs') a.sort(function(x,y){ return (x.p==null)-(y.p==null) || (x.lr?1:0)-(y.lr?1:0) || (y.rs||0)-(x.rs||0) || (x.p||0)-(y.p||0); });   // 추천순(기본): 실망 확률·한국인 리뷰·평점 복합, 리뷰 적은 호텔은 뒤로
        else a.sort(function(x,y){ return (x.p==null)-(y.p==null) || (x.lr?1:0)-(y.lr?1:0) || (x.p||0)-(y.p||0); });   // 실망 확률 낮은 순 · 리뷰 적은 호텔은 뒤로
        return a;
    }
    function sortText(){ return sortCat ? catName(sortCat) + ' 불만 적은 순' : (SORT_LABEL[sortBy] || '추천순'); }

    // ───── 카드: 와이드 .hcard (generate.hotel_card kind='wide'와 같은 글줄) ─────
    function badgeKey(h){ return !h.scored ? 'none' : (h.band === 'danger' && h.lr) ? 'lowdanger' : h.band; }
    function photoBadge(h){   // 사진 위 배지 1개(점 + '실망 확률 7%' / '리뷰 적음' / '위험 · 리뷰 적음' / '분석 준비 중') — generate.badge_html과 같은 규칙
        var st = BADGE_STATES[badgeKey(h)];
        if (!st) return '';
        return '<span class="photo-badge">' + (st.dot === null ? '' : '<i class="sdot' + (st.dot ? ' ' + st.dot : '') + '"></i>')
            + (st.sr ? '<span class="blind">' + st.sr + '</span>' : '') + st.photo.replace('{p}', h.p) + '</span>';
    }
    var WHY_SEP = '<span class="dsep"> · </span>';
    function whyHtml(h, noWorst){   // ③ 사유줄 — generate.why_line과 같은 규칙. 위험이면 '● 위험 · 주로 소음 불만', 아니면 '한국인 리뷰 202건 (37%) · 주로 소음 불만'
        if (!h.scored) return '';
        var parts = [], r = CITY_AVG ? h.p / CITY_AVG : 0, wc = null;
        if (!noWorst && r >= 1.2 && h.cs) {
            var best = null; CAT_KEYS.forEach(function(c){ if (h.cs[c] != null && (best == null || h.cs[c] > h.cs[best])) best = c; });
            if (best && h.cb && (h.cb[best] === 'warning' || h.cb[best] === 'danger')) wc = best;
        }
        var k = badgeKey(h);
        if (k === 'danger' || k === 'lowdanger') parts.push('<span class="seg"><i class="sdot is-danger"></i><b class="hcard-grade">위험</b></span>');
        else if ((h.krn||0) >= 10) parts.push('<span class="seg">한국인 리뷰 ' + h.krn + '건' + (h.krr != null ? ' (' + h.krr + '%)' : '') + '</span>');
        if (wc) parts.push('<span class="seg">주로 ' + catName(wc) + ' 불만</span>');
        return parts.length ? '<div class="hcard-meta hcard-why">' + parts.slice(0,2).join(WHY_SEP) + '</div>' : '';
    }
    function boldMan(t){ return String(t).replace(/(\d[\d,]*만원)/, '<b>$1</b>'); }
    function priceHtml(h){   // ④ 가격 — generate.price_card_html과 같은 규칙('1박' 없음): 평일 숫자만 굵게 + 주말(굵게 안 함, 넘치면 통째로 다음 줄)
        if (!h.pt) return '';
        if (recMode && recBw && h.ptw)   // AI 추천 '주말 기준': 주말 값을 앞에
            return '주말 ' + boldMan(h.ptw) + ' <span class="seg hcard-we">· ' + h.pt + '</span>';
        return boldMan(h.pt) + (h.ptw ? ' <span class="seg hcard-we">· 주말 ' + h.ptw + '</span>' : '');
    }
    function lineHtml(h){   // 카테고리 정렬·'한 번도 없어야' 켜짐: 해당 결론을 점 + 글자 한 줄로
        var out = [];
        if (sortCat && h.scored && h.cb && h.cb[sortCat] != null) {
            var v = h.cs[sortCat], band = h.cb[sortCat];
            var lab = v < 25 ? '거의 없음' : v < 45 ? '적은 편' : v < 55 ? '평균 수준' : v < 70 ? '많은 편' : '많음';   // cat_verdict와 같은 구간
            out.push('<div class="hcard-meta"><span class="cat-verdict is-' + band + '">' + catName(sortCat) + ' 불만 ' + lab + '</span></div>');
        }
        var no = recMode ? [] : F.no;
        if (no.length && h.x) out.push('<div class="hcard-meta"><span class="cat-verdict is-safe">' + no.map(function(k){ return NO_SHORT[k] || k; }).join(', ') + ' 0건</span></div>');
        return out.join('');
    }
    function cmpBtn(h){   // 사진 오른쪽 위 비교 원 (채점 호텔만) — js/compare.js가 [data-cmp-id]를 위임 처리
        if (!h.scored) return '';
        return '<button type="button" class="hcard-cmp hcard-saved" data-cmp-id="' + h.id + '" data-cmp-name="' + esc(h.name) + '" data-cmp-img="' + esc(h.ai || '') + '" aria-label="비교 담기" aria-pressed="false"><i class="cmp-ico"></i></button>';
    }
    function cardHtml(h, o){
        o = o || {};
        var sub = [h.st || h.ar, h.stars].filter(Boolean).join(' · ');
        var rate = h.g ? '★ ' + h.g.toFixed(1) + ' (' + h.rc.toLocaleString() + ')' : '';
        var price = priceHtml(h);
        return '<li class="hres' + (o.cls ? ' ' + o.cls : '') + '" data-id="' + h.id + '">'
            + '<a class="hcard hcard--wide" href="' + hurl(h) + '">'
            + '<div class="hcard-photo"><img src="' + imgSrc(h) + '" alt="' + esc(h.name) + '" width="600" height="450" loading="' + (o.eager ? 'eager' : 'lazy') + '" decoding="async">' + photoBadge(h)
            + (o.rank ? '<span class="cnt hres-rank">' + o.rank + '</span>' : '') + '</div>'
            + '<div class="hcard-body">'
            + (o.tag ? '<span class="tag hres-tag">' + o.tag + '</span>' : '')
            + '<div class="hcard-head"><h3 class="hcard-name">' + esc(h.name) + '</h3><span class="hcard-rate">' + rate + '</span></div>'
            + (sub ? '<div class="hcard-meta">' + esc(sub) + '</div>' : '')
            + whyHtml(h, o.noWorst) + lineHtml(h)
            + (price ? '<div class="hcard-price">' + price + '</div>' : '')
            + (o.pills || '')
            + '</div></a>' + cmpBtn(h) + '</li>';
    }
    function renderRows(list){
        if (!list.length) { $res.html(''); return; }
        $res.html(sortList(list).map(function(h, i){ return cardHtml(h, {eager: i < 3}); }).join(''));
        if (window.CFCompare) window.CFCompare.render();   // 새로 그린 카드의 담김 상태 반영
    }

    // 지도 뷰포트 안의 호텔만 리스트에 (C-3)
    function renderVisible(){
        $('#map-toggle').prop('hidden', false);
        if (!mapOpen) {
            $lcount.text(lead() + ' ' + baseList.length + '곳');
            $lhead.toggle(baseList.length > 0);
            renderRows(baseList);
            return;
        }
        var b = map.getBounds();
        var vis = baseList.filter(function(h){ return h.lat != null && b.contains([h.lat, h.lng]); });
        $lcount.text('지도에 보이는 호텔 ' + vis.length + '곳');
        $lhead.toggle(baseList.length > 0);
        renderRows(vis);
    }
    function lead(){ var q = $q.val().trim(); return q ? '‘' + q + '’ 검색 결과' : CITY_KO + ' 호텔'; }

    // ───── 필터 ─────
    function passNo(h, no){   // '1년 안에 한 번도 없어야' — 심각 건수(h.x)가 1건이라도 있으면 제외. 데이터 없는(미채점) 호텔도 제외
        if (!no.length) return true;
        if (!h.x) return false;
        for (var i = 0; i < no.length; i++) { if ((h.x[no[i]]||0) > 0) return false; }
        return true;
    }
    function passFilters(h, f){
        f = f || F;
        if (f.price && h.pb !== f.price) return false;
        if (f.area) {
            var a = areaOf(f.area);
            if (a) { if (h.lat == null) return false; if (km(a.lat,a.lng,h.lat,h.lng) > a.r) return false; }
        }
        for (var i = 0; i < f.cats.length; i++) { if (h.cb && h.cb[f.cats[i]] === 'danger') return false; }
        return passNo(h, f.no);
    }
    function nFilters(f){ f = f || F; return (f.area ? 1 : 0) + (f.price ? 1 : 0) + f.cats.length + f.no.length; }
    function matchQ(pool, q){   // 검색어 매칭: 별칭 인덱스(CF_IDX) 우선 → 이름 부분 문자열 폴백
        var nq = norm(q), idSet = null;
        if (window.CFAutocomplete && window.CF_IDX) { idSet = {}; window.CFAutocomplete.matchIds(q).forEach(function(id){ idSet[id] = 1; }); }
        var byName = function(h){ return norm(h.name).indexOf(nq) >= 0 || norm(h.en).indexOf(nq) >= 0; };
        var m = idSet ? pool.filter(function(h){ return idSet[h.id]; }) : pool.filter(byName);
        if (idSet && !m.length) m = pool.filter(byName);
        return m;
    }
    function countFor(f){   // 필터 시트 'N곳 보기' — 지금 검색어 + 시트에서 고른 조건
        var pool = HOTELS.filter(function(h){ return passFilters(h, f); }), q = $q.val().trim();
        return q ? matchQ(pool, q).length : pool.length;
    }
    function isOtherCity(q){   // 글자 포함 + 소리 거의 같음(벳퓨·오사까 — search-ac.js soundLike)
        var n = norm(q);
        return OTHER.some(function(k){ return n.indexOf(norm(k)) >= 0; })
            || !!(window.CFAutocomplete && window.CFAutocomplete.soundLike && window.CFAutocomplete.soundLike(q, OTHER));
    }
    function applyIntent(q, it){   // 조건 검색어 → 필터 칩·정렬. 검색어는 비우고 무엇으로 바꿨는지 토스트로 알린다
        it.cats.forEach(function(c){ if (CAT_KEYS.indexOf(c) >= 0 && F.cats.indexOf(c) < 0) F.cats.push(c); });
        F.no = normNo(F.no.concat(it.no));
        if (it.area && areaOf(it.area)) F.area = it.area;
        if (it.cats.length) { sortCat = it.cats[0]; sortBy = 'p'; }
        else if (it.sort && SORT_LABEL[it.sort]) { sortCat = ''; sortBy = it.sort; }
        $sortBtn.text(sortText()); markSort(sortCat ? 'cat:' + sortCat : sortBy);
        ga('search', {search_term: q, results: 1}); ga('search_intent', {search_term: q});
        var said = [];
        if (it.area && areaOf(it.area)) said.push(areaOf(it.area).ko);
        it.no.forEach(function(k){ if (MUST_BY[k]) said.push(MUST_BY[k].chip || MUST_BY[k].label); });
        said.push(sortText());
        $q.val(''); lastQ = '';
        var u = new URLSearchParams(location.search); u.delete('q');   // 새로고침·공유 때 조건만 남게
        history.replaceState(history.state, '', location.pathname + (u.toString() ? '?' + u : '') + location.hash);
        applyFilters(true);
        if (window.CF && CF.toast) CF.toast('‘' + q + '’ 조건으로 찾았어요 · ' + said.join(' · '));
    }

    // 적용 조건마다 '하카타역 빼기' 칩 — 결과 0건에서 한 번에 풀 수 있게
    function removeChips(){
        var c = [];
        if (F.area) c.push(['area', '', (areaOf(F.area)||{}).ko || F.area]);
        if (F.price) c.push(['price', '', PRICE_LABEL[F.price]]);
        F.cats.forEach(function(k){ c.push(['cat', k, catName(k) + ' 조건']); });
        F.no.forEach(function(k){ c.push(['no', k, (MUST_BY[k]||{}).chip || k]); });
        return c.map(function(x){ return '<button type="button" class="chip-filter chip-filter--sm" data-rm="' + x[0] + '" data-v="' + esc(x[1]) + '">' + esc(x[2]) + ' 빼기</button>'; }).join('');
    }
    function emptyView(tit, txt, extra, btns, pose){   // pose = 수달 그림(CF.mascotScene): 없음 look · 미지원 도시 wave · 요청 완료 jump
        $lhead.hide(); $res.html('');
        if (!mapOpen) $('#map-toggle').prop('hidden', true);   // 결과 0건(미지원 도시·검색 0건·조건 0건)엔 '지도' 알약 숨김 — 지도를 연 상태면 '목록'으로 닫을 수 있게 둔다
        $notice.show().html('<div class="empty-sec">' + (window.CF && CF.mascotScene ? CF.mascotScene(pose || 'look') : '') + '<div class="es-tit">' + tit + '</div>' + (txt ? '<div class="es-txt">' + txt + '</div>' : '') + (extra || '') + (btns ? '<div class="es-btns">' + btns + '</div>' : '') + '</div>');
    }
    function unsupported(q){
        emptyView('아직 ' + CITY_KO + '만 지원해요', '‘' + esc(q) + '’ 지역은 준비 중이에요. ' + CITY_KO + ' 호텔부터 둘러보세요.', '',
            '<a class="btn-line btn-sm" href="./search">' + CITY_KO + ' 호텔 둘러보기</a>', 'wave');
    }
    function sugList(hs, alt){   // '혹시 이 호텔인가요?' 컴팩트 행 — data-id는 고른 호텔을 GA4 search_resolved로 남겨 별칭 학습에 쓴다(pipeline/search_learn.py). alt = 다른 제목(대신 볼 호텔 — 같은 호텔이 아니라 학습에서 뺀다)
        return hs.length ? '<div class="es-sug"' + (alt ? ' data-alt="1"' : '') + '><div class="es-sug-t">' + (alt || '혹시 이 호텔인가요?') + '</div><ul class="cp-list">' + hs.map(function(h){
            return '<li><a class="cp-item" data-id="' + esc(h.id) + '" href="' + hurl(h) + '"><span class="cp-img"><img src="' + imgSrc(h) + '" alt="" loading="lazy"></span>'
                + '<span class="cp-info"><span class="cp-nm">' + esc(h.name) + '</span><span class="cp-meta">' + [h.ar, bandText(h)].filter(Boolean).join(' · ') + '</span></span></a></li>'; }).join('') + '</ul></div>' : '';
    }
    // 사이트 안에서 못 찾으면 구글 장소 검색으로 한 번 더 (SEARCH-2611, functions/api/find.js). 키가 없거나 실패하면 화면은 그대로
    var remotePlace = null;   // 우리 목록에 없는 호텔(구글 장소) — '분석 요청하기'가 이름·장소 ID를 같이 보낸다
    var REQ_BTN = '<button type="button" class="btn-ink btn-sm" id="req-analysis">분석 요청하기</button>';
    function notFound(q, sug, rm){
        emptyView('‘' + esc(q) + '’ 호텔을 찾지 못했어요', sug.length ? '' : '아직 분석하지 않은 호텔일 수 있어요. 요청해 주시면 확인할게요.', sugList(sug), REQ_BTN + rm);
    }
    function nearHotels(p){   // 미등록 호텔에서 700m 안의 분석된 호텔(가까운 순) — 막다른 화면 대신 볼 것을 준다
        if (!p || p.lat == null) return [];
        return HOTELS.filter(function(h){ return h.lat != null && h.p != null; }).map(function(h){ return [km(+p.lat, +p.lng, +h.lat, +h.lng), h]; })
            .filter(function(x){ return x[0] <= 0.7; }).sort(function(a, b){ return a[0] - b[0]; }).map(function(x){ return x[1]; });
    }
    /* 구글 장소 검색 결과로 마무리 (2026-11-22 검색 실패 원인 분석)
       ① 구글 1순위가 우리 호텔 → 그대로 검색 결과로 보여 준다(예전엔 '찾지 못했어요' 아래 '혹시'로만) + search_remote_hit(별칭 학습 재료, 실패로 안 센다)
       ② 1순위가 우리 목록에 없는 호텔 → '아직 분석하지 않은 호텔' + 같은 브랜드·가까운 분석된 호텔 + search_unlisted(장소 ID — 편입 후보, pipeline/search_learn.py)
       ③ 구글도 모름 → '찾지 못했어요'.  결과 없음(search_no_result)은 ②③에서만 남긴다 — 구글 답을 기다린 뒤라 ①을 실패로 세지 않는다. log = 이번 검색어를 처음 잴 때만 */
    function askRemote(q, sug, rm, log){
        var miss = function(place){
            if (!log) return;
            ga('search_no_result', {search_term: q});
            if (place) ga('search_unlisted', {search_term: q, link_url: 'https://www.google.com/maps/place/?q=place_id:' + place.id});
        };
        if (!window.CFAutocomplete || !window.CFAutocomplete.remote) { miss(); notFound(q, sug, rm); return; }
        window.CFAutocomplete.remote(q).then(function(res){
            var stale = $q.val().trim() !== q;
            if (!res || res.url) { miss(); if (!stale) notFound(q, sug, rm); return; }
            var byId = {}; HOTELS.forEach(function(h){ byId[h.id] = h; });
            var ours = res.ours.map(function(x){ return byId[x.id]; }).filter(Boolean);
            ga('search_remote', {search_term: q, results: ours.length, other: res.other.length});
            if (ours.length && res.first === 'ours') {
                if (log) ga('search_remote_hit', {search_term: q, link_url: '/hotels/' + ours[0].id});
                if (stale) return;
                $notice.hide().empty(); baseList = ours;
                if (mapOpen) drawMap(ours, true);
                renderVisible();
            } else if (res.other.length) {
                miss(res.other[0]);
                if (stale) return;
                remotePlace = res.other[0];
                var nm = remotePlace.name, lc = nm.charCodeAt(nm.length - 1), eun = (lc >= 0xAC00 && lc <= 0xD7A3 && (lc - 0xAC00) % 28) ? '은' : '는';   // 받침 있으면 '은'
                var seen = {}, alt = ours.concat(nearHotels(remotePlace)).filter(function(h){ if (seen[h.id]) return false; seen[h.id] = 1; return true; }).slice(0, 3);
                emptyView('‘' + esc(nm) + '’' + eun + ' 아직 분석하지 않은 호텔이에요', '요청해 주시면 리뷰를 분석해서 올려 드릴게요.',
                    alt.length ? sugList(alt, '가까운 곳의 분석된 호텔') : sugList(sug), REQ_BTN + rm);
            } else {
                miss();
                if (stale) return;
                var s2 = {}, hs = ours.concat(sug).filter(function(h){ if (s2[h.id]) return false; s2[h.id] = 1; return true; }).slice(0, 3);
                notFound(q, hs, rm);
            }
        });
    }
    function noResult(q, log){   // 이름이 안 맞음 → '혹시 이 호텔인가요?' 비슷한 이름 + 분석 요청 / 조건 때문에 안 보이면 조건 빼기 칩
        var ids = {}, all = q ? matchQ(HOTELS, q) : HOTELS;
        var sug = [];
        if (q && !all.length && window.CFAutocomplete && window.CFAutocomplete.suggest) {
            HOTELS.forEach(function(h){ ids[h.id] = h; });
            sug = window.CFAutocomplete.suggest(q, 3).map(function(it){ return ids[it.id]; }).filter(Boolean);   // 비슷한 순서 그대로
        }
        var rm = nFilters() ? removeChips() : '';
        if (q && all.length) {   // 이름은 있는데 조건 때문에 빠짐
            emptyView('조건에 맞는 ‘' + esc(q) + '’ 호텔이 없어요', '', '', rm);
        } else if (q) {
            remotePlace = null;
            if (window.CFAutocomplete && window.CFAutocomplete.remote) emptyView('‘' + esc(q) + '’ 호텔을 찾고 있어요', '', sugList(sug), rm);   // 구글 장소 검색 답을 기다리는 동안(최대 6초)
            askRemote(q, sug, rm, log);
        } else {
            emptyView('조건에 맞는 호텔이 없어요', '아래 조건을 빼면 더 보여요.', '', rm);
        }
    }

    function run(){
        // 구글맵 링크는 목록 검색어가 아님 — 호텔로 바로 이동, 못 읽으면 드롭다운 안내만(분석 요청으로 보내지 않음)
        var q0 = $q.val().trim();
        if (q0 && window.CFAutocomplete && window.CFAutocomplete.isMapsUrl(q0)) {
            window.CFAutocomplete.resolveLink(q0).then(function(r){ if (r.hit) location.href = hurl(r.hit); });   // 공유 짧은 링크는 /api/find가 풀어 준다
            return;
        }
        var q = q0, pool = HOTELS.filter(function(h){ return passFilters(h); }), list = pool;
        $notice.hide().empty();
        if (q) {
            // 검색어가 통째로 다른 도시 이름('도쿄')이면 호텔 이름과 맞춰 보지 않는다 — 도쿄가 '도요 호텔'·'도큐'에 붙었다(2026-11-22)
            var nq0 = norm(q.replace(/호텔|숙소|여행|hotels?/gi, '')), cityOnly = !!nq0 && OTHER.some(function(k){ return norm(k) === nq0; });
            list = cityOnly ? [] : matchQ(pool, q);
            // 조건 검색어('방음 좋은 숙소') — 어느 호텔 이름과도 안 맞을 때만 필터·정렬로 바꾼다(2026-11-07, search-ac.js intent)
            var it = (!list.length && !cityOnly && window.CFAutocomplete && window.CFAutocomplete.intent && !matchQ(HOTELS, q).length) ? window.CFAutocomplete.intent(q) : null;
            if (it) { applyIntent(q, it); return; }
            // 결과 없음(search_no_result)은 '호텔 이름인데 못 보여 줌'만 센다(2026-11-22): 다른 도시 → search_other_city, 조건 때문에 빠짐 → search_filtered,
            // 나머지는 구글 장소 검색 답을 본 뒤 askRemote가 남긴다(우리 호텔을 찾아 주면 실패가 아니다)
            var fresh = q !== lastQ, city = !list.length && (cityOnly || isOtherCity(q));
            if (fresh) {
                ga('search', {search_term: q, results: list.length});
                if (city) ga('search_other_city', {search_term: q});
                else if (!list.length && matchQ(HOTELS, q).length) ga('search_filtered', {search_term: q});
            }
            lastQ = q;
            if (!list.length) {
                baseList = [];
                if (city) unsupported(q); else noResult(q, fresh && !matchQ(HOTELS, q).length);
                if (mapOpen) { drawMap(pool, true); }
                return;
            }
        } else if (!pool.length) { baseList = []; noResult(''); if (mapOpen) drawMap([], false); return; }
        baseList = list;
        // 지역이 선택돼 있으면 지역 중심으로 고정 줌 (fitBounds는 가장자리 호텔로 뷰가 넓어짐)
        var area = areaOf(F.area);
        if (!mapOpen) { /* 지도는 열 때(setMap) 그린다 */ }
        else if (area) { map.setView([area.lat, area.lng], 15, {animate:false}); drawMap(list, false); }   // 애니메이션 setView는 프로그래밍 호출 시 무시됨
        else { drawMap(list, true); }
        renderVisible();
    }
    $notice.on('click', '#req-analysis', function(){   // 보낸 뒤엔 같은 자리에 완료 화면(점프하는 수달) — 토스트 대신
        var q = $q.val().trim(), nm = remotePlace ? remotePlace.name : q;
        if (window.CFAutocomplete && window.CFAutocomplete.requestAnalysis(q, true, remotePlace))
            emptyView('‘' + esc(nm) + '’ 분석을 요청했어요', '분석이 끝나면 사이트에 올라와요. 그동안 다른 호텔을 둘러보세요.', '',
                '<a class="btn-line btn-sm" href="./search">' + CITY_KO + ' 호텔 둘러보기</a>', 'jump');
    });
    $notice.on('click', '.es-sug .cp-item', function(){   // 검색어 → 고른 호텔 (별칭 학습 재료). '가까운 곳의 분석된 호텔'은 다른 호텔이라 뺀다
        if ($(this).closest('[data-alt]').length) { ga('search_alt_click', {search_term: $q.val().trim()}); return; }
        ga('search_resolved', {search_term: $q.val().trim(), link_url: '/hotels/' + $(this).data('id')});
    });
    $notice.on('click', '[data-rm]', function(){
        var k = $(this).data('rm'), v = String($(this).data('v') || '');
        if (k === 'area') F.area = ''; else if (k === 'price') F.price = '';
        else if (k === 'cat') F.cats = F.cats.filter(function(c){ return c !== v; });
        else if (k === 'no') F.no = F.no.filter(function(c){ return c !== v; });
        applyFilters(true);
    });

    // ───── 이벤트: 지도 ─────
    map.on('moveend', function(){ if (mapOpen && syncMap && !recMode) renderVisible(); });
    // PC: 목록 카드에 마우스를 올리면 지도 핀을 키워 위치를 보여줌
    $res.on('mouseenter', 'li[data-id]', function(){ var id = $(this).data('id'); if (mapOpen && markerById[id] && markerById[id].setStyle && id !== selId) { markerById[id].setStyle({radius:13, weight:3}); markerById[id].bringToFront(); } })
        .on('mouseleave', 'li[data-id]', function(){ var id = $(this).data('id'); if (markerById[id] && markerById[id].setStyle && id !== selId) markerById[id].setStyle({radius:8, weight:2}); });

    // 지도 토글: 열면 지도 위로 스크롤 + 크기 재계산 + 목록을 보이는 영역으로 연동, 닫으면 전체 목록
    function mapToggleUi(open){
        mapOpen = open;
        $('#map-wrap').toggleClass('is-collapsed', !open);
        $('#map-toggle').attr('aria-pressed', open ? 'true' : 'false').find('.mt-t').text(open ? '목록' : '지도');
        $('html').toggleClass('map-open', open);
        if (!open) hideCard();
    }
    function scrollToMap(){
        var top = $('#map-wrap').offset().top - ($('#title').outerHeight() || 0) - 8;
        window.scrollTo({top: Math.max(0, top), behavior: 'smooth'});
    }
    function setMap(open, noScroll){
        mapToggleUi(open);
        if (open) {
            map.invalidateSize();   // 숨김 상태(0px)에서 초기화된 지도 크기 재계산
            var a = areaOf(F.area);
            if (a) map.setView([a.lat, a.lng], 15, {animate:false});
            else { var pts = fitPts(baseList); if (pts.length) map.fitBounds(pts, {padding:[28,28], maxZoom:15, animate:false}); }   // 즉시 맞춤 → 아래 renderVisible이 바로 정확
            drawMap(baseList, false);
            if (!noScroll) scrollToMap();
        }
        renderVisible();
    }
    function setRecMap(open){
        mapToggleUi(open);
        if (open) { map.invalidateSize(); drawRecMap(recShown); scrollToMap(); }
    }
    $('#map-toggle').on('click', function(){
        if (recMode) { setRecMap(!mapOpen); ga('map_toggle', {open: mapOpen, rec: true}); return; }
        setMap(!mapOpen);
        ga('map_toggle', {open: mapOpen});
    });

    // ───── 정렬: 모바일 = 가운데 다이얼로그 '정렬'(5개 + '항목별 걱정 적은 순 ›' 2단계 + '적용'), PC = 버튼 아래 팝오버(고르면 바로 적용) ─────
    var sortBox = document.getElementById('sort-box'), sortDlg = null, draft = null, $sortBtn = $('#lh-sort-btn');
    function sortHome(){ document.getElementById('lh-sort').appendChild(sortBox); }
    function sortKey(){ return sortCat ? 'cat:' + sortCat : sortBy; }
    function markSort(key){
        $(sortBox).find('button[data-sort]').each(function(){ var on = String($(this).data('sort')) === key; $(this).toggleClass('on', on).attr('aria-pressed', on ? 'true' : 'false'); });
        $(sortBox).find('.ls-more').toggleClass('on', key.indexOf('cat:') === 0);
    }
    function sortStep(step){   // 'main' | 'cat' — 모바일 2단계
        $(sortBox).find('.ls-pane').removeClass('is-cur').filter('[data-pane="' + step + '"]').addClass('is-cur');
        if (sortDlg) { sortDlg.querySelector('.ov-back').hidden = step === 'main'; CF.sheet.setTitle(sortDlg, step === 'main' ? '정렬' : '항목별 정렬'); sortDlg.querySelector('.ov-body').scrollTop = 0; }
    }
    function applySort(key){
        if (key.indexOf('cat:') === 0) { sortCat = key.slice(4); sortBy = 'p'; } else { sortCat = ''; sortBy = key; }
        $sortBtn.text(sortText());
        $('#lh-sort').removeClass('open');
        if (sortDlg && !CF.sheet.pc()) syncUrlAfterClose(); else syncUrl();
        renderVisible();
    }
    $sortBtn.attr({'aria-haspopup': 'dialog'}).on('click', function(e){
        e.stopPropagation();
        if (CF.sheet.pc()) { sortHome(); markSort(sortKey()); sortStep('main'); $('#lh-sort').toggleClass('open'); return; }
        if (!sortDlg) {
            sortDlg = CF.sheet.make({id: 'ov-sort', type: 'dialog', w: 'sm', head: 'bar', back: true, title: '정렬', footType: 'f3',
                foot: '<button type="button" class="btn-ink btn-block" id="sort-apply">적용</button>'});
            $(sortDlg).find('.ov-back').on('click', function(){ sortStep('main'); });
            $(sortDlg).find('#sort-apply').on('click', function(){ CF.sheet.close(sortDlg); applySort(draft); });
        }
        draft = sortKey(); markSort(draft); sortDlg.querySelector('.ov-body').appendChild(sortBox);
        CF.sheet.open(sortDlg, {opener: this, focus: '.lh-sort-box button.on', onClose: function(){ setTimeout(sortHome, 250); }});
        sortStep(draft.indexOf('cat:') === 0 ? 'cat' : 'main');
    });
    $(sortBox).on('click', '.ls-more', function(){ sortStep('cat'); });
    $(sortBox).on('click', '.ls-back', function(){ sortStep('main'); $(sortBox).find('.ls-more').trigger('focus'); });   // PC 팝오버 2단계 → 처음으로
    $(sortBox).on('click', 'button[data-sort]', function(){
        var key = String($(this).data('sort'));
        if (CF.sheet.pc() || !sortDlg || !CF.sheet.isOpen(sortDlg)) { markSort(key); applySort(key); return; }   // PC 팝오버: 바로 적용
        draft = key; markSort(key);   // 모바일 다이얼로그: '적용'을 눌러야 확정
    });
    $(document).on('click', function(e){ if (!$(e.target).closest('#lh-sort').length) $('#lh-sort').removeClass('open'); });   // 바깥 클릭만 닫음('항목별 ›' 2단계 이동은 유지)
    $(document).on('keydown', function(e){ if (e.key === 'Escape' && $('#lh-sort').hasClass('open')) { $('#lh-sort').removeClass('open'); $sortBtn.trigger('focus'); } });

    // ───── 필터: 칩 한 줄 + 필터 시트(지역·가격·불만 적은 항목·한 번도 없어야) — '전체 해제' + 'N곳 보기'(실시간 결과 수) ─────
    var fdlg = null, D = null;
    function setUrlParam(u, k, v){ if (v) u.set(k, v); else u.delete(k); }
    function syncUrl(){
        var u = new URLSearchParams(location.search);
        setUrlParam(u, 'area', F.area); setUrlParam(u, 'price', F.price);
        setUrlParam(u, 'cat', F.cats.join(',')); setUrlParam(u, 'no', F.no.join(','));
        setUrlParam(u, 'sort', sortCat ? 'cat:' + sortCat : (sortBy !== 'rs' ? sortBy : ''));
        var qs = u.toString();
        history.replaceState(history.state, '', location.pathname + (qs ? '?' + qs : '') + location.hash);
    }
    function barLabel(k){   // 적용된 칩은 값을 보여 준다('하카타역' · '10~20만원' · '청결 · 소음' · '바퀴벌레 0건')
        if (k === 'area') return F.area ? (areaOf(F.area)||{}).ko : '';
        if (k === 'price') return F.price ? PRICE_LABEL[F.price] : '';
        if (k === 'cat') return F.cats.length ? (F.cats.length > 2 ? catName(F.cats[0]) + ' 외 ' + (F.cats.length - 1) : F.cats.map(catName).join(' · ')) : '';
        return F.no.length ? (F.no.length > 1 ? (MUST_BY[F.no[0]]||{}).label + ' 외 ' + (F.no.length - 1) : (MUST_BY[F.no[0]]||{}).chip) : '';
    }
    var BAR_DEF = {area:'지역', price:'가격', cat:'불만 적은 항목', no:'한 번도 없어야'};
    function renderBar(){
        $('#f-bar .chip-filter').each(function(){
            var k = $(this).data('f'), v = barLabel(k);
            $(this).toggleClass('on', !!v).text(v || BAR_DEF[k]);
        });
        var n = nFilters();
        $('#st-filter-n').text(n).prop('hidden', !n);
        $('#st-filter').attr('aria-label', n ? '필터, 조건 ' + n + '개 적용 중' : '필터');
    }
    // 시트를 닫으면 뒤로가기 버퍼를 소비(history.back)해 주소가 시트 열기 전 상태로 돌아간다 → 그 뒤에 주소를 맞춘다
    function syncUrlAfterClose(){
        var done = false;
        function go(){ if (done) return; done = true; syncUrl(); }
        window.addEventListener('popstate', function h(){ window.removeEventListener('popstate', h); setTimeout(go, 0); });
        setTimeout(go, 400);
    }
    function applyFilters(scrollTop, fromSheet){
        renderBar(); if (fromSheet) syncUrlAfterClose(); else syncUrl(); run();
        if (scrollTop && !mapOpen) window.scrollTo({top: 0});
    }
    function filterBody(){
        var chip = function(attr, v, label){ return '<button type="button" class="chip-filter" ' + attr + '="' + esc(v) + '" aria-pressed="false">' + esc(label) + '</button>'; };
        return '<div class="ov-sec" data-sec="area"><h3 class="ov-sec-t">지역</h3><div class="ov-chips">' + AREAS.map(function(a){ return chip('data-fa', a.code, a.ko); }).join('') + '</div></div>'
            + '<div class="ov-sec" data-sec="price"><h3 class="ov-sec-t">가격</h3><p class="ov-sec-sub">2인 1박 평일 기준</p><div class="ov-chips">' + Object.keys(PRICE_LABEL).map(function(k){ return chip('data-fp', k, PRICE_LABEL[k]); }).join('') + '</div></div>'
            + '<div class="ov-sec" data-sec="cat"><h3 class="ov-sec-t">불만이 적었으면 하는 항목</h3><p class="ov-sec-sub">고른 항목이 ‘위험’인 호텔은 빼요</p><div class="ov-chips">' + CATS.map(function(c){ return chip('data-fc', c.ko, catName(c.ko)); }).join('') + '</div></div>'
            + '<div class="ov-sec" data-sec="no"><h3 class="ov-sec-t">1년 안에 한 번도 없어야 해요</h3><p class="ov-sec-sub">심각 리뷰만 세요. 주의 리뷰는 세지 않아요</p><div class="ov-chips">' + MUSTS.map(function(m){ return chip('data-fn', m.code, m.label); }).join('') + '</div></div>';
    }
    function drawFilter(){
        $(fdlg).find('[data-fa]').each(function(){ var on = D.area === String($(this).data('fa')); $(this).toggleClass('on', on).attr('aria-pressed', on); });
        $(fdlg).find('[data-fp]').each(function(){ var on = D.price === String($(this).data('fp')); $(this).toggleClass('on', on).attr('aria-pressed', on); });
        $(fdlg).find('[data-fc]').each(function(){ var on = D.cats.indexOf(String($(this).data('fc'))) >= 0; $(this).toggleClass('on', on).attr('aria-pressed', on); });
        $(fdlg).find('[data-fn]').each(function(){ var on = D.no.indexOf(String($(this).data('fn'))) >= 0; $(this).toggleClass('on', on).attr('aria-pressed', on); });
        $(fdlg).find('#flt-apply').text(countFor(D) + '곳 보기');
        $(fdlg).find('#flt-clear').prop('disabled', !nFilters(D));
    }
    function openFilter(sec, opener){
        if (!fdlg) {
            fdlg = CF.sheet.make({id: 'ov-filter', type: 'sheet', w: 'md', head: 'large', title: '필터', footType: 'f1', body: filterBody(),
                foot: '<button type="button" class="btn-text" id="flt-clear">전체 해제</button><button type="button" class="btn-ink" id="flt-apply">0곳 보기</button>'});
            var $f = $(fdlg);
            $f.on('click', '[data-fa]', function(){ var v = String($(this).data('fa')); D.area = D.area === v ? '' : v; drawFilter(); });
            $f.on('click', '[data-fp]', function(){ var v = String($(this).data('fp')); D.price = D.price === v ? '' : v; drawFilter(); });
            $f.on('click', '[data-fc]', function(){ var v = String($(this).data('fc')), i = D.cats.indexOf(v); if (i >= 0) D.cats.splice(i, 1); else D.cats.push(v); drawFilter(); });
            $f.on('click', '[data-fn]', function(){ var v = String($(this).data('fn')), i = D.no.indexOf(v); if (i >= 0) D.no.splice(i, 1); else D.no.push(v); D.no = normNo(D.no); drawFilter(); });
            $f.on('click', '#flt-clear', function(){ D = {area:'', price:'', cats:[], no:[]}; drawFilter(); });
            $f.on('click', '#flt-apply', function(){ F = {area: D.area, price: D.price, cats: D.cats.slice(), no: D.no.slice()}; CF.sheet.close(fdlg); applyFilters(true, true); });
        }
        D = {area: F.area, price: F.price, cats: F.cats.slice(), no: F.no.slice()};
        drawFilter();
        CF.sheet.open(fdlg, {opener: opener, onOpen: function(){
            var b = fdlg.querySelector('.ov-body'), s = sec && fdlg.querySelector('[data-sec="' + sec + '"]');
            b.scrollTop = s ? Math.max(0, s.getBoundingClientRect().top - b.getBoundingClientRect().top + b.scrollTop - 8) : 0;
            CF.sheet.update(fdlg);
        }});
    }
    $('#f-bar').on('click', '.chip-filter', function(){ openFilter($(this).data('f'), this); });
    $('#st-filter').on('click', function(){ openFilter('', this); });

    $('#btn-search').on('click', run);
    $q.on('keyup', function(e){ if (e.key === 'Enter') run(); });
    $q.on('input', function(){ if (!$q.val().trim()) run(); });
    $('.st-back').on('click', function(e){   // 같은 사이트에서 왔으면 이전 화면으로
        try { if (document.referrer && new URL(document.referrer).origin === location.origin && history.length > 1) { e.preventDefault(); history.back(); } } catch (x) {}
    });

    // 공용 자동완성 (별칭 인덱스 드롭다운). 선택 시 상세로 이동, 미매칭 시 분석 요청행.
    if (window.CFAutocomplete) window.CFAutocomplete.attach($q.get(0), {hrefPrefix: './hotels/', areaHref: './search?area='});

    // ═════════ AI 맞춤 추천 (rec) 모드 ═════════
    var RC = (window.CFRec && window.CFRec.byCode) || {};   // code → {ko,label,chip}
    // 정렬(2026-10-10 개편): 고른 항목이 모두 평균 이하(불만 점수 < 55)인 곳부터 → 같은 묶음 안에서는 추천순.
    // 아쉬운 항목 수가 같으면 뒤 순위 항목에서 걸린 곳이 앞 (1순위에서 걸린 곳이 가장 뒤)
    var REC_PASS = 55;
    function catVal(h, ko){ return (h.cs && ko && h.cs[ko] != null) ? h.cs[ko] : 50; }
    function recFails(h, pr){
        var f = [];
        for (var i = 0; i < pr.length; i++) { var ko = (RC[pr[i]]||{}).ko; if (catVal(h, ko) >= REC_PASS) f.push(i); }
        return f;
    }
    function recCmp(pr){
        return function(a, b){
            var fa = recFails(a, pr), fb = recFails(b, pr);
            if (fa.length !== fb.length) return fa.length - fb.length;
            if (fa.length && fa[0] !== fb[0]) return fb[0] - fa[0];
            return (b.rs||0) - (a.rs||0) || (a.p||0) - (b.p||0) || (b.rc||0) - (a.rc||0);
        };
    }
    function verdictWord(v){ return v < 25 ? '거의 없음' : v < 45 ? '적은 편' : v < 55 ? '평균 수준' : v < 70 ? '많은 편' : '많음'; }
    function recPills(h, pr){   // 고른 조건 충족 표시: 고른 순서대로, 평균 이하 = 충족(체크) · 초과 = 느낌표
        return '<div class="rec-pills" aria-label="고른 조건">' + pr.map(function(c){
            var ko = (RC[c]||{}).ko, v = catVal(h, ko), ok = v < REC_PASS;
            return '<span class="rp ' + (ok ? 'is-ok' : 'is-bad') + '"><i aria-hidden="true"></i>' + catName(ko) + ' 불만 ' + verdictWord(v) + '</span>';
        }).join('') + '</div>';
    }
    function recGroupHead(nf, cnt, total){
        var t = nf === 0 ? (total > 1 ? '고른 조건 모두 충족' : '고른 조건 충족') : nf === 1 ? '1가지 아쉬움' : nf + '가지 아쉬움';
        return '<li class="rec-group' + (nf === 0 ? ' is-pass' : '') + '"><span class="rg-t">' + t + '</span><span class="rg-n">' + cnt + '곳</span></li>';
    }
    function drawRecMap(top){
        markers.clearLayers(); markerById = {}; selId = ''; hideCard();
        var pts = [];
        top.forEach(function(h, i){
            if (h.lat == null) return;
            var rank = i + 1, big = rank <= 3;
            var icon = L.divIcon({className:'', html:'<div class="rec-marker ' + (big ? 'big' : 'small') + '">' + rank + '</div>', iconSize:[big?32:26, big?32:26], iconAnchor:[big?16:13, big?16:13]});
            var mk = L.marker([h.lat,h.lng], {icon:icon, zIndexOffset: (11-rank)*10});
            mk.on('click', function(e){ L.DomEvent.stopPropagation(e); showCard(h, rank); });
            markers.addLayer(mk); pts.push([h.lat,h.lng]);
        });
        var a = areaOf(recArea);
        if (a) map.setView([a.lat,a.lng], 15, {animate:false});
        else if (pts.length) map.fitBounds(pts, {padding:[30,30], maxZoom:15});
    }
    var recPr = [], recBud = '', recArea = '', recNo = [], recBw = false;
    function recCandidates(){
        return HOTELS.filter(function(h){
            if (!h.scored || h.lr) return false;   // 리뷰 적음(최근 1년 100건 미만)은 추천 모수에서 제외 (UI-STANDARDS §5)
            if (recBud && (recBw ? h.pbw : h.pb) !== recBud) return false;   // 주말 기준이면 주말 가격대(없으면 제외)
            if (!passNo(h, recNo)) return false;
            if (recArea) { var a = areaOf(recArea); if (a) { if (h.lat == null) return false; if (km(a.lat,a.lng,h.lat,h.lng) > a.r) return false; } }
            return true;
        });
    }
    var NO_SHORT = {roach:'바퀴벌레', bedbug:'빈대', safe:'보안·안전사고'};   // 이름 안에 '·'가 있어 여럿은 ', '로 잇는다
    function renderRecHeader(){
        var C = 'chip-filter chip-filter--sm';
        var chips = recPr.map(function(c, i){ var ko = (RC[c]||{}).ko; return '<span class="' + C + ' on"><i class="rh-rank">' + (i+1) + '</i>' + catName(ko || '') + '</span>'; });
        if (recBud) { var b = ((recBw ? window.CFRec.BUDGETS_W : window.CFRec.BUDGETS)||[]).filter(function(x){ return x.code === recBud; })[0]; if (b) chips.push('<span class="' + C + '">' + (recBw ? '주말 ' : '평일 ') + b.label + '</span>'); }
        if (recArea) { var a = areaOf(recArea); if (a) chips.push('<span class="' + C + '">' + a.ko + '</span>'); }
        if (recNo.length) chips.push('<span class="' + C + '">' + recNo.map(function(k){ return NO_SHORT[k]||k; }).join(', ') + ' 제외</span>');
        return '<div class="rh-top"><h2 class="rh-tit">맞춤형 추천</h2><a href="javascript:;" class="rec-reset btn-line btn-sm">조건 수정</a></div><div class="rh-chips">' + chips.join('') + '</div><div class="rh-sum" id="rh-sub"></div>';
    }
    function recUrl(over){
        var pr = over.pr !== undefined ? over.pr : recPr.join(',');
        var bud = over.bud !== undefined ? over.bud : recBud;
        var area = over.area !== undefined ? over.area : recArea;
        var no = over.no !== undefined ? over.no : recNo.join(',');
        var qs = 'rec=1&pr=' + pr; if (bud) qs += '&bud=' + bud; if (bud && recBw) qs += '&bw=1'; if (area) qs += '&area=' + area; if (no) qs += '&no=' + no;
        return './search?' + qs;
    }
    function initRec(){
        recMode = true; $('html').addClass('rec-mode');   // 맞춤 추천 화면: 검색창·필터 대신 '뒤로 + 조건 수정'(답 먼저)
        recPr = (sp.get('pr')||'').split(',').filter(function(c){ return RC[c]; });
        recBud = sp.get('bud')||''; recArea = sp.get('area')||''; recBw = !!(recBud && sp.get('bw') === '1');
        recNo = normNo((sp.get('no')||'').split(','));
        window.CF_REC_PRESET = {pr:recPr, bud:recBud, area:recArea, no:recNo, bw:recBw};
        $lhead.hide();
        $('#rec-header').html(renderRecHeader()).prop('hidden', false);
        var cands = recCandidates();
        // 제외 조건이 실제로 뺀 곳 수 (같은 예산·지역 안에서)
        var keepNo = recNo; recNo = []; var before = recCandidates().length; recNo = keepNo;
        var cut = before - cands.length;
        cands.sort(recCmp(recPr));
        var nPass = cands.filter(function(h){ return !recFails(h, recPr).length; }).length, nPr = recPr.length;
        var lead = nPass ? '<b>' + nPass + '곳</b>이 고른 ' + (nPr > 1 ? nPr + '가지를 모두' : '조건을') + ' 지켰어요'
                         : '고른 ' + (nPr > 1 ? nPr + '가지를 모두' : '조건을') + ' 지킨 곳은 없어요. 아쉬운 게 적은 순이에요';
        var note = (recNo.length && cut > 0) ? '<div class="rh-note">' + before + '곳 중 ' + recNo.map(function(k){ return NO_SHORT[k]||k; }).join(', ') + ' 리뷰가 있는 ' + cut + '곳은 뺐어요</div>' : '';
        var top3 = cands.slice(0, 3).map(function(h){ return h.id; });
        var cmpL = top3.length >= 2 ? '<a class="rh-cmp btn-text btn-text--sm" href="./compare?ids=' + top3.join(',') + '">1~' + top3.length + '위 나란히 비교하기</a>' : '';
        $('#rh-sub').html('<p class="rh-lead">' + lead + '</p>' + note + cmpL);
        if (cands.length < 3) {
            var relax = '';
            if (recBud) relax += '<a class="btn-line btn-sm" href="' + recUrl({bud:''}) + '">예산 넓혀 다시 보기</a>';
            if (recArea) relax += '<a class="btn-line btn-sm" href="' + recUrl({area:''}) + '">지역 넓혀 다시 보기</a>';
            if (recNo.length) relax += '<a class="btn-line btn-sm" href="' + recUrl({no:''}) + '">‘한 번도 없어야’ 조건 풀기</a>';
            $res.html('<li class="rec-empty"><div class="empty-sec">' + (window.CF && CF.mascotScene ? CF.mascotScene('look') : '') + '<div class="es-tit">' + (cands.length ? '조건에 맞는 곳이 ' + cands.length + '곳뿐이에요' : '조건에 맞는 곳이 없어요')
                + '</div><div class="es-txt">' + (recNo.length ? '조건을 하나 풀면 더 보여드려요' : '예산이나 지역을 넓히면 더 보여드려요') + '</div><div class="es-btns">' + relax + '</div></div></li>');
            recShown = cands;
        } else {
            // 묶음별로: 모두 괜찮은 곳 → 1가지 아쉬운 곳 (합쳐서 10곳까지 바로), 나머지와 2가지 이상 아쉬운 곳은 '더 보기'
            var n = recPr.length, html = [], more = [], shown = 0, curNf = -1, rank = 0;
            var counts = {}; cands.forEach(function(h){ var k = recFails(h, recPr).length; counts[k] = (counts[k]||0) + 1; });
            recShown = [];
            cands.forEach(function(h){
                var nf = recFails(h, recPr).length, vis = nf <= 1 && shown < 10;
                var target = vis ? html : more;
                if (nf !== curNf && (vis || more.length < 30)) { target.push(recGroupHead(nf, counts[nf], n)); curNf = nf; }
                rank++;
                var o = {rank: rank, noWorst: true, pills: recPills(h, recPr), eager: rank <= 3, tag: (rank === 1 && nf === 0) ? '가장 잘 맞아요' : ''};
                if (vis) { html.push(cardHtml(h, o)); recShown.push(h); shown++; }
                else if (more.length < 30) more.push(cardHtml(h, o));
            });
            if (more.length) html.push('<li class="rec-more-wrap"><button type="button" class="btn-gray btn-block" id="rec-more">조건이 더 아쉬운 곳까지 보기</button></li>');
            $res.html(html.join(''));
            $('#rec-more').on('click', function(){ $(this).closest('li').replaceWith(more.join('')); if (window.CFCompare) window.CFCompare.render(); });
        }
        if (window.CFCompare) window.CFCompare.render();
        $('#map-toggle').prop('hidden', !recShown.length);   // 조건에 맞는 곳 0곳이면 '지도' 알약 숨김
        // 지도: 모바일은 접고(결과 먼저) '지도'로 연다. PC는 오른쪽에 상시
        var mqPc = window.matchMedia('(min-width:1100px)');
        if (mqPc.matches) { mapToggleUi(true); setTimeout(function(){ map.invalidateSize(); drawRecMap(recShown); }, 80); }
        else { mapToggleUi(false); }
    }

    // ═════════ 시작: URL 파라미터 ?rec= / ?q= / ?area= / ?price= / ?cat= / ?no= / ?sort= ═════════
    if (sp.get('rec')) { initRec(); }
    else {
        var initQ = sp.get('q'), sq = sp.get('sort') || '';
        F.area = areaOf(sp.get('area') || '') ? sp.get('area') : '';
        F.price = PRICE_LABEL[sp.get('price') || ''] ? sp.get('price') : '';
        F.cats = (sp.get('cat')||'').split(',').filter(function(c){ return CAT_KEYS.indexOf(c) >= 0; });
        F.no = normNo((sp.get('no')||'').split(','));
        if (sq.indexOf('cat:') === 0 && CAT_KEYS.indexOf(sq.slice(4)) >= 0) { sortCat = sq.slice(4); sortBy = 'p'; }
        else if (SORT_LABEL[sq]) sortBy = sq;
        $sortBtn.text(sortText());
        renderBar();
        if (initQ) $q.val(initQ);
        run();
        // PC: 지도 상시 표시(토글 숨김은 pc.css). 창 크기가 경계를 넘으면 따라 전환
        var mqPc = window.matchMedia('(min-width:1100px)');
        if (mqPc.matches) setMap(true, true);
        var onMq = function(e){ setMap(e.matches, true); };
        if (mqPc.addEventListener) mqPc.addEventListener('change', onMq); else mqPc.addListener(onMq);
    }
})();
"""

SEARCH_SORTS = [('rs', '추천순', REC_SORT_DESC), ('p', '실망 확률 낮은 순', ''), ('krn', '한국인 리뷰 많은 순', ''), ('price', '가격 낮은 순', ''), ('g', '구글 평점 높은 순', '')]
SEARCH_CAT_SUB = {'청결': '머리카락·벌레·곰팡이', '냄새': '담배·하수구·곰팡내', '소음': '옆방·도로·기계음', '객실': '좁은 방·침대·온도·고장', '직원': '불친절·대기·대응', '위치': '역까지 거리·주변·밤길'}

def search_sort_box():
    """정렬 옵션 목록(모바일 '정렬' 다이얼로그·PC 팝오버가 같은 DOM을 옮겨 씀): 5개 + '항목별 걱정 적은 순 ›' 2단계(대분류 6개)."""
    on = ' class="on"'
    main = ''.join(
        f'<button type="button" data-sort="{k}" data-label="{E(lab)}"{on if k == "rs" else ""}>{E(lab)}'
        + (f'<span class="ls-sub">{E(sub)}</span>' if sub else '') + '</button>' for k, lab, sub in SEARCH_SORTS)
    cats = ''.join(
        f'<button type="button" data-sort="cat:{c}" data-label="{E(cat_ko(c))} 불만 적은 순">{E(cat_ko(c))}<span class="ls-sub">{E(SEARCH_CAT_SUB.get(c, ""))}</span></button>'
        for c in CATS)
    return (f'<div class="lh-sort-box" id="sort-box"><div class="ls-pane is-cur" data-pane="main">{main}'
            '<button type="button" class="ls-more">항목별 걱정 적은 순<i class="ls-chev" aria-hidden="true"></i></button></div>'
            f'<div class="ls-pane" data-pane="cat"><button type="button" class="ls-back" aria-label="정렬 처음으로"><i class="ls-chev-l" aria-hidden="true"></i>항목별 걱정 적은 순</button>{cats}</div></div>')   # ls-back = PC 팝오버 2단계의 뒤로(모바일은 다이얼로그 머리 ←)

def build_search(city_avg_pct):
    js = (SEARCH_JS.replace('@@CITY_KO@@', CITY['ko']).replace('@@CITY_AVG@@', str(city_avg_pct))
          .replace('@@KW@@', json.dumps(UNSUPPORTED_KEYWORDS, ensure_ascii=False))
          .replace('@@CATS@@', json.dumps([{'ko': c} for c in CATS], ensure_ascii=False))
          .replace('@@PRICES@@', json.dumps({code: label for code, label, _lo, _hi in PRICE_BANDS}, ensure_ascii=False))
          .replace('@@BADGE@@', json.dumps(BADGE_STATES, ensure_ascii=False)))
    f_chips = ''.join(f'<button type="button" class="chip-filter chip-filter--sm" data-f="{k}">{lab}</button>'
                      for k, lab in (('area', '지역'), ('price', '가격'), ('cat', '불만 적은 항목'), ('no', '한 번도 없어야')))
    return head(f'{CITY["ko"]} 호텔 검색 | 캐치플로', sync_js=True,
        description=f'{CITY["ko"]} 호텔을 실망 확률 낮은 순으로 비교하세요. '
                   f'지역·가격·불만 적은 항목으로 골라 볼 수 있어요({CITY["ko"]} 평균 실망 확률 {city_avg_pct}%).',
        canonical=f'{BASE}/search').replace('<body>', '<body data-page="search">') + f'''
    <link rel="preconnect" href="https://unpkg.com" crossorigin>
    <link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css" media="print" onload="this.media='all'">
    <noscript><link rel="stylesheet" href="https://unpkg.com/leaflet@1.9.4/dist/leaflet.css"></noscript>
    <main id="container">
        ''' + site_header(0, back='./', search=False) + f'''
        <h1 class="page-title blind">{CITY['ko']} 호텔 검색</h1>
        <section id="search">
            <section id="title">
                <div class="st-row">
                    <a class="btn-icon btn-icon--surface st-back" href="./" aria-label="뒤로가기"><img src="./img/back_b.svg" alt="" width="20" height="20"></a>
                    <div class="search">
                        <button type="button" id="btn-search" aria-label="검색"><img src="./img/search_g.svg" alt="" width="20" height="20"></button>
                        <input type="text" id="q" placeholder="{CITY['ko']} 호텔명 검색" autocomplete="off" enterkeyhint="search" aria-label="호텔 검색">
                        <div class="ac-box" id="ac-box" hidden></div>
                    </div>
                    <button type="button" class="st-filter" id="st-filter" aria-label="필터" aria-haspopup="dialog"><svg width="18" height="18" viewBox="0 0 18 18" fill="none" aria-hidden="true"><path d="M2 5h6.5M13.5 5H16M2 13h2.5M9.5 13H16" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/><circle cx="11" cy="5" r="2.2" stroke="currentColor" stroke-width="1.6"/><circle cx="7" cy="13" r="2.2" stroke="currentColor" stroke-width="1.6"/></svg><b class="cnt" id="st-filter-n" hidden></b></button>
                </div>
                <div class="f-bar" id="f-bar" role="group" aria-label="필터">{f_chips}</div>
            </section>
            <div class="rec-header" id="rec-header" hidden></div>
            <div class="map-wrap is-collapsed" id="map-wrap"><div id="map"></div>
                <div class="map-legend">
                    <span class="lg safe">양호</span><span class="lg warning">주의</span><span class="lg danger">위험</span><span class="lg none">준비 중</span>
                </div>
                <div class="map-card" id="map-card" hidden></div>
            </div>
            <div class="list-head" id="list-head" style="display:none">
                <div class="lh-count" id="lh-count"></div>
                <div class="lh-sort" id="lh-sort">
                    <button type="button" class="chip-sort lh-sort-btn" id="lh-sort-btn">추천순</button>
                    {search_sort_box()}
                </div>
            </div>
            <div class="notice" id="notice" style="display:none"></div>
            <div class="list"><ul id="results"></ul></div>
            <div class="search-all"><a class="btn-gray btn-block" href="./hotels">전체 호텔 목록</a></div>
            <button type="button" class="map-toggle" id="map-toggle" aria-pressed="false"><svg class="mt-ic mt-ic-map" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M1.5 3.5 5.5 2l5 1.5 4-1.5v10.5l-4 1.5-5-1.5-4 1.5V3.5ZM5.5 2v10.5M10.5 3.5V14" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"/></svg><svg class="mt-ic mt-ic-list" width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M2.5 4h11M2.5 8h11M2.5 12h11" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg><span class="mt-t">지도</span></button>
        </section>
    </main>
    <script src="./js/compare.js?v={V("js/compare.js")}" data-root="./"></script>

    <script src="./data/index.js?v={BUILD}"></script>
    <script src="./data/search_index.js?v={BUILD}"></script>   <!-- 동기: ?q= 첫 검색이 인덱스보다 먼저 돌면 이름 부분 문자열로만 찾던 문제(2026-11-04 SEARCH-2611) -->
    <script src="./js/search-ac.js?v={V("js/search-ac.js")}"></script>
    <script src="https://unpkg.com/leaflet@1.9.4/dist/leaflet.js"></script>
    <script>
    {js}
    </script>''' + build_footer(0) + FOOT

# ───────────────────────── detail ─────────────────────────
def gauge_html(p, city_crit, tone='safe', tier=None):
    """실망 확률 눈금 줄 — 값 축(2026-10 표본 공정성). 점 = 도시평균 대비 위치: 평균 50%, 3배 100%(항목 점수와 같은 눈금).
    2026-10-10: 그라데이션 막대·화살표 → 회색 줄 + 0부터 점까지 판정색 채움 + 점 위 '이 호텔' + 가운데 평균 눈금(비교 가격 그래프와 같은 모양)."""
    r = (p / city_crit) if city_crit else 1.0
    pos = min(max(50.0 * r if r <= 1 else 50.0 + 25.0 * (r - 1), 0.0), 100.0)
    avg = pct(city_crit) if city_crit else ''
    return f'''<div class="gline">
        <div class="gl-track">
            <span class="gl-fill is-{tone}" style="width:{pos:.1f}%"></span>
            <span class="gl-avg" style="left:50%"></span>
            <span class="gl-pt is-{tone}" style="left:{pos:.1f}%"></span>
            <span class="gl-me{' is-l' if pos < 10 else ' is-r' if pos > 90 else ''}" style="left:{pos:.1f}%">이 호텔</span>
        </div>
        <div class="gl-ax"><span>실망 적음</span><span class="gl-ax-avg" style="left:50%">평균 {avg}%</span><span>실망 많음</span></div>
    </div>'''

def city_crit_rank_pct(H, city_crit):
    """F37-b: 도시 평균 실망확률(city_crit)이 scored 호텔 p_crit 분포에서 차지하는 백분위(실계산)."""
    vals = [h['p_crit'] for h in H.values() if h['scored']]
    if not vals: return 50.0
    return 100.0 * sum(1 for v in vals if v < city_crit) / len(vals)

def ratio_from_score(score):
    return score / 50.0 if score <= 50 else 1.0 + (score - 50.0) / 25.0

def insight_card(h):
    """원본 .disappear .result 카드 — 최악 카테고리 인사이트 + 태그"""
    worst = sorted(CATS, key=lambda c: -h['cats'][c]['score'])
    top = [c for c in worst if h['cats'][c]['score'] >= 60][:2]
    if top:
        names = '·'.join(t.split(' ')[0] for t in top)
        ratio = ratio_from_score(h['cats'][top[0]]['score'])
        subs = []
        for c in top:
            subs += sorted(h['cats'][c]['subs'].items(), key=lambda kv: -kv[1]['score'])
        tags = ''.join(f'<div class="tags-item">#{E(s)}</div>' for s, d in subs[:4] if d['count_1y'] >= 3)
        return f'''<div class="result">
            <div class="text">이 호텔은 <span>{E(names)}</span> 관련 불만이 <br>{CITY['ko']} 평균보다 <span>{ratio:.1f}배</span> 많아요!</div>
            <div class="tags">{tags}</div>
        </div>'''
    best_subs = sorted(((s, d) for c in CATS for s, d in h['cats'][c]['subs'].items()),
                       key=lambda kv: kv[1]['score'])[:4]
    tags = ''.join(f'<div class="tags-item">#{E(s)} 양호</div>' for s, _ in best_subs)
    return f'''<div class="result">
        <div class="text">모든 카테고리가 <span>{CITY['ko']} 평균 수준 이하</span>로 <br>관리되고 있는 호텔이에요</div>
        <div class="tags">{tags}</div>
    </div>'''

LANG_KO = {'ko': '한국어', 'ja': '일본어', 'en': '영어'}
def lang_label(lang):
    """리뷰 언어 라벨 (§5-a). zh* → 중국어, 그외 → 대문자코드, null → None(표기 생략)."""
    if not lang: return None
    l = str(lang).lower()
    if l in LANG_KO: return LANG_KO[l]
    if l.startswith('zh'): return '중국어'
    return str(lang).upper()

def quote_cards(qlist, limit=6):
    out = []
    for q in qlist[:limit]:
        star = ''
        if q.get('stars'):
            star = f'<div class="star"><i style="width:{int(q["stars"]) * 20}%"></i></div>'
        origin = E(q.get('review_origin') or 'Google')
        gband = 'danger' if q['grade'] == '심각' else 'warning'
        lang = (q.get('lang') or '').lower()
        llabel = lang_label(lang)
        lang_chip = f'<span class="q-lang">{E(llabel)}</span>' if llabel else ''
        rep = (f'<div class="q-foot"><button type="button" class="rep-btn btn-text btn-text--sm" data-fid="{E(q["fid"])}" data-cat="{E(q.get("mcat"))}" '
               f'data-sub="{E(q.get("scat"))}" data-grade="{E(q["grade"])}">분류 오류 신고</button></div>') if q.get('fid') else ''   # 오분류 신고(FEEDBACK-2610 §13)
        out.append(f'''<li class="swiper-slide"><div class="item">
            <div class="item-top">
                <div class="name">{E(mask_name(q.get('reviewer_name')))}</div>
                <div class="status"><div class="status-item {gband}">{E(q['grade'])}</div></div>
            </div>
            <div class="item-info">{star}<div class="web">{origin}</div>{lang_chip}</div>
            <div class="item-bottom">
                <div class="text">{emph(q.get('quote') or q.get('summary'))}</div>
                <button type="button" class="btn-text btn-text--sm q-more" hidden>더 보기</button>
                <div class="date">{E((q.get('pub') or '')[:10].replace('-', '. '))} · {E(SUB_PHRASE.get(q.get('scat') or '', q.get('scat') or ''))}</div>
            </div>
            {rep}
        </div></li>''')
    return '\n'.join(out)

def haversine_km(a1, o1, a2, o2):
    import math
    R = 6371.0
    p1, p2 = math.radians(a1), math.radians(a2)
    dp, do = math.radians(a2 - a1), math.radians(o2 - o1)
    x = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(do / 2) ** 2
    return 2 * R * math.asin(math.sqrt(x))

def similar_hotels(pid, hotels_meta, H, k=8):
    """추천: 같은 가격대 우선 + 가까울수록 + 추천순(rec_score: 실망 확률·한국인 리뷰·구글 평점) 높을수록"""
    me = hotels_meta.get(pid, {})
    my_band = me.get('band')
    cands = []
    for p, m in hotels_meta.items():
        if p == pid or p not in H or not H[p]['scored'] or not H[p]['ranked']: continue   # 추천 모수 = 리뷰 RANK_MIN 이상
        rank = (1.0 - REC.get(p, 0.0)) * 30.0               # 추천순 역수(0~30, 실망 확률 %p와 같은 자리수) — 모수 밖(REC 없음)은 최하
        if my_band and m.get('band') and m['band'][0] != my_band[0]:
            rank += 8.0                                     # 다른 가격대 페널티
        if me.get('latitude') and m.get('latitude'):
            d = haversine_km(float(me['latitude']), float(me['longitude']),
                             float(m['latitude']), float(m['longitude']))
            rank += min(d, 5.0) * 1.5                       # 5km까지 거리 페널티
        cands.append((rank, p))
    return [p for _, p in sorted(cands)[:k]]

def kr_share_map(kr_stats, H):
    """호텔별 한국인 리뷰 비중(최근 1년) = 한국어 리뷰 ÷ 글이 있는 리뷰(text_1y). kr_n≥10만.
       별점만 남긴 리뷰는 언어(국적)를 알 수 없어 분모에서 뺀다 — 넣으면 한국인 비중이 낮게 나옴 (2026-10 검토)."""
    out = {}
    for (pid, period), r in kr_stats.items():
        if period != '1y' or pid not in H or not H[pid].get('ranked'): continue   # 순위 모수 = 리뷰 RANK_MIN 이상
        try: kr_n = int(float(r.get('kr_n') or 0))
        except (TypeError, ValueError): continue
        tn = H[pid].get('text_1y') or 0
        if kr_n >= 10 and tn > 0:
            out[pid] = min(kr_n / tn, 1.0)
    return out


def kr_rank_map(share):
    """한국인 비중 백분위 순위 (§2-a). {pid: pct_top} — 작을수록 상위.
       pct_top = round(100 * (해당보다 비중 큰 호텔 수 + 1) / 대상수)."""
    n = len(share)
    rank = {}
    for pid, ratio in share.items():
        bigger = sum(1 for o in share.values() if o > ratio)
        rank[pid] = max(1, round(100 * (bigger + 1) / n)) if n else None
    return rank


def kr_ratio_dist(share):
    """한국인 비중 오름차순 리스트 — 분포 막대 차트(§2-a)용."""
    return sorted(share.values())


def _has_station(chip):
    """실전정보 칩에 역 이름이 있는가 — '하카타역 10분'·'지하철역 6분' O, '역에서 조금 멂'·'도보 10분' X (2026-10)."""
    c = str(chip or '')
    return bool(re.search(r'[가-힣A-Za-z]{2,}역', c)) and not re.match(r'^\s*역', c)


def _station_text(answer):
    """실전정보 답변("후기가 갈려요. 하카타역에서 도보 5분 또는 10분…")에서 '하카타역 5분'처럼 역 이름+시간만 뽑아 최대 2개.
    못 뽑으면 '후기가 갈려요.'를 뺀 첫 문장(46자). 후기가 갈리면 뒤에 ' · 후기 갈림'."""
    a = re.sub(r'\*\*', '', answer or '').strip()
    split = a.startswith('후기가 갈려요')
    body = re.sub(r'^후기가 갈려요[.!]?\s*', '', a)
    found, seen = [], set()
    _STOP = ('다른', '가장', '가까운', '및', '인근', '근처', '주변')
    for m in re.finditer(r'((?:[가-힣A-Za-z]{2,}\s)?지하철역|[가-힣A-Za-z]{2,}역)(?:에서|까지|과|도|은|는)?[^.,\d]{0,14}?(\d[\d~\-]*\s*분)', body):
        st = m.group(1)
        if ' ' in st and st.split(' ')[0] in _STOP: st = st.split(' ', 1)[1]   # '다른 지하철역' → '지하철역', '와타나베도리 지하철역'은 유지
        if st in seen: continue
        seen.add(st); found.append(f'{st} {m.group(2).replace(" ", "")}')
        if len(found) == 2: break
    if found:
        txt = ', '.join(found)
    else:
        first = re.split(r'(?<=[.요다])\s', body)[0]
        txt = (first[:46] + '…') if len(first) > 47 else first
    return txt + (' · 후기 갈림' if split else '')


def period_label(h, mdata):
    """이 호텔 수치의 실제 기간 표기. 기본 '최근 1년'. 단 1년 넘은 리뷰가 하나도 없고(수집이 1년을 못 거슬러 감 —
    리뷰 많은 호텔의 수집 상한·신규 편입 등) 첫 리뷰가 1년 컷보다 늦으면 실제 개월 수('최근 6개월')로 표기.
    mdata = monthly[pid] {ym: (n, n_crit, n_warn)} — 13개월 창이라 첫 달은 월 단위 근사."""
    if not CITY['asof'] or h.get('analyzed_all', 0) > h.get('analyzed', 0):
        return '최근 1년'
    months = sorted(ym for ym, v in (mdata or {}).items() if v and v[0] > 0)
    if not months:
        return '최근 1년'
    from datetime import date as _date
    fy, fm = (int(x) for x in months[0].split('-'))
    ay, am, ad = (int(x) for x in CITY['asof'].split('-'))
    n = round((_date(ay, am, ad) - _date(fy, fm, 1)).days / 30.44)
    return '최근 1년' if n >= 12 else f'최근 {max(n, 1)}개월'


def _complete_months(asof, k=12):
    """asof 기준 완전월 k개 → [(ym 'YYYY-MM', '<N>월'), ...] 오름차순 (오래된→최신).
    asof 일자 < 28이면 asof월은 부분월로 보고 제외하고 그 앞 k개월을 사용 (CAT-TREND C-4)."""
    try:
        y, m, d = (int(x) for x in str(asof).split('-')[:3])
    except (ValueError, IndexError):
        return []
    end_y, end_m = y, m
    if d < 28:                      # asof월은 부분월 → 제외, 직전월을 마지막 완전월로
        end_m -= 1
        if end_m <= 0:
            end_m += 12; end_y -= 1
    out = []
    for off in range(k - 1, -1, -1):
        yy, mm = end_y, end_m - off
        while mm <= 0:
            mm += 12; yy -= 1
        out.append((f'{yy:04d}-{mm:02d}', f'{mm}월'))
    return out


def overall_trend_html(pid, monthly, monthly_cat, asof, city_avg=None):
    """전체 통합 월별 불만 리뷰 비율 (누적 스택 트렌드). 카테고리 차트와 동일 형태·데이터 가공.
    .sect.disappear 안 게이지 아래·인사이트 카드 위에 배치. 데이터 부족 시(합<10) 미노출.
    반환: (html, trendc_all_or_None). trendc_all은 window.TRENDC['all'] 주입용."""
    cmonths = _complete_months(asof, 12) if (monthly and asof) else []
    if not cmonths:
        return '', None
    mdata = (monthly or {}).get(pid) or {}
    pw, pc, pa = [], [], []      # 주의%, 심각%, 도시평균% (완전월 12개)
    sum_flag = 0
    for ym, _lbl in cmonths:
        n, nc, nw = mdata.get(ym, (0, 0, 0))
        pw.append(round(nw / n * 100, 1) if n else 0.0)
        pc.append(round(nc / n * 100, 1) if n else 0.0)
        pa.append((city_avg or {}).get(ym, 0.0))
        sum_flag += nc + nw
    if sum_flag < 10:                        # 가드(R-6): 저표본 차트 생략
        return '', None
    labels = [lbl for _ym, lbl in cmonths]
    trendc_all = {'m': labels, 'w': pw, 'c': pc, 'a': pa}
    tot = round(pw[-1] + pc[-1], 1)          # 합계 = 주의+심각 (배타이므로 합집합 비율)
    now_txt = f'{labels[-1]} {tot}% · {CITY["ko"]} 평균 {pa[-1]}%'
    dt = round((pw[-1] + pc[-1]) - (pw[-2] + pc[-2]), 1)
    if abs(dt) < 0.05:
        delta_txt = '지난달과 비슷해요'
    else:
        delta_txt = f'지난달보다 {abs(dt):.1f}%p {"높아졌어요" if dt > 0 else "낮아졌어요"}'
    # 기본 접힘(F7): 토글 버튼만 노출, 탭 시 차트 펼침(Chart.js는 펼칠 때 지연 초기화 — 0폭 canvas 함정 회피)
    html = (f'<div class="trend-fold">'
        f'<button type="button" class="trend-fold-btn btn-gray btn-block"><span class="tf-tit">월별 불만 리뷰 비율 보기</span><span class="tf-arrow"></span></button>'
        f'<div class="trend-fold-body">'
        f'<div class="cat-trend cat-trend-all">'
        f'<div class="ct-head"><span class="ct-tit">월별 불만 리뷰 비율</span>'
        f'<span class="ct-now">{E(now_txt)}</span></div>'
        f'<div class="ct-canvas"><canvas id="cat-trend-all"></canvas></div>'
        f'<div class="ct-delta">{E(delta_txt)}</div></div>'
        f'</div></div>')
    return html, trendc_all


def kr_pyramid(top_pct):
    """한국인 비중 순위 피라미드 — 전체 삼각형은 회색 외곽선(라운드 조인), 이 호텔 위치는 보라 선으로.
       위치 높이 = apex(상위)로부터 순위 백분위(상위=위쪽, 하위=아래쪽). 채우지 않음."""
    n = max(1.0, min(float(top_pct), 99.0))
    t = n / 100.0                                  # apex로부터 높이비율 = 순위 백분위
    ay, by, cx, bh = 12.0, 108.0, 80.0, 62.0       # apex y, base y, center x, base half-width
    cy = ay + (by - ay) * t                        # 위치선 y
    hw = bh * t
    lx, rx = cx - hw, cx + hw
    return (
        '<svg class="kp-svg" viewBox="0 0 160 120" xmlns="http://www.w3.org/2000/svg" '
        'role="img" aria-label="한국인 비중 순위 피라미드">'
        f'<polygon points="{cx},{ay} 146,{by} 14,{by}" '
        'style="fill:none;stroke:var(--line-strong);stroke-width:2.5;stroke-linejoin:round"/>'
        f'<line x1="{lx - 2:.1f}" y1="{cy:.1f}" x2="{rx + 2:.1f}" y2="{cy:.1f}" '
        'style="stroke:var(--primary);stroke-width:2.5;stroke-linecap:round"/>'
        f'<circle cx="{cx}" cy="{cy:.1f}" r="3.5" style="fill:var(--primary)"/>'
        '</svg>')

def kr_dist_bars(this_ratio, dist):
    """한국인 비중 분포 막대 차트 — 전체 호텔의 kr_ratio를 오름차순 정렬해 N개 막대로 샘플하고
       이 호텔 위치 막대만 강조색(--primary)으로. 캡처(지니계수 분포)와 같은 톤, 사이트 토큰 사용."""
    import bisect
    if not dist:
        return ''
    N = 20
    n = len(dist)
    mx = max(dist) or 1.0
    pos = bisect.bisect_left(dist, this_ratio) / max(n - 1, 1)   # 분포 내 위치 0~1
    hl = min(N - 1, max(0, round(pos * (N - 1))))
    bars = []
    for i in range(N):
        src = round(i / (N - 1) * (n - 1))
        v = this_ratio if i == hl else dist[src]
        h = max(v / mx, 0.08) * 100                              # 막대 높이(%), 0값도 최소 8%
        if i == hl:
            lab = f'<span class="kd-val">{round(this_ratio * 100)}%</span>'
            bars.append(f'<div class="kd-bar is-hl" style="height:{h:.0f}%">{lab}</div>')
        else:
            bars.append(f'<div class="kd-bar" style="height:{h:.0f}%"></div>')
    return (f'<div class="kd-chart" role="img" '
            f'aria-label="후쿠오카 호텔 한국인 비중 분포에서 이 호텔 위치">{"".join(bars)}</div>')


def korean_card(kr, h, kr_rank_pct=None, kr_dist=None, per='최근 1년'):
    """한국인 리뷰 현황 카드 (LLM-ANALYSIS §7.3 + DETAIL-UI-REVAMP §2). kr = kr_stats 1y 행, 표본 10건 미만이면 미노출.
    2026-10 검토 반영: ① 기간을 페이지 다른 숫자와 같은 최근 1년(전체기간 X) ② 한국인·전체 비교의 분모를 둘 다
    '글을 남긴 리뷰'로 — 별점만 리뷰는 언어를 몰라 한국인 쪽엔 못 들어가는데 전체 쪽에만 들어가면
    전체 비율이 희석돼 한국인이 평균 +7%p 더 부정적으로 보이는 착시(142곳 중 88곳 결론 뒤집힘)가 있었다."""
    def num(x):
        try: return float(x)
        except (TypeError, ValueError): return None
    if not kr or int(num(kr.get('kr_n')) or 0) < 10 or not h.get('text_1y'):
        return ''
    kr_n, text_n = int(num(kr['kr_n'])), int(h['text_1y'])
    ratio = round(min(kr_n / text_n, 1.0) * 100)
    kr_st, all_st = num(kr.get('kr_stars')), num(kr.get('all_stars'))
    # 심각·주의 리뷰 비율: 한국인(kr_risk, 한국어 글 리뷰 기준) vs 전체 글 리뷰(any_1y ÷ text_1y)
    kr_rk_raw = num(kr.get('kr_risk'))
    has_risk = kr_rk_raw is not None
    kr_rk_pct = kr_rk_raw * 100 if has_risk else None
    all_rk_pct = h.get('any_1y', 0) / text_n * 100
    small = kr_n < 30

    # 임계 (§2-c): 별점차 ±0.15, 위험비율차 ±1.5%p
    d_st = (kr_st - all_st) if (kr_st and all_st) else None
    # 인사이트 d_dp = 심각·주의 비율차(%p). risk 부재 시 실망확률(심각-only, 글 리뷰 기준)로 폴백.
    if has_risk:
        d_dp = kr_rk_pct - all_rk_pct
    else:
        d_dp = ((num(kr.get('kr_disappoint')) or 0) - h.get('crit_1y', 0) / text_n) * 100
    ST_TH, DP_TH = 0.15, 1.5
    # §2-c 인사이트 4케이스 (별점+위험비율 조합), 별점 없으면 위험비율축만 2케이스
    if d_st is not None:
        if d_st >= ST_TH and d_dp <= -DP_TH:
            insight = '한국 리뷰어의 만족도가 다른 나라 리뷰어보다 <b>높았어요</b>'
        elif d_st >= ST_TH and d_dp >= DP_TH:
            insight = '별점은 후하지만, <b>심각·주의 언급은 더 많았어요</b>'
        elif d_st <= -ST_TH and d_dp <= -DP_TH:
            insight = '별점은 박한 편이지만, <b>심각·주의 언급은 적었어요</b>'
        elif d_st <= -ST_TH and d_dp >= DP_TH:
            insight = '한국 리뷰어의 만족도가 다른 나라 리뷰어보다 <b>낮았어요</b>'
        else:
            insight = '한국인과 전체 리뷰어의 평가가 비슷한 호텔이에요'
    else:
        if d_dp <= -DP_TH:
            insight = '한국 리뷰어의 심각·주의 언급이 다른 나라보다 <b>적었어요</b>'
        elif d_dp >= DP_TH:
            insight = '한국 리뷰어의 심각·주의 언급이 다른 나라보다 <b>많았어요</b>'
        else:
            insight = '한국인과 전체 리뷰어의 평가가 비슷한 호텔이에요'

    # §2-d 심각 언급 문장 — 최근 1y 표본(≥10건) 있을 때만 노출.
    # 전기간 폴백은 kr-rows의 실망 확률과 동어반복(중복 표기)이라 제거.
    def num1(x):
        try: return float(x)
        except (TypeError, ValueError): return None
    n_serious = round((num1(kr.get('kr_disappoint')) or 0) * 100)
    if n_serious == 0:
        serious_txt = f'{per} 한국인 리뷰 중 실망 리뷰는 없었어요'
    else:
        serious_txt = f'{per} 한국인 리뷰 중 <b>{n_serious}%</b>가 실망 리뷰였어요'   # 실망 리뷰 정의는 실망 확률 ?·산출 방법과 동일
    serious_block = f'<div class="kr-serious">{serious_txt}</div>'

    # §2-b 비교 — 지표당 세로 막대 2개(한국인 primary vs 전체 회색), 값은 막대 위(목업①② 스타일).
    def vcol(role, frac, val_txt, is_ko):
        vcls = ' kv-val-ko' if is_ko else ''
        fcls = ' kv-fill-ko' if is_ko else ''
        ht = max(min(frac, 1.0), 0.04) * 100       # 막대 높이(%), 0값도 최소 4% 보이게
        return (f'<div class="kv-col"><div class="kv-val{vcls}">{val_txt}</div>'
                f'<div class="kv-track"><span class="kv-fill{fcls}" style="height:{ht:.0f}%"></span></div>'
                f'<div class="kv-lab">{role}</div></div>')
    def vgroup(tit, ko_frac, all_frac, ko_txt, all_txt):
        return (f'<div class="kv-group"><div class="kv-tit">{tit}</div>'
                f'<div class="kv-bars">{vcol("한국인", ko_frac, ko_txt, True)}'
                f'{vcol("전체", all_frac, all_txt, False)}</div></div>')
    vbars = ''
    if kr_st and all_st:
        vbars += vgroup('구글 평균 별점', kr_st / 5, all_st / 5, f'{kr_st:.1f}', f'{all_st:.1f}')
    footnote = ''
    if has_risk:
        # 스케일: 둘 다 작아도 막대가 보이게 max(kr,all,10%)로 정규화(상한 100%).
        norm = max(kr_rk_pct, all_rk_pct, 10.0)
        vbars += vgroup('불만 리뷰 비율', kr_rk_pct / norm, all_rk_pct / norm,
                        f'{round(kr_rk_pct)}%', f'{round(all_rk_pct)}%')
        footnote = (f'<div class="kr-foot">{per} 글 리뷰 기준{DSEP}<span class="seg">불만 리뷰 = 심각·주의 불만이 적힌 리뷰</span>'
                    f'{DSEP}<span class="seg">별점만 남긴 리뷰는 국적을 몰라 뺐어요</span></div>')

    # §2-a 한국인 비중 순위 — 분포 막대 차트(전체 호텔 중 이 호텔 위치 강조) + 평이한 부연설명.
    # 50% 초과는 '하위 M%'로 뒤집어 직관화. 부연: 상위 33% 이내=많은 편 / 하위 33%=적은 편 / 그 외=보통.
    dist_block = ''
    if kr_rank_pct:
        rank_txt = f'상위 {kr_rank_pct}%' if kr_rank_pct <= 50 else f'하위 {100 - kr_rank_pct}%'
        if kr_rank_pct <= 33:
            level = '<b>많은 편</b>이에요'
        elif kr_rank_pct >= 67:
            level = '<b>적은 편</b>이에요'
        else:
            level = '<b>보통</b> 수준이에요'
        sub = f'{CITY["ko"]} 호텔 중 한국인 투숙객이 {level}'
        this_ratio = min(kr_n / text_n, 1.0)
        chart = kr_dist_bars(this_ratio, kr_dist) if kr_dist else kr_pyramid(kr_rank_pct)
        dist_block = (f'<div class="kr-dist">{chart}'
                      f'<div class="kp-cap">한국인 비중 <b>{CITY["ko"]} {rank_txt}</b></div>'
                      f'<div class="kp-sub">{sub}</div></div>')

    count_txt = f'{per} 글 리뷰 중 한국어 <b>{kr_n:,}</b>건 ({ratio}%){" · 참고용" if small else ""}'
    return f'''
        <div class="sect kr-card">
            <div class="head kr-head">
                <h2 class="title">한국인 리뷰 현황</h2>
                <div class="kr-count">{count_txt}</div>
            </div>
            {dist_block}
            <div class="kr-vbars">{vbars}</div>
            {footnote}
            <div class="kr-insight">{insight}</div>
            {serious_block}
        </div>'''


def gallery_pics(meta):
    """상세 맨 위 사진 [{u 주소, cap 설명, by 출처}]. 영상을 만든 호텔은 고른 손님 사진까지(hotel_guide.gallery), 나머지는 구글 지도 사진 그대로."""
    g = meta.get('r2_imgs') or []
    return hotel_guide.gallery(SLUG.get(meta.get('place_id')), g) or [{'u': u, 'cap': '', 'by': ''} for u in hotel_facts.shown_photos(SLUG.get(meta.get('place_id')), g)]


def pc_gallery_html(meta, name, fallback):
    """PC 사진 그리드(pc.css에서만 표시): 장수에 맞춰 1 / 2 / 3 / 4 / 5장 배치(KAYAK·Klook 1+4 패턴).
       호텔 사진이 대부분 1~2장(가로 960px)이라 장수별 레이아웃을 따로 둔다. 첫 장은 모바일 히어로와 같은 URL(캐시 공유)."""
    pics = gallery_pics(meta)
    imgs = [p['u'] for p in pics][:5] or [fallback]
    n = len(imgs)
    cells = ''
    for i, u in enumerate(imgs):
        lazy = '' if i == 0 else ' loading="lazy"'
        cells += f'<div class="pg-cell pg-{i}" data-i="{i}" role="button" tabindex="0" aria-label="사진 {i + 1} 크게 보기"><img src="{E(u)}" alt="{E(name)} {E(pics[i]["cap"] if pics else "") or f"사진 {i + 1}"}" width="960" height="640"{lazy}></div>'
    more = f'<span class="pg-count">사진 {len(pics)}장</span>' if len(pics) > 1 else ''
    return f'<div class="pc-gallery g{n}">{cells}{more}</div>'

def gallery_html(meta, name, fallback):
    """상세 히어로: 사진 2장+면 Swiper 갤러리(점 표시·스와이프), 아니면 단일 이미지."""
    pics = gallery_pics(meta)
    imgs = [p['u'] for p in pics]
    if len(imgs) < 2:
        return f'<div class="visual"><img src="{E(imgs[0] if imgs else fallback)}" alt="{E(name)}" width="800" height="600"></div>'
    # 히어로 갤러리: 첫 장 즉시(LCP)·둘째 장까지 src, 나머지는 data-src → js/detail-page.js가 지금 사진 앞뒤 두 장씩 채운다(2026-12-25, 사진이 20장 넘는 호텔이 생김)
    slides = ''.join(
        f'<div class="swiper-slide" data-i="{i}"><img ' + (f'src="{E(u)}"' if i < 2 else f'src="{BLANK_GIF}" data-src="{E(u)}"')
        + f' alt="{E(name)}{" " + E(pics[i]["cap"]) if pics[i]["cap"] else ""}" width="800" height="600"'
        + (' fetchpriority="high"' if i == 0 else ' decoding="async"') + '></div>'
        for i, u in enumerate(imgs))
    cap = f'<div class="gallery-cap" hidden></div>' if any(p['cap'] for p in pics) else ''
    return (f'<div class="visual"><div class="swiper hotel-gallery">'
            f'<div class="swiper-wrapper">{slides}</div>'
            f'<div class="swiper-pagination"></div>'
            f'<div class="gallery-count">1 / {len(imgs)}</div>{cap}'
            f'</div></div>')


def crit_rank_map(H):
    """scored 호텔의 p_crit 오름차순 백분위. {pid: pct_top} — 작을수록 실망확률이 낮은(안전한) 상위."""
    scored = [(h['p_crit'], pid) for pid, h in H.items() if h['scored']]
    n = len(scored)
    if not n: return {}
    return {pid: round(100 * (sum(1 for v, _ in scored if v < p) + 1) / n) for p, pid in scored}

def _jsonld(obj):
    """JSON-LD script 태그. </script> 조기 종료 방지를 위해 </ 이스케이프."""
    return ('<script type="application/ld+json">'
            + json.dumps(obj, ensure_ascii=False).replace('</', '<\\/')
            + '</script>')

ORG_ID = f'{BASE}/#organization'
WEBSITE_ID = f'{BASE}/#website'

def org_ld():
    """운영 주체(E-E-A-T) — 홈·소개·상세·허브 JSON-LD에 같은 @id로 들어간다(SEO-GOOGLE §3-4)."""
    return {'@type': 'Organization', '@id': ORG_ID, 'name': '캐치플로', 'alternateName': 'CATCHFLAW',
            'url': f'{BASE}/', 'logo': f'{BASE}/img/favicon.svg', 'email': CONTACT_EMAIL, 'sameAs': SOCIAL_LINKS}

def jsonld_detail(pid, meta, page_title=''):
    url = hotel_abs(pid)
    def num(x):
        try: return float(x)
        except (TypeError, ValueError): return None
    addr = {'@type': 'PostalAddress', 'addressLocality': 'Fukuoka', 'addressRegion': 'Fukuoka', 'addressCountry': 'JP'}
    if meta.get('address'): addr['streetAddress'] = meta['address']   # 빈 문자열은 검증 도구가 경고(SEO-GOOGLE §3-4)
    hotel = {
        '@type': 'Hotel', '@id': f'{url}#hotel',
        'name': meta['title'], 'url': url, 'address': addr,
    }
    if meta.get('sub_title'): hotel['alternateName'] = meta['sub_title']   # 일본어 공식명 — 엔터티 대조
    imgs = hotel_facts.shown_photos(SLUG.get(pid), meta.get('r2_imgs') or [])[:3] or ([meta['r2_img']] if meta.get('r2_img') else
            ([f'{BASE}/img/hotels/{pid}.jpg'] if meta.get('local_img') else []))
    if imgs: hotel['image'] = imgs if len(imgs) > 1 else imgs[0]
    lat, lng = num(meta.get('latitude')), num(meta.get('longitude'))
    if lat and lng:
        hotel['geo'] = {'@type': 'GeoCoordinates', 'latitude': lat, 'longitude': lng}
    if meta.get('price_txt'):
        hotel['priceRange'] = meta['price_txt']
    m = re.match(r'(\d)성급', meta.get('hotel_stars') or '')
    if m:
        hotel['starRating'] = {'@type': 'Rating', 'ratingValue': int(m.group(1))}
    # aggregateRating 의도적 미포함: 평점 출처가 구글 지도라 리뷰 스니펫 정책(타 사이트 평점 집계 마크업 금지) 위반.
    # 자체 사용자 평점이 생기기 전까지 넣지 말 것.
    crumbs = {
        '@type': 'BreadcrumbList',
        'itemListElement': [
            {'@type': 'ListItem', 'position': 1, 'name': '캐치플로', 'item': f'{BASE}/'},
            {'@type': 'ListItem', 'position': 2, 'name': f'{CITY["ko"]} 호텔', 'item': f'{BASE}/hotels'},   # /search는 JS 페이지 → 전체 목록
            {'@type': 'ListItem', 'position': 3, 'name': meta['title'], 'item': url},
        ],
    }
    page = {'@type': 'WebPage', '@id': url, 'url': url, 'name': page_title or meta['title'], 'inLanguage': 'ko',
            'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': f'{url}#hotel'}, 'publisher': {'@id': ORG_ID}}
    mod = LASTMOD.get(pid) or CITY.get('asof')
    if mod: page['dateModified'] = mod   # 사이트맵 lastmod와 같은 값(가장 최근 리뷰일)
    return _jsonld({'@context': 'https://schema.org', '@graph': [hotel, page, org_ld(), crumbs]})

# ── B층 FAQ 섹션 (TAXONOMY-V4 §3-d). faq = [{t,g,q,a,c:[chips],e:[{q,d,st,o}],n}] 또는 None ──
FAQ_GROUP_ORDER = ['가족·인원', '시설·어메니티', '서비스·정책', '위치']
FAQ_GROUP_LABEL = {'가족·인원': '가족', '시설·어메니티': '시설', '서비스·정책': '정책', '위치': '위치'}   # 탭 라벨만 줄임(DESIGN-SYSTEM-V3 §6-2) — data-g는 원래 그룹명 그대로

def _faq_date(d):
    """근거 날짜 YY.MM.DD (예 26.02.19)."""
    d = str(d or '')[:10]
    return d[2:].replace('-', '.') if len(d) == 10 else d.replace('-', '.')

# F23: 토픽별 ko 키워드 — **정본은 pipeline/faq_topics.py TOPICS** (pipeline/은 gitignored라 프론트 빌드용 복제.
# faq_topics 변경 시 여기도 동기화). 인용 하이라이트 전용 — 원문 글자는 변형하지 않고 <b>로 감싸기만 한다.
FAQ_KO_KW = {
    'family': ['아이', '아기', '유아', '애기', '가족', '키즈'],
    'beds': ['엑스트라베드', '침대 추가', '트윈', '더블', '소파베드', '침대'],
    'bath': ['대욕장', '온천', '사우나', '스파', '목욕탕'],
    'breakfast': ['조식', '아침식사', '뷔페'],
    'kitchen': ['냉장고', '전자레인지', '주방', '세탁', '런드리', '인덕션'],
    'luggage': ['짐 보관', '짐을 맡', '캐리어 보관', '수하물', '짐 맡', '짐'],
    'checkout': ['레이트 체크아웃', '얼리 체크인', '일찍 체크인', '늦은 체크아웃', '체크아웃', '체크인'],
    'parking': ['주차'],
    'elevator': ['엘리베이터', '엘베', '계단'],
    'access': ['역에서', '도보', '걸어서', '공항에서'],
}
_FAQ_NUM_RX = r'\d[\d,]*\s?(?:분|엔|층)|무료|유료'

def faq_hl(text, topic):
    """근거 인용 결정적 하이라이트(F23): 토픽 ko 키워드 + 숫자단위(N분|N엔|N층|무료|유료)만 <b> 래핑.
    원문 무변형 — escape 후 감싸기만. 창작·의역 아님."""
    t = E(str(text or ''))
    kws = sorted((k for k in FAQ_KO_KW.get(topic, []) if k), key=len, reverse=True)
    pats = [re.escape(E(k)) for k in kws] + [_FAQ_NUM_RX]
    return re.sub('(' + '|'.join(pats) + ')', r'<b>\1</b>', t)

def faq_answer_html(a):
    """답변 렌더(F23): emph(**→primary span) 후 문장 종결('다. '/'요. ')마다 줄바꿈."""
    return re.sub(r'(?<=[다요])\.\s+', '.<br>', emph(a or ''))

def orig_link_label(o):
    """F32+F39: 원문 링크 라벨 — '출처에서 보기 ↗'(리뷰 시트 js/detail-page.js origLink와 같은 말, 2026-10-10). 목적지 URL은 현행 그대로(변형 금지)."""
    return f'{o}에서 보기 ↗' if o else '원래 사이트에서 보기 ↗'

def _faq_ev_preview(ev, topic=''):
    """FAQ 카드 내 리뷰 근거 미니카드 — 고객 id(마스킹) 우선, 출처는 보조, 별점 있으면 별점(§7: 별 0개 금지)."""
    st = ev.get('st')
    try: stw = int(float(st)) * 20
    except (TypeError, ValueError): stw = 0
    star = f'<span class="star"><i style="width:{stw}%"></i></span>' if stw else ''
    d = _faq_date(ev.get('d'))
    iso = str(ev.get('d') or '')[:10]
    # F27: 날짜 옆 상대시간 뱃지 자리(fe-rel) — 클라이언트 JS가 채움(빌드시점 고정 아님)
    date_html = (f'<span class="fe-date">{d}</span><span class="rel-badge" data-d="{E(iso)}"></span>'
                 if d else '')
    meta = (f'<span class="fe-name">{E(mask_name(ev.get("rn")))}</span>'
            f'<span class="fe-src">{E(ev.get("o") or "Google")}</span>{star}{date_html}')
    # F32: 근거 미니카드 원문 링크 (url 빈값이면 미출력, 저장값 그대로)
    u = ev.get('u') or ''
    link = (f'<a class="fe-link" href="{E(u)}" target="_blank" rel="noopener">{orig_link_label(ev.get("o") or "Google")}</a>'
            if u else '')
    return (f'<li class="fe-item"><div class="fe-meta">{meta}</div>'
            f'<div class="fe-q">"{faq_hl(ev.get("q") or "", topic)}"</div>{link}</li>')

def faq_section(faq, price_html='', pid=None, loc_html=''):
    """F12+F18: 필터 탭 + 컴팩트 리스트(접힘=Q+칩 / 펼침=답변→근거 3개→더보기 시트). e 최대 8.
    price_html(4A): 맨 위 '가격' 행(접지 않음) — 평일·주말 가격을 시트 안에만 숨기지 않는다(v3 §6-8).
    pid: 폴백 근거를 data/fe/{pid}.json으로 따로 내보낼 때 쓴다(상세 경량화)."""
    if not faq: return ''
    by_g = defaultdict(list)
    for item in faq:
        by_g[item.get('g') or '기타'].append(item)
    present = [g for g in FAQ_GROUP_ORDER if by_g.get(g)]
    if loc_html and '위치' not in present: present.append('위치')   # UX-2611 C: 주소·지도가 '위치' 탭을 채운다(리뷰 유래 카드가 없어도)
    if not present: return ''
    tabs = ['<button type="button" class="faq-tab is-on" data-g="">전체</button>']
    tabs += [f'<button type="button" class="faq-tab" data-g="{E(g)}">{E(FAQ_GROUP_LABEL.get(g, g))}</button>' for g in present]
    cards = []
    faqevid = {}
    for g in present:
        for it in sorted(by_g[g], key=lambda x: -(x.get('n') or 0)):
            t = str(it.get('t') or '')
            evlist = [ev for ev in (it.get('e') or []) if ev.get('q')]
            chips = ' · '.join(E(c) for c in (it.get('c') or [])[:4] if c)   # 키워드 알약 → 메타 글줄(§6-3: .faq-chip 삭제)
            chips_html = f'<p class="faq-chips">{chips}</p>' if chips else ''
            ev_block = ''
            if evlist:
                prev = ''.join(_faq_ev_preview(ev, t) for ev in evlist[:3])
                more = ''
                # FAQ-LAZYLOAD: 라벨 N = nt(최근1년 매칭 총수, export_faq_reviews.py) — 없거나 근거수 이하면 근거수 폴백
                try: nt = int(it.get('nt') or 0)
                except (TypeError, ValueError): nt = 0
                n_label = nt if nt > len(evlist) else len(evlist)
                if n_label > 3:
                    # 시트용 evidence(R2 fetch 실패 시 폴백): rn은 마스킹된 n으로만 내보냄(실명 금지 — LEGAL §3). qh=하이라이트 HTML(F23). u/l/tf=F28 동형화용
                    faqevid[t] = [{'q': ev.get('q') or '', 'qh': faq_hl(ev.get('q') or '', t),
                                   'd': ev.get('d') or '', 'st': ev.get('st'),
                                   'o': ev.get('o') or 'Google', 'n': mask_name(ev.get('rn')),
                                   'u': ev.get('u') or '', 'l': ev.get('l') or '', 'tf': ev.get('tf') or ''}
                                  for ev in evlist]
                    more = (f'<button type="button" class="btn-gray btn-block" data-act="faq-more" data-topic="{E(t)}" '
                            f'data-q="{E(it.get("q") or "")}">리뷰 {n_label}건 모두 보기</button>')
                ev_block = (f'<div class="faq-ev-head">실제 투숙객 리뷰</div>'
                            f'<ul class="faq-ev">{prev}</ul>{more}')
            # F18: 접힘(기본) = Q.질문+칩 한 덩어리 / 펼침 = 답변·근거(.faq-body)
            cards.append(f'''<div class="faq-card" id="faq-{E(t)}" data-group="{E(g)}">
                <button type="button" class="faq-q"><span class="q-pre">Q.</span><span class="q-txt">{E(it.get('q') or '')}</span><span class="faq-arrow"></span></button>
                {chips_html}
                <div class="faq-body">
                    <p class="faq-a">{faq_answer_html(it.get('a'))}</p>
                    {f'<p class="faq-src">{E(it["src"])}</p>' if it.get('src') else ''}
                    {ev_block}
                </div>
            </div>''')
    if faqevid and pid:   # 폴백 근거(R2 실패 때만 씀)는 정적 JSON으로 — HTML 경량화(2026-10-10)
        SIDE_FILES[f'data/fe/{pid}.json'] = json.dumps(faqevid, ensure_ascii=False, separators=(',', ':'))
        evid_script = f'<script>window.FAQEVID_URL={json.dumps(f"../data/fe/{pid}.json")};</script>'
    else:
        evid_script = (f'<script>window.FAQEVID={json.dumps(faqevid, ensure_ascii=False)};</script>' if faqevid else '')
    return f'''<div class="sect faq" id="hotel-faq">
            <div class="head"><h2 class="title">리뷰로 확인한 실전 정보</h2>
            <div class="desc">{'투숙객 리뷰와 호텔 안내로 정리했어요' if any(it.get('src') for it in faq) else '투숙객 리뷰에서 뽑았어요'}{DSEP}<span class="seg">정책은 바뀔 수 있으니 호텔에 확인하세요</span></div></div>
            {price_html}
            <div class="faq-tabs tabs-u">{''.join(tabs)}</div>
            <div class="faq-cards">{''.join(cards)}</div>
            {f'<div class="faq-loc location" data-group="위치"><div class="faq-loc-h">위치</div>{loc_html}</div>' if loc_html else ''}
        </div>{evid_script}'''

def social_section(soc, name):
    """소셜 후기 (SOCIAL) — 네이버 블로그 후기 top3 + 유튜브 후기 영상.
    블로그: 카드(제목·블로거·썸네일) → 바텀시트 iframe(원본 그대로, 이탈 없음).
    영상: lite-embed(썸네일 → 탭 시 인페이지 재생, 쇼츠는 세로 카드). 콘텐츠 없으면 미노출."""
    if not soc: return ''
    blogs = soc.get('b') or []
    vids = soc.get('v') or []
    out = []
    if blogs:
        cards = []
        for i, b in enumerate(blogs):
            # 네이버 API 제목의 &lt; &quot; 등을 글자로 되돌린 뒤 이스케이프(그대로 E()하면 '&lt;'가 화면에 보였다, 2026-11-12)
            b = dict(b, t=html.unescape(html.unescape(b.get('t') or '')), by=html.unescape(b.get('by') or ''))
            # referrerpolicy=no-referrer 필수 — pstatic 썸네일이 외부 referer를 핫링크 차단(403 실측)
            img = (f'<img src="{E(b["img"])}" alt="" loading="lazy" referrerpolicy="no-referrer" '
                   f'onerror="this.parentNode.classList.add(\'no-img\')">'
                   if b.get('img') else '')
            d = str(b.get('d') or '')
            dd = f'{d[:4]}. {d[4:6]}. {d[6:8]}' if len(d) == 8 else d
            meta = ' · '.join(x for x in [b.get('by') or '', dd] if x)
            hide = ' nb-hidden' if i >= 3 else ''       # 기본 3개 + 더보기 펼침
            cards.append(f'''<button type="button" class="nb-card{hide}" data-url="{E(b['u'])}" data-title="{E(b['t'])}">
                <span class="nb-main"><span class="nb-tit">{E(b['t'])}</span>
                <span class="nb-meta">{E(meta)}</span></span>
                <span class="nb-thumb{'' if img else ' no-img'}">{img}</span>
            </button>''')
        more = (f'<button type="button" class="btn-gray btn-block" data-act="nb-more">블로그 후기 {len(blogs) - 3}건 더 보기</button>'
                if len(blogs) > 3 else '')
        out.append(f'''<div class="sect social-blog">
            <div class="head"><h2 class="title">네이버 블로그 후기</h2>
            <div class="desc">네이버 상위 글을 여기서 바로 읽어요</div></div>
            <div class="nb-list">{''.join(cards)}</div>
            {more}
        </div>''')
    if vids:
        slides = []
        for v in vids:
            scls = ' is-shorts' if v.get('s') else ''
            badge = '<span class="yt-badge">Shorts</span>' if v.get('s') else ''
            slides.append(f'''<li class="swiper-slide yt-slide{scls}">
                <div class="yt-card" data-vid="{E(v['id'])}" data-title="{E(v['t'])}">
                    <div class="yt-thumb"><img src="https://i.ytimg.com/vi/{E(v['id'])}/hqdefault.jpg" alt="" loading="lazy"><span class="yt-play"></span>{badge}</div>
                    <div class="yt-tit">{E(v['t'])}</div>
                    <div class="yt-ch">{E(v.get('ch') or '')}</div>
                </div>
            </li>''')
        out.append(f'''<div class="sect social-video">
            <div class="head"><h2 class="title">관련 영상</h2>
            <div class="desc">유튜브 후기 영상을 여기서 바로 봐요</div></div>
            <div class="yt-slider"><ul class="swiper-wrapper">{''.join(slides)}</ul></div>
        </div>''')
    return '\n'.join(out)


# 블로그 후기 시트(v3 §5-8 ⑧): A 페이지 시트 · H1 고정 문구(블로그 제목은 iframe이 보여 줌) · F3 회색 '네이버에서 보기'
BLOG_SHEET_HTML = '''<div class="ov" data-ov="sheet" id="ov-blog" role="dialog" aria-modal="true" aria-labelledby="ov-blog-t" hidden>
            <div class="ov-dim"></div>
            <section class="ov-panel ov-w-lg">
                <header class="ov-head ov-head--bar"><button type="button" class="ov-back" aria-label="이전" hidden></button><h2 class="ov-title" id="ov-blog-t">네이버 블로그 후기</h2><button type="button" class="ov-close" aria-label="닫기"></button></header>
                <div class="ov-body bs-body"><iframe id="bs-frame" title="네이버 블로그 후기" src="about:blank" referrerpolicy="no-referrer-when-downgrade"></iframe></div>
                <footer class="ov-foot ov-foot--f3"><a class="btn-gray" id="bs-link" href="#" target="_blank" rel="noopener">네이버에서 보기</a></footer>
            </section>
        </div>'''


def faq_jsonld(faq):
    """FAQPage 스키마 (answer = ** 제거 평문 + chips 포함). 항목 없으면 None."""
    if not faq: return None
    entries = []
    for it in faq:
        q = (it.get('q') or '').strip()
        a_plain = re.sub(r'\*\*(.+?)\*\*', r'\1', it.get('a') or '').replace('**', '').strip()
        chips = [c for c in (it.get('c') or []) if c]
        if chips:
            a_plain = (a_plain + ' (' + ', '.join(chips) + ')').strip()
        if q and a_plain:
            entries.append({'@type': 'Question', 'name': q,
                            'acceptedAnswer': {'@type': 'Answer', 'text': a_plain}})
    if not entries: return None
    return {'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': entries}

SERP = Counter()   # 빌드 로그용: 검색 제목·썸네일 분포
RARE_SHORT = {'벌레': '벌레', '곰팡이': '곰팡이', '동네 분위기': '밤길', '객실 보안': '보안'}   # 썸네일 배지·제목용 짧은 이름
FAMILY_MIN_EVID = 10   # '아이랑 가도 될까?' 제목 = 아이 동반 실전정보(FAQ family)의 근거 리뷰가 이만큼 있을 때만


def serp_pack(pid, name, meta, h, city, per, neg, pos, faq):
    """검색 결과 한 줄(제목·요약·썸네일)의 재료 — SEO-GOOGLE 후속(2026-11-09 사용자 확정). 채점 호텔 전용.
       근거: 네이버 카페 숙소 글 1,000건의 질문은 'A vs B'·'아이랑'·'위치' 순이고, 호텔명 뒤 검색어는 조식·대욕장·위치·후기·단점.
             '실망 확률'은 처음 보는 사람이 모르는 말이라 제목·썸네일에서 빼고 요약문 끝에만 남긴다.
       새 계산 없음 — 전부 상세 화면의 다른 자리와 같은 값:
         확인할 3가지 = ① 한눈에 보기 '걸리는 점' 1위(없으면 '두드러진 불만 없음') ② '괜찮은 점' 1위(없으면 가까운 역) ③ 벌레 심각 리뷰 건수
         제목 = 아이 동반 FAQ 근거가 FAMILY_MIN_EVID건 이상(캡슐 제외)이면 '{호텔} 아이랑 가도 될까? 확인할 3가지', 아니면 '{호텔} 예약 전 확인할 3가지: a·b·c'
         썸네일(scripts/og_card.py) = 위 노랑 배지 '{①의 항목} 주의'(걸리는 점이 있을 때만 — 빨강 없음) + 아래 '벌레 0건'(최근 1년 벌레 리뷰 0건일 때)
                                     → 곰팡이 0건 → '{②} 적음' → '리뷰 분석'. 매주 바뀌는 숫자는 넣지 않는다."""
    nm, n = card_name(name), h['analyzed']
    sub = lambda k: h['cats'][SUB_CAT[k]]['subs'][k]
    crit = lambda k: int(sub(k).get('crit_1y', 0) or 0)
    cnt = lambda k: int(sub(k).get('count_1y', 0) or 0)

    def neg_item(x):      # (짧은 이름, 문장용 평문) — '옆방·복도 소음 불만(최근 1년 리뷰의 4.5%)' → '… 불만 4.5%'
        kind, plain = x[5]
        return (RARE_SHORT.get(x[6]) or cat_ko(x[3]),
                re.sub(r'\([^()]*리뷰의 ([\d.]+%)\)$', r' \1', plain) if kind == 'np' else f'{plain}은 점')

    neg, pos = list(neg), list(pos)
    chip = None
    if neg:
        la, A = neg_item(neg[0])
        chip = f'{la} 주의'
    else:
        la, A = '단점', '두드러진 불만 없음'
    lb = B = None
    if pos:
        kind, a, b = pos[0]
        lb, B = (a.replace(' 불만', ''), f'{a} {re.sub(r"적어요$", "적음", b)}') if kind == 'cat' else ('역 거리', a)
    if not B:
        st = nearest_station(meta.get('latitude'), meta.get('longitude'))
        if st: lb, B = '역 거리', f'{st[0]} 도보 {st[1]}분'
    if not B and len(neg) > 1:
        lb, B = neg_item(neg[1])
        if lb == la: lb = neg[1][4] or lb
    if not B:
        lb, B = '구글 평점', f'구글 평점 ★{meta.get("total_score")}'
    if neg and neg[0][6] == '벌레':
        lc, C = '곰팡이', f'곰팡이 심각 리뷰 {crit("곰팡이")}건'
    else:
        lc, C = '벌레', f'벌레 심각 리뷰 {crit("벌레")}건'
    if cnt('벌레') == 0: cap, dot = '벌레 0건', True
    elif cnt('곰팡이') == 0: cap, dot = '곰팡이 0건', True
    elif pos and pos[0][0] == 'cat': cap, dot = f'{pos[0][1]} 적음', True
    else: cap, dot = '리뷰 분석', False

    fam = next((x for x in (faq or []) if x.get('t') == 'family'), None)
    family = bool(fam and (fam.get('n') or 0) >= FAMILY_MIN_EVID and not _is_capsule(pid, meta))
    title = f'{nm} 아이랑 가도 될까? 확인할 3가지' if family else f'{nm} 예약 전 확인할 3가지: {la}·{lb}·{lc}'

    v, avg = pct(h['p_crit']), pct(city['crit'])
    s3 = f'확인할 3가지는 {A}, {B}, {C}{josa(C, "이에요", "예요")}.'
    sp = (f'실망 확률 {v}%({CITY["ko"]} 평균 {avg}%).' if h['ranked'] else
          f'실망 확률 {v}%({CITY["ko"]} 평균 {avg}%), 리뷰가 {n:,}건뿐이라 참고용이에요.')
    chips = [c for c in (fam.get('c') or []) if c][:2] if family else []
    cands = []
    if chips:
        cands += [f'{nm} 아이 동반 후기 요약: {", ".join(chips)}. {s3} {sp}', f'{nm} 아이 동반 후기 요약: {chips[0]}. {s3} {sp}']
    cands += [f'{nm}{josa(nm, "은", "는")} {per} 리뷰 {n:,}건을 분석했어요. {s3} {sp}', f'{nm} {s3} {sp}',
              f'{nm} 확인할 3가지: {la}·{lb}·{lc}. 실망 확률 {v}%({CITY["ko"]} 평균 {avg}%).']
    desc = next((c for c in cands if len(c) <= 150), cands[-1])
    SERP['n'] += 1; SERP['family'] += family; SERP['chip'] += bool(chip); SERP['cap:' + (cap if not dot or cap.endswith('0건') else '불만 적음')] += 1
    return {'title': title, 'desc': desc, 'chip': chip, 'cap': cap, 'dot': dot, 'family': family, 'items': (A, B, C)}


def answer_paragraph(name, h, city, per, v_ans='', tier_txt='', neg=(), pos=(), has_price=False):
    """상세 '답 문단'(SEO-CRAWL-DESIGN §4) — 호텔명·기간·리뷰 수·실망 확률·평균·판정·걸리는 점·괜찮은 점·기준일이 한 문단에 다 있는
       인용용 첫 문단(AI가 문단 하나만 떼어 가도 뜻이 서게). 반환 (<p class="info-answer"> HTML, meta description 평문).
       재료는 전부 화면의 다른 숫자와 같은 변수: n = 요약 3칸 '분석 리뷰' · v = 실망 확률 · v_ans = 위험도 섹션 v_head와 같은 분기 ·
       neg = 한눈에 보기 _neg(6번째 = (종류, 평문)) · pos = _pos와 같은 순서의 평문. 새 계산 없음.
       description = 첫 문장(+순위 구간) + 걸리는 점 문장 — 150자 안에 들어가는 만큼만(head()가 150자에서 자르니 문장 단위로 끊는다)."""
    nm = card_name(name)                              # 영문 괄호 병기를 뺀 이름 — '… (The Royal Park…)은' 같은 조사 어긋남 방지
    subj = f'{E(nm)}{josa(nm, "은", "는")}'
    asof = CITY.get('asof')
    tail = f' ({int(str(asof)[:4])}년 {md_ko(asof)} 기준, 캐치플로)' if asof else ' (캐치플로)'
    n = h['analyzed']
    if not h['scored']:
        what = '위치·가격·구글 평점' if has_price else '위치·구글 평점'
        head_s = [f'{subj} 분석한 리뷰가 <b>{n:,}건</b>뿐이라 아직 실망 확률을 내지 않았어요.',
                  f'{MIN_REVIEWS}건 이상 쌓이면 공개해요.']
        rest, neg_only = f'{what}은 이 페이지에서 볼 수 있어요.', ''
    else:
        v, avg = pct(h['p_crit']), pct(city['crit'])
        if h['ranked']:                               # (1) 채점 + 순위 모수
            head_s = [f'{subj} {E(per)} 투숙객 리뷰 <b>{n:,}건</b>을 분석한 결과 실망 확률 <b>{v}%</b>로, {E(v_ans)}.']
            if tier_txt:
                head_s.append(f'{E(tier_txt)}{josa(tier_txt, "이에요", "예요")}.')
        else:                                         # (2) 채점 + 리뷰 적음 — 참고용임을 먼저(위험이 확실하면 위험 판정 유지)
            head_s = [f'{subj} {E(per)} 리뷰가 <b>{n:,}건</b>뿐이라 참고용이에요.',
                      (f'그 리뷰로 본 실망 확률은 <b>{v}%</b>로 {E(v_ans)}.' if v_ans else
                       f'그 리뷰로 본 실망 확률은 <b>{v}%</b>({E(CITY["ko"])} 평균 {avg}%)예요.')]
        items = [x[5] for x in list(neg)[:2]]
        p0 = pos[0] if pos else None
        def pos_sent(p):                              # 괜찮은 점 완결 문장
            kind, a, b = p
            return f'{a}{josa(a, "은", "는")} {b}.' if kind == 'cat' else f'{a}으로 가까워요.'
        if items and items[0][0] == 'cl':             # 폴백(최고 위험 항목) — 절이라 '걸리는 점은 …' 틀 대신 그대로 잇는다
            stem = items[0][1]
            neg_only = f'{stem}아요.'
            rest = f'{stem}고, {pos_sent(p0)}' if p0 else neg_only
        elif items:
            a = [t for _, t in items]
            joined = a[0] if len(a) == 1 else f'{a[0]}{josa(a[0], "과", "와")} {a[1]}'
            neg_only = f'걸리는 점은 {joined}{josa(joined, "이에요", "예요")}.'
            rest = f'걸리는 점은 {joined}{josa(joined, "이고", "고")}, {pos_sent(p0)}' if p0 else neg_only
        elif p0:                                      # 걸리는 점 없음 — 한눈에 보기 '두드러진 불만이 없는 호텔'과 같은 판정
            kind, a, b = p0
            lead = f'{a}{josa(a, "이", "가")} {re.sub(r"적어요$", "적고", b)}' if kind == 'cat' else f'{a}으로 가깝고'
            rest, neg_only = f'{lead}, 두드러진 불만은 없어요.', ''
        else:
            rest, neg_only = '항목별 불만은 평균과 비슷해요.', ''
    # ── 화면용은 짧게(2026-10-20 사용자 피드백: 긴 문단이 안 읽히고 줄바꿈이 나쁨): 판정 한 문장 + 근거 한 줄.
    #    호텔명은 바로 위 h1, 걸리는 점·괜찮은 점은 바로 아래 '한눈에 보기'가 맡는다. 긴 전체 문장은 description(desc)에만 남긴다.
    _nw = lambda t: re.sub(r'(평균\(\d+%\)(?:보다|과))', r'<span class="nw">\1</span>', t)
    _asof_txt = f'{int(str(asof)[:4])}년 {md_ko(asof)} 기준' if asof else ''
    if not h['scored']:
        lead = f'분석한 리뷰가 <b>{n:,}건</b>뿐이라 아직 실망 확률을 내지 않았어요. {MIN_REVIEWS}건 이상 쌓이면 공개해요.'
        basis = _asof_txt
    elif h['ranked']:
        lead = f'<span class="nw">실망 확률 <b>{v}%</b>로</span> {_nw(E(v_ans))}.' + (f' {E(tier_txt)}{josa(tier_txt, "이에요", "예요")}.' if tier_txt else '')
        basis = ' · '.join(x for x in (f'{E(per)} 리뷰 {n:,}건 분석', _asof_txt) if x)
    else:
        lead = (f'{E(per)} 리뷰가 <b>{n:,}건</b>뿐이라 참고용이에요. '
                + (f'<span class="nw">실망 확률 <b>{v}%</b>로</span> {_nw(E(v_ans))}.' if v_ans
                   else f'<span class="nw">실망 확률 <b>{v}%</b></span>, {E(CITY["ko"])} 평균은 {avg}%예요.'))
        basis = _asof_txt
    para = f'<p class="info-answer">{lead}' + (f'<span class="ia-meta">{basis}</span>' if basis else '') + '</p>'
    plain = lambda x: html.unescape(re.sub(r'<[^>]+>', '', x))
    desc = plain(head_s[0])
    for s in [plain(x) for x in head_s[1:]] + ([neg_only] if neg_only else []):
        if len(desc) + 1 + len(s) > 150: break
        desc += ' ' + s
    return para, desc

def build_detail(pid, meta, h, quotes, stars, city, hotels_meta, H, kr=None, kr_rank_pct=None, kr_1y=None, monthly=None, monthly_cat=None, city_avg=None, city_cat_avg=None, crit_rank_pct=None, hotel_cols=(), kr_dist=None, faq=None, social=None):
    name = meta['title']
    img = img_path(pid, meta, depth=1)
    gmap = ('https://www.google.com/maps/search/?api=1'
            f'&query={urlquote(name, safe="")}&query_place_id={pid}')
    # 최종 행동 CTA(UX-2611 B / 어필리에이트 1단계): 제휴 링크가 있으면 아고다, 없으면 구글 지도 — 라벨은 도착지와 같게(약속≠도착이면 퀵백)
    _aff = (AFFIL.get(pid) or {}).get('agoda')
    cta_url = _aff or gmap
    # 문구(2026-11-05 CTR): 화면의 '평일 약 N만원'은 표본 중간값이라, 다음 궁금증 = '내 일정엔 얼마?' — 그 답을 약속한다.
    # 긴 판(PC 결정 카드·가격 없는 모바일 전체폭)은 도착지 이름까지, 가격 옆 모바일 바(360px 남는 폭 ~178px)는 짧은 판.
    cta_lab = '아고다에서 내 일정 최저가 보기' if _aff else '구글에서 내 일정 가격 보기'
    cta_lab_s = '내 일정 최저가 보기' if _aff else '내 일정 가격 보기'
    cta_attr = (f'data-out="cta" data-out-to="{"agoda" if _aff else "google"}" href="{E(cta_url)}" target="_blank" '
                f'rel="{"sponsored noopener" if _aff else "noopener"}"')
    hstars = E(meta.get('hotel_stars') or '')

    lat, lng = meta.get('latitude'), meta.get('longitude')
    map_block = ''
    if lat and lng:
        # ── 위치 정보 칩 (F9: 사실 기반만 — 역거리 실계산 + 권역. 리뷰 유래 칩은 FAQ 섹션이 전담) ──
        _loc = []
        _ns = nearest_station(meta.get('latitude'), meta.get('longitude'))
        _si = station_info(_ns)
        if _ns:
            _loc.append(f'<span class="seg">{E(_ns[0])} 도보 {_ns[1]}분({_ns[2]}m)</span>')
        for _a in AREAS:
            if _in_area(meta, _a):
                _loc.append(f'<span class="seg">{E(_a["ko"].split("·")[0].rstrip("역"))}권</span>')
                break
        loc_chips = f'<p class="loc-meta">{" · ".join(_loc[:2])}</p>' if _loc else ''   # 4A: 알약 칩 → 메타 글자 한 줄(v3 §7-3)
        # 역 노선·관광 동선(2026-10-21): '나나쿠마선 · 캐널시티 앞 역 1정거장…' — 읽는 문장이라 본문 16 잉크, 노선은 라벨(§15 라벨·값)
        if _si:
            loc_chips += f'<p class="loc-go"><b>{E(_si["line"])}</b>{DSEP}<span class="seg">{E(_si["go"])}</span></p>'
        addr_html = (f'<div class="loc-addr">{E(meta.get("address") or "")}</div>'
                     if meta.get('address') else '')
        loc_html = f'''{addr_html}
            {loc_chips}
            <div class="map"><iframe src="https://maps.google.com/maps?q={lat},{lng}&z=16&hl=ko&output=embed"
                loading="lazy" referrerpolicy="no-referrer-when-downgrade" title="{E(name)} 지도"></iframe></div>'''
        map_block = f'''<div class="sect location">
            <div class="head"><h2 class="title">위치</h2></div>
            {loc_html}
        </div>'''
    # UX-2611 C(2026-11-05): 지도 505px이 실망 확률(3,030px) 앞에 있어 본체를 밀어냈다 — 실전정보가 있으면 그 '위치' 탭 안으로 넣고 독립 섹션은 뺀다
    loc_html = loc_html if (lat and lng) else ''
    if h['scored'] and faq and loc_html:
        map_block = ''

    # 이 호텔 수치의 실제 기간 — 수집이 1년을 못 채운 호텔은 '최근 N개월' (2026-10 검토 case 1)
    per = period_label(h, (monthly or {}).get(pid))
    # 표본 공정성(2026-10): 최근 1년 리뷰 RANK_MIN 미만이면 상단에 주의 문구 — 순위·추천에서 빠진 이유와 함께
    lowrev_html = ''
    if h['scored'] and not h['ranked']:
        lowrev_html = (f'<div class="lowrev-note"><b>{per} 리뷰가 {h["analyzed"]:,}건뿐이에요</b>'
                       f'<span>숫자가 크게 달라질 수 있어 순위·추천에서 뺐어요{DSEP}참고용으로 봐 주세요</span></div>')
    # ── 딜브레이커 발동 계산 (경고 스트립·점프칩·verdict 공용): 희소·고위험 최근 1년 심각 ≥3건 — 캘리브레이션 고정 ──
    # 건수는 집계(findings_sub)의 정확한 값 — 예전엔 인용문 목록(카테고리당 40건 상한·이름+날짜 중복제거)에서 세서 일부 과소집계
    db_data = []          # [(cat, strip_label, chip_label, n), ...] — 발동(≥3)분만 (점프칩 fj-risk·verdict 공용, F35로 스트립은 삭제)
    rare_crit = {}        # {scat: 최근1년 심각 건수} — 발동 여부 무관 원시 카운트 (F8 verdict A① 판정용)
    rare_cascade = {}     # F33: {scat: (label, tone)} — 희소 칩 최신성 캐스케이드(최근 3달 → 최근 1년 → 심각 리뷰 없음)
    cut_1y = None         # 분석 기간 시작일(asof-365) — 근거 리뷰 목록도 이 날짜 이후만
    if CITY['asof']:
        from datetime import date as _date, timedelta as _td
        _y, _m, _d = map(int, CITY['asof'].split('-'))
        cut_1y = str(_date(_y, _m, _d) - _td(days=365))
    if h['scored']:
        for _cat, _scat, _slabel, _clabel in (('청결', '벌레', '벌레', '벌레 리뷰'),   # F43: 신고→리뷰 · 분류 v5 칩 4종
                                              ('청결', '곰팡이', '곰팡이', '곰팡이 리뷰'),
                                              ('위치', '동네 분위기', '밤길·동네 분위기', '밤길·동네 분위기 리뷰'),
                                              ('안전', '객실 보안', '객실 보안', '보안·안전사고 리뷰')):
            _sb = h['cats'][_cat]['subs'][_scat]
            _n, _n3 = _sb.get('crit_1y', 0), _sb.get('crit_3m', 0)   # 최근 1년 / 최근 3달(90일) 심각
            rare_crit[_scat] = _n
            if _n >= 3:
                db_data.append((_cat, _slabel, _clabel, _n))
            # F33 캐스케이드: 최근 3달 심각 ≥1 → 최근 1년 심각 ≥1 → 둘 다 0(심각 리뷰 없음 — F43 워딩)
            if _n3 >= 1:
                rare_cascade[_scat] = (f'최근 3달 심각 {_n3}건', 'alert')
            elif _n >= 1:
                rare_cascade[_scat] = (f'{per} 심각 {_n}건', 'alert')
            else:
                rare_cascade[_scat] = (f'{per} 심각 리뷰 없음', 'clear')

    # (4A) 진입점 점프 칩 줄('리뷰에서 찾아봤어요')은 v3 §7-3 ⑤로 삭제 — 위험 신호는 한눈에 보기·실망 확률 근거 줄이, 실전정보는 FAQ 섹션이 맡는다

    # 이 호텔이 속한 컬렉션 칩 (지역 1 + 테마 매칭, 최대 3 — HUB §3-d)
    col_chip_block = ''
    if hotel_cols:
        chips = ''.join(f'<a class="chip-go det-col-chip" href="../{E(slug)}">{E(name)}</a>' for slug, name in hotel_cols)
        col_chip_block = f'''<div class="sect hub-detail-cols">
            <div class="head"><h2 class="title">같은 조건의 호텔 모아보기</h2></div>
            <div class="det-col-chips">{chips}</div>
        </div>'''

    # P4 약점 맞춤 대안: 최고 위험 카테고리가 주의·위험이면 같은 가격대·근거리 후보 중 그 카테고리 위험도가
    # 10 이상 낮은 곳만(3곳 미만이면 기존 일반 추천 폴백). 위치 = 페이지 맨 아래(같은 조건 모아보기 뒤, 2026-10-12 사용자 요청 — 예전엔 리스크 상세 바로 뒤).
    sim = similar_hotels(pid, hotels_meta, H)
    sim_title, sim_desc, sim_extra = '이런 호텔은 어떠세요?', '가격대·거리가 비슷한 곳을 추천순으로 골랐어요', {}
    if h['scored']:
        _wc = max(CATS, key=lambda c: h['cats'][c]['score'])
        _ws = round(h['cats'][_wc]['score'])
        if h['cats'][_wc]['band'] in ('warning', 'danger'):
            _alt = [p for p in similar_hotels(pid, hotels_meta, H, k=24)
                    if round(H[p]['cats'][_wc]['score']) <= _ws - 10][:8]
            if len(_alt) >= 3:
                sim = _alt
                sim_title = f'{cat_ko(_wc)} 불만이 걱정된다면'
                sim_desc = f'가격대·거리가 비슷하고 {cat_ko(_wc)} 불만이 확실히 적은 곳이에요'
                _mine = cat_verdict(h['cats'][_wc]['score'])[0]
                sim_extra = {p: (f'<div class="hcard-note"><span class="seg">{E(cat_ko(_wc))} 불만 <b>{E(cat_verdict(H[p]["cats"][_wc]["score"])[0])}</b></span>'
                                 f'<span class="seg">이 호텔은 {E(_mine)}</span></div>') for p in _alt}
    similar_block = ''
    if sim:
        sim_cards = '\n'.join(hotel_card(p, hotels_meta[p], H[p], depth=1, extra=sim_extra.get(p, ''), idx=i) for i, p in enumerate(sim))
        similar_block = f'''<div class="sect hotel" id="sec-alt">
            <div class="head"><h2 class="title">{E(sim_title)}</h2>
            <div class="desc">{E(sim_desc)}</div></div>
            <div class="list hotel-slider"><ul class="swiper-wrapper">{sim_cards}</ul></div>
        </div>'''

    # 함께 고민하는 호텔 (HOME-CONCEPT §2 / RECOMMEND §4.4): 카페에서 자주 같이 비교되는 쌍 → 나란히 비교 링크
    pairs_block = ''
    partners = [(pb if pa == pid else pa) for pa, pb in PAIRS if pid in (pa, pb)]
    if partners and h['scored']:
        _pc = '\n'.join(hotel_card(q, hotels_meta[q], H[q], depth=1, idx=i,
                         extra=f'<div class="hcard-note"><span class="seg">실망 확률 <b>{pct(H[q]["p_crit"])}%</b></span><span class="seg">이 호텔은 {pct(h["p_crit"])}%</span></div>') for i, q in enumerate(partners))
        pairs_block = f'''<div class="sect hotel" id="sec-vs">
            <div class="head"><h2 class="title">이 호텔과 함께 고민하는 호텔</h2>
            <div class="desc">한국인이 많이 찾는 호텔 중 가격·위치가 비슷한 곳이에요</div></div>
            <div class="list hotel-slider"><ul class="swiper-wrapper">{_pc}</ul></div>
            <a class="vs-more-link btn-text" href="../compare?ids={pid},{partners[0]}">나란히 비교하기</a>
        </div>'''

    next_block = ''   # UX-2611: 결론 바로 뒤 다음 행동 — 함께 고민하는 호텔(비교 쌍) 우선 + 대안으로 채워 3행(.hrow). 전체 슬라이더는 맨 아래 그대로.
    #           근거: 상세 평균 스크롤 46%(약 3,700px) — 맨 아래 대안·함께 고민 슬라이더(6,900px~)는 23%만 본다(GA4·Clarity 2026-11-04)
    if h['scored']:
        _nx = [q for q in partners if q in hotels_meta and q in H][:3]
        for _p in sim:
            if len(_nx) >= 3: break
            if _p not in _nx: _nx.append(_p)
        if _nx:
            if partners: _nx_desc = '한국인이 이 호텔과 함께 고민하는 곳이에요'
            elif sim_title.endswith(' 불만이 걱정된다면'): _nx_desc = f'가격대·거리가 비슷하고 {E(sim_title[:-11])} 불만이 적은 곳이에요'
            else: _nx_desc = '가격대·거리가 비슷한 곳을 추천순으로 골랐어요'
            _nx_rows = ''.join(hotel_row(_p, hotels_meta[_p], H[_p], depth=1, ga='next_row') for _p in _nx)
            _nx_name = E(card_name(hotels_meta[_nx[0]]['title']))
            next_block = f'''<div class="sect det-next" id="sec-next">
            <div class="head"><h2 class="title">비교해 볼 만한 호텔</h2>
            <div class="desc">{_nx_desc}</div></div>
            <ul class="hrows">{_nx_rows}</ul>
            <div class="dn-foot"><a class="btn-text btn-text--sm" href="../compare?ids={pid},{_nx[0]}" data-ga="next_compare">이 호텔과 {_nx_name} 나란히 비교하기</a></div>
        </div>'''

    glance_html = ''
    who_html = ''
    tabs_html = ''
    body_rest = ''   # UX-2611 C: 실전정보·후기·리뷰 수치(채점 호텔) — 비교해 볼 만한 호텔·누구와 뒤에 놓는다
    v_head, v_tone = '', 'safe'
    v_ans, tier_txt, _neg, _pos_txt = '', '', [], []   # 답 문단 재료(채점 호텔만 채움)
    if not h['scored']:
        body_scored = f'''<div class="sect"><div class="head">
            <h2 class="title">아직 분석 리뷰가 부족해요</h2>
            <div class="desc">분석한 리뷰가 {h['analyzed']}건뿐이라 확률을 내기 어려워요{DSEP}<span class="seg">{MIN_REVIEWS}건 이상 쌓이면 공개할게요</span></div>
        </div></div>'''
    else:
        v = pct(h['p_crit']); avg = pct(city['crit'])
        ratio = h['p_crit'] / city['crit']
        radar_vals = [round(h['cats'][c]['score']) for c in CATS]
        radar_max = 75 if max(radar_vals) <= 70 else 100   # 눈금 간격 25의 배수만(75·80처럼 바깥 눈금이 겹치지 않게, 2026-10-20). 50(평균)은 항상 노출

        # ── F8+F15+F25: 4-CASE verdict 헤드라인 + 근거 2줄(핵심 숫자 <b>) — 숫자는 전부 실측, 비유("100명 중") 금지 ──
        # F25: 최근 1년 심각 실측 카운트 — sev_by_cat(카테고리별 심각 리뷰 수) · crit_reviews_1y(심각 리뷰 수, 고유)
        # 집계값 그대로(정확) — 예전 인용문 기반 근사(이름+날짜 중복제거)는 28곳에서 1~6건 과소집계였음
        sev_by_cat = {c: h['cats'][c]['crit_1y'] for c in CATS if h['cats'][c].get('crit_1y')}
        crit_reviews_1y = h.get('crit_1y', 0)
        _worst = max(CATS, key=lambda c: h['cats'][c]['score'])
        _worst_sc = h['cats'][_worst]['score']
        _all_safe = all(h['cats'][c]['band'] == 'safe' for c in CATS)
        # ── 판정(1줄, 배지와 같은 색) → 기준(평균 + 확실할 때만 순위 구간) → 근거 2줄. 비유·시험 말투 없이 한 말투 (2026-10 카피 개편) ──
        _band = h['badge'][0]
        # v_ans = 답 문단(SEO-CRAWL §4-2)의 판정 구 — v_head와 같은 분기·같은 말을 '평균(N%)' 비교 문장으로
        _avg_p = f'{CITY["ko"]} 평균({avg}%)'
        if _band == 'low':
            v_head, v_tone = '리뷰가 적어 참고용이에요', 'low'
            v_ans = ''
        elif _band == 'safe':
            v_head, v_tone = '실망한 투숙객이 적어요', 'safe'
            v_ans = f'{_avg_p}보다 낮아 실망한 투숙객이 적어요'
        elif _band == 'danger':
            v_head, v_tone = '실망한 투숙객이 많아요', 'danger'
            v_ans = f'{_avg_p}보다 훨씬 높아 실망한 투숙객이 많아요'
        elif ratio < 1.15:
            v_head, v_tone = f'{CITY["ko"]} 평균 수준이에요', 'warning'
            v_ans = f'{_avg_p}과 비슷한 수준이에요'
        else:
            v_head, v_tone = '평균보다 실망이 잦아요', 'warning'
            v_ans = f'{_avg_p}보다 실망이 잦아요'
        # 순위 구간: '상위 25% 이내' → '실망 적은 호텔 상위 25% 이내' (낮을수록 좋다는 방향을 말에 넣는다, FEEDBACK-2610 §10)
        _tier = h.get('rank_tier')
        tier_txt = ''
        if _tier:
            # 방향을 말에 넣는다(카피 원칙): 상위 = '실망 적은 호텔 상위 25% 이내', 하위 = '실망 많은 호텔 상위 25% 이내'
            # ('실망 적은 호텔 하위 25% 이내'는 두 번 읽게 해서 2026-10-20 교체 — 답 문단·위험도 배지 공용)
            tier_txt = ('실망 많은 호텔 ' + _tier[1].replace('하위', '상위')) if _tier[0] == 'bottom' else ('실망 적은 호텔 ' + _tier[1])
        tier_html = f'<span class="tier-badge is-{v_tone}">{E(tier_txt)}</span>' if tier_txt else ''
        v_sub_html = f'<div class="v-sub">{CITY["ko"]} 평균 {avg}%{tier_html}</div>'
        # 근거 1: 글 리뷰 N건 중 실망 리뷰 M건 (분모 = 글 리뷰: 실망 리뷰는 글에서만 셀 수 있음) → 리스크 상세로
        _rows = []
        if h['text_1y']:
            _rows.append(('ink', f'{per} 글 리뷰 <b>{h["text_1y"]:,}건</b> 중 <b>실망 리뷰 {crit_reviews_1y}건</b>',
                          '__dis__' if crit_reviews_1y else None))   # 누르면 그 M건만 팝업으로 (openDis)
        # 근거 2: 예약을 접을 만한 문제(희소·고위험 4종) 심각 리뷰 → 있으면 건수, 없으면 '없음'. 평균 이상 호텔은 대신 가장 잦은 불만
        _RARE_KO = {'벌레': '벌레', '곰팡이': '곰팡이', '동네 분위기': '밤길·동네 분위기', '객실 보안': '보안·안전사고'}
        _rare_hit = [(_RARE_KO.get(_sc, _sc), _n) for _sc, _n in rare_crit.items() if _n]
        _worst6 = max(SCORED_CATS, key=lambda c: h['cats'][c]['score'])
        if _rare_hit:
            _txt = ' · '.join(f'<b>{E(k)} {n}건</b>' for k, n in _rare_hit)
            _call = '예약 전 꼭 확인하세요' if sum(n for _, n in _rare_hit) >= 3 else '리뷰를 확인해 보세요'   # 3건 미만은 경고 톤을 낮춤
            _first_sc = next(_sc for _sc, _n in rare_crit.items() if _n)     # 첫 희소 소분류(벌레 등) → 그 카테고리 아코디언을 열고 그 행으로
            _rows.append(('danger', f'{per} 심각 리뷰 {_txt}{DSEP}{_call}', f'#risk-{CAT_INDEX[SUB_CAT[_first_sc]]}', _first_sc))   # 안전(객실 보안·동네 분위기)은 CATS 밖이라 CAT_INDEX
        elif v_tone in ('warning', 'danger') and h['cats'][_worst6]['count_1y']:
            _rows.append(('warning', f'불만이 가장 많은 항목은 <b>{E(cat_ko(_worst6))}</b>{NB}({h["cats"][_worst6]["count_1y"]}건)',
                          f'#risk-{CATS.index(_worst6)}'))
        else:
            _rows.append(('safe', f'예약을 접을 만한 심각 리뷰는 <b>없어요</b><span class="ev-sub">벌레, 곰팡이, 밤길·동네 분위기, 보안·안전사고 기준</span>', None))
        def _ev(tone, txt, href, sub=None):
            inner = f'<span class="ev-dot is-{tone}"></span><span class="ev-txt">{txt}</span>'
            if href == '__dis__':
                return f'<button type="button" class="ev-row" data-dis="1">{inner}<span class="ev-arrow"></span></button>'
            if href and href.startswith('#risk-'):   # 아코디언을 열고 스크롤(JS .ev-row[data-target]) — 단순 앵커는 안 열리고 헤더에 가려짐
                return f'<a class="ev-row" href="{href}" data-target="{href[1:]}"{(" data-sub=" + chr(34) + E(sub) + chr(34)) if sub else ""}>{inner}<span class="ev-arrow"></span></a>'
            if href:
                return f'<a class="ev-row" href="{href}">{inner}<span class="ev-arrow"></span></a>'
            return f'<div class="ev-row">{inner}</div>'
        v_why = ''.join(_ev(*row) for row in _rows)
        # ── P3 누구와 가세요(1단계): 구성별 관련 소분류(최근 1년 비율·희소는 심각 건수) + FAQ + 대표 인용 1건 ──
        _faq_by = {it.get('t'): it for it in (faq or [])}
        _panels, _chips = [], []
        for _gi, (_gk, _gl, _gsubs, _gfaq) in enumerate(WHO_GROUPS):
            _rows, _risk = [], []
            for _s in _gsubs:
                _sb = h['cats'][SUB_CAT[_s]]['subs'][_s]
                _n1 = _sb.get('count_1y', 0)
                if _s in RARE_SUBS:
                    _lbl, _tone = rare_cascade.get(_s, (f'{per} 심각 리뷰 없음', 'clear'))
                    _t = 'danger' if _tone == 'alert' else 'safe'
                    _rows.append((_t, E(SUB_PHRASE[_s]), E(_lbl)))
                    if _tone == 'alert': _risk.append((100, _s, 'danger'))
                elif _n1 > 0:
                    _t = _sb['band'] if _sb['band'] in ('warning', 'danger') else 'safe'
                    _rows.append((_t, E(SUB_PHRASE[_s]), f'{per} 리뷰의 <b>{round(_n1 / h["analyzed"] * 100, 1)}%</b>{NB}({_n1}건)'))
                    if _t != 'safe' and _n1 >= 3 and _n1 / h['analyzed'] >= 0.02: _risk.append((_sb['score'], _s, _t))   # P1과 같은 기준
                else:
                    _rows.append(('safe', E(SUB_PHRASE[_s]), f'{per} 불만 없음'))
            for _k in _gfaq:
                _it = _faq_by.get(_k)
                if _it and _it.get('c'):
                    _fc = [str(x) for x in (_it.get('c') or [])[:3]]   # FAQ 칩 — 바깥 _chips(일행 버튼 목록)와 이름 분리
                    if _k == 'access' and not any(_has_station(x) for x in _fc):   # '도보 6분, 도보 10분'처럼 어느 역인지 없는 칩 → 답변에서 '역 이름 N분'을 뽑음
                        _txt = _station_text(_it.get('a') or '')
                    else:
                        _txt = ', '.join(_fc)
                    _rows.append(('faq', E(WHO_FAQ_LABEL[_k]), E(_txt)))
            if _risk:
                _sc, _top, _tb = max(_risk)
                _head = (f'<em>{E(SUB_PHRASE[_top])}</em> 심각 리뷰가 있어요' if _top in RARE_SUBS         # 희소·고위험
                         else f'<em>{E(SUB_PHRASE[_top])}</em> 불만이 잦아요' if _tb == 'danger'       # 위험(평균 2배+)
                         else f'<em>{E(SUB_PHRASE[_top])}</em> 불만이 평균보다 많은 편이에요')
                _qs = sorted((q for q in quotes.get((pid, SUB_CAT[_top]), [])
                              if (q.get('scat') or '') == _top and q.get('grade') in ('심각', '주의')),
                             key=lambda q: (q.get('grade') == '심각', str(q.get('pub') or '')), reverse=True)   # 심각 우선 → 최신
            else:
                _top, _qs = None, []
                _head = '관련 불만이 적은 편이에요'
            _qhtml = ''
            if _qs:
                _q = _qs[0]
                _qt = (_q.get('quote') or _q.get('summary') or '').replace('**', '')
                _qhtml = (f'<div class="who-quote">"{E(_qt)}"<small>{E(_q.get("review_origin") or "Google")} · '
                          f'{E(str(_q.get("pub") or "")[:10].replace("-", ". "))}</small></div>')
            _li = ''.join(f'<li><span class="who-tag is-{t}">{lb}</span><span>{tx}</span></li>' for t, lb, tx in _rows)
            _on = _gk == 'two'
            _chips.append(f'<button type="button" class="chip-view who-chip{" is-on" if _on else ""}" data-who="{_gk}" aria-pressed="{"true" if _on else "false"}">{E(_gl)}</button>')
            _panels.append(f'<div class="who-panel" data-who="{_gk}"{"" if _on else " hidden"}><div class="who-h">{_head}</div><ul>{_li}</ul>{_qhtml}</div>')
        who_html = f'''<div class="sect who" id="sec-who">
            <div class="head"><h2 class="title">누구와 가세요?</h2>
            <div class="desc">일행에 맞는 리뷰와 실전 정보만 모았어요</div></div>
            <div class="who-chips">{''.join(_chips)}</div>
            {''.join(_panels)}
            <button type="button" class="btn-share btn-line btn-block who-share" data-share-at="who">{SHARE_SVG}같이 갈 사람에게 보내기</button>
        </div>''' + WHO_JS   # 호텔은 일행과 같이 고른다 — 후보를 보내는 순간(카톡 미리보기 = 사진 + 실망 확률 카드, og_card.py)

        # F41: 히어로 줄 = %+판정 같은 줄·같은 케이스색(verdict 별도 줄 흡수). 근거(why)는 게이지 아래 유지
        verdict_why_html = f'<div class="ev">{v_why}</div>'

        # ── P1 한눈에 보기: 걸리는 점 = 딜브레이커 발동분(희소 심각 최근 1년 ≥3, db_data와 동일 캘리브레이션) 우선
        #    + 주의·위험 소분류 중 최근 1년 3건+ & 비율 2%+ (위험도순). 없는데 판정이 C·D면 최고 위험 카테고리로 폴백.
        #    괜찮은 점 = 양호 카테고리(위험도 낮은 순 2) + 역 도보 5분 이내(위치 양호일 때만). 전부 실측 조립.
        _neg = []    # (dot, lead용 구문, 상세 html, 카테고리, 소분류 평문|None, 답 문단용 (종류, 평문)) — 종류 np = 명사구 · cl = '…많' 절 줄기
        for _rc, _rl, _rcl, _rn in db_data:
            _scat = _rl                  # 칩 라벨 = 소분류명 (벌레·곰팡이·동네 분위기·객실 보안)
            _neg.append(('danger', f'<em>{E(SUB_PHRASE[_scat])} 심각 리뷰</em>가 반복돼요',
                         f'<b>{E(SUB_PHRASE[_scat])} 심각 리뷰</b> · {per} {_rn}건', _rc, None,
                         ('np', f'{SUB_PHRASE[_scat]} 심각 리뷰 {_rn}건'), _scat))   # 7번째 = 소분류 키(한눈에 보기 항목 → 리뷰 시트, UX-2611)
        _cand = []
        for _c in CATS:
            for _s in SUBS[_c]:
                _sb = h['cats'][_c]['subs'][_s]
                _n1 = _sb.get('count_1y', 0)
                if (_s not in RARE_SUBS and _sb['band'] in ('warning', 'danger') and _n1 >= 3
                        and _n1 / h['analyzed'] >= 0.02):
                    _cand.append((-_sb['score'], _s, _sb['band'], _n1, _c))
        for _x, _s, _bd, _n1, _c in sorted(_cand):
            _sp = round(_n1 / h["analyzed"] * 100, 1)
            _neg.append((_bd, f'<em>{E(SUB_PHRASE[_s])}</em> 불만이 반복돼요',
                         f'<b>{E(SUB_PHRASE[_s])} 불만</b>{DSEP}<span class="seg">{per} 리뷰의 {_sp}%{NB}({_n1}건)</span>', _c,
                         SUB_PHRASE[_s], ('np', f'{SUB_PHRASE[_s]} 불만({per} 리뷰의 {_sp}%)'), _s))
        if not _neg and ratio >= 1.15 and h['cats'][_worst]['band'] in ('warning', 'danger'):
            _neg.append((h['cats'][_worst]['band'], f'<em>{E(cat_ko(_worst))}</em> 불만이 평균보다 많아요',
                         f'<b>{E(cat_ko(_worst))} 불만</b>{DSEP}<span class="seg">{E(ratio_text(_worst_sc))}</span>', _worst, None,
                         ('cl', f'{cat_ko(_worst)} 불만이 평균보다 많'), None))
        _neg = _neg[:3]
        _negc = {n[3] for n in _neg}    # 걸리는 점과 같은 카테고리는 괜찮은 점에서 제외(모순 문장 방지)
        _safe = sorted((c for c in CATS if h['cats'][c]['band'] == 'safe' and c not in _negc),
                       key=lambda c: h['cats'][c]['score'])
        _pos = [f'<b>{E(cat_ko(c))} 불만 적음</b>{DSEP}<span class="seg">{E(ratio_text(h["cats"][c]["score"]))}</span>' for c in _safe[:2]]
        # 답 문단용 괜찮은 점 평문(_pos와 같은 순서·같은 문장): ('cat', '위치 불만', '평균보다 63% 적어요') · ('st', '하카타역 도보 3분', '')
        _pos_txt = [('cat', f'{cat_ko(c)} 불만', ratio_text(h['cats'][c]['score'])) for c in _safe[:2]]
        _st = nearest_station(meta.get('latitude'), meta.get('longitude'))
        if _st and _st[1] <= 5 and h['cats']['위치']['band'] == 'safe' and '위치' not in _negc:
            _pos.append(f'<b>역 가까움</b>{DSEP}<span class="seg">{E(_st[0])} 도보 {_st[1]}분</span>')
            _pos_txt.append(('st', f'{_st[0]} 도보 {_st[1]}분', ''))
        if _neg or _pos:
            _ok = ratio < 1.15          # verdict A·B(통과) — 어조를 "무난 + 굳이 꼽자면"으로
            if _ok and _neg and _neg[0][4]:
                _lead = f'전반적으로 무난해요. 굳이 꼽자면 <em>{E(_neg[0][4])}</em> 불만이 있어요.'
            elif _ok and _neg:
                _lead = f'전반적으로 무난하지만, {_neg[0][1]}.'
            elif _neg and _safe:
                _lead = f'{E(cat_ko(_safe[0]))}{josa_eun(cat_ko(_safe[0]))} 괜찮지만, {_neg[0][1]}.'
            elif _neg:
                _lead = f'{_neg[0][1]}.'
            else:
                _lead = '<em>두드러진 불만이 없는</em> 호텔이에요.'
            # 드물지만 치명적인 리뷰(2026-10-10): 벌레·곰팡이·밤길·보안 — 최근 1년 리뷰 건수 + 심각. 비교 화면 표와 같은 숫자·색
            # 드물지만 치명적인 리뷰(2026-10-10): 큰 숫자 위 · 항목 이름 바로 아래 칸 4개(모바일 2×2, PC 4칸) — 상단 요약 숫자 줄과 같은 읽는 순서.
            #   표(이름 왼쪽 끝 ↔ 숫자 오른쪽 끝)는 둘을 잇기 어려웠음(사용자 지적). 심각 판정만, 1건 이상은 누르면 그 소분류 리뷰 시트
            def _rare_cell(_s):
                _cr = int(h['cats'][SUB_CAT[_s]]['subs'][_s].get('crit_1y', 0) or 0)
                _tone = 'danger' if _cr >= 3 else 'warning' if _cr else 'zero'
                _in = f'<b>{_cr}건</b><span>{E(SUB_PHRASE[_s])}</span>'
                _sub_aria = ''
                if _s == '벌레' and _cr:   # 그중 바퀴벌레 N건(2026-10-24) — 검색 필터 '바퀴벌레 0건'(no=roach)과 같은 rare_counts()['roach']
                    _rn = int((rare_counts(pid, h, quotes) or {}).get('roach', 0) or 0)
                    _in += f'<span class="gl-sub{"" if _rn else " is-0"}">그중 바퀴벌레 {_rn}건</span>'
                    _sub_aria = f', 그중 바퀴벌레 {_rn}건'
                if _cr:
                    _in = (f'<button type="button" class="stat-count has-reviews gl-rv" data-cat="{E(SUB_CAT[_s])}" data-sub="{E(_s)}" '
                           f'aria-label="{E(SUB_PHRASE[_s])} 심각 리뷰 {_cr}건{_sub_aria} 보기">{_in}</button>')
                return f'<li class="is-{_tone}">{_in}</li>'
            _rare_tbl = ('<div class="gl-rare"><div class="gl-h">드물지만 치명적인 리뷰</div><p class="gl-rs">' + per + ' 동안 심각했던 경험만 셌어요</p>'
                         '<ul class="gl-rg">' + ''.join(_rare_cell(_s) for _s in ('벌레', '곰팡이', '동네 분위기', '객실 보안') if _s in RARE_SUBS) + '</ul></div>')
            def _gl_li(d, t, cat=None, sub=None):   # cat이 있으면 항목 전체가 버튼(.gl-item) → js/detail-page.js가 그 카테고리·소분류 리뷰 시트를 연다(UX-2611: Clarity 상세 데드 클릭 — 결론 줄을 누르던 흔적)
                if not cat:
                    return f'<li><span class="gl-dot is-{d}"></span><span>{t}</span></li>'
                return (f'<li><span class="gl-dot is-{d}"></span><button type="button" class="gl-item" data-cat="{E(cat)}"'
                        + (f' data-sub="{E(sub)}"' if sub else '') + f' aria-label="{E(cat_ko(cat))} 리뷰 보기">{t}<i class="gl-chev" aria-hidden="true"></i></button></li>')
            _col = lambda tit, items: (f'<div class="gl-col"><div class="gl-h">{tit}</div><ul>'
                                       + ''.join(_gl_li(*it) for it in items)
                                       + '</ul></div>')
            _pos_cat = _safe[:2]   # _pos와 같은 순서 — 셋째(역 가까움)는 카테고리 없음
            glance_html = f'''<div class="sect glance" id="sec-sum">
                <div class="gl-box">
                    <div class="gl-eyebrow">한눈에 보기</div>
                    <p class="gl-lead is-{('warning' if _ok else _neg[0][0]) if _neg else 'safe'}">{_lead}</p>
                    <div class="gl-cols">
                        {_col('아쉬운 점' if _ok else '걸리는 점', [(n[0], n[2], n[3], n[6]) for n in _neg]) if _neg else ''}
                        {_col('괜찮은 점', [('safe', t, (_pos_cat[i] if i < len(_pos_cat) else None), None) for i, t in enumerate(_pos)]) if _pos else ''}
                    </div>
                    {_rare_tbl}
                    <div class="gl-foot"><span>{per} 리뷰 {h['analyzed']:,}건 기준</span><a class="gl-more btn-text btn-text--sm" href="#risk-detail">근거 보기</a></div>
                </div>
            </div>'''

        # F35: 딜브레이커 경고 스트립 삭제(db_data 계산은 점프칩 fj-risk·verdict용으로 유지)
        radar_labels = json.dumps([cat_ko(c) for c in CATS], ensure_ascii=False)  # 표시 라벨만 순화(순서=CATS 고정)

        # 카테고리 × 소분류 — 아코디언(§4) + 리뷰 시트 데이터. 위험도 내림차순 정렬(§4-d).
        groups = []
        sheet_data = {}
        sheet_total = {}     # {cat: {'t': 전체 카드수, 's': {scat: 건수}}} — 팝업 실제 총건수(임베드 40 아님). REVIEW-LAZYLOAD §C
        trendc = {}          # {ci: {'m':[..'N월'], 'w':[..pw], 'c':[..pc]}} — 차트 있는 카테고리만 (CAT-TREND)
        axis = '''<div class="stat-axis"><span class="ax safe">불만 적음</span><span class="ax avg">평균</span><span class="ax danger">불만 많음</span></div>'''
        cats_sorted = sorted(CATS, key=lambda c: -h['cats'][c]['score'])  # 나쁜 것부터
        # 카테고리 트렌드용 완전월 12개 + 월별 분석 리뷰 수 n(monthly 재사용 — 분모 정합)
        cmonths = _complete_months(CITY['asof'], 12) if (monthly_cat and CITY['asof']) else []
        mcat_data = (monthly_cat or {}).get(pid) or {}
        m_n = {ym: nvals[0] for ym, nvals in ((monthly or {}).get(pid) or {}).items()}  # {ym: n}
        for order, c in enumerate(cats_sorted):
            ci = CATS.index(c)                 # 카테고리 고정 인덱스 (칩 data-target ↔ id="risk-{ci}")
            cat = h['cats'][c]
            band = cat['band']
            cscore = round(cat['score'])
            # 근거 리뷰도 점수와 같은 기간(최근 1년)만 — 1년 넘은 리뷰는 점수에 ×0이라 근거로 보여주면 숫자와 안 맞음
            qlist = [q for q in quotes.get((pid, c), []) if not cut_1y or str(q.get('pub') or '')[:10] >= cut_1y]
            sheet_data[c] = [{'s': q.get('scat') or '', 'g': q['grade'], 'q': q.get('quote') or q.get('summary') or '',
                              'd': (q.get('pub') or '')[:10], 'n': mask_name(q.get('reviewer_name')),
                              'st': q.get('stars'), 'o': q.get('review_origin') or 'Google',
                              'u': q.get('review_url') or '', 'tf': q.get('tfull') or '', 'of': q.get('ofull') or '',
                              'l': (q.get('lang') or '').lower(), 'r': q.get('rid'), 'f': q.get('fid'),   # f = 판정 ID(오분류 신고, R2 전체 JSON과 같은 키)
                              **({'rf': 1} if q.get('rf') else {})} for q in qlist]
            # 실제 총건수(소분류 건수 = 아코디언 표기와 동일 출처, 최근 1년). R2 전체 파일을 같은 기간으로 거른 카드 수와 일치.
            sub_cnt = {s: cat['subs'][s]['count_1y'] for s in SUBS[c] if cat['subs'][s]['count_1y'] > 0}
            sheet_total[c] = {'t': sum(sub_cnt.values()), 's': sub_cnt}
            rows = []
            # 소분류 정렬: 점수 내림차순, 단 RARE_SUBS(칩 렌더·점수 아님)는 항상 마지막 고정
            sub_order = (sorted((s for s in SUBS[c] if s not in RARE_SUBS),
                                key=lambda s: -cat['subs'][s]['score'])
                         + [s for s in SUBS[c] if s in RARE_SUBS])
            for s in sub_order:
                sub = cat['subs'][s]
                sc = round(sub['score'])
                cnt = sub['count_1y']   # 옆 비율 캡션과 같은 기간
                cnt_html = (f'<button type="button" class="stat-count has-reviews" data-cat="{E(c)}" data-sub="{E(s)}">{cnt}건</button>'
                            if cnt > 0 else '<span class="stat-count zero">0건</span>')
                if s in RARE_SUBS:
                    # §3-c 희소·고위험: 점수 막대 대신 칩 (점수는 내부 계산 유지, 화면만 미노출) — F33 최신성 캐스케이드
                    _clabel, _ctone = rare_cascade.get(s, (f'{per} 심각 리뷰 없음', 'clear'))
                    rdot = 'danger' if _ctone == 'alert' else 'safe'
                    chip = f'<div class="rare-chip is-{_ctone}">{E(_clabel)}</div>'
                    rare_btn = cnt_html if cnt > 0 else ''      # 우측 "N건" 전체보기 링크 현행 유지
                    rows.append(f'''<li class="stat-row is-rare" data-sub="{E(s)}">
                    <div class="stat-info"><div class="factor"><span class="sub-dot is-{rdot}"></span>{E(SUB_PHRASE.get(s, s))}</div><div class="keywords">{E(SUB_KEYWORDS.get(s, '').replace(' · ', ', '))}</div></div>
                    {chip}
                    {rare_btn}
                </li>''')
                    continue
                # F34+F38: 소분류 행 최근 1년 비율 캡션 — "최근 1년 리뷰의 P%"(P=1y finding/analyzed·소수1자리), 우측 건수 링크 아래 우측정렬. 희소 칩 행은 F33이 대체.
                n1y = sub.get('count_1y', 0)
                cap_1y = (f'{per} 리뷰의 {round(n1y / h["analyzed"] * 100, 1)}%'
                          if n1y > 0 and h['analyzed'] else f'{per} 없음')
                rows.append(f'''<li class="stat-row is-{sub['band']}" data-sub="{E(s)}">
                    <div class="stat-info"><div class="factor"><span class="sub-dot is-{sub['band']}"></span>{E(s)}</div><div class="keywords">{E(SUB_KEYWORDS.get(s, '').replace(' · ', ', '))}</div></div>
                    <div class="stat-track" title="{E(cat_verdict(sub['score'])[1])}"><div class="stat-fill" style="width:{sc}%"><i class="bubble" aria-hidden="true"></i></div></div>
                    {cnt_html}
                    <div class="sub-1y">{E(cap_1y)}</div>
                </li>''')
            qc = quote_cards(qlist)
            total_q = len(qlist)
            more_btn = (f'''<div class="more"><button type="button" class="btn-gray btn-block" data-act="rv-more" data-cat="{E(c)}">{E(cat_ko(c))} 리뷰 {sheet_total[c]['t']}건 모두 보기</button></div>'''
                        if total_q > 0 else '')
            quotes_block = (f'''<div class="review"><div class="list review-slider"><ul class="swiper-wrapper">{qc}</ul></div></div>{more_btn}'''
                            if qc else '<div class="no-quote">이 항목은 불만 리뷰가 거의 없어요</div>')
            is_open = ''      # 2026-10-10: 방사형 아래 목록과 합쳐 모두 접힘으로 시작(누르면 그 자리에서 펼침)

            # ── 카테고리별 월별 불만 리뷰 비율 (CAT-TREND). 최상단(axis 앞) 삽입 ──
            cat_trend = ''
            if cmonths:
                pw, pc, pa = [], [], []      # 주의%, 심각%, 도시 카테고리 평균% (완전월 12개)
                sum_flag = 0
                for ym, _lbl in cmonths:
                    nc, nw = mcat_data.get((ym, c), (0, 0))
                    n = m_n.get(ym, 0)
                    pw.append(round(nw / n * 100, 1) if n else 0.0)
                    pc.append(round(nc / n * 100, 1) if n else 0.0)
                    pa.append((city_cat_avg or {}).get((ym, c), 0.0))
                    sum_flag += nc + nw
                if sum_flag >= 8:                            # 가드(C-5): 저표본 차트 생략
                    labels = [lbl for _ym, lbl in cmonths]
                    tot = round(pw[-1] + pc[-1], 1)          # 합계 = 주의+심각 (배타)
                    now_txt = f'{labels[-1]} {tot}% · {CITY["ko"]} 평균 {pa[-1]}%'
                    dt = round((pw[-1] + pc[-1]) - (pw[-2] + pc[-2]), 1)
                    # 델타 문구(C-8): ±0.05p 미만은 "비슷", 그 외 합계 기준 증감
                    if abs(dt) < 0.05:
                        delta_txt = '지난달과 비슷해요'
                    else:
                        delta_txt = f'지난달보다 {abs(dt):.1f}%p {"높아졌어요" if dt > 0 else "낮아졌어요"}'
                    # F24: 기본 접힘 — 토글 줄에 현재값 요약 유지(정보 손실 방지), 차트는 펼칠 때 지연 렌더
                    cat_trend = (f'<div class="trend-fold ct-fold" data-ci="{ci}">'
                        f'<button type="button" class="trend-fold-btn btn-gray btn-block"><span class="tf-tit">월별 불만 리뷰 비율 보기</span>'
                        f'<span class="tf-now">{E(now_txt)}</span><span class="tf-arrow"></span></button>'
                        f'<div class="trend-fold-body">'
                        f'<div class="cat-trend" data-ci="{ci}">'
                        f'<div class="ct-canvas"><canvas id="cat-trend-{ci}"></canvas></div>'
                        f'<div class="ct-delta">{E(delta_txt)}</div></div>'
                        f'</div></div>')

            groups.append(f'''<div class="risk-acc-item{is_open}" id="risk-{ci}" data-order="{order}">
                <button type="button" class="risk-acc-head">
                    <span class="risk-dot is-{band}"></span>
                    <span class="cat-main"><span class="cat-name">{E(cat_ko(c))}</span><span class="cat-sub">{ratio_html(cat["score"])}</span></span>
                    <span class="cat-verdict is-{band}">{E(cat_verdict(cat['score'])[0])}</span>
                    <span class="risk-arrow"></span>
                </button>
                <div class="risk-acc-body">
                    {axis}
                    <ul class="stat-list">{''.join(rows)}</ul>
                    {quotes_block}
                </div>
            </div>''')
        # ── 분류 v5: 칩 전용 대분류(안전) — 점수·순위 없이 최근 1년 심각 칩 + 근거 리뷰만. 점수 대분류 뒤에 고정 ──
        for c in ALL_CATS:
            if c not in CHIP_ONLY_CATS: continue
            ci = CAT_INDEX[c]; cat = h['cats'][c]
            qlist = [q for q in quotes.get((pid, c), []) if not cut_1y or str(q.get('pub') or '')[:10] >= cut_1y]
            sheet_data[c] = [{'s': q.get('scat') or '', 'g': q['grade'], 'q': q.get('quote') or q.get('summary') or '',
                              'd': (q.get('pub') or '')[:10], 'n': mask_name(q.get('reviewer_name')),
                              'st': q.get('stars'), 'o': q.get('review_origin') or 'Google',
                              'u': q.get('review_url') or '', 'tf': q.get('tfull') or '', 'of': q.get('ofull') or '',
                              'l': (q.get('lang') or '').lower(), 'r': q.get('rid'), 'f': q.get('fid'),   # f = 판정 ID(오분류 신고, R2 전체 JSON과 같은 키)
                              **({'rf': 1} if q.get('rf') else {})} for q in qlist]
            sub_cnt = {s: cat['subs'][s]['count_1y'] for s in SUBS[c] if cat['subs'][s]['count_1y'] > 0}
            sheet_total[c] = {'t': sum(sub_cnt.values()), 's': sub_cnt}
            rows, tones = [], []
            for s in SUBS[c]:
                cnt = cat['subs'][s]['count_1y']
                _clabel, _ctone = rare_cascade.get(s, (f'{per} 심각 리뷰 없음', 'clear'))
                tones.append(_ctone)
                cnt_html = (f'<button type="button" class="stat-count has-reviews" data-cat="{E(c)}" data-sub="{E(s)}">{cnt}건</button>'
                            if cnt > 0 else '')
                rows.append(f'''<li class="stat-row is-rare" data-sub="{E(s)}">
                    <div class="stat-info"><div class="factor"><span class="sub-dot is-{'danger' if _ctone == 'alert' else 'safe'}"></span>{E(SUB_PHRASE.get(s, s))}</div><div class="keywords">{E(SUB_KEYWORDS.get(s, '').replace(' · ', ', '))}</div></div>
                    <div class="rare-chip is-{_ctone}">{E(_clabel)}</div>
                    {cnt_html}
                </li>''')
            alert = 'alert' in tones
            band = 'danger' if alert else 'safe'
            head_txt = rare_cascade.get(SUBS[c][0], (f'{per} 심각 리뷰 없음', 'clear'))[0]
            qc = quote_cards(qlist)
            more_btn = (f'''<div class="more"><button type="button" class="btn-gray btn-block" data-act="rv-more" data-cat="{E(c)}">{E(cat_ko(c))} 리뷰 {sheet_total[c]['t']}건 모두 보기</button></div>'''
                        if qlist else '')
            quotes_block = (f'''<div class="review"><div class="list review-slider"><ul class="swiper-wrapper">{qc}</ul></div></div>{more_btn}'''
                            if qc else '<div class="no-quote">무단 입실·잠금 문제를 말한 리뷰가 거의 없어요</div>')
            groups.append(f'''<div class="risk-acc-item" id="risk-{ci}" data-order="{len(CATS)}">
                <button type="button" class="risk-acc-head">
                    <span class="risk-dot is-{band}"></span>
                    <span class="cat-name">{E(cat_ko(c))}</span>
                    <span class="cat-verdict is-{band}">{E(head_txt)}</span>
                    <span class="cat-rank">리뷰 건수로 보여드려요</span>
                    <span class="risk-arrow"></span>
                </button>
                <div class="risk-acc-body">
                    <ul class="stat-list">{''.join(rows)}</ul>
                    {quotes_block}
                </div>
            </div>''')

        # ── 전체 통합 월별 흐름 라인차트 (게이지 아래·인사이트 앞) ──
        overall_trend, trendc_all = overall_trend_html(pid, monthly, monthly_cat, CITY['asof'], city_avg)
        if trendc_all is not None:
            trendc['all'] = trendc_all

        st = stars.get(pid)
        stars_block = ''
        if st and st['total_1y'] > 0:      # 최근 1년 분포 (예전엔 분포는 전체기간·비율 문장만 1년이라 기간이 섞여 있었음)
            bars = []
            for i in range(1, 6):
                w = round(st['dist_1y'][i] / st['total_1y'] * 100)
                bars.append(f'''<li><div class="num">{i}점</div><div class="bar"><i style="width:{w}%"></i></div><div class="per">{w}%</div></li>''')
            low_share = round(st['low_1y'] / st['total_1y'] * 100)
            # 용어는 '1~2점'(첫 화면 줄·산출 기준 문답과 같은 말), 비교값 = 순위 모수 호텔의 최근 1년 1~2점 비율 (SCORE-LOWSTAR §4-4)
            _cl = f' ({CITY["ko"]} 평균 {round(CITY["low_share"])}%)' if CITY.get('low_share') else ''
            stars_block = f'''<div class="sect recent" id="sec-stars">
                <div class="head"><h2 class="title">구글 별점 분포</h2>
                <div class="desc">{per} 구글 리뷰 중 <span class="seg"><b>1~2점이 {low_share}%</b>예요{_cl}</span>{DSEP}<span class="seg">별점은 구글 리뷰만 있어요</span></div>
                <div class="count">{per} {st['total_1y']:,}건</div></div>
                <div class="list"><ul>{''.join(bars)}</ul></div>
            </div>'''

        # 산출 기준(?) — 2026-10-22 사용자 '더 쉽게': 문단 대신 '리뷰 N건 → 실망 리뷰 → 별점만 리뷰 → 최신성 → 평균 보정 → N%' 5단계 목록(이 호텔 숫자로)
        #   + '항목별 불만은 많은데 왜 N%?'(항목 점수 = 불만이 한 번이라도 적힌 비율, 실망 확률 = 심하게 데인 리뷰만) 한 문답. 부품 .steps-list(ds.css §v3)
        _so = h['star_only_1y']
        _raw = (crit_reviews_1y / h['text_1y'] * 100) if h['text_1y'] else None
        _steps = [(f'{per} 리뷰 <b>{h["analyzed"]:,}건</b>을 모았어요',
                   f'글 리뷰 {h["text_1y"]:,}건' + (f' + 별점만 남긴 {_so:,}건' if _so else ' — 전부 AI가 읽었어요')),
                  (f'글 리뷰에서 <b>실망 리뷰 {crit_reviews_1y}건</b>을 골랐어요',
                   '심각한 문제(벌레·파손·안전 위협 등)를 겪었거나, 불만과 함께 다시 안 가겠다고 한 리뷰만이에요'
                   + (f'<span class="seg"> · 그냥 나누면 {_raw:.1f}%</span>' if _raw is not None and abs(_raw - h['p_crit'] * 100) >= 0.5 else ''))]
        if h.get('low_n_1y'):     # 1·2점 바닥값 (SCORE-LOWSTAR §4-5) — 실제 리뷰 건수(실망 리뷰 M건)와 따로, 더한 몫만 적는다
            _steps.append((f'1~2점을 준 글 리뷰 <b>{h["low_n_1y"]:,}건</b>도 넣었어요',
                           f'글에 큰 문제가 안 적혀 있어도 1~2점을 줬다면, 같은 별점 리뷰가 실망한 비율만큼 세요 — 약 {h["low_add_1y"]:.1f}건이에요'))
        if _so and city.get('star_p'):
            _steps.append((f'별점만 남긴 <b>{_so:,}건</b>도 넣었어요',
                           (f'글을 남겼다면 셌을 만큼으로 추정하면 약 {h.get("imp_1y", 0):.1f}건이에요' if city.get('low_floor') else
                            f'같은 별점 리뷰가 실망한 비율로 추정하면 약 {h.get("imp_1y", 0):.1f}건이에요')))
        elif _so:
            _steps.append((f'별점만 남긴 <b>{_so:,}건</b>도 넣었어요', "'문제 언급 없음'으로 셌어요"))
        _steps += [('최근 리뷰를 더 크게 봤어요', '6개월 지나면 절반, 1년 넘으면 안 세요'),
                   (f'{CITY["ko"]} 평균({avg}%) 쪽으로 조금 당겼어요', '리뷰 몇 건에 숫자가 크게 흔들리지 않게요')]
        _steps_html = ''.join(f'<li><span class="steps-badge">{i}</span><div class="steps-t"><b>{t}</b><span>{s}</span></div></li>' for i, (t, s) in enumerate(_steps, 1))
        # 문답 목록 (SCORE-LOWSTAR §4-6, 최대 2개): '구글 평점은 ★G인데 왜?'(해당 호텔만, 실측 조각 조립) → 항목별 점수 문답
        _basis_qs = []
        _gq = google_gap_q(h, meta, g1y(stars.get(pid)), city['crit'])
        if _gq: _basis_qs.append(_gq)
        _def = ('심하게 데였거나 다시 안 가겠다고 한 리뷰, 1~2점 리뷰로 낸 비율이에요' if city.get('low_floor') else
                '그중 심하게 데였거나 다시 안 가겠다고 한 리뷰만 세요')
        _bad_cats = sum(1 for c in CATS if h['cats'][c]['score'] >= 55)       # '많은 편' 이상인 항목 수
        if _bad_cats >= 3 and h['p_crit'] < DANGER_MULT * city['crit']:
            _basis_qs.append((f'항목별 불만은 많은데 왜 {v}%인가요?', f'항목별 점수는 불만이 한 번이라도 적힌 리뷰의 비율이에요. 실망 확률은 '
                              f'{_def}. 불평은 많아도 떠나지는 않는 호텔이면 둘이 달라요'))
        else:
            _basis_qs.append(('항목별 점수와는 뭐가 다른가요?', f'항목별 점수는 불만이 한 번이라도 적힌 리뷰의 비율이고, 실망 확률은 {_def}'))
        _basis_q_html = ''.join(f'<div class="steps-q"><b>{q}</b><span>{a}</span></div>' for q, a in _basis_qs)
        body_scored = f'''
        <div class="sect disappear" id="sec-prob">
            <div class="head">
                <div class="eyebrow">실망 확률<button type="button" class="basis-toggle" aria-label="산출 기준"><i class="bt-q">?</i></button></div>
                <div class="pct is-{v_tone}">{v}%</div>
                <div class="vh is-{v_tone}">{E(v_head)}</div>
                {v_sub_html}
            </div>
            {gauge_html(h['p_crit'], city['crit'], v_tone, h.get('rank_tier'))}
            {verdict_why_html}
            {overall_trend}
            <div class="basis-fold" data-nosnippet>
                <div class="basis">
                    <div class="steps-lead">{v}%는 이렇게 나온 숫자예요</div>
                    <ol class="steps-list">{_steps_html}</ol>
                    <div class="steps-result">그래서 <b>{v}%</b>{DSEP}<span class="seg">100명 중 {v}명꼴</span></div>
                    {_basis_q_html}
                    <p class="basis-note">구글·트립닷컴 등 공개 리뷰 기준 · {CITY['data_asof']} · 참고용 의견이라 실제 경험과 다를 수 있어요 · <a href="../about">계산 방법 자세히</a></p>
                </div>
            </div>
        </div>
        <div class="sect risk">
            <div class="head"><h2 class="title">항목별로 보면</h2>
            <div class="desc">{CITY['ko']} 평균과 비교한 불만 정도예요{DSEP}<span class="seg">항목을 누르면 실제 리뷰가 펼쳐져요</span></div></div>
            <div class="chart">
                <div class="radar-box"><canvas id="radar"></canvas></div>
                <div class="custom-legend">
                    <div class="legend-item legend-hotel"><span class="legend-symbol"></span><span class="hotel-text">{E(name)}</span></div>
                    <div class="legend-item legend-average"><span class="legend-symbol"></span><span class="hotel-text">{CITY['ko']} 평균</span></div>
                </div>
            </div>
            <script>
            document.addEventListener('DOMContentLoaded', function(){{
                if (window.Chart) Chart.defaults.font.size = 14;   // 차트 글자 14, 축 라벨만 13 (v3 §3-1)
                var ctx = document.getElementById('radar').getContext('2d');
                new Chart(ctx, {{
                    type: 'radar',
                    data: {{
                        labels: {radar_labels},
                        datasets: [   // 평균을 먼저 두면 위에 그려져 호텔 면에 가리지 않는다(2026-10-20)
                            {{label: '{CITY['ko']} 평균', data: [50,50,50,50,50,50], fill: false,
                              borderColor: CF.tok('--ink-3'), borderDash: [6,4], pointRadius: 0, pointHitRadius: 0, borderWidth: 2}},
                            {{label: '{E(name)}', data: {radar_vals}, fill: true,
                              backgroundColor: CF.rgba('--primary', .10), borderColor: CF.tok('--primary'), borderWidth: 2,
                              pointBackgroundColor: CF.tok('--surface-card'), pointBorderColor: CF.tok('--primary'), pointBorderWidth: 2,
                              pointRadius: 3.5, pointHoverRadius: 4, tension: 0}}
                        ]
                    }},
                    options: {{
                        responsive: true, maintainAspectRatio: false,
                        layout: {{padding: 2}},
                        plugins: {{legend: {{display: false}}, tooltip: {{enabled: false}}}},
                        scales: {{r: {{
                            min: 0, max: {radar_max},
                            angleLines: {{color: CF.tok('--line')}},
                            grid: {{color: CF.tok('--line'), circular: false}},
                            ticks: {{stepSize: 25, display: false}},   // 눈금 숫자 없음(위 꼭짓점과 겹치고 뜻도 없음) — 평균은 점선 + 범례, 정도는 아래 항목 행 '평균의 N배'
                            pointLabels: {{font: {{size: 13, weight: '600'}}, color: CF.tok('--ink-3'), padding: 12}}
                        }}}}
                    }}
                }});
            }});
            </script>
        </div>
        <div class="sect analysis is-merged" id="risk-detail">
            <div class="risk-acc">{''.join(groups)}</div>
            {('<script>window.TRENDC=' + json.dumps(trendc, ensure_ascii=False) + ';</script>') if trendc else ''}
            <div class="stat-legend" data-nosnippet>
                <span class="lg is-danger">불만 많음</span><span class="lg is-warning">평균 수준·많은 편</span><span class="lg is-safe">적은 편</span>
                <span class="note"><span data-t="인용문은 리뷰 원문 발췌예요"></span>{DSEP}<span class="seg" data-t="불만 리뷰 5건 미만 항목은 위험 등급을 붙이지 않아요"></span></span>
                <span class="note" data-t="벌레, 곰팡이, 밤길·동네 분위기, 보안·안전사고는 드물지만 치명적이라 리뷰 건수로 보여드려요"></span>
            </div>
        </div>
'''
        # UX-2611 C: 구글 별점 분포 + 한국인 리뷰 현황(합쳐 930px)은 결정에 거의 안 쓰여 '리뷰 수치' 한 섹션으로 접는다(펼침은 detail-page.js, GA numfold)
        _kr_html = korean_card(kr_1y, h, kr_rank_pct, kr_dist, per)
        numfold_html = ''
        if stars_block or _kr_html:
            numfold_html = (f'<div class="sect numfold" id="sec-num"><div class="head"><h2 class="title">리뷰 수치</h2>'
                            f'<div class="desc">구글 별점 분포와 한국인 리뷰 비율이에요{DSEP}<span class="seg">숫자를 직접 보고 싶을 때 펼쳐요</span></div></div>'
                            f'<button type="button" class="btn-gray btn-block" data-act="numfold" data-ga="numfold" aria-expanded="false" aria-controls="numfold-body">수치 펼쳐 보기</button>'
                            f'<div class="numfold-body" id="numfold-body" hidden>{stars_block}{_kr_html}</div></div>')
        body_rest = f'''
        {faq_section(faq, '', pid, loc_html)}
        {'<div id="sec-rev" class="sec-anchor"></div>' if (social or numfold_html) else ''}
        {social_section(social, name)}
        {numfold_html}
        <div class="ov rs is-cat" data-ov="sheet" id="ov-review" role="dialog" aria-modal="true" aria-labelledby="rs-t" hidden>
            <div class="ov-dim"></div>
            <section class="ov-panel ov-w-xl">
                <header class="ov-head ov-head--bar rs-bar">
                    <button type="button" class="ov-back" aria-label="이전" hidden></button>
                    <h2 class="ov-title" id="rs-t"><span class="rs-tm"><span id="sheet-cat"></span> 리뷰 <span id="sheet-cnt"></span></span><span class="rs-tp">리뷰 근거</span></h2>
                    <button type="button" class="ov-close" aria-label="닫기"></button>
                </header>
                <header class="ov-head ov-head--info rs-info">
                    <button type="button" class="ov-close" aria-label="닫기"></button>
                    <h2 class="ov-title" id="rs-ft"></h2>
                    <p class="ov-sub" id="rs-fs"></p>
                </header>
                <div class="rs-wrap">
                    <aside class="rs-side" id="sheet-side" aria-label="항목"></aside>
                    <div class="ov-body rs-body">
                        <div class="rs-top">
                            <div class="rs-tabs" id="rs-tabs" role="tablist" aria-label="항목"></div>
                            <h3 class="rs-h" id="rs-h"></h3>
                            <div class="rs-chips" id="sheet-chips"></div>
                            <div class="rs-tools"><span class="rs-sort">심각도 · 최신순</span><button type="button" class="chip-filter rs-kr" id="sheet-kr" aria-pressed="false">한국인 리뷰만</button></div>
                        </div>
                        <ul class="rs-list" id="sheet-list"></ul>
                    </div>
                </div>
            </section>
        </div>
        {BLOG_SHEET_HTML if (social or {}).get('b') else ''}
        <script>
        window.QDATA_URL = {json.dumps(f'../data/q/{pid}.json')};   // 팝업 임베드 인용문 — HTML 경량화로 파일 분리(2026-10-10), js/detail-page.js가 지연 로드
        window.QTOTAL = {json.dumps(sheet_total, ensure_ascii=False)};
        window.QSUBS = {json.dumps({c: SUBS[c] for c in ALL_CATS}, ensure_ascii=False)};
        window.QSUBKO = {json.dumps(SUB_PHRASE, ensure_ascii=False)};   // 소분류 화면 표기(아코디언·근거 줄과 같은 말) — 내부키는 QSUBS 그대로
        window.QCAT = {json.dumps({c: [round(h['cats'][c]['score']), h['cats'][c]['band']] for c in CATS}, ensure_ascii=False)};
        window.QCHIP = {json.dumps({c: rare_cascade.get(SUBS[c][0], (f'{per} 심각 리뷰 없음', 'clear')) for c in CHIP_ONLY_CATS}, ensure_ascii=False)};
        window.QFULL = {json.dumps(f'{R2_PUB}/quotes/{pid}.json')};
        window.QCUT = {json.dumps(cut_1y or '')};   // 근거 리뷰 기간 시작일 — R2 전체 파일도 이 날짜 이후만 표시
        window.QPER = {json.dumps(per)};
        window.QDIS = {json.dumps({'n': crit_reviews_1y})};   // 근거 줄의 실망 리뷰 M건 — 팝업 건수와 대조
        window.CF_FAQR = {json.dumps(f'{R2_PUB}/faq_reviews/{pid}.json')};
        window.CF_PID = {json.dumps(pid)};{hotel_facts.page_js(SLUG[pid])}
        window.QSUBCAT = {json.dumps(SUB_CAT, ensure_ascii=False)};   // 소분류 → 대분류 (실망 리뷰 모아보기에서 신고 버튼의 현재 분류)
        window.CF_GREVIEWS = 'https://search.google.com/local/reviews?placeid={pid}';
        </script>'''

    guide_html = hotel_guide.section(SLUG[pid], name, meta.get('r2_imgs') or [])   # 영상에서 정리한 내용(있는 호텔만) — 항목별 근거 다음, 비교 호텔 앞
    # P2 고정 섹션 탭 (채점 호텔만) — DOM 순서 = 탭 순서. 없는 섹션은 탭도 생략.
    if h['scored']:
        _tabs = ([('sec-sum', '요약')] if glance_html else []) + [('sec-prob', '근거')]   # 2026-11-05 '위험도' → '근거'(화면 용어는 실망 확률 하나로)
        if guide_html: _tabs.append(('sec-guide', '준비'))   # 2026-12-25 호텔 편 영상·방 고르기·할 일
        if faq: _tabs.append(('hotel-faq', '실전정보'))
        if social or stars_block: _tabs.append(('sec-rev', '후기'))
        if similar_block: _tabs.append(('sec-alt', '대안'))   # 2026-10-12: 대안은 맨 아래(이 호텔 이야기를 다 본 뒤)
        tabs_html = ('<nav class="det-tabs tabs-u" id="det-tabs" aria-label="섹션 바로가기">'
                     + ''.join(f'<a href="#{t}" class="{"is-on" if i == 0 else ""}">{lbl}</a>' for i, (t, lbl) in enumerate(_tabs))
                     + '</nav>')

    # P5 비교 담기 (채점 호텔만 — 비교표가 위험도 기반)
    cmp_btn = (f'<button type="button" class="cmp-btn" data-cmp-id="{pid}" data-cmp-name="{E(name)}" '
               f'data-cmp-img="{E(abs_img(pid, meta))}"><span class="cmp-ico"></span><span class="cmp-t">비교 담기</span></button>'
               if h['scored'] else '')

    # ── 4A 상단 헤더 원 버튼(v3 §6-7): 뒤로(site_header) · 공유 · 비교 담기. 사진 위에서는 흰 원 + 그림자, 사진을 지나면 회색 원 ──
    hdr_actions = (f'<button type="button" class="btn-share btn-icon btn-icon--photo dh-act" data-share-at="header" aria-label="공유">{SHARE_SVG}</button>'
                   + (f'<button type="button" class="cmp-btn btn-icon btn-icon--photo dh-act cmp-saved" data-cmp-id="{pid}" data-cmp-name="{E(name)}" '
                      f'data-cmp-img="{E(abs_img(pid, meta))}" data-on="비교함에 담김" data-off="비교 담기" aria-label="비교 담기" aria-pressed="false"><span class="cmp-ico"></span></button>'
                      if h['scored'] else ''))

    # ── 4A 첫 화면(v3 §7-3 ①): 제목 → 메타 → 3칸 요약 행(실망 확률 · 구글 평점 · 분석 리뷰). 등급은 점 색, 라벨은 '실망 확률' ──
    _bk = badge_key(h); _bst = BADGE_STATES[_bk]
    _sr = f'<span class="blind">{_bst["sr"]}</span>' if _bst['sr'] else ''
    _dot = '' if _bst['dot'] is None else '<i class="sdot' + (' ' + _bst['dot'] if _bst['dot'] else '') + '"></i>'
    if h['scored']:
        _plab = '<span class="nw">실망 확률</span>' + (' · <span class="nw">리뷰 적음</span>' if _bk in ('low', 'lowdanger') else '')
        cell_prob = f'<a class="is-cell is-prob" href="#sec-prob" data-ga="sum_prob"><b class="sv">{_dot}{_sr}{pct(h["p_crit"])}%</b><span class="sl">{_plab}</span></a>'
    else:
        cell_prob = '<div class="is-cell is-prob"><b class="sv">—</b><span class="sl"><span class="nw">분석 준비 중</span></span></div>'
    cell_google = (f'<a class="is-cell is-google" data-out="google" href="{E(gmap)}" target="_blank" rel="noopener">'
                   f'<b class="sv">★ {fmt_score(meta.get("total_score"))}</b><span class="sl">구글 {meta.get("reviews_count") or 0:,}건</span></a>')
    _an_in = f'<b class="sv">{h["analyzed"]:,}건</b><span class="sl">분석 리뷰</span>'
    cell_an = (f'<a class="is-cell is-an" href="#risk-detail">{_an_in}</a>' if h['scored'] else f'<div class="is-cell is-an">{_an_in}</div>')
    info_sum = f'<div class="info-sum" role="group" aria-label="요약">{cell_prob}<i class="is-vr" aria-hidden="true"></i>{cell_google}<i class="is-vr" aria-hidden="true"></i>{cell_an}</div>'
    # 요약 행 바로 아래 '최근 1년 구글 ★4.1 · 1~2점 리뷰 7%'(SCORE-LOWSTAR §4-2) — 구글 평점(몇 년치)과 실망 확률(최근 1년)이 어긋나 보일 때 스스로 이해하게.
    #   색 없음(판정은 실망 확률이 맡는다). 분석 준비 중·최근 1년 별점 30건 미만이면 숨김. PC는 결정 카드 행(_rows)이 대신한다(pc.css)
    _g1 = g1y(stars.get(pid)) if h['scored'] else None
    info_gnote = (f'<p class="is-gnote"><span class="seg">최근 1년 구글 <b>★{_g1["avg"]:.1f}</b></span> · '
                  f'<span class="seg">1~2점 리뷰 <b>{_g1["low_txt"]}%</b></span></p>') if _g1 else ''
    info_gnote += hotel_facts.notice(SLUG[pid]) + hotel_guide.notice(SLUG[pid])   # 휴관·정전 · 새로 고쳐 다시 연 호텔: 리뷰가 언제 이야기인지 한 줄
    _st_txt = station_short(meta)
    info_meta = (f'<p class="info-meta">{" · ".join(x for x in [E(CITY["ko"]), hstars] if x)}'
                 + (f'{DSEP}<span class="seg">{E(_st_txt)}</span>' if _st_txt else '') + '</p>')
    info_name_en = f'<p class="name-en">{E(meta.get("sub_title"))}</p>' if meta.get('sub_title') else ''

    # ── 4A 가격(v3 §6-8 · 2026-10-12 개편): 리뷰 내용이 아니라 호텔 정보라 실전정보(FAQ)에서 빼서 첫 화면 정보 영역(위치 줄 → [1박 가격] → 요약 3칸)에 둔다.
    #    값 줄 = 평일·주말만, '언제 숙박 요금인지·2인 1박·확인일'은 ? → '가격 기준' 시트(하단 바 가격 탭과 같은 시트) ──
    _pt = meta.get('price_txt') or ''
    _pwe = man_txt(meta.get('price_we')) if (_pt.startswith('평일') and meta.get('price_we')) else ''
    _bold = lambda t: re.sub(r'(\d[\d,]*만원)', r'<b>\1</b>', E(t))
    _pseen = f'{md_ko(meta["price_seen"])} 확인' if meta.get('price_seen') else ''
    _pdays = meta.get('price_days') or {}
    _pyear = int(str(meta['price_seen'])[:4]) if meta.get('price_seen') else None
    price_sheet, price_info = '', ''
    if _pt:
        def _sheet_row(label, val, days):
            dtxt = stay_days_ko(days, _pyear)
            return (f'<li><div class="pb-r"><span>{label}</span><span>{_bold(val)}</span></div>'
                    + (f'<p class="pb-d">{E(dtxt)}</p>' if dtxt else '') + '</li>')
        if _pt.startswith('평일'):
            _sheet_rows = _sheet_row('평일', _pt[3:].strip(), _pdays.get('wd'))
            if _pwe: _sheet_rows += _sheet_row('주말(금·토 밤)', _pwe, _pdays.get('we'))
        else:
            _sheet_rows = _sheet_row('주말(금·토 밤)', _pt[3:].strip(), _pdays.get('we'))
        price_sheet = f'''<div class="ov" data-ov="bottom" id="ov-price" role="dialog" aria-modal="true" aria-labelledby="ov-price-t" hidden>
            <div class="ov-dim"></div>
            <section class="ov-panel ov-w-md">
                <header class="ov-head ov-head--info"><button type="button" class="ov-close" aria-label="닫기"></button><h2 class="ov-title" id="ov-price-t">가격 기준</h2></header>
                <div class="ov-body pb-body">
                    <ul class="pb-rows">{_sheet_rows}</ul>
                    <p class="pb-p">2인 1박 기준, 위 날짜에 구글에 올라온 요금의 중간값이에요. 평일은 금·토를 뺀 밤, 주말은 금·토 밤이에요.</p>
                    <p class="pb-sub">{(_pseen + ' · ') if _pseen else ''}날짜와 객실에 따라 달라질 수 있어요</p>
                </div>
            </section>
        </div>'''
        price_info = (f'<div class="info-price"><button type="button" class="ip-h" data-act="price-basis" aria-haspopup="dialog">'
                      f'<span class="ip-l">1박 가격</span><i class="ip-q" aria-hidden="true"></i><span class="blind">기준 보기</span></button>'
                      f'<p class="ip-v"><span class="seg">{_bold(_pt)}</span>' + (f' · <span class="seg">주말 {_bold(_pwe)}</span>' if _pwe else '') + '</p></div>')
        bar_html = (f'<div class="button has-price"><div class="bar-price"><button type="button" class="bp-main" data-act="price-basis" aria-haspopup="dialog">{E(_pt)}</button>'
                    f'<span class="bp-sub">2인 1박 기준</span></div>'
                    f'<a class="btn-brand bar-cta" {cta_attr} aria-label="{cta_lab}">{cta_lab_s}</a></div>')
    else:
        bar_html = f'<div class="button"><a class="btn-brand btn-block" {cta_attr}>{cta_lab}</a></div>'


    # ── PC 전용: 브레드크럼(JSON-LD BreadcrumbList와 동일 경로) + 오른쪽 결정 카드(실망 확률·핵심 수치·CTA) ──
    _area = next((a for a in AREAS if _in_area(meta, a)), None)
    pc_crumb = (f'<nav class="pc-crumb" aria-label="경로"><a href="../">캐치플로</a><span>›</span><a href="../hotels">{CITY["ko"]} 호텔</a>'
                + (f'<span>›</span><a href="../search?area={_area["code"]}">{E(_area["ko"])}</a>' if _area else '')
                + f'<span>›</span><b>{E(name)}</b></nav>')
    _st2 = nearest_station(meta.get('latitude'), meta.get('longitude'))
    _rows = [('구글 평점', f'<b>★ {fmt_score(meta.get("total_score"))}</b> ({meta.get("reviews_count") or 0:,}건)')]
    if _g1:   # PC는 폭이 있어 도시 평균을 같이 (SCORE-LOWSTAR §4-3)
        _rows.append(('최근 1년 구글', f'<b>★{_g1["avg"]:.1f}</b> · 1~2점 <b>{_g1["low_txt"]}%</b>'
                      + (f' (평균 {round(CITY["low_share"])}%)' if CITY.get('low_share') else '')))
    _rows.append(('분석 리뷰', f'<b>{h["analyzed"]:,}건</b> · {per}'))
    if _pt: _rows.append(('평일' if _pt.startswith('평일') else '주말', f'<b>{E(_pt[3:].strip())}</b>'))
    if _pwe: _rows.append(('주말', f'<b>{E(_pwe)}</b>'))
    if _pt: _rows.append(('', '<button type="button" class="ip-h" data-act="price-basis" aria-haspopup="dialog"><span class="ip-l">2인 1박 · 가격 기준</span><i class="ip-q" aria-hidden="true"></i></button>'))
    if _st2: _rows.append(('가까운 역', f'{E(_st2[0])} 도보 <b>{_st2[1]}분</b>'))
    _rows_html = ''.join((f'<li><span>{k}</span><span>{v}</span></li>' if k else f'<li class="ps-pnote"><span>{v}</span></li>') for k, v in _rows)
    if h['scored']:
        _pv = pct(h['p_crit'])
        _top_html = (f'<div class="ps-eyebrow">실망 확률</div>'
                     f'<div class="ps-pct">{_pv}%</div><div class="ps-verdict is-{v_tone}"><i class="sdot is-{v_tone}"></i>{_sr}{E(v_head)}</div>'
                     f'<div class="ps-avg">{CITY["ko"]} 평균 {pct(city["crit"])}%</div>')
    else:
        _top_html = (f'<div class="ps-eyebrow">실망 확률</div><div class="ps-collect">분석 준비 중</div>'
                     f'<div class="ps-avg">분석 리뷰가 {MIN_REVIEWS}건 이상 쌓이면 공개해요</div>')
    pc_side = f'''<aside class="pc-side" aria-label="요약">
                    {_top_html}
                    <ul class="ps-rows">{_rows_html}</ul>
                    <a class="btn-brand btn-block ps-cta" {cta_attr}>{cta_lab}</a>
                    <div class="ps-actions">{cmp_btn.replace('class="cmp-btn"', 'class="cmp-btn ps-cmp btn-gray btn-block"') if cmp_btn else ''}<a href="javascript:;" class="btn-share ps-share btn-gray btn-block" data-share-at="pc_side">공유</a></div>
                    <p class="ps-note">공개 리뷰를 분석한 참고용 통계예요 · <a href="../about">산출 방법</a></p>
                </aside>'''
    end_block = ('<div class="det-end">'
                 + ('<p class="de-disc">아고다 링크는 제휴 링크예요. 예약해도 가격은 같고, 캐치플로에 수수료가 생길 수 있어요.</p>' if _aff else '')
                 + '<p class="de-fb">찾던 정보가 없었나요? <button type="button" class="btn-text btn-text--sm" data-act="feedback">의견 남기기</button></p></div>')
    if h['scored']:   # 리뷰 팝업(점수 나온 호텔에만 있음)의 임베드 인용문
        SIDE_FILES[f'data/q/{pid}.json'] = json.dumps(sheet_data, ensure_ascii=False, separators=(',', ':'))
    canonical = hotel_abs(pid)   # og:url도 이것(head())
    og_img = meta.get('r2_img') or (f'{BASE}/img/hotels/{pid}.jpg' if meta.get('local_img') else None)
    # 공유 미리보기(2026-11-05): 채점 호텔은 사진 + 실망 확률 카드(docs/og/{slug}.jpg), 실패·미채점은 원본 사진 그대로
    og_title = og_alt = None
    share_txt = f'{name} — 캐치플로 리뷰 분석'
    _sp = None
    if h['scored']:
        _v, _avg = pct(h['p_crit']), pct(city['crit'])
        _sp = serp_pack(pid, name, meta, h, city, per, _neg, _pos_txt, faq)   # 검색 결과 제목·요약·썸네일 재료(2026-11-09)
        _local = os.path.join(ROOT, 'assets', 'hotels', f'{pid}.jpg') if (meta.get('local_img') and not meta.get('r2_img')) else None
        _urls = meta.get('r2_imgs') or []
        _photo = og_card.pick_photo(pid, _urls, [thumb(u) for u in _urls]) or meta.get('r2_img')   # 밝은 가로 사진(scripts/og_photo.json)
        _ch = og_card.card(OUT, SLUG[pid], _photo, _local, _sp['chip'], _sp['cap'], _sp['dot'])
        og_title = f'{name} · 실망 확률 {_v}%'
        share_txt = f'{name} 실망 확률 {_v}% ({CITY["ko"]} 평균 {_avg}%) — {v_head}'
        if _ch:
            og_img = f'{BASE}/og/{SLUG[pid]}.jpg?v={_ch}'
            og_alt = f'{name} 사진 — ' + ' · '.join(x for x in (_sp['chip'], _sp['cap']) if x)
    # 답 문단 + description(SEO-CRAWL §4): 같은 문장 — description은 첫 문장 + 걸리는 점(150자 안)
    answer_html, seo_desc = answer_paragraph(name, h, city, per, v_ans, tier_txt, _neg, _pos_txt, has_price=bool(_pt))
    if h['scored']:
        seo_title, seo_desc = _sp['title'], _sp['desc']   # 2026-11-09: '아이랑 가도 될까? 확인할 3가지'/'예약 전 확인할 3가지: a·b·c'(serp_pack) — 화면 문구는 그대로
    else:
        seo_title = f'{name} 후기 분석 준비 중 | {CITY["ko"]} 호텔 캐치플로'
    _faqld = faq_jsonld(faq) if h['scored'] else None
    _extra_head = jsonld_detail(pid, meta, seo_title) + (('\n' + _jsonld(_faqld)) if _faqld else '')
    _pics = gallery_pics(meta)
    _vld = hotel_guide.video_ld(SLUG[pid], name, canonical)
    if _vld: _extra_head += '\n' + _jsonld(_vld)
    if not h['scored']:   # 분석 준비 중 = 내용이 얇아 사이트 품질 평가를 깎음 → 색인 제외·사이트맵 제외(점수 나오면 자동 해제, 2026-10-10)
        _extra_head += '\n    <meta name="robots" content="noindex,follow">'
    return head(seo_title, depth=1, description=seo_desc, canonical=canonical,
                og_image=og_img, extra_head=_extra_head, og_title=og_title, og_card_alt=og_alt) + f'''
    <script>window.CF_HOTEL={{pid:{json.dumps(pid)},name:{json.dumps(name)},gmap:{json.dumps(gmap)},cta:{json.dumps(cta_url)},url:{json.dumps(canonical)},share:{json.dumps(share_txt, ensure_ascii=False)}}};</script>
    <script src="../js/report.js?v={V("js/report.js")}" defer></script>
    <script>window.CF_IMGS={json.dumps([p['u'] for p in _pics], ensure_ascii=False)};{'window.CF_CAPS=' + json.dumps([[p['cap'], p['by']] for p in _pics], ensure_ascii=False).replace('</', '<' + chr(92) + '/') + ';' if any(p['cap'] for p in _pics) else ''}</script>
    <script src="../js/lightbox.js?v={V("js/lightbox.js")}" defer></script>
    <main id="container">
        <section id="detail">
            {site_header(1, back='../search', menu=False, actions=hdr_actions, back_cls=' btn-icon btn-icon--photo')}
            <div class="content">
                {gallery_html(meta, name, img)}
                {pc_gallery_html(meta, name, img)}
                <div class="sect information">
                    {pc_crumb}
                    <div class="info-cont">
                        <div class="name">
                            <h1 class="name-ko">{E(name)}</h1>
                            {info_name_en}
                        </div>
                        {info_meta}
                    </div>
                    {price_info}
                    {info_sum}
                    {info_gnote}
                    {answer_html}
                    {lowrev_html}
                </div>
                {pc_side}
                {tabs_html}
                {glance_html}
                {body_scored}
                {guide_html}
                {next_block}
                {who_html}
                {map_block}
                {body_rest}
                {col_chip_block}
                {similar_block}
                {pairs_block}
                {end_block}
            </div>
            {bar_html}
            {price_sheet}
            {DETAIL_TABS_JS}
        </section>
    </main>
    <script defer src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
    <script src="../js/compare.js?v={V("js/compare.js")}" data-root="../"></script>
    <script src="../js/detail-page.js?v={V("js/detail-page.js")}" defer></script>''' + build_footer(1) + FOOT

# ───────────────────────── 컬렉션 허브 (HUB-NORMALIZE §3) ─────────────────────────
# 지역 3 + 테마 5. slug=URL(무확장), kind, H1, min N 가드. 선정 로직은 collection_members().
COLLECTIONS = [
    # ── 동네별 (홈 블록 1줄째) — FEEDBACK-2610 §3. 순서 = 홈 칩·상호 링크·sitemap 순서(동네 4 → 동행 4 → 테마 4) ──
    {'slug': 'area/hakata', 'kind': 'area', 'area': 'hakata', 'min': 10, 'row': 'area',
     'name': '하카타역', 'h1': '후쿠오카 하카타역 호텔 — 리뷰 위험도로 고른 안심 숙소',
     'title': '후쿠오카 하카타역 호텔 TOP | 캐치플로'},
    {'slug': 'area/tenjin', 'kind': 'area', 'area': 'tenjin', 'min': 10, 'row': 'area',
     'name': '텐진', 'h1': '후쿠오카 텐진 호텔 — 리뷰 위험도로 고른 안심 숙소',
     'title': '후쿠오카 텐진 호텔 TOP | 캐치플로'},
    {'slug': 'area/nakasu', 'kind': 'area', 'area': 'nakasu', 'min': 10, 'row': 'area',
     'name': '나카스·캐널시티', 'h1': '후쿠오카 나카스·캐널시티 호텔 — 리뷰 위험도 비교',
     'title': '후쿠오카 나카스·캐널시티 호텔 TOP | 캐치플로'},
    {'slug': 'area/gion', 'kind': 'area', 'area': 'gion', 'min': 10, 'row': 'area',
     'name': '기온·오호리', 'h1': '후쿠오카 기온·오호리 호텔 — 리뷰 위험도 비교',
     'title': '후쿠오카 기온·오호리 호텔 TOP | 캐치플로'},
    # ── 동행별 — 소분류는 WHO_GROUPS(상세 '누구와 가세요')와 같은 정의를 쓴다(상수 한 곳) ──
    {'slug': 'best/solo', 'kind': 'who', 'who': 'solo', 'min': 8, 'row': 'who', 'chip': '혼자',
     'name': '혼자 여행', 'h1': '후쿠오카 혼자 여행 호텔 — 밤길·객실 보안·역 거리 기준',
     'title': '후쿠오카 혼자 여행 호텔 TOP | 캐치플로'},
    {'slug': 'best/couple', 'kind': 'who', 'who': 'two', 'min': 8, 'row': 'who', 'chip': '커플·2인',
     'name': '커플·2인', 'h1': '후쿠오카 커플·2인 호텔 — 좁은 방·침대·옆방 소음 기준',
     'title': '후쿠오카 커플 호텔 TOP | 캐치플로'},
    {'slug': 'best/group', 'kind': 'who', 'who': 'group', 'min': 8, 'row': 'who', 'chip': '친구·단체',
     'name': '친구·단체', 'h1': '후쿠오카 친구·단체 호텔 — 좁은 방·침대·온수 기준',
     'title': '후쿠오카 친구 여행 호텔 TOP | 캐치플로'},
    {'slug': 'best/family', 'kind': 'family', 'min': 8, 'row': 'who', 'chip': '아이 동반',
     'name': '가족여행', 'h1': '후쿠오카 아이와 묵기 좋은 숙소 — 아이 나이·요금·침대 폭 기준',
     'lead': '아이가 몇 살인지에 따라 맞는 호텔이 달라요. 같이 잘 수 있는 나이, 침대 폭, 아이와 묵은 분들의 리뷰를 보고 골랐어요.',   # 화면 리드 + 메타 설명 앞(2026-12-25)
     'rank_h2': '청결·소음·위치 불만이 적은',
     'title': '후쿠오카 가족 호텔 TOP | 캐치플로'},
    # ── 테마별 ──
    {'slug': 'best/value', 'kind': 'value', 'min': 8, 'row': 'theme',
     'name': '가성비', 'h1': '후쿠오카 가성비 숙소 TOP — 가격대별 실망 확률 최저',
     'title': '후쿠오카 가성비 호텔 TOP | 캐치플로'},
    {'slug': 'best/luxury', 'kind': 'luxury', 'min': 8, 'row': 'theme',
     'name': '4·5성급', 'h1': '후쿠오카 4·5성급 호텔 — 고급 호텔 위험도 비교',
     'title': '후쿠오카 고급 호텔 TOP | 캐치플로'},
    {'slug': 'best/capsule', 'kind': 'capsule', 'min': 3, 'row': 'theme',
     'name': '캡슐호텔', 'h1': '후쿠오카 캡슐호텔 전부 비교 — 리뷰 위험도 순',
     'title': '후쿠오카 캡슐호텔 비교 | 캐치플로'},
    {'slug': 'best/bath', 'kind': 'bath', 'min': 5, 'row': 'theme',
     'name': '대욕장·온천', 'h1': '후쿠오카 대욕장·온천 호텔 — 리뷰 위험도로 고른 추천',
     'title': '후쿠오카 대욕장·온천 호텔 TOP | 캐치플로'},
]
COL_BY_SLUG = {c['slug']: c for c in COLLECTIONS}
COL_ROWS = [('area', '동네별'), ('who', '동행별'), ('theme', '테마별')]   # 홈 '동네·동행별로 보기' 3줄
FAQ = {}       # pid → 실전정보(faq.json) 항목들 — main()에서 채움(대욕장 허브 판정·카드 칩)
# 가족 안심 기준 카테고리 (청결, 방음=소음, 위치) — 분류 v5. 안전(칩 전용)은 점수가 없어 평균에서 제외
FAMILY_CATS = ['청결', '소음', '위치']

def _area_by_code(code):
    for a in AREAS:
        if a['code'] == code:
            return a
    return None

def _in_area(meta, area):
    lat, lng = meta.get('latitude'), meta.get('longitude')
    if not lat or not lng:
        return False
    return haversine_km(float(lat), float(lng), area['lat'], area['lng']) <= area['r']

def _is_capsule(pid, meta):
    """캡슐 매칭: 분류(hotel_stars) 정본 + 이름·부제 폴백.
       실측: 후쿠오카 캡슐 5곳은 '캡슐' 문자열이 아니라 캐빈/나인아워스 계열 명명 + 분류 '캡슐 호텔'."""
    if (meta.get('hotel_stars') or '') == '캡슐 호텔':
        return True
    title = (meta.get('title') or '') + ' ' + (meta.get('sub_title') or '')
    t = title.lower()
    if any(k in title for k in ('캡슐', '캐빈', '나인아워스', 'カプセル')) or 'capsule' in t or 'cabin' in t or 'nine hours' in t:
        return True
    am = meta.get('amenities') or {}
    etc = am.get('_etc') or [] if isinstance(am, dict) else []
    return any('캡슐' in str(x) or 'capsule' in str(x).lower() for x in etc)

def _bath_chips(pid):
    """실전정보 '대욕장·온천' 칩(근거 있는 것만). '…없음' 칩이 하나라도 있으면 None(없다고 언급된 호텔)."""
    for it in FAQ.get(pid) or []:
        if it.get('t') == 'bath':
            c = [str(x) for x in (it.get('c') or [])]
            return None if any('없음' in x for x in c) else c
    return []

def _has_bath(pid, meta):
    """대욕장·온천 허브 대상 (FEEDBACK-2610 §3-4): amenities.spa_bath 참 또는 실전정보 bath 칩에 '없음'이 없는 호텔."""
    am = meta.get('amenities') or {}
    if isinstance(am, dict) and am.get('spa_bath'):
        return True
    return bool(_bath_chips(pid))

def _who_group(code):
    return next((g for g in WHO_GROUPS if g[0] == code), None)

def _stars_num(meta):
    m = re.match(r'(\d)성급', meta.get('hotel_stars') or '')
    return int(m.group(1)) if m else None

def collection_members(col, hotels_meta, H):
    """컬렉션 소속 scored 호텔 pid 리스트를 랭킹 순으로 반환. 데이터 부족 시 None(스킵).
       분석 준비 중(unscored)·rec_excluded(hotels_meta에서 이미 제외)는 랭킹에서 뺀다."""
    scored = [p for p in hotels_meta if p in H and H[p]['scored']]
    kind = col['kind']

    if kind == 'area':
        area = _area_by_code(col['area'])
        if not area:
            return None
        cand = [p for p in scored if _in_area(hotels_meta[p], area)]
        cand.sort(key=lambda p: (not H[p]['ranked'], -REC.get(p, 0.0), H[p]['p_crit']))   # 추천순(rec_score), 리뷰 적은 호텔은 뒤로(순위 모수 밖)
        return cand

    if kind == 'value':
        # 평일 20만원 미만(b1~b3) × 추천순
        cand = [p for p in scored if hotels_meta[p].get('band') and hotels_meta[p]['band'][0] in ('b1', 'b2', 'b3')]   # 평일 20만원 미만
        cand.sort(key=lambda p: (not H[p]['ranked'], -REC.get(p, 0.0), H[p]['p_crit']))   # 추천순(rec_score), 리뷰 적은 호텔은 뒤로(순위 모수 밖)
        return cand

    if kind == 'capsule':
        cand = [p for p in scored if _is_capsule(p, hotels_meta[p])]
        cand.sort(key=lambda p: (not H[p]['ranked'], -REC.get(p, 0.0), H[p]['p_crit']))   # 추천순(rec_score), 리뷰 적은 호텔은 뒤로(순위 모수 밖)
        return cand

    if kind == 'bath':
        cand = [p for p in scored if _has_bath(p, hotels_meta[p])]
        cand.sort(key=lambda p: (not H[p]['ranked'], -REC.get(p, 0.0), H[p]['p_crit']))   # 추천순(rec_score), 리뷰 적은 호텔은 뒤로(순위 모수 밖)
        return cand

    if kind == 'who':
        # 동행 허브 (FEEDBACK-2610 §3-3): 그룹 소분류 3개가 모두 위험 아님 + 그룹의 희소 소분류는 최근 1년 심각 0건.
        # 정렬 = 소분류 3개 위험도 평균 오름차순 → 동률 추천순. 리뷰 적은 호텔은 뒤로(순위 모수 밖).
        g = _who_group(col['who'])
        if not g:
            return None
        subs = [(SUB_CAT[s], s) for s in g[2]]
        def ok(p):
            for c, s in subs:
                sb = H[p]['cats'][c]['subs'][s]
                if sb['band'] == 'danger': return False
                if s in RARE_SUBS and sb.get('crit_1y', 0) > 0: return False
            return True
        cand = [p for p in scored if ok(p)]
        cand.sort(key=lambda p: (not H[p]['ranked'],
                                 round(sum(H[p]['cats'][c]['subs'][s]['score'] for c, s in subs) / len(subs), 1),
                                 -REC.get(p, 0.0)))
        return cand

    if kind == 'family':
        # 방음·청결·위치 3개 카테고리 band != danger & scored, 그 3개 평균점수 낮은순
        cand = [p for p in scored
                if all(H[p]['cats'][c]['band'] != 'danger' for c in FAMILY_CATS)]
        cand.sort(key=lambda p: (not H[p]['ranked'], sum(H[p]['cats'][c]['score'] for c in FAMILY_CATS) / len(FAMILY_CATS)))
        return cand

    if kind == 'luxury':
        cand = [p for p in scored if (_stars_num(hotels_meta[p]) or 0) >= 4]
        cand.sort(key=lambda p: (not H[p]['ranked'], -REC.get(p, 0.0), H[p]['p_crit']))   # 추천순(rec_score), 리뷰 적은 호텔은 뒤로(순위 모수 밖)
        return cand

    return None

def family_picks(hotels_meta, H):
    """아이 나이로 고른 호텔 [(pid, 글)…] — 채점됐고 위험 등급이 아닌 곳만(scripts/family_picks.json). 첫 화면·/best/family 공용."""
    return family_guide.picks({s: p for p, s in SLUG.items()},
                              lambda p: p in hotels_meta and p in H and H[p]['scored'] and badge_key(H[p]) not in ('danger', 'lowdanger'))

def collection_stats(pids, hotels_meta, H, city):
    """컬렉션 집계 수치: N곳·리뷰 M건·평균 실망확률%·최다 불만 카테고리·카테고리 편차 상위.
       반환 dict. reviews M = Σ analyzed."""
    n = len(pids)
    reviews = sum(H[p]['analyzed'] for p in pids)
    # 평균·항목 편차는 리뷰 RANK_MIN 이상 호텔로 (리뷰 적은 호텔의 흔들리는 숫자가 평균을 끌지 않게). 없으면 전체
    base = [p for p in pids if H[p]['ranked']] or pids
    nb = len(base)
    avg_p = pct(sum(H[p]['p_crit'] for p in base) / nb) if nb else 0
    city_p = pct(city['crit'])
    # 항목별로 보면: 컬렉션 평균 카테고리 점수 vs 도시평균(=50). 편차 상위 2~3개.
    cat_avg = {c: sum(H[p]['cats'][c]['score'] for p in base) / nb for c in CATS} if nb else {c: 50 for c in CATS}
    devs = sorted(((c, cat_avg[c] - 50.0) for c in CATS), key=lambda kv: -abs(kv[1]))
    top_dev = [(c, d) for c, d in devs if 50 + d < 45 or 50 + d >= 55][:3]   # 의미 있는 편차만 — ratio_text 경계(45·55)와 같게('평균과 비슷해요' 행 방지)
    worst_cat = max(CATS, key=lambda c: cat_avg[c]) if n else CATS[0]
    return {'n': n, 'reviews': reviews, 'avg_p': avg_p, 'city_p': city_p,
            'cat_avg': cat_avg, 'top_dev': top_dev, 'worst_cat': worst_cat}

def _col_href(slug, depth=0):
    """컬렉션 상대경로 링크 — 사이트 전역 무확장 규칙(canonical·sitemap과 동일 표기)."""
    return f'{"../" * depth}{slug}'

def hub_card(pid, meta, h, rank, depth=1, chips=None):
    """허브 랭킹 카드 = 와이드 .hcard(§6-4) + 순위(잉크 원). chips는 대욕장 허브의 실전정보 칩('대욕장 있음'·'사우나')만 — 글줄로 한 줄 덧붙인다.
       (시설 칩 3개·지역 태그는 메타 글줄 '하카타역 도보 5분 · 3성급'으로 줄였다.)"""
    extra = f'<div class="hcard-meta">{E(" · ".join(chips[:3]))}</div>' if chips else ''
    return hotel_card(pid, meta, h, depth=depth, kind='wide', rank=(rank if rank != '–' else None), li_cls='hub-row', extra=extra)

def build_collection(col, pids, hotels_meta, H, city, monthly, monthly_cat, city_avg, other_cols):
    """컬렉션 허브 1페이지. pids=랭킹 순 소속 호텔(scored). other_cols=상호링크용 [(slug,name), ...]."""
    depth = 1                      # docs/area/x.html · docs/best/x.html → 루트까지 ../
    slug = col['slug']
    canonical = f'{BASE}/{slug}'
    stats = collection_stats(pids, hotels_meta, H, city)
    n, reviews, avg_p, city_p = stats['n'], stats['reviews'], stats['avg_p'], stats['city_p']
    worst_first = stats['worst_cat'].split(' ')[0]
    cmp_phrase = (f'{CITY["ko"]} 평균과 같고' if avg_p == city_p else
                  f'{CITY["ko"]} 평균({city_p}%)보다 {"낮고" if avg_p < city_p else "높고"}')

    # ── 1. breadcrumb + H1 + 요약 2문장 ──
    summary = (f'{CITY["ko"]} {col["name"]} 지역 호텔 {n}곳의 최근 1년 리뷰 {reviews:,}건을 분석했어요. '
               if col['kind'] == 'area' else
               f'{col["h1"].split(" — ")[0]}, 총 {n}곳의 최근 1년 리뷰 {reviews:,}건을 분석했어요. ')
    summary2 = (f'평균 실망 확률은 {avg_p}%로 {cmp_phrase}, '
                f'가장 많이 지적된 항목은 {worst_first}이에요.')
    summary_full = (col['lead'] + ' ' if col.get('lead') else '') + summary + summary2
    # 아이 동반: 맨 위 영상 + 나이별 추천·규정 표·일본어 문장(scripts/family_guide.py)
    guide = ''
    if col['kind'] == 'family':
        guide = family_guide.hub_html(family_picks(hotels_meta, H), lambda p: {
            'url': hotel_url(p, depth), 'img': img_path(p, hotels_meta[p], depth), 'name': card_name(hotels_meta[p]['title']),
            'p': pct(H[p]['p_crit']), 'price': price_card_html(hotels_meta[p])})
    hub_video = family_guide.video_card(family_guide.video_for(slug))

    # ── 2. 항목별 편차 (v3 §7-6: 회색 상자 → 섹션 22 + 행 목록. 평균 수치는 숫자 3칸·요약 문단이 이미 말하므로 중복 삭제) ──
    dev_rows = []
    for c, d in stats['top_dev']:
        word = c.split(' ')[0]
        # §13 결론 먼저: 점수 차(…점 낮아요) 대신 평균 대비 문장 (d = 컬렉션 평균 위험도 - 50). 색은 점이 맡고 글자는 잉크(§3-3)
        dev_rows.append(f'<li class="hub-dev"><i class="sdot {"is-danger" if d > 0 else "is-safe"}"></i><span class="hd-cat">{E(word)} 불만</span>'
                        f'<span class="hd-val">{E(ratio_text(50 + d))}</span></li>')
    risk_card = (f'''<div class="hub-sect hub-risk">
        <h2 class="hub-h2">항목별로 보면</h2>
        <ul class="hub-devs">{"".join(dev_rows)}</ul>
    </div>''' if dev_rows else '')

    # ── 3. 랭킹 리스트 TOP 10~15 ──
    is_all = col['kind'] in ('capsule',)     # 전부 비교 컬렉션
    ranked_p = [p for p in pids if H[p]['ranked']]          # 순위 모수 = 최근 1년 리뷰 RANK_MIN 이상
    low_p = [p for p in pids if not H[p]['ranked']]
    top = ranked_p if is_all else ranked_p[:15]
    def chips_of(p):   # 대욕장 허브: 시설 칩 대신 실전정보 칩('대욕장 있음'·'사우나'), 근거 없으면 시설 칩 '온천·사우나'
        if col['kind'] != 'bath': return None
        return _bath_chips(p) or [AMENITY_LABEL['spa_bath']]
    rank_cards = '\n'.join(hub_card(p, hotels_meta[p], H[p], i + 1, depth, chips_of(p)) for i, p in enumerate(top))
    order_word = '불만 적은 순' if col['kind'] in ('who', 'family') else '추천순'   # collection_members 정렬과 같은 말(동행·가족 = 세 항목 불만 평균 순)
    if col['kind'] in ('who', 'family'):
        rank_note = f'불만 적은 순 · 세 항목 모두 위험이 아닌 곳 · 최근 1년 리뷰 {RANK_MIN}건 이상'
    else:
        rank_note = (f'추천순 · 최근 1년 리뷰 {RANK_MIN}건 이상은 여기, 미만은 아래 따로' if is_all else
                     f'추천순 · 최근 1년 리뷰 {RANK_MIN}건 이상인 호텔만')
    search_link = f'<a class="btn-gray btn-block" href="{"../" * depth}search{("?area=" + col["area"]) if col["kind"]=="area" else ""}">{E(col["name"]) if col["kind"]=="area" else CITY["ko"]} 호텔 모두 보기</a>'
    # 블록 = (머리 HTML, 목록 HTML). 검색 버튼은 마지막 블록 끝에 한 번(SEO-CRAWL §3-2: TOP 끝 → 행 목록 끝)
    blocks = []
    if top:
        blocks.append((f'<h2 class="hub-h2">{E(col.get("rank_h2") or "추천")} TOP {len(top)}</h2>\n        <div class="hub-sub">{rank_note}</div>',
                       f'<ul class="hub-list">{rank_cards}</ul>'))
    # 회원 전체를 HTML로(SEO-CRAWL §3-2): TOP 15 다음 '나머지 N곳'(추천순 한 줄 행) → '리뷰가 적은 호텔'(행, 순위 없이)
    rest = [] if is_all else ranked_p[len(top):]
    if rest:
        blocks.append((f'<h2 class="hub-h2">나머지 {len(rest)}곳</h2>\n        <div class="hub-sub">{order_word} · 최근 1년 리뷰 {RANK_MIN}건 이상</div>',
                       f'<ol class="hrows hub-rows">{"".join(hotel_row(p, hotels_meta[p], H[p], depth) for p in rest)}</ol>'))
    if low_p:
        if is_all:   # 전부 비교 컬렉션(캡슐 5곳)은 와이드 카드 그대로
            low_list = f'<ul class="hub-list">{chr(10).join(hub_card(p, hotels_meta[p], H[p], "–", depth, chips_of(p)) for p in low_p)}</ul>'
        else:
            low_list = f'<ul class="hrows hub-rows">{"".join(hotel_row(p, hotels_meta[p], H[p], depth) for p in low_p)}</ul>'
        blocks.append((f'<h2 class="hub-h2">리뷰가 적은 호텔 {len(low_p)}곳</h2>\n        <div class="hub-sub">최근 1년 리뷰 {RANK_MIN}건 미만이라 순위 없이 보여드려요</div>',
                       low_list))
    # 분석 준비 중(동네 허브만 — 위치는 리뷰와 무관한 사실, SEO-CRAWL §8 결정 4): 링크 + '분석 준비 중'
    if col['kind'] == 'area':
        _ar = _area_by_code(col['area'])
        prep = sorted((p for p in hotels_meta if p in H and not H[p]['scored'] and _in_area(hotels_meta[p], _ar)),
                      key=lambda p: card_name(hotels_meta[p]['title']))
        if prep:
            blocks.append((f'<h2 class="hub-h2">분석 준비 중 {len(prep)}곳</h2>\n        <div class="hub-sub">최근 1년 리뷰가 {MIN_REVIEWS}건 이상 쌓이면 실망 확률을 공개해요</div>',
                           f'<ul class="hrows hub-rows">{"".join(hotel_row(p, hotels_meta[p], H[p], depth) for p in prep)}</ul>'))
    rank_block = ''.join(f'''<div class="hub-sect">
        {hd}
        {lst}
        {search_link if i == len(blocks) - 1 else ''}
    </div>''' for i, (hd, lst) in enumerate(blocks))

    # ── 4. 가격대별 베스트 (지역 컬렉션만) — v3 §7-6: 회색 띠 → 그룹 머리 18 + 캐러셀 카드 ──
    price_block = ''
    if col['kind'] == 'area':
        parts = []
        for code, label, lo, hi in PRICE_BANDS:
            band_pids = [p for p in pids if H[p]['ranked'] and hotels_meta[p].get('band') and hotels_meta[p]['band'][0] == code][:2]
            if band_pids:
                cards = '\n'.join(hotel_card(p, hotels_meta[p], H[p], depth=depth, idx=i) for i, p in enumerate(band_pids))
                parts.append(f'<div class="hub-pb-band"><div class="pb-label">{E(label)}</div>'
                             f'<div class="list hotel-slider"><ul class="swiper-wrapper">{cards}</ul></div></div>')
        if parts:
            price_block = f'''<div class="hub-sect">
                <h2 class="hub-h2">가격대별 안심 숙소</h2>
                <div class="hub-sub">가격대별 추천순 2곳 · 평일 2인 1박 기준</div>
                <div class="hub-pb">{''.join(parts)}</div>
            </div>
            <script>$(function(){{ $('.hub-pb .hotel-slider').each(function(i, el){{ new Swiper(el, {{slidesPerView: 'auto', spaceBetween: 12}}); }}); }});</script>'''

    # ── 5. 조심 구간 ──
    n_danger = sum(1 for p in pids if H[p]['badge'][0] == 'danger')
    caution_block = ''
    if n_danger:
        caution_block = f'''<div class="hub-caution">
            <div class="hc-tit"><i class="sdot is-danger"></i>이 중 위험 등급 {n_danger}곳</div>
            <div class="hc-txt">공통으로 <b>{E(worst_first)}</b> 불만이 많아요.</div>
            <a class="hc-link btn-text btn-text--sm" href="{'../' * depth}search{('?area=' + col['area']) if col['kind']=='area' else ''}">검색에서 확인하기</a>
        </div>'''

    # ── 6. FAQ (FAQPage JSON-LD) ──
    faqs = build_collection_faq(col, stats, pids, hotels_meta, H, city)
    faq_items = ''.join(
        f'<div class="hub-faq-item"><div class="hf-q">{E(q)}</div><div class="hf-a">{a}</div></div>'
        for q, a, _ in faqs)
    faq_block = f'''<div class="hub-sect">
        <h2 class="hub-h2">자주 묻는 질문</h2>
        <div class="hub-faqs">{faq_items}</div>
    </div>'''

    # ── 7. 다른 컬렉션 카드 (상호 링크) + 방법론 ──
    link_cards = ''.join(
        f'<a class="chip-go hub-xlink" href="{_col_href(s, depth)}">{E(nm)}</a>'
        for s, nm in other_cols if s != slug)
    xlink_block = f'''<div class="hub-sect">
        <h2 class="hub-h2">다른 동네·동행·테마 보기</h2>
        <div class="hub-xlinks">{link_cards}</div>
        <div class="hub-method"><span class="seg">{"실망 확률 = 심각한 문제·재방문 거부 리뷰 비율(1~2점 리뷰 반영, 최근일수록 크게)" if city.get("low_floor") else "실망 확률 = 심각한 문제·재방문 거부 리뷰의 비율(최근일수록 크게 반영)"}</span>{DSEP}<span class="seg">글 리뷰 {round(ai_reviews_total() / 10000)}만 건 AI 분석 · {CITY['data_asof']} 기준</span></div>
    </div>'''

    # ── 메타·JSON-LD ──
    og_img = hotels_meta[pids[0]].get('r2_img') if pids else None
    itemlist = {'@context': 'https://schema.org', '@type': 'ItemList', 'name': col['h1'],
                'itemListElement': [
                    {'@type': 'ListItem', 'position': i + 1, 'name': hotels_meta[p]['title'],
                     'url': hotel_abs(p)}
                    for i, p in enumerate(top)]}
    faqpage = {'@context': 'https://schema.org', '@type': 'FAQPage',
               'mainEntity': [{'@type': 'Question', 'name': q,
                               'acceptedAnswer': {'@type': 'Answer', 'text': a_plain}}
                              for q, _a, a_plain in faqs]}
    crumbs = {'@context': 'https://schema.org', '@type': 'BreadcrumbList',
              'itemListElement': [
                  {'@type': 'ListItem', 'position': 1, 'name': '캐치플로', 'item': f'{BASE}/'},
                  {'@type': 'ListItem', 'position': 2, 'name': f'{CITY["ko"]} 호텔', 'item': f'{BASE}/hotels'},
                  {'@type': 'ListItem', 'position': 3, 'name': col['name'], 'item': canonical}]}
    # <title> = 검색어 모양(SEO-GOOGLE §3-1): '후쿠오카 텐진 호텔 추천 TOP 15 · 리뷰 17,940건 분석'. h1·화면 문구는 그대로
    _kw = col['title'].split(' | ')[0].rsplit(' ', 1)[0]   # '후쿠오카 텐진 호텔' / '후쿠오카 캡슐호텔'
    if is_all and top:
        seo_title = f'{_kw} 전부 비교 {len(top)}곳 · 리뷰 {reviews:,}건 분석 | 캐치플로'
    elif top:
        seo_title = f'{_kw} 추천 TOP {len(top)} · 리뷰 {reviews:,}건 분석 | 캐치플로'
    else:
        seo_title = col['title']
    page_ld = {'@context': 'https://schema.org', '@graph': [
        {'@type': 'CollectionPage', '@id': canonical, 'url': canonical, 'name': seo_title, 'inLanguage': 'ko',
         'isPartOf': {'@id': WEBSITE_ID}, 'publisher': {'@id': ORG_ID},
         **({'dateModified': CITY['asof']} if CITY.get('asof') else {})},
        org_ld()]}
    ld = _jsonld(itemlist) + '\n' + _jsonld(faqpage) + '\n' + _jsonld(crumbs) + '\n' + _jsonld(page_ld)

    return head(seo_title, depth=depth, description=summary_full, canonical=canonical,
                og_image=og_img, extra_head=ld) + site_header(depth, back=('../' * depth or './')) + f'''
    <main id="container">
        <section id="hub">
            <nav class="hub-crumb"><a href="{'../' * depth}">캐치플로</a> › <a href="{'../' * depth}hotels">{CITY['ko']} 호텔</a> › <span>{E(col['name'])}</span></nav>
            {hub_h1_html(col['h1'])}
            <p class="hub-summary">{E(col.get('lead') or summary2)}</p>
            {hub_video}
            <div class="hub-stat-strip">
                <span class="hs-item"><b>{n}곳</b>분석 호텔</span>
                <span class="hs-item"><b>{reviews:,}건</b>분석 리뷰</span>
                <span class="hs-item"><b>{avg_p}%</b>평균 실망 확률</span>
            </div>
            {guide}
            {risk_card}
            {rank_block}
            {price_block}
            {caution_block}
            {faq_block}
            {xlink_block}
        </section>
    </main>''' + build_footer(1) + FOOT

def build_collection_faq(col, stats, pids, hotels_meta, H, city):
    """컬렉션 FAQ 3문 (§3-e). 반환 [(질문, 답변HTML, 답변plain), ...]."""
    n, reviews, avg_p, city_p = stats['n'], stats['reviews'], stats['avg_p'], stats['city_p']
    name = col['name']
    kind = col['kind']
    faqs = []

    # (1) 분석 규모
    q1 = f'{name} 호텔은 몇 곳을 분석했나요?'
    a1p = f'{CITY["ko"]} {name} 관련 호텔 {n}곳, 최근 1년 리뷰 {reviews:,}건을 분석했어요. 평균 실망 확률은 {avg_p}%예요.'
    faqs.append((q1, E(a1p), a1p))

    # (2) 컬렉션 고유 질문
    if kind == 'area':
        # 지역: ○○ vs 하카타 비교 (하카타 평균과 대조)
        other = 'hakata' if col['area'] != 'hakata' else 'tenjin'
        other_area = _area_by_code(other)
        other_ko = other_area['ko'] if other_area else '하카타'
        other_pids = [p for p in hotels_meta if p in H and H[p]['scored'] and H[p]['ranked'] and _in_area(hotels_meta[p], other_area)] if other_area else []
        other_p = pct(sum(H[p]['p_crit'] for p in other_pids) / len(other_pids)) if other_pids else None
        q2 = f'{name} vs {other_ko}, 어디에 잡을까요?'
        if other_p is not None:
            cmp_w = '더 낮아' if avg_p < other_p else ('더 높아' if avg_p > other_p else '비슷해')
            a2p = (f'{name} 평균 실망 확률은 {avg_p}%, {other_ko}{josa_eun(other_ko)} {other_p}%예요. '
                   + ('두 지역이 비슷한 수준이에요.' if avg_p == other_p else
                      f'{name}{josa_iga(name)} {cmp_w} {"안심할 만해요" if avg_p < other_p else "조금 더 주의가 필요해요"}.')
                   + ' 역·번화가 접근성도 함께 보고 고르세요.')
        else:
            a2p = f'{name} 평균 실망 확률은 {avg_p}%예요. 호텔마다 차이가 크니 상세 페이지도 함께 확인하세요.'
        faqs.append((q2, E(a2p), a2p))
    elif kind == 'who':
        g = _who_group(col['who'])
        names = [SUB_PHRASE[s] for s in g[2]]
        rare = [SUB_PHRASE[s] for s in g[2] if s in RARE_SUBS]
        q2 = f'{name}{"" if name.endswith("여행") else " 여행"}이면 호텔에서 뭘 봐야 하나요?'
        a2p = (f'{", ".join(names)} 불만이 적은지가 특히 중요해요. 이 페이지는 세 항목이 모두 위험 등급이 아닌 곳만, 불만이 적은 순으로 보여드려요.'
               + (f' {", ".join(rare)}{josa_eun(rare[-1])} 드물지만 치명적이라 최근 1년 심각 리뷰가 한 건이라도 있으면 뺐어요.' if rare else ''))
        faqs.append((q2, E(a2p), a2p))
    elif kind == 'bath':
        q2 = f'{CITY["ko"]}에 대욕장·온천 있는 호텔은 몇 곳인가요?'
        a2p = (f'시설 정보나 투숙객 리뷰에서 대욕장·온천·사우나가 확인된 곳은 {n}곳이에요. '
               '리뷰에 \'대욕장 없음\'으로 언급된 호텔은 뺐어요. 이용 시간·요금은 상세 페이지 실전정보에서 확인하세요.')
        faqs.append((q2, E(a2p), a2p))
    elif kind == 'capsule':
        typ = '캡슐호텔'
        q2 = f'{CITY["ko"]}에 {typ}은 총 몇 곳인가요?'
        _nlow = sum(1 for p in pids if not H[p]['ranked'])
        a2p = (f'캐치플로가 분석한 {CITY["ko"]} {typ}은 총 {n}곳이에요. 이 페이지에서 실망 확률 순으로 비교할 수 있어요'
               + (f' (최근 1년 리뷰 {RANK_MIN}건 미만 {_nlow}곳은 순위 없이 참고용).' if _nlow else '.'))
        faqs.append((q2, E(a2p), a2p))
    elif kind == 'value':
        # 질문이 '10만원 미만 + 실망 확률 최저'이므로 그 조건 그대로: 순위 모수(ranked) 안, 가격대 b1(평일 10만원 미만), p_crit 최소.
        # (예전: 추천순 1위를 b1·b2(20만원 미만) 통틀어 골라 '평일 약 15만원' 호텔이 답으로 나갔다)
        _b1 = [p for p in pids if H[p]['ranked'] and (hotels_meta[p].get('band') or ('',))[0] == 'b1']
        best_pid = min(_b1, key=lambda p: H[p]['p_crit']) if _b1 else None
        q2 = '10만원 미만에서 실망 확률이 가장 낮은 곳은 어디예요?'
        if best_pid:
            _bn = hotels_meta[best_pid]['title']
            a2p = f'현재 기준 {E(_bn)}{josa_iga(_bn)} 실망 확률 {pct(H[best_pid]["p_crit"])}%로 가장 낮아요. 가격은 2인 1박 평일 기준이라 주말·성수기엔 더 비싸요.'
            faqs.append((q2, f'현재 기준 <b>{E(_bn)}</b>{josa_iga(_bn)} 실망 확률 {pct(H[best_pid]["p_crit"])}%로 가장 낮아요. 가격은 2인 1박 평일 기준이라 주말·성수기엔 더 비싸요.', a2p))
        else:
            a2p = '가격대별 실망 확률이 가장 낮은 곳을 위 랭킹에서 확인하세요.'
            faqs.append((q2, E(a2p), a2p))
    elif kind == 'family':
        faqs.extend(family_guide.faqs())   # 아이 요금·인원 초과·침대 폭 (scripts/family_picks.json)
        q2 = '가족여행 호텔은 뭘 봐야 하나요?'
        a2p = ('아이 나이로 같이 잘 수 있는지와 요금을 먼저 보고, 그다음 침대 폭을 보세요. 리뷰에서는 방음(옆방·복도 소음), 청결(머리카락·벌레·곰팡이), 위치(밤길·동네 분위기)가 중요해요. '
               '이 페이지의 TOP 목록은 세 항목이 모두 위험 등급이 아닌 곳만, 불만이 적은 순으로 보여드려요.')
        faqs.append((q2, E(a2p), a2p))
    elif kind == 'luxury':
        # 비싼 호텔이 실망확률도 낮은가 — 럭셔리 평균 vs 도시평균
        q2 = '비싼 호텔은 실망 확률도 낮나요?'
        rel = '보다 낮은 편이에요' if avg_p < city_p else ('보다 오히려 높은 편이에요' if avg_p > city_p else '과 비슷해요')
        a2p = f'4·5성급 {n}곳의 평균 실망 확률은 {avg_p}%로 {CITY["ko"]} 평균({city_p}%){rel}. 등급이 높아도 호텔마다 차이가 크니 상세 페이지를 꼭 확인하세요.'
        faqs.append((q2, E(a2p), a2p))

    # (3) 데이터 기준일
    q3 = '데이터는 언제 기준인가요?'
    a3p = f'리뷰 데이터는 매주 갱신해요. 이 페이지는 {CITY["data_asof"]} 기준이에요.'
    faqs.append((q3, E(a3p), a3p))
    return faqs

# ───────────────────────── about (LEGAL-SOFTEN §2-c) ─────────────────────────
def build_about(hotels_meta, H, city):
    """서비스 소개·방법론·한계·정정창구·제휴고지. E-E-A-T 겸용. sitemap priority 0.5."""
    n_live = sum(1 for p in hotels_meta if p in H)
    try:
        _total = sum(r['n'] for r in json.load(open(os.path.join(SRC, 'agg_denom.json'), encoding='utf-8')))
        reviews_txt = f'{_total:,}건'
    except Exception:
        reviews_txt = '수만 건'
    asof = CITY['data_asof']
    avg_pct = pct(city['crit'])
    desc = (f'{CITY["ko"]} 호텔 {n_live}곳의 공개 리뷰를 AI로 분석해 실망 확률을 계산하는 방법과 '
            '데이터 출처·한계, 정정 창구를 안내해요.')

    def sect(title, body):
        return (f'<div class="sect about-sect"><div class="head"><h2 class="title">{E(title)}</h2></div>'
                f'<div class="about-body">{body}</div></div>')

    s1 = sect('어떤 서비스인가요',
        f'{CITY["ko"]} 호텔 {n_live}곳의 공개 리뷰 {reviews_txt} 중 글 리뷰 {ai_reviews_total():,}건을 AI로 분석해요. '
        + ('심각한 문제를 겪었거나 다시 안 가겠다고 한 리뷰, 1~2점 리뷰로 낸 비율을 <b>실망 확률</b>로 보여드려요. ' if city.get('low_floor') else
           '심각한 문제를 겪었거나 다시 안 가겠다고 한 리뷰의 비율을 <b>실망 확률</b>로 보여드려요. ')
        + '별점에 묻힌 치명적인 단점을 예약 전에 확인하세요.')
    # 단계 숫자는 data(city['star_p']·['star_e'])에서 — 하드코딩하면 매주 틀린다(2026-10-26 SCORE-LOWSTAR §4-7: 4점 '2건쯤'은 실제 1.1%였음)
    _sp = lambda s: round((city.get('star_p') or {}).get(s, 0) * 100)
    _se = lambda s: round((city.get('star_e') or {}).get(s, 0) * 100)
    _how = [('최근 1년 리뷰를 모아요', '구글·트립닷컴 등에 올라온 글 리뷰와 별점만 남긴 리뷰 전부예요'),
            ('글 리뷰에서 <b>실망 리뷰</b>를 골라요', '심각한 문제(벌레·파손·안전 위협 등)를 겪었거나, 불만과 함께 다시 안 가겠다고 한 리뷰만이에요. 가벼운 불평은 세지 않아요')]
    if city.get('low_floor'):
        _how += [('1~2점 리뷰는 글에 큰 불만이 없어도 넣어요',
                  f'1~2점을 줬다면 실망했을 가능성이 높아서, 같은 별점 리뷰가 실망한 비율만큼 세요 (1점은 100건 중 {_sp(1)}건, 2점은 {_sp(2)}건)'),
                 ('별점만 남긴 리뷰도 넣어요', f'글을 남겼다면 셌을 만큼으로 추정해요 (1점은 100건 중 {_se(1)}건, 4점은 {_se(4)}건쯤, 5점은 거의 0)')]
    else:
        _how += [('별점만 남긴 리뷰도 넣어요', f'같은 별점 리뷰가 실망한 비율로 추정해요 (1점은 100건 중 {_se(1)}건, 4점은 {_se(4)}건쯤, 5점은 거의 0)')]
    _how += [('최근 리뷰를 더 크게 봐요', '6개월 지나면 절반, 1년 넘으면 안 세요'),
             (f'{CITY["ko"]} 평균 쪽으로 조금 당겨요', '리뷰가 적은 호텔이 몇 건에 크게 흔들리지 않게요'),
             ('100명 중 몇 명꼴인지 보여드려요', '그래서 5%면 100명 중 5명꼴이에요')]
    _def = ('심하게 데였거나 다시 안 가겠다고 한 리뷰, 1~2점 리뷰로 낸 비율이에요' if city.get('low_floor') else
            '그중 심하게 데였거나 다시 안 가겠다고 한 리뷰만 세요')
    s2 = sect('실망 확률은 이렇게 계산해요',
        f'<div class="steps-lead">리뷰 수백 건이 숫자 하나가 되기까지 {len(_how)}단계</div>'
        '<ol class="steps-list">' + ''.join(f'<li><span class="steps-badge">{i}</span><div class="steps-t"><b>{t}</b><span>{s}</span></div></li>' for i, (t, s) in enumerate(_how, 1)) + '</ol>'
        '<div class="steps-q"><b>항목별 점수와는 뭐가 다른가요?</b><span>항목별 점수(청결·냄새·소음·객실·직원·위치)는 불만이 한 번이라도 적힌 리뷰의 비율이에요. '
        f'실망 확률은 {_def}. 그래서 불평은 많아도 떠나지는 않는 호텔은 항목 점수는 나빠도 실망 확률은 평균 근처일 수 있어요</span></div>'
        '<ul class="about-list">'
        f'<li>최근 1년 리뷰(별점만 남긴 리뷰 포함)가 {MIN_REVIEWS}건 미만이면 신뢰도가 낮아 확률을 공개하지 않아요</li>'
        f'<li>최근 1년 리뷰가 {RANK_MIN}건 미만이면 \'리뷰 적음\'으로 표시하고 순위·추천에서 빼요. 위험 신호가 뚜렷하면 위험으로 알려드려요</li>'
        '<li>순위는 정밀한 백분위 대신 \'상위 25% 이내\'처럼 넉넉한 구간으로, 80% 이상 확실할 때만 보여드려요</li>'
        '<li>배지(양호·주의·위험)는 경계를 충분히 넘었을 때만 바꿔서, 매주 오르내리지 않아요</li>'
        '</ul>')
    s2b = sect('항목별 불만은 이렇게 비교해요',
        '<ul class="about-list">'
        '<li>청결·냄새·소음·객실·직원·위치 6개 항목마다 불만의 양과 심각도를 따져요</li>'
        f'<li>{CITY["ko"]} 평균을 50, 평균의 3배 이상을 100으로 두고 \'적은 편\'·\'많은 편\'처럼 말로 보여드려요</li>'
        '<li>불만 리뷰가 5건 미만인 항목에는 위험 등급을 붙이지 않아요</li>'
        '<li>벌레, 곰팡이, 밤길·동네 분위기, 보안·안전사고처럼 드물지만 치명적인 문제는 리뷰 건수로 보여드려요</li>'
        '</ul>')
    s3 = sect('데이터 출처와 한계',
        '<ul class="about-list">'
        '<li>구글 지도 등 공개 플랫폼의 실제 투숙객 리뷰를 써요</li>'
        f'<li>매주 갱신해요. 지금은 {asof} 기준({CITY["ko"]} 평균 실망 확률 {avg_pct}%)이에요</li>'
        '<li><b>AI 분석은 통계적 의견이라 오류가 있을 수 있고, 실제 이용 경험과 다를 수 있어요</b></li>'
        '<li>예약의 유일한 근거로 삼지 말고, 리뷰 원문도 함께 확인하세요</li>'
        '</ul>')
    s4 = sect('정정·이의제기',
        f'사실 오류나 이의가 있으면 <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>로 알려 주세요. 확인 후 바로 반영해요.')
    s5 = sect('제휴 고지',
        '일부 예약 링크는 제휴 링크라서, 예약하면 캐치플로가 수수료를 받을 수 있어요. '
        '수수료는 분석 결과와 추천 순서에 영향을 주지 않아요.')

    about_ld = _jsonld({'@context': 'https://schema.org', '@graph': [
        {'@type': 'AboutPage', '@id': f'{BASE}/about', 'url': f'{BASE}/about', 'name': '캐치플로 소개 — 실망 확률은 이렇게 계산해요',
         'inLanguage': 'ko', 'isPartOf': {'@id': WEBSITE_ID}, 'about': {'@id': ORG_ID}, 'publisher': {'@id': ORG_ID},
         **({'dateModified': CITY['asof']} if CITY.get('asof') else {})},
        org_ld()]})   # E-E-A-T: 운영 주체·갱신일(SEO-GOOGLE §3-4)
    return head('캐치플로 소개 — 실망 확률은 이렇게 계산해요', depth=0,
                description=desc, canonical=f'{BASE}/about', extra_head=about_ld) + site_header(0, back='./') + f'''
    <main id="container">
        <section id="about">
            <h1 class="about-h1">캐치플로 소개</h1>
            <p class="about-lead"><span class="seg">투숙객 리뷰를 AI로 분석해,</span> <span class="seg">예약 전에 알아야 할 위험을 알려드려요.</span></p>
            {s1}{s2}{s2b}{s3}{s4}{s5}
        </section>
    </main>''' + build_footer(0) + FOOT

# ───────────────────────── privacy (개인정보 처리방침 · 2026-10-22, 구글 OAuth 동의 화면·YouTube API 심사용) ─────────────────────────
PRIVACY_DATE = '2026년 11월 11일'

def build_privacy():
    """개인정보 처리방침 — about 과 같은 문서 리듬(.about-* 부품, #privacy 셀렉터). sitemap 제외(check_links 정적 5 유지)·색인은 허용.
       마지막 절은 구글 API 서비스 이용 고지(한글 + 영문) — OAuth 동의 화면의 '개인정보처리방침 링크'와 YouTube API 규정 심사가 이 주소를 본다."""
    desc = '캐치플로가 받는 정보(피드백·분석 요청·접속 기록), 쓰는 도구(Google Analytics·Microsoft Clarity·Meta 픽셀·Supabase·Cloudflare), 보관 기간과 삭제 요청 방법을 안내해요.'

    def sect(title, body, en=False):
        lang = ' lang="en"' if en else ''
        return (f'<div class="sect about-sect"{lang}><div class="head"><h2 class="title">{E(title)}</h2></div>'
                f'<div class="about-body">{body}</div></div>')

    mail = f'<a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>'
    s1 = sect('누가 운영하나요',
        f'캐치플로(catchflaw.com)는 개인이 운영하는 호텔 리뷰 분석 서비스예요. 로그인이나 회원 가입이 없어요. '
        f'개인정보에 관한 문의·요청은 {mail}로 보내 주세요. 개인정보 보호 책임자도 운영자 본인이에요.')
    s2 = sect('어떤 정보를 받나요',
        '<ul class="about-list">'
        '<li><b>직접 적어 주시는 것</b> — 상세 페이지 피드백 창의 의견 글과 휴대폰 번호(선택), 검색에서 못 찾은 호텔의 <b>분석 요청</b>에 적은 호텔 이름. '
        '보내신 뒤에는 운영자만 열람해요.</li>'
        '<li><b>자동으로 남는 것</b> — 방문한 페이지, 누른 곳, 스크롤, 기기·브라우저 종류, 대략적인 지역, 접속 시각. '
        'Google Analytics·Microsoft Clarity·Meta 픽셀이 쿠키와 비슷한 식별자로 모으고, Cloudflare가 보안을 위해 접속 기록(IP 주소 포함)을 짧게 남겨요. '
        '이름이나 연락처 같은 개인을 알아보는 정보는 여기에 넣지 않아요.</li>'
        '<li><b>내 기기에만 저장되는 것</b> — 최근 본 호텔, 비교함, 신고·피드백 중복을 막는 무작위 식별자, 글꼴 캐시. '
        '브라우저 저장소(localStorage)에만 있고 서버로 보내지 않아요. 브라우저 데이터를 지우면 함께 지워져요.</li>'
        '</ul>')
    s3 = sect('왜 쓰나요',
        '<ul class="about-list">'
        '<li>피드백에 답하고 서비스를 고치려고(휴대폰 번호는 답변이 필요할 때만 써요)</li>'
        '<li>분석 요청한 호텔을 심사해 사이트에 추가하려고</li>'
        '<li>어떤 화면이 어렵거나 느린지 알아 개선하려고(통계·사용성 기록)</li>'
        '<li>공격과 오남용을 막으려고(접속 기록)</li>'
        '<li>인스타그램·페이스북에 낸 캐치플로 광고가 효과가 있었는지 재고, 광고를 보여 줄 대상을 정하려고(Meta 픽셀)</li>'
        '</ul>'
        '그 밖의 목적으로 쓰지 않고, 누구에게도 팔지 않아요.')
    s4 = sect('어디에 맡기나요',
        '아래 서비스가 캐치플로를 대신해 정보를 저장하거나 처리해요. 모두 해외(미국 등) 서버라, 정보가 국외로 옮겨져요.'
        '<ul class="about-list">'
        '<li><b>Supabase</b> — 피드백·분석 요청 저장</li>'
        '<li><b>Google Analytics</b> — 방문 통계</li>'
        '<li><b>Microsoft Clarity</b> — 화면 사용 기록(누른 곳·스크롤), 입력한 글자는 가려져요</li>'
        '<li><b>Meta 픽셀</b>(인스타그램·페이스북을 운영하는 Meta) — 광고 성과 측정. 방문한 페이지와 호텔 상세를 본 것, 검색한 것, 가격 버튼을 누른 것을 보내요. '
        '검색어·이름·연락처·입력한 글자는 보내지 않아요</li>'
        '<li><b>Cloudflare</b> — 사이트 전송·보안, 호텔 사진 저장</li>'
        '</ul>'
        '예약·지도 버튼을 눌러 구글, 트립닷컴 등 바깥 사이트로 가면 그곳의 정책이 적용돼요. '
        '일부 예약 링크는 제휴 링크라 예약하면 캐치플로가 수수료를 받을 수 있지만, 그 과정에서 캐치플로가 받는 개인정보는 없어요.')
    s5 = sect('얼마나 보관하나요',
        '<ul class="about-list">'
        '<li>피드백·분석 요청: 처리가 끝난 뒤 1년 안에 지워요. 휴대폰 번호는 답변을 마치면 바로 지워요</li>'
        '<li>방문 통계·사용 기록: 각 도구의 기본 기간(Google Analytics 14개월, Microsoft Clarity 최대 13개월, Meta 픽셀은 Meta가 정한 기간)</li>'
        '<li>접속 기록: Cloudflare의 보안 로그 기본 기간</li>'
        '</ul>')
    s6 = sect('통계·사용 기록을 끄려면',
        '브라우저 설정에서 쿠키와 사이트 데이터를 막거나, 방문 뒤 지우면 돼요. '
        'Google Analytics는 <a href="https://tools.google.com/dlpage/gaoptout" rel="noopener">구글 차단 부가기능</a>으로도 끌 수 있어요. '
        'Meta 픽셀 기록이 광고에 쓰이는 것은 인스타그램·페이스북 계정의 광고 설정에서 끌 수 있어요'
        '(<a href="https://www.facebook.com/privacy/policy/" rel="noopener">Meta 개인정보처리방침</a>). '
        '끄더라도 캐치플로는 그대로 쓸 수 있어요.')
    s7 = sect('내 정보에 대한 권리',
        f'보낸 피드백·분석 요청을 보여 달라거나 고쳐 달라거나 지워 달라고 {mail}로 요청하면, 확인 뒤 10일 안에 처리하고 알려드려요. '
        '브라우저에만 저장된 정보는 브라우저에서 직접 지울 수 있어요.')
    s8 = sect('만 14세 미만',
        '캐치플로는 만 14세 미만을 대상으로 하지 않고, 나이를 묻지 않아요. 만 14세 미만의 정보를 받았다고 알게 되면 바로 지워요.')
    s9 = sect('구글·유튜브 API 이용 고지',
        '캐치플로 운영자는 자체 제작 영상을 <b>캐치플로 유튜브 채널</b>에 올리는 내부 도구(캐치플로 콘텐츠 업로더)에 YouTube Data API를 써요. '
        '이 도구는 운영자 본인만 쓰고, 운영자 채널 외의 구글 계정이나 시청자 정보에는 접근하지 않아요. '
        '영상 기획을 위해 YouTube Analytics API로 <b>캐치플로 채널 영상의 집계 실적</b>(조회·시청 시간·평균 시청 시간·구독 증가)만 읽고, 개별 시청자 정보는 받지 않아요. '
        '접근 권한(OAuth 토큰)·올린 영상의 ID·집계 실적은 운영자 컴퓨터에만 저장되고 누구에게도 공유하지 않아요. '
        '권한은 <a href="https://myaccount.google.com/permissions" rel="noopener">구글 계정 보안 설정</a>에서 언제든 취소할 수 있어요. '
        '이 도구는 <a href="https://www.youtube.com/t/terms" rel="noopener">YouTube 서비스 약관</a>과 '
        '<a href="https://policies.google.com/privacy" rel="noopener">Google 개인정보처리방침</a>을 따르고, '
        '구글 API에서 받은 정보의 사용은 제한적 사용 요건을 포함한 Google API 서비스 사용자 데이터 정책을 지켜요.')
    s9e = sect('Google API Services disclosure (English)',
        'CatchFlaw (catchflaw.com) is a hotel-review analysis website operated by an individual. It has no sign-in and no user accounts. '
        'The operator uses an internal tool, <b>CatchFlaw Content Uploader</b>, which uses the YouTube Data API v3 to upload videos and manage their '
        'titles, descriptions, thumbnails, playlists, captions and comments on the operator\'s own YouTube channel (youtube.com/@캐치플로). '
        '<ul class="about-list">'
        '<li><b>Who uses it:</b> only the operator. The tool has no end users and never accesses any other person\'s Google account or YouTube data, '
        'and it does not collect, store or share any information about viewers.</li>'
        '<li><b>Data accessed:</b> the operator\'s channel details and the videos the tool uploads, and aggregate performance reports of the operator\'s '
        'own channel and videos (views, watch time, average view duration, subscribers gained) via the YouTube Analytics API (yt-analytics.readonly), '
        'used only to plan future videos. No individual viewer data is accessed.</li>'
        '<li><b>Data stored:</b> OAuth tokens, upload records (video IDs, titles, scheduled times) and aggregate channel performance numbers in local files on the operator\'s own computer. '
        'Nothing is stored on a server.</li>'
        '<li><b>Data shared:</b> none. Google user data is never sold, used for advertising, or transferred to third parties.</li>'
        '<li><b>Retention and revocation:</b> tokens are kept until the operator revokes access at '
        '<a href="https://myaccount.google.com/permissions" rel="noopener">myaccount.google.com/permissions</a>; local files can be deleted at any time.</li>'
        '</ul>'
        'CatchFlaw\'s use and transfer of information received from Google APIs adheres to the '
        '<a href="https://developers.google.com/terms/api-services-user-data-policy" rel="noopener">Google API Services User Data Policy</a>, '
        'including the Limited Use requirements. By using YouTube API Services, the tool is bound by the '
        '<a href="https://www.youtube.com/t/terms" rel="noopener">YouTube Terms of Service</a> and the '
        '<a href="https://policies.google.com/privacy" rel="noopener">Google Privacy Policy</a>. '
        f'Contact: <a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a>.', en=True)
    s10 = sect('바뀌면',
        f'내용이 바뀌면 이 페이지에서 알리고 시행일을 고쳐요. 이 방침은 {PRIVACY_DATE}부터 적용돼요.')

    return head('개인정보 처리방침 | 캐치플로', depth=0,
                description=desc, canonical=f'{BASE}/privacy') + site_header(0, back='./') + f'''
    <main id="container">
        <section id="privacy">
            <h1 class="about-h1">개인정보 처리방침</h1>
            <p class="about-lead"><span class="seg">캐치플로가 어떤 정보를 받고 어떻게 다루는지 알려드려요.</span> <span class="seg">시행일 {PRIVACY_DATE}</span></p>
            {s1}{s2}{s3}{s4}{s5}{s6}{s7}{s8}{s9}{s9e}{s10}
        </section>
    </main>''' + build_footer(0) + FOOT

# ───────────────────────── 전체 호텔 목록 /hotels (SEO-CRAWL-DESIGN §3-3) ─────────────────────────
def build_hotels_list(hotels_meta, H):
    """사이트에 나오는 호텔 전부를 한 페이지에 서버 렌더 링크로 — 크롤러가 모든 상세로 가는 길(홈·허브에서 안 닿던 107곳 포함).
       동네별 섹션(AREAS 순서 + '그 외', 빈 묶음 생략) → 안 순서 = 추천순(순위 모수) → 리뷰 적음(실망 확률 낮은 순) → 분석 준비 중(이름순).
       행 = hotel_row(허브와 같은 부품). JSON-LD ItemList는 넣지 않는다(§8 결정 5 — 상세 Hotel 마크업으로 충분, 평점 정책 가드)."""
    live = [p for p in hotels_meta if p in H]
    n_live = len(live)
    asof = CITY.get('asof')
    asof_txt = f'{int(str(asof)[:4])}년 {md_ko(asof)}' if asof else CITY['data_asof']
    groups = [(a['ko'].split('·')[0], a['ko'], a['code']) for a in AREAS] + [('', '그 외', None)]   # (area_tag 값, 섹션 제목, 허브 code)
    def order(p):
        h = H[p]
        if h['scored'] and h['ranked']: return (0, -REC.get(p, 0.0), h['p_crit'])
        if h['scored']: return (1, h['p_crit'], 0)
        return (2, 0, 0)
    sects = []
    for tag, title, code in groups:
        pids = sorted((p for p in live if area_tag(hotels_meta[p]) == tag),
                      key=lambda p: (order(p), card_name(hotels_meta[p]['title'])))
        if not pids: continue
        rows = ''.join(hotel_row(p, hotels_meta[p], H[p], 0) for p in pids)
        hub = (f'<a class="btn-text btn-text--sm" href="./area/{code}" data-ga="list_hub">추천 TOP 보기</a>'
               if code and f'area/{code}' in COL_BY_SLUG else '')   # 목록 → 허브 내부 링크(SEO-GOOGLE §3-3)
        sects.append(f'''<section class="hl-sect" aria-labelledby="hl-{len(sects)}">
                <div class="hl-head"><h2 class="hl-h2" id="hl-{len(sects)}">{E(title)} {len(pids)}곳</h2>{hub}</div>
                <ul class="hrows">{rows}</ul>
            </section>''')
    desc = (f'{CITY["ko"]} 호텔 {n_live}곳의 실망 확률·등급·평일 가격을 한 페이지에서 볼 수 있어요. '
            f'{asof_txt} 기준이고 매주 갱신해요.')
    return head(f'{CITY["ko"]} 호텔 전체 목록 {n_live}곳 · 실망 확률·가격 한눈에 | 캐치플로', depth=0, description=desc,
                canonical=f'{BASE}/hotels') + site_header(0, back='./') + f'''
    <main id="container">
        <section id="hlist">
            <h1 class="page-title">{CITY["ko"]} 호텔 전체 목록</h1>
            <p class="hl-lead">{n_live}곳의 최근 1년 리뷰를 분석해 실망 확률을 매겼어요. {asof_txt} 기준이고 매주 갱신해요. 동네마다 추천순이고, 리뷰가 적은 호텔과 분석 준비 중인 호텔은 뒤에 있어요. 산출 방법은 <a href="./about">소개·산출 방법</a>에 있어요.</p>
            {family_guide.video_card(family_guide.video_for('hotels'), ga='list_video')}{''.join(sects)}
            <a class="btn-gray btn-block" href="./search">조건으로 걸러 보기</a>
        </section>
    </main>''' + build_footer(0) + FOOT

# ───────────────────────── main ─────────────────────────
def city_averages(monthly, monthly_cat):
    """빌드타임 도시(후쿠오카) 평균 시리즈 (TREND-V2 §2-a). 전 호텔 monthly 합산 기준
    — rec_excluded 호텔이 hotels_meta에서 빠져도 monthly.json엔 있으므로 도시 평균은 전 호텔 유지.
    반환: (city_n{ym:n}, city_avg{ym:pct}, city_cat_avg{(ym,cat):pct}). 분모는 city_n[ym]."""
    city_n = defaultdict(int)      # {ym: Σ n}
    city_risk = defaultdict(int)   # {ym: Σ (n_crit+n_warn)}  전체 차트용
    for pid, mdata in monthly.items():
        for ym, (n, nc, nw) in mdata.items():
            city_n[ym] += n
            city_risk[ym] += nc + nw
    city_cat_risk = defaultdict(int)  # {(ym,cat): Σ (n_crit+n_warn)}
    for pid, mcdata in monthly_cat.items():
        for (ym, cat), (nc, nw) in mcdata.items():
            city_cat_risk[(ym, cat)] += nc + nw
    city_avg = {ym: round(city_risk[ym] / city_n[ym] * 100, 1) if city_n[ym] else 0.0 for ym in city_n}
    city_cat_avg = {k: round(city_cat_risk[k] / city_n[k[0]] * 100, 1) if city_n.get(k[0]) else 0.0
                    for k in city_cat_risk}
    return city_n, city_avg, city_cat_avg


REDIRECTS = [('/best/pool', '/best/luxury'), ('/best/pool.html', '/best/luxury'),
             ('/hotel/*', '/hotels')]   # 옛 사이트 상세 주소(/hotel/{uuid}, 페이스북에 남은 링크 — 2026-11-07 GA에서 404 확인) → 전체 목록

ROBOTS_TXT = f'''User-agent: *
Allow: /
Disallow: /admin/
Disallow: /compare

Sitemap: {BASE}/sitemap.xml
'''

# ───────────────────────── 관리자 페이지 /admin/ (ADMIN-DESIGN, 2026-11-05) ─────────────────────────
# 로그인은 Cloudflare Access(코드 없음). 빌드가 정적 껍데기 + site.json(빌드 시점 사실)을 쓰고, VM 집계(admin.json)는
# Pages Function /admin/api/data(functions/admin/api/data.js)가 R2 비공개 버킷에서 내준다. 화면은 js/admin.js가 그린다.
# GA4·Clarity 태그를 싣지 않는다(운영자 방문이 지표에 섞이지 않게). noindex·robots Disallow·사이트맵 제외.
CHANGES_FILE = os.path.join(ROOT, 'scripts', 'changes.json')   # 배포 기록 정본(배포하는 세션이 1건씩 추가, §4-2)

def _git(*args):
    import subprocess
    try:
        return subprocess.run(['git', *args], cwd=ROOT, capture_output=True, text=True, encoding='utf-8', timeout=15).stdout.strip()
    except Exception:
        return ''

def admin_site_json(hotels_meta, H, written):
    """docs/admin/site.json — 호텔 수·상세 수·제휴 링크 수·asof·빌드 시각·커밋·최근 커밋 5건·changes.json 사본 + pid→[이름, 슬러그, 제휴, 점수 노출, 상태]."""
    from datetime import datetime as _dt, timezone as _tz
    try:
        ch = json.load(open(CHANGES_FILE, encoding='utf-8'))
    except FileNotFoundError:
        ch = {}
    st = Counter(m.get('status') or 'active' for m in hotels_meta.values())
    deploys = []
    for line in _git('log', '-5', '--format=%h%x1f%cI%x1f%s').splitlines():
        h, d, s = (line.split('\x1f') + ['', ''])[:3]
        deploys.append({'commit': h, 'date': d, 'subject': s[:120]})
    ws = set(written)
    return {
        'built_at': _dt.now(_tz(timedelta(hours=9))).isoformat(timespec='seconds'),
        'build': BUILD, 'commit': _git('rev-parse', '--short=8', 'HEAD'), 'asof': CITY['asof'],
        'city_crit': round(CITY['crit'], 4),
        'counts': {'site_hotels': len(hotels_meta), 'active': st.get('active', 0), 'watch': st.get('watch', 0),
                   'detail': len(written), 'scored': sum(1 for p in written if H[p]['scored']),
                   'affiliate': len(AFFIL), 'affiliate_detail': sum(1 for p in AFFIL if p in ws)},
        'hotels': {p: [card_name(hotels_meta[p]['title']), SLUG[p], 1 if p in AFFIL else 0, 1 if H[p]['scored'] else 0,
                       hotels_meta[p].get('status') or 'active'] for p in written},
        'deploys': deploys,
        'changes': ch.get('changes', []), 'pending': ch.get('pending', []),
    }

def build_admin():
    """/admin/ 정적 껍데기 — 탭 5개(현황·UX 지표·구글 검색·변경 전후·운영), 내용은 js/admin.js가 site.json + /admin/api/data로 그린다.
       head()를 쓰지 않는다: GA4·Clarity·jQuery 없이 site.css + chart.js(상세와 같은 CDN 버전) + admin.js만."""
    tabs = [('home', '현황'), ('ux', 'UX 지표'), ('gsc', '구글 검색'), ('chg', '변경 전후'), ('ops', '운영')]   # 구글 검색 = 서치 콘솔(2026-11-05)
    tab_btns = ''.join(
        f'<button type="button" role="tab" id="ad-t-{k}" aria-controls="ad-{k}" aria-selected="{"true" if i == 0 else "false"}"'
        f'{" class=\"is-on\"" if i == 0 else ""} data-tab="{k}">{t}</button>' for i, (k, t) in enumerate(tabs))
    panes = ''.join(f'<section class="ad-pane" id="ad-{k}" role="tabpanel" aria-labelledby="ad-t-{k}"{"" if i == 0 else " hidden"}></section>'
                    for i, (k, _) in enumerate(tabs))
    return f'''<!doctype html>
<html lang="ko">
<head>
    <meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1.0,minimum-scale=1.0">
    <title>관리자 | 캐치플로</title>
    <meta name="robots" content="noindex,nofollow">
    <link rel="icon" type="image/svg+xml" href="/img/favicon.svg">
    {font_loader('/')}
    <link rel="stylesheet" href="/css/site.css?v={V("css/site.css")}">
    <link rel="stylesheet" href="/css/pc.css?v={V("css/pc.css")}" media="(min-width:770px)">
    <script defer src="https://cdn.jsdelivr.net/npm/chart.js@4.4.1/dist/chart.umd.min.js"></script>
    <script defer src="/js/admin.js?v={V("js/admin.js")}"></script>
</head>
<body class="is-admin">
<div id="wrapper">
    {site_header(1, back='../', search=False, menu=False)}
    <main id="container"><div id="admin">
        <h1 class="page-title">관리자</h1>
        <p class="ad-made" id="ad-made">불러오는 중이에요</p>
        <div class="tabs-u ad-tabs" role="tablist" aria-label="관리자 화면">{tab_btns}</div>
        {panes}
        <noscript><p class="ad-note">이 화면은 자바스크립트가 필요해요.</p></noscript>
    </div></main>
</div>
</body>
</html>'''

# ── 속도 최적화(2026-10-20): CSS 번들 · 캐시 헤더 ──
CSS_ORDER = ['tokens.css', 'common.css', 'layout.css', 'swiper.css', 'uplift.css', 'mvp.css', 'ds.css']   # = CLAUDE.md 로드 순서. pc.css는 head()가 media=(min-width:770px) 링크로 따로(모바일에서 비차단, 2026-10-20). 글꼴(vendor/pretendard.css)은 docs/css/fonts.css로 따로 — font_loader() 참고(2026-10-21)

def build_css_bundle():
    """css/ 원본을 로드 순서대로 이어 붙인 docs/css/site.css — 렌더 차단 요청 9개(교차 출처 1 포함) → 같은 출처 1개.
       원본·순서·규칙은 손대지 않고 주석과 @charset만 뺀다(상대 url(../img/…)은 docs/css/ 안이라 그대로 유효)."""
    parts = []
    for name in CSS_ORDER:
        s = open(os.path.join(ROOT, 'css', name), encoding='utf-8').read()
        s = re.sub(r'@charset\s+"[^"]*";', '', s)
        s = re.sub(r'/\*.*?\*/', '', s, flags=re.S)
        s = re.sub(r'\n[ \t]*\n+', '\n', s).strip()
        s = re.sub(r'url\((["\']?)(\.\./img/[^"\')?]+)\1\)', lambda m: f'url({m.group(1)}{m.group(2)}?v={V(m.group(2)[3:])}{m.group(1)})', s)   # 이미지 1년 캐시 → 참조에 내용 해시
        parts.append(f'/* == {name} == */\n{s}')
    return '@charset "utf-8";\n' + '\n'.join(parts) + '\n'

def headers_txt():
    """docs/_headers (Cloudflare 정적 자산). ?v={BUILD}로 버전이 붙는 css·js·data/*.js는 1년 immutable, 버전 없는 data/q·fe JSON은 1시간,
       이미지 1일. HTML에는 Link preload(Cloudflare Early Hints 103으로 나가 응답 대기 중에 CSS·jQuery·홈 히어로를 먼저 받게)."""
    pre = f'</css/site.css?v={V("css/site.css")}>; rel=preload; as=style'   # jQuery는 뺐다(2026-10-21): preload가 High 우선순위로 히어로 사진과 대역폭을 다퉜다. defer면 Low로 뒤에 받는다
    out = ''
    for r in ('/css/*', '/js/*', '/data/index.js', '/data/search_index.js', '/data/compare.js'):
        out += f'{r}\n  Cache-Control: public, max-age=31536000, immutable\n'
    out += '/data/q/*\n  Cache-Control: public, max-age=3600\n/data/fe/*\n  Cache-Control: public, max-age=3600\n/img/*\n  Cache-Control: public, max-age=86400\n'
    # 큰 이미지는 1년(참조에 ?v=BUILD가 붙어 바뀌면 새 URL): 히어로·수달·도시 타일·로컬 호텔 사진. 아이콘 svg는 1일 유지
    for r in ('/img/home_bg_otter_m.webp', '/img/home_bg_otter_m_720.webp', '/img/home_bg_pc.jpg', '/img/mascot/*', '/img/city/*', '/img/hotels/*'):
        out += f'{r}\n  Cache-Control: public, max-age=31536000, immutable\n'
    out += f'/\n  Link: {pre}\n'   # 히어로 이미지는 Link preload에서 뺐다 — Link 경로는 우선순위 Low로 시작해 오히려 늦어짐(2026-10-20 Lighthouse). <img fetchpriority=high>가 맡는다
    for r in ('/hotels/*', '/area/*', '/best/*', '/search', '/recommend', '/about', '/privacy', '/compare', '/recent', '/hotels'):
        out += f'{r}\n  Link: {pre}\n'
    out += '/admin/*\n  Cache-Control: private, no-store\n  X-Robots-Tag: noindex, nofollow\n'   # 관리자(Access 뒤) — 캐시·색인 금지
    return out

def sv_priority(pid):
    """상세 페이지 사이트맵 우선순위: 네이버 검색량 상위 25% 0.9 · 중앙 이상 0.8 · 나머지 0.7 (검색량 없으면 0.8)."""
    if not SV: return '0.8'
    vals = sorted(SV.values())
    q75, q50 = vals[int(len(vals) * 0.75)], vals[len(vals) // 2]
    v = SV.get(pid, 0)
    return '0.9' if v >= q75 else '0.8' if v >= q50 else '0.7'

SIDE_FILES = {}   # 상세가 함께 내보낼 정적 데이터 {경로: 내용} — build_detail이 채우고 main이 쓴다(HTML 경량화, 2026-10-10)
INDEXNOW_KEY = '2236b09d68264f49c0060c5813bfffdd'   # IndexNow(Bing·Yandex 등 공용 색인 알림) 소유 확인 키 — docs/{키}.txt로 서빙, scripts/indexnow.py가 사용


def hotel_lastmod():
    """상세 사이트맵 lastmod = 그 호텔의 가장 최근 리뷰일(실제 내용이 바뀐 날) = 기준일(asof) - 최소 나이(일).
    전 URL이 매주 같은 날짜로 바뀌면 구글이 lastmod를 믿지 않게 돼서(2026-10-10). 1년 안 리뷰가 없으면 생략."""
    from datetime import date as _d, timedelta as _td
    if not CITY['asof']:
        return {}
    a, age = _d.fromisoformat(CITY['asof']), {}
    try:
        for r in json.load(open(os.path.join(SRC, 'agg_denom.json'), encoding='utf-8')):
            b = str(r.get('bucket'))
            if b.isdigit() and (r.get('n') or 0) > 0:
                age[r['place_id']] = min(age.get(r['place_id'], 10 ** 6), int(b))
    except Exception:
        return {}
    return {p: str(a - _td(days=n)) for p, n in age.items()}


def build_sitemap(detail_pids, collection_slugs=()):
    asof = CITY['asof'] or time.strftime('%Y-%m-%d')   # meta.json asof(YYYY-MM-DD), 없으면 빌드일
    hl = hotel_lastmod()
    rows = [(f'{BASE}/', 'daily', '1.0', asof),
            (f'{BASE}/search', 'daily', '0.9', None),       # 앱 화면 — lastmod 생략
            (f'{BASE}/hotels', 'weekly', '0.9', asof),      # 전체 호텔 목록 — 상세 전부로 가는 서버 렌더 링크(SEO-CRAWL §3-3)
            (f'{BASE}/recommend', 'weekly', '0.8', None),   # 맞춤 추천 (2026-10-10)
            (f'{BASE}/about', 'monthly', '0.5', None),      # 소개·방법론 (LEGAL-SOFTEN §2-c)
            *[(f'{BASE}/{slug}', 'weekly', '0.9', asof) for slug in collection_slugs],   # 허브: 순위가 매주 바뀜
            *[(hotel_abs(pid), 'weekly', sv_priority(pid), hl.get(pid)) for pid in detail_pids]]
    urls = '\n'.join(
        f'  <url><loc>{E(loc)}</loc>' + (f'<lastmod>{lm}</lastmod>' if lm else '')
        + f'<changefreq>{cf}</changefreq><priority>{pr}</priority></url>'
        for loc, cf, pr, lm in rows)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f'{urls}\n</urlset>\n')


def lowstar_log(city, H, stars, hotels_meta):
    """1·2점 바닥값 감시 줄 (SCORE-LOWSTAR §2 '알려진 한계'·§6-4) — 바닥값은 별점 있는 글 리뷰에만 붙어서, 글 리뷰 중 별점 있는 비율이
       높은 호텔이 더 오른다. 순위 모수 호텔을 그 비율로 4등분해 상·하위 25%의 평균 상승(%p)을 매주 본다(2026-10-18 시뮬레이션 +2.0 / +1.3)."""
    if not city.get('low_floor'):
        print(f'1~2점 바닥값 꺼짐(LOW_STAR_FLOOR 비었거나 low1_nodis 열 없음) · 도시 {city["crit"] * 100:.2f}%')
        return
    rows = []
    for p in hotels_meta:
        h, st = H.get(p), stars.get(p)
        if not (h and h['scored'] and h['ranked'] and st and h.get('text_1y')): continue
        share = min(max(st['total_1y'] - h['star_only_1y'], 0) / h['text_1y'], 1.0)   # 글 리뷰 중 별점 있는 비율(구글 별점 − 별점만 리뷰)
        rows.append((share, (h['p_crit'] - h['p_crit_base']) * 100))
    if len(rows) < 8: return
    q1, _, q3 = statistics.quantiles([s for s, _ in rows], n=4, method='inclusive')
    lo = statistics.mean(d for s, d in rows if s <= q1); hi = statistics.mean(d for s, d in rows if s >= q3)
    print(f'1~2점 바닥값 {city["low_floor"]}: 도시 {city["crit_base"] * 100:.2f}% → {city["crit"] * 100:.2f}% · '
          f'별점 비율 상위 25% 평균 +{hi:.2f}%p / 하위 25% +{lo:.2f}%p ({len(rows)}곳)')


def prev_badges():
    """지난 빌드의 배지(docs/data/compare.js의 b) — 배지 흔들림 방지용(scoring.assess). docs를 지우기 전에 읽는다. 없으면 {}."""
    f = os.path.join(OUT, 'data', 'compare.js')
    try:
        t = open(f, encoding='utf-8').read()
        return {pid: d.get('b') for pid, d in json.loads(t[t.index('=') + 1:].strip().rstrip(';')).items()}
    except Exception:
        return {}


def main():
    # UI 규칙 v3 게이트 (UI-STANDARDS §14): 토큰 밖 글자 크기·색, 배지 외 12px, PC 규칙 위치 등 위반 시 빌드 중단
    import lint_ui
    lint_ui.run(strict=True)
    city, H = compute(SRC, prev_badges=prev_badges())
    hotels_meta, quotes, stars, kr_stats, monthly, monthly_cat, faq_data, social_data = load()
    ensure_slugs(hotels_meta)   # 상세 주소 슬러그(SEO-CRAWL §2-1) — 정할 수 없는 새 호텔이 있으면 여기서 빌드 중단
    LASTMOD.clear(); LASTMOD.update(hotel_lastmod())   # 상세 WebPage.dateModified = 사이트맵 lastmod(SEO-GOOGLE §3-4)
    city_n, city_avg, city_cat_avg = city_averages(monthly, monthly_cat)
    # 추천순·수요 신호·비교 쌍 (RECOMMEND-PRICE-DESIGN §4 / HOME-CONCEPT-DESIGN) — 홈·검색·허브·상세 대안이 공용
    CITY['crit'] = city['crit']
    city_g1y(stars, H, hotels_meta)   # 최근 1년 구글 별점 비교값(1~2점·3점 비율, 구글 평점 분위) — 상세 첫 화면 줄·문답
    lowstar_log(city, H, stars, hotels_meta)
    KRN.clear(); KRN.update(kr_n_map(kr_stats))
    KRR.clear(); KRR.update({p: round(100 * n / H[p]['text_1y']) for p, n in KRN.items()
                             if n >= 10 and p in H and (H[p].get('text_1y') or 0) > 0})
    REC.clear(); REC.update(rec_scores(H, hotels_meta, KRN))
    SV.clear()
    if os.path.exists(os.path.join(SRC, 'search_volume.json')):
        try: SV.update({p: int(d.get('v') or 0) for p, d in json.load(open(os.path.join(SRC, 'search_volume.json'), encoding='utf-8'))['hotels'].items()})
        except Exception: pass
    _auto = auto_pairs(hotels_meta, H)
    _seen = {frozenset(ab) for ab in _auto}
    PAIRS[:] = _auto + [ab for ab in resolve_pairs(hotels_meta, H) if frozenset(ab) not in _seen]   # 홈 4장 = 자동 상위, 상세 '함께 고민'은 카페 시드까지
    _nfact = hotel_facts.apply_faq(faq_data, {s: p for p, s in SLUG.items()})
    _nfix = hotel_guide.apply_faq(faq_data, {s: p for p, s in SLUG.items()})   # 호텔 안내로 확인한 답이 리뷰 요약보다 먼저(비교·허브·FAQ 스키마까지 같은 값)
    print(f'실전 정보 바로잡기: {_nfix}개(scripts/hotel_guides.json) · {_nfact}개(scripts/hotel_facts.json)')
    FAQ.clear(); FAQ.update(faq_data or {})

    if os.path.exists(OUT): shutil.rmtree(OUT)
    os.makedirs(os.path.join(OUT, 'hotels'))
    os.makedirs(os.path.join(OUT, 'data'))
    for d in ('css', 'js', 'img'):
        shutil.copytree(os.path.join(ROOT, d), os.path.join(OUT, d))
    _bundle = build_css_bundle()   # 로드 순서 그대로 한 파일(head()가 이것만 싣는다)
    with open(os.path.join(OUT, 'css', 'site.css'), 'w', encoding='utf-8') as f:
        f.write(_bundle)
    import hashlib as _hl
    _VC['css/site.css'] = _hl.md5(_bundle.encode('utf-8')).hexdigest()[:10]   # 번들 내용 해시 → head()·_headers의 ?v=
    _fonts = re.sub(r'/\*.*?\*/', '', open(os.path.join(ROOT, 'css', 'vendor', 'pretendard.css'), encoding='utf-8').read(), flags=re.S).strip() + '\n'   # 글꼴 선언은 따로(font_loader)
    with open(os.path.join(OUT, 'css', 'fonts.css'), 'w', encoding='utf-8') as f:
        f.write(_fonts)
    _VC['css/fonts.css'] = _hl.md5(_fonts.encode('utf-8')).hexdigest()[:10]
    _VC['img/mascot'] = _hl.md5(b''.join(open(os.path.join(ROOT, 'img', 'mascot', n), 'rb').read() for n in sorted(os.listdir(os.path.join(ROOT, 'img', 'mascot'))))).hexdigest()[:10]   # 런타임(CF.mascot)용 묶음 해시
    hotels_img = os.path.join(ROOT, 'assets', 'hotels')
    if os.path.exists(hotels_img):
        shutil.copytree(hotels_img, os.path.join(OUT, 'img', 'hotels'))

    def W(path, s):
        if path.endswith('.html'):   # E14 페이지 h1 정확히 1개(UI-STANDARDS §3) — 쓰기 전에 검사
            e14 = lint_ui.check_page_h1(path, s)
            if e14:
                print('UI lint ' + e14)
                if os.environ.get('CF_UI_LINT') != 'warn':
                    raise SystemExit('빌드 중단: ' + e14)
        full = os.path.join(OUT, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)   # 하위 디렉토리(area/·best/) 자동 생성
        open(full, 'w', encoding='utf-8').write(polish_breaks(s) if path.endswith('.html') else s)

    # ── 컬렉션 허브 선정 (index·detail보다 먼저 — 홈 칩·상세 칩이 built_cols 참조) ──
    built_cols = []          # [(col, pids), ...] 가드 통과분
    skipped_cols = []        # [(slug, 사유), ...]
    for col in COLLECTIONS:
        pids = collection_members(col, hotels_meta, H)
        if pids is None:
            skipped_cols.append((col['slug'], '의존 데이터 없음'))
            continue
        if len(pids) < col['min']:
            skipped_cols.append((col['slug'], f'{len(pids)}곳 < 최소 {col["min"]}'))
            continue
        built_cols.append((col, pids))
    col_index = [(c['slug'], c['name']) for c, _ in built_cols]   # 상호링크·홈칩·상세칩 공용 (COLLECTIONS 순서 = 동네 → 동행 → 테마)

    W('index.html', build_index(hotels_meta, H, quotes, col_index))
    W('search.html', build_search(pct(city['crit'])))
    W('404.html', build_404())
    W('recent.html', build_recent(hotels_meta, H))   # F40: 개인화 페이지 — sitemap 제외
    W('about.html', build_about(hotels_meta, H, city))
    W('privacy.html', build_privacy())   # 개인정보 처리방침 — sitemap 제외(정적 5 유지), 구글 OAuth 동의 화면·YouTube API 심사용
    idx = build_search_index(hotels_meta, H, quotes)
    W('data/index.js', 'window.HOTELS=' + json.dumps(idx, ensure_ascii=False) + ';')
    W('data/search_index.js', 'window.CF_IDX=' + build_search_ac_index(hotels_meta, H) + ';')
    W('data/compare.js', 'window.CF_CMP=' + json.dumps(build_compare_data(hotels_meta, H, faq_data, monthly, quotes),
                                                       ensure_ascii=False, separators=(',', ':')) + ';')
    W('compare.html', build_compare())   # P5: 개인화 페이지 — sitemap 제외·noindex
    W('recommend.html', build_recommend(hotels_meta, H))   # 맞춤 추천 (메뉴·홈 버튼·검색 '조건 수정'이 여기로)
    open(os.path.join(OUT, '.nojekyll'), 'w').close()

    # 상세 컬렉션 칩용: pid → [(slug, name), ...] (가장 가까운 지역 1 + 동행·테마 매칭, 최대 3)
    detail_col_map = defaultdict(list)
    for col, pids in built_cols:
        for p in pids:
            if col['kind'] == 'area':
                tag = area_tag(hotels_meta[p])
                if any(COL_BY_SLUG[s]['kind'] == 'area' for s, _ in detail_col_map[p]): continue   # 지역은 1개만
                if tag and _area_by_code(col['area'])['ko'].split('·')[0] != tag: continue        # 반경이 겹치면 가장 가까운 지역
            detail_col_map[p].append((col['slug'], col['name']))

    kr_share = kr_share_map(kr_stats, H)
    krrank = kr_rank_map(kr_share)
    kr_dist = kr_ratio_dist(kr_share)
    critrank = crit_rank_map(H)
    written = []
    for pid, meta in hotels_meta.items():
        if pid not in H: continue
        W(f'hotels/{SLUG[pid]}.html', build_detail(pid, meta, H[pid], quotes, stars, city, hotels_meta, H,
            kr_stats.get((pid, 'all')), krrank.get(pid), kr_stats.get((pid, '1y')), monthly, monthly_cat,
            city_avg, city_cat_avg, crit_rank_pct=critrank.get(pid),
            hotel_cols=detail_col_map.get(pid, [])[:3], kr_dist=kr_dist, faq=faq_data.get(pid),
            social=social_data.get(pid)))
        written.append(pid)
    og_card.save_manifest()   # 공유 카드 입력 기록(.cache/og) — 다음 빌드는 바뀐 호텔만 다시 굽는다
    n = len(written)
    for _path, _body in SIDE_FILES.items():   # 상세 팝업·FAQ 폴백 데이터(HTML에서 분리)
        W(_path, _body)
    W('hotels.html', build_hotels_list(hotels_meta, H))   # 전체 호텔 목록 /hotels (SEO-CRAWL §3-3) — docs/hotels/ 폴더와 나란히
    # 관리자 페이지(ADMIN-DESIGN): 껍데기 + 빌드 사실 + 공개 슬러그 표(VM admin_export가 /hotels/{slug} → pid 매핑에 받아 쓴다 — pid는 이미 공개 데이터)
    W('admin/index.html', build_admin())
    W('admin/site.json', json.dumps(admin_site_json(hotels_meta, H, written), ensure_ascii=False, separators=(',', ':')))
    W('data/slugs.json', json.dumps({p: SLUG[p] for p in written}, ensure_ascii=False, separators=(',', ':')))

    # ── 컬렉션 허브 페이지 생성 ──
    for col, pids in built_cols:
        W(f'{col["slug"]}.html', build_collection(col, pids, hotels_meta, H, city,
            monthly, monthly_cat, city_avg, col_index))

    W('robots.txt', ROBOTS_TXT)
    # 없어진 허브 → 가장 가까운 허브로 301 (Cloudflare 정적 자산 _redirects: 파일 조회보다 먼저 적용 —
    #  배포가 삭제된 파일을 남겨 둬도 옛 페이지가 뜨지 않게). best/pool(수영장)은 2026-10 허브 재구성(ecaf414)에서 제거 → 고급 숙소
    #  + 상세 옛 주소 /hotels/{pid} → /hotels/{slug} (SEO-CRAWL §2-2, 정적 규칙 = 호텔 수 + 2, Cloudflare 한도 2,000 안).
    #    '.html' 옛 주소는 플랫폼이 먼저 확장자를 떼고(308) 이 301로 이어진다(2홉) — 따로 넣지 않는다
    #  + 유튜브 고정 댓글의 짧은 주소 /e25·/e25/1 (정본 scripts/short_links.json, 도착 주소에 utm이 들어 있다 — 302: 나중에 도착지를 바꿀 수 있게)
    #  ⚠ '*' 규칙은 반드시 맨 끝에 둔다: Cloudflare는 '*' 규칙이 한 번 나오면 그 아래를 전부 '동적 규칙'(한도 100줄)으로 세고 나머지를 버린다
    #    (2026-11-07 '/hotel/*'를 위에 넣은 뒤 옛 호텔 주소 425줄 중 323줄이 404였던 원인, 2026-12-27 발견)
    short = [(f'/{e}' + (f'/{k}' if k else ''), to) for e, t in json.load(open(os.path.join(ROOT, 'scripts', 'short_links.json'), encoding='utf-8')).items() for k, to in t.items()]
    old_pid = [x for p in written for x in ((f'/hotels/{p}', f'/hotels/{SLUG[p]}'), (f'/hotels/{p}.html', f'/hotels/{SLUG[p]}'))]
    W('_redirects', ''.join(f'{a} {b} {c}\n' for a, b, c in
                            [(a, b, 301) for a, b in REDIRECTS if '*' not in a] + [(a, b, 301) for a, b in old_pid] + [(a, b, 302) for a, b in short]
                            + [(a, b, 301) for a, b in REDIRECTS if '*' in a]))
    W('_headers', headers_txt())   # 정적 자산 캐시·Link preload(Early Hints) — 2026-10-20 속도 최적화
    col_slugs = [c['slug'] for c, _ in built_cols]
    W('sitemap.xml', build_sitemap([p for p in written if H[p]['scored']], col_slugs))   # 분석 준비 중(noindex)은 제외
    W(f'{INDEXNOW_KEY}.txt', INDEXNOW_KEY)
    scored = sum(1 for p in H if H[p]['scored'])
    sitemap_n = sum(1 for p in written if H[p]['scored']) + 5 + len(col_slugs)   # 홈·검색·전체 목록·추천·about + 허브 + 점수 나온 상세
    print(f'OK: 상세 {n}p (점수 노출 {scored}, 분석 준비 중 {n - scored}) · sitemap {sitemap_n} URL · 도시평균 실망확률 {pct(city["crit"])}%')
    print(f'컬렉션 생성 {len(built_cols)}개: ' + ', '.join(f'{c["slug"]}({len(p)})' for c, p in built_cols))
    print(f'추천순 모수 {len(REC)}곳 · 비교 쌍 {len(PAIRS)}개(검색량 자동 {len(_auto)}) · 검색량 {len(SV)}곳 · 한국인 리뷰 최대 {max(list(KRN.values()) or [0])}건')
    print(f"검색 제목 {SERP['n']}곳: 아이랑 {SERP['family']} · 예약 전 확인 {SERP['n'] - SERP['family']} / 썸네일: 주의 배지 {SERP['chip']} · "
          + ' · '.join(f'{k[4:]} {v}' for k, v in sorted(SERP.items()) if k.startswith('cap:')))
    if skipped_cols:
        print('컬렉션 스킵 ' + str(len(skipped_cols)) + '개: ' + ', '.join(f'{s}({r})' for s, r in skipped_cols))

if __name__ == '__main__':
    main()
