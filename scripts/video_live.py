"""공개된 유튜브 영상 주소 하나로 사이트에 넣기 → 빌드 → 검사 → 배포 → 실제 주소 확인까지 (2026-12-25).

  python scripts/video_live.py E24 https://youtu.be/…          한 번에 끝까지
  python scripts/video_live.py E24 https://youtu.be/… --dry     배포 직전에 멈춤(확인용)

호텔 편 = 그 호텔 상세 '묵기 전에 알아 둘 것' 맨 위(scripts/hotel_guides.json), 테마편 = scripts/videos.json의 pages에 적은 화면.
다른 세션과 부딪치지 않게 최신 origin/main으로 임시 worktree를 만들어 거기서 하고 끝나면 지운다. 실패하면 아무것도 올리지 않고 0이 아닌 값으로 끝난다.
배포 기록(scripts/changes.json)에도 한 줄 적는다. 상세 페이지나 사진이 줄거나 어느 호텔이든 실망 확률이 달라지면 올리지 않는다(자료 = 메인 폴더 data-src, 마지막 배포에 쓴 것).
비공개·예약 영상은 거절하고, 이미 사이트에 나와 있으면 아무것도 하지 않는다. 비용·유튜브 쪽 변경 없음."""
import json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request

for _s in (sys.stdout, sys.stderr):
    _s.reconfigure(encoding='utf-8')
SITE = 'https://catchflaw.com'
MAIN = os.path.dirname(subprocess.check_output(['git', 'rev-parse', '--path-format=absolute', '--git-common-dir'],
                                               cwd=os.path.dirname(os.path.abspath(__file__)), text=True).strip())
PY = os.path.join(MAIN, '.venv', 'Scripts', 'python.exe')
TRAILER = 'Co-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>'


def say(t):
    print(time.strftime('%H:%M:%S'), t, flush=True)


def fetch(u):
    try:
        return urllib.request.urlopen(urllib.request.Request(u, headers={'User-Agent': 'Mozilla/5.0', 'Cache-Control': 'no-cache'}), timeout=30).read().decode('utf-8', 'replace')
    except Exception:
        return ''


def _facts(h):
    p = re.search(r'property="og:title" content="[^"]*실망 확률 (\d+)%', h)
    return h.count('class="swiper-slide" data-i='), p and p.group(1)


def pages_before(wt):
    """배포돼 있는 상세 슬러그 → (맨 위 사진 수, 실망 확률). 파일 200여 개를 하나씩 열지 않고 git에서 한 번에 읽는다."""
    names = [n for n in subprocess.check_output(['git', 'ls-tree', '--name-only', 'HEAD', 'docs/hotels/'], cwd=wt, text=True).split() if n.endswith('.html')]
    raw = subprocess.run(['git', 'cat-file', '--batch'], cwd=wt, input='\n'.join('HEAD:' + n for n in names).encode(), capture_output=True, check=True).stdout
    out, i = {}, 0
    for n in names:
        j = raw.index(b'\n', i)
        size = int(raw[i:j].split()[2])
        out[os.path.basename(n)[:-5]] = _facts(raw[j + 1:j + 1 + size].decode('utf-8'))
        i = j + 2 + size
    return out


def pages_after(wt):
    d = os.path.join(wt, 'docs', 'hotels')
    return {f[:-5]: _facts(open(os.path.join(d, f), encoding='utf-8').read()) for f in os.listdir(d) if f.endswith('.html')}


def wait_live(vid, pages):
    end = time.time() + 480
    while not all(vid in fetch(SITE + p) for p in pages):
        if time.time() > end:
            raise SystemExit('올렸지만 8분 안에 실제 주소에 안 나왔어요: ' + ', '.join(SITE + p for p in pages))
        time.sleep(10)
    say('실제 주소에 나왔어요: ' + ', '.join(SITE + p for p in pages))


def env():
    e = dict(os.environ, PYTHONUTF8='1')
    if not e.get('CF_CONTACT_EMAIL'):   # 빌드에 필요(값은 찍지 않는다)
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, 'Environment') as k:
            e['CF_CONTACT_EMAIL'] = winreg.QueryValueEx(k, 'CF_CONTACT_EMAIL')[0]
    return e


def main(ep, url, dry):
    m = re.search(r'(?:youtu\.be/|[?&]v=|/shorts/|/embed/)([\w-]{11})', url)
    if not m:
        raise SystemExit(f'유튜브 영상 번호를 못 찾았어요 — {url}')
    vid, url = m.group(1), f'https://youtu.be/{m.group(1)}'
    if not fetch('https://www.youtube.com/oembed?format=json&url=' + urllib.parse.quote(url, safe='')):
        raise SystemExit(f'아직 공개되지 않은 영상이거나 주소가 틀렸어요 — {url}')
    wt = os.path.join(tempfile.gettempdir(), f'catchflaw_video_{ep}_{os.getpid()}')
    git = lambda *a, cwd=wt: subprocess.check_output(['git', *a], cwd=cwd, text=True, encoding='utf-8', stderr=subprocess.DEVNULL).strip()
    git('fetch', '-q', 'origin', 'main', cwd=MAIN)
    git('worktree', 'add', '--detach', wt, os.environ.get('CF_VIDEO_BASE', 'origin/main') if dry else 'origin/main', cwd=MAIN)   # 시험(--dry) 때만 다른 브랜치로 볼 수 있다
    try:
        say('최신 사이트 파일로 임시 폴더를 만들었어요')
        shutil.copytree(os.path.join(MAIN, 'data-src'), os.path.join(wt, 'data-src'), dirs_exist_ok=True)
        E = env()
        run = lambda *a: subprocess.run(a, cwd=wt, env=E, capture_output=True, text=True, encoding='utf-8', errors='replace')

        def need(name, r):
            if r.returncode:
                raise SystemExit(f'{name} 실패 — 배포하지 않았어요\n{(r.stdout + r.stderr)[-1500:]}')
            return r
        base = git('rev-parse', 'HEAD')
        hotels = json.load(open(os.path.join(wt, 'scripts', 'hotel_guides.json'), encoding='utf-8'))['hotels']
        slug = next((s for s, g in hotels.items() if g['video']['ep'] == ep), None)
        vp = os.path.join(wt, 'scripts', 'videos.json')
        theme = next((v for v in json.load(open(vp, encoding='utf-8'))['videos'] if v['episode'] == ep), None)
        if slug and hotels[slug].get('draft'):
            raise SystemExit(f'{ep} {slug}: 상세 내용이 아직 작성 중(draft)이에요')
        if slug:
            pages, src = [f'/hotels/{slug}'], 'scripts/hotel_guides.json'
        elif theme:
            pages, src = ['/' if p == 'home' else '/' + p for p in theme['pages']], 'scripts/videos.json'
        else:
            raise SystemExit(f'{ep}: 사이트에 영상 자리가 없어요. 호텔 편은 hotel_guides.json, 테마편은 videos.json에 먼저 적어야 해요')
        if not dry and all(vid in fetch(SITE + p) for p in pages):
            say('이미 사이트에 나와 있어요: ' + ', '.join(pages))
            return
        if slug:
            say(need('영상 정보 넣기', run(PY, 'scripts/hotel_guide.py', '--video', ep, url)).stdout.strip())
        else:
            t = open(vp, encoding='utf-8').read()
            t, k = re.subn(r'\{"url": "[^"]*",(\s*"episode": "%s")' % ep, lambda x: '{"url": "%s",%s' % (url, x.group(1)), t)
            assert k == 1, k
            json.loads(t)
            open(vp, 'w', encoding='utf-8', newline='\n').write(t)
        if not git('status', '--porcelain', '--', src) and not dry:   # 앞서 올렸는데 실제 주소에 아직 안 나온 경우 — 다시 올리지 않고 기다려 본다
            say('이 영상은 이미 올려 둔 상태예요. 실제 주소만 확인해요(최대 8분)')
            wait_live(vid, pages)
            return
        git('add', src)
        git('commit', '-q', '--allow-empty', '-m', f'content: {ep} 유튜브 영상을 {", ".join(pages)}에 ({vid})', '-m', TRAILER)
        cp = os.path.join(wt, 'scripts', 'changes.json')
        t, mark = open(cp, encoding='utf-8').read(), ' "changes": [\n'
        assert t.count(mark) == 1
        row = {'date': time.strftime('%Y-%m-%d'), 'commit': git('rev-parse', '--short=8', 'HEAD'), 'title': f'{ep} 유튜브 영상을 사이트에 — {", ".join(pages)}',
               'what': f'공개된 영상({url})을 {", ".join(pages)}에 넣었다. 다른 화면은 그대로', 'watch': ['scroll90_rate', 'tab_rate', 'cta_rate'], 'doc': 'UI-STANDARDS.md'}
        t = t.replace(mark, mark + '  ' + json.dumps(row, ensure_ascii=False) + ',\n')
        json.loads(t)
        open(cp, 'w', encoding='utf-8', newline='\n').write(t)
        before = pages_before(wt)
        say('빌드를 시작해요(1~3분)')
        need('빌드', run(PY, '-W', 'ignore', 'scripts/generate.py'))
        need('가격 파일', run(PY, 'scripts/price_pages.py'))
        checks = {'링크': [sys.executable, 'scripts/check_links.py'], '검색': ['node', 'scripts/check_search.js'], '관리자': [sys.executable, 'scripts/check_admin.py']}
        ps = {n: subprocess.Popen(c, cwd=wt, env=E, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding='utf-8', errors='replace') for n, c in checks.items()}
        for n, p in ps.items():
            out = p.communicate()[0]
            if p.returncode:
                raise SystemExit(f'{n} 검사 실패 — 배포하지 않았어요\n{out[-1500:]}')
        for p in pages:
            f = os.path.join(wt, 'docs', ('index' if p == '/' else p[1:]) + '.html')
            if vid not in open(f, encoding='utf-8').read():
                raise SystemExit(f'빌드한 {p}에 영상이 없어요 — 배포하지 않았어요')
        after = pages_after(wt)
        bad = [f'{s} 상세가 없어짐' for s in before if s not in after] + [f'{s} 사진 {before[s][0]}→{after[s][0]}장' for s in before if s in after and after[s][0] < before[s][0]]
        moved = [f'{s} 실망 확률 {before[s][1]}→{after[s][1]}%' for s in before if s in after and after[s][1] != before[s][1]]
        if moved:   # 영상만 넣는 배포다. 숫자가 바뀌면 메인 폴더 data-src가 지금 배포된 자료와 다르다는 뜻(주간 배포를 먼저 하거나 자료를 맞춘다)
            bad += [f'자료가 지금 배포된 것과 달라요({len(moved)}곳)'] + moved
        if bad:
            raise SystemExit('지금 사이트와 달라지는 것이 있어서 배포하지 않았어요: ' + ', '.join(bad[:10]))
        say(f'빌드와 검사를 통과했어요(상세 {len(after)}곳, 줄어든 사진 없음)')
        if dry:
            say('시험이라 여기서 멈춰요. 바뀐 원본: ' + git('diff', '--stat', base, '--', 'scripts').replace('\n', ' · ')[:300])
            return
        git('add', 'scripts/changes.json', 'docs')
        git('commit', '-q', '-m', f'build: {ep} 영상 재빌드 ({row["commit"]})', '-m', TRAILER)
        git('fetch', '-q', 'origin', 'main')
        if git('rev-parse', 'origin/main') != base:
            raise SystemExit('빌드하는 동안 다른 배포가 먼저 올라갔어요 — 배포하지 않았어요. 같은 명령을 다시 돌리면 돼요')
        git('push', '-q', 'origin', 'HEAD:main')
        say('올렸어요. 실제 주소를 확인해요(최대 8분)')
        wait_live(vid, pages)
        say(f'배포 커밋: {row["commit"]}')
        r = run(sys.executable, '-W', 'ignore', 'scripts/indexnow.py')
        say('검색엔진 알림 ' + ('보냈어요' if r.returncode == 0 else '실패(사이트는 정상)'))
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', wt], cwd=MAIN, capture_output=True)


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '--dry']
    if len(a) != 2:
        raise SystemExit(__doc__)
    main(a[0], a[1], '--dry' in sys.argv)
