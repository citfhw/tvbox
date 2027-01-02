import 'assets://js/lib/crypto-js.js';
var __ESM_SPIDER__ = null;
/* ═══ 多端兼容垫片（2027-01-02 · OK影视 5.1.6 + CupO-X 双端） ═══
 * · OK影视 的 req(url, opts) 同步返回 {code,headers,content}，CupO-X 的 req 返回 Promise；
 *   这里统一返回 Promise（.then / await 两端都成立），响应头补一份小写别名（HTTP/1.1 的 Set-Cookie 也能命中）。
 * · OK影视 只认 opts.timeout（毫秒），第 3 参 timeout 被忽略；CupO-X 的 opts.timeout 秒/毫秒皆可。
 *   这里把第 3 参并入 opts.timeout，并把 ≤1000 的值按秒折算成毫秒。 */
var __reqRaw = req;
function __req(url, opts, timeoutMs) {
    var o = (opts && typeof opts === 'object') ? opts : {};
    var t = Number(o.timeout), t3 = Number(timeoutMs);
    if (!(t > 0)) t = 0;
    if (!(t3 > 0)) t3 = 0;
    if (t > 0 || t3 > 0) {
        var use = t > 0 ? t : t3;
        if (use <= 1000) use = use * 1000;
        if (o.timeout !== use) {
            var c = {};
            for (var k in o) c[k] = o[k];
            c.timeout = use;
            o = c;
        }
    }
    function norm(x) {
        try {
            if (x && x.headers && typeof x.headers === 'object') {
                for (var hk in x.headers) {
                    var lk = String(hk).toLowerCase();
                    if (lk !== hk && x.headers[lk] === undefined) x.headers[lk] = x.headers[hk];
                }
            }
        } catch (e) { }
        return x;
    }
    var r = __reqRaw(url, o);
    if (r && typeof r.then === 'function') return r.then(norm);
    return Promise.resolve(norm(r));
}

// CupO-X（CatVodOpen 猫源）：片库 4k01.pianku.online（2026-12-31 改版结构）
// 由 py/[高清]片库.py 转换：
//   - 首次访问偶发 PoW 人机验证（/turnstile_gate.php）：sha256(salt:nonce) 前
//     bits 位为 0，用 CryptoJS.SHA256 求解后 POST 回传（实测 bits=14，毫秒级）；
//   - 自营/资源站线路可拿直链 m3u8（parse:0），官方线路返回网页（parse:1）；
//   - CupO-X 只传 by/class/area/year 四个键，映射：class→sub(子分类)、
//     area→地区、year→年份、by→genre(类型)；player(线路)/sort 不下发。
(function () {
  'use strict';

  var HOST = 'https://4k01.pianku.online';
  var UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';

  var KINDS = ['电影', '电视剧', '动漫', '综艺', '普通短剧', 'AI漫剧', '漫剧',
    '纪录片', '体育赛事', '影视解说', '预告片'];

  var SUBS = {
    '电影': ['剧情片', '喜剧片', '动作片', '恐怖片', '动画电影', '爱情片', '科幻片', '惊悚片',
      '其他电影', '战争片', '犯罪片', '悬疑片', '奇幻片', '冒险片', '家庭片', '音乐片',
      '传记片', '武侠片', '历史片', '西部片', '运动片', '歌舞片', '古装片', '灾难片'],
    '电视剧': ['内地剧', '欧美剧', '日剧', '韩剧', '香港剧', '东南亚剧', '台湾剧', '其他剧集',
      '拉美剧', '印度剧', '土耳其剧', '国产剧'],
    '动漫': ['中国动漫', '日本动漫', '其他动漫', '欧美动漫', '少儿动漫', '韩国动漫', '东南亚动漫'],
    '综艺': ['大陆综艺', '欧美综艺', '中国综艺', '韩国综艺', '香港综艺', '其他综艺', '台湾综艺',
      '演唱会', '日本综艺', '东南亚综艺'],
    '普通短剧': ['其他短剧', '现代都市短剧', '古装仙侠短剧', '女频恋爱短剧', '反转爽剧',
      '年代穿越短剧', '脑洞悬疑短剧'],
    'AI漫剧': ['AI漫剧', 'AI短剧', 'AI动态漫画'],
    '漫剧': ['普通漫剧', '动态漫画'],
    '纪录片': ['纪录电影', '纪录剧集'],
    '体育赛事': ['足球', '篮球', '台球', '网球', '其他赛事'],
    '影视解说': ['电影解说', '其他解说', '剧集解说', '动漫解说'],
    '预告片': ['电影预告', '动漫预告', '综艺预告', '剧集预告'],
  };

  var LINE_RANK = { jlm3u8: 0, mjzy: 1, jlplayer: 2, rrmj: 3 };

  // ---------- 传输层：cookie 罐 + PoW 过关 ----------
  var cookieJar = {};

  function cookieHeader() {
    var parts = [];
    for (var k in cookieJar) parts.push(k + '=' + cookieJar[k]);
    return parts.join('; ');
  }

  function absorbCookies(res) {
    var sc = res && res.headers ? res.headers['set-cookie'] : null;
    if (!sc) return;
    var arr = Array.isArray(sc) ? sc : String(sc).split(/,(?=[^;]+?=)/);
    for (var i = 0; i < arr.length; i++) {
      var pair = String(arr[i]).split(';')[0].trim();
      var eq = pair.indexOf('=');
      if (eq > 0) cookieJar[pair.slice(0, eq).trim()] = pair.slice(eq + 1).trim();
    }
  }

  async function rawReq(url, opts) {
    var o = opts || {};
    var headers = { 'User-Agent': UA, 'Accept-Language': 'zh-CN,zh;q=0.9' };
    var key;
    var extra = o.headers || {};
    for (key in extra) if (extra[key]) headers[key] = String(extra[key]);
    if (Object.keys(cookieJar).length) headers['Cookie'] = cookieHeader();
    var reqOpts = { method: o.method || 'GET', headers: headers, timeout: 15 };
    if (o.data !== undefined) { reqOpts.data = o.data; reqOpts.postType = o.postType || (o.method === 'POST' ? 'json' : 'form'); }
    var res = await __req(url, reqOpts);
    absorbCookies(res);
    return { code: (res && res.code) || 0, text: String((res && res.content) || '') };
  }

  function isGate(html) {
    return (html.indexOf('sg-card') >= 0 && html.indexOf('安全验证') >= 0)
      || html.indexOf('id="sgStatus"') >= 0;
  }

  // sha256(salt:nonce) 前 bits 位为 0；实测 bits=14，CryptoJS 求解毫秒~秒级
  function powSolve(salt, bits) {
    var shift = 32 - parseInt(bits, 10);
    var pre = String(salt) + ':';
    var t0 = Date.now();
    for (var n = 0; n < 5000000; n++) {
      var hex = CryptoJS.SHA256(pre + n).toString(CryptoJS.enc.Hex);
      var v = parseInt(hex.slice(0, 8), 16);
      if (((v >>> shift) & 0xffffffff) === 0) return { nonce: n, ms: Date.now() - t0 };
    }
    return { nonce: 0, ms: Date.now() - t0 };
  }

  async function gateSolve(referer) {
    try {
      var r0 = await rawReq(HOST + '/turnstile_gate.php', { headers: { 'Referer': referer } });
      var d = JSON.parse(r0.text);
      if (d && d.verified) return true;
      var ch = d && d.challenge || {};
      if (!d || d.mode !== 'pow' || !ch.id) return false;
      var sol = powSolve(ch.salt, ch.bits);
      var r1 = await rawReq(HOST + '/turnstile_gate.php', {
        method: 'POST',
        postType: 'json',
        data: { mode: 'pow', id: ch.id, sig: ch.sig, nonce: sol.nonce, elapsed_ms: sol.ms },
        headers: { 'Content-Type': 'application/json', 'Referer': referer, 'Origin': HOST },
      });
      return !!(JSON.parse(r1.text) || {}).verified;
    } catch (e) {
      return false;
    }
  }

  async function getHtml(url, referer, tries) {
    if (url.indexOf('http') !== 0) url = HOST + url;
    var ref = referer || (HOST + '/');
    var last = '';
    var n = tries || 3;
    for (var i = 0; i < n; i++) {
      var r;
      try {
        r = await rawReq(url, { headers: { 'Referer': ref } });
      } catch (e) {
        last = '';
        continue;
      }
      var txt = r.text;
      if (r.code === 200 && txt && !isGate(txt)) return txt;
      last = txt;
      if (txt && isGate(txt)) {
        if (!(await gateSolve(url))) break;
      } else {
        break;
      }
    }
    return last && !isGate(last) ? last : '';
  }

  // ---------- HTML 解析 ----------
  function stripTags(s) {
    return String(s || '').replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  }

  function fixPic(u) {
    u = String(u || '').trim();
    if (!u) return '';
    if (u.slice(0, 2) === '//') return 'https:' + u;
    if (u.charAt(0) === '/') return HOST + u;
    return u;
  }

  var CARD_RE = /<div class="vod-item">\s*<a href="\/work\/(\d+)"[^>]*?title="([^"]*)"[^>]*>([\s\S]*?)<\/a>\s*<\/div>/g;

  function parseCards(html) {
    var out = [];
    var seen = {};
    var m;
    CARD_RE.lastIndex = 0;
    while ((m = CARD_RE.exec(html || '')) !== null) {
      var vid = m[1];
      if (seen[vid]) continue;
      seen[vid] = 1;
      var inner = m[3];
      var pic = '';
      var pm = /data-src="([^"]+)"/.exec(inner) || /data-poster-origin="([^"]+)"/.exec(inner)
        || /<img[^>]+src="([^"]+)"/.exec(inner);
      if (pm) pic = fixPic(pm[1]);
      var rm = /<span class="remarks">([^<]*)<\/span>/.exec(inner);
      var remarks = rm ? rm[1].trim() : '';
      var sm = /<p class="subtitle">([^<]*)<\/p>/.exec(inner);
      var sub = sm ? sm[1].trim() : '';
      var year = '', area = '';
      if (sub) {
        var parts = sub.split('/');
        for (var p = 0; p < parts.length; p++) parts[p] = parts[p].trim();
        if (parts.length) year = parts[0];
        if (parts.length > 1) area = parts[parts.length - 1];
      }
      var title = m[2];
      if (!title) {
        var tm = /<h4 class="title">([^<]*)<\/h4>/.exec(inner);
        title = tm ? tm[1].trim() : '';
      }
      out.push({ vod_id: vid, vod_name: title, vod_pic: pic, vod_remarks: remarks, vod_year: year, vod_area: area, type_name: '' });
    }
    return out;
  }

  function selectOpts(html, name) {
    var re = new RegExp('<select[^>]*name="' + name + '"[^>]*>([\\s\\S]*?)</select>');
    var m = re.exec(html || '');
    if (!m) return [];
    var out = [];
    var optRe = /<option[^>]*value="([^"]*)"[^>]*>([^<]*)<\/option>/g;
    var om;
    while ((om = optRe.exec(m[1])) !== null) out.push({ v: om[1], t: stripTags(om[2]) });
    return out;
  }

  var SEL_CACHE = null;   // 会话级筛选下拉缓存（py 版落盘 7 天，这里仅内存）

  async function selGroups() {
    if (SEL_CACHE) return SEL_CACHE;
    var html = await getHtml('/show?kind=' + encodeURIComponent('电影'));
    var groups = [];
    var dims = [['genre', '类型'], ['area', '地区'], ['year', '年份']];
    for (var i = 0; i < dims.length; i++) {
      var opts = selectOpts(html, dims[i][0]);
      if (opts.length) {
        var vs = [];
        for (var j = 0; j < opts.length; j++) vs.push({ n: opts[j].t || opts[j].v, v: opts[j].v });
        groups.push({ cupKey: dims[i][0] === 'genre' ? 'by' : dims[i][0], name: dims[i][1], value: vs });
      }
    }
    SEL_CACHE = groups;
    return groups;
  }

  function subGroup(kind) {
    var subs = SUBS[kind] || [];
    if (!subs.length) return null;
    var vs = [{ n: '全部', v: '' }];
    for (var i = 0; i < subs.length; i++) vs.push({ n: subs[i], v: subs[i] });
    return { key: 'class', name: '分类', value: vs };
  }

  var FILTERS = {};

  async function ensureFilters() {
    if (FILTERS.ready) return;
    var sel = [];
    try { sel = await selGroups(); } catch (e) { sel = []; }
    for (var k = 0; k < KINDS.length; k++) {
      var kind = KINDS[k];
      var groups = [];
      var sg = subGroup(kind);
      if (sg) groups.push(sg);
      for (var g = 0; g < sel.length; g++) {
        groups.push({ key: sel[g].cupKey, name: sel[g].name, value: sel[g].value });
      }
      FILTERS[kind] = groups;
    }
    FILTERS.ready = true;
  }

  // ---------- 线路/集数 ----------
  function lineNames(line) {
    var out = [];
    var runs = line && line.ep_runs || [];
    for (var i = 0; i < runs.length; i++) {
      var run = runs[i];
      if (typeof run === 'string') {
        out.push(run);
      } else if (Object.prototype.toString.call(run) === '[object Array]' && run.length >= 3) {
        var pre = String(run[0]);
        var a = parseInt(run[1], 10), b = parseInt(run[2], 10);
        if (isNaN(a) || isNaN(b)) continue;
        var suf = run.length > 3 ? String(run[3]) : '';
        for (var e = a; e <= b; e++) out.push(pre + e + suf);
      }
    }
    if (!out.length) {
      var cnt = parseInt((line && line.episode_count) || 0, 10) || 0;
      for (var c = 0; c < cnt; c++) out.push('第 ' + (c + 1) + ' 集');
    }
    for (var x = 0; x < out.length; x++) out[x] = String(out[x]).replace(/[$#\r\n]/g, ' ').trim();
    return out;
  }

  // ---------- CatVod 接口 ----------
  async function init(ext) { return ''; }

  async function home(filter) {
    var classes = [];
    for (var i = 0; i < KINDS.length; i++) classes.push({ type_id: KINDS[i], type_name: KINDS[i] });
    try { await ensureFilters(); } catch (e) { /* 筛选失败不崩源 */ }
    return { class: classes, filters: FILTERS };
  }

  var homeCache = { t: 0, html: '' };

  async function getHome() {
    var now = Date.now();
    if (now - homeCache.t < 120000 && homeCache.html) return homeCache.html;
    var html = await getHtml('/');
    if (html) { homeCache.t = now; homeCache.html = html; }
    return html;
  }

  async function homeVod() {
    return { list: parseCards(await getHome()) };
  }

  async function category(tid, pg, filter, extend) {
    try { pg = parseInt(pg, 10) || 1; } catch (e) { pg = 1; }
    if (pg < 1) pg = 1;
    var ext = extend && typeof extend === 'object' ? extend : {};
    var params = 'kind=' + encodeURIComponent(String(tid || '')) + '&page=' + pg;
    var map = { class: 'sub', area: 'area', year: 'year', by: 'genre' };
    for (var ck in map) {
      var v = String(ext[ck] || '').trim();
      if (v) params += '&' + map[ck] + '=' + encodeURIComponent(v);
    }
    var html = await getHtml('/show?' + params);
    var lst = parseCards(html);
    var out = { list: lst };
    var tm = /共\s*([\d,]+)\s*部/.exec(html || '');
    if (tm) {
      var total = parseInt(tm[1].replace(/,/g, ''), 10) || 0;
      if (total) out.pagecount = Math.max(1, Math.min(100, Math.ceil(total / 30)));
    } else if (lst.length >= 30) {
      out.pagecount = pg + 1;
    }
    return out;
  }

  var detailCache = {};

  async function getWork(vid) {
    var hit = detailCache[vid];
    if (hit && Date.now() - hit.t < 60000) return hit.html;
    var html = await getHtml('/work/' + vid);
    if (html) detailCache[vid] = { t: Date.now(), html: html };
    return html;
  }

  async function detail(id) {
    var vid = String((id || '') + '').split(',')[0].trim();
    var wm = /\/work\/(\d+)/.exec(vid);
    if (vid.indexOf('http') === 0 && wm) vid = wm[1];
    if (!vid) return { list: [] };
    var html = await getWork(vid);
    if (!html) return { list: [] };

    var title = '';
    var tm = /<h1 class="detail-title">\s*([\s\S]*?)\s*(?:<span|<\/h1>)/.exec(html);
    if (tm) title = stripTags(tm[1]);
    if (!title) {
      var t2 = /<title>([^<]*)<\/title>/.exec(html);
      if (t2) title = stripTags(t2[1]).replace(/\s*\(.*$/, '');
    }
    var pic = '';
    var pm = /<div class="detail-poster">\s*<img[^>]*?(?:data-src|src)="([^"]+)"/.exec(html)
      || /<div class="detail-poster">[\s\S]*?data-poster-origin="([^"]+)"/.exec(html);
    if (pm) pic = fixPic(pm[1]);
    var am = />地区：([^<]*)</.exec(html);
    var ym = />年份：([^<]*)</.exec(html);
    var dm = /导演：([^<]*)</.exec(html);
    var rm = /<span class="detail-remarks">([^<]*)<\/span>/.exec(html);
    var cm = /分类：<a[^>]*>([^<]*)<\/a>/.exec(html);
    var dm2 = /<div class="detail-desc">[\s\S]*?<p>([\s\S]*?)<\/p>/.exec(html);

    // 线路与集数：workData JSON + LINE_RANK 排序
    var lines = [];
    var wm2 = /<script id="workData"[^>]*>([\s\S]*?)<\/script>/.exec(html);
    if (wm2) {
      try { lines = (JSON.parse(wm2[1]).lines) || []; } catch (e) { lines = []; }
    }
    var indexed = [];
    for (var i = 0; i < lines.length; i++) indexed.push(i);
    indexed.sort(function (a, b) {
      var ra = LINE_RANK[(lines[a] || {}).player] === undefined ? 4 : LINE_RANK[(lines[a] || {}).player];
      var rb = LINE_RANK[(lines[b] || {}).player] === undefined ? 4 : LINE_RANK[(lines[b] || {}).player];
      return ra - rb || a - b;
    });
    var playFrom = [], playUrls = [], used = {};
    for (var n = 0; n < indexed.length; n++) {
      var ln = lines[indexed[n]];
      if (!ln || typeof ln !== 'object' || ln.line_id === undefined || ln.line_id === null) continue;
      var label = String(ln.label || ln.base_name || ln.player || '线路').trim();
      used[label] = (used[label] || 0) + 1;
      if (used[label] > 1) label = label + '·' + used[label];
      var names = lineNames(ln);
      if (!names.length) continue;
      var segs = [];
      for (var e = 0; e < names.length; e++) segs.push(names[e] + '$' + vid + '|' + ln.line_id + '|' + e);
      playFrom.push(label);
      playUrls.push(segs.join('#'));
    }
    if (!playFrom.length) {
      // workData 缺失时退化：从页内线路链接拼一条
      var linkRe = new RegExp('href="/play/' + vid + '/(\\d+)/1"[^>]*>([^<]+)</a>', 'g');
      var lm;
      while ((lm = linkRe.exec(html)) !== null) {
        playFrom.push(lm[2].trim() || ('线路' + lm[1]));
        playUrls.push('正片$' + vid + '|' + lm[1] + '|0');
      }
    }
    return { list: [{
      vod_id: vid,
      vod_name: title,
      vod_pic: pic,
      type_name: cm ? cm[1].trim() : '',
      vod_year: ym ? ym[1].trim() : '',
      vod_area: am ? am[1].trim() : '',
      vod_remarks: rm ? rm[1].trim() : '',
      vod_director: dm ? dm[1].trim() : '',
      vod_actor: '',
      vod_content: dm2 ? stripTags(dm2[1]) : '',
      vod_play_from: playFrom.join('$$$'),
      vod_play_url: playUrls.join('$$$'),
    }] };
  }

  async function search(wd, quick, pg) {
    try { pg = parseInt(pg, 10) || 1; } catch (e) { pg = 1; }
    if (pg < 1) pg = 1;
    var q = String(wd || '').trim();
    if (!q) return { list: [] };
    var url = '/search?q=' + encodeURIComponent(q);
    if (pg > 1) url += '&page=' + pg;
    var html = await getHtml(url);
    return { list: parseCards(html), pagecount: 1 };
  }

  async function play(flag, id, flags) {
    var rawId = String(id || '');
    var m = /^(\d+)\|(\d+)\|(\d+)$/.exec(rawId);
    if (!m) return { parse: 1, url: rawId };
    var wk = m[1], lid = m[2], ep = parseInt(m[3], 10) + 1;
    var html = await getHtml('/play/' + wk + '/' + lid + '/' + ep);
    var raw = '', player = '';
    if (html) {
      var bm = /<script id="playBootData"[^>]*>([\s\S]*?)<\/script>/.exec(html);
      if (bm) {
        try {
          var pb = (JSON.parse(bm[1]).playback) || {};
          raw = String(pb.raw_url || '');
          player = String(pb.player || '');
        } catch (e) { raw = ''; }
      }
    }
    if (raw) {
      var low = raw.toLowerCase();
      if (low.indexOf('.m3u8') >= 0 || low.indexOf('.mp4') >= 0) {
        return { parse: 0, url: raw, header: { 'User-Agent': UA, 'Referer': HOST + '/' } };
      }
      // 资源站线路(jlplayer)：raw_url 是外站播放页，页内直接带 m3u8
      if (player === 'jlplayer' || raw.indexOf('/s/') >= 0) {
        try {
          var ext = await getHtml(raw, HOST + '/');
          var mm = /https?:\/\/[^"'\s<>\\]+\.m3u8[^"'\s<>\\]*/.exec(ext || '');
          if (mm) {
            var u = mm[0];
            var sp = u.split('/');
            return { parse: 0, url: u, header: { 'User-Agent': UA, 'Referer': sp[0] + '//' + sp[2] + '/' } };
          }
        } catch (e) { /* 落到 parse:1 */ }
      }
      // 官方网页(腾讯/优酷/芒果/B站/爱奇艺/人人)交给宿主解析
      return { parse: 1, url: raw };
    }
    return { parse: 1, url: HOST + '/play/' + wk + '/' + lid + '/' + ep };
  }

  __ESM_SPIDER__ = {
    init: init,
    home: home,
    homeVod: homeVod,
    category: category,
    detail: detail,
    search: search,
    play: play,
  };
}).call(this);

export function __jsEvalReturn() {
    var sp = __ESM_SPIDER__ || {};
    function jstr(v) {
        if (v && typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return ''; } }
        return v;
    }
    var out = {};
    for (var k in sp) {
        if (typeof sp[k] === 'function') {
            out[k] = (function (fn) {
                return function () {
                    var r = fn.apply(sp, arguments);
                    if (r && typeof r.then === 'function') return r.then(jstr);
                    return jstr(r);
                };
            })(sp[k]);
        } else {
            out[k] = sp[k];
        }
    }
    return out;
}
