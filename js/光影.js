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

// CupO-X（CatVodOpen 猫源）蜘蛛：光影（移植自本地 py/[高清]光影.py）
// 站点：apibfzy.com（macCMS provide API，全 JSON；线路 bfzym3u8 直链 m3u8，parse:0）
// 说明：py 版 127.0.0.1 多连接预取代理已去掉，直链播放
var GY_UA = 'Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36';
var GY_HOST = 'https://apibfzy.com';
var GY_API = '/api.php/provide/vod/';
var GY_IMG = 'https://p.bfp261112.com';
var GY_TYPES = {
  20: '电影片', 21: '动作片', 22: '喜剧片', 23: '恐怖片', 24: '科幻片',
  25: '爱情片', 26: '剧情片', 27: '战争片', 28: '纪录片', 29: '理论片',
  30: '连续剧', 31: '国产剧', 32: '欧美剧', 33: '香港剧', 34: '韩国剧',
  35: '台湾剧', 36: '日本剧', 37: '海外剧', 38: '泰国剧',
  39: '动漫片', 40: '国产动漫', 41: '日韩动漫', 42: '欧美动漫',
  43: '港台动漫', 44: '海外动漫',
  45: '综艺片', 46: '大陆综艺', 47: '港台综艺', 48: '日韩综艺', 49: '欧美综艺',
  50: '动画片', 51: '电影解说', 52: '预告片', 53: '体育赛事', 54: '足球',
  55: '篮球', 56: '网球', 57: '斯诺克',
  58: '短剧大全', 59: '重生民国', 60: '穿越年代', 61: '现代言情',
  62: '反转爽文', 63: '女恋总裁', 64: '闪婚离婚', 65: '都市脑洞',
  66: '古装仙侠', 68: 'AI漫剧'
};
var GY_GROUPS = [
  { tid: '20', subs: [20, 21, 22, 23, 24, 25, 26, 27, 28, 29] },
  { tid: '30', subs: [30, 31, 32, 33, 34, 35, 36, 37, 38] },
  { tid: '39', subs: [39, 40, 41, 42, 43, 44] },
  { tid: '45', subs: [45, 46, 47, 48, 49] },
  { tid: '58', subs: [58, 59, 60, 61, 62, 63, 64, 65, 66, 68] },
  { tid: '50', subs: [50, 51, 52, 53, 54, 55, 56, 57] }
];
var GY_NAMES = { '20': '电影', '30': '剧集', '39': '动漫', '45': '综艺', '58': '短剧', '50': '体育' };
var GY_DEFAULT_TID = { '20': '20', '30': '30', '39': '39', '45': '45', '58': '58', '50': '50' };

var GY_FILTER = (function () {
  var years = [{ n: '全部', v: '' }];
  for (var y = 2026; y >= 2000; y--) years.push({ n: String(y), v: String(y) });
  var areas = ['全部', '中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国',
    '泰国', '英国', '法国', '印度', 'other'];
  var bys = [['默认', ''], ['按时间', 'time'], ['按评分', 'score'], ['按热度', 'hits']];
  var out = {};
  for (var i = 0; i < GY_GROUPS.length; i++) {
    var g = GY_GROUPS[i];
    var subValues = [{ n: '全部', v: '' }];
    for (var j = 0; j < g.subs.length; j++) {
      var tid = g.subs[j];
      if (GY_TYPES[tid]) subValues.push({ n: GY_TYPES[tid], v: String(tid) });
    }
    out[g.tid] = [
      { key: 'class', name: '子类', value: subValues },
      { key: 'year', name: '年份', value: years },
      { key: 'area', name: '地区', value: areas.map(function (a) { return { n: a, v: a === '全部' ? '' : a }; }) },
      { key: 'by', name: '排序', value: bys.map(function (p) { return { n: p[0], v: p[1] }; }) }
    ];
  }
  return out;
})();

async function gyApi(qs) {
  var res = await __req(GY_HOST + GY_API + '?' + qs, {
    headers: { 'User-Agent': GY_UA, 'Referer': GY_HOST + '/', 'Accept': 'application/json, text/plain, */*' }
  });
  var text = String((res && res.content) || '').replace(/^\uFEFF/, '').trim();
  if (!text) return null;
  var data = JSON.parse(text);
  return data && data.code === 1 ? data : null;
}

function gyCard(v) {
  var pic = v.vod_pic || '';
  if (pic && pic.charAt(0) === '/') pic = GY_IMG + pic;
  return {
    vod_id: String(v.vod_id == null ? '' : v.vod_id),
    vod_name: v.vod_name || '',
    vod_pic: pic,
    vod_remarks: v.vod_remarks || ''
  };
}

function gyNum(value) {
  var n = parseFloat(value);
  return isNaN(n) ? 0 : n;
}

async function gyHome(filter) {
  var classes = [];
  for (var i = 0; i < GY_GROUPS.length; i++) {
    var tid = GY_GROUPS[i].tid;
    classes.push({ type_id: tid, type_name: GY_NAMES[tid] || tid });
  }
  return JSON.stringify({ class: classes, filters: GY_FILTER, list: [] });
}

async function gyHomeVod() {
  var d = await gyApi('ac=videolist&pg=1');
  return JSON.stringify({ list: ((d && d.list) || []).slice(0, 60).map(gyCard) });
}

async function gyCategory(tid, pg, filter, extend) {
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var page = Number(pg) || 1;
  var sub = String(ext['class'] == null ? '' : ext['class']).trim();
  var useTid = (/^\d+$/.test(sub) && GY_TYPES[sub]) ? sub : (GY_DEFAULT_TID[String(tid || '')] || '20');
  var d = await gyApi('ac=videolist&t=' + useTid + '&pg=' + page);
  if (!d) return JSON.stringify({ page: page, pagecount: 0, list: [] });
  var raw = (d.list || []).slice();
  var by = String(ext.by == null ? '' : ext.by).trim();
  if (by === 'time') raw.sort(function (a, b) { return String(b.vod_time || '').localeCompare(String(a.vod_time || '')); });
  if (by === 'score') raw.sort(function (a, b) { return gyNum(b.vod_score) - gyNum(a.vod_score); });
  if (by === 'hits') raw.sort(function (a, b) { return gyNum(b.vod_hits) - gyNum(a.vod_hits); });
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
    list: raw.map(gyCard)
  });
}

async function gySearch(wd, quick, pg) {
  var page = Number(pg) || 1;
  var d = await gyApi('ac=search&wd=' + encodeURIComponent(String(wd || '')) + '&pg=' + page);
  return JSON.stringify({ page: page, list: ((d && d.list) || []).map(gyCard) });
}

function gyCleanName(s) {
  return String(s == null ? '' : s).replace(/[$#]/g, ' ').trim();
}

async function gyDetail(id) {
  var vid = String(id || '').trim();
  if (!vid) throw Error('缺少影片 id');
  var d = await gyApi('ac=detail&ids=' + encodeURIComponent(vid));
  var v = d && d.list && d.list[0];
  if (!v) throw Error('影片详情为空');
  var pic = v.vod_pic || '';
  if (pic && pic.charAt(0) === '/') pic = GY_IMG + pic;
  var flags = String(v.vod_play_from || '').split('$$$').filter(function (x) { return String(x || '').trim(); });
  var urls = String(v.vod_play_url || '').split('$$$').filter(function (x) { return String(x || '').trim(); });
  if (!flags.length) flags = ['暴风资源'];
  if (!urls.length) throw Error('该影片无播放地址');
  var outUrls = urls.map(function (block) {
    return String(block || '').split('#').map(function (ep, idx) {
      var p = ep.indexOf('$');
      if (p < 0) return ep ? ('第' + (idx + 1) + '集$' + ep) : '';
      var name = gyCleanName(ep.slice(0, p)) || ('第' + (idx + 1) + '集');
      return name + '$' + ep.slice(p + 1);
    }).filter(function (x) { return !!x; }).join('#');
  });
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
      vod_play_url: outUrls.join('$$$')
    }]
  });
}

async function gyPlay(flag, id, flags) {
  var url = String(id || '').trim();
  if (url.indexOf('$') >= 0) url = url.slice(url.lastIndexOf('$') + 1);
  if (url.charAt(0) === '/') url = GY_HOST + url;
  return JSON.stringify({
    parse: 0,
    url: url,
    header: { 'User-Agent': GY_UA, 'Referer': GY_HOST + '/' }
  });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: gyHome,
  homeVod: gyHomeVod,
  category: gyCategory,
  detail: gyDetail,
  search: gySearch,
  play: gyPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
