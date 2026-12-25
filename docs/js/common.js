// CATCHFLAW common.js
// 페이지 공통 인터랙션은 각 페이지의 인라인 스크립트에 구현되어 있습니다.
// 이 파일은 전 페이지에서 참조되므로 404 방지 및 향후 공통 로직 확장용으로 유지합니다.

// 떠 있는 버튼(공유·위로·비교·비교함)이 본문을 가리지 않게: 아래로 스크롤하는 동안 html.is-scroll-down → 숨김, 위로 올리면 다시 (2026-10)
(function () {
  var last = window.pageYOffset || 0, acc = 0, hidden = false, root = document.documentElement;
  function set(h) { hidden = h; if (root.classList.contains('is-scroll-down') !== h) root.classList.toggle('is-scroll-down', h); }   // 실제 클래스 상태 기준(외부에서 바뀌어도 어긋나지 않게)
  window.addEventListener('scroll', function () {
    var y = window.pageYOffset || 0, dy = y - last; last = y;
    if (window.CF_HOLD && Date.now() < window.CF_HOLD) { acc = 0; return; }   // 상세 탭·앵커 이동 중(약 800ms): 헤더 숨김/보임은 이동 직전에 정해 둔 상태 유지(4A)
    if (y < 120) { set(false); acc = 0; return; }            // 맨 위 근처에선 항상 보임
    acc = ((dy > 0) === (acc > 0)) ? acc + dy : dy;         // 같은 방향으로 누적, 방향 바뀌면 초기화
    if (acc > 24) set(true); else if (acc < -24) set(false); // 24px 이상 움직였을 때만 (미세 떨림 무시)
  }, { passive: true });
})();

// 캐러셀 썸네일 지연(2026-10-21 속도): hotel_card(idx=)가 줄당 앞 3장만 src, 나머지는 data-src로 낸다 — 가로 캐러셀은 loading=lazy로도
// 숨은 슬라이드까지 받아 PSI에서 LCP 전에 34장 483KB가 끼었다. 채우는 때: ① 그 줄을 만지거나(터치·마우스) 스크롤할 때 바로(PC 화살표는 scrollBy → scroll),
// ② load 1.5초 뒤 화면 근처(위아래 300px) 줄을 미리. 숨은 가격 탭 줄은 보이게 될 때 ②가 잡는다.
(function () {
  function fill(row) {
    var imgs = row.querySelectorAll('img[data-src]');
    for (var i = 0; i < imgs.length; i++) { imgs[i].src = imgs[i].getAttribute('data-src'); imgs[i].removeAttribute('data-src'); }
  }
  function rowOf(t) { return t && t.closest ? t.closest('.hotel-slider') : null; }
  ['touchstart', 'pointerdown'].forEach(function (ev) {
    document.addEventListener(ev, function (e) { var r = rowOf(e.target); if (r) fill(r); }, { passive: true, capture: true });
  });
  document.addEventListener('scroll', function (e) {
    var t = e.target; if (t && t.classList && t.classList.contains('hotel-slider')) fill(t);
  }, { passive: true, capture: true });
  window.addEventListener('load', function () {
    setTimeout(function () {
      var rows = document.querySelectorAll('.hotel-slider'), i;
      if (!('IntersectionObserver' in window)) { for (i = 0; i < rows.length; i++) fill(rows[i]); return; }
      var io = new IntersectionObserver(function (es) {
        es.forEach(function (en) { if (en.isIntersecting) { fill(en.target); io.unobserve(en.target); } });
      }, { rootMargin: '300px 0px' });
      for (i = 0; i < rows.length; i++) { if (rows[i].querySelector('img[data-src]')) io.observe(rows[i]); }
    }, 1500);
  });
})();

// 유튜브 카드(.yt-card): 누르면 그 자리에서 재생기로 바뀐다(페이지를 떠나지 않음) — 첫 화면·허브 맨 위 영상, 상세 '관련 영상'·호텔 편 영상 공용(2026-12-25)
// 장면 버튼([data-yt-at] = 초): 같은 .fg-video 안의 영상을 그 시각부터 튼다. 이미 틀어 둔 영상도 그 장면으로 옮긴다
(function () {
  function play(c, at) {
    var on = c.classList.contains('is-playing');
    if (on && at == null) return;
    var vid = c.getAttribute('data-vid'), title = c.getAttribute('data-title') || '', h = window.CF_HOTEL || {}, f = document.createElement('iframe');
    if (typeof gtag === 'function') gtag('event', on ? 'video_chapter' : 'video_play', { hotel_name: h.name || '', hotel_id: h.pid || '', video_id: vid, video_title: title, video_at: at || 0 });
    f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(vid) + '?autoplay=1&playsinline=1&rel=0' + (at ? '&start=' + at : '');
    f.title = title || 'YouTube';
    f.allow = 'autoplay; encrypted-media; picture-in-picture; fullscreen';
    f.allowFullscreen = true;
    c.classList.add('is-playing');
    c.querySelector('.yt-thumb').replaceChildren(f);
  }
  document.addEventListener('click', function (e) {
    var c = e.target.closest && e.target.closest('.yt-card'), b = !c && e.target.closest && e.target.closest('[data-yt-at]');
    if (c) return play(c);
    if (!b) return;
    var box = b.closest('.fg-video'), card = box.querySelector('.yt-card'), r = card.getBoundingClientRect();
    Array.prototype.forEach.call(box.querySelectorAll('[data-yt-at]'), function (x) { x.classList.toggle('is-on', x === b); });
    play(card, +b.getAttribute('data-yt-at'));
    if (r.top < 110) card.scrollIntoView({ block: 'center', behavior: 'smooth' });   // 상단 바·탭에 가려져 있으면 영상이 보이게
  });
  document.addEventListener('keydown', function (e) {
    if ((e.key === 'Enter' || e.key === ' ') && e.target.matches && e.target.matches('.yt-card[role=button]')) { e.preventDefault(); play(e.target); }
  });
})();

// 일본어 문장 '복사'([data-copy]) — /best/family·상세 '묵기 전에 알아 둘 것' 공용(2026-12-25)
document.addEventListener('click', function (e) {
  var b = e.target.closest && e.target.closest('[data-copy]');
  if (!b) return;
  var t = b.getAttribute('data-copy');
  if (navigator.clipboard) navigator.clipboard.writeText(t).then(function () { CF.toast('복사했어요'); });
  if (typeof gtag === 'function') gtag('event', 'copy_phrase', { phrase: t.slice(0, 40) });
});
