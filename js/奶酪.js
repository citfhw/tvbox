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

// CupO-X（CatVodOpen 猫源）蜘蛛：奶酪（移植自本地 py/[高清]奶酪.py）
// 站点：dyttzy5.tv / caiji.dyttzyapi.com（macCMS provide API，全 JSON，直链 m3u8）
// 约定：export function __jsEvalReturn() 返回 { init, home, homeVod, category, detail, search, play }（原生 ESM）
// 说明：筛选键用 CupO-X 的 by / class / area / year（catvod_js_engine 只把这 4 个键放进 extend）
var DPN_UA = 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36';
var DPN_HOSTS = ['https://dyttzy5.tv', 'https://caiji.dyttzyapi.com'];
var DPN_API = '/api.php/provide/vod/from/dyttm3u8/';
var DPN_IMG = 'https://img.dytt-tupian.com';
var DPN_HOST = DPN_HOSTS[0];
var DPN_TYPES = {
  1: '电影片', 2: '连续剧', 3: '综艺片', 4: '动漫片', 6: '动作片', 7: '喜剧片', 8: '爱情片',
  9: '科幻片', 10: '恐怖片', 11: '剧情片', 12: '战争片', 13: '国产剧', 14: '香港剧', 15: '韩国剧',
  16: '欧美剧', 20: '记录片', 21: '台湾剧', 22: '日本剧', 23: '海外剧', 24: '泰国剧',
  25: '大陆综艺', 26: '港台综艺', 27: '日韩综艺', 28: '欧美综艺', 29: '国产动漫', 30: '日韩动漫',
  31: '欧美动漫', 32: '港台动漫', 33: '海外动漫', 34: '伦理片', 36: '短剧', 37: '动画片'
};
var DPN_TABS = [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 20, 21, 22,
  23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 33, 34, 36, 37];
var DPN_GROUPS = [
  { tid: '1', subs: [6, 7, 8, 9, 10, 12, 37, 20, 11, 34] },
  { tid: '2', subs: [16, 13, 14, 21, 15, 22, 23, 24] },
  { tid: '3', subs: [25, 26, 27, 28] },
  { tid: '4', subs: [29, 30, 31, 32, 33] },
  { tid: '36', subs: [36] },
  { tid: '900', subs: DPN_TABS }
];
var DPN_NAMES = { '1': '电影', '2': '电视剧', '3': '综艺', '4': '动漫', '36': '短剧', '900': '更多' };
var DPN_DEFAULT_TID = { '1': '6', '2': '16', '3': '25', '4': '29', '36': '36', '900': '36' };

var DPN_FILTER = (function () {
  var years = [{ n: '全部', v: '' }];
  for (var y = 2026; y >= 2000; y--) years.push({ n: String(y), v: String(y) });
  var areas = ['全部', '大陆', '中国大陆', '中国香港', '中国台湾', '美国', '日本',
    '韩国', '泰国', '英国', '法国', '印度', 'other'];
  var bys = [['默认', ''], ['按时间', 'time'], ['按评分', 'score'], ['按热度', 'hits']];
  var out = {};
  function build(subs) {
    var subValues = [{ n: '全部', v: '' }];
    for (var i = 0; i < subs.length; i++) {
      var name = DPN_TYPES[subs[i]];
      if (name) subValues.push({ n: name, v: String(subs[i]) });
    }
    return [
      { key: 'class', name: '子类', value: subValues },
      { key: 'year', name: '年份', value: years },
      { key: 'area', name: '地区', value: areas.map(function (v) { return { n: v, v: v === '全部' ? '' : v }; }) },
      { key: 'by', name: '排序', value: bys.map(function (p) { return { n: p[0], v: p[1] }; }) }
    ];
  }
  for (var i = 0; i < DPN_GROUPS.length; i++) out[DPN_GROUPS[i].tid] = build(DPN_GROUPS[i].subs);
  return out;
})();

async function dpnApi(qs) {
  var start = DPN_HOSTS.indexOf(DPN_HOST);
  if (start < 0) start = 0;
  var lastErr = null;
  for (var step = 0; step < DPN_HOSTS.length; step++) {
    var h = DPN_HOSTS[(start + step) % DPN_HOSTS.length];
    try {
      var res = await __req(h + DPN_API + '?' + qs, {
        headers: { 'User-Agent': DPN_UA, 'Referer': h + '/', 'Accept': 'application/json, text/plain, */*' }
      });
      var text = String((res && res.content) || '').replace(/^\uFEFF/, '').trim();
      var data = JSON.parse(text);
      if (data && data.code === 1) {
        DPN_HOST = h;
        return data;
      }
    } catch (e) {
      lastErr = e;
    }
  }
  return null;
}

function dpnCard(v) {
  var pic = v.vod_pic || '';
  if (pic && pic.charAt(0) === '/') pic = DPN_IMG + pic;
  return {
    vod_id: String(v.vod_id == null ? '' : v.vod_id),
    vod_name: v.vod_name || '',
    vod_pic: pic,
    vod_remarks: v.vod_remarks || ''
  };
}

function dpnNum(value) {
  var n = parseFloat(value);
  return isNaN(n) ? 0 : n;
}

async function dpnHome(filter) {
  var classes = [];
  for (var i = 0; i < DPN_GROUPS.length; i++) {
    var tid = DPN_GROUPS[i].tid;
    classes.push({ type_id: tid, type_name: DPN_NAMES[tid] || tid });
  }
  return JSON.stringify({ class: classes, filters: DPN_FILTER, list: [] });
}

async function dpnHomeVod() {
  var d = await dpnApi('ac=videolist&t=6&pg=1');
  return JSON.stringify({ list: ((d && d.list) || []).slice(0, 60).map(dpnCard) });
}

async function dpnCategory(tid, pg, filter, extend) {
  var page = Number(pg) || 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var sub = String(ext['class'] == null ? '' : ext['class']).trim();
  var useTid = (/^\d+$/.test(sub) && DPN_TYPES[sub]) ? sub : (DPN_DEFAULT_TID[String(tid || '')] || (DPN_TYPES[tid] ? String(tid) : '36'));
  var d = await dpnApi('ac=videolist&t=' + useTid + '&pg=' + page);
  if (!d) return JSON.stringify({ page: page, pagecount: 0, list: [] });
  var raw = (d.list || []).slice();
  var by = String(ext.by == null ? '' : ext.by).trim();
  if (by === 'time') raw.sort(function (a, b) { return String(b.vod_time || '').localeCompare(String(a.vod_time || '')); });
  if (by === 'score') raw.sort(function (a, b) { return dpnNum(b.vod_score) - dpnNum(a.vod_score); });
  if (by === 'hits') raw.sort(function (a, b) { return dpnNum(b.vod_hits) - dpnNum(a.vod_hits); });
  var year = String(ext.year == null ? '' : ext.year).trim();
  var area = String(ext.area == null ? '' : ext.area).trim();
  if (year || area) {
    raw = raw.filter(function (v) {
      if (year && String(v.vod_year || '').indexOf(year) < 0) return false;
      if (area && String(v.vod_area || '').toLowerCase().indexOf(area.toLowerCase()) < 0) return false;
      return true;
    });
  }
  return JSON.stringify({
    page: page,
    pagecount: Number(d.pagecount || 1),
    total: Number(d.total || raw.length),
    limit: Number(d.limit || 20),
    list: raw.map(dpnCard)
  });
}

async function dpnSearch(wd, quick, pg) {
  var page = Number(pg) || 1;
  var d = await dpnApi('ac=search&wd=' + encodeURIComponent(String(wd || '')) + '&pg=' + page);
  return JSON.stringify({ page: page, list: ((d && d.list) || []).map(dpnCard) });
}

async function dpnDetail(id) {
  var vid = String(id || '').trim();
  if (!vid) throw Error('缺少影片 id');
  var d = await dpnApi('ac=detail&ids=' + encodeURIComponent(vid));
  var v = d && d.list && d.list[0];
  if (!v) throw Error('影片详情为空');
  var pic = v.vod_pic || '';
  if (pic && pic.charAt(0) === '/') pic = DPN_IMG + pic;
  var flags = String(v.vod_play_from || '').split('$$$').filter(function (x) { return String(x || '').trim(); });
  var urls = String(v.vod_play_url || '').split('$$$').filter(function (x) { return String(x || '').trim(); });
  if (!urls.length) throw Error('该影片无播放地址');
  return JSON.stringify({
    list: [{
      vod_id: vid,
      vod_name: v.vod_name || '',
      vod_pic: pic,
      vod_year: String(v.vod_year || ''),
      vod_area: String(v.vod_area || ''),
      vod_remarks: v.vod_remarks || '',
      vod_content: String(v.vod_content || '').replace(/<[^>]+>/g, ''),
      vod_play_from: flags.join('$$$'),
      vod_play_url: urls.join('$$$')
    }]
  });
}

async function dpnPlay(flag, id, flags) {
  var url = String(id || '').trim();
  if (url.indexOf('$') >= 0) url = url.slice(url.lastIndexOf('$') + 1);
  if (url.charAt(0) === '/') url = DPN_IMG + url;
  var m = url.match(/^https?:\/\/([^\/]+)/i);
  var ref = m ? 'https://' + m[1] + '/' : DPN_HOST + '/';
  return JSON.stringify({
    parse: 0,
    url: url,
    header: { 'User-Agent': DPN_UA, 'Referer': ref, 'Origin': ref.replace(/\/$/, '') }
  });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: dpnHome,
  homeVod: dpnHomeVod,
  category: dpnCategory,
  detail: dpnDetail,
  search: dpnSearch,
  play: dpnPlay
};
export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
