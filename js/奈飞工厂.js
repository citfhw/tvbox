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

// CupO-X（CatVodOpen 猫源）蜘蛛：奈飞工厂（移植自本地 py/[高清]奈飞工厂.py）
// 站点：MacCMS v10 + 短视主题 dsn2；列表走 POST /index.php/ds_api/vod（type+page）
// 播放页 player_aaaa encrypt=2（unescape→base64→unescape 明文 m3u8）
// 域名不写死：发布页 https://nfgc.tv/ 动态取域名池，POST 业务接口探活（code==1）。
// ★ 实测铁律：www.netflixgc.* 是 301 壳且丢路径（POST 会被降级成 GET 全废），
//   真可用的是裸域；探活必须打 POST 接口认 code==1，不能只看首页 200。
var NF_NAV = 'https://nfgc.tv/';
var NF_STATIC_HOSTS = [
  'https://netflixgc.tv', 'https://netflixgc.net', 'https://netflixgc.me',
  'https://netflixgc.org', 'https://netflixgc.cc',
  'https://www.netflixgc.com'
];
var NF_UA = 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1';
// 只认这两种牌子，别把发布页里的 lanzouw / telegram / 统计外链收进来
var NF_DOM_RE = /\b((?:www\.)?(?:netflixgc|nfgc)\.(?:tv|net|org|cc|me|com|co|xyz|info))\b/gi;
var NF_NAV_CACHE = { ts: 0, hosts: [] };
var NF_HOST = '';
var NF_CATS = [
  { type_id: '1', type_name: '电影' },
  { type_id: '2', type_name: '连续剧' },
  { type_id: '23', type_name: '综艺' },
  { type_id: '24', type_name: '纪录片' },
  { type_id: '3', type_name: '漫剧' }
];
// 实测站点静默/无内容的死选项
var NF_DEAD = { 'area|中国': 1, 'by|按最新': 1 };

function nfHeaders(host) {
  return { 'User-Agent': NF_UA, 'Referer': (host || NF_HOST) + '/' };
}

function nfGet(u, timeout) {
  return __req(u, { headers: nfHeaders(), timeout: timeout || 20 }).then(function (res) {
    return String((res && res.content) || '');
  }).catch(function () { return ''; });
}

function nfPostApi(data, host, timeout) {
  var h = host || NF_HOST;
  return __req(h + '/index.php/ds_api/vod', {
    method: 'POST', postType: 'form', data: data,
    headers: { 'User-Agent': NF_UA, 'Referer': h + '/' },
    timeout: timeout || 20
  }).then(function (res) {
    var t = String((res && res.content) || '').trim();
    if (!t) return null;
    try { return JSON.parse(t); } catch (e) { return null; }
  }).catch(function () { return null; });
}

// 探活：必须打 POST 业务接口，返回响应体（code==1 且有数据才算活；首页 200 会被跳转壳/停用通知页骗过）
async function nfProbe(host) {
  try {
    return await nfPostApi({ type: '1', page: '1' }, host, 8);
  } catch (e) { return null; }
}

// 发布页抓域名池：「回家主地址」块优先，「防走失地址」备用；只收 netflixgc/nfgc 牌子
async function nfNavHosts() {
  var now = Date.now();
  if (NF_NAV_CACHE.hosts.length && (now - NF_NAV_CACHE.ts) < 600000) {
    return NF_NAV_CACHE.hosts.slice();
  }
  var hosts = [], seen = {};
  function add(u) {
    u = String(u || '').trim().replace(/\/+$/, '');
    if (u && !seen[u]) { seen[u] = 1; hosts.push(u); }
  }
  try {
    var t = await __req(NF_NAV, { headers: { 'User-Agent': NF_UA }, timeout: 4 })
      .then(function (res) { return String((res && res.content) || ''); })
      .catch(function () { return ''; });
    if (t) {
      var m = t.match(/回家[^<]{0,6}主地址/);
      var pri = t, sec = '';
      if (m) { pri = t.slice(m.index + m[0].length); sec = t.slice(0, m.index); }
      var segs = [pri, sec];
      for (var s = 0; s < segs.length; s++) {
        var re = new RegExp(NF_DOM_RE.source, 'gi');
        var dm;
        while ((dm = re.exec(segs[s])) !== null) add('https://' + dm[1].toLowerCase());
      }
    }
  } catch (e) { /* 静默降级到静态 HOSTS */ }
  if (hosts.length) {
    NF_NAV_CACHE.ts = now;
    NF_NAV_CACHE.hosts = hosts.slice();
  }
  return hosts;
}

// 导航池 → 域名池：裸域优先、www 变体置尾（实测 www.* 全部是 301 壳，探活只烧超时）；
// 导航池新域名与静态池均补裸域变体
async function nfCandidates() {
  var bare = [], www = [], seen = {};
  function add(u) {
    u = String(u || '').trim().replace(/\/+$/, '');
    if (!u || seen[u]) return;
    seen[u] = 1;
    if (/^https?:\/\/www\./i.test(u)) www.push(u); else bare.push(u);
  }
  var nav = await nfNavHosts();
  var all = nav.concat(NF_STATIC_HOSTS);
  for (var j = 0; j < all.length; j++) add(all[j]);
  for (var k = 0; k < all.length; k++) {
    add(String(all[k]).replace(/^(https?:\/\/)www\./i, '$1'));
  }
  return bare.concat(www);
}

// 主域优先：并发探活全部候选，按候选顺序取第一个活的（前面的结论出来才轮到后面判，
// 首个活域确认后不再等尾部死域的 8s 超时）；探活响应即 type=1 首页列表，缓存复用。
var NF_HOST_READY = false;
var NF_BOOT = { host: '', j: null };   // 探活命中域 + /ds_api/vod type=1 page=1 响应
async function nfEnsureHost() {
  if (NF_HOST_READY && NF_HOST) return NF_HOST;
  var cands = await nfCandidates();
  if (!cands.length) return NF_HOST;
  var settled = new Array(cands.length).fill(false);
  var js = new Array(cands.length).fill(null);
  var probes = cands.map(function (c, i) {
    return nfProbe(c).then(function (j) {
      settled[i] = !!(j && Number(j.code) === 1 && (j.list || []).length > 0);
      js[i] = settled[i] ? j : null;
      return null;
    }).catch(function () { settled[i] = false; return null; });
  });
  function pick(i) {
    if (i >= cands.length) return Promise.resolve(null);
    return probes[i].then(function () {
      if (settled[i]) { NF_BOOT.host = cands[i]; NF_BOOT.j = js[i]; return cands[i]; }
      return pick(i + 1);
    });
  }
  NF_HOST = (await pick(0)) || cands[0];   // 全挂时兜底主域
  NF_HOST_READY = true;
  return NF_HOST;
}

// 首页推荐卡片（type=1 page=1）：探活已抓过的响应直接转换，避免重复请求
function nfBootCards() {
  var j = NF_BOOT.j, host = NF_BOOT.host;
  if (!j || NF_HOST_READY === false) return null;
  if (host && host !== NF_HOST) return null;
  var vods = [], seen = {};
  var list = j.list || [];
  for (var k = 0; k < list.length; k++) {
    var v = list[k];
    var vid = String(v.vod_id == null ? '' : v.vod_id);
    if (!vid || seen[vid]) continue;
    seen[vid] = 1;
    var tag = String(v.vod_tag || '').replace(/<[^>]+>/g, '').trim();
    var score = String(v.vod_score == null ? '' : v.vod_score).trim();
    var remark = tag;
    if (score) remark = (remark ? remark + ' ' : '') + score + '分';
    vods.push(nfCard(vid, v.vod_name, v.vod_pic, remark));
  }
  return vods;
}

// 封面归一：解开 image.baidu.com 图片代理（返回 0 字节），相对地址补绝对
function nfNormPic(pic) {
  pic = String(pic || '').trim();
  if (!pic) return '';
  if (pic.indexOf('image.baidu.com/search/down') >= 0) {
    var m = pic.match(/url=([^&]+)/);
    if (m) {
      try {
        var inner = decodeURIComponent(m[1]);
        if (inner.indexOf('http') === 0) return inner;
      } catch (e) { /* ignore */ }
    }
  }
  if (pic.indexOf('//') === 0) pic = 'https:' + pic;
  else if (pic.indexOf('/') === 0 && NF_HOST) pic = NF_HOST + pic;
  return pic;
}

function nfCard(vid, name, pic, remark) {
  return { vod_id: String(vid || ''), vod_name: String(name || '').trim(), vod_pic: nfNormPic(pic), vod_remarks: String(remark || '') };
}

async function nfApiVod(tid, pg, extend) {
  var data = { type: String(tid), page: String(pg) };
  var ext = extend || {};
  var keys = ['class', 'area', 'year', 'lang', 'letter', 'by'];
  for (var i = 0; i < keys.length; i++) {
    var v = ext[keys[i]];
    if (v) data[keys[i]] = String(v);
  }
  var j = await nfPostApi(data);
  if (!j || Number(j.code) !== 1) return [[], 1, Number(pg) || 1];
  var vods = [], seen = {};
  var list = j.list || [];
  for (var k = 0; k < list.length; k++) {
    var v = list[k];
    var vid = String(v.vod_id == null ? '' : v.vod_id);
    if (!vid || seen[vid]) continue;
    seen[vid] = 1;
    var tag = String(v.vod_tag || '').replace(/<[^>]+>/g, '').trim();
    var score = String(v.vod_score == null ? '' : v.vod_score).trim();
    var remark = tag;
    if (score) remark = (remark ? remark + ' ' : '') + score + '分';
    vods.push(nfCard(vid, v.vod_name, v.vod_pic, remark));
  }
  return [vods, Number(j.pagecount || 1) || 1, Number(j.page || pg) || Number(pg)];
}

// 筛选器：/vodshow/{tid}-----------.html 的 filter-text 块
async function nfFilters(tid) {
  var html = await nfGet(NF_HOST + '/vodshow/' + tid + '-----------.html', 8);
  var groups = [], re = /<div class="filter-text bj cor5"><span>([^<]+)<\/span><\/div><ul class="swiper-wrapper">([\s\S]*?)<\/ul>/g, gm;
  while ((gm = re.exec(html)) !== null) {
    var name = gm[1], ul = gm[2];
    if (name === '频道') continue;
    var opts = [], oRe = /data-type="(\w+)" data-val="([^"]*)"[^>]*><a[^>]*>([^<]+)<\/a>/g, om;
    while ((om = oRe.exec(ul)) !== null) opts.push([om[1], om[2], om[3]]);
    if (!opts.length) continue;
    var key = opts[0][0];
    var vals = [{ n: '全部', v: '' }];
    var seen = { '全部': 1 };
    for (var i = 0; i < opts.length; i++) {
      var label = opts[i][2].trim();
      if (!label || seen[label] || NF_DEAD[key + '|' + label]) continue;
      seen[label] = 1;
      vals.push({ n: label, v: opts[i][1] });
    }
    if (vals.length > 1) groups.push({ key: key, name: name, value: vals });
  }
  groups.push({ key: 'by', name: '排序', value: [
    { n: '按最热', v: 'hits' }, { n: '按评分', v: 'score' }
  ] });
  return groups;
}

// 全分类筛选：24h 内存缓存（筛选选项极少变动），home 冷启动只抓一次
var NF_FILTERS_CACHE = { ts: 0, fmap: null };
async function nfFiltersAll() {
  var now = Date.now();
  if (NF_FILTERS_CACHE.fmap && (now - NF_FILTERS_CACHE.ts) < 86400000) {
    return NF_FILTERS_CACHE.fmap;
  }
  var fmap = {};
  await Promise.all(NF_CATS.map(function (c) {
    return nfFilters(c.type_id).then(function (fs) { fmap[c.type_id] = fs; }).catch(function () { });
  }));
  var has = false;
  for (var k in fmap) if (fmap[k]) { has = true; break; }
  if (has) {
    NF_FILTERS_CACHE.ts = now;
    NF_FILTERS_CACHE.fmap = fmap;
  }
  return has ? fmap : null;
}

async function nfHome(filter) {
  var result = { class: NF_CATS, list: [] };
  try {
    await nfEnsureHost();
    var boot = NF_HOST_READY ? nfBootCards() : null;
    var pVods = boot && boot.length ? Promise.resolve(boot)
      : nfApiVod('1', 1).then(function (r) { return r[0]; }).catch(function () { return []; });
    var pFilters = filter ? nfFiltersAll() : Promise.resolve(null);
    var rs = await Promise.all([pVods, pFilters]);
    result.list = (rs[0] || []).slice(0, 20);
    if (rs[1]) result.filters = rs[1];
  } catch (e) { /* ignore */ }
  return JSON.stringify(result);
}

async function nfHomeVod() {
  try {
    await nfEnsureHost();
    var boot = NF_HOST_READY ? nfBootCards() : null;
    if (boot && boot.length) return JSON.stringify({ list: boot.slice(0, 20) });
    var vods = (await nfApiVod('1', 1))[0];
    return JSON.stringify({ list: vods.slice(0, 20) });
  } catch (e) {
    return JSON.stringify({ list: [] });
  }
}

async function nfCategory(tid, pg, filter, extend) {
  await nfEnsureHost();
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var r = await nfApiVod(tid, page, ext);
  return JSON.stringify({ list: r[0], page: r[2], pagecount: r[1], limit: 40, total: 999999 });
}

async function nfDetail(id) {
  await nfEnsureHost();
  var vid = String(id || '').trim();
  if (vid.indexOf('$') >= 0) vid = vid.split('$').pop();
  var m = vid.match(/\/vodplay\/(\d+)-\d+-\d+\.html/);
  if (m) vid = m[1];
  var html = await nfGet(NF_HOST + '/voddetail/' + vid + '.html');
  if (!html) return JSON.stringify({ list: [] });
  var tm = html.match(/<h3 class="slide-info-title[^"]*"[^>]*>([^<]+)<\/h3>/);
  var title = (tm ? tm[1].trim() : '') || '未知';
  var pm = html.match(/<div class="detail-pic">[\s\S]*?data-src="([^"]+)"/);
  var dm = html.match(/id="height_limit"[^>]*>([\s\S]*?)<\/div>/);
  var rm = html.match(/<span class="slide-info-remarks cor5">([^<]{1,40})</);
  var tabs = [];
  var tRe = /<a class="swiper-slide"><i class="fa ds-dianying"><\/i>&nbsp;([^<]+)<span/g, tm2;
  while ((tm2 = tRe.exec(html)) !== null) tabs.push(tm2[1].replace(/<[^>]+>/g, '').trim());
  var boxes = [], bRe = /<div class="anthology-list-box[^"]*">([\s\S]*?)<\/ul>/g, bm;
  while ((bm = bRe.exec(html)) !== null) boxes.push(bm[1]);
  var playFrom = [], playUrl = [];
  for (var i = 0; i < boxes.length; i++) {
    var eps = [], eRe = /href="(\/vodplay\/\d+-\d+-\d+\.html)"[^>]*>([^<]+)</g, em;
    while ((em = eRe.exec(boxes[i])) !== null) eps.push([em[1], em[2]]);
    if (!eps.length) continue;
    var name = (i < tabs.length && tabs[i]) ? tabs[i] : ('线路' + (i + 1));
    // 真实取源(2026-11-28): 该站"线路1"实测 v.fengbao14.com = 暴风资源
    if (name === '线路1' || name === '线路 1') name = '暴风资源';
    playFrom.push(name);
    var parts = [];
    for (var k = 0; k < eps.length; k++) parts.push(eps[k][1].trim() + '$' + NF_HOST + eps[k][0]);
    playUrl.push(parts.join('#'));
  }
  if (!playUrl.length) return JSON.stringify({ list: [] });
  return JSON.stringify({
    list: [{
      vod_id: vid, vod_name: title, vod_pic: nfNormPic(pm ? pm[1] : ''),
      vod_content: dm ? dm[1].replace(/<[^>]+>/g, '').trim() : '',
      vod_remarks: rm ? rm[1].trim() : '',
      vod_play_from: playFrom.join('$$$'),
      vod_play_url: playUrl.join('$$$')
    }]
  });
}

async function nfSearch(wd, quick, pg) {
  await nfEnsureHost();
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page > 1) return JSON.stringify({ list: [], page: page, pagecount: page, limit: 0, total: 0 });
  // ① suggest 接口（2026-12-02 实测 /vodsearch/ 已失效，只有 ajax/suggest 还能出结果）
  try {
    var sj = await __req(NF_HOST + '/index.php/ajax/suggest?mid=1&wd=' + encodeURIComponent(String(wd || '')), { headers: nfHeaders(), timeout: 20 })
      .then(function (res) { var t = String((res && res.content) || '').trim(); return t ? JSON.parse(t) : null; })
      .catch(function () { return null; });
    if (sj && (sj.list || []).length) {
      var vods = [];
      var sl = sj.list;
      for (var i = 0; i < sl.length; i++) {
        if (sl[i].id && sl[i].name) vods.push(nfCard(sl[i].id, sl[i].name, sl[i].pic, ''));
      }
      if (vods.length) {
        return JSON.stringify({ list: vods, page: 1, pagecount: 1, limit: vods.length, total: vods.length });
      }
    }
  } catch (e) { /* fallthrough */ }
  // ② 旧页面解析（站点若恢复 /vodsearch/ 仍可用）
  var html = await nfGet(NF_HOST + '/vodsearch/' + encodeURIComponent(String(wd || '')) + '----------1---.html');
  var vods2 = [], seen = {}, m;
  var re = /<a[^>]*href="(\/voddetail\/(\d+)\.html)"[^>]*>\s*<h3 class="slide-info-title[^"]*"[^>]*>([^<]+)<\/h3>/g;
  while ((m = re.exec(html)) !== null) {
    var vid = m[2];
    if (seen[vid]) continue;
    seen[vid] = 1;
    var block = html.slice(Math.max(0, m.index - 800), m.index + m[0].length + 600);
    var p = block.match(/data-src="([^"]+)"/);
    var r = block.match(/<span class="slide-info-remarks cor5">([^<]{1,40})</);
    vods2.push(nfCard(vid, m[3].trim(), p ? p[1] : '', r ? r[1].trim() : ''));
  }
  var mt = html.match(/共(\d+)条/);
  var total = mt ? Number(mt[1]) : vods2.length;
  return JSON.stringify({ list: vods2, page: 1, pagecount: Math.max(1, Math.ceil(total / 10)), limit: 10, total: total });
}

async function nfPlay(flag, id, flags) {
  var s = String(id || '').trim();
  // 部分壳把整条 "集名$token" 传进来；仅当 "$" 前是纯集名时才剥
  if (s.indexOf('$') >= 0) {
    var pair = s.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) s = t;
  }
  var m = s.match(/^(https?:\/\/\S+?\/vodplay\/\d+-\d+-\d+\.html)/);
  var url = m ? m[1] : s;
  // 换过域名的话，缓存里的旧域 URL 要跟着换到当前域
  if (/^https?:\/\//.test(url) && NF_HOST) url = url.replace(/^https?:\/\/[^\/]+/, NF_HOST);
  else if (!/^https?:\/\//.test(url) && NF_HOST) url = NF_HOST + (url.indexOf('/') === 0 ? url : '/' + url);
  var html = await nfGet(url);
  var um = html.match(/player_aaaa=[\s\S]*?"url":"([^"]+)"/);
  if (!um) return JSON.stringify({ parse: 0, playUrl: '', url: url, header: nfHeaders() });
  var u = um[1];
  try { u = decodeURIComponent(u); } catch (e) { /* ignore */ }
  try { u = atob(u); } catch (e) { /* keep */ }
  try { u = decodeURIComponent(u); } catch (e) { /* ignore */ }
  return JSON.stringify({ parse: 0, playUrl: '', url: u, header: nfHeaders() });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: nfHome,
  homeVod: nfHomeVod,
  category: nfCategory,
  detail: nfDetail,
  search: nfSearch,
  play: nfPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
