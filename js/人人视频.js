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

// CupO-X（CatVodOpen 猫源）蜘蛛：人人视频（移植自本地 py/[标清]人人视频.py）
// API：https://api.yichengwlkj.com（备 https://api.rrmj.plus），站源 https://mh.yichengwlkj.com
// 签名：HMAC-SHA256(x-ca-sign) + AES-128-ECB 响应解密（服务端明文/密文随机出现，双分支）+ AES-128-CBC 播放地址解密
// 线路：服务端按账号 token 鉴权（游客只有标清/试看 5 分钟），可在 cat.json ext 填 token=xxx 解锁
// 海报：img.bwcgee.cn 有 Referer 防盗链（白名单 *.yichengwlkj.com，空 Referer/其他站 Referer 均 403）
//       ——CupO-X 宿主无本地代理能力，直链出图依赖壳；如需稳定出图需外部带 Referer 图片代理
var RR_SECRET = 'ES513W0B1CsdUrR13Qk5EgDAKPeeKZY';
var RR_RESP_KEY = '3b744389882a4067';
var RR_PLAY_IV = 'b1da7878016e4e2b';
var RR_API_BASES = ['https://api.yichengwlkj.com', 'https://api.rrmj.plus'];
var RR_ORIGIN = 'https://mh.yichengwlkj.com';
var RR_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36';
var RR_DEVICE = 'A1B2C3D4-E5F6-4A7B-8C9D-0E1F2A3B4C5D';
var RR_CLIENT_TYPE = 'web_pc';
var RR_CLIENT_VERSION = '1.0.0';
var RR_ROWS = 48;
var RR_PACE_MS = 900;      // 详情/播放接口 0.9s 间隔（防 429）
var RR_TOKEN = '';         // init(ext) 可覆盖

// —— 筛选表（2026-12-26 对照 /pc/sort 与 get_drama_filter 实测校准）——
var RR_F_SORT = [['最热', 'hot'], ['最新', 'new'], ['好评', 'score'], ['讨论最多', 'discuss']];
var RR_F_AREA = [['全部', ''], ['美国', '美国'], ['英国', '英国'], ['韩国', '韩国'],
  ['日本', '日本'], ['泰国', '泰国'], ['中国大陆', '中国大陆'],
  ['中国香港', '中国香港'], ['中国台湾', '中国台湾'], ['其他', '其他']];
var RR_F_PLOT = ['剧情', '喜剧', '动作', '冒险', '爱情', '动画', '歌舞', '医疗', '科幻', '奇幻',
  '悬疑', '惊悚', '犯罪', '传记', '历史', '战争', '灾难', '美食', '真人秀', '脱口秀'];
var RR_F_YEAR = [['全部', ''], ['2026', '2026'], ['2025', '2025'], ['2024', '2024'],
  ['2023', '2023'], ['2022', '2022'], ['2021', '2021'],
  ['2011-2020', '2011-2020'], ['2000-2010', '2000-2010'],
  ['90年代', '90年代'], ['80年代', '80年代']];
// 「外冷内热(14723)」「完美主义(15077)」实测 0 条，不放；season_new（即将上线）与期待榜(254)已下线
var RR_F_LABEL = [['不限', ''], ['完结', 'serializedStatus1'], ['剧情', '2679'], ['奇幻', '2878'],
  ['漫改', '2498'], ['治愈', '2133'], ['喜剧', '2936'], ['豪门恩怨', '2670'],
  ['权谋', '2615'], ['娱乐圈', '2581']];
var RR_F_LABEL_MOVIE = [['不限', ''], ['剧情', '2679'], ['奇幻', '2878'], ['漫改', '2498'],
  ['治愈', '2133'], ['喜剧', '2936'], ['权谋', '2615']];
var RR_F_LABEL_PLAYLET = [['不限', ''], ['完结', 'serializedStatus1'], ['奇幻', '2878'],
  ['豪门恩怨', '2670'], ['权谋', '2615']];
var RR_F_LABEL_COMIC = [['不限', ''], ['完结', 'serializedStatus1'], ['奇幻', '2878'],
  ['喜剧', '2936'], ['漫改', '2498'], ['剧情', '2679']];
var RR_F_LABEL_VARIETY = [['不限', ''], ['完结', 'serializedStatus1'], ['治愈', '2133'],
  ['娱乐圈', '2581']];
var RR_F_LABEL_DOC = [['不限', ''], ['完结', 'serializedStatus1'], ['剧情', '2679'],
  ['娱乐圈', '2581']];
var RR_LABEL_BY_TYPE = {
  'TV': RR_F_LABEL, 'MOVIE': RR_F_LABEL_MOVIE, 'PLAYLET': RR_F_LABEL_PLAYLET,
  'COMIC': RR_F_LABEL_COMIC, 'VARIETY': RR_F_LABEL_VARIETY, 'DOCUMENTARY': RR_F_LABEL_DOC
};
var RR_F_DRAMA = [['全部', ''], ['电视剧', 'TV'], ['电影', 'MOVIE'], ['短剧', 'PLAYLET'],
  ['动漫', 'COMIC'], ['综艺', 'VARIETY'], ['纪录片', 'DOCUMENTARY']];
var RR_F_TOP = [['热播榜·全部', '9'], ['热播榜·电影', '13'], ['热播榜·美剧', '16'],
  ['热播榜·韩剧', '12'], ['热播榜·日剧', '11'], ['热播榜·英剧', '15'],
  ['热播榜·泰剧', '14'], ['热搜榜·全部', '156'], ['飙升榜·全部', '213'],
  ['经典榜·全部', '278']];

// (tid, name, mode, dramaType, baseArea)
var RR_CHANNELS = [
  ['index', '精选', 'page', '', ''],
  ['tv', '电视剧', 'filter', 'TV', ''],
  ['movie', '电影', 'filter', 'MOVIE', ''],
  ['us', '美剧', 'filter', 'TV', '美国'],
  ['kr', '韩剧', 'filter', 'TV', '韩国'],
  ['jp', '日剧', 'filter', 'TV', '日本'],
  ['uk', '英剧', 'filter', 'TV', '英国'],
  ['playlet', '短剧', 'filter', 'PLAYLET', ''],
  ['anime', '动漫', 'filter', 'COMIC', ''],
  ['variety', '综艺', 'filter', 'VARIETY', ''],
  ['documentary', '纪录片', 'filter', 'DOCUMENTARY', ''],
  ['filter', '片库', 'filter', '', ''],
  ['rank', '榜单', 'rank', '', '']
];
var RR_CH_META = {};
for (var _ci = 0; _ci < RR_CHANNELS.length; _ci++) RR_CH_META[RR_CHANNELS[_ci][0]] = RR_CHANNELS[_ci];

// —— 工具 ——
function rrStr(v) {
  if (v == null) return '';
  if (v === true) return 'true';
  if (v === false) return 'false';
  return String(v).trim();
}
/* 忙等替代 setTimeout：OK影视 5.1.6 实测正延时 setTimeout 在部分 promise 链里不回调（卡死），
 * 这里 1.2s 内的退避节流改为同步忙等，CupO-X / OK影视 两端一致。 */
function rrDelay(ms) { ms = Number(ms) || 0; if (ms > 0) { var end = Date.now() + ms; while (Date.now() < end) { } } return Promise.resolve(); }
function rrYear() { return new Date().getFullYear(); }
function rrStripTags(s) { return rrStr(s).replace(/<[^>]+>/g, ''); }

var RR_CLOCK_OFFSET = 0;
var RR_CLOCK_SYNCED_AT = 0;
function rrTs() {
  var now = Date.now();
  if (RR_CLOCK_SYNCED_AT && now - RR_CLOCK_SYNCED_AT < 300000) return now + RR_CLOCK_OFFSET;
  return now;
}
var RR_NEXT_PLAY_AT = 0;
async function rrWaitPace() {
  var now = Date.now();
  if (now < RR_NEXT_PLAY_AT) {
    await rrDelay(RR_NEXT_PLAY_AT - now);
    RR_NEXT_PLAY_AT += RR_PACE_MS;
  } else {
    RR_NEXT_PLAY_AT = now + RR_PACE_MS;
  }
}

// —— 签名请求（双 API base 兜底，429 退避重试一次）——
function rrSortedQuery(query) {
  var keys = Object.keys(query || {}).sort();
  return keys.map(function (k) {
    return encodeURIComponent(k) + '=' + encodeURIComponent(rrStr(query[k]));
  }).join('&');
}

// 双端一致的 AES 解密（OK影视 原生 aesX 对 ECB+空 IV 行为与 CupO-X prelude 不同，统一走 CryptoJS）
function rrAesDec(text, key, iv) {
  var keyWA = CryptoJS.enc.Utf8.parse(String(key));
  var cfg = { mode: iv ? CryptoJS.mode.CBC : CryptoJS.mode.ECB, padding: CryptoJS.pad.Pkcs7 };
  if (iv) cfg.iv = CryptoJS.enc.Utf8.parse(String(iv));
  var ct = CryptoJS.enc.Base64.parse(String(text));
  var cp = (CryptoJS.lib.CipherParams && typeof CryptoJS.lib.CipherParams.create === 'function')
    ? CryptoJS.lib.CipherParams.create({ ciphertext: ct })
    : { ciphertext: ct };
  var dec = CryptoJS.AES.decrypt(cp, keyWA, cfg);
  return dec.toString(CryptoJS.enc.Utf8);
}
function rrOnce(base, signPath, method, body) {
  var ts = String(rrTs());
  var msg = method + '\naliId:' + RR_DEVICE + '\nct:' + RR_CLIENT_TYPE +
    '\ncv:' + RR_CLIENT_VERSION + '\nt:' + ts + '\n' + signPath;
  var sig = CryptoJS.enc.Base64.stringify(CryptoJS.HmacSHA256(msg, RR_SECRET));
  var headers = {
    'User-Agent': RR_UA,
    'Accept': 'application/json, text/plain, */*',
    'Origin': RR_ORIGIN,
    'Referer': RR_ORIGIN + '/',
    'clientType': RR_CLIENT_TYPE, 'ct': RR_CLIENT_TYPE,
    'clientVersion': RR_CLIENT_VERSION, 'cv': RR_CLIENT_VERSION,
    'deviceId': RR_DEVICE, 'umid': RR_DEVICE, 'aliId': RR_DEVICE,
    'uet': '9', 'token': RR_TOKEN, 't': ts, 'x-ca-sign': sig
  };
  var opts = { headers: headers, timeout: 15 };
  if (body) { opts.method = 'POST'; opts.postType = 'json'; opts.data = body; }
  return __req(base + signPath, opts);
}

async function rrRequest(path, query, method, body, pace) {
  method = String(method || 'GET').toUpperCase();
  var qs = rrSortedQuery(query);
  var signPath = path + (qs ? '?' + qs : '');
  var lastBaseFail = false;
  for (var bi = 0; bi < RR_API_BASES.length; bi++) {
    for (var attempt = 0; attempt < 2; attempt++) {
      if (pace) await rrWaitPace();
      var res;
      try {
        res = await rrOnce(RR_API_BASES[bi], signPath, method, body || null);
      } catch (e) {
        lastBaseFail = true;
        break;                       // 网络异常 → 换下一个 base
      }
      var code = (res && res.code) || 0;
      var srv = res && res.headers && (res.headers.servertimestamp || res.headers.ServerTimestamp);
      if (srv && /^\d+$/.test(rrStr(srv))) {
        RR_CLOCK_OFFSET = parseInt(srv, 10) - Date.now();
        RR_CLOCK_SYNCED_AT = Date.now();
      }
      if (code === 429) {
        if (attempt === 0) { await rrDelay(1200); continue; }
        lastBaseFail = true;
        break;
      }
      if (code >= 500 || (code !== 200 && bi + 1 < RR_API_BASES.length)) {
        lastBaseFail = true;
        break;
      }
      if (code !== 200) return null;
      var text = String((res && res.content) || '').trim();
      var env;
      try {
        if (text.charAt(0) === '{' || text.charAt(0) === '[') {
          env = JSON.parse(text);
        } else {
          env = JSON.parse(rrAesDec(text, RR_RESP_KEY, ''));
        }
      } catch (e) { return null; }
      var ec = rrStr(env && env.code);
      if (ec && ec !== '0000' && ec !== '00000') return null;
      return env;
    }
    if (!lastBaseFail) break;
  }
  return null;
}

// —— 卡片 ——
function rrCard(d) {
  if (!d || typeof d !== 'object') return null;
  var vid = rrStr(d.dramaId || d.id);
  var title = rrStripTags(d.title || d.name);
  if (!vid || !title) return null;
  var pic = rrStr(d.coverUrl || d.cover3Url || d.cover || d.verticalUrl || d.cover3);
  var tags = d.tag_special || d.normalTagList || d.plotTypeList || [];
  var tagArr = [];
  if (Array.isArray(tags)) {
    for (var i = 0; i < tags.length; i++) {
      var t = tags[i];
      tagArr.push(rrStr(t && typeof t === 'object' ? t.name : t));
    }
  }
  return {
    vod_id: vid,
    vod_name: title,
    vod_sub: rrStripTags(d.subtitle),
    vod_pic: pic,
    vod_year: rrStr(d.year),
    vod_area: rrStr(d.area),
    vod_score: rrStr(d.score),
    vod_remarks: rrStr(d.cornerMark) || rrStripTags(d.subtitle),
    type_name: rrStr(d.dramaType || d.classify) || '影视',
    vod_tag: tagArr.filter(Boolean).slice(0, 6).join(','),
    vod_content: rrStripTags(d.brief || d.description || d.shortDesc || d.sortDesc),
    vod_actor: rrStr(d.actor),
    vod_director: rrStr(d.director)
  };
}

function rrIsUpcomingGroup(it) {
  if (!it || typeof it !== 'object') return false;
  if (rrStr(it.seriesName) === '期待榜') return true;
  if (rrStr(it.seriesId) === '254') return true;
  return rrStr(it.targetId).indexOf('seriesId=254') >= 0;
}

var RR_EXPECT_CACHE = null;   // [fetchedAt, Set(ids)]
async function rrExpectationIds() {
  var now = Date.now();
  if (RR_EXPECT_CACHE && now - RR_EXPECT_CACHE[0] < 3600000) return RR_EXPECT_CACHE[1];
  var ids = {};
  var env = await rrRequest('/m-station/top/drama/list',
    { topId: '254', pageNum: '1', pageSize: '50' });
  var content = (env && env.data && env.data.content) || [];
  for (var i = 0; i < content.length; i++) {
    var vid = rrStr(content[i].dramaId || content[i].id);
    if (vid) ids[vid] = 1;
  }
  RR_EXPECT_CACHE = [now, ids];
  return ids;
}

function rrIsUpcoming(d, expectIds) {
  if (!d || typeof d !== 'object') return false;
  var y = rrStr(d.year);
  if (/^\d{4}$/.test(y) && parseInt(y, 10) > rrYear()) return true;
  if (expectIds) {
    var vid = rrStr(d.dramaId || d.id);
    if (vid && expectIds[vid]) return true;
  }
  return false;
}

function rrSections(data) {
  var out = [], seen = {};
  var sections = (data && data.sections) || [];
  for (var i = 0; i < sections.length; i++) {
    var s = sections[i];
    if (!s || typeof s !== 'object') continue;
    var st = rrStr(s.sectionType);
    if (st === 'INFO_FLOW' || st === 'PLAYLET_INFO_FLOW') continue;
    var raw = [];
    var scs = s.sectionContents || [];
    for (var j = 0; j < scs.length; j++) {
      var item = scs[j];
      if (item && typeof item === 'object' && item.series) {
        if (rrIsUpcomingGroup(item)) continue;   // 期待榜整组跳过
        raw = raw.concat(item.series);
      } else if (item && typeof item === 'object') {
        raw.push(item);
      }
    }
    raw = raw.concat(s.content || [], s.dramaList || []);
    for (var k = 0; k < raw.length; k++) {
      if (rrIsUpcoming(raw[k])) continue;
      var c = rrCard(raw[k]);
      if (c && !seen[c.vod_id]) { seen[c.vod_id] = 1; out.push(c); }
    }
  }
  return out;
}

async function rrPageIndex(pg) {
  var env = await rrRequest('/m-station/app/page',
    { position: 'CHANNEL_INDEX', pageNum: String(pg), personalRecommend: '0' });
  var data = (env && env.data) || {};
  return [rrSections(data), data.isEnd ? true : false];
}

// —— 筛选面板 ——
function rrGrp(key, name, pairs) {
  var vals = [];
  for (var i = 0; i < pairs.length; i++) vals.push({ n: pairs[i][0], v: pairs[i][1] });
  return { key: key, name: name, value: vals };
}
function rrPlotGrp() {
  var vals = [{ n: '全部', v: '' }];
  for (var i = 0; i < RR_F_PLOT.length; i++) vals.push({ n: RR_F_PLOT[i], v: RR_F_PLOT[i] });
  return { key: 'plotType', name: '类型', value: vals };
}
var RR_FILTERS = (function () {
  var f = {};
  for (var i = 0; i < RR_CHANNELS.length; i++) {
    var tid = RR_CHANNELS[i][0], mode = RR_CHANNELS[i][2], dtype = RR_CHANNELS[i][3], barea = RR_CHANNELS[i][4];
    if (mode === 'rank') { f[tid] = [rrGrp('topId', '榜单', RR_F_TOP)]; continue; }
    var items = [];
    if (tid === 'filter') items.push(rrGrp('dramaType', '分类', RR_F_DRAMA));
    items.push(rrGrp('sort', '排序', RR_F_SORT));
    if (!barea && tid !== 'playlet') items.push(rrGrp('area', '地区', RR_F_AREA));
    items.push(rrPlotGrp());
    items.push(rrGrp('year', '年份', RR_F_YEAR));
    items.push(rrGrp('contentLabel', '标签', RR_LABEL_BY_TYPE[dtype] || RR_F_LABEL));
    f[tid] = items;
  }
  return f;
})();

function rrExtPick(ext, key) {
  var v = rrStr(ext && ext[key]);
  if (['全部', '不限', '地区', '类型', '年份', '分类', '默认', '全部地区', '片库'].indexOf(v) >= 0) return '';
  return v;
}
function rrHasFilter(ext) {
  if (!ext || typeof ext !== 'object') return false;
  var sort = rrExtPick(ext, 'sort');
  if (sort && sort !== 'hot') return true;
  var keys = ['area', 'plotType', 'year', 'contentLabel', 'dramaType', 'topId'];
  for (var i = 0; i < keys.length; i++) if (rrExtPick(ext, keys[i])) return true;
  return false;
}

// —— Spider 契约 ——

async function rrHome(filter) {
  var result = { class: RR_CHANNELS.map(function (c) { return { type_id: c[0], type_name: c[1] }; }) };
  if (filter) result.filters = RR_FILTERS;
  return JSON.stringify(result);
}

async function rrHomeVod() {
  var r = await rrPageIndex(1).catch(function () { return [[], false]; });
  return JSON.stringify({ list: r[0] });
}

async function rrCategory(tid, pg, filter, extend) {
  var tidS = rrStr(tid) || 'filter';
  if (!(tidS in RR_CH_META)) tidS = 'filter';
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var meta = RR_CH_META[tidS];
  var mode = meta[2], baseType = meta[3], baseArea = meta[4];

  if (mode === 'rank') {
    var top = rrExtPick(ext, 'topId') || '9';
    var okTop = false;
    for (var i = 0; i < RR_F_TOP.length; i++) if (RR_F_TOP[i][1] === top) { okTop = true; break; }
    if (!okTop) top = '9';
    var renv = await rrRequest('/m-station/top/drama/list',
      { topId: top, pageNum: String(page), pageSize: String(RR_ROWS) });
    var rdata = (renv && renv.data) || {};
    var rlist = [], rseen = {};
    var rcontent = rdata.content || [];
    for (var j = 0; j < rcontent.length; j++) {
      if (rrIsUpcoming(rcontent[j])) continue;
      var rc = rrCard(rcontent[j]);
      if (rc && !rseen[rc.vod_id]) { rseen[rc.vod_id] = 1; rlist.push(rc); }
    }
    var rtotal = parseInt(rdata.total, 10) || 0;
    var rpc = rtotal ? Math.ceil(rtotal / RR_ROWS) : (rlist.length >= RR_ROWS ? page + 1 : page);
    return JSON.stringify({ list: rlist, page: page, pagecount: Math.max(1, rpc), limit: RR_ROWS, total: rtotal });
  }

  if (tidS === 'index' && !rrHasFilter(ext)) {
    var pr = await rrPageIndex(page);
    var plist = pr[0], isEnd = pr[1];
    return JSON.stringify({
      list: plist, page: page,
      pagecount: isEnd ? page : page + 1, limit: plist.length, total: 0
    });
  }

  var sort = rrExtPick(ext, 'sort') || 'hot';
  var okSort = false;
  for (var k = 0; k < RR_F_SORT.length; k++) if (RR_F_SORT[k][1] === sort) { okSort = true; break; }
  if (!okSort) sort = 'hot';
  var body = {
    area: rrExtPick(ext, 'area') || baseArea,
    sort: sort,
    year: rrExtPick(ext, 'year'),
    dramaType: (tidS === 'filter' ? rrExtPick(ext, 'dramaType') : '') || baseType,
    plotType: rrExtPick(ext, 'plotType'),
    contentLabel: rrExtPick(ext, 'contentLabel'),
    page: page,
    rows: RR_ROWS
  };
  var env = await rrRequest('/m-station/drama/drama_filter_search', null, 'POST', body);
  var rows = (env && env.data) || [];
  if (!Array.isArray(rows)) rows = [];
  var list = [], seen = {};
  for (var m = 0; m < rows.length; m++) {
    if (rrIsUpcoming(rows[m])) continue;
    var c = rrCard(rows[m]);
    if (c && !seen[c.vod_id]) { seen[c.vod_id] = 1; list.push(c); }
  }
  var total = parseInt((env && env.recordsTotal), 10) || 0;
  var pc = total ? Math.ceil(total / RR_ROWS) : (list.length >= RR_ROWS ? page + 1 : page);
  return JSON.stringify({ list: list, page: page, pagecount: Math.max(1, pc), limit: RR_ROWS, total: total });
}

var RR_SEARCH_CURSORS = {};   // (kw|pg) -> search_after
async function rrSearch(wd, quick, pg) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var key = rrStr(wd);
  var q = { keywords: key, size: '30', order: 'match', isExecuteVipActivity: 'true' };
  if (page > 1) {
    var cur = RR_SEARCH_CURSORS[key + '|' + (page - 1)];
    if (!cur) return JSON.stringify({ list: [], page: page, pagecount: page, limit: 30, total: 0 });
    q.search_after = cur;
  }
  var env = await rrRequest('/m-station/search/drama', q);
  var data = (env && env.data) || {};
  var expectIds = await rrExpectationIds().catch(function () { return null; });
  var list = [], seen = {}, nxt = '';
  var rows = data.searchDramaList || [];
  for (var i = 0; i < rows.length; i++) {
    var r = rows[i];
    if (rrIsUpcoming(r, expectIds)) continue;
    var c = rrCard(r);
    if (c && !seen[c.vod_id]) { seen[c.vod_id] = 1; list.push(c); }
    if (r && r.search_after) nxt = rrStr(r.search_after);
  }
  if (nxt) RR_SEARCH_CURSORS[key + '|' + page] = nxt;
  return JSON.stringify({ list: list, page: page, pagecount: nxt ? page + 1 : page, limit: 30, total: 0 });
}

function rrDecryptUrl(raw, sign) {
  raw = rrStr(raw);
  if (!raw) return '';
  if (raw.indexOf('http://') === 0 || raw.indexOf('https://') === 0) return raw;
  sign = rrStr(sign);
  if (sign.length < 20) return '';
  try {
    return rrAesDec(raw, sign.slice(4, 20), RR_PLAY_IV);
  } catch (e) { return ''; }
}

async function rrDetail(id) {
  var vid = rrStr(id).split('|')[0].split('/').pop();
  if (!vid) return JSON.stringify({ list: [] });
  var env = await rrRequest('/m-station/drama/page', {
    dramaId: vid, hsdrOpen: '0', isAgeLimit: '0',
    hevcOpen: '0', quality: 'AI4K', tria4k: '0', retryFlag: '3'
  }, 'GET', null, true);
  var data = (env && env.data) || {};
  var info = data.dramaInfo || {};
  var card = rrCard(info) || { vod_id: vid, vod_name: '', vod_pic: '', type_name: '影视' };
  var eps = data.episodeList || [];
  var wi = data.watchInfo || {};
  var sign = rrStr(data.newSign) || rrStr(wi.newSign);

  if (!eps.length) {
    // 网页受限剧集（playRestricted=3）无正片集，回退预告片
    var trs = data.trailerList || [];
    var urls = [];
    for (var i = 0; i < trs.length; i++) {
      var u = rrDecryptUrl(trs[i].url || trs[i].playUrl || trs[i].videoPlayLink, sign);
      if (!u) continue;
      var label = rrStr(trs[i].title) || rrStr(trs[i].name) || ('预告' + (i + 1));
      urls.push(label + '$' + u);
    }
    if (!urls.length) return JSON.stringify({ list: [] });
    card.vod_play_from = '预告';
    card.vod_play_url = urls.join('#');
    return JSON.stringify({ list: [card] });
  }

  var quals = wi.sortedItems || data.sortedItems || [];
  var playable = [];
  for (var q = 0; q < quals.length; q++) {
    if (quals[q].canPlay && rrStr(quals[q].qualityCode)) playable.push(rrStr(quals[q].qualityCode));
  }
  if (!playable.length) playable = ['SD'];
  var fromNames = [], fromUrls = [];
  for (var p = 0; p < playable.length; p++) {
    var qc = playable[p], qname = '';
    for (var w = 0; w < quals.length; w++) {
      if (rrStr(quals[w].qualityCode) === qc) { qname = rrStr(quals[w].qualityDescription); break; }
    }
    fromNames.push(qname || qc);
    var epsUrls = [];
    for (var e = 0; e < eps.length; e++) {
      var ep = eps[e];
      var sid = rrStr(ep.sid || ep.id);
      if (!sid) continue;
      var epLabel = rrStr(ep.title) || rrStr(ep.text) || ('第' + (e + 1) + '集');
      if (!RR_TOKEN && rrStr(ep.feeMode) === 'vip' && data.fiveMinutePlayInfo) {
        epLabel += '·试看5分钟';
      }
      epsUrls.push(epLabel + '$' + vid + '|' + sid + '|' + qc);
    }
    fromUrls.push(epsUrls.join('#'));
  }
  card.vod_play_from = fromNames.join('$$$');
  card.vod_play_url = fromUrls.join('$$$');
  return JSON.stringify({ list: [card] });
}

async function rrPlay(flag, id, flags) {
  var raw = rrStr(id).trim();
  if (raw.indexOf('$') >= 0) {
    var pair = raw.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) raw = t;
  }
  var header = { 'Referer': RR_ORIGIN + '/', 'User-Agent': RR_UA };
  if (raw.indexOf('|') < 0) {
    // 直接给的是已解密/待解密播放地址（预告场景）
    var u = rrDecryptUrl(raw, '');
    var result0 = { parse: 0, url: u, header: header };
    if (u && u.split('?')[0].indexOf('.m3u8') >= 0) result0.type = 'm3u8';
    else if (u) result0.type = 'mp4';
    return JSON.stringify(result0);
  }
  var parts = raw.split('|');
  if (parts.length < 3) return JSON.stringify({ parse: 0, url: '', header: {} });
  var vid = parts[0], sid = parts[1], quality = parts[2];
  var env = await rrRequest('/m-station/drama/play', {
    dramaId: vid, episodeSid: sid, quality: quality,
    hsdrOpen: '0', hevcOpen: '0', tria4k: '0', retryFlag: '3'
  }, 'GET', null, true);
  var data = (env && env.data) || {};
  var m3u8 = data.m3u8 || {};
  var rawUrl = rrStr(m3u8.url);
  var sign = rrStr(data.newSign);
  var url = '';
  if (rawUrl) {
    if (rawUrl.indexOf('http://') === 0 || rawUrl.indexOf('https://') === 0) url = rawUrl;
    else if (sign.length >= 20) {
      try {
        url = rrAesDec(rawUrl, sign.slice(4, 20), RR_PLAY_IV);
      } catch (e) { url = ''; }
    }
  }
  var result = { parse: 0, url: url, header: header };
  if (url && url.split('?')[0].indexOf('.m3u8') >= 0) result.type = 'm3u8';
  else if (url) result.type = 'mp4';
  return JSON.stringify(result);
}

__ESM_SPIDER__ = {
  init: function (ext) {
    var s = rrStr(ext).trim();
    if (!s) return;
    var tok = '';
    if (s.charAt(0) === '{') {
      try { tok = rrStr(JSON.parse(s).token); } catch (e) { tok = ''; }
    } else if (s.indexOf('token=') >= 0) {
      var parts = s.replace(/&/g, ';').split(';');
      for (var i = 0; i < parts.length; i++) {
        var p = parts[i].trim();
        if (p.indexOf('token=') === 0) { tok = p.slice(6).trim(); break; }
      }
    }
    if (tok) RR_TOKEN = tok;
  },
  home: rrHome,
  homeVod: rrHomeVod,
  category: rrCategory,
  detail: rrDetail,
  search: rrSearch,
  play: rrPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
