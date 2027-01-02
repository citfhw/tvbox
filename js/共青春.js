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

// CupO-X（CatVodOpen 猫源）蜘蛛：共青春（移植自本地 py/[高清]共青春.py）
// 站点：https://gqc.ink/  fed 模板；/vodshow/{12段}.html、详情 /neirong/{id}.html、播放 /bofang/{vid}-{route}-{n}.html
// 风控：搜索页被图形验证码拦截（/verify/index.html），列表页偶发风控挑战（verify_submit/
//       fed-jump-info 特征）→ 命中特征一律按失败重试。
// 搜索走苹果CMS ajax suggest（免验证码，前 20 条按贴合度重排）。
// 线路改名：XG→西瓜资源 YZ→优质资源 BF→暴风资源 LZ→量子资源 等（#94）。
// B站(弹)线路：官方播放页(ep/ss/BV) 脚本内解 mp4 直链（#194），解不出退 parse=1。
var GQ_HOST = 'https://gqc.ink';
var GQ_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36';
var GQ_HEADERS = { 'User-Agent': GQ_UA, 'Accept-Language': 'zh-CN,zh;q=0.9' };
var GQ_CATEGORIES = { dianying: '电影', lianxuju: '电视剧', dongman: '动漫', zongyi: '综艺', duanju: '短剧' };
var GQ_AREA_VALS = ['内地', '中国香港', '中国台湾', '美国', '韩国', '日本', '俄罗斯', '泰国',
  '印度', '英国', '法国', '加拿大', '西班牙', '德国', '越南', '瑞典',
  '新加坡', '马来西亚', '其他'];
var GQ_YEAR_VALS = [];
for (var y = 2026; y > 1999; y--) GQ_YEAR_VALS.push(String(y));
// 「按时间」与默认排序返回完全一致 → 不下发
var GQ_SORT_VALS = [['按人气', 'hits'], ['按评分', 'score']];
var GQ_FILTERS = {};
(function () {
  for (var slug in GQ_CATEGORIES) {
    GQ_FILTERS[slug] = [
      { key: 'area', name: '地区', value: [{ n: '全部', v: '' }].concat(GQ_AREA_VALS.map(function (a) { return { n: a, v: a }; })) },
      { key: 'year', name: '年份', value: [{ n: '全部', v: '' }].concat(GQ_YEAR_VALS.map(function (yy) { return { n: yy, v: yy }; })) },
      { key: 'by', name: '排序', value: [{ n: '默认', v: '' }].concat(GQ_SORT_VALS.map(function (s) { return { n: s[0], v: s[1] }; })) }
    ];
  }
})();
var GQ_LINE_NAME = {
  'XG线': '西瓜资源', 'YZ线': '优质资源', 'RY线': '如意资源',
  'BF线': '暴风资源', 'LZ线': '量子资源',
  '腾视(弹)': '腾讯视频', '爱奇(弹)': '爱奇艺', '优视(弹)': '优酷',
  '芒视(弹)': '芒果TV', 'B站(弹)': '哔哩哔哩'
};
// ---- vodshow 12 段位（2026-10-26 实测）：0=slug 1=地区 2=排序 8=页码 11=年份 ----
var GQ_SEG = { area: 1, by: 2, page: 8, year: 11 };

// 风控页/CF 挑战页判定：正常列表页 60KB+，验证页 19~24KB 且带 verify_submit
function gqIsVerifyPage(h) {
  if (!h) return true;
  return h.indexOf('verify_submit') >= 0 || h.indexOf('fed-jump-info') >= 0 ||
    h.indexOf('/verify/index.html') >= 0 || h.indexOf('请升级你的浏览器') >= 0;
}

function gqGet(url, extraHeaders, timeout, retries) {
  var hd = { 'User-Agent': GQ_UA, 'Accept-Language': 'zh-CN,zh;q=0.9' };
  if (extraHeaders) for (var k in extraHeaders) hd[k] = extraHeaders[k];
  var n = (retries == null ? 2 : retries);
  function attempt(i) {
    return __req(url, { headers: hd, timeout: timeout || 30 }).then(function (res) {
      var t = String((res && res.content) || '');
      if (t && !gqIsVerifyPage(t)) return t;
      if (i + 1 < n) return attempt(i + 1);
      return t || '';
    }).catch(function () {
      if (i + 1 < n) return attempt(i + 1);
      return '';
    });
  }
  return attempt(0);
}

function gqLineName(name) {
  return GQ_LINE_NAME[name] || name;
}

// 拼 /vodshow/ 12 段 URL；第 1 页页码段留空（填 1 会被站点判为空结果）
function gqSegUrl(slug, pg, ext) {
  ext = ext || {};
  var p = ['', '', '', '', '', '', '', '', '', '', '', ''];
  p[0] = slug;
  var area = String(ext.area || '').trim();
  var by = String(ext.by || '').trim();
  var year = String(ext.year || '').trim();
  if (area) p[GQ_SEG.area] = area;
  if (by) p[GQ_SEG.by] = by;
  if (year) p[GQ_SEG.year] = year;
  if (Number(pg) > 1) p[GQ_SEG.page] = String(Number(pg));
  return p.join('-');
}

function gqPagecount(html) {
  var pc = 1;
  // 优先 data-total（fed 模板分页跳转按钮）
  var dt = String(html || '').match(/data-total="(\d+)"/g) || [];
  for (var i = 0; i < dt.length; i++) {
    var n = Number((dt[i].match(/(\d+)/) || [])[1]);
    if (n > pc) pc = n;
  }
  // /vodshow/ 分页：页码段后恒跟 "---" 才 .html（防把年份当页码）
  var re1 = /\/vodshow\/[^"]*?-(\d+)-{3}\.html/g, m;
  while ((m = re1.exec(html)) !== null) {
    var v = Number(m[1]);
    if (v > 1 && v < 10000 && v > pc) pc = v;
  }
  var re2 = /href="\/fenlei\/[^"]*-?(\d+)\.html"/g;
  while ((m = re2.exec(html)) !== null) {
    var v2 = Number(m[1]);
    if (v2 > 1 && v2 < 10000 && v2 > pc) pc = v2;
  }
  return pc;
}

// 列表解析：data-original 封面（向前 500 字符内最近 /neirong/{id}.html）+ fed-list-title 标题
function gqItems(html) {
  html = String(html || '');
  var items = [], seen = {}, coverMap = {}, titles = {};
  var re = /data-original="((?:https?:)?\/\/[^"]+)"/gi, m;
  while ((m = re.exec(html)) !== null) {
    var before = html.slice(Math.max(0, m.index - 500), m.index);
    var hms = [];
    var hre = /href="(\/neirong\/(\d+)\.html)"/g, hm;
    while ((hm = hre.exec(before)) !== null) hms.push([hm[1], hm[2]]);
    if (hms.length) {
      var last = hms[hms.length - 1];
      var vid = last[1];
      if (!coverMap[vid]) coverMap[vid] = [last[0], m[1]];
    }
  }
  var tRe = /class="[^"]*fed-list-title[^"]*"[\s\S]*?href="\/neirong\/(\d+)\.html"[\s\S]*?>\s*([\s\S]*?)\s*<\/a>/g, tm;
  while ((tm = tRe.exec(html)) !== null) {
    var name = tm[2].replace(/<[^>]+>/g, '').trim();
    if (name) titles[tm[1]] = name.slice(0, 50);
  }
  // 兜底：排行大卡片无 fed-list-title，标题在 <a href=/neirong/ID.html><span class=nums>N</span>片名<...>
  var t2Re = /href="\/neirong\/(\d+)\.html">\s*(?:<span class="[^"]*fed-part-nums[^"]*"[^>]*>[^<]*<\/span>)?\s*([^<]{1,80})</g, tm2;
  while ((tm2 = t2Re.exec(html)) !== null) {
    if (!titles[tm2[1]]) {
      var nm = tm2[2].trim();
      if (nm) titles[tm2[1]] = nm.slice(0, 50);
    }
  }
  for (var vid2 in coverMap) {
    if (seen[vid2]) continue;
    seen[vid2] = 1;
    var href = coverMap[vid2][0], pic = coverMap[vid2][1];
    if (pic.indexOf('//') === 0) pic = 'https:' + pic;
    else if (pic.indexOf('http') !== 0) pic = GQ_HOST + pic;
    items.push({ vod_id: vid2, vod_name: titles[vid2] || '', vod_pic: pic, vod_remarks: '' });
  }
  return items;
}

var GQ_HOME_CACHE = null;
var GQ_HOME_TS = 0;
async function gqHomeHtml() {
  var now = Date.now();
  if (GQ_HOME_CACHE && (now - GQ_HOME_TS) < 120000 && GQ_HOME_CACHE) return GQ_HOME_CACHE;
  var h = await gqGet(GQ_HOST + '/', { 'Referer': GQ_HOST + '/' }, 25, 1);
  GQ_HOME_CACHE = h;
  GQ_HOME_TS = now;
  return h;
}

async function gqHome(filter) {
  var result = { class: [], list: [], filters: GQ_FILTERS };
  for (var k in GQ_CATEGORIES) result.class.push({ type_id: k, type_name: GQ_CATEGORIES[k] });
  var h = await gqHomeHtml();
  result.list = gqItems(h).slice(0, 60);
  return JSON.stringify(result);
}

async function gqHomeVod() {
  var h = await gqHomeHtml();
  return JSON.stringify({ list: gqItems(h).slice(0, 60) });
}

async function gqCategory(tid, pg, filter, extend) {
  var pn = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (pn < 1) pn = 1;
  var cat = String(tid || '');
  if (!GQ_CATEGORIES[cat]) cat = 'dianying';
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var url = GQ_HOST + '/vodshow/' + gqSegUrl(cat, pn, ext) + '.html';
  var html = await gqGet(url, { 'Referer': GQ_HOST + '/' }, 30, 2);
  var items = html ? gqItems(html) : [];
  var pc = html ? gqPagecount(html) : 1;
  if (!items.length) {
    // 空页两种：风控/超时（重试已尽力）或真到末页；用已知页数兜底避免壳永久收手
    var _pc = (pc > 1 && pn > pc) ? pc : Math.max(pn - 1, 1);
    return JSON.stringify({ page: pn, pagecount: _pc, limit: 50, total: _pc * 50, list: [] });
  }
  return JSON.stringify({ page: pn, pagecount: pc, limit: 50, total: pc * 50, list: items });
}

async function gqDetail(id) {
  var vid = String(id || '').trim();
  if (vid.indexOf('$') >= 0) vid = vid.split('$').pop();
  var m = vid.match(/(\d+)/);
  vid = m ? m[1] : '';
  if (!vid) return JSON.stringify({ list: [] });
  var h = await gqGet(GQ_HOST + '/neirong/' + vid + '.html', { 'Referer': GQ_HOST + '/' }, 30, 2);
  if (!h) return JSON.stringify({ list: [] });
  var d = {
    vod_id: vid, vod_name: '', vod_pic: '', vod_year: '', vod_area: '',
    vod_director: '', vod_actor: '', vod_content: '', vod_remarks: '',
    vod_play_from: '', vod_play_url: ''
  };
  var t1 = h.match(/<h1[^>]*>([\s\S]*?)<\/h1>/);
  if (t1) {
    var clean = t1[1].replace(/<[^>]+>/g, ' ').trim();
    d.vod_name = clean.split('\n')[0].trim();
  }
  if (!d.vod_name) {
    var t2 = h.match(/<title>([\s\S]*?)<\/title>/);
    if (t2) d.vod_name = t2[1].split('-')[0].trim();
  }
  var p = h.match(/data-original="(https?:\/\/[^"]+\.(?:jpg|jpeg|png|webp))"/i) ||
          h.match(/data-background="(https?:\/\/[^"]+\.(?:jpg|jpeg|png|webp))"/i) ||
          h.match(/<img[^>]*src="(https?:\/\/[^"]+\.(?:jpg|jpeg|png|webp))"/i);
  if (p) d.vod_pic = p[1];
  var descM = h.match(/class="fed-part-esan[^"]*"[\s\S]*?<span[^>]*>简介[：:]?<\/span>\s*&nbsp;[\s\S]*?(?:<a[^>]*>[\s\S]*?<\/a>)\s*([^<]+)/) ||
              h.match(/class="fed-part-esan[^"]*"[\s\S]*?<span[^>]*>简介[：:]?<\/span>\s*&nbsp;\s*([^<]+)/);
  if (descM) d.vod_content = descM[1].replace(/\s+/g, ' ').trim().slice(0, 500);
  var miRe = /class="fed-deta-info[^"]*"[\s\S]*?>([\s\S]*?)<\/li>/g, mi;
  while ((mi = miRe.exec(h)) !== null) {
    var t = mi[1].replace(/<[^>]+>/g, '').trim();
    if (t.indexOf('导演') >= 0) d.vod_director = t.split('：').pop().split(':').pop().trim();
    else if (t.indexOf('主演') >= 0) d.vod_actor = t.split('：').pop().split(':').pop().trim();
    else if (t.indexOf('年份') >= 0 || t.indexOf('上映') >= 0) {
      var ym = t.match(/(\d{4})/);
      if (ym) d.vod_year = ym[1];
    } else if (t.indexOf('备注') >= 0 || t.indexOf('更新') >= 0) d.vod_remarks = t;
  }
  // 线路与集数
  var pf = [], pu = [];
  var tops = h.match(/fed-drop-tops([\s\S]*?)fed-drop-btms/);
  var routeButtons = [];
  if (tops) {
    var bRe = /href="\/bofang\/\d+-(\d+)-1\.html"[\s\S]*?>([\s\S]*?)<span[^>]*>(\d+)</g, bm;
    while ((bm = bRe.exec(tops[1])) !== null) {
      var route = bm[1];
      var name = bm[2].replace(/<[^>]+>/g, '').trim();
      var count = Number(bm[3]);
      if (name && count > 0) routeButtons.push([route, name, count]);
    }
  }
  var vis = h.match(/fed-play-item fed-drop-item fed-visible([\s\S]*?)<\/ul>\s*<\/div>/);
  var defaultEps = [], defaultRoute = null;
  if (vis) {
    var eRe = /href="\/bofang\/\d+-(\d+)-(\d+)\.html"[\s\S]*?>([^<]+)</g, em;
    while ((em = eRe.exec(vis[1])) !== null) {
      var r2 = em[1], nid = Number(em[2]), ename = em[3].trim();
      if (!defaultRoute) defaultRoute = r2;
      defaultEps.push([nid, ename]);
    }
  }
  function epToken(nid, ename, rt) {
    return ename + '$' + GQ_HOST + '/bofang/' + vid + '-' + rt + '-' + nid + '.html';
  }
  if (!routeButtons.length) {
    var items = [];
    var iRe = /href="(\/bofang\/\d+-\d+-\d+\.html)"[\s\S]*?>([^<]+)</g, im;
    while ((im = iRe.exec(h)) !== null) items.push([im[1], im[2]]);
    var routes = {};
    for (var i = 0; i < items.length; i++) {
      var nm = items[i][1].trim();
      if (!nm || nm.indexOf('报错') >= 0 || nm.indexOf('剧情') >= 0 ||
          nm.indexOf('简介') >= 0 || nm.indexOf('立即播放') >= 0) continue;
      var rm = items[i][0].match(/\/bofang\/\d+-(\d+)-(\d+)\.html/);
      if (!rm) continue;
      var rt = rm[1], nid2 = rm[2];
      if (!routes[rt]) routes[rt] = [];
      routes[rt].push(nm + '$' + GQ_HOST + items[i][0]);
    }
    var rts = Object.keys(routes).sort();
    for (var j = 0; j < rts.length; j++) {
      pf.push('源' + (pf.length + 1));
      pu.push(routes[rts[j]].join('#'));
    }
  } else {
    for (var k = 0; k < routeButtons.length; k++) {
      var rt3 = routeButtons[k][0], nm3 = routeButtons[k][1], cnt = routeButtons[k][2];
      var epsList = [];
      if (defaultRoute === rt3 && defaultEps.length) {
        for (var e1 = 0; e1 < defaultEps.length; e1++) epsList.push(epToken(defaultEps[e1][0], defaultEps[e1][1], rt3));
      } else if (defaultEps.length) {
        for (var e2 = 0; e2 < defaultEps.length; e2++) {
          if (defaultEps[e2][0] <= cnt) epsList.push(epToken(defaultEps[e2][0], defaultEps[e2][1], rt3));
        }
      } else {
        for (var nid3 = 1; nid3 <= cnt; nid3++) epsList.push(epToken(nid3, '第' + nid3 + '集', rt3));
      }
      if (epsList.length) {
        pf.push(nm3);
        pu.push(epsList.join('#'));
      }
    }
  }
  // #94 线路改名：只动展示层，id 原样（play 靠 id 寻址）
  pf = pf.map(gqLineName);
  d.vod_play_from = pf.join('$$$');
  d.vod_play_url = pu.join('$$$');
  // 下架条目：站点对已删 id 仍回 200，title 变「404__在线电影_在线播放」→ 返回空让壳跳过
  var nm2 = String(d.vod_name || '');
  if (!nm2 || nm2.indexOf('404') === 0 || nm2.indexOf('404__') >= 0 ||
      !String(d.vod_play_from || '').replace(/\$/g, '').trim()) {
    return JSON.stringify({ list: [] });
  }
  return JSON.stringify({ list: [d] });
}

// 搜索：/ajax/suggest 免验证码（前 20 条不分页），按贴合度重排：全等 > 前缀 > 包含 > 其他
async function gqSearch(wd, quick, pg) {
  var kw = String(wd || '').trim();
  var pn = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (!kw || pn > 1) return JSON.stringify({ list: [], page: pn, pagecount: 1, limit: 20, total: 0 });
  var txt = await gqGet(GQ_HOST + '/ajax/suggest?mid=1&wd=' + encodeURIComponent(kw),
    { 'Referer': GQ_HOST + '/', 'Accept': 'application/json, text/plain, */*' }, 15, 1);
  var j = {};
  try { j = JSON.parse(txt || '{}'); } catch (e) { j = {}; }
  var raw = Array.isArray(j.list) ? j.list : [];
  var wl = kw.toLowerCase();
  raw = raw.slice().sort(function (a, b) {
    function rank(it) {
      var n = String((it && it.name) || '').trim().toLowerCase();
      var g = n === wl ? 0 : (n.indexOf(wl) === 0 ? 1 : (n.indexOf(wl) >= 0 ? 2 : 3));
      return g;
    }
    return rank(a) - rank(b) || (Number(b.id) || 0) - (Number(a.id) || 0);
  });
  var out = [], seen = {};
  for (var i = 0; i < raw.length && out.length < 40; i++) {
    var it = raw[i];
    if (!it || typeof it !== 'object') continue;
    var vid = String(it.id || '').trim(), nm = String(it.name || '').trim();
    if (!vid || !nm || seen[vid]) continue;
    seen[vid] = 1;
    var pic = String(it.pic || '');
    if (pic.indexOf('//') === 0) pic = 'https:' + pic;
    out.push({ vod_id: vid, vod_name: nm, vod_pic: pic, vod_remarks: '' });
  }
  return JSON.stringify({ list: out, page: 1, pagecount: 1, limit: 20, total: out.length });
}

// ================= B站(弹) 线路：官方播放页 → 直链 mp4（#194） =================
// fnval=1 = durl(mp4 音视频同文件) 壳能直接播；fnval=16(dash) 只有视频轨没音频。
// 未登录清晰度上限 360P(qn=16)。主链常是慢 PCDN，按 host 偏好排序取第一条。
var BILI_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
var BILI_HOST_RANK = ['upos-', 'bilivideo.com', 'akamaized', 'mcdn'];
var BILI_MAP = {};
var BILI_MAP_TTL = 1800000;

function biliJson(url, ref) {
  return __req(url, { headers: { 'User-Agent': BILI_UA, 'Referer': ref, 'Accept': 'application/json, text/plain, */*' }, timeout: 15 })
    .then(function (res) {
      var t = String((res && res.content) || '');
      try { return JSON.parse(t); } catch (e) { return null; }
    }).catch(function () { return null; });
}

function biliBest(durl) {
  if (!Array.isArray(durl)) return '';
  var cand = [];
  for (var i = 0; i < durl.length; i++) {
    var it = durl[i];
    if (!it || typeof it !== 'object') continue;
    var us = [it.url].concat(it.backup_url || []);
    for (var j = 0; j < us.length; j++) {
      var u = String(us[j] || '');
      if (u.indexOf('http') === 0) cand.push(u);
    }
  }
  if (!cand.length) return '';
  cand.sort(function (a, b) {
    function rank(u) {
      var host = u.split('//').pop().split('/')[0].toLowerCase();
      for (var k = 0; k < BILI_HOST_RANK.length; k++) {
        if (host.indexOf(BILI_HOST_RANK[k]) >= 0) return k;
      }
      return BILI_HOST_RANK.length;
    }
    return rank(a) - rank(b);
  });
  return cand[0];
}

// ep_id → {ep_id: cid}；一次拿全季并缓存，同剧后续集只花 1 个请求
async function biliEpMap(epId, ref, seasonId) {
  var key = seasonId ? ('s' + seasonId) : ('e' + epId);
  var now = Date.now();
  var hit = BILI_MAP[key];
  if (hit && hit[0] > now) return hit[1];
  var q = seasonId ? ('season_id=' + seasonId) : ('ep_id=' + epId);
  var j = await biliJson('https://api.bilibili.com/pgc/view/web/season?' + q, ref);
  if (!j || j.code !== 0) return null;
  var res = j.result || {};
  var m = {};
  var eps = res.episodes || [];
  for (var i = 0; i < eps.length; i++) {
    var eid = eps[i].ep_id || eps[i].id;
    if (eid && eps[i].cid) m[Number(eid)] = Number(eps[i].cid);
  }
  // 花絮/预告在 section 里，别丢
  var secs = res.section || [];
  for (var s = 0; s < secs.length; s++) {
    var eps2 = secs[s].episodes || [];
    for (var k = 0; k < eps2.length; k++) {
      var eid2 = eps2[k].ep_id || eps2[k].id;
      if (eid2 && eps2[k].cid && !m[Number(eid2)]) m[Number(eid2)] = Number(eps2[k].cid);
    }
  }
  if (Object.keys(m).length) {
    if (Object.keys(BILI_MAP).length > 24) BILI_MAP = {};
    BILI_MAP[key] = [now + BILI_MAP_TTL, m];
  }
  return m;
}

async function biliPlay(pageUrl) {
  var u = String(pageUrl || '');
  if (u.indexOf('bilibili.com/') < 0) return null;
  var m = u.match(/bilibili\.com\/bangumi\/play\/(ep\d+)/);
  if (m) {
    var ep = Number(m[1].slice(2));
    var ref = 'https://www.bilibili.com/bangumi/play/ep' + ep;
    var emap = await biliEpMap(ep, ref, 0);
    var cid = emap ? emap[ep] : null;
    if (!cid) return null;
    var j = await biliJson('https://api.bilibili.com/pgc/player/web/playurl?ep_id=' + ep +
      '&cid=' + cid + '&qn=80&fnval=1&fnver=0&fourk=1', ref);
    if (!j || j.code !== 0) return null;
    var mp4 = biliBest((j.result || {}).durl || []);
    if (!mp4) return null;
    return { url: mp4, header: { 'User-Agent': BILI_UA, 'Referer': ref } };
  }
  var ms = u.match(/bilibili\.com\/bangumi\/play\/(ss\d+)/);
  if (ms) {
    var sid = Number(ms[1].slice(2));
    var ref2 = 'https://www.bilibili.com/bangumi/play/ss' + sid;
    var emap2 = await biliEpMap(0, ref2, sid);
    if (!emap2) return null;
    var minEp = null;
    for (var eid3 in emap2) {
      var v = Number(eid3);
      if (minEp === null || v < minEp) minEp = v;
    }
    if (minEp === null) return null;
    return biliPlay('https://www.bilibili.com/bangumi/play/ep' + minEp);
  }
  var mv = u.match(/bilibili\.com\/video\/(BV[0-9A-Za-z]+)/);
  if (mv) {
    var bv = mv[1];
    var ref3 = 'https://www.bilibili.com/video/' + bv;
    var pv = 1;
    var pm = u.match(/[?&]p=(\d+)/);
    if (pm) pv = Math.max(Number(pm[1]) || 1, 1);
    var j2 = await biliJson('https://api.bilibili.com/x/web-interface/view?bvid=' + bv, ref3);
    if (!j2 || j2.code !== 0) return null;
    var v = j2.data || {};
    var pages = v.pages || [];
    var cid2 = 0;
    if (pages.length) {
      var pg = (pv > 0 && pv <= pages.length) ? pages[pv - 1] : pages[0];
      cid2 = Number(pg && pg.cid) || 0;
    }
    cid2 = cid2 || Number(v.cid) || 0;
    if (!cid2) return null;
    var j3 = await biliJson('https://api.bilibili.com/x/player/playurl?bvid=' + bv +
      '&cid=' + cid2 + '&qn=64&fnval=1&fnver=0&fourk=0', ref3);
    if (!j3 || j3.code !== 0) return null;
    var d = j3.data || {};
    var mp42 = biliBest(d.durl || d.durls || []);
    if (!mp42) return null;
    return { url: mp42, header: { 'User-Agent': BILI_UA, 'Referer': ref3 } };
  }
  return null;
}

async function gqPlay(flag, id, flags) {
  var s = String(id || '').trim();
  // 部分壳把整条 "集名$token" 传进来，仅当 "$" 前是纯集名时才剥
  if (s.indexOf('$') >= 0) {
    var pair = s.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) s = t;
  }
  var url = s;
  if (!/^https?:/.test(url) && url.indexOf('/bofang/') < 0 && s.indexOf('/') === 0) {
    url = GQ_HOST + s;
  }
  // B站页直接落脚本解析（壳的 WebView 解析过不了 B站风控）
  if (url.indexOf('bilibili.com/') >= 0) {
    var br = await biliPlay(url);
    if (br) return JSON.stringify({ parse: 0, playUrl: '', url: br.url, header: br.header });
  }
  var html = await gqGet(url, null, 30, 1);
  if (!html) return JSON.stringify({ parse: 1, playUrl: '', url: url, header: { 'User-Agent': GQ_UA } });
  var dm = html.match(/"dmId"\s*:\s*"([^"]+)"/);
  if (dm) {
    var u1 = dm[1];
    if (u1.indexOf('http') === 0) {
      return JSON.stringify({ parse: 0, playUrl: '', url: u1, header: { 'User-Agent': GQ_UA } });
    }
  }
  var m3u8 = html.match(/(https?:\/\/[^\s"'<>]+\.m3u8)/);
  if (m3u8) {
    return JSON.stringify({ parse: 0, playUrl: '', url: m3u8[1], header: { 'User-Agent': GQ_UA, 'Referer': GQ_HOST + '/' } });
  }
  // 官方弹幕线（腾视/爱奇/优视/芒视/B站）：data-play 给官方播放页
  var dp = html.match(/data-play="(https?:\/\/[^"]+)"/);
  if (dp) {
    var u2 = dp[1];
    if (u2.indexOf('.m3u8') >= 0) {
      return JSON.stringify({ parse: 0, playUrl: '', url: u2, header: { 'User-Agent': GQ_UA } });
    }
    if (u2.indexOf('bilibili.com/') >= 0) {
      var br2 = await biliPlay(u2);
      if (br2) return JSON.stringify({ parse: 0, playUrl: '', url: br2.url, header: br2.header });
    }
    return JSON.stringify({ parse: 1, playUrl: '', url: u2, header: { 'User-Agent': GQ_UA, 'Referer': GQ_HOST + '/' } });
  }
  return JSON.stringify({ parse: 1, playUrl: '', url: url, header: { 'User-Agent': GQ_UA } });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: gqHome,
  homeVod: gqHomeVod,
  category: gqCategory,
  detail: gqDetail,
  search: gqSearch,
  play: gqPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
