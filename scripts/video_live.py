"""공개된 유튜브 영상 주소 하나로 사이트에 넣기 → 빌드 → 검사 → 배포 → 실제 주소 확인까지 (2026-12-25).

  python scripts/video_live.py E24 https://youtu.be/…          한 번에 끝까지
  python scripts/video_live.py E24 https://youtu.be/… --dry     배포 직전에 멈춤(확인용)

호텔 편 = 그 호텔 상세 '묵기 전에 알아 둘 것' 맨 위(scripts/hotel_guides.json), 테마편 = scripts/videos.json의 pages에 적은 화면.
다른 세션과 부딪치지 않게 최신 origin/main으로 임시 worktree를 만들어 거기서 하고 끝나면 지운다. 실패하면 아무것도 올리지 않고 0이 아닌 값으로 끝난다.
비공개·예약 영상은 거절하고, 이미 사이트에 나와 있으면 아무것도 하지 않는다. 비용·유튜브 쪽 변경 없음."""
import json, os, re, shutil, subprocess, sys, tempfile, time, urllib.parse, urllib.request

sys.stdout.reconfigure(encoding='utf-8')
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
    git('worktree', 'add', '--detach', wt, 'origin/main', cwd=MAIN)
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
        say('빌드와 검사를 통과했어요')
        if dry:
            say('시험이라 여기서 멈춰요. 바뀐 원본: ' + git('diff', '--stat', '--', 'scripts').replace('\n', ' · ')[:300])
            return
        git('add', src, 'docs')
        git('commit', '-q', '-m', f'content: {ep} 유튜브 영상을 {", ".join(pages)}에 ({vid})', '-m', TRAILER)
        git('fetch', '-q', 'origin', 'main')
        if git('rev-parse', 'origin/main') != base:
            raise SystemExit('빌드하는 동안 다른 배포가 먼저 올라갔어요 — 배포하지 않았어요. 같은 명령을 다시 돌리면 돼요')
        git('push', '-q', 'origin', 'HEAD:main')
        say('올렸어요. 실제 주소를 확인해요(최대 8분)')
        end = time.time() + 480
        while not all(vid in fetch(SITE + p) for p in pages):
            if time.time() > end:
                raise SystemExit('올렸지만 8분 안에 실제 주소에 안 나왔어요: ' + ', '.join(SITE + p for p in pages))
            time.sleep(10)
        say('확인했어요: ' + ', '.join(SITE + p for p in pages))
        r = run(sys.executable, '-W', 'ignore', 'scripts/indexnow.py')
        say('검색엔진 알림 ' + ('보냈어요' if r.returncode == 0 else '실패(사이트는 정상)'))
    finally:
        subprocess.run(['git', 'worktree', 'remove', '--force', wt], cwd=MAIN, capture_output=True)


if __name__ == '__main__':
    a = [x for x in sys.argv[1:] if x != '--dry']
    if len(a) != 2:
        raise SystemExit(__doc__)
    main(a[0], a[1], '--dry' in sys.argv)
