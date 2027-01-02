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

// CupO-X（CatVodOpen 猫源）蜘蛛：大黄鸭影院（移植自本地 py/[高清]大黄鸭影院.py）
// 后端：Supabase / PostgREST（video_categories / videos / video_sources），数据全 JSON
// 约定：export function __jsEvalReturn() 返回 { init, home, homeVod, category, detail, search, play }（原生 ESM）
var DYP_ORIGIN = 'https://zwysjt286ehdp3vc.database.meoo.xyz';
var DYP_API = DYP_ORIGIN + '/rest/v1';
var DYP_KEY = 'eyJ0eXAiOiJKV1QiLCJhbGciOiJIUzI1NiJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJvbGUiOiJhbm9uIiwiaWF0IjoxNzk1NDI5MTM0LCJleHAiOjEzMzA2MDY5MTM0fQ.WWD42VQj9Y9t-Ruh53XCwlhjKPEqXtINJZyFlhNu2bo';
var DYP_UA = 'Mozilla/5.0 (Linux; Android 10; Mobile) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Mobile Safari/537.36';
var DYP_TOTAL_CACHE = {};

// 分类在 py 源里是运行时从 video_categories 读取；CupO-X 的 class 列表只能静态给出，故按 2026-12-31 数据固化
var DYP_HEADS = ['电影', '电视剧', '综艺', '动漫', '短剧', '体育'];
var DYP_SUBS = {
  '电影': ['伦理', '爱情', '喜剧', '影视解说', '4K电影', '动作', '科幻', '恐怖', '悬疑', '战争', '动画', '纪录', '犯罪', '历史', 'Netflix自制剧', '奇幻', '预告', '其他电影'],
  '电视剧': ['国产剧', '韩剧', '港剧', '日剧', '马泰剧', '欧美剧', '台湾剧', '东南亚剧', '其他剧集', '内地剧', '香港剧', '纪录剧集'],
  '综艺': ['大陆综艺', '港台综艺', '韩国综艺', '欧美综艺', '其他综艺', '日韩综艺', '演唱会', '香港综艺', '台湾综艺'],
  '动漫': ['国产动漫', '日本动漫', '欧美动漫', '韩国动漫', '少儿动漫', '中国动漫', 'AI漫剧', '动画电影', '漫剧', '其他动漫'],
  '短剧': ['穿越年代', '反转爽剧', '古装仙侠', '脑洞悬疑', '女频恋爱', '其他短剧', '现代都市', '言情总裁', '重生民国'],
  '体育': ['台球', '网球', '足球', '篮球', '综合赛事']
};
var DYP_FILTER = (function () {
  var out = {};
  for (var i = 0; i < DYP_HEADS.length; i++) {
    var name = DYP_HEADS[i], subs = DYP_SUBS[name] || [];
    out[name] = [{ key: 'class', name: '类型', value: [{ n: '全部', v: '' }].concat(subs.map(function (s) { return { n: s, v: s }; })) }];
  }
  return out;
})();

function dypQs(params) {
  var parts = [];
  for (var k in params) {
    if (!Object.prototype.hasOwnProperty.call(params, k)) continue;
    var v = params[k];
    if (v == null) continue;
    parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(String(v)));
  }
  return parts.join('&');
}

function dypHeader(headers, name) {
  if (!headers) return '';
  var low = String(name).toLowerCase();
  for (var k in headers) {
    if (String(k).toLowerCase() === low) return String(headers[k] == null ? '' : headers[k]);
  }
  return '';
}

function dypHeaders(extra) {
  var h = {
    'apikey': DYP_KEY,
    'Authorization': 'Bearer ' + DYP_KEY,
    'Accept': 'application/json',
    'User-Agent': DYP_UA
  };
  if (extra) for (var k in extra) h[k] = extra[k];
  return h;
}

async function dypApi(table, params, extraHeaders) {
  var url = DYP_API + '/' + table;
  var qs = dypQs(params);
  if (qs) url += '?' + qs;
  var res = await __req(url, { headers: dypHeaders(extraHeaders) });
  var rows = [];
  try {
    var data = JSON.parse(String((res && res.content) || ''));
    rows = Array.isArray(data) ? data : [];
  } catch (e) {
    rows = [];
  }
  return { rows: rows, headers: (res && res.headers) || {}, code: res && res.code };
}

async function dypTotal(table, params) {
  var key = table + '|' + dypQs(params);
  if (DYP_TOTAL_CACHE[key] != null) return DYP_TOTAL_CACHE[key];
  var p = {};
  for (var k in params) p[k] = params[k];
  p['limit'] = 1;
  p['offset'] = 0;
  var total = 0;
  try {
    var r = await dypApi(table, p, { 'Prefer': 'count=exact' });
    var cr = dypHeader(r.headers, 'content-range');
    if (cr && cr.indexOf('/') >= 0) {
      var tail = cr.split('/').pop();
      if (/^\d+$/.test(tail)) total = parseInt(tail, 10);
    }
  } catch (e) {
    total = 0;
  }
  DYP_TOTAL_CACHE[key] = total;
  return total;
}

function dypVideos(rows) {
  var out = [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i] || {};
    if (!r.id) continue;
    out.push({
      vod_id: String(r.id),
      vod_name: r.title || '',
      vod_pic: r.pic || '',
      vod_remarks: r.remarks || r.sub_type || String(r.year == null ? '' : r.year)
    });
  }
  return out;
}

var DYP_SELECT = 'id,title,pic,remarks,top_type,sub_type,year';
var DYP_PAGE_SIZE = 60;

async function dypHome(filter) {
  var classes = DYP_HEADS.map(function (n) { return { type_id: n, type_name: n }; });
  return JSON.stringify({ class: classes, filters: DYP_FILTER, list: [] });
}

async function dypHomeVod() {
  var r = await dypApi('videos', { select: DYP_SELECT, order: 'updated_at.desc', limit: 24 });
  return JSON.stringify({ list: dypVideos(r.rows) });
}

async function dypCategory(tid, pg, filter, extend) {
  var page = Number(pg) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var size = DYP_PAGE_SIZE;
  var params = {
    select: DYP_SELECT, order: 'updated_at.desc',
    limit: size, offset: (page - 1) * size
  };
  if (tid) params['top_type'] = 'eq.' + String(tid);
  var sub = String(ext['class'] == null ? '' : ext['class']).trim();
  if (sub) params['sub_type'] = 'eq.' + sub;
  var r = await dypApi('videos', params);
  var totalParams = {};
  if (params['top_type']) totalParams['top_type'] = params['top_type'];
  if (params['sub_type']) totalParams['sub_type'] = params['sub_type'];
  var total = await dypTotal('videos', totalParams);
  var pagecount = Math.max(1, Math.ceil((total + size - 1) / size));
  return JSON.stringify({ list: dypVideos(r.rows), page: page, pagecount: pagecount, limit: size, total: total });
}

async function dypSearch(wd, quick, pg) {
  var page = Number(pg) || 1;
  var size = DYP_PAGE_SIZE;
  var kw = String(wd || '').replace(/[,*()\\]/g, ' ').replace(/\s+/g, ' ').trim();
  if (!kw) return JSON.stringify({ list: [], page: page, pagecount: 0, total: 0 });
  var cond = '(title.ilike.*' + kw + '*,normalized_title.ilike.*' + kw + '*)';
  var r = await dypApi('videos', {
    select: DYP_SELECT, or: cond, order: 'updated_at.desc',
    limit: size, offset: (page - 1) * size
  });
  var total = await dypTotal('videos', { or: cond });
  var list = dypVideos(r.rows);
  for (var i = 0; i < list.length; i++) if (!list[i].vod_remarks) list[i].vod_remarks = '搜索';
  return JSON.stringify({ list: list, page: page, pagecount: Math.max(1, Math.ceil((total + size - 1) / size)), limit: size, total: total });
}

async function dypDetail(id) {
  var vid = String(id || '').trim();
  if (!vid) throw Error('缺少影片 id');
  var vr = await dypApi('videos', { select: '*', id: 'eq.' + vid, limit: 1 });
  var v = vr.rows && vr.rows[0];
  if (!v) throw Error('未找到该影片');
  var sr = await dypApi('video_sources', { select: 'site_name,play_from', video_id: 'eq.' + vid });
  var froms = [], urls = [];
  for (var i = 0; i < sr.rows.length; i++) {
    var src = sr.rows[i] || {};
    var site = src.site_name || '资源';
    var lines = src.play_from || [];
    for (var j = 0; j < lines.length; j++) {
      var line = lines[j] || {};
      var frm = line.from || 'default';
      var eps = line.episodes || [];
      var segs = [];
      for (var k = 0; k < eps.length; k++) {
        var e = eps[k] || {};
        var u = e.url || '';
        var n = e.name || '播放';
        if (u) segs.push(String(n).replace(/\$/g, '＄').replace(/#/g, '＃') + '$' + u);
      }
      if (segs.length) {
        froms.push(site + '-' + frm);
        urls.push(segs.join('#'));
      }
    }
  }
  if (!urls.length) throw Error('该影片没有可播线路');
  return JSON.stringify({
    list: [{
      vod_id: vid,
      vod_name: v.title || '',
      vod_pic: v.pic || '',
      type_name: v.top_type || v.type_name || '',
      vod_year: String(v.year == null ? '' : v.year),
      vod_remarks: v.remarks || v.sub_type || '',
      vod_content: v.vod_content || v.blurb || '',
      vod_director: v.director || '',
      vod_actor: v.actor || '',
      vod_play_from: froms.join('$$$'),
      vod_play_url: urls.join('$$$')
    }]
  });
}

async function dypPlay(flag, id, flags) {
  var url = String(id || '').trim();
  if (url.indexOf('$') >= 0) url = url.split('$').pop();
  var header = { 'User-Agent': DYP_UA };
  if (!/^https?:\/\//i.test(url)) return JSON.stringify({ parse: 0, url: '', header: header });
  if (/\.(m3u8|mp4|flv)([?#]|$)/i.test(url)) return JSON.stringify({ parse: 0, url: url, header: header });
  try {
    var res = await __req(url, { headers: { 'Referer': url, 'User-Agent': DYP_UA } });
    var html = String((res && res.content) || '');
    var m = html.match(/(https?:\/\/[^\s"']+\.m3u8[^\s"']*)/i);
    if (m) return JSON.stringify({ parse: 0, url: m[1].replace(/\\\//g, '/'), header: header });
    var m2 = html.match(/(?:var\s+)?(?:playUrl|videoUrl|m3u8)\s*[:=]\s*["']([^"']+)["']/i);
    if (m2) return JSON.stringify({ parse: 0, url: m2[1].replace(/\\\//g, '/'), header: header });
  } catch (e) { /* 抽不到交壳嗅探 */ }
  return JSON.stringify({ parse: 1, url: url, header: header });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: dypHome,
  homeVod: dypHomeVod,
  category: dypCategory,
  detail: dypDetail,
  search: dypSearch,
  play: dypPlay
};
export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
