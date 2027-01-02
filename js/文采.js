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

// CupO-X（CatVodOpen 猫源）蜘蛛：文采（移植自本地 py/[高清]文采.py）
// 站点：www.sunnafh.com 及其镜像（mw-movie 匿名 API，全 JSON）
// 签名：sign = sha1( md5(参数串 + &key=KEY&t=毫秒时间戳) )，请求头带 sign / t / referer
// 说明：动态分类/筛选已按 2026-12-31 站点数据固化；主域优先，失败时顺序回退镜像
var WC_KEY = 'cb808529bae6b6be45ecfab29a4889bc';
var WC_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
var WC_HOSTS = [
  'https://www.sunnafh.com',
  'https://y2s52n7.com',
  'https://m.9zhoukj.com',
  'https://m.jiabaide.cn',
  'https://m.sizhengxt.com',
  'https://www.hkybqufgh.com'
];
var WC_HOST = WC_HOSTS[0];
var WC_CLASSES = [
  { type_id: '1', type_name: '电影' },
  { type_id: '2', type_name: '电视剧' },
  { type_id: '3', type_name: '综艺' },
  { type_id: '4', type_name: '动漫' },
  { type_id: '88', type_name: '短剧' }
];
var WC_FILTER_RAW = { "1": { "area": ["中国大陆", "中国香港", "中国台湾", "美国", "日本", "韩国", "印度", "泰国", "英国", "法国", "其他"], "year": ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010", "2009~2000"] }, "2": { "area": ["中国大陆", "中国香港", "中国台湾", "日本", "韩国", "美国", "泰国", "其他"], "year": ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010"] }, "3": { "area": ["中国大陆", "中国香港", "中国台湾", "日本", "韩国", "美国", "其他"], "year": ["2026", "2025", "2024", "2023", "2022", "2021", "2020"] }, "4": { "area": ["中国大陆", "日本", "美国", "其他"], "year": ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "2019", "2018", "2017", "2016", "2015", "2014", "2013", "2012", "2011", "2010"] }, "88": { "area": [], "year": ["2026", "2025", "2024", "2023", "2022", "2021", "2020", "更早"] } };

var WC_FILTER = (function () {
  var out = {};
  for (var tid in WC_FILTER_RAW) {
    var blk = WC_FILTER_RAW[tid];
    var groups = [];
    if (blk.area && blk.area.length) {
      groups.push({
        key: 'area', name: '地区',
        value: [{ n: '全部', v: '' }].concat(blk.area.map(function (a) { return { n: a, v: a }; }))
      });
    }
    if (blk.year && blk.year.length) {
      groups.push({
        key: 'year', name: '年份',
        value: [{ n: '全部', v: '' }].concat(blk.year.map(function (y) { return { n: y, v: y }; }))
      });
    }
    out[tid] = groups;
  }
  return out;
})();

function wcSign(e) {
  return CryptoJS.SHA1(CryptoJS.MD5(e).toString()).toString();
}

async function wcGet(path, eTpl) {
  var order = [WC_HOST].concat(WC_HOSTS.filter(function (h) { return h !== WC_HOST; }));
  var lastErr = null;
  for (var i = 0; i < order.length; i++) {
    var h = order[i];
    try {
      var t = String(Date.now());
      var e = eTpl.replace(/\{t\}/g, t);
      var res = await __req(h + path, {
        headers: {
          'User-Agent': WC_UA,
          'Accept': 'application/json, text/plain, */*',
          'sign': wcSign(e),
          't': t,
          'referer': h + '/'
        }
      });
      var j = JSON.parse(String((res && res.content) || '').trim());
      if (j && (j.code === 200 || j.data != null)) {
        WC_HOST = h;
        return j;
      }
      lastErr = Error('接口返回异常');
    } catch (err) {
      lastErr = err;
    }
  }
  if (lastErr) throw lastErr;
  return {};
}

function wcVod(it) {
  if (!it || !it.vodId) return null;
  return {
    vod_id: String(it.vodId),
    vod_name: it.vodName || '',
    vod_pic: it.vodPic || '',
    vod_remarks: it.vodRemarks || it.vodVersion || ''
  };
}

async function wcHome(filter) {
  return JSON.stringify({ class: WC_CLASSES, filters: WC_FILTER, list: [] });
}

async function wcHomeVod() {
  var j = await wcGet('/api/mw-movie/anonymous/v1/home/all/list', 'key=' + WC_KEY + '&t={t}');
  var data = j.data || {};
  var out = [];
  var seen = {};
  for (var k in data) {
    var blk = data[k];
    if (!blk || typeof blk !== 'object' || !blk.list) continue;
    for (var i = 0; i < blk.list.length; i++) {
      var v = wcVod(blk.list[i]);
      if (v && !seen[v.vod_id]) {
        seen[v.vod_id] = 1;
        out.push(v);
      }
    }
  }
  return JSON.stringify({ list: out.slice(0, 90) });
}

async function wcCategory(tid, pg, filter, extend) {
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var page = Math.max(1, Number(pg) || 1);
  var cid = String(tid || '1');
  var area = String(ext.area == null ? '' : ext.area);
  var year = String(ext.year == null ? '' : ext.year);
  var path = '/api/mw-movie/anonymous/video/list?type1=' + encodeURIComponent(cid) +
    '&pageNum=' + page + '&area=' + encodeURIComponent(area) + '&year=' + encodeURIComponent(year);
  var e = 'area=' + area + '&pageNum=' + page + '&type1=' + cid + '&year=' + year + '&key=' + WC_KEY + '&t={t}';
  var j = await wcGet(path, e);
  var d = j.data || {};
  var list = [];
  for (var i = 0; i < (d.list || []).length; i++) {
    var v = wcVod(d.list[i]);
    if (v) list.push(v);
  }
  var pc = Number(d.totalPage || 1) || 1;
  if (!list.length && page > 1) pc = page - 1;
  return JSON.stringify({
    page: page,
    pagecount: Math.max(1, pc),
    limit: list.length || 48,
    total: Number(d.totalCount || list.length),
    list: list
  });
}

async function wcSearch(wd, quick, pg) {
  var page = Math.max(1, Number(pg) || 1);
  var kw = String(wd || '');
  var ps = 30;
  var path = '/api/mw-movie/anonymous/video/searchByWord?keyword=' + encodeURIComponent(kw) +
    '&pageNum=' + page + '&pageSize=' + ps;
  var e = 'keyword=' + kw + '&pageNum=' + page + '&pageSize=' + ps + '&key=' + WC_KEY + '&t={t}';
  var j = await wcGet(path, e);
  var r = ((j.data || {}).result || {});
  var list = [];
  for (var i = 0; i < (r.list || []).length; i++) {
    var v = wcVod(r.list[i]);
    if (v) list.push(v);
  }
  return JSON.stringify({ page: page, pagecount: Math.max(1, Number(r.totalPage || 1)), total: Number(r.totalCount || list.length), limit: ps, list: list });
}

async function wcDetail(id) {
  var vid = String(id || '').split('-')[0].trim();
  if (!vid) throw Error('缺少影片 id');
  var j = await wcGet('/api/mw-movie/anonymous/video/detail?id=' + encodeURIComponent(vid),
    'id=' + vid + '&key=' + WC_KEY + '&t={t}');
  var d = j.data || {};
  if (!d || !d.vodId) throw Error('影片详情为空');
  var eps = [];
  var epList = d.episodeList || [];
  for (var i = 0; i < epList.length; i++) {
    var ep = epList[i];
    if (!ep || !ep.nid) continue;
    var name = String(ep.name == null ? '' : ep.name).replace(/[$#]/g, ' ').trim();
    if (!name) name = '第' + (i + 1) + '集';
    if (/^\d+$/.test(name)) name = '第' + name + '集';
    eps.push(name + '$' + vid + '-' + ep.nid);
  }
  if (!eps.length) throw Error('该影片无播放地址');
  return JSON.stringify({
    list: [{
      vod_id: String(d.vodId || vid),
      vod_name: d.vodName || '',
      vod_pic: d.vodPic || '',
      type_name: d.typeName || d.vodClass || '',
      vod_year: String(d.vodYear || ''),
      vod_area: String(d.vodArea || ''),
      vod_actor: d.vodActor || '',
      vod_director: d.vodDirector || '',
      vod_remarks: d.vodRemarks || '',
      vod_content: String(d.vodContent || '').replace(/<[^>]+>/g, ''),
      vod_play_from: '文采',
      vod_play_url: eps.join('#')
    }]
  });
}

async function wcPlay(flag, id, flags) {
  var s = String(id || '').trim();
  if (s.indexOf('$') >= 0) {
    var parts = s.split('$');
    s = parts[parts.length - 1];
  }
  var vid = s, nid = '';
  var pos = s.indexOf('-');
  if (pos >= 0) { vid = s.slice(0, pos); nid = s.slice(pos + 1); }
  var path = '/api/mw-movie/anonymous/v2/video/episode/url?id=' + encodeURIComponent(vid) + '&nid=' + encodeURIComponent(nid);
  var e = 'id=' + vid + '&nid=' + nid + '&key=' + WC_KEY + '&t={t}';
  try {
    var j = await wcGet(path, e);
    var lst = ((j.data || {}).list || []);
    var pick = null;
    var f = String(flag || '');
    for (var i = 0; i < lst.length; i++) {
      if (f && lst[i].resolutionName && String(lst[i].resolutionName).indexOf(f) >= 0) { pick = lst[i]; break; }
    }
    if (!pick && lst.length) pick = lst[0];
    var u = pick && pick.url ? String(pick.url) : '';
    if (u) {
      return JSON.stringify({ parse: 0, url: u, header: { 'User-Agent': WC_UA, 'Referer': WC_HOST + '/' } });
    }
  } catch (err) { /* fallthrough */ }
  return JSON.stringify({ parse: 1, url: WC_HOST + path, header: { 'User-Agent': WC_UA, 'Referer': WC_HOST + '/' } });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: wcHome,
  homeVod: wcHomeVod,
  category: wcCategory,
  detail: wcDetail,
  search: wcSearch,
  play: wcPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
