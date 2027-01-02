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

// CupO-X（CatVodOpen 猫源）蜘蛛：爱看片片（移植自本地 py/[蓝光]爱看片片.py）
// Next.js SSR/RSC 站（www.ikanpp.com）：
//   - 列表：/api/library/browse（影视 48 条/页，真分页）与 /api/short-dramas/browse（短剧）
//   - 搜索：/api/suggest?q=（10 条，免风控），失败回退 /search 页 RSC initialResults + SSR 卡片
//   - 详情：/title/ik<id> 或 /short/kp<id>（302 到 slug，req 默认跟随）+ JSON-LD 元数据；
//     选集 /api/lines?title=<id>&wait=1 需同源头
//   - 播放：影视只保留 official:* 官方线路，POST /__fortress/play-session 取 fp_ps Cookie
//     再带 Cookie GET /api/play（每次切集必须开全新会话，沿用旧 Cookie 会 424）；
//     短剧线路为直链 m3u8/mp4 或站内 /api/play（同样要 play-session）
//   - 铁律：媒体直链不能带 Referer（带了 403）；HTML 必须带完整浏览器头（Sec-Fetch 系），
//     否则 Cloudflare 403（只有 UA 不够）
var IK_HOST = 'https://www.ikanpp.com';
var IK_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36';
var IK_DOC_HEADERS = {
  'User-Agent': IK_UA,
  'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
  'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
  'Sec-Fetch-Dest': 'document',
  'Sec-Fetch-Mode': 'navigate',
  'Sec-Fetch-Site': 'none',
  'Upgrade-Insecure-Requests': '1'
};
var IK_PAGE_SIZE = 48;
var IK_CLASSES = [
  { type_id: 'movie', type_name: '电影' },
  { type_id: 'tv', type_name: '剧集' },
  { type_id: 'anime', type_name: '动漫' },
  { type_id: 'variety', type_name: '综艺' },
  { type_id: 'documentary', type_name: '纪录片' },
  { type_id: 'short', type_name: '短剧' },
  { type_id: 'ranking', type_name: '榜单' }
];
var IK_GENRES = {
  movie: ['动作', '喜剧', '爱情', '科幻', '悬疑', '犯罪', '警匪', '枪战', '谍战', '惊悚',
    '恐怖', '战争', '灾难', '冒险', '奇幻', '魔幻', '武侠', '历史', '剧情', '传记',
    '动画', '歌舞'],
  tv: ['古装', '仙侠', '都市', '悬疑', '刑侦', '谍战', '言情', '年代', '商战', '军旅',
    '武侠', '科幻', '律政', '医疗', '家庭', '偶像', '历史', '奇幻', '青春', '情景'],
  anime: ['热血', '修真', '玄幻', '冒险', '科幻', '搞笑', '奇幻', '穿越', '异世界',
    '战斗', '校园', '恋爱', '日常', '治愈', '机战', '推理', '古风', '萌系', '游戏', '悬疑'],
  variety: ['真人秀', '脱口秀', '音乐', '搞笑', '竞技', '恋爱', '访谈', '相声', '生活',
    '美食', '情感', '选秀', '游戏', '文化', '晚会', '亲子', '职场'],
  documentary: ['自然', '地理', '宇宙', '历史', '人文', '美食', '军事', '考古', '科学',
    '探险', '动物', '社会', '传记', '旅行', '科技', '灾难', '艺术'],
  short: ['甜宠', '逆袭', '都市', '古装', '重生', '穿越', '年代', '战神', '悬疑', '漫剧']
};
var IK_AREAS = ['大陆', '香港', '台湾', '日本', '韩国', '欧美', '英国', '泰国', '其它'];
var IK_LANGS = ['国语', '粤语', '英语', '韩语', '日语', '西班牙语', '法语', '德语',
  '意大利语', '泰国语', '其它'];
var IK_STATUS = ['全集', '连载中'];
var IK_SORTS = [['默认', ''], ['人气高低', 'popularity'], ['评分高低', 'rating']];

// —— 筛选面板（只暴露后端真正生效的参数；站点 UI 的画质/相对年份后端直接忽略）——
var IK_FILTERS = (function () {
  function grp(key, name, opts) {
    var vals = [{ n: '全部', v: '' }];
    for (var i = 0; i < opts.length; i++) {
      var o = opts[i];
      vals.push(Array.isArray(o) ? { n: o[0], v: o[1] } : { n: o, v: o });
    }
    return { key: key, name: name, value: vals };
  }
  var years = [];
  for (var y = 2026; y > 1999; y--) years.push(String(y));
  var sortGrp = grp('sort', '排序', IK_SORTS);
  var f = {};
  ['movie', 'tv', 'anime', 'variety', 'documentary'].forEach(function (cid) {
    f[cid] = [
      grp('genre', '类型', IK_GENRES[cid]),
      grp('area', '地区', IK_AREAS),
      grp('lang', '语言', IK_LANGS),
      grp('year', '年份', years),
      grp('status', '状态', IK_STATUS),
      sortGrp
    ];
  });
  f.short = [grp('genre', '类型', IK_GENRES.short),
    grp('year', '年份', ['2026', '2025', '2024']),
    grp('sort', '排序', [['默认', ''], ['人气高低', 'hot']])];
  return f;
})();

function ikTxt(s) {
  s = String(s == null ? '' : s).replace(/<[^>]+>/g, ' ');
  s = s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&apos;/g, "'")
    .replace(/&nbsp;/g, ' ');
  return s.replace(/\s+/g, ' ').trim().replace(/\$/g, '＄').replace(/#/g, '＃');
}

function ikAbs(p) {
  p = String(p || '');
  if (!p) return '';
  if (p.indexOf('http://') === 0 || p.indexOf('https://') === 0) return p;
  return IK_HOST + (p.charAt(0) === '/' ? p : '/' + p);
}

/* 忙等替代 setTimeout：OK影视 5.1.6 实测正延时 setTimeout 在部分 promise 链里不回调（卡死） */
function ikDelay(ms) { ms = Number(ms) || 0; if (ms > 0) { var end = Date.now() + ms; while (Date.now() < end) { } } return Promise.resolve(); }

// —— HTTP：req 包装，502/503/504 重试一次（对齐 py）——
function ikHttp(path, headers, opts) {
  var url = String(path).indexOf('http') === 0 ? path : IK_HOST + path;
  var o = opts || {};
  function attempt(i) {
    return __req(url, {
      method: o.method || 'GET',
      headers: headers || IK_DOC_HEADERS,
      postType: o.postType,
      data: o.data,
      timeout: o.timeout || 12
    }).then(function (res) {
      var code = (res && res.code) || 0;
      var text = String((res && res.content) || '');
      if (code === 502 || code === 503 || code === 504) {
        if (i < 1) return ikDelay(200).then(function () { return attempt(i + 1); });
        return { code: code, text: text, headers: (res && res.headers) || {} };
      }
      return { code: code, text: text, headers: (res && res.headers) || {} };
    }).catch(function () {
      if (i < 1) return ikDelay(200).then(function () { return attempt(i + 1); });
      return { code: 0, text: '', headers: {} };
    });
  }
  return attempt(0);
}

function ikDoc(path) { return ikHttp(path, IK_DOC_HEADERS, { timeout: 15 }); }

function ikApiHeaders(referer) {
  return {
    'User-Agent': IK_UA,
    'Accept': 'application/json',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Referer': referer,
    'Sec-Fetch-Dest': 'empty',
    'Sec-Fetch-Mode': 'cors',
    'Sec-Fetch-Site': 'same-origin'
  };
}

function ikApi(path, referer, cookie) {
  var hd = ikApiHeaders(referer);
  if (cookie) hd['Cookie'] = cookie;
  return ikHttp(path, hd, {});
}

function ikApiJson(path, referer) {
  return ikApi(path, referer, null).then(function (r) {
    if (r.code < 200 || r.code >= 300 || !r.text) return null;
    try {
      var d = JSON.parse(r.text);
      return (d && typeof d === 'object' && !Array.isArray(d)) ? d : null;
    } catch (e) { return null; }
  });
}

// —— Set-Cookie 数组 → "k=v; k2=v2"（跳过属性键，保留首现顺序、值取最后一次）——
var IK_COOKIE_ATTR = /^(expires|max-age|domain|path|samesite|priority|version|httponly|secure)$/i;
function ikCookies(rawList) {
  var pairs = {}, order = [];
  (rawList || []).forEach(function (raw) {
    var head = String(raw).split(';')[0];
    var eq = head.indexOf('=');
    if (eq <= 0) return;
    var k = head.slice(0, eq).trim(), v = head.slice(eq + 1).trim();
    if (!k || IK_COOKIE_ATTR.test(k)) return;
    if (!(k in pairs)) order.push(k);
    pairs[k] = v;
  });
  return order.map(function (k) { return k + '=' + pairs[k]; }).join('; ');
}

// —— 播放会话：每次全新（沿用旧 Cookie 会 424）——
function ikPlaySession(referer) {
  var hd = ikApiHeaders(referer);
  hd['Content-Type'] = 'application/json';
  return ikHttp('/__fortress/play-session', hd, {
    method: 'POST', postType: 'json',
    data: { wd: false, ts: Date.now() }, timeout: 12
  }).then(function (r) {
    if (r.code < 200 || r.code >= 300 || !r.text) return '';
    try {
      if (JSON.parse(r.text).ok !== true) return '';
    } catch (e) { return ''; }
    return ikCookies(r.headers['set-cookie'] || r.headers['Set-Cookie']);
  });
}

// —— Next.js RSC 流（self.__next_f.push([1,"..."]) 串接）——
var IK_NEXT_F = /<script\b[^>]*>\s*self\.__next_f\.push\(([\s\S]*?)\)\s*;?\s*<\/script>/gi;
function ikRscStream(html) {
  var chunks = [], m;
  IK_NEXT_F.lastIndex = 0;
  while ((m = IK_NEXT_F.exec(html)) !== null) {
    try {
      var row = JSON.parse(m[1]);
      if (Array.isArray(row) && row.length > 1 && row[0] === 1 && typeof row[1] === 'string') {
        chunks.push(row[1]);
      }
    } catch (e) { /* ignore */ }
  }
  return chunks.join('');
}

function ikDeepWalk(node, fn) {
  if (!node || typeof node !== 'object') return;
  if (Array.isArray(node)) {
    for (var i = 0; i < node.length; i++) ikDeepWalk(node[i], fn);
    return;
  }
  fn(node);
  for (var k in node) {
    if (Object.prototype.hasOwnProperty.call(node, k)) ikDeepWalk(node[k], fn);
  }
}

// RSC 流里按行解析，收集满足 pred 的对象
function ikRscCollect(stream, needle, pred) {
  var out = [];
  if (stream.indexOf(needle) < 0) return out;
  var recs = stream.split('\n');
  for (var i = 0; i < recs.length; i++) {
    var rec = recs[i];
    if (rec.indexOf(needle) < 0) continue;
    try {
      var obj = JSON.parse(rec.replace(/^[\da-f]+:/, ''));
      ikDeepWalk(obj, function (d) { if (pred(d)) out.push(d); });
    } catch (e) { /* ignore */ }
  }
  return out;
}

function ikRscResults(html) {
  return ikRscCollect(ikRscStream(html), '"initialResults"', function (d) {
    return Array.isArray(d.initialResults) ? d.initialResults.filter(function (r) {
      return r && typeof r === 'object';
    }) : null;
  }).reduce(function (acc, d) { return acc.concat(d.initialResults); }, []);
}

function ikRscCatalog(html) {
  var stream = ikRscStream(html);
  if (stream.indexOf('"entityId"') < 0) return {};
  var found = {};
  var recs = stream.split('\n');
  for (var i = 0; i < recs.length; i++) {
    var rec = recs[i];
    if (rec.indexOf('"entityId"') < 0) continue;
    try {
      var obj = JSON.parse(rec.replace(/^[\da-f]+:/, ''));
      ikDeepWalk(obj, function (d) {
        var eid = d.entityId;
        if (typeof eid === 'string' && /^ik\d+$/.test(eid) && typeof d.title === 'string') {
          if (!found[eid] || Object.keys(d).length > Object.keys(found[eid]).length) found[eid] = d;
        }
      });
    } catch (e) { /* ignore */ }
  }
  return found;
}

// —— SSR 海报卡片墙（影视 /title/ik* + 短剧 /short/kp*）——
var IK_TITLE_RE = /\/title\/(ik\d+)/;
var IK_SHORT_RE = /\/short\/(kp\d+)/;
function ikCards(page) {
  var items = [], seen = {};
  var catalog = ikRscCatalog(page);
  var blocks = [], br = /<article\b[^>]*>([\s\S]*?)<\/article>/g, bm;
  while ((bm = br.exec(page)) !== null) blocks.push(bm[1]);
  for (var i = 0; i < blocks.length; i++) {
    var block = blocks[i], short = false;
    var m = block.match(IK_TITLE_RE);
    if (!m) { m = block.match(IK_SHORT_RE); short = true; }
    if (!m) continue;
    var vid = m[1];
    if (seen[vid]) continue;
    var name = '';
    var t = block.match(/<h3[^>]*class="[^"]*ik-card-title[^"]*"[^>]*>([\s\S]*?)<\/h3>/);
    if (t) name = ikTxt(t[1]);
    if (!name) { t = block.match(/<img[^>]*alt="([^"]*)"/); if (t) name = ikTxt(t[1]); }
    if (!name) {
      t = block.match(/<a[^>]*title="([^"]*)"/);
      if (t) name = ikTxt(t[1].split(' (')[0]);
    }
    name = name.replace(/^立即播放《(.*)》$/, '$1');
    if (!name) continue;
    seen[vid] = 1;
    var pic = '';
    t = block.match(/<img[^>]*src="([^"]+)"/);
    if (t) pic = ikAbs(ikTxt(t[1]).replace(/＄/g, '$'));
    var remarks = '', year = '';
    t = block.match(/<div[^>]*class="[^"]*ik-card-meta[^"]*"[^>]*>([\s\S]*?)<\/div>/);
    if (t) {
      remarks = ikTxt(t[1]).replace(/＃/g, '#');
      var y = remarks.match(/(19|20)\d{2}/);
      if (y) {
        year = y[0];
        remarks = ikTxt(remarks.replace(/(19|20)\d{2}/g, '')).replace(/^[\s·]+|[\s·]+$/g, '');
        remarks = remarks.replace(/(?:\s*·\s*){2,}/g, ' · ').replace(/^[\s·]+|[\s·]+$/g, '');
      }
    }
    if (!year && !short && catalog[vid]) year = String(catalog[vid].year || '');
    items.push({
      vod_id: IK_HOST + (short ? '/short/' : '/title/') + vid,
      vod_name: name, vod_pic: pic, vod_remarks: remarks,
      vod_year: year, type_name: short ? '短剧' : ''
    });
  }
  if (items.length) return items;
  // 兜底：无 article 卡片时扫普通链接
  var lr = /<a\b[^>]*href="\/(?:title|short)\/((?:ik|kp)\d+)[^"]*"[^>]*>([\s\S]*?)<\/a>/g, lm;
  while ((lm = lr.exec(page)) !== null) {
    var vid2 = lm[1];
    if (seen[vid2]) continue;
    var name2 = ikTxt(lm[2]) || (catalog[vid2] && catalog[vid2].title) || '';
    if (!name2 || name2.indexOf('立即播放') === 0) continue;
    seen[vid2] = 1;
    items.push({
      vod_id: IK_HOST + (vid2.charAt(0) === 'k' && vid2.indexOf('kp') === 0 ? '/short/' : '/title/') + vid2,
      vod_name: name2, vod_pic: ''
    });
  }
  return items;
}

// —— 榜单页解析（li 行 + JSON-LD ItemList 兜底）——
function ikRanking(page) {
  var items = [], seen = {};
  var blocks = [], br = /<li\b[^>]*>([\s\S]*?)<\/li>/g, bm;
  while ((bm = br.exec(page)) !== null) blocks.push(bm[1]);
  for (var i = 0; i < blocks.length; i++) {
    var block = blocks[i];
    var m = block.match(IK_TITLE_RE);
    if (!m) continue;
    var vid = m[1];
    if (seen[vid]) continue;
    var name = '';
    var h3 = block.match(/<h3[^>]*>([\s\S]*?)<\/h3>/);
    if (h3) name = ikTxt(h3[1]);
    if (!name) { var im = block.match(/<img[^>]*alt="([^"]*)"/); if (im) name = ikTxt(im[1]); }
    if (!name) continue;
    seen[vid] = 1;
    var rank = block.match(/class="[^"]*\btext-amber-400\b[^"]*"[^>]*>\s*(\d{1,2})\s*</);
    if (!rank) rank = block.match(/>\s*(\d{1,2})\s*<\/div>/);
    var meta = block.match(/<span[^>]*class="[^"]*\btruncate\b[^"]*"[^>]*>([\s\S]*?)<\/span>/);
    var metaT = meta ? ikTxt(meta[1]).replace(/＃/g, '#') : '';
    var ym = metaT.match(/(?:19|20)\d{2}/);
    var img = block.match(/<img[^>]*src="([^"]+)"/);
    var parts = metaT.split('·').map(function (x) { return x.trim(); }).filter(Boolean);
    items.push({
      vod_id: IK_HOST + '/title/' + vid, vod_name: name,
      vod_pic: img ? ikAbs(img[1]) : '',
      vod_remarks: rank ? 'TOP' + rank[1] : '',
      vod_year: ym ? ym[0] : '',
      type_name: parts.length > 1 ? parts[parts.length - 1] : ''
    });
  }
  if (items.length) return items;
  var jr = /<script[^>]*application\/ld\+json[^>]*>([\s\S]*?)<\/script>/gi, jm, pos = 0;
  while ((jm = jr.exec(page)) !== null) {
    var data;
    try { data = JSON.parse(jm[1]); } catch (e) { continue; }
    if (!data || typeof data !== 'object' || data['@type'] !== 'ItemList') continue;
    var rows = data.itemListElement || [];
    for (var k = 0; k < rows.length; k++) {
      var row = rows[k];
      if (!row || typeof row !== 'object') continue;
      var mm = String(row.url || '').match(IK_TITLE_RE);
      var nm = ikTxt(row.name);
      if (!mm || !nm || seen[mm[1]]) continue;
      seen[mm[1]] = 1; pos++;
      items.push({
        vod_id: IK_HOST + '/title/' + mm[1], vod_name: nm,
        vod_pic: ikAbs(row.image || ''), vod_remarks: 'TOP' + pos
      });
    }
  }
  return items;
}

// —— JSON API 列表卡片 ——
function ikLibraryCards(data) {
  var items = [], seen = {};
  var rows = (data && data.list) || [];
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (!row || typeof row !== 'object') continue;
    var vid = String(row.id || '').trim();
    if (!vid || seen[vid]) continue;
    var name = ikTxt(row.title);
    if (!name) continue;
    seen[vid] = 1;
    var remarks = ikTxt(row.remarks);
    if (!remarks) {
      var rate = ikTxt(row.rate || row.score);
      remarks = rate ? rate + '分' : '';
    }
    var types = row.types;
    items.push({
      vod_id: IK_HOST + '/title/' + vid,
      vod_name: name,
      vod_pic: ikAbs(row.cover || row.poster),
      vod_remarks: remarks,
      vod_year: ikTxt(row.year),
      type_name: Array.isArray(types) && types.length ? ikTxt(types[0]) : '',
      vod_area: ikTxt(row.area)
    });
  }
  return items;
}

function ikShortCards(data) {
  var items = [], seen = {};
  var rows = (data && data.list) || [];
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (!row || typeof row !== 'object') continue;
    var raw = String(row.slug || row.url || row.id || '');
    var m = raw.match(/(kp\d+)/) || raw.match(/(\d+)/);
    if (!m) continue;
    var key = m[1].indexOf('kp') === 0 ? m[1] : 'kp' + m[1];
    if (seen[key]) continue;
    var name = ikTxt(row.title);
    if (!name) continue;
    seen[key] = 1;
    var remarks = ikTxt(row.remarks);
    if (!remarks && row.episodes) remarks = '全' + row.episodes + '集';
    items.push({
      vod_id: IK_HOST + '/short/' + key,
      vod_name: name,
      vod_pic: ikAbs(row.cover || row.poster),
      vod_remarks: remarks,
      vod_year: ikTxt(row.year),
      type_name: '短剧'
    });
  }
  return items;
}

// —— JSON-LD 元数据 ——
function ikLdRows(page) {
  var rows = [], jr = /<script[^>]*type=["']application\/ld\+json["'][^>]*>([\s\S]*?)<\/script>/gi, jm;
  while ((jm = jr.exec(page)) !== null) {
    var data;
    try { data = JSON.parse(jm[1]); } catch (e) { continue; }
    if (Array.isArray(data)) rows = rows.concat(data);
    else if (data && typeof data === 'object') {
      if (Array.isArray(data['@graph'])) rows = rows.concat(data['@graph']);
      else rows.push(data);
    }
  }
  return rows;
}

function ikMetadata(page) {
  var rows = ikLdRows(page);
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (row && typeof row === 'object' &&
        (row['@type'] === 'Movie' || row['@type'] === 'TVSeries')) return row;
  }
  return {};
}

function ikShortMeta(page) {
  var rows = ikLdRows(page);
  for (var i = 0; i < rows.length; i++) {
    var row = rows[i];
    if (row && typeof row === 'object' && row['@type'] === 'TVSeries') {
      if (!row.description) {
        var d = page.match(/<meta[^>]+name="description"[^>]+content="([^"]*)"/);
        if (d) { row = Object.assign({}, row, { description: d[1] }); }
      }
      return row;
    }
  }
  return {};
}

// —— official 线路路径校验 ——
var IK_OFFICIAL_RE = /^official:[a-z0-9_-]{1,24}$/;
function ikOfficialPath(value, line) {
  value = String(value || '');
  if (!IK_OFFICIAL_RE.test(String(line || '')) || typeof value !== 'string') return false;
  var path = value.indexOf(IK_HOST + '/') === 0 ? value.slice(IK_HOST.length) : value;
  if (path.indexOf('/api/play?') !== 0 || !/[?&]exact=1(?:&|$)/.test(path)) return false;
  var m = path.match(/[?&]line=([^&]*)/);
  try { return !!(m && decodeURIComponent(m[1]) === line); } catch (e) { return false; }
}

// —— 选集拉取（pending 时重试，最多 3 次）——
function ikLines(vid, canonical) {
  function attempt(i) {
    return ikApi('/api/lines?title=' + vid + '&wait=1', canonical, null).then(function (r) {
      if (r.code < 200 || r.code >= 300) return {};
      var state;
      try { state = JSON.parse(r.text); } catch (e) { return {}; }
      if (!state || typeof state !== 'object') return {};
      if (!state.pending) return state;
      if (i < 2) return ikDelay(200).then(function () { return attempt(i + 1); });
      return state;
    }).catch(function () { return {}; });
  }
  return attempt(0);
}

function ikPickPic(meta, page) {
  var image = meta.image;
  var pic = '';
  if (Array.isArray(image)) pic = ikAbs(image[0] && typeof image[0] === 'object' ? image[0].url : image[0]);
  else if (image && typeof image === 'object') pic = ikAbs(image.url);
  else pic = ikAbs(image);
  if (!pic) {
    var t = page.match(/<meta[^>]+property="og:image"[^>]+content="([^"]+)"/);
    if (t) pic = ikAbs(t[1]);
  }
  return pic;
}

// ———————————— Spider 契约 ————————————

async function ikHome(filter) {
  var result = { class: IK_CLASSES };
  if (filter) result.filters = IK_FILTERS;
  return JSON.stringify(result);
}

async function ikHomeVod() {
  var r = await ikDoc('/');
  return JSON.stringify({ list: ikCards(r.text) });
}

function ikExtPick(ext, key) {
  var v = String((ext && ext[key]) || '').trim();
  if (!v || v === '全部' || v === '默认' || v === '不限' || v.toLowerCase() === 'all') return '';
  return v;
}

async function ikCategory(tid, pg, filter, extend) {
  var cid = String(tid || 'movie');
  var ok = false;
  for (var i = 0; i < IK_CLASSES.length; i++) if (IK_CLASSES[i].type_id === cid) { ok = true; break; }
  if (!ok) cid = 'movie';
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};

  // 榜单
  if (cid === 'ranking') {
    var rr = await ikDoc('/ranking');
    var ritems = ikRanking(rr.text);
    return JSON.stringify({ list: ritems, page: 1, pagecount: 1, limit: ritems.length });
  }

  // 短剧（独立接口）
  if (cid === 'short') {
    var q = { category: ikExtPick(ext, 'genre') || 'all', page: page, limit: IK_PAGE_SIZE };
    var sy = ikExtPick(ext, 'year');
    if (sy) q.year = sy;
    if (ikExtPick(ext, 'sort') === 'hot') q.sort = 'hot';
    var qs = Object.keys(q).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(q[k]); }).join('&');
    var sdata = await ikApiJson('/api/short-dramas/browse?' + qs, IK_HOST + '/short');
    if (sdata && sdata.list && sdata.list.length) {
      var sitems = ikShortCards(sdata);
      var spc = parseInt(sdata.pagecount, 10) || 0;
      var sfull = sitems.length >= IK_PAGE_SIZE;
      if (spc < page) spc = sfull ? page + 1 : page;
      return JSON.stringify({ list: sitems, page: page, pagecount: Math.max(page, spc), limit: sitems.length });
    }
    var spage = await ikDoc('/short');
    var sitems2 = ikCards(spage.text);
    return JSON.stringify({
      list: sitems2, page: page,
      pagecount: sitems2.length >= IK_PAGE_SIZE ? page + 1 : page,
      limit: sitems2.length
    });
  }

  // 影视主列表
  var q2 = { type: cid, page: page, limit: IK_PAGE_SIZE };
  var filtered = false;
  ['genre', 'area', 'lang', 'year', 'status'].forEach(function (key) {
    var v = ikExtPick(ext, key);
    if (v) { q2[key] = v; filtered = true; }
  });
  var sort = ikExtPick(ext, 'sort');
  if (sort) q2.sort = sort;
  var qs2 = Object.keys(q2).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(q2[k]); }).join('&');
  var data = await ikApiJson('/api/library/browse?' + qs2, IK_HOST + '/' + cid);
  if (data && data.list && data.list.length) {
    var items = ikLibraryCards(data);
    var full = items.length >= IK_PAGE_SIZE;
    var pc;
    if (filtered) {
      // 带筛选时后端 total/pagecount 随页码漂移（每页 +48）不可信，只看本页是否满页
      pc = full ? page + 1 : page;
    } else {
      pc = parseInt(data.pagecount, 10) || 0;
      if (pc < page) pc = full ? page + 1 : page;
    }
    return JSON.stringify({ list: items, page: page, pagecount: Math.max(page, pc), limit: items.length });
  }

  // 兜底：接口异常回退 SSR 卡片墙
  var legacy = {};
  var g = ikExtPick(ext, 'genre'), a = ikExtPick(ext, 'area'), y2 = ikExtPick(ext, 'year');
  if (g) legacy.genre = g;
  if (a) legacy.region = a;
  if (y2) legacy.year = y2;
  var lqs = Object.keys(legacy).map(function (k) { return encodeURIComponent(k) + '=' + encodeURIComponent(legacy[k]); }).join('&');
  var lpage = await ikDoc('/' + cid + (lqs ? '?' + lqs : ''));
  var litems = ikCards(lpage.text);
  return JSON.stringify({
    list: litems, page: page,
    pagecount: litems.length >= IK_PAGE_SIZE ? page + 1 : page,
    limit: litems.length
  });
}

async function ikSearch(wd, quick, pg) {
  var kw = String(wd || '').trim();
  var items = [], seen = {};

  function add(vid, name, pic, remarks, year, typeName, actor) {
    if (!vid || seen[vid]) return;
    name = ikTxt(name);
    if (!name) return;
    seen[vid] = 1;
    var row = {
      vod_id: vid, vod_name: name, vod_pic: ikAbs(pic),
      vod_remarks: ikTxt(remarks), vod_year: ikTxt(year), type_name: ikTxt(typeName)
    };
    if (actor) row.vod_actor = ikTxt(actor);
    items.push(row);
  }

  // 站点搜索建议接口（同源 JSON，带海报/年份/状态/演员）
  if (kw) {
    var data = await ikApiJson('/api/suggest?' + encodeURIComponent('q') + '=' + encodeURIComponent(kw) + '&limit=10', IK_HOST + '/');
    var rows = (data && data.items) || [];
    for (var i = 0; i < rows.length; i++) {
      var row = rows[i];
      if (!row || typeof row !== 'object') continue;
      var raw = (row.id || '') + ' ' + (row.href || '');
      var m = raw.match(/(ik\d+)/);
      var k = raw.match(/(kp\d+)/);
      if (m) {
        add(IK_HOST + '/title/' + m[1], row.title, row.poster, row.status,
          row.year, row.typeLabel, (row.actors || []).join(' '));
      } else if (k) {
        add(IK_HOST + '/short/' + k[1], row.title, row.poster, row.status,
          row.year, row.typeLabel || '短剧', (row.actors || []).join(' '));
      }
    }
  }
  if (items.length) return JSON.stringify({ list: items, page: 1, pagecount: 1, limit: items.length });

  // 兜底：搜索页 RSC initialResults + SSR 卡片
  var r = await ikDoc('/search?' + encodeURIComponent('q') + '=' + encodeURIComponent(kw) + '&page=1');
  var rrows = ikRscResults(r.text);
  for (var j = 0; j < rrows.length; j++) {
    var rr = rrows[j];
    if (!rr || typeof rr !== 'object') continue;
    var vm = String(rr.vod_id || '').match(/(ik\d+)/);
    if (!vm) continue;
    add(IK_HOST + '/title/' + vm[1], rr.vod_name, rr.vod_pic, rr.vod_remarks,
      rr.vod_year, rr.type_name, rr.vod_actor);
  }
  var cards = ikCards(r.text);
  for (var c = 0; c < cards.length; c++) {
    var card = cards[c];
    add(card.vod_id, card.vod_name, card.vod_pic, card.vod_remarks, card.vod_year, card.type_name);
  }
  return JSON.stringify({ list: items, page: 1, pagecount: 1, limit: items.length });
}

// —— 短剧详情 ——
async function ikShortDetail(sid) {
  var canonical = IK_HOST + '/short/' + sid;
  var res = await Promise.all([
    ikDoc('/short/' + sid).catch(function () { return { text: '' }; }),
    ikLines(sid, canonical)
  ]);
  var page = res[0].text || '';
  var state = res[1] || {};
  var meta = ikShortMeta(page);

  var names = [], playlists = [];
  var lines = state.lines || [];
  for (var i = 0; i < lines.length && names.length < 32; i++) {
    var line = lines[i];
    if (!line || typeof line !== 'object' || line.adIntro) continue;
    var label = ikTxt(line.sourceName || line.sourceId || '线路');
    var eps = [];
    var epsRows = line.episodes || [];
    for (var e = 0; e < epsRows.length; e++) {
      var ep = epsRows[e];
      if (!ep || typeof ep !== 'object') continue;
      var epName = ikTxt(ep.name);
      var url = String(ep.url || '');
      if (!epName || !url) continue;
      var token;
      if (url.indexOf('https://') === 0) token = { u: url, r: canonical };
      else if (url.indexOf('/api/play?') === 0) token = { p: url, r: canonical };
      else continue;
      eps.push(epName + '$' + encodeURIComponent(JSON.stringify(token)));
    }
    if (!eps.length) continue;
    var lab = label, kk = 2;
    while (names.indexOf(lab) >= 0) { lab = label + kk; kk++; }
    names.push(lab);
    playlists.push(eps.join('#'));
  }
  if (!names.length) return JSON.stringify({ list: [] });

  var title = ikTxt(meta.name);
  if (!title) { var h1 = page.match(/<h1[^>]*>([\s\S]*?)<\/h1>/); title = h1 ? ikTxt(h1[1]) : ''; }
  if (!title) {
    var tt = page.match(/<title>([\s\S]*?)<\/title>/);
    if (tt) title = ikTxt(tt[1]).split('（')[0].split('(')[0].trim();
  }
  var ym = String(meta.datePublished || '').match(/(?:19|20)\d{2}/);
  var genres = meta.genre;
  var content = ikTxt(meta.description);
  if (genres && !content) {
    content = '类型：' + (Array.isArray(genres) ? genres.join(' ') : String(genres));
  }
  return JSON.stringify({
    list: [{
      vod_id: canonical, vod_name: title || sid,
      vod_year: ym ? ym[0] : '', type_name: '短剧', vod_area: '',
      vod_pic: ikPickPic(meta, page), vod_content: content,
      vod_play_from: names.join('$$$'),
      vod_play_url: playlists.join('$$$')
    }]
  });
}

async function ikDetail(id) {
  var raw = String(id || '');
  var sm = raw.match(IK_SHORT_RE) || raw.match(/(kp\d+)/);
  if (sm) return ikShortDetail(sm[1]);
  var m = raw.match(IK_TITLE_RE) || raw.match(/(ik\d+)/);
  if (!m) return JSON.stringify({ list: [] });
  var vid = m[1];
  var canonical = IK_HOST + '/title/' + vid;
  var res = await Promise.all([
    ikDoc('/title/' + vid).catch(function () { return { text: '' }; }),
    ikLines(vid, canonical)
  ]);
  var page = res[0].text || '';
  var state = res[1] || {};
  var meta = ikMetadata(page);

  // 多季：season 名映射
  var seasonNames = {};
  var seasons = state.seasons || [];
  for (var s = 0; s < seasons.length; s++) {
    var so = seasons[s];
    if (so && typeof so === 'object' && so.number != null) {
      seasonNames[String(so.number)] = ikTxt(so.name);
    }
  }
  var multi = Object.keys(seasonNames).length > 1;

  var names = [], playlists = [];
  var lines = state.lines || [];
  for (var i = 0; i < lines.length && names.length < 64; i++) {
    var line = lines[i];
    if (!line || typeof line !== 'object') continue;
    var sid2 = String(line.sourceId || '');
    if (!IK_OFFICIAL_RE.test(sid2) || line.adIntro) continue;
    var label = ikTxt(line.sourceName || sid2);
    if (multi && line.season != null) {
      var sn = String(line.season);
      label = (seasonNames[sn] || '第' + sn + '季') + '·' + label;
    }
    var eps = [];
    var epsRows = line.episodes || [];
    for (var e = 0; e < epsRows.length; e++) {
      var ep = epsRows[e];
      if (!ep || typeof ep !== 'object') continue;
      var epName = ikTxt(ep.name);
      if (!epName || !ikOfficialPath(ep.url, sid2)) continue;
      var token = { path: ep.url, referer: canonical, line: sid2 };
      eps.push(epName + '$' + encodeURIComponent(JSON.stringify(token)));
    }
    if (!eps.length) continue;
    names.push(label);
    playlists.push(eps.join('#'));
  }

  var title = ikTxt(meta.name);
  if (!title) { var h1 = page.match(/<h1[^>]*>([\s\S]*?)<\/h1>/); title = h1 ? ikTxt(h1[1]) : ''; }
  if (!title) {
    var tt = page.match(/<title>([\s\S]*?)<\/title>/);
    if (tt) title = ikTxt(tt[1]).split(' - ')[0];
  }
  var ym = String(meta.datePublished || '').match(/(?:19|20)\d{2}/);
  if (!ym) {
    var y2 = page.match(/<title>[\s\S]*?\((\d{4})\)/);
    if (y2) ym = y2; else ym = title.match(/(?:19|20)\d{2}/);
  }
  var genres2 = meta.genre;
  var genreStr = Array.isArray(genres2) ? genres2.map(String).join(' ') : String(genres2 || '');
  var country = meta.countryOfOrigin;
  var area = '';
  if (Array.isArray(country)) {
    area = country.map(function (c) { return ikTxt(c && typeof c === 'object' ? c.name : c); }).join(' ');
  } else if (country && typeof country === 'object') {
    area = ikTxt(country.name);
  } else area = ikTxt(country);
  var vodType = /动漫|动画/.test(genreStr) ? '动漫'
    : (meta['@type'] === 'Movie' ? '电影' : '电视剧');
  return JSON.stringify({
    list: [{
      vod_id: canonical, vod_name: title || vid,
      vod_year: ym ? ym[0] : '', type_name: vodType, vod_area: area,
      vod_pic: ikPickPic(meta, page),
      vod_content: ikTxt(meta.description),
      vod_play_from: names.join('$$$'),
      vod_play_url: playlists.join('$$$')
    }]
  });
}

// —— 播放 ——
function ikPlayResult(direct, kind, header) {
  var result = { parse: 0, url: direct, header: header || {} };
  var k = String(kind || '').toLowerCase();
  var low = direct.split('?')[0].toLowerCase();
  if (k === 'mp4' || low.indexOf('.mp4', low.length - 4) >= 0) result.type = 'mp4';
  else if (k === 'hls' || k === 'm3u8' || low.indexOf('.m3u8', low.length - 5) >= 0 ||
           low.indexOf('.m3u', low.length - 4) >= 0) result.type = 'hls';
  return result;
}

async function ikPlayWithSession(path, referer, line) {
  // 每次尝试都开全新播放会话（旧 Cookie 会导致 424）
  for (var i = 0; i < 2; i++) {
    var cookie = await ikPlaySession(referer);
    if (!cookie) continue;
    var r = await ikApi(path, referer, cookie);
    if (r.code === 401 || r.code === 403 || r.code === 424) continue;
    if (r.code < 200 || r.code >= 300) continue;
    var data;
    try { data = JSON.parse(r.text); } catch (e) { continue; }
    if (!data || typeof data !== 'object' || data.error === 'unavailable') continue;
    if (line != null) {
      // 影视官方线：校验返回线路一致
      if (data.line !== line || !IK_OFFICIAL_RE.test(String(data.line || ''))) continue;
    }
    var u = String(data.url || '');
    if (u.indexOf('https://') !== 0) continue;
    return { url: u, kind: data.kind, headers: data.headers || data.header || {} };
  }
  return null;
}

async function ikPlay(flag, id, flags) {
  var s = String(id || '').trim();
  if (s.indexOf('$') >= 0) {
    var pair = s.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) s = t;
  }
  var empty = { parse: 0, url: '', header: {}, msg: '爱看官方线路暂时不可用' };
  var entry;
  try {
    var rawJson = s.indexOf('%') >= 0 ? decodeURIComponent(s) : s;
    entry = JSON.parse(rawJson);
  } catch (e) { entry = null; }
  if (!entry || typeof entry !== 'object') { empty.msg = '爱看播放入口无效'; return JSON.stringify(empty); }

  // 短剧直链（暴风/非凡/魔都等 m3u8/mp4）
  var direct = String(entry.u || '');
  if (direct) {
    var referer = String(entry.r || '');
    if (direct.indexOf('https://') !== 0 || referer.indexOf(IK_HOST + '/short/kp') !== 0) {
      empty.msg = '爱看短剧播放入口无效';
      return JSON.stringify(empty);
    }
    // 关键：媒体直链只带 UA，不带 Referer（带了 403）
    return JSON.stringify(ikPlayResult(direct, '', { 'User-Agent': IK_UA }));
  }

  // 短剧站内 /api/play?...（bytevod 等，同样要 play-session）
  var shortPath = String(entry.p || '');
  if (shortPath) {
    var referer2 = String(entry.r || '');
    if (shortPath.indexOf('/api/play?') !== 0 || referer2.indexOf(IK_HOST + '/short/kp') !== 0) {
      empty.msg = '爱看短剧播放入口无效';
      return JSON.stringify(empty);
    }
    var got = await ikPlayWithSession(shortPath, referer2, null);
    if (got) {
      var res2 = ikPlayResult(got.url, got.kind, {});   // 直链同样不带 Referer
      return JSON.stringify(res2);
    }
    empty.msg = '爱看短剧线路暂时不可用';
    return JSON.stringify(empty);
  }

  // 影视 official:* 官方线路
  var path = String(entry.path || '');
  var line = String(entry.line || '');
  var referer3 = String(entry.referer || '');
  if (!ikOfficialPath(path, line) || referer3.indexOf(IK_HOST + '/title/ik') !== 0) {
    empty.msg = '爱看官方播放入口无效';
    return JSON.stringify(empty);
  }
  var got2 = await ikPlayWithSession(path, referer3, line);
  if (got2) return JSON.stringify(ikPlayResult(got2.url, got2.kind, got2.headers || {}));
  return JSON.stringify(empty);
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: ikHome,
  homeVod: ikHomeVod,
  category: ikCategory,
  detail: ikDetail,
  search: ikSearch,
  play: ikPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
