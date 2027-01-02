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

// CupO-X（CatVodOpen 猫源）：看看鸭 www.kankanya.me
// 由 py/[高清]看看鸭.py 转换：robot.php 防火墙过关 + kkyplayer 三层解密与 py 版完全一致。
(function () {
  'use strict';

  var HOST = 'https://www.kankanya.me';
  var UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
  // 防火墙字符表（robot.php 验证 + kkyplayer 解码共用）
  var STATIC = 'PXhw7UT1B0a9kQDKZsjIASmOezxYG4CHo5Jyfg2b8FLpEvRr3WtVnlqMidu6cN';
  // kkyplayer customStrDecode 密钥 = md5("test") hex
  var XOR_KEY = CryptoJS.MD5('test').toString(CryptoJS.enc.Hex);
  var FLAG = '看看鸭';

  var TYPES = [['dianying', '电影'], ['juji', '电视剧'], ['dongman', '动漫'], ['zongyi', '综艺']];

  // 分类/筛选：站点 /show/{12段}.html；段位 0=频道 1=地区 2=排序 3=类型 8=页码 11=年份
  // CupO-X 只把 by/class/area/year 四个键传进 extend，py 版的 cls 键改名为 class。
  var AREA_VALS = ['中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国', '英国', '法国', '德国', '意大利', '泰国', '印度'];
  var CLS_VALS = ['喜剧', '爱情', '恐怖', '动作', '科幻', '剧情', '战争', '犯罪', '动画', '奇幻', '武侠', '冒险', '悬疑', '惊悚', '古装', '历史', '运动', '儿童', '警匪', '经典', '青春', '文艺', '微电影', '农村', '网络电影'];
  var BY_LABEL = { hits: '人气', score: '评分' };
  // 实测「筛完 0 条」或「与不加筛选完全一致」的项 -> 不下发
  var EMPTY = {};
  (function () {
    var deadCls = ['警匪', '枪战', '经典', '青春', '文艺', '微电影', '农村', '网络电影'];
    var slugs = ['dianying', 'juji', 'dongman', 'zongyi'];
    for (var i = 0; i < slugs.length; i++)
      for (var j = 0; j < deadCls.length; j++) EMPTY[slugs[i] + '|class|' + deadCls[j]] = 1;
    EMPTY['juji|class|动画'] = 1;
    EMPTY['dongman|class|动画'] = 1;
    EMPTY['dongman|class|战争'] = 1;
    var dy = ['2015', '2014', '2013', '2011', '2010'];
    for (var k = 0; k < dy.length; k++) EMPTY['dongman|year|' + dy[k]] = 1;
    var da = ['中国香港', '中国台湾', '韩国', '英国', '法国', '德国', '意大利', '泰国', '印度'];
    for (var m = 0; m < da.length; m++) EMPTY['dongman|area|' + da[m]] = 1;
  })();

  function buildFilters() {
    var yearVals = [];
    for (var y = 2026; y >= 2010; y--) yearVals.push(String(y));
    var byVals = ['hits', 'score'];
    var box = {};
    for (var t = 0; t < TYPES.length; t++) {
      var slug = TYPES[t][0];
      var groups = [];
      var dims = [['class', '类型', CLS_VALS], ['area', '地区', AREA_VALS], ['year', '年份', yearVals], ['by', '排序', byVals]];
      for (var d = 0; d < dims.length; d++) {
        var key = dims[d][0], name = dims[d][1], vals = dims[d][2];
        var vs = [{ n: '全部', v: '' }];
        for (var i = 0; i < vals.length; i++) {
          var v = vals[i];
          if (EMPTY[slug + '|' + key + '|' + v]) continue;
          vs.push({ n: BY_LABEL[v] || v, v: v });
        }
        if (vs.length > 1) groups.push({ key: key, name: name, value: vs });
      }
      box[slug] = groups;
    }
    return box;
  }
  var FILTERS = buildFilters();

  // ---------- 传输层：cookie 罐 + robot.php 过关 ----------
  var cookieJar = {};
  var robotOk = false;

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

  async function rawFetch(url, opts) {
    var o = opts || {};
    var headers = {
      'User-Agent': UA,
      'Accept-Language': 'zh-CN,zh;q=0.9',
      'Referer': HOST + '/',
    };
    if (o.contentType) headers['Content-Type'] = o.contentType;
    if (Object.keys(cookieJar).length) headers['Cookie'] = cookieHeader();
    var reqOpts = { method: o.method || 'GET', headers: headers, timeout: 20 };
    if (o.data !== undefined && o.data !== null) { reqOpts.data = o.data; reqOpts.postType = 'form'; }
    var res = await __req(url, reqOpts);
    absorbCookies(res);
    return String(res && res.content || '');
  }

  // robot.php 的 encrypt()：字符表移位 + 两侧随机字符 + btoa
  function robotEncode(text) {
    var out = '';
    for (var i = 0; i < text.length; i++) {
      var ch = text.charAt(i);
      var n = STATIC.indexOf(ch);
      var code = n >= 0 ? STATIC.charAt((n + 3) % 62) : ch;
      out += STATIC.charAt(Math.floor(Math.random() * 62)) + code
        + STATIC.charAt(Math.floor(Math.random() * 62));
    }
    return btoa(out);
  }

  function isFirewall(text) {
    return !!text && text.slice(0, 2000).indexOf('防火墙') >= 0;
  }

  // ★ token 必须用防火墙页下发的（encrypt("b64时间戳")），本地自造时间戳会被拒（实测 2026-12-31）
  async function warmUp(url) {
    try {
      var page = await rawFetch(url);
      var m = /var token = encrypt\("([^"]+)"\);/.exec(page);
      var token = robotEncode(m ? m[1] : btoa(String(Math.floor(Date.now() / 1000))));
      var value = robotEncode(url);
      var resp = await rawFetch(HOST + '/robot.php', { method: 'POST', data: { value: value, token: token } });
      robotOk = resp.indexOf('"ok"') >= 0;
    } catch (e) {
      robotOk = false;
    }
    return robotOk;
  }

  async function getText(path) {
    var url = path.indexOf('http') === 0 ? path : HOST + path;
    var text = await rawFetch(url);
    for (var i = 0; isFirewall(text) && i < 2; i++) {
      if (await warmUp(url)) text = await rawFetch(url);
    }
    return text;
  }

  // ---------- kkyplayer 三层解密 ----------
  function b64d(s) {
    var s2 = String(s || '').replace(/[^A-Za-z0-9+/=]/g, '');
    var pad = (4 - (s2.length % 4)) % 4;
    for (var i = 0; i < pad; i++) s2 += '=';
    return atob(s2);
  }

  // customStrDecode：b64 -> 3步取样(恒等) -> XOR md5(test) -> b64
  function csd(s) {
    var s1 = b64d(s);
    var x = '';
    for (var i = 0; i < s1.length; i++) {
      x += String.fromCharCode(s1.charCodeAt(i) ^ XOR_KEY.charCodeAt(i % XOR_KEY.length));
    }
    return b64d(x.replace(/[^A-Za-z0-9+/=]/g, ''));
  }

  // api.php data.url -> sign 解码：CSD -> split('/') -> 双字母表替换
  function decodePlayerUrl(enc) {
    try {
      var parts = csd(enc).split('/');
      if (parts.length < 3) return '';
      var tableA = JSON.parse(b64d(parts[1]));   // 查 index
      var tableB = JSON.parse(b64d(parts[0]));   // 取替换
      var tail = b64d(parts[2]);
      var out = '';
      for (var i = 0; i < tail.length; i++) {
        var ch = tail.charAt(i);
        if (/[a-zA-Z]/.test(ch) && tableA.indexOf(ch) >= 0) out += tableB[tableA.indexOf(ch)];
        else out += ch;
      }
      return out;
    } catch (e) {
      return '';
    }
  }

  // ---------- 页面解析 ----------
  function reFirst(text, re) {
    var m = re.exec(text || '');
    return m ? m[1] : '';
  }

  var CARD_RE = /<a[^>]*href="(\/detail\/[\w]+\.html)"[^>]*>(?:(?!<\/a>)[\s\S])*?(?:data-original|src)="([^"]+)"[^>]*alt="([^"]*)"/g;
  var CARD_NOTE_RE = /href="(\/detail\/[\w]+\.html)"[^>]*title="([^"]*)"[^>]*>[\s\S]*?module-item-note">([^<]*)</g;
  var SHOW_PAGE_RE = /\/show\/[^"]*?-(\d+)-{3}\.html/g;

  function parseCards(html) {
    var vods = [];
    var seen = {};
    var m;
    CARD_RE.lastIndex = 0;
    while ((m = CARD_RE.exec(html || '')) !== null) {
      var vid = m[1].split('/').pop().split('.')[0];
      if (seen[vid]) continue;
      seen[vid] = 1;
      var name = m[3].replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").trim();
      var pic = m[2];
      if (!name || pic.slice(-8) === 'load.gif') continue;
      vods.push({ vod_id: vid, vod_name: name, vod_pic: pic, vod_remarks: '' });
    }
    CARD_NOTE_RE.lastIndex = 0;
    while ((m = CARD_NOTE_RE.exec(html || '')) !== null) {
      var vid2 = m[1].split('/').pop().split('.')[0];
      for (var i = 0; i < vods.length; i++) {
        if (vods[i].vod_id === vid2) {
          vods[i].vod_remarks = m[3].replace(/&amp;/g, '&').trim();
          break;
        }
      }
    }
    return vods;
  }

  function metaValue(html, label) {
    var re = new RegExp(label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '</span>\\s*<div[^>]*>([^<]+)<');
    return reFirst(html, re).replace(/&amp;/g, '&').trim();
  }

  function metaLinks(html, label) {
    var re = new RegExp(label.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '</span>\\s*<div[^>]*>([\\s\\S]*?)</div>');
    var m = re.exec(html || '');
    if (!m) return [];
    var out = [];
    var linkRe = />([^<>]+)<\/a>/g;
    var lm;
    while ((lm = linkRe.exec(m[1])) !== null) out.push(lm[1].replace(/&amp;/g, '&').trim());
    return out;
  }

  function showUrl(slug, pg, extend) {
    var p = ['', '', '', '', '', '', '', '', '', '', '', ''];
    p[0] = slug;
    var ext = extend && typeof extend === 'object' ? extend : {};
    var idx = { area: 1, by: 2, class: 3, year: 11 };
    for (var k in idx) {
      var v = String(ext[k] || '').trim();
      if (v) p[idx[k]] = v;
    }
    if (parseInt(pg, 10) > 1) p[8] = String(parseInt(pg, 10));
    return '/show/' + p.join('-') + '.html';
  }

  // ---------- CatVod 接口 ----------
  async function init(ext) { return ''; }

  async function home(filter) {
    var classes = [];
    for (var i = 0; i < TYPES.length; i++) classes.push({ type_id: TYPES[i][0], type_name: TYPES[i][1] });
    return { class: classes, filters: FILTERS };
  }

  async function homeVod() {
    return { list: parseCards(await getText('/')) };
  }

  async function category(tid, pg, filter, extend) {
    pg = Math.max(1, parseInt(pg, 10) || 1);
    var result = { list: [], page: pg, pagecount: pg, limit: 40, total: 0 };
    var slug = String(tid || '');
    if (slug === 'hot' || slug === 'new') {
      result.list = parseCards(await getText('/label/' + slug + '.html'));
      result.total = result.list.length;
      return result;
    }
    var known = false;
    for (var i = 0; i < TYPES.length; i++) if (TYPES[i][0] === slug) known = true;
    if (!known) slug = 'dianying';
    if (typeof extend === 'string' && extend.trim().charAt(0) === '{') {
      try { extend = JSON.parse(extend); } catch (e) { extend = {}; }
    }
    var html = await getText(showUrl(slug, pg, extend));
    var cards = parseCards(html);
    if (!cards && pg > 1) {          // 翻过界：回退一页
      result.page = pg - 1;
      result.pagecount = pg - 1;
      return result;
    }
    var pc = pg;
    SHOW_PAGE_RE.lastIndex = 0;
    var m;
    while ((m = SHOW_PAGE_RE.exec(html || '')) !== null) {
      var n = parseInt(m[1], 10);
      if (n > pc) pc = n;
    }
    result.list = cards;
    result.pagecount = pc;
    result.total = pc * 40;
    return result;
  }

  async function search(wd, quick, pg) {
    pg = Math.max(1, parseInt(pg, 10) || 1);
    var result = { list: [], page: pg, pagecount: 1, limit: 24, total: 0 };
    var key = String(wd || '').trim();
    if (!key) return result;
    var html = await getText('/search/' + encodeURIComponent(key) + '----------' + pg + '---.html');
    result.list = parseCards(html);
    result.total = result.list.length;
    var pager = html.match(/title="第(\d+)页"/g) || [];
    for (var i = 0; i < pager.length; i++) {
      var n = parseInt(pager[i].replace(/\D/g, ''), 10);
      if (n > result.pagecount) result.pagecount = n;
    }
    return result;
  }

  async function detail(id) {
    var vid = String((id || '') + '').split(',')[0].trim();
    if (!vid) return { list: [] };
    var html = await getText('/detail/' + vid + '.html');
    if (!html) return { list: [] };

    var name = reFirst(html, /<h1[^>]*>([^<]+)<\/h1>/) || vid;
    var pic = reFirst(html, /(?:data-original|data-src)="(https[^"]+)"/);
    var desc = reFirst(html, /<meta name="description" content="([^"]*)"/);
    var year = metaValue(html, '上映：').slice(0, 4);
    var actors = metaLinks(html, '主演：');
    var director = metaLinks(html, '导演：');

    // 五源播放列表：data-dropdown-value 顺序对应 module-play-list 顺序
    var srcs = [];
    var srcRe = /data-dropdown-value="([^"]+)"/g;
    var sm;
    while ((sm = srcRe.exec(html)) !== null) srcs.push(sm[1]);
    var plays = [], flags = [];
    var blocks = (html || '').split('<div class="module-play-list">').slice(1);
    var blockRe = /href="(\/play\/[\w]+-(\d+)-(\d+)\.html)"/g;
    for (var b = 0; b < blocks.length; b++) {
      var eps = {};
      var bm;
      blockRe.lastIndex = 0;
      while ((bm = blockRe.exec(blocks[b])) !== null) eps[parseInt(bm[3], 10)] = parseInt(bm[3], 10);
      var nids = Object.keys(eps).map(Number).sort(function (a, c) { return a - c; });
      if (!nids.length) continue;
      var label = b < srcs.length ? srcs[b] : '自营' + (b + 1);
      flags.push(FLAG + '·' + label);
      var segs = [];
      for (var e = 0; e < nids.length; e++) {
        var nid = nids[e];
        segs.push('第' + (nid < 10 ? '0' + nid : nid) + '集$' + vid + '-' + (b + 1) + '-' + nid);
      }
      plays.push(segs.join('#'));
    }

    var vod = {
      vod_id: vid,
      vod_name: name,
      vod_pic: pic,
      vod_remarks: (function () {
        var m2 = /集数：<\/span>\s*<div[^>]*>([^<]+)</.exec(html);
        return m2 ? m2[1].replace(/&amp;/g, '&').trim() : '';
      })(),
      type_name: '',
      vod_year: year,
      vod_area: '',
      vod_actor: actors.join('/'),
      vod_director: director.join('/'),
      vod_content: desc,
      vod_play_from: flags.join('$$$'),
      vod_play_url: plays.join('$$$'),
    };
    return { list: [vod] };
  }

  async function play(flag, id, flags) {
    try {
      var parts = String(id || '').split('-');
      var vid = parts[0], sid = parts[1], nid = parts[2];
      if (!vid || !nid) return { parse: 0, url: '', msg: '参数错误' };
      var playHtml = await getText('/play/' + vid + '-' + sid + '-' + nid + '.html');
      var m = /var player_aaaa=([\s\S]*?)\s*</.exec(playHtml);
      if (!m) return { parse: 0, url: '', msg: '取流失败' };
      var pdata;
      try { pdata = JSON.parse(m[1]); } catch (e) { pdata = {}; }
      var encUrl = String(pdata.url || '');
      if (!encUrl) return { parse: 0, url: '', msg: '空地址' };
      // play 页 url 是 kkyplayer 的 vid：POST api.php 换签名直链再解 sign。
      // 偶发返回残缺加密串（正常 864 字符/3 段），重试新请求即可。
      var url = '';
      for (var attempt = 0; attempt < 5 && !url; attempt++) {
        try {
          var apiRaw = await rawFetch(HOST + '/kkyplayer/api.php', {
            method: 'POST',
            contentType: 'application/x-www-form-urlencoded',
            data: { vid: encUrl },
          });
          var api = JSON.parse(apiRaw);
          var stream = String(api && api.data && api.data.url || '');
          if (!stream) continue;
          var decoded = decodePlayerUrl(stream);
          if (decoded.indexOf('http') === 0) url = decoded;
        } catch (e) { /* 继续重试 */ }
      }
      if (!url) url = decodePlayerUrl(encUrl);   // 老站点形态兜底
      if (!url) return { parse: 0, url: '', msg: '解密失败' };
      return { parse: 0, url: url, header: { 'User-Agent': UA } };
    } catch (e) {
      return { parse: 0, url: '', msg: String(e && e.message || e) };
    }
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
