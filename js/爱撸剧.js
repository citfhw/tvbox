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

// CupO-X（CatVodOpen 猫源）蜘蛛：爱撸剧 iLuju（移植自本地 py/[蓝光]iLuju.py）
// 站点：www.iluju.com（React SPA 的 JSON API：/api/home /api/discover /api/search
//       /api/title/{type}/{id} + POST /api/play/session → /api/play/match → /api/play/resolve）
// 说明：hproof/workProof 服务端允许为空；列表筛选 facets 已按 2026-12-31 数据固化；
//       CupO-X 的 extend 只传 by / class / area / year 四个键
var LJ_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36';
var LJ_HOST = 'https://www.iluju.com';
var LJ_LANG = 'zh-Hans';
var LJ_DEV = (function () {
  var h = '';
  for (var i = 0; i < 16; i++) h += '0123456789abcdef'.charAt(Math.floor(Math.random() * 16));
  return 'vel_' + h;
})();
var LJ_TOKEN_CACHE = {};
var LJ_CLASSES = [
  { type_id: 'drama', type_name: '剧集' },
  { type_id: 'movie', type_name: '电影' },
  { type_id: 'anime', type_name: '动漫' },
  { type_id: 'variety', type_name: '综艺' },
  { type_id: 'all', type_name: '全部' }
];
var LJ_OFFICIAL_LINES = [
  ['official:s', '4K极速'], ['official:b', '蓝光专线'], ['official:c', '云端专线'],
  ['official:r', '臻彩专线'], ['official:c4k', '4K HEVC'], ['official:z', '备用专线'],
  ['official:v', '4K超清']
];
var LJ_FACETS = {
  genres: [['18', '剧情'], ['878', '科幻'], ['9648', '悬疑'], ['28', '动作'], ['14', '奇幻'],
    ['36', '古装历史'], ['80', '犯罪'], ['35', '喜剧'], ['10749', '爱情'], ['16', '动画'], ['10764', '综艺']],
  regions: [['cn', '中国大陆'], ['hk', '中国香港'], ['tw', '中国台湾'], ['us', '美国'],
    ['kr', '韩国'], ['jp', '日本'], ['uk', '英国']],
  years: ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2017',
    '2016', '2015', '2014', '2013', '2012', '2011', '2010']
};

var LJ_FILTER = (function () {
  var sorts = [['热门', 'hot'], ['评分', 'rating'], ['最新', 'latest']];
  var base = [
    { key: 'by', name: '排序', value: sorts.map(function (s) { return { n: s[0], v: s[1] }; }) },
    { key: 'class', name: '类型', value: [{ n: '全部', v: '' }].concat(LJ_FACETS.genres.map(function (g) { return { n: g[1], v: g[0] }; })) },
    { key: 'area', name: '地区', value: [{ n: '全部', v: '' }].concat(LJ_FACETS.regions.map(function (r) { return { n: r[1], v: r[0] }; })) },
    { key: 'year', name: '年份', value: [{ n: '全部', v: '' }].concat(LJ_FACETS.years.map(function (y) { return { n: y, v: y }; })) }
  ];
  var out = {};
  for (var i = 0; i < LJ_CLASSES.length; i++) out[LJ_CLASSES[i].type_id] = base;
  return out;
})();

function ljClean(v) {
  if (v == null) return '';
  return String(v).replace(/[\u200b-\u200f\ufeff]/g, '').replace(/\s+/g, ' ').trim();
}

function ljSafeName(v) {
  return ljClean(v).replace(/\$/g, '＄').replace(/#/g, '＃');
}

function ljLang(v) {
  if (v && typeof v === 'object') return ljClean(v.hans || v.hant);
  return ljClean(v);
}

function ljAbsPic(v) {
  v = ljClean(v);
  if (!v) return '';
  if (v.indexOf('//') === 0) return 'https:' + v;
  if (/^https?:\/\//i.test(v)) return v;
  return LJ_HOST + (v.charAt(0) === '/' ? '' : '/') + v;
}

function ljB64UrlEncode(str) {
  var bin = '';
  for (var i = 0; i < str.length; i++) {
    var c = str.charCodeAt(i);
    if (c < 128) bin += String.fromCharCode(c);
    else if (c < 2048) bin += String.fromCharCode(192 | (c >> 6), 128 | (c & 63));
    else bin += String.fromCharCode(224 | (c >> 12), 128 | ((c >> 6) & 63), 128 | (c & 63));
  }
  return btoa(bin).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

function ljB64UrlDecode(s) {
  s = String(s).replace(/-/g, '+').replace(/_/g, '/');
  while (s.length % 4) s += '=';
  return atob(s);
}

function ljQs(params) {
  var parts = [];
  for (var k in params) {
    var v = params[k];
    if (v === undefined || v === null || v === '') continue;
    parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(String(v)));
  }
  return parts.join('&');
}

async function ljReq(path, params, body, extra) {
  var url = LJ_HOST + path;
  var qs = params ? ljQs(params) : '';
  if (qs) url += '?' + qs;
  var headers = {
    'User-Agent': LJ_UA,
    'Accept': 'application/json, text/plain, */*',
    'Accept-Language': 'zh-CN,zh;q=0.9',
    'Origin': LJ_HOST,
    'Referer': LJ_HOST + '/'
  };
  if (extra) for (var k in extra) headers[k] = extra[k];
  var opts = { headers: headers };
  if (body != null) {
    opts.method = 'POST';
    opts.postType = 'json';
    opts.data = JSON.stringify(body);
    headers['Content-Type'] = 'application/json';
  }
  var res = await __req(url, opts);
  var text = String((res && res.content) || '').trim();
  if (!text) return null;
  try { return JSON.parse(text); } catch (e) { return null; }
}

function ljVod(item) {
  if (!item || typeof item !== 'object') return null;
  var slug = ljClean(item.id);
  if (!slug) return null;
  var title = ljLang(item.title) || ljClean(item.originalTitle) || slug;
  var badge = ljLang(item.badge) || ljLang(item.latestUpdateLabel);
  if (!badge && item.episodeCount) badge = '全' + item.episodeCount + '集';
  return {
    vod_id: slug,
    vod_name: ljSafeName(title),
    vod_pic: ljAbsPic(item.posterUrl || item.backdropUrl),
    vod_remarks: ljSafeName(badge),
    vod_year: String(item.year || '')
  };
}

async function ljHome(filter) {
  return JSON.stringify({ class: LJ_CLASSES, filters: LJ_FILTER, list: [] });
}

async function ljHomeVod() {
  var data = await ljReq('/api/home', { lang: LJ_LANG });
  var out = [];
  var seen = {};
  function push(item) {
    var v = ljVod(item);
    if (v && !seen[v.vod_id]) { seen[v.vod_id] = 1; out.push(v); }
  }
  if (data) {
    var pools = [data.hero, data.trendingTop10];
    var rails = data.rails || [];
    for (var i = 0; i < rails.length; i++) pools.push(rails[i] && rails[i].items);
    for (var p = 0; p < pools.length; p++) {
      var arr = pools[p] || [];
      for (var j = 0; j < arr.length; j++) push(arr[j]);
    }
  }
  if (!out.length) {
    var d2 = await ljReq('/api/search', { lang: LJ_LANG });
    var items = (d2 && d2.items) || [];
    for (var n = 0; n < items.length; n++) push(items[n]);
  }
  return JSON.stringify({ list: out.slice(0, 120) });
}

async function ljCategory(tid, pg, filter, extend) {
  var page = Math.max(1, Number(pg) || 1);
  var category = ljClean(tid) || 'all';
  if (['all', 'drama', 'movie', 'anime', 'variety', 'short'].indexOf(category) < 0) category = 'all';
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var params = { category: category, page: page, pageSize: 24, lang: LJ_LANG };
  // CupO-X extend 键：by(排序) / class(类型) / area(地区) / year(年份)
  var map = { by: 'sort', 'class': 'genre', area: 'region', year: 'year' };
  var keys = ['by', 'class', 'area', 'year'];
  for (var i = 0; i < keys.length; i++) {
    var val = ljClean(ext[keys[i]]);
    if (!val) continue;
    params[map[keys[i]]] = val;
  }
  var data = await ljReq('/api/discover', params) || {};
  var list = [];
  var items = data.items || [];
  for (var j = 0; j < items.length; j++) {
    var v = ljVod(items[j]);
    if (v) list.push(v);
  }
  var pc = Number(data.totalPages || 1) || 1;
  return JSON.stringify({ page: page, pagecount: Math.max(1, pc), limit: 24, total: Number(data.total || list.length), list: list });
}

async function ljSearch(wd, quick, pg) {
  var page = Math.max(1, Number(pg) || 1);
  var kw = ljClean(wd);
  if (!kw) return JSON.stringify({ page: page, pagecount: 0, limit: 24, total: 0, list: [] });
  var data = await ljReq('/api/search', { q: kw, lang: LJ_LANG }) || {};
  var list = [];
  var items = data.items || [];
  for (var i = 0; i < items.length; i++) {
    var v = ljVod(items[i]);
    if (v) list.push(v);
  }
  var total = Number(data.total || list.length);
  return JSON.stringify({ page: page, pagecount: Math.max(1, Math.floor(total / 24) + 1), limit: 24, total: total, list: list });
}

async function ljSession(titleId, vtype, force) {
  var ent = LJ_TOKEN_CACHE[titleId];
  if (!force && ent && ent.token && (Date.now() - ent.ts) < 18000 * 1000) return ent.token;
  var data = await ljReq('/api/play/session',
    null, { titleId: titleId, type: vtype, hproof: '' }, { 'X-Velvet-Device-Id': LJ_DEV });
  var token = ljClean((data || {}).token);
  if (token) LJ_TOKEN_CACHE[titleId] = { token: token, ts: Date.now() };
  return token;
}

async function ljMatch(titleId, vtype, detail, token) {
  var seasons = [];
  var ds = detail.seasons || [];
  for (var i = 0; i < ds.length; i++) {
    var sn = ds[i].seasonNumber;
    if (typeof sn === 'number' && sn >= 1) {
      seasons.push({ season: sn, year: ds[i].year || detail.year || null, listed: ds[i].episodeCount });
    }
  }
  if (!seasons.length) seasons = [{ season: 1, year: detail.year || null, listed: detail.episodeCount }];
  var people = [];
  var src = (detail.director || []).concat(detail.cast || []);
  for (var j = 0; j < src.length; j++) {
    var p = typeof src[j] === 'string' ? src[j] : ljLang(src[j]);
    if (p) people.push(p);
  }
  people = people.slice(0, 6);
  var body = {
    titleId: titleId, type: vtype,
    name: ljLang(detail.title), aliases: detail.aliases || [],
    kind: detail.category || '', year: detail.year || null,
    people: people, seasons: seasons, lookup: [1],
    token: token, hproof: ''
  };
  var data = await ljReq('/api/play/match', null, body,
    { 'X-Play-Token': token, 'X-Velvet-Device-Id': LJ_DEV });
  if (data && data.ok) return data;
  return null;
}

async function ljDetail(id) {
  var slug = ljClean(id);
  if (!slug) throw Error('缺少影片 id');
  var vtype = slug.toLowerCase().indexOf('movie') === 0 ? 'movie' : 'tv';
  var detail = await ljReq('/api/title/' + encodeURIComponent(vtype) + '/' + encodeURIComponent(slug), { lang: LJ_LANG });
  if (!detail) throw Error('影片详情为空');
  var token = '';
  try { token = await ljSession(slug, vtype, false); } catch (e) { token = ''; }
  var match = null;
  if (token) {
    try { match = await ljMatch(slug, vtype, detail, token); } catch (e) { match = null; }
  }
  var workId = '', workProof = '';
  var lineDefs = [];
  if (match) {
    workId = ljClean(match.workId);
    workProof = ljClean(match.workProof);
    var seasonsOut = match.seasons || [];
    if (seasonsOut.length) {
      var seasonNo = parseInt(seasonsOut[0].season || 1, 10) || 1;
      for (var i = 0; i < seasonsOut.length; i++) {
        var lines = seasonsOut[i].lines || [];
        var wId = seasonsOut[i].workId || workId;
        for (var j = 0; j < lines.length; j++) lineDefs.push({ line: lines[j], season: seasonNo, workId: wId });
      }
    }
  }
  if (!lineDefs.length) {
    for (var k = 0; k < LJ_OFFICIAL_LINES.length; k++) {
      lineDefs.push({ line: { id: LJ_OFFICIAL_LINES[k][0], label: { hans: LJ_OFFICIAL_LINES[k][1] } }, season: 1, workId: workId });
    }
  }
  var metaEps = [];
  var dseasons = detail.seasons || [];
  for (var s = 0; s < dseasons.length; s++) {
    var eps = dseasons[s].episodes || [];
    for (var e = 0; e < eps.length; e++) {
      var idx = eps[e].episodeNumber;
      if (!idx) continue;
      metaEps.push({ index: Number(idx), name: ljLang(eps[e].name) || ('第' + idx + '集'), epKey: ljClean(eps[e].epKey) });
    }
  }
  if (!metaEps.length) {
    var n = parseInt(detail.episodeCount || 0, 10) || 0;
    for (var m = 1; m <= n; m++) metaEps.push({ index: m, name: '第' + m + '集', epKey: '' });
  }
  var playFrom = [], playUrl = [];
  for (var li = 0; li < lineDefs.length; li++) {
    var def = lineDefs[li];
    var ln = def.line;
    if (!ln || typeof ln !== 'object') continue;
    var lid = ljClean(ln.id);
    if (!lid) continue;
    var lname = ljLang(ln.label);
    var tier = ljClean(ln.tier);
    var prefix = (tier === 'official' || lid.indexOf('official:') === 0) ? '官方·' : '';
    var label = ljSafeName(prefix + (lname || lid));
    var epList = ln.episodeList || [];
    var useEps;
    if (epList.length) {
      useEps = [];
      for (var ei = 0; ei < epList.length; ei++) {
        var ii = epList[ei].index;
        if (ii == null) continue;
        ii = parseInt(ii, 10);
        if (ii < 1000) ii = ii + 1;
        useEps.push({ index: ii, name: ljLang(epList[ei].name) || ('第' + ii + '集'), epKey: ljClean(epList[ei].epKey) });
      }
      if (!useEps.length) useEps = metaEps;
    } else {
      useEps = metaEps;
    }
    if (!useEps.length) continue;
    var urls = [];
    for (var ui = 0; ui < useEps.length; ui++) {
      var ep = useEps[ui];
      var tokArr = [slug, vtype, lid, def.season, ep.index, ep.epKey || '', def.workId || '', workProof];
      urls.push(ljSafeName(ep.name) + '$' + ljB64UrlEncode(JSON.stringify(tokArr)));
    }
    if (urls.length) {
      playFrom.push(label);
      playUrl.push(urls.join('#'));
    }
  }
  if (!playFrom.length) throw Error('该影片无播放地址');
  var title = ljLang(detail.title) || ljClean(detail.originalTitle) || slug;
  var genres = [];
  var dg = detail.genres || [];
  for (var gi = 0; gi < dg.length; gi++) { var gg = ljLang(dg[gi]); if (gg) genres.push(gg); }
  var cast = [];
  for (var ci = 0; ci < (detail.cast || []).length; ci++) {
    var cp = detail.cast[ci];
    cast.push(typeof cp === 'string' ? cp : ljLang(cp));
  }
  var director = [];
  for (var di = 0; di < (detail.director || []).length; di++) {
    var dp = detail.director[di];
    director.push(typeof dp === 'string' ? dp : ljLang(dp));
  }
  var badge = ljLang(detail.latestUpdateLabel) || (detail.currentEpisode ? ('更新至' + detail.currentEpisode + '集') : '');
  var year = String(detail.year || String(detail.releaseDate || '').slice(0, 4) || '');
  return JSON.stringify({
    list: [{
      vod_id: slug,
      vod_name: ljSafeName(title),
      vod_pic: ljAbsPic(detail.posterUrl || detail.backdropUrl),
      vod_remarks: ljSafeName(badge),
      vod_year: year,
      vod_area: ljSafeName(ljLang(detail.region)),
      vod_director: ljSafeName(director.filter(Boolean).join(', ')),
      vod_actor: ljSafeName(cast.filter(Boolean).join(', ')),
      vod_content: ljSafeName(ljLang(detail.overview)),
      vod_class: ljSafeName(genres.join(' / ')),
      vod_play_from: playFrom.join('$$$'),
      vod_play_url: playUrl.join('$$$')
    }]
  });
}

async function ljPlay(flag, id, flags) {
  var s = String(id || '').trim();
  if (s.indexOf('$') >= 0) s = s.slice(s.lastIndexOf('$') + 1);
  var slug = '', vtype = 'tv', lineId = 'official:s', season = 1, episode = 1, epKey = '', workId = '', workProof = '';
  try {
    var arr = JSON.parse(ljB64UrlDecode(s));
    slug = ljClean(arr[0]); vtype = ljClean(arr[1]) || 'tv'; lineId = ljClean(arr[2]) || 'official:s';
    season = parseInt(arr[3], 10) || 1; episode = parseInt(arr[4], 10) || 1;
    epKey = ljClean(arr[5]); workId = ljClean(arr[6]);
    workProof = arr.length > 7 ? ljClean(arr[7]) : '';
  } catch (e) {
    slug = ljClean(s); vtype = 'tv'; lineId = 'official:s'; season = 1; episode = 1;
  }
  if (!slug) return JSON.stringify({ parse: 0, url: '', msg: '播放参数无效' });
  var token = await ljSession(slug, vtype, false);
  if (!token) return JSON.stringify({ parse: 0, url: '', msg: '播放令牌获取失败' });
  var params = { titleId: slug, type: vtype, lineId: lineId, season: season, episode: episode };
  if (epKey) params.epKey = epKey;
  if (workId) params.workId = workId;
  var extra = { 'X-Play-Token': token, 'X-Velvet-Device-Id': LJ_DEV };
  if (workProof) extra['X-Work-Proof'] = workProof;
  var data = null;
  try {
    data = await ljReq('/api/play/resolve', params, null, extra);
  } catch (e) {
    return JSON.stringify({ parse: 0, url: '', msg: '播放地址获取失败（站点未匹配到可播线路）' });
  }
  var url = ljClean(data && data.data && data.data.url ? data.data.url : (data && data.url ? data.url : ''));
  if (url) return JSON.stringify({ parse: 0, url: url, header: { 'User-Agent': LJ_UA, 'Referer': LJ_HOST + '/' } });
  return JSON.stringify({ parse: 0, url: '', msg: '播放地址获取失败' });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: ljHome,
  homeVod: ljHomeVod,
  category: ljCategory,
  detail: ljDetail,
  search: ljSearch,
  play: ljPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
