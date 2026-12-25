/* 캐치플로 사진 확대 보기 (상세 페이지) — FEEDBACK-2610 후속
   window.CF_IMGS(전체 사진 URL 배열)를 PC 1+4 그리드(.pc-gallery .pg-cell / .pg-count)·모바일 히어로 Swiper(.hotel-gallery .swiper-slide)에서
   눌렀을 때 전체 화면으로 열고 이전/다음(버튼·키보드·스와이프)·닫기(X·배경·Esc·뒤로가기). 의존: backnav.js(CF.sheet)
   사진 설명·출처(2026-12-25): 맨 위 사진 = CF_CAPS[[설명, 출처], …](CF_IMGS와 같은 차례), '묵기 전에 알아 둘 것' 사진 = CF_GPH[[주소, 설명, 출처], …](.g-ph[data-ph])는 그 섹션 사진끼리만 넘긴다 */
(function () {
  'use strict';
  var caps = window.CF_CAPS || [];
  var top = (window.CF_IMGS || []).map(function (u, i) { return [u].concat(caps[i] || ['', '']); });
  var imgs = top, box = null, cur = 0;

  // 예외 그릇: 전체 화면 사진 보기(v3 §5-1) — 검정 92% · 모서리 없음 · X 오른쪽 위(흰 글리프, 터치 44). 동작은 CF.sheet(뒤로가기·ESC·←/→·포커스)
  function build() {
    box = document.createElement('div');
    box.className = 'ov cf-lightbox';
    box.setAttribute('data-ov', 'photo');
    box.setAttribute('role', 'dialog'); box.setAttribute('aria-modal', 'true'); box.setAttribute('aria-label', '호텔 사진');
    box.hidden = true;
    box.innerHTML =
      '<div class="ov-dim"></div>' +
      '<div class="lb-stage"><img class="lb-img" alt=""></div>' +
      '<button type="button" class="lb-prev" aria-label="이전 사진"></button>' +
      '<button type="button" class="lb-next" aria-label="다음 사진"></button>' +
      '<div class="lb-foot" aria-live="polite"><p class="lb-cap"></p><p class="lb-by"></p><div class="lb-count"></div></div>' +
      '<button type="button" class="ov-close" aria-label="닫기"></button>';
    document.body.appendChild(box);
    box.querySelector('.lb-prev').addEventListener('click', function () { go(-1); });
    box.querySelector('.lb-next').addEventListener('click', function () { go(1); });
    // 스와이프
    var sx = 0, sy = 0;
    box.addEventListener('touchstart', function (e) { var t = e.touches[0]; sx = t.clientX; sy = t.clientY; }, { passive: true });
    box.addEventListener('touchend', function (e) {
      var t = e.changedTouches[0], dx = t.clientX - sx, dy = t.clientY - sy;
      if (Math.abs(dx) > 40 && Math.abs(dx) > Math.abs(dy)) go(dx < 0 ? 1 : -1);
    }, { passive: true });
  }

  function show(i) {
    cur = (i + imgs.length) % imgs.length;
    var img = box.querySelector('.lb-img');
    img.src = imgs[cur][0];
    img.alt = imgs[cur][1] || '호텔 사진 ' + (cur + 1);
    [['.lb-cap', 1], ['.lb-by', 2]].forEach(function (x) { var el = box.querySelector(x[0]); el.textContent = imgs[cur][x[1]]; el.hidden = !imgs[cur][x[1]]; });
    box.querySelector('.lb-count').textContent = (cur + 1) + ' / ' + imgs.length;
    box.querySelector('.lb-prev').hidden = box.querySelector('.lb-next').hidden = imgs.length < 2;
    // 이웃 미리 받기
    [cur + 1, cur - 1].forEach(function (k) { var p = new Image(); p.src = imgs[(k + imgs.length) % imgs.length][0]; });
  }
  function go(d) { show(cur + d); }

  function close() { if (box) CF.sheet.close(box); }
  function open(i, opener, list) {
    imgs = list || top;
    if (!imgs.length) return;
    if (!box) build();
    box.classList.toggle('has-cap', imgs.some(function (x) { return x[1] || x[2]; }));
    show(i || 0);
    CF.sheet.open(box, { focus: '.ov-close', opener: opener, keys: go });   // ←/→ = 이전/다음 사진
    if (typeof gtag === 'function') gtag('event', 'gallery_open', { index: i || 0, total: imgs.length, placement: list ? 'guide' : 'top' });
  }

  // 진입점: PC 그리드 셀·장수 배지, 모바일 히어로 슬라이드(loop 복제 슬라이드도 data-i를 그대로 가짐)
  document.addEventListener('click', function (e) {
    var cell = e.target.closest('.pc-gallery .pg-cell');
    if (cell) { e.preventDefault(); open(parseInt(cell.getAttribute('data-i') || '0', 10), cell); return; }
    if (e.target.closest('.pc-gallery .pg-count')) { e.preventDefault(); open(0); return; }
    var slide = e.target.closest('.hotel-gallery .swiper-slide');
    if (slide) { e.preventDefault(); open(parseInt(slide.getAttribute('data-i') || '0', 10), slide); return; }
    var ph = e.target.closest('.g-ph');
    if (ph) { open(parseInt(ph.getAttribute('data-ph'), 10), ph, window.CF_GPH); return; }
    var single = e.target.closest('#detail .visual > img');
    if (single) { e.preventDefault(); open(0); }
  });

  window.CFLightbox = { open: open, close: close };
})();
