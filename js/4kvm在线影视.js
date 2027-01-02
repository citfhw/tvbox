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

// CupO-X（CatVodOpen 猫源）蜘蛛：4kvm在线影视（移植自本地 py/[高清]4kvm在线影视.py）
// 站点：Laravel + Tailwind + ArtPlayer（4kvms.org，动态域名）。
// ★ 签名已纯 JS 复现（wasm build_play_url 反推实证，对位指南 #192 nbmovie 家族）：
//   s = HMAC-SHA256(key=video, msg="dataid:t:video")[:32]（hex）
//   k = base64url(XOR(userlink, "nbmovie2024secretkey"))  ★保留 == padding，+/→-/
//   userlink 为空或 '0' → k='0'
//   GET {host}/video/play?p={dataid}&v={video}&q={quality}&s={s}&t={t}&k={k}
//       [&session_id=..&switches=N]
//   → {code:200,data:{quality_urls:[{url}],current_quality}}，url=='1' 是会员哨兵跳过
//   CDN 请求不带 Referer（站点 referrerPolicy: no-referrer）。
// 播放失败回退 parse:1 交壳解析播放页。
var KVM_HOST = 'https://www.4kvms.org';
var KVM_PORTAL = 'https://4kvm.site';
var KVM_KNOWN = ['https://www.4kvms.org', 'https://www.4kvms.com', 'https://www.4kvm.org',
  'https://www.4kvm.cc', 'https://www.4kvm.com', 'https://www.4kvm.me',
  'https://www.4kvm.net', 'https://www.4kvm.pro', 'https://www.4kvm.top', 'https://www.4kvm.tv'];
var KVM_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0 Safari/537.36';
var KVM_HEADERS = {
  'User-Agent': KVM_UA,
  'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
  'Accept-Language': 'zh-CN,zh;q=0.9'
};
var KVM_CLASSES = [{ type_id: '1', type_name: '电影' },
  { type_id: '2', type_name: '电视剧' }, { type_id: '3', type_name: '动漫' }];
var KVM_F_AREA = [['全部', ''], ['中国大陆', '52'], ['中国香港', '14'], ['中国台湾', '21'],
  ['美国', '5'], ['日本', '11'], ['韩国', '12'], ['英国', '30'], ['法国', '6'],
  ['加拿大', '32'], ['泰国', '33'], ['印度', '34']];
var KVM_F_TYPE = [['全部', ''], ['剧情', '1'], ['动作', '10'], ['喜剧', '5'], ['爱情', '6'],
  ['科幻', '14'], ['悬疑', '2'], ['惊悚', '4'], ['恐怖', '3'], ['犯罪', '9'],
  ['奇幻', '12'], ['战争', '16'], ['动画', '11'], ['冒险', '18'], ['家庭', '19'],
  ['纪录', '20'], ['古装', '27'], ['灾难', '34']];
var KVM_F_YEAR = [['全部', ''], ['2026', '1'], ['2025', '3'], ['2024', '4'], ['2023', '56'],
  ['2022', '13'], ['2021', '2'], ['2020', '6'], ['2019', '8'], ['2018', '9'],
  ['2015-2010', '17'], ['2009-2000', '23'], ['更早', '24']];
var KVM_F_SORT = [['最新上映', 'update_time'], ['最受欢迎', 'hits'], ['评分最高', 'score']];
var KVM_QUALITIES = ['1080', '720', '540', '360', ''];
var KVM_SIGN_KEY = 'nbmovie2024secretkey';

var KVM_LAST_CHECK = 0;

function kvmTxt(s) {
  return String(s == null ? '' : s).replace(/<[^>]+>/g, ' ')
    .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&nbsp;/g, ' ')
    .replace(/\s+/g, ' ').trim();
}
function kvmDelay(ms) { return new Promise(function (r) { setTimeout(r, ms); }); }
function kvmEnc(s) {
  return encodeURIComponent(String(s)).replace(/'/g, '%27').replace(/\(/g, '%28')
    .replace(/\)/g, '%29').replace(/\*/g, '%2A').replace(/!/g, '%21');
}

// —— HTTP ——
function kvmGet(url, timeout) {
  return __req(url, { headers: KVM_HEADERS, timeout: timeout || 15 }).catch(function () {
    return { code: 0, content: '', headers: {} };
  });
}

async function kvmTestDomain(domain) {
  try {
    var r = await kvmGet(domain, 3.5);
    var t = String((r && r.content) || '');
    return r.code === 200 && (t.toLowerCase().indexOf('4k') >= 0 || t.indexOf('影视') >= 0 ||
      t.indexOf('movie-card') >= 0);
  } catch (e) { return false; }
}

async function kvmDetectDomain() {
  var now = Date.now();
  if (now - KVM_LAST_CHECK < 3600000) return KVM_HOST;
  KVM_LAST_CHECK = now;
  // 发布页提取域名
  var discovered = [];
  try {
    var pr = await kvmGet(KVM_PORTAL, 4);
    var ptext = String((pr && pr.content) || '');
    var re = /https?:\/\/(www\.4kv[a-z]+\.[a-z]+)/gi, m;
    while ((m = re.exec(ptext)) !== null) {
      var full = 'https://' + m[1].toLowerCase();
      if (discovered.indexOf(full) < 0) discovered.push(full);
    }
  } catch (e) { /* ignore */ }
  var cands = discovered.concat(KVM_KNOWN);
  var budget = 5, t0 = Date.now();
  for (var i = 0; i < cands.length && i < 8; i++) {
    if (Date.now() - t0 > budget * 1000) break;
    if (cands[i] === KVM_HOST) continue;
    if (await kvmTestDomain(cands[i])) { KVM_HOST = cands[i]; return KVM_HOST; }
  }
  if (await kvmTestDomain(KVM_HOST)) return KVM_HOST;
  return KVM_HOST;
}

async function kvmFetchHtml(path) {
  await kvmDetectDomain();
  var url = path.indexOf('http') === 0 ? path : KVM_HOST + path;
  var r = await kvmGet(url, 15);
  var text = String((r && r.content) || '');
  if (r.code === 200 && text) return text;
  // 域名可能失效 → 强制重探一次
  KVM_LAST_CHECK = 0;
  await kvmDetectDomain();
  url = path.indexOf('http') === 0 ? path : KVM_HOST + path;
  r = await kvmGet(url, 15);
  return String((r && r.content) || '');
}

function kvmWrapPic(picUrl) {
  if (!picUrl) return '';
  picUrl = String(picUrl).trim().replace(/^["']|["']$/g, '').replace(/&amp;/g, '&');
  if (picUrl.indexOf('127.0.0.1') >= 0 || picUrl.indexOf('proxy') >= 0) return picUrl;
  if (picUrl.indexOf('//') === 0) return 'https:' + picUrl;
  if (picUrl.indexOf('http://') !== 0 && picUrl.indexOf('https://') !== 0) {
    picUrl = KVM_HOST + (picUrl.charAt(0) === '/' ? '' : '/') + picUrl;
  }
  return picUrl;
}

// —— 卡片解析（三层回退，data-src 懒加载）——
function kvmParseCards(html) {
  var vodList = [], seen = {};
  // 方法1: movie-card 结构
  var cardOpens = [];
  var cr = /<div[^>]*class="[^"]*movie-card[^"]*"[^>]*data-vod-id="([^"]*)"/g, cm;
  while ((cm = cr.exec(html)) !== null) cardOpens.push(cm);
  for (var i = 0; i < cardOpens.length; i++) {
    var vid = cardOpens[i][1];
    if (seen[vid]) continue;
    seen[vid] = 1;
    var start = cardOpens[i].index + cardOpens[i][0].length;
    var end = i + 1 < cardOpens.length ? cardOpens[i + 1].index : Math.min(start + 3000, html.length);
    var inner = html.slice(start, end);
    var name = '';
    var h3 = inner.match(/<h3[^>]*>([\s\S]*?)<\/h3>/);
    if (h3) name = kvmTxt(h3[1]);
    if (!name) { var alt = inner.match(/alt="([^"]*)"/); if (alt) name = alt[1].trim(); }
    var pic = '';
    var dsr = /data-src="([^"]+)"/g, dm;
    while ((dm = dsr.exec(inner)) !== null) {
      if (dm[1].indexOf('placeholder') < 0 && dm[1].indexOf('static/images') < 0) { pic = dm[1]; break; }
    }
    var remark = '';
    var score = inner.match(/text-green-500[^>]*>([^<]+)/);
    if (score) {
      var sc = score[1].trim();
      if (sc && /^\d+(\.\d+)?$/.test(sc.replace('.', ''))) remark = sc;
    }
    if (!remark) {
      var ym = inner.match(/text-gray-400[^>]*>(20\d{2})/);
      if (ym) remark = ym[1];
    }
    vodList.push({ vod_id: vid, vod_name: name || vid, vod_pic: kvmWrapPic(pic), vod_remarks: remark });
  }
  if (vodList.length) return vodList;
  // 方法2: 搜索结果页结构
  var sr = /<a\s+href="(\/play\/([a-zA-Z0-9]+))"\s+class="block">/g, sm;
  var searchMatches = [];
  while ((sm = sr.exec(html)) !== null) searchMatches.push(sm);
  for (var j = 0; j < searchMatches.length; j++) {
    var vid2 = searchMatches[j][2];
    if (seen[vid2]) continue;
    seen[vid2] = 1;
    var s2 = searchMatches[j].index + searchMatches[j][0].length;
    var e2 = j + 1 < searchMatches.length ? searchMatches[j + 1].index : Math.min(s2 + 1500, html.length);
    var inner2 = html.slice(s2, e2);
    var name2 = '';
    var alt2 = inner2.match(/alt="([^"]*)"/);
    if (alt2) name2 = alt2[1].trim();
    if (!name2) { var h32 = inner2.match(/<h3[^>]*>([\s\S]*?)<\/h3>/); if (h32) name2 = kvmTxt(h32[1]); }
    var pic2 = '';
    var ds2 = inner2.match(/data-src="([^"]+)"/);
    if (ds2 && ds2[1].indexOf('placeholder') < 0 && ds2[1].indexOf('static/images') < 0) pic2 = ds2[1];
    if (!pic2) {
      var src2 = inner2.match(/<img[^>]*src="([^"]+)"/);
      if (src2 && src2[1].indexOf('placeholder') < 0 && src2[1].indexOf('static/images') < 0) pic2 = src2[1];
    }
    var remark2 = '';
    var y2 = inner2.match(/>(20\d{2})</);
    if (y2) remark2 = y2[1];
    vodList.push({ vod_id: vid2, vod_name: name2 || vid2, vod_pic: kvmWrapPic(pic2), vod_remarks: remark2 });
  }
  if (vodList.length) return vodList;
  // 方法3: 宽松匹配 /play/ 链接
  var pr = /href="\/play\/([a-zA-Z0-9]+)"/g, pm;
  var m3 = [];
  while ((pm = pr.exec(html)) !== null) m3.push(pm);
  for (var k = 0; k < m3.length; k++) {
    var vid3 = m3[k][1];
    if (seen[vid3]) continue;
    seen[vid3] = 1;
    var ctx = html.slice(Math.max(0, m3[k].index - 200), m3[k].index + 800);
    var name3 = '';
    var alt3 = ctx.match(/alt="([^"]*)"/);
    if (alt3) name3 = alt3[1].trim();
    var pic3 = '';
    var ds3 = ctx.match(/data-src="([^"]+)"/);
    if (ds3 && ds3[1].indexOf('placeholder') < 0 && ds3[1].indexOf('static/images') < 0) pic3 = ds3[1];
    vodList.push({ vod_id: vid3, vod_name: name3 || vid3, vod_pic: kvmWrapPic(pic3), vod_remarks: '' });
  }
  return vodList;
}

function kvmParsePagecount(html) {
  var m = html.match(/共\s*(\d+)\s*页/);
  if (m) return parseInt(m[1], 10);
  var nums = [], nr = /[?&]page=(\d+)/g, nm;
  while ((nm = nr.exec(html)) !== null) nums.push(parseInt(nm[1], 10));
  if (nums.length) return Math.max.apply(null, nums);
  if (html.indexOf('下一页') >= 0 || html.toLowerCase().indexOf('next') >= 0) return 999;
  return 1;
}

// —— Spider 契约 ——

async function kvmHome(filter) {
  var result = { class: KVM_CLASSES };
  if (filter) {
    var filters = {};
    function grp(key, name, pairs) {
      var vals = [];
      for (var i = 0; i < pairs.length; i++) vals.push({ n: pairs[i][0], v: pairs[i][1] });
      return { key: key, name: name, value: vals };
    }
    for (var i = 0; i < KVM_CLASSES.length; i++) {
      filters[KVM_CLASSES[i].type_id] = [
        grp('areas', '地区', KVM_F_AREA), grp('types', '类型', KVM_F_TYPE),
        grp('years', '年份', KVM_F_YEAR), grp('sort_by', '排序', KVM_F_SORT)
      ];
    }
    result.filters = filters;
  }
  return JSON.stringify(result);
}

async function kvmHomeVod() {
  var html = await kvmFetchHtml('/');
  return JSON.stringify({ list: kvmParseCards(html).slice(0, 30) });
}

async function kvmCategory(tid, pg, filter, extend) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  var params = {};
  var tidS = String(tid || '');
  if (tidS) params.classify = tidS;
  var areas = String(ext.areas || ''), types = String(ext.types || ''),
    years = String(ext.years || ''), sortBy = String(ext.sort_by || 'update_time');
  if (areas) params.areas = areas;
  if (types) params.types = types;
  if (years) params.years = years;
  if (sortBy) { params.sort_by = sortBy; params.order = 'desc'; }
  if (page > 1) params.page = page;
  var qs = Object.keys(params).map(function (k) {
    return kvmEnc(k) + '=' + kvmEnc(params[k]);
  }).join('&');
  var html = await kvmFetchHtml('/filter?' + qs);
  var vodList = kvmParseCards(html);
  return JSON.stringify({
    list: vodList, page: page, pagecount: kvmParsePagecount(html),
    limit: vodList.length,
    total: kvmParsePagecount(html) * 24
  });
}

async function kvmSearch(wd, quick, pg) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var path = '/search?q=' + kvmEnc(String(wd || ''));
  if (page > 1) path += '&page=' + page;
  var html = await kvmFetchHtml(path);
  return JSON.stringify({ list: kvmParseCards(html).slice(0, 30), page: page, pagecount: page, limit: 30, total: 0 });
}

async function kvmDetail(id) {
  var vodId = String(Array.isArray(id) ? id[0] : id || '');
  if (!vodId) return JSON.stringify({ list: [] });
  var html = await kvmFetchHtml('/play/' + vodId);
  if (!html) return JSON.stringify({ list: [] });

  var vodName = '';
  var tm = html.match(/<title>([\s\S]*?)<\/title>/);
  if (tm) {
    vodName = tm[1].trim();
    vodName = vodName.replace(/\s*-\s*第\d+集[\s\S]*$/, '');
    vodName = vodName.replace(/\s*-?\s*4k影视[\s\S]*$/i, '');
    vodName = vodName.replace(/\s*-\s*4k[\s\S]*$/i, '');
  }
  var og = html.match(/property="og:title"\s+content="([^"]*)"/);
  if (og) {
    var ogName = og[1].trim().replace(/\s*-\s*第\d+集[\s\S]*$/, '');
    if (ogName) vodName = ogName;
  }
  var vodContent = '';
  var desc = html.match(/<meta\s+name="description"\s+content="([^"]*)"/);
  if (desc) vodContent = desc[1];
  var vodPic = '';
  var ogi = html.match(/<meta\s+property="og:image"\s+content="([^"]*)"/);
  if (ogi) vodPic = ogi[1];
  if (!vodPic) {
    var poster = html.match(/data-poster="([^"]*)"/);
    if (poster) vodPic = poster[1];
  }
  var vodYear = '', vodClass = '', vodArea = '', vodDirector = '';
  var kw = html.match(/<meta\s+name="keywords"\s+content="([^"]*)"/);
  if (kw) {
    var parts = kw[1].split(',').map(function (p) { return p.trim(); });
    if (parts.length > 1 && /^\d{4}/.test(parts[1])) vodYear = parts[1];
    var areaSet = ['中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国', '英国',
      '法国', '加拿大', '泰国', '印度', '汉语普通话', '英语', '日语', '韩语'];
    if (parts.length > 2) {
      var typeParts = [];
      for (var p = 2; p < parts.length; p++) {
        if (areaSet.indexOf(parts[p]) >= 0) break;
        typeParts.push(parts[p]);
      }
      vodClass = typeParts.slice(0, 4).join(' ');
    }
  }
  var infoPairs = [];
  var ipr = /<div class="col-span-1 text-gray-500">([\s\S]*?)<\/div>\s*<div class="col-span-2 text-gray-300">([\s\S]*?)<\/div>/g, ipm;
  while ((ipm = ipr.exec(html)) !== null) infoPairs.push([ipm[1].trim(), kvmTxt(ipm[2])]);
  for (var q = 0; q < infoPairs.length; q++) {
    var label = infoPairs[q][0], value = infoPairs[q][1];
    if (label === '导演') vodDirector = value;
    else if (label === '类型') vodClass = value;
    else if (label === '地区') vodArea = value;
    else if (label === '上映') {
      var y = value.match(/(20\d{2})/);
      if (y) vodYear = y[1];
    }
  }
  var vodActor = '';
  for (var a = 0; a < infoPairs.length; a++) {
    if (infoPairs[a][0] === '主演') { vodActor = infoPairs[a][1]; break; }
  }

  // 选集（tempered greedy：不跨 </a> 边界）
  var lineEps = {}, order = [];
  var epRe = /href="(\/play\/[^"]+)"((?:(?!<\/a>)[\s\S])*?)data-line="(\d+)"\s+data-episode="(\d+)"\s+dataid="(\d+)"/g, em;
  while ((em = epRe.exec(html)) !== null) {
    var line = em[3], ep = em[4], dataid = em[5];
    if (!(line in lineEps)) { lineEps[line] = []; order.push(line); }
    var cleanName = '';
    var dpos = html.indexOf('dataid="' + dataid + '"', em.index);
    if (dpos >= 0) {
      var epos = html.indexOf('</a>', dpos);
      if (epos < 0) epos = dpos + 500;
      var epInner = html.slice(dpos, epos);
      var span = epInner.match(/<span[^>]*>([\s\S]*?)<\/span>/);
      if (span) cleanName = kvmTxt(span[1]);
    }
    if (!cleanName) cleanName = '第' + ep + '集';
    lineEps[line].push(cleanName + '$' + dataid + '|' + em[1]);
  }
  var playFrom = [], playUrl = [];
  order.sort();
  for (var l = 0; l < order.length; l++) {
    if (lineEps[order[l]].length) {
      playFrom.push('线路' + order[l]);
      playUrl.push(lineEps[order[l]].join('#'));
    }
  }
  if (!playFrom.length) {
    playFrom.push('4kvm在线影视');
    playUrl.push('播放$/play/' + vodId);
  }
  return JSON.stringify({
    list: [{
      vod_id: vodId, vod_name: vodName, vod_pic: kvmWrapPic(vodPic),
      type_name: vodClass || '4kvm在线影视',
      vod_year: vodYear, vod_area: vodArea, vod_actor: vodActor, vod_director: vodDirector,
      vod_content: vodContent, vod_remarks: '',
      vod_play_from: playFrom.join('$$$'),
      vod_play_url: playUrl.join('$$$')
    }]
  });
}

// —— 签名（纯 JS，wasm 反推实证）——
function kvmXorB64(userlink) {
  if (!userlink || userlink === '0') return '0';
  var ub;
  if (typeof TextEncoder !== 'undefined') {
    ub = Array.prototype.slice.call(new TextEncoder().encode(userlink));
  } else {
    ub = [];
    for (var q = 0; q < userlink.length; q++) {
      var c = userlink.charCodeAt(q);
      if (c < 128) ub.push(c);
      else {
        // 简易 utf-8（userlink 实测为 ASCII base64 串，一般不会走到）
        ub.push(c);
      }
    }
  }
  var out = [];
  for (var i = 0; i < ub.length; i++) out.push(ub[i] ^ KVM_SIGN_KEY.charCodeAt(i % KVM_SIGN_KEY.length));
  var s = '';
  for (var j = 0; j < out.length; j++) s += String.fromCharCode(out[j]);
  return btoa(s).replace(/\+/g, '-').replace(/\//g, '_');   // 保留 == padding
}

async function kvmSignedPlayUrl(slug, dataid, quality, userlink) {
  var t = String(Date.now());
  var s = CryptoJS.enc.Hex.stringify(CryptoJS.HmacSHA256(dataid + ':' + t + ':' + slug, slug)).slice(0, 32);
  var k = kvmXorB64(userlink);
  var qs = 'session_id=' + Math.random().toString(16).slice(2, 34) + Math.random().toString(16).slice(2, 6) +
    '&switches=0';
  var fullUrl = KVM_HOST + '/video/play?p=' + dataid + '&v=' + slug + '&q=' + quality +
    '&s=' + s + '&t=' + t + '&k=' + k + '&' + qs;
  var r = await __req(fullUrl, {
    headers: {
      'User-Agent': KVM_UA,
      'Referer': KVM_HOST + '/play/' + slug,
      'Accept': 'application/json, text/plain, */*',
      'X-Requested-With': 'XMLHttpRequest'
    },
    timeout: 10
  }).catch(function () { return null; });
  if (!r || r.code !== 200) return null;
  var data;
  try { data = JSON.parse(String(r.content || '')); } catch (e) { return null; }
  if (!data || data.code !== 200) return null;
  var d = data.data || {};
  var qurls = d.quality_urls || [];
  var cur = d.current_quality;
  if (typeof cur === 'number' && cur >= 0 && cur < qurls.length) {
    var u0 = qurls[cur].url || '';
    if (u0 && u0 !== '1' && u0.indexOf('http') === 0) return u0;
  }
  for (var i = 0; i < qurls.length; i++) {
    var u = qurls[i].url || '';
    if (u && u !== '1' && u.indexOf('http') === 0) return u;
  }
  return '';
}

async function kvmPlay(flag, id, flags) {
  var playId = String(id || '');
  var vodSlug = '', dataid = '';
  if (playId.indexOf('|') >= 0) {
    var segs = playId.split('|');
    dataid = segs[0];
    var rest = segs.slice(1).join('|');
    var sm2 = rest.match(/\/play\/([a-zA-Z0-9]+)/);
    vodSlug = sm2 ? sm2[1] : rest;
  } else {
    var sm = playId.match(/\/play\/([a-zA-Z0-9]+)/);
    if (sm) vodSlug = sm[1];
    else if (playId.indexOf('http') === 0) { var sm3 = playId.match(/\/play\/([a-zA-Z0-9]+)/); vodSlug = sm3 ? sm3[1] : ''; }
    else vodSlug = playId;
  }
  if (!vodSlug) return JSON.stringify({ parse: 0, url: '', header: {} });

  var html = await kvmFetchHtml('/play/' + vodSlug);
  if (!dataid) {
    var dm = html.match(/dataid="(\d+)"/);
    if (dm) dataid = dm[1];
  }
  var nbSt = '';
  var nsm = html.match(/id="nb-st"\s+content="([^"]+)"/);
  if (nsm) nbSt = nsm[1];
  var userlink = '0';
  var ulm = html.match(/userlink:'([^']+)'/);
  if (ulm) userlink = ulm[1];

  if (dataid) {
    // 多画质轮换（py 按 1080→720→540→360→''；签名 API 失败换画质无意义则停）
    for (var i = 0; i < KVM_QUALITIES.length; i++) {
      var url = await kvmSignedPlayUrl(vodSlug, dataid, KVM_QUALITIES[i], userlink);
      if (url) {
        // 站点播放器同款：CDN 请求不带 Referer
        return JSON.stringify({ parse: 0, url: url, header: { 'User-Agent': KVM_UA } });
      }
      if (url === null) break;   // 网络/接口失败
    }
    // 签名失败：刷新播放页参数重试一次
    var html2 = await kvmFetchHtml('/play/' + vodSlug);
    var dm2 = html2.match(/dataid="(\d+)"/), nsm2 = html2.match(/id="nb-st"\s+content="([^"]+)"/),
      ulm2 = html2.match(/userlink:'([^']+)'/);
    if (dm2 && nsm2) {
      var ul2 = ulm2 ? ulm2[1] : '0';
      for (var j = 0; j < KVM_QUALITIES.length; j++) {
        var url2 = await kvmSignedPlayUrl(vodSlug, dm2[1], KVM_QUALITIES[j], ul2);
        if (url2) return JSON.stringify({ parse: 0, url: url2, header: { 'User-Agent': KVM_UA } });
        if (url2 === null) break;
      }
    }
  }

  // 兜底: parse:1 网页解析
  var pageUrl = playId.indexOf('http') === 0 ? playId : KVM_HOST + '/play/' + vodSlug;
  return JSON.stringify({
    parse: 1, url: pageUrl,
    header: { 'User-Agent': KVM_UA, 'Referer': KVM_HOST + '/' }
  });
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: kvmHome,
  homeVod: kvmHomeVod,
  category: kvmCategory,
  detail: kvmDetail,
  search: kvmSearch,
  play: kvmPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
