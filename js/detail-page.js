/* 상세 페이지 공용 스크립트 — 2026-10-10 generate.py 인라인 블록(호텔마다 동일 31KB)에서 분리.
   페이지별 값은 상세 HTML의 window.QDATA_URL·QTOTAL·QSUBS·CF_HOTEL 등 인라인 변수로 받는다.
   (generate.py f-string이 아니므로 중괄호를 두 번 쓰지 않는다)
   2026-10-10 v3 디자인 시스템 병합: 리뷰 근거 시트(CF.sheet, #ov-review)·리뷰 항목(.rv) 마크업은 v3 기준 */
$(function(){
    // 상세 안 다음 행동 측정(UX-2611): data-ga 속성이 있는 링크·버튼 → detail_click(placement · 섹션 id · 링크)
    $('#detail').on('click', '[data-ga]', function(){
        if (typeof gtag !== 'function') return;
        var $s = $(this).closest('.sect, .det-tabs');
        gtag('event', 'detail_click', {placement: this.getAttribute('data-ga'), block: String($s.attr('id') || $s.attr('class') || '').slice(0, 40), link_url: this.getAttribute('href') || ''});
    });
    $('.hotel-gallery').each(function(i, el){
        var cnt = el.querySelector('.gallery-count'), cap = el.querySelector('.gallery-cap'), total = el.querySelectorAll('.swiper-slide').length;
        // 지금 사진 앞뒤 두 장까지만 받는다(나머지는 data-src) + 사진 설명(CF_CAPS, 고른 손님 사진이 있는 호텔만)
        function show(k){
            [].forEach.call(el.querySelectorAll('img[data-src]'), function(img){
                var d = Math.abs(parseInt(img.parentNode.getAttribute('data-i'), 10) - k);
                if (Math.min(d, total - d) <= 2) { img.src = img.getAttribute('data-src'); img.removeAttribute('data-src'); }
            });
            if (cnt) cnt.textContent = (k + 1) + ' / ' + total;
            if (cap) { var c = ((window.CF_CAPS || [])[k] || [])[0]; cap.textContent = c || ''; cap.hidden = !c; }
        }
        new Swiper(el, {slidesPerView:1, spaceBetween:0, loop:true,
            pagination:{el: el.querySelector('.swiper-pagination'), clickable:true},
            observer:true, observeParents:true,
            on:{slideChange:function(){ show(this.realIndex); }}
        });
        show(0);
    });
    $('.review-slider, #detail .hotel-slider, .yt-slider').each(function(i, el){
        new Swiper(el, {slidesPerView:'auto', spaceBetween:12, observer:true, observeParents:true});
    });

    // F36 메뉴(바텀 시트) JS는 site_header() 공통 컴포넌트에 포함

    // 공유(.btn-share)는 js/engage.js 에서 처리 (OS 공유시트 + 카카오 인앱 폴백)

    // F16+F21+F31: 산출 기준(basis) ? 토글 — 가드 없는 블록에서 바인딩(항상 실행). 모바일 탭 확실성 위해 preventDefault
    $('#detail').on('click', '.basis-toggle', function(e){
        e.preventDefault();
        $('.disappear .basis-fold').toggleClass('is-open');
    });

    // F27: 상대시간 뱃지 — 클라이언트 계산(로드 시점 기준, 빌드 고정 아님). <7일 N일 전 / <35일 N주 전 / <12개월 N개월 전 / 그 외 N년 전
    window.CF_rel = function(iso){
        if (!iso) return '';
        var t = Date.parse(iso.length > 10 ? iso : iso + 'T00:00:00');
        if (isNaN(t)) return '';
        var days = Math.floor((Date.now() - t) / 86400000);
        if (days < 0) days = 0;
        if (days < 7) return (days || 0) + '일 전';
        if (days < 35) return Math.floor(days / 7) + '주 전';
        var mon = Math.floor(days / 30);
        if (mon < 12) return mon + '개월 전';
        return Math.floor(days / 365) + '년 전';
    };
    // 서버 렌더된 FAQ 미리보기 뱃지 채우기 (동적 시트 카드는 렌더 시 inline 처리)
    $('.rel-badge[data-d]').each(function(){ var s = window.CF_rel($(this).data('d')); if (s) $(this).text(s); });

    // ───── 빌드가 넣은 글 줄이기 (2026-12-25 사용자 피드백) — 빌드 스크립트를 고치게 되면 그쪽으로 옮기고 이 블록은 지운다 ─────
    //   ① 심각 리뷰 줄: '예약 전 꼭 확인하세요' 같은 권유 문구를 빼고 최대 2줄(기간 / 건수 묶음)  ② 항목 범례 안내문 3문장 → 1문장
    //   ③ '같이 갈 사람에게 보내기' 버튼 삭제(공유는 헤더 아이콘)  ④ 제휴 고지·의견 남기기는 푸터로
    (function(){
        $('#detail .disappear a.ev-row .ev-txt').each(function(){
            var $b = $(this).children('b'), head = this.firstChild;
            if (!$b.length || !head || head.nodeType !== 3) return;
            var $c = $('<span class="ev-cnt"></span>');
            $b.each(function(i){ if (i) $c.append(' · '); $c.append($('<span class="nw"></span>').append(this)); });
            $(this).empty().append($.trim(head.nodeValue) + ' ', $c);
        });
        var $n = $('#detail .stat-legend .note');
        if ($n.length > 1) $n.first().remove();
        $n.last().empty().attr('data-t', '벌레·곰팡이처럼 드문 문제는 리뷰 건수로 보여드려요');
        $('#detail .who-share').remove();
        var $f = $('#site-foot'), $e = $('#detail .det-end');
        if ($f.length && $e.length) { $f.prepend($e.find('.de-fb')); $f.find('.foot-note').after($e.find('.de-disc')); $e.remove(); }
    })();

    // ───── 날짜별 1박 가격 (2026-12, PRICE-WEEKEND-DESIGN.md) ─────
    //   자료 = data/pc/{pid}.json(구글 호텔 달력, 2인 1박 최저가). 분포·중간값은 앞쪽 90일(사이트 대표값과 같은 범위), 달력은 받은 날짜 전부.
    //   '유난히 비싼 날' = 같은 요일 묶음(평일·금·토) 중간값의 2배를 넘는 밤. 파일이 없으면 섹션을 만들지 않는다
    (function(){
        var next = document.querySelector('#detail #sec-next, #detail #sec-who, #detail #hotel-faq, #detail #sec-rev');
        if (!window.CF_PID || !next || !window.fetch) return;
        var DAY = 86400000, WD = ['일','월','화','수','목','금','토'];
        var G = [{k:'wd', t:'평일'}, {k:'fri', t:'금요일'}, {k:'sat', t:'토요일'}];
        function med(a, q){   // 정렬된 배열의 q 분위(사이 값은 직선 보간)
            var i = (a.length - 1) * q, f = Math.floor(i);
            return a[f] + (a[Math.min(f + 1, a.length - 1)] - a[f]) * (i - f);
        }
        function man(v){ return Math.max(1, Math.round(v / 10000)); }
        function rng(a, b){ a = man(a); b = man(b); return a === b ? '' : a + '~' + b + '만원'; }
        // 비교해 볼 만한 호텔: 위치·같은 날 가격·급이 비슷한 곳(scripts/price_pages.py가 고른다). 빌드가 넣은 글자 행을 사진 행으로 바꾼다.
        //   거리는 '이 호텔에서'가 기준 — 역 이름만으로는 가까운지 알 수 없다(2026-12-25 사용자 지적). 걸음 = 직선 × 1.3 ÷ 분속 67m
        function similar(L, near){
            var $n = $('#detail #sec-next'); if (!$n.length || L.length < 2) return;
            function e(s){ return String(s || '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;'); }
            $n.find('.head .desc').text(near ? '이 호텔과 위치·가격이 비슷한 곳이에요' : '이 호텔과 수준이 비슷한 곳이에요');
            $n.find('.hrows').html(L.map(function(o){
                var w = Math.max(1, Math.round(o.km * 1.3 / .067));
                var far = o.km == null ? e(o.at) : '이 호텔에서 ' + (w <= 30 ? '<b>걸어서 약 ' + w + '분</b>' : '<b>' + o.km.toFixed(1) + 'km</b>');
                var img = o.img ? '<img src="' + e(o.img) + '" alt="" width="96" height="96" loading="lazy" decoding="async">' : '';
                return '<li class="hrow hrow--photo"><span class="hrow-photo">' + img + '</span>'
                    + '<span class="hrow-body"><a class="hrow-name" href="../hotels/' + e(o.u) + '" data-ga="next_row">' + e(o.n) + '</a>'
                    + '<span class="hrow-meta">' + [far, e(o.st)].filter(Boolean).map(function(t){ return '<span class="nw">' + t + '</span>'; }).join(' · ') + '</span>'
                    + '<span class="hrow-meta">' + (o.pt ? '<span class="nw">' + e(o.pt).replace(/([\d.,~]+만원)/, '<b>$1</b>') + '</span> · ' : '') + '<span class="nw">실망 확률 <b>' + o.p + '%</b></span></span></span>'
                    + '<button type="button" class="btn-gray btn-sm cmp-btn hrow-cmp" data-cmp-id="' + e(o.id) + '" data-cmp-name="' + e(o.n) + '" data-cmp-img="' + e(o.img) + '" data-cmp-self="' + e(window.CF_PID) + '" data-off="비교" data-on="담김" data-ga="next_compare" aria-label="' + e(o.n) + ' 비교 담기"><span class="cmp-ico"></span><span class="cmp-t">비교</span></button></li>';
            }).join(''));
            $n.children('.btn-gray').remove();   // 섹션 끝 버튼 하나로는 어느 호텔과 비교할지 고를 수 없다 → 행마다 '+ 비교'(js/compare.js 비교함)
            if (window.CFCompare) CFCompare.render();
        }
        function grp(d){ var w = d.getUTCDay(); return w === 5 ? 'fri' : w === 6 ? 'sat' : 'wd'; }
        function md(d){ return (d.getUTCMonth() + 1) + '월 ' + d.getUTCDate() + '일'; }
        function times(r){ return r < 1.15 ? '' : r < 1.95 ? r.toFixed(1).replace('.0', '') + '배' : (Math.round(r * 2) / 2) + '배'; }

        // 추천 자료가 없는 호텔은 빌드가 넣은 행을 그대로 둔다: 긴 밑줄 링크('이 호텔과 ○○ 나란히 비교하기') → 섹션 끝 전폭 회색 버튼(UI-STANDARDS §18-5)
        $('#detail #sec-next .dn-foot a').attr('class', 'btn-gray btn-block').text('나란히 비교하기').unwrap();
        fetch('/data/pc/' + window.CF_PID + '.json').then(function(r){ return r.ok ? r.json() : null; }).then(function(D){
            if (D && D.sim) similar(D.sim, D.near);
            if (!D || !D.p) return;
            var t0 = Date.parse(D.s + 'T00:00:00Z'), now = new Date();
            var today = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate());
            var days = D.p.map(function(v, i){ var d = new Date(t0 + i * DAY); return {d: d, v: v, g: grp(d), base: i < D.b}; });
            G.forEach(function(g){
                g.on = days.filter(function(x){ return x.base && x.v && x.g === g.k; });
                var a = g.on.map(function(x){ return x.v; }).sort(function(p, q){ return p - q; });
                if (a.length >= 3) { g.m = med(a, .5); g.q1 = med(a, .25); g.q3 = med(a, .75); }
            });
            var S = {}; G.forEach(function(g){ S[g.k] = g; });
            if (!S.wd.m) return;
            days.forEach(function(x){ x.hi = !!(x.v && S[x.g].m && x.v > 2 * S[x.g].m); });
            var shown = G.filter(function(g){ return g.m; });
            var left = days.filter(function(x){ return x.d.getTime() >= today; });
            var his = left.filter(function(x){ return x.base && x.hi; });

            // 한 줄 결론: 요일에 따라 얼마나 다른가. 배수만 보라(데이터 강조)
            function x(r){ return '<b class="pcal-x-chart">' + r + '</b>'; }
            function nw(s){ return '<span class="nw">' + s + '</span>'; }
            var rf = S.fri.m ? times(S.fri.m / S.wd.m) : null, rs = S.sat.m ? times(S.sat.m / S.wd.m) : null, lead;
            if (rs === null) lead = '평일은 보통 ' + x(man(S.wd.m) + '만원') + '이에요';
            else if (!rs) lead = '토요일도 평일과 비슷한 값이에요';
            else if (rf === null) lead = nw('토요일은 평일의') + ' ' + nw('약 ' + x(rs) + '예요');
            else if (!rf) lead = nw('금요일은 평일과 비슷하고,') + ' ' + nw('토요일은 약 ' + x(rs) + '예요');
            else lead = nw('평일보다 금요일은 약 ' + x(rf) + ',') + ' ' + nw('토요일은 약 ' + x(rs) + '예요');

            // 요일별 띠: 회색 줄 = 전체 가격 폭(세 줄 같은 눈금) · 보라 띠 = 최저~최고 · 동그라미 = 보통(중간값) · 주황 점 = 유난히 비싼 날(띠에서 뺀다)
            var all = []; shown.forEach(function(g){ g.on.forEach(function(d){ all.push(d.v); }); });
            all.sort(function(p, q){ return p - q; });
            var lo = all[0], span = Math.max(1, all[all.length - 1] - lo), mid = med(all, .5);
            function px(v){ return ((v - lo) / span * 100).toFixed(2) + '%'; }
            var rows = shown.map(function(g){
                var n = g.on.filter(function(d){ return !d.hi; }).map(function(d){ return d.v; }), a = Math.min.apply(0, n), b = Math.max.apply(0, n);
                var dots = g.on.filter(function(d){ return d.hi; }).map(function(d){ return '<i class="pcal-dot" style="left:' + px(d.v) + '"></i>'; }).join('');
                return '<li class="pcal-row"><div class="pcal-rh"><span class="pcal-day">' + g.t + '</span><span class="pcal-rng">' + rng(a, b) + '</span>'
                    + '<span class="pcal-val">보통 <b>' + man(g.m) + '만원</b></span></div>'
                    + '<div class="pcal-track" aria-hidden="true"><span class="pcal-in"><i class="pcal-fill-chart" style="left:' + px(a) + ';right:calc(100% - ' + px(b) + ')"></i>'
                    + dots + '<i class="pcal-knob-chart" style="left:' + px(g.m) + '"></i></span></div></li>';
            }).join('');

            // 유난히 비싼 날: 누르면 달력이 그 달로 간다(비싼 순 8일까지, 날짜순)
            var top = his.slice().sort(function(p, q){ return q.v - p.v; }).slice(0, 8).sort(function(p, q){ return p.d - q.d; });
            var hiHtml = !his.length ? '' : '<h3 class="pcal-h">유난히 비싼 날</h3><div class="pcal-his">' + top.map(function(d){
                return '<button type="button" class="chip-go pcal-hi" data-day="' + d.d.toISOString().slice(0, 10) + '" data-ga="price_cal_hi"><i class="sdot is-warning"></i>'
                    + (d.d.getUTCMonth() + 1) + '/' + d.d.getUTCDate() + '(' + WD[d.d.getUTCDay()] + ') <b>' + man(d.v) + '만원</b></button>'; }).join('') + '</div>';

            var ob = new Date(D.o + 'T00:00:00Z');
            var $s = $('<div class="sect pcal" id="sec-price"><div class="head"><h2 class="title">날짜별 1박 가격</h2>'
                + '<div class="desc">' + nw(md(ob) + ' 조회 · 2인 1박 최저가') + ' · ' + nw('바뀔 수 있어요') + '</div></div>'
                + '<p class="pcal-lead">' + lead + '</p><ul class="pcal-rows">' + rows + '</ul>' + hiHtml + '<div class="pcal-cal"></div></div>');
            $s.insertBefore(next);

            // 달력: 이번 달부터 받은 날짜 끝까지 한 달씩. 칸 배경 = 이 호텔 석 달 중간값과의 차이(싸면 파랑 · 비슷하면 옅은 회색 · 비싸면 주황, 차이가 클수록 진하게)
            function heat(v){
                var r = Math.log(v / mid), up = r > 0, k = Math.min(1, Math.abs(r) / Math.log(up ? 2.5 : 1.5));
                return k < .15 ? '' : CF.rgba(up ? '--warning' : '--safe', +(.08 + k * (up ? .5 : .3)).toFixed(2));
            }
            var months = [], by = {};
            left.forEach(function(d){ var m = d.d.toISOString().slice(0, 7); if (!by[m]) { by[m] = []; months.push(m); } by[m].push(d); });
            months = months.filter(function(m){ return by[m].some(function(d){ return d.v; }); });
            if (!months.length) return;
            var mi = months.length > 1 && by[months[0]].length < 8 ? 1 : 0, $c = $s.find('.pcal-cal');   // 월말이면 다음 달부터 보여 준다
            function cal(pick){
                var m = months[mi], y = +m.slice(0, 4), mo = +m.slice(5), pad = new Date(Date.UTC(y, mo - 1, 1)).getUTCDay();
                var n = new Date(Date.UTC(y, mo, 0)).getUTCDate(), at = {}, h = '', i;
                by[m].forEach(function(d){ at[d.d.getUTCDate()] = d; });
                for (i = 0; i < pad; i++) h += '<td></td>';
                for (i = 1; i <= n; i++) {
                    if (i > 1 && (pad + i - 1) % 7 === 0) h += '</tr><tr>';
                    var v = at[i] && at[i].v, bg = v ? heat(v) : '';
                    h += '<td class="pcal-c' + (v ? (at[i].hi ? ' is-hi' : '') : ' is-none') + (pick === i ? ' is-pick' : '') + '"' + (bg ? ' style="background-color:' + bg + '"' : '') + '><span class="pcal-n">' + i + '</span>'
                        + '<span class="pcal-v' + (v >= 995000 ? ' is-long' : '') + '">' + (v ? man(v) + '<small>만</small>' : '–') + '</span></td>';
                }
                for (i = (pad + n) % 7; i && i < 7; i++) h += '<td></td>';
                $c.html('<div class="pcal-nav"><h3 class="pcal-m" aria-live="polite">' + y + '년 ' + mo + '월</h3>'
                    + '<button type="button" class="pcal-mv" data-mv="-1" data-ga="price_cal_prev" aria-label="이전 달"' + (mi ? '' : ' disabled') + '></button>'
                    + '<button type="button" class="pcal-mv is-next" data-mv="1" data-ga="price_cal_next" aria-label="다음 달"' + (mi < months.length - 1 ? '' : ' disabled') + '></button></div>'
                    + '<table class="pcal-t"><thead><tr>' + WD.map(function(w){ return '<th scope="col">' + w + '</th>'; }).join('') + '</tr></thead><tbody><tr>' + h + '</tr></tbody></table>'
                    + '<div class="pcal-scale"><span>싼 날</span><i class="pcal-bar" style="background-image:linear-gradient(90deg,' + CF.rgba('--safe', .5) + ',' + CF.tok('--surface') + ',' + CF.rgba('--warning', .7) + ')"></i><span>비싼 날</span></div>');
            }
            cal();
            $c.on('click', '.pcal-mv', function(){ var d = +this.getAttribute('data-mv'); mi = Math.max(0, Math.min(months.length - 1, mi + d)); cal(); $c.find('.pcal-mv').eq(d > 0 ? 1 : 0).focus(); });
            $s.on('click', '.pcal-hi', function(){ var d = this.getAttribute('data-day'), k = months.indexOf(d.slice(0, 7)); if (k < 0) return; mi = k; cal(+d.slice(8)); });

            // 첫 화면 '1박 가격' 줄과 가격 기준 시트에서 이 섹션으로
            $('#detail .info-price .ip-h').after('<a class="pcal-go" href="#sec-price" data-ga="price_cal_go">날짜별로 보기</a>');
        }).catch(function(){});
    })();

    // ───── 리뷰 근거 시트 (v3 §5-8 ①: A 페이지 시트 · H1 '청결 리뷰 11건' · PC 1032 2단, ←/→ 항목 이동) ─────
    //   모드 3개: is-cat(항목·소분류 칩) · is-dis(실망 리뷰 모아보기, PC 780) · is-faq(실전정보 근거, H3 질문 2줄, PC 780)
    //   열기·닫기·뒤로가기·ESC·포커스는 CF.sheet(js/backnav.js). 정렬 데이터 = 심각도 > 최신순
    if (!window.QDATA && !window.QDATA_URL) return;
    var $sheet = $("#ov-review"), curCat = null, curSub = null, krOnly = false, mode = 'cat';
    var qfull = false, qloading = false;   // R2 전체 인용문 로드 상태 (REVIEW-LAZYLOAD §C)

    function toast(msg){ CF.toast(msg); }   // 토스트 1벌(js/backnav.js)
    // 첫 '모두 보기'/한국인필터 시 호텔 전체 인용문 JSON을 R2에서 1회 fetch → QDATA 교체(이후 탭 전환 즉시)
    function loadFull(cb){
        if (qfull || !window.QFULL) { cb && cb(); return; }
        if (qloading) return;
        qloading = true; render();
        fetch(window.QFULL, {cache: 'force-cache'})
            .then(function(r){ return r.ok ? r.json() : Promise.reject(r.status); })
            .then(txFix).then(function(j){
                if (window.QCUT) Object.keys(j).forEach(function(c){ j[c] = (j[c] || []).filter(function(q){ return (q.d || '') >= window.QCUT; }); });
                window.QDATA = j; qfull = true; qloading = false; cb && cb(); })
            .catch(function(){ qloading = false; render(); toast('전체 리뷰를 불러오지 못했어요'); });
    }
    // R2에서 받는 전체 리뷰에도 빌드와 같은 번역 고침을 한다(scripts/hotel_facts.json text)
    function txFix(j){
        var fx = window.CF_TXFIX; if (!fx) return j;
        var s = JSON.stringify(j);
        fx.forEach(function(p){ s = s.split(JSON.stringify(p[0]).slice(1, -1)).join(JSON.stringify(p[1]).slice(1, -1)); });
        return JSON.parse(s);
    }
    // 임베드 인용문(카테고리당 40건)은 같은 사이트의 정적 JSON(data/q/{pid}.json) — 상세 HTML을 가볍게 하려고(구글 크롤 비용)
    // 2026-10-10 분리. 페이지가 뜬 뒤 미리 받아 두고, 받기 전에 팝업을 열면 '불러오는 중'을 보였다가 그린다.
    var qembed = null;
    function loadEmbed(){
        if (window.QDATA) return Promise.resolve();
        if (!qembed) qembed = fetch(window.QDATA_URL, {cache: 'force-cache'})
            .then(function(r){ return r.ok ? r.json() : Promise.reject(r.status); })
            .then(function(j){ if (!window.QDATA) window.QDATA = j; })
            .catch(function(){ qembed = null; if (!window.QDATA) window.QDATA = {}; });   // 실패해도 '리뷰 전체 보기'(R2)는 동작
        return qembed;
    }
    if (!window.QDATA) setTimeout(loadEmbed, 1200);

    function esc(s){ return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); }
    // 리뷰 팝업·FAQ 근거를 받는 동안: 돋보기로 들여다보는 작은 수달(살랑) + 문구 (2026-10-12, ds.css §v3 캐치플로 수달)
    function loadingLi(){ return '<li class="rs-loading">' + (window.CF && CF.mascot ? CF.mascot('peek', 'mascot--sm mascot--bob') : '') + '리뷰를 불러오는 중…</li>'; }
    function subKo(s){ return (window.QSUBKO && window.QSUBKO[s]) || s; }   // '동네 분위기' → '밤길·동네 분위기' 등 화면 표기
    function catKo(c){ return (window.CAT_KO && window.CAT_KO[c]) || c; }    // 표시만 순화, curCat은 내부키 유지
    function emph(s){ return esc(s).replace(/\*\*(.+?)\*\*/g, '<mark>$1</mark>').replace(/\*\*/g, ''); }   // 키워드 = 형광펜(--hl) + 잉크
    function langLabel(l){
        if (!l) return '';
        var M = {ko:'한국어', ja:'일본어', en:'영어'};
        if (M[l]) return M[l];
        if (l.indexOf('zh') === 0) return '중국어';
        return l.toUpperCase();
    }
    function fmtDate(d){ d = String(d||'').slice(0,10); return d ? d.replace(/-/g,'. ') : ''; }   // 'YYYY. MM. DD'(UI-STANDARDS §7) — FAQ 근거도 같은 표기
    // 리뷰 항목(§6-5): 작성자 16/600 + 심각도 태그 → 메타 14(별점·출처·언어) → 본문 16/1.5 → 날짜·소분류·상대시간 14 → 텍스트 링크 줄. 상자 없이 여백 32
    function item(o){
        var star = o.st ? '<span class="rv-star" role="img" aria-label="별점 ' + o.st + '점"><i style="width:' + (o.st*20) + '%"></i></span>' : '';
        var lang = langLabel(o.l);
        return '<li class="rv">'
            + '<div class="rv-top"><span class="rv-name">' + esc(o.n) + '</span>' + (o.g ? '<span class="rv-tag is-' + (o.g === '심각' ? 'danger' : 'warning') + '">' + o.g + '</span>' : '') + '</div>'
            + '<div class="rv-meta">' + star + '<span>' + esc(o.o) + '</span>' + (lang ? '<span>' + lang + ' 리뷰</span>' : '') + '</div>'
            + '<p class="rv-text clamp">' + o.text + '</p>'
            + '<div class="rv-date">' + esc(fmtDate(o.d)) + (o.s ? ' · ' + esc(subKo(o.s)) : '') + relSpan(o.d) + '</div>'
            // 아래 줄(2026-10-10): 왼쪽 '분류 오류 신고'(깃발 + 회색, 보조 행동) · 오른쪽 끝 '리뷰 원문 ⌄'(펼치면 전문 → 맨 아래 'Google에서 보기 ↗')
            //   펼칠 전문이 없으면 왼쪽에 바로 '출처에서 보기 ↗'
            + '<div class="rv-foot">' + (o.rep || '') + (o.full ? '<button type="button" class="rv-act rv-more rv-main" aria-expanded="false">리뷰 원문</button>' : origLink(o.u, o.o, 'rv-main')) + '</div>'
            + (o.full ? '<div class="rv-full" hidden>' + o.full + (o.u ? '<div class="rv-full-src">' + origLink(o.u, o.o) + '</div>' : '') + '</div>' : '')
            + '</li>';
    }
    function card(q){
        var full = '';
        if (q.l === 'ko') { if (q.of || q.tf) full = '<p class="rv-full-x">' + esc(q.of || q.tf) + '</p>'; }   // 한국어 리뷰: 번역 없이 전문만
        else {
            if (q.tf) full += '<p class="rv-full-t">번역</p><p class="rv-full-x">' + esc(q.tf) + '</p>';
            if (q.of && q.of !== q.tf) full += '<p class="rv-full-t">원문</p><p class="rv-full-x">' + esc(q.of) + '</p>';
        }
        return item({n: q.n, g: q.g, st: q.st, o: q.o, l: q.l, text: emph(q.q), d: q.d, s: q.s, u: q.u, rep: q.f ? repBtn(q) : '', full: full});
    }
    // 오분류 신고 버튼 (FEEDBACK-2610 §13, js/report.js) — 대분류는 소분류에서(실망 모아보기는 여러 항목이 섞임)
    function repBtn(q){
        var c = (window.QSUBCAT && window.QSUBCAT[q.s]) || (curCat !== '__dis__' ? curCat : '');
        return '<button type="button" class="rv-act rv-rep rep-btn" data-fid="' + esc(q.f) + '" data-cat="' + esc(c) + '" data-sub="' + esc(q.s) + '" data-grade="' + esc(q.g) + '">분류 오류 신고</button>';
    }
    // F32+F39: 원문 링크 — 라벨 통일 "리뷰 원문 보기", 목적지는 저장 URL 그대로. URL 빈값이면 미출력
    function origLink(u, src, cls){   // 출처 사이트로 — 'Google에서 보기 ↗'(출처 이름이 없으면 '원래 사이트에서 보기')
        if (!u) return '';
        return '<a class="rv-act rv-src' + (cls ? ' ' + cls : '') + '" href="' + esc(u) + '" target="_blank" rel="noopener">' + (src ? esc(src) + '에서 보기' : '원래 사이트에서 보기') + ' ↗</a>';
    }
    // F27: 날짜 옆 상대 시간 (동적 렌더 — 로드시점 계산)
    function relSpan(d){ var s = window.CF_rel ? window.CF_rel(String(d||'').slice(0,10)) : ''; return s ? ' · ' + s : ''; }

    // 실망 리뷰만(근거 줄): 전 카테고리 카드 중 심각 또는 재방문·추천 거부(rf) 리뷰를 리뷰 단위(r)로 묶는다 — 근거 줄 M건과 같은 집합
    function disList(){
        var seen = {}, out = [];
        Object.keys(window.QDATA || {}).forEach(function(c){
            (window.QDATA[c] || []).forEach(function(q){
                if (!(q.g === '심각' || q.rf)) return;
                var k = q.r || (q.n + '|' + q.d + '|' + q.o);
                if (seen[k]) { if (q.g === '심각' && seen[k].g !== '심각') { out[out.indexOf(seen[k])] = q; seen[k] = q; } return; }
                seen[k] = q; out.push(q);
            });
        });
        out.sort(function(a, b){ return ((b.g === '심각') - (a.g === '심각')) || (b.d > a.d ? 1 : b.d < a.d ? -1 : 0); });
        return out;
    }
    function setMode(m){
        mode = m;
        $sheet.removeClass('is-cat is-dis is-faq').addClass('is-' + m).attr('aria-labelledby', m === 'faq' ? 'rs-ft' : 'rs-t');
    }
    function renderDis(){
        var list = disList();
        if (krOnly) list = list.filter(function(q){ return q.l === 'ko'; });
        var M = (window.QDIS && window.QDIS.n) || 0;
        $('#sheet-cat').text('실망');
        $('#sheet-cnt').text(qloading ? '불러오는 중…' : (!krOnly && qfull && M && M !== list.length) ? M + '건 중 ' + list.length + '건' : list.length + '건');
        $('#sheet-list').html(list.map(card).join('') || (qloading ? loadingLi() : '<li class="rs-empty">실망 리뷰가 없어요</li>'));
        $('#sheet-chips').html('<p class="rs-note">심각한 문제를 겪었거나, 불만과 함께 다시 안 가겠다고 한 리뷰예요</p>');
        $('#sheet-kr').toggleClass('on', krOnly).attr('aria-pressed', krOnly ? 'true' : 'false');
        after();
    }
    function render(){
        if (!window.QDATA) { $('#sheet-list').html(loadingLi()); after(); return; }
        if (curCat === '__dis__') return renderDis();
        var T = (window.QTOTAL && window.QTOTAL[curCat]) || null;
        var base = (window.QDATA[curCat] || []);
        var list = krOnly ? base.filter(function(q){ return q.l === 'ko'; }) : base;
        var filtered = curSub ? list.filter(function(q){ return q.s === curSub; }) : list;
        // 건수: 전체언어 & 미로드 상태면 실제 총건수(QTOTAL), 그 외(로드완료·한국인필터)는 현재 리스트 기준
        var useReal = (!qfull && !krOnly && T);
        function cnt(sub){
            if (useReal) return sub ? (T.s[sub] || 0) : T.t;
            return (sub ? list.filter(function(q){ return q.s === sub; }) : list).length;
        }
        $('#sheet-cat').text(catKo(curCat));
        $('#sheet-cnt').text(cnt(curSub) + '건');
        $('#rs-h').text(catKo(curCat) + ' 리뷰 ' + cnt(curSub) + '건');
        var cards = filtered.map(card).join('');
        // 모두 보기: 아직 전체 로드 전이고 임베드가 실제 총건보다 적으면 목록 끝에 회색 버튼 '청결 리뷰 11건 모두 보기'
        var more = '';
        if (!qfull && T && base.length < T.t) {
            more = '<li class="rs-more"><button type="button" class="btn-gray rs-more-btn"' + (qloading ? ' disabled' : '') + '>'
                 + (qloading ? '불러오는 중…' : esc(curSub ? subKo(curSub) : catKo(curCat)) + ' 리뷰 ' + cnt(curSub) + '건 모두 보기') + '</button></li>';
        }
        $('#sheet-list').html((cards ||
            '<li class="rs-empty">' + (krOnly ? '이 항목엔 한국어 리뷰가 없어요' : '이 불만을 언급한 리뷰가 없어요') + '</li>') + more);
        var subs = window.QSUBS[curCat] || [];
        var chips = ['<button type="button" class="chip-view rs-chip' + (!curSub ? ' on' : '') + '" data-sub="" aria-pressed="' + !curSub + '">전체 ' + cnt(null) + '</button>'];
        subs.forEach(function(s){
            var n = cnt(s);
            if (!n) return;
            chips.push('<button type="button" class="chip-view rs-chip' + (curSub === s ? ' on' : '') + '" data-sub="' + esc(s) + '" aria-pressed="' + (curSub === s) + '">' + esc(subKo(s)) + ' ' + n + '</button>');
        });
        $('#sheet-chips').html(chips.join(''));
        $('#sheet-kr').toggleClass('on', krOnly).attr('aria-pressed', krOnly ? 'true' : 'false');
        after();
    }
    function after(){ renderTabs(); renderSide(); $sheet.find('.rs-body').scrollTop(0); CF.sheet.update($sheet[0]); }
    function catN(c){ var T = window.QTOTAL && window.QTOTAL[c]; return T ? T.t : ((window.QDATA && window.QDATA[c]) || []).length; }
    // 모바일 항목 전환 = 밑줄 탭 줄(옛 ‹ › 원형 버튼 대체). 리뷰가 있는 항목만
    function renderTabs(){
        if (mode !== 'cat') { $('#rs-tabs').empty(); return; }
        $('#rs-tabs').html(Object.keys(window.QSUBS).filter(function(c){ return c === curCat || catN(c); }).map(function(c){
            var on = c === curCat;
            return '<button type="button" class="rs-tab' + (on ? ' on' : '') + '" role="tab" aria-selected="' + on + '" data-cat="' + esc(c) + '">' + esc(catKo(c)) + '</button>';
        }).join(''));
        var t = $('#rs-tabs .rs-tab.on')[0];
        if (t) t.parentNode.scrollLeft = Math.max(0, t.offsetLeft - 24);
    }
    // PC 왼쪽 열: 호텔명 + 항목 6행(점 + 이름 + 결론 + 건수) — 누르면 그 항목 리뷰로 (Airbnb 리뷰 팝업 패턴)
    function renderSide(){
        if (mode !== 'cat') return;
        var Q = window.QCAT || {};
        function vlab(v){ return v < 25 ? '거의 없음' : v < 45 ? '적은 편' : v < 55 ? '평균 수준' : v < 70 ? '많은 편' : '많음'; }   // cat_verdict와 같은 구간
        var rows = Object.keys(window.QSUBS).map(function(c){
            var n = catN(c);
            var sc = Q[c] || [0, 'safe'];
            var chip = window.QCHIP && window.QCHIP[c];          // 칩 전용 대분류(안전): 점수 대신 심각 건수 문구
            if (chip) sc = [0, chip[1] === 'alert' ? 'danger' : 'safe'];
            return '<button type="button" class="ss-cat' + (c === curCat ? ' is-on' : '') + '" data-cat="' + esc(c) + '"' + (n ? '' : ' disabled') + ' aria-pressed="' + (c === curCat) + '">'
                + '<span class="ss-dot is-' + sc[1] + '"></span>'
                + '<span class="ss-name">' + esc(catKo(c)) + '</span>'
                + '<span class="ss-score">' + (chip ? esc(chip[0]) : '불만 ' + vlab(sc[0])) + '</span>'
                + '<span class="ss-cnt">' + n + '건</span></button>';
        }).join('');
        var hn = (window.CF_HOTEL && window.CF_HOTEL.name) || '';
        $('#sheet-side').html((hn ? '<p class="ss-hotel">' + esc(hn) + '</p>' : '')
            + '<p class="ss-sub">항목을 고르면 ' + esc(window.QPER || '최근 1년') + ' 리뷰 중 그 불만이 언급된 리뷰만 보여드려요</p>'
            + '<div class="ss-list">' + rows + '</div>'
            + '<p class="ss-note">불만 정도는 후쿠오카 호텔 평균과 비교한 결과예요 · 인용문은 리뷰 원문 발췌이며 작성자 이름은 가렸어요</p>');
    }
    function show(opener){
        CF.sheet.open($sheet[0], {opener: opener, focus: mode === 'faq' ? '#rs-ft' : '#rs-t',
            keys: function(d){ if (mode === 'cat') shift(d); }});   // PC ←/→ 항목 이동(UI-STANDARDS §13)
    }
    // F28: FAQ 근거 = 리뷰 항목과 같은 모양(이름·별점·출처·언어·인용·날짜+상대시간·원문링크·번역 펼치기). 심각도는 해당 없음
    function faqCard(e){
        return item({n: e.n || '투숙객', st: parseInt(e.st, 10) || 0, o: e.o || 'Google', l: e.l, text: e.qh || emph(e.q), d: e.d, u: e.u,
                     full: e.tf ? (e.l === 'ko' ? '' : '<p class="rv-full-t">번역</p>') + '<p class="rv-full-x">' + esc(e.tf) + '</p>' : ''});   // qh = 서버 하이라이트 HTML(F23)
    }
    // FAQ-LAZYLOAD: 근거 시트 소스 = R2 faq_reviews/{pid}.json (토픽별 최근1년 매칭 전체, 토픽당 최대 60건).
    // 전체 JSON 1회 fetch 후 캐싱(토픽 전환 시 재요청 없음). 실패/CORS 시 인라인 FAQEVID 폴백 — 빈 시트 금지.
    var faqFull = null, faqFetchP = null, faqSeq = 0;
    function maskName(s){
        s = String(s || '').trim();
        return s ? Array.from(s)[0] + '**' : '투숙객';
    }
    // R2 카드(rn 원명) → faqCard 입력형 변환. rn은 반드시 마스킹(LEGAL §3). qh 없음 → faqCard가 emph(q)로 렌더.
    function faqNorm(r){
        return {n: maskName(r.rn), st: r.st, o: r.o || 'Google', u: r.u || '',
                l: r.l || '', q: r.q || '', d: r.d || '', tf: r.tf || ''};
    }
    function faqFetch(){
        if (faqFetchP) return faqFetchP;
        if (!window.CF_FAQR) return Promise.reject();
        faqFetchP = fetch(window.CF_FAQR, {cache: 'force-cache'})
            .then(function(r){ return r.ok ? r.json() : Promise.reject(r.status); })
            .then(txFix).then(function(j){
                var drop = window.CF_FAQDROP || [];   // 다른 이야기로 확인된 근거(scripts/hotel_facts.json drop)
                if (drop.length) Object.keys(j).forEach(function(k){
                    var t = j[k]; if (!t || !t.r) return;
                    var r = t.r.filter(function(x){ return !drop.some(function(d){ return String(x.q || '').indexOf(d) >= 0; }); });
                    if (t.n) t.n -= t.r.length - r.length;
                    t.r = r;
                });
                faqFull = j; return j; })
            .catch(function(e){ faqFetchP = null; return Promise.reject(e); });
        return faqFetchP;
    }
    // H3 정보형 머리: 질문(최대 2줄) + '리뷰 12건 · 최근 1년 투숙객 리뷰'
    function faqList(topic, q, cnt, cards){
        $('#rs-ft').text(q || '');
        $('#rs-fs').text(cnt ? '리뷰 ' + cnt + '건 · 최근 1년 투숙객 리뷰' : '');
        $('#sheet-list').html(cards || '<li class="rs-empty">리뷰 근거가 없어요</li>');
        $sheet.find('.rs-body').scrollTop(0);
        CF.sheet.update($sheet[0]);
    }
    function faqRender(topic, q){
        var t = faqFull && faqFull[topic];
        if (t && t.r && t.r.length) {
            faqList(topic, q, t.n || t.r.length, t.r.map(faqNorm).map(faqCard).join(''));
        } else {
            if (!window.FAQEVID && window.FAQEVID_URL) {   // 폴백 근거 8개도 같은 사이트 정적 JSON — R2 실패 때만 받는다(2026-10-10)
                fetch(window.FAQEVID_URL).then(function(r){ return r.ok ? r.json() : {}; })
                    .catch(function(){ return {}; })
                    .then(function(j){ window.FAQEVID = j || {}; faqRender(topic, q); });
                return;
            }
            var list = (window.FAQEVID && window.FAQEVID[topic]) || [];   // 폴백: 근거 8개
            faqList(topic, q, list.length, list.map(faqCard).join(''));
        }
    }
    function faqOpen(topic, q, opener){
        setMode('faq');
        $('#sheet-chips').empty(); $('#rs-tabs').empty();
        var seq = ++faqSeq;   // 로딩 중 토픽 전환/재오픈 시 낡은 응답 렌더 방지
        if (faqFull) faqRender(topic, q);
        else {
            faqList(topic, q, 0, loadingLi());
            faqFetch()
                .then(function(){ if (seq === faqSeq) faqRender(topic, q); })
                .catch(function(){ if (seq === faqSeq) faqRender(topic, q); });
        }
        show(opener);
    }
    $(document).on('click', '[data-act="faq-more"]', function(){ faqOpen($(this).data('topic'), $(this).data('q'), this); });
    // 비교 화면 '드물지만 치명적인 리뷰' 건수 → hotels/{slug}#rv=벌레 : 들어오자마자 그 소분류 리뷰 시트(2026-10-10)
    (function(){
        var m = /^#rv=(.+)$/.exec(location.hash), rv = new URLSearchParams(location.search).get('rv');   // 옛 ?rv= 링크도 계속 연다
        if (!rv && m) { try { rv = decodeURIComponent(m[1]); } catch (e) { rv = null; } }
        var cat = rv && window.QSUBCAT && window.QSUBCAT[rv];
        if (cat) setTimeout(function(){ open(cat, rv); }, 0);
    })();
    function open(cat, sub, opener){
        setMode('cat');
        curCat = cat; curSub = sub || null; krOnly = false;
        render();
        if (!window.QDATA) loadEmbed().then(render);
        show(opener);
    }
    function openDis(opener){
        setMode('dis');
        curCat = '__dis__'; curSub = null; krOnly = false;
        if (!qfull) loadFull(render); else render();   // 임베드는 카테고리당 40건 상한 → 전체 파일 먼저
        show(opener);
    }
    $(document).on('click', '.ev-row[data-dis]', function(){ openDis(this); });
    $(document).on('click', '.stat-count.has-reviews', function(){
        open($(this).data('cat'), $(this).data('sub'), this);
    });
    $(document).on('click', '[data-act="rv-more"]', function(){ open($(this).data('cat'), null, this); });
    // 한눈에 보기 '걸리는 점·괜찮은 점' 항목(.gl-item) → 그 카테고리(·소분류) 리뷰 시트 (UX-2611: 결론 줄을 누르던 데드 클릭을 근거 열람으로)
    $(document).on('click', '.gl-item[data-cat]', function(){
        var c = $(this).data('cat'), s = $(this).data('sub') || null;
        open(c, s, this);
        if (typeof gtag === 'function') gtag('event', 'glance_item', {cat: c, sub: s || ''});
    });
    $sheet.on('click', '.rs-more-btn', function(){ loadFull(render); });
    $sheet.on('click', '.rs-chip', function(){ curSub = $(this).data('sub') || null; render(); });
    // 한국인 리뷰만: 정확한 한국어 총건 위해 미로드 상태면 전체 먼저 로드
    $sheet.on('click', '#sheet-kr', function(){
        krOnly = !krOnly;
        if (krOnly && !qfull) loadFull(render); else render();
    });
    var CATLIST = Object.keys(window.QSUBS);
    function shift(dir){
        var i = (CATLIST.indexOf(curCat) + dir + CATLIST.length) % CATLIST.length;
        curCat = CATLIST[i]; curSub = null; render();
    }
    $sheet.on('click', '.ss-cat, .rs-tab', function(){ curCat = $(this).data('cat'); curSub = null; render(); });
    $sheet.on('click', '.rv-more', function(){
        var $b = $(this), $li = $b.closest('.rv'), $full = $li.find('.rv-full');
        var opened = !$full.prop('hidden');
        $full.prop('hidden', opened);
        $b.toggleClass('is-open', !opened).attr('aria-expanded', !opened);
        $li.find('.rv-text').toggleClass('clamp', opened);
    });
});

// ───── 소셜 후기 (SOCIAL): 네이버 블로그 시트 + 유튜브 lite-embed ─────
$(function(){
    // 블로그: 카드 탭 → 페이지 시트 iframe (원본 그대로, X·딤·뒤로가기로 즉시 복귀 — CF.sheet)
    var bs = document.getElementById("ov-blog");
    $(document).on('click', '.nb-card', function(){
        if (!bs) return;
        var u = $(this).data('url'), t = $(this).data('title');
        if (typeof gtag === 'function') {
            var hh = window.CF_HOTEL || {};
            gtag('event', 'blog_open', {hotel_name: hh.name || '', hotel_id: hh.pid || '', blog_url: u});
        }
        $('#bs-link').attr('href', u);
        CF.sheet.open(bs, {opener: this, onClose: function(){ setTimeout(function(){ $('#bs-frame').attr('src', 'about:blank'); }, 250); }});
        $('#bs-frame').attr({src: u, title: t || '네이버 블로그 후기'});   // 시트를 연 뒤에(열 때 body 끝으로 옮기면 iframe이 다시 읽힘)
    });
    // 블로그 더보기: 숨긴 카드 전체 펼침 (기본 3 → 최대 9)
    $(document).on('click', '[data-act="nb-more"]', function(){
        $('.nb-card.nb-hidden').removeClass('nb-hidden');
        $(this).remove();
    });
});   // 유튜브 카드(.yt-card) 재생은 js/common.js — 첫 화면·허브 맨 위 영상과 같이 쓴다(2026-12-25)

// ───── 리스크 아코디언 + 레이더 칩 + 한국인 필터 (§2-e·§3-b·§4·§5) ─────
$(function(){
    var $sect = $('#risk-detail');
    if (!$sect.length) return;

    // ── 월별 불만 리뷰 비율 라인차트 공통 생성 헬퍼 (카테고리·전체 공용) ──
    function makeTrendChart(canvasId, d){
        var el = document.getElementById(canvasId); if (!el || !window.Chart || !d) return;
        Chart.defaults.font.size = 14;
        var ctx = el.getContext('2d');
        var gW = ctx.createLinearGradient(0,0,0,130); gW.addColorStop(0,CF.rgba('--warning',.22)); gW.addColorStop(1,CF.rgba('--warning',.02));
        var gC = ctx.createLinearGradient(0,0,0,130); gC.addColorStop(0,CF.rgba('--danger',.22)); gC.addColorStop(1,CF.rgba('--danger',.02));
        var n = d.m.length, pr = Array(n).fill(0); pr[n-1] = 3;
        new Chart(ctx, {type:'line', data:{labels:d.m, datasets:[
            {label:'심각', data:d.c, borderColor:CF.tok('--danger'), backgroundColor:gC, fill:'origin', tension:.35, borderWidth:2, pointRadius:pr, pointBackgroundColor:CF.tok('--danger'), stack:'risk'},
            {label:'주의', data:d.w, borderColor:CF.tok('--warning'), backgroundColor:gW, fill:'-1', tension:.35, borderWidth:2, pointRadius:pr, pointBackgroundColor:CF.tok('--warning'), stack:'risk'},
            {label:'후쿠오카 평균', data:d.a, borderColor:CF.tok('--ink-4'), borderDash:[4,4], borderWidth:1.5, pointRadius:0, fill:false, tension:.35, stack:'avg'}]},
          options:{responsive:true, maintainAspectRatio:false, interaction:{mode:'index', intersect:false},
            plugins:{legend:{display:false}, tooltip:{displayColors:false, backgroundColor:CF.tok('--surface-card'), titleColor:CF.tok('--ink'), bodyColor:CF.tok('--ink-3'),
                borderColor:CF.tok('--line-strong'), borderWidth:1, cornerRadius:10, padding:10, footerColor:CF.tok('--ink'), footerFont:{weight:'bold'},
                callbacks:{label:function(t){return t.dataset.label+' '+t.parsed.y.toFixed(1)+'%';},
                    footer:function(items){var s=0; items.forEach(function(it){if(it.dataset.stack==='risk') s+=it.parsed.y;}); return '합계 '+s.toFixed(1)+'%';}}}},
            scales:{x:{grid:{display:false}, ticks:{font:{size:13}, color:CF.tok('--ink-3'), maxRotation:0, autoSkip:true, maxTicksLimit:7}},
                    y:{beginAtZero:true, stacked:true, grid:{color:CF.tok('--line')}, border:{display:false},
                       ticks:{font:{size:13}, color:CF.tok('--ink-3'), maxTicksLimit:4, callback:function(v){return v+'%';}}}}}});
    }


    // F7+F24: 월별 트렌드 폴드(전체·카테고리 공용) — 기본 접힘, 펼칠 때 1회 지연 렌더(0폭 canvas 함정 회피)
    var allTrendInited = false;
    var trendInited = {};
    $('#detail').on('click', '.trend-fold-btn', function(){
        var $fold = $(this).closest('.trend-fold');
        $fold.toggleClass('is-open');
        if (!$fold.hasClass('is-open') || !window.TRENDC || !window.Chart) return;
        if ($fold.find('#cat-trend-all').length) {
            if (!allTrendInited && TRENDC['all']) { allTrendInited = true; makeTrendChart('cat-trend-all', TRENDC['all']); }
            return;
        }
        var ci = $fold.data('ci');
        if (ci !== undefined && !trendInited[ci] && TRENDC[ci]) {
            trendInited[ci] = 1; makeTrendChart('cat-trend-'+ci, TRENDC[ci]);
        }
    });

    // 아코디언 재오픈 시: 이미 펼쳐둔 폴드가 있는데 차트 미생성이면 보완 초기화 (F24 가드)
    function initCatTrend($item){
        var $fold = $item.find('.trend-fold.is-open'); if (!$fold.length) return;
        var ci = $fold.data('ci'); if (ci === undefined || trendInited[ci] || !window.TRENDC || !window.Chart || !TRENDC[ci]) return;
        trendInited[ci] = 1;
        makeTrendChart('cat-trend-'+ci, TRENDC[ci]);
    }

    // 아코디언 토글 (헤더 클릭). sticky 스택은 CSS가 담당.
    $sect.on('click', '.risk-acc-head', function(){
        var $item = $(this).closest('.risk-acc-item');
        $item.toggleClass('is-open');
        if ($item.hasClass('is-open')) { initCatTrend($item); if (window.CF_qmore) CF_qmore($item[0]); }   // 펼칠 때만 init
    });

    // F12 FAQ 필터 탭: 그룹별 카드 표시 토글 (전체=data-g 빈값)
    $('#hotel-faq').on('click', '.faq-tab', function(){
        var g = String($(this).data('g') || '');
        $('#hotel-faq .faq-tab').removeClass('is-on');
        $(this).addClass('is-on');
        $('#hotel-faq .faq-card, #hotel-faq .faq-loc').each(function(){
            $(this).toggle(!g || $(this).data('group') === g);
        });
    });
    // UX-2611 C: '리뷰 수치'(별점 분포·한국인 리뷰) 접힘 → 펼침. 클릭은 [data-ga] 공통 핸들러가 detail_click(numfold)로 센다
    $('#detail').on('click', '[data-act="numfold"]', function(){
        var b = document.getElementById('numfold-body'), open = b.hidden;
        b.hidden = !open;
        $(this).attr('aria-expanded', open ? 'true' : 'false').text(open ? '수치 접기' : '수치 펼쳐 보기');
        if (open && window.CF_qmore) window.CF_qmore(b);
    });
    // F18 FAQ 카드 접힘/펼침 — Q줄 클릭은 토글(펼침 상태에서 접기 가능)
    $('#hotel-faq').on('click', '.faq-q', function(e){
        $(this).closest('.faq-card').toggleClass('is-open');
        e.stopPropagation();   // 카드 레벨 핸들러 중복 방지
    });
    // F29 접힘 상태 = 카드 박스 전체가 클릭 영역. 펼친 상태에선 내부 인터랙션(더보기·링크) 보존
    $('#hotel-faq').on('click', '.faq-card', function(){
        if (!$(this).hasClass('is-open')) $(this).addClass('is-open');
    });

    // 특정 카테고리 열고 그 위치로 스크롤 (칩·캔버스 공용)
    function openAndScroll(id){
        var $item = $('#' + id);
        if (!$item.length) return;
        $item.addClass('is-open');
        initCatTrend($item); if (window.CF_qmore) CF_qmore($item[0]);
        // 이동 오프셋(탭 48 + 헤더 숨김/보임)은 상세 공용 CF_jump가 계산(DETAIL_TABS_JS)
        window.CF_jump($item[0], 8);
    }
    // 실망 확률 근거 줄('심각 리뷰 벌레 3건' 등) → 해당 카테고리 아코디언을 열고 그 소분류 행으로 스크롤·잠시 강조
    $('#detail').on('click', '.ev-row[data-target]', function(e){
        e.preventDefault();
        var t = String($(this).data('target') || ''), sub = String($(this).data('sub') || '');
        var $item = $('#' + t); if (!$item.length) return;
        $item.addClass('is-open'); initCatTrend($item); if (window.CF_qmore) CF_qmore($item[0]);
        var $row = sub ? $item.find('.stat-row').filter(function(){ return $(this).attr('data-sub') === sub; }).first() : $();
        var $to = $row.length ? $row : $item;
        setTimeout(function(){   // 본문(display:none → block)이 그려진 뒤에 위치를 재야 행 좌표가 맞는다
            window.CF_jump($to[0], 8);
            if ($row.length) { $row.addClass('is-flash'); setTimeout(function(){ $row.removeClass('is-flash'); }, 2200); }
        }, 60);
    });
    // 레이더 캔버스 클릭 → nearest 카테고리 아코디언 열기
    var chartEl = document.getElementById('radar');
    if (chartEl && window.Chart) {
        chartEl.addEventListener('click', function(e){
            var ch = (Chart.getChart && Chart.getChart(chartEl)) || null;
            if (!ch) return;
            var pts = ch.getElementsAtEventForMode(e, 'nearest', {intersect:false}, true);
            if (!pts || !pts.length) return;
            var idx = pts[0].index;                 // CATS 원본 인덱스와 동일 순서
            openAndScroll('risk-' + idx);
        });
    }

    // 초기 열림(1위) 카테고리 차트 즉시 init
    initCatTrend($sect.find('.risk-acc-item.is-open'));
});

