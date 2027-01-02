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

// CupO-X（CatVodOpen 猫源）蜘蛛：影巢（移植自本地 py/[高清]影巢.py）
// 站点：https://yc.movie1080.online/  苹果CMS标准API（/api.php/provide/vod/），全 JSON
// 播放分三类：直链 m3u8/mp4 直接播；电影天堂 share 页解析出真实 m3u8；官源
// （腾讯/优酷/爱奇艺等）走 bfq.txnp.cn 解析（result 串 AES-CBC 解密）。
var YC_HOST = 'https://yc.movie1080.online';
var YC_API = YC_HOST + '/api.php/provide/vod/';
var YC_UA = 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36';
var YC_HEADERS = {
  'User-Agent': YC_UA,
  'Referer': YC_HOST + '/',
  'Accept': 'application/json, text/plain, */*'
};
// 电影天堂系 share 页所属域名 ↔ 真实媒体域名不一定相同，逐个试第一个能出 m3u8 的
var YC_DYTT_MEDIA_HOSTS = [
  'https://vip.dytt-see.com',
  'https://play.phimgood.com',
  'https://play.dytt-see.com',
  'https://vip.phimgood.com'
];
var YC_CLASSES = [
  { type_id: '21', type_name: '动作片' },
  { type_id: '22', type_name: '喜剧片' },
  { type_id: '24', type_name: '科幻片' },
  { type_id: '38', type_name: '国产剧' },
  { type_id: '39', type_name: '港台剧' },
  { type_id: '40', type_name: '欧美剧' },
  { type_id: '41', type_name: '日韩剧' },
  { type_id: '44', type_name: '动漫' },
  { type_id: '46', type_name: '综艺' }
];
var YC_CLASS_FILTERS = {
  '21': ['动作', '剧情', '武侠', '古装', '犯罪', '复仇'],
  '22': ['喜剧', '剧情', '惊悚', '犯罪', '运动'],
  '24': ['科幻', '动作', '冒险', '剧情', '悬疑', '爱情', '战争', '恐怖', '灾难'],
  '38': ['古装', '剧情', '都市', '言情', '悬疑', '战争', '犯罪', '民国', '穿越', '奇幻', '家庭', '网剧', '罪案', '爱情'],
  '39': ['港剧', '港台', '台湾', '香港', '都市', '喜剧', '悬疑', '情感', '罪案'],
  '40': ['欧美', '美剧'],
  '41': ['日剧', '日本', '韩国', '剧情'],
  '44': ['热血', '搞笑', '恋爱', '奇幻', '冒险', '古装', '都市', '玄幻', '治愈', '日常', '励志', '美食', '系统', '脑洞', '逆袭', '反转', '异能'],
  '46': ['真人秀', '脱口秀', '竞技', '音乐', '美食', '喜剧', '推理', '生活', '明星', '文化', '旅游', '游戏', '益智', '相声', '访谈', '竞演']
};
var YC_YEARS = ['2026', '2025', '2024', '2023', '2022', '2021', '2020'];
var YC_FILTER = (function () {
  var out = {};
  for (var i = 0; i < YC_CLASSES.length; i++) {
    var tid = YC_CLASSES[i].type_id;
    var groups = [];
    var cls = [{ n: '全部', v: '' }];
    var arr = YC_CLASS_FILTERS[tid] || [];
    for (var k = 0; k < arr.length; k++) cls.push({ n: arr[k], v: arr[k] });
    groups.push({ key: 'class', name: '类型', value: cls });
    var ys = [{ n: '全部', v: '' }];
    for (var y = 0; y < YC_YEARS.length; y++) ys.push({ n: YC_YEARS[y], v: YC_YEARS[y] });
    groups.push({ key: 'year', name: '年份', value: ys });
    groups.push({ key: 'by', name: '排序', value: [
      { n: '最新', v: 'time' }, { n: '最热', v: 'hits' }, { n: '评分', v: 'score' }
    ] });
    out[tid] = groups;
  }
  return out;
})();

var YC_HOME_CACHE = null;
var YC_HOME_TS = 0;

function ycTxt(u, referer, timeout) {
  var hd = { 'User-Agent': YC_UA, 'Accept': '*/*' };
  hd['Referer'] = referer || (YC_HOST + '/');
  return __req(u, { headers: hd, timeout: timeout || 12 }).then(function (res) {
    return String((res && res.content) || '');
  }).catch(function () { return ''; });
}

function ycJson(u, timeout) {
  return __req(u, { headers: YC_HEADERS, timeout: timeout || 12 }).then(function (res) {
    var t = String((res && res.content) || '').trim();
    if (!t) return null;
    try { return JSON.parse(t); } catch (e) { return null; }
  }).catch(function () { return null; });
}

function ycRefererOf(u) {
  var m = String(u || '').match(/^https?:\/\/[^\/:?#]+/);
  return m ? m[0] + '/' : (YC_HOST + '/');
}

function ycIsMedia(u) {
  u = String(u || '').toLowerCase();
  return u.indexOf('.m3u8') >= 0 || u.indexOf('.mp4') >= 0 || u.indexOf('.flv') >= 0 || u.indexOf('.mkv') >= 0;
}

function ycIsOfficial(u) {
  u = String(u || '').toLowerCase();
  if (ycIsMedia(u)) return false;
  var keys = ['mgtv.com', 'youku.com', 'iqiyi.com', 'qiyi.com', 'v.qq.com', 'qq.com', 'bilibili.com', 'le.com', 'sohu.com', 'pptv.com', '1905.com'];
  for (var i = 0; i < keys.length; i++) if (u.indexOf(keys[i]) >= 0) return true;
  return false;
}

function ycIsDyttShare(u) {
  u = String(u || '');
  if (!u || ycIsMedia(u)) return false;
  if (u.indexOf('/share/') < 0) return false;
  return /\/share\/[0-9a-fA-F]{16,64}\/?(?:[?#].*)?$/.test(u) || u.toLowerCase().indexOf('dytt') >= 0;
}

// 电影天堂 share 页解析：页面 JS 中的 const url = "/path/index.m3u8?sign=xxx"
var YC_DYTT_CACHE = {};
async function ycResolveDytt(shareUrl) {
  if (!shareUrl) return '';
  var hit = YC_DYTT_CACHE[shareUrl];
  if (hit && (Date.now() - hit.ts) < 1800000) return hit.url;
  var html = await ycTxt(shareUrl, YC_HOST + '/', 10);
  if (!html) return '';
  var m = html.match(/const\s+url\s*=\s*"([^"]+)"/);
  var m3u8 = m ? m[1] : '';
  if (!m3u8 || m3u8.indexOf('.m3u8') < 0) {
    m = html.match(/url\s*=\s*"([^"]*\.m3u8[^"]*)"/);
    m3u8 = m ? m[1] : '';
  }
  if (!m3u8) return '';
  if (/^https?:/i.test(m3u8)) {
    if (await ycRealM3u8(m3u8, ycRefererOf(shareUrl))) {
      YC_DYTT_CACHE[shareUrl] = { ts: Date.now(), url: m3u8 };
      return m3u8;
    }
    return '';
  }
  var origin = ycRefererOf(shareUrl).replace(/\/$/, '');
  var bases = [origin].concat(YC_DYTT_MEDIA_HOSTS);
  var seen = {};
  for (var i = 0; i < bases.length; i++) {
    var b = bases[i];
    if (!b || seen[b]) continue;
    seen[b] = 1;
    var cand = b + m3u8;
    if (await ycRealM3u8(cand, shareUrl)) {
      YC_DYTT_CACHE[shareUrl] = { ts: Date.now(), url: cand };
      return cand;
    }
  }
  return '';
}

async function ycRealM3u8(u, referer) {
  try {
    var res = await __req(u, { headers: { 'User-Agent': YC_UA, 'Referer': referer || ycRefererOf(u) }, timeout: 8 });
    return String((res && res.content) || '').slice(0, 400).indexOf('#EXTM3U') >= 0;
  } catch (e) { return false; }
}

// 官源解析：bfq.txnp.cn 页面 let result="..." AES-CBC(密钥=密文尾16位前段, IV=尾16位)
async function ycResolveOfficial(srcUrl) {
  if (!srcUrl || !ycIsOfficial(srcUrl)) return '';
  try {
    var pageUrl = 'https://bfq.txnp.cn/player?url=' + encodeURIComponent(srcUrl);
    var referer = 'https://bfq.txnp.cn/excessive?url=' + encodeURIComponent(srcUrl);
    var html = await ycTxt(pageUrl, referer, 12);
    var m = html.match(/let\s+result\s*=\s*"([^"]+)"/);
    if (!m) return '';
    var cipher = m[1];
    var key = CryptoJS.enc.Utf8.parse(cipher.slice(-32, -16));
    var iv = CryptoJS.enc.Utf8.parse(cipher.slice(-16));
    var data = CryptoJS.enc.Base64.parse(cipher.slice(0, cipher.length - 32));
    var raw = CryptoJS.AES.decrypt({ ciphertext: data }, key, { iv: iv, mode: CryptoJS.mode.CBC, padding: CryptoJS.pad.Pkcs7 });
    var text = raw.toString(CryptoJS.enc.Utf8);
    if (!text) return '';
    var d = JSON.parse(text);
    var media = String((((d || {}).video_info || {}).video || {}).url || '').replace(/\\\//g, '/');
    if (media && ycIsMedia(media)) return media;
  } catch (e) { /* fallthrough */ }
  return '';
}

function ycCard(v) {
  if (!v) return null;
  var pic = String(v.vod_pic || '');
  if (pic.indexOf('//') === 0) pic = 'https:' + pic;
  return {
    vod_id: String(v.vod_id == null ? '' : v.vod_id),
    vod_name: String(v.vod_name || ''),
    vod_pic: pic,
    vod_remarks: String(v.vod_remarks || v.vod_year || 'HD')
  };
}

// 苹果CMS play_from/play_url 解析（$$$ 线路分隔，# 集分隔，$ 名称/地址分隔）
function ycParsePlay(fromRaw, urlRaw) {
  if (!fromRaw || !urlRaw) return [[], []];
  var fromList = String(fromRaw).split('$$$');
  var urlGroups = String(urlRaw).split('$$$');
  var froms = [], urls = [];
  for (var i = 0; i < fromList.length && i < urlGroups.length; i++) {
    var group = urlGroups[i];
    if (!String(group).trim()) continue;
    var eps = [];
    var parts = group.split('#');
    for (var k = 0; k < parts.length; k++) {
      var ep = String(parts[k]).trim();
      if (!ep) continue;
      if (ep.indexOf('$') >= 0) eps.push(ep);
      else eps.push('第' + (eps.length + 1) + '集$' + ep);
    }
    if (!eps.length) continue;
    var firstUrl = eps[0].indexOf('$') >= 0 ? eps[0].split('$')[1] : '';
    var hm = String(firstUrl || '').match(/^https?:\/\/([^\/:?#]+)/);
    var name = hm ? hm[1].replace(/^(www|v|vip|play)\./i, '') : String(fromList[i]).trim();
    froms.push(name);
    urls.push(eps.join('#'));
  }
  return [froms, urls];
}

// 线路排序：直链 > 电影天堂 share > 官源
function ycSortLines(froms, urls) {
  var buckets = [[], [], []];
  for (var i = 0; i < froms.length && i < urls.length; i++) {
    var first = String(urls[i]).split('#')[0];
    var fu = first.indexOf('$') >= 0 ? first.split('$').slice(1).join('$') : '';
    var b = ycIsMedia(fu) ? 0 : (ycIsDyttShare(fu) ? 1 : 2);
    buckets[b].push(i);
  }
  var nf = [], nu = [];
  for (var b = 0; b < 3; b++) {
    for (var j = 0; j < buckets[b].length; j++) {
      nf.push(froms[buckets[b][j]]);
      nu.push(urls[buckets[b][j]]);
    }
  }
  return [nf, nu];
}

function ycEmptyCat(page) {
  return JSON.stringify({ page: page || 1, pagecount: 1, limit: 20, total: 0, list: [] });
}

async function ycHome(filter) {
  return JSON.stringify({ class: YC_CLASSES, filters: YC_FILTER });
}

async function ycHomeVod() {
  var now = Date.now();
  if (YC_HOME_CACHE && (now - YC_HOME_TS) < 300000) return JSON.stringify({ list: YC_HOME_CACHE });
  var data = await ycJson(YC_API + '?ac=videolist&pg=1', 10);
  var out = [];
  if (data && data.code === 1) {
    for (var i = 0; i < (data.list || []).length; i++) {
      var c = ycCard(data.list[i]);
      if (c) out.push(c);
    }
  }
  YC_HOME_CACHE = out.slice(0, 72);
  YC_HOME_TS = now;
  return JSON.stringify({ list: YC_HOME_CACHE });
}

async function ycCategory(tid, pg, filter, extend) {
  var page = Math.max(1, Number(pg) || 1);
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var qs = '?ac=videolist&t=' + encodeURIComponent(String(tid || '')) + '&pg=' + page;
  if (ext.by) qs += '&by=' + encodeURIComponent(String(ext.by));
  var data = await ycJson(YC_API + qs, 12);
  if (!data || data.code !== 1) return ycEmptyCat(page);
  var raw = data.list || [];
  var clsKw = String(ext.class == null ? '' : ext.class);
  var yearKw = String(ext.year == null ? '' : ext.year);
  if (clsKw || yearKw) {
    var f = [];
    for (var i = 0; i < raw.length; i++) {
      var vc = String(raw[i].vod_class || '');
      var vy = String(raw[i].vod_year == null ? '' : raw[i].vod_year);
      if (clsKw && vc.indexOf(clsKw) < 0) continue;
      if (yearKw && yearKw !== vy) continue;
      f.push(raw[i]);
    }
    raw = f;
  }
  var out = [];
  for (var j = 0; j < raw.length; j++) {
    var c = ycCard(raw[j]);
    if (c) out.push(c);
  }
  return JSON.stringify({
    page: page,
    pagecount: Math.max(1, Number(data.pagecount || 1) || 1),
    limit: 20,
    total: Number(data.total || out.length) || out.length,
    list: out
  });
}

/* OK影视 5.1.6 实测正延时 setTimeout 在部分 promise 链里不回调（卡死），短退避统一用同步忙等 */
function ycBusy(ms) { ms = Number(ms) || 0; if (ms > 0) { var end = Date.now() + ms; while (Date.now() < end) { } } return Promise.resolve(); }

async function ycDetail(id) {
  var vid = String(id || '').trim();
  if (vid.indexOf('$') >= 0) vid = vid.split('$').pop();
  if (vid.indexOf('-') >= 0 && /^\d+-/.test(vid)) vid = vid.split('-')[0];
  var url = YC_API + '?ac=detail&ids=' + encodeURIComponent(vid);
  var data = null;
  for (var t = 0; t < 3; t++) {
    data = await ycJson(url, 12);
    if (data && data.code === 1 && (data.list || []).length) break;
    await ycBusy(500);   // OK影视 正延时 setTimeout 在部分链里不回调 → 改忙等
  }
  if (!data || data.code !== 1 || !(data.list || []).length) return JSON.stringify({ list: [] });
  var d = data.list[0];
  var parsed = ycParsePlay(d.vod_play_from || '', d.vod_play_url || '');
  var froms = parsed[0], urls = parsed[1];
  if (!urls.length) return JSON.stringify({ list: [] });
  var sorted = ycSortLines(froms, urls);
  return JSON.stringify({
    list: [{
      vod_id: vid,
      vod_name: String(d.vod_name || ''),
      vod_pic: String(d.vod_pic || ''),
      type_name: String(d.type_name || ''),
      vod_year: String(d.vod_year || ''),
      vod_area: String(d.vod_area || ''),
      vod_remarks: String(d.vod_remarks || 'HD'),
      vod_actor: String(d.vod_actor || ''),
      vod_director: String(d.vod_director || ''),
      vod_content: String(d.vod_content || '').replace(/<[^>]+>/g, '').slice(0, 500),
      vod_play_from: sorted[0].join('$$$') || '影巢影视',
      vod_play_url: sorted[1].join('$$$')
    }]
  });
}

async function ycSearch(wd, quick, pg) {
  var page = Math.max(1, Number(pg) || 1);
  var kw = encodeURIComponent(String(wd || ''));
  // 站点 CF WAF 精确匹配小写 "wd=" 直接 403 挑战页；大写 "WD=" 放行且
  // PHP $_GET 参数名不区分大小写照样识别（2026-12-31 实测）。
  var data = await ycJson(YC_API + '?WD=' + kw + '&pg=' + page, 12);
  if (!data || data.code !== 1) data = await ycJson(YC_API + '?wd=' + kw + '&pg=' + page, 12);
  var out = [];
  if (data && data.code === 1) {
    for (var i = 0; i < (data.list || []).length; i++) {
      var c = ycCard(data.list[i]);
      if (c) out.push(c);
    }
  }
  return JSON.stringify({ list: out, page: page });
}

function ycPageLike(u) {
  u = String(u || '');
  if (/\.(html?|php|asp|aspx)$/i.test(u.replace(/[?#].*$/, '')) || /\/share\/?$/i.test(u)) return true;
  return /\/(share|player|play|vodplay|video)\/[^\/]*$/.test(u);
}

async function ycPlay(flag, id, flags) {
  var s = String(id || '').trim();
  if (s.indexOf('$') >= 0) s = s.split('$').pop();
  s = s.replace(/\\\//g, '/');
  if (!s) return JSON.stringify({ parse: 0, playUrl: '', url: '' });

  // 1. 直链媒体 → 直接播放
  if (ycIsMedia(s)) {
    return JSON.stringify({
      parse: 0, playUrl: '', url: s,
      header: { 'User-Agent': YC_UA, 'Referer': ycRefererOf(s) },
      format: s.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : '',
      contentType: s.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : ''
    });
  }

  // 2. 电影天堂 share URL → 解析出真实 m3u8
  if (ycIsDyttShare(s)) {
    var dytt = await ycResolveDytt(s);
    if (dytt && ycIsMedia(dytt)) {
      return JSON.stringify({
        parse: 0, playUrl: '', url: dytt,
        header: { 'User-Agent': YC_UA, 'Referer': ycRefererOf(s) },
        format: dytt.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : '',
        contentType: dytt.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : ''
      });
    }
    return JSON.stringify({ parse: 1, playUrl: '', url: s, header: { 'User-Agent': YC_UA, 'Referer': YC_HOST + '/' } });
  }

  // 3. 官源 → BFQ 解析
  if (ycIsOfficial(s)) {
    var off = await ycResolveOfficial(s);
    if (off && ycIsMedia(off)) {
      return JSON.stringify({
        parse: 0, playUrl: '', url: off,
        header: { 'User-Agent': YC_UA, 'Referer': 'https://bfq.txnp.cn/' },
        format: off.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : '',
        contentType: off.toLowerCase().indexOf('.m3u8') >= 0 ? 'application/x-mpegURL' : ''
      });
    }
    return JSON.stringify({ parse: 1, playUrl: '', url: s, header: { 'User-Agent': YC_UA, 'Referer': YC_HOST + '/' } });
  }

  // 4. 其他 URL：网页交给壳嗅探
  return JSON.stringify({
    parse: ycPageLike(s) ? 1 : 0, playUrl: '', url: s,
    header: { 'User-Agent': YC_UA, 'Referer': YC_HOST + '/' }
  });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: ycHome,
  homeVod: ycHomeVod,
  category: ycCategory,
  detail: ycDetail,
  search: ycSearch,
  play: ycPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
