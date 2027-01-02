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

// CupO-X（CatVodOpen 猫源）蜘蛛：农民影视（移植自本地 py/[高清]农民影视.py）
// 站点自称「旺旺影视」，只有 https://vip.wwgz.cn:5200 可达（www./m./裸域均不通）
// 模板：手机站 wap3，服务端渲染，全正则解析。
// 播放页内联 mac_url='第01集$https://...m3u8#...$$$另一线路...'，一次拿全线路全集直链。
// 搜索：站点已关闭搜索（vod_search.html 缺失）→ 回退「最近更新扫描」按片名过滤。
var NM_HOST = 'https://vip.wwgz.cn:5200';
var NM_UA = 'Mozilla/5.0 (Linux; Android 10; LYA-AL00; HMSCore 6.4.0.312; GMSCore 20.15.16) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/83.0.4103.106 HuaweiBrowser/11.0.4.300 Mobile Safari/537.36';
var NM_HEADERS = {
  'User-Agent': NM_UA,
  'Referer': NM_HOST + '/',
  'Accept': 'text/html,application/xhtml+xml',
  'Accept-Language': 'zh-CN,zh;q=0.9'
};
var NM_CATE_SUB = {
  '1': [['动作片', '5'], ['喜剧片', '6'], ['爱情片', '7'], ['科幻片', '8'], ['恐怖片', '9'],
        ['剧情片', '10'], ['战争片', '11'], ['惊悚片', '16'], ['奇幻片', '17']],
  '2': [['国产剧', '12'], ['港台剧', '13'], ['日韩剧', '14'], ['欧美剧', '15']]
};
var NM_AREAS = ['大陆', '香港', '台湾', '美国', '韩国', '日本', '泰国',
  '新加坡', '马来西亚', '印度', '英国', '法国', '加拿大'];
var NM_CLASSES = [
  { type_name: '电影', type_id: '1' },
  { type_name: '电视剧', type_id: '2' },
  { type_name: '综艺', type_id: '3' },
  { type_name: '动漫', type_id: '4' },
  { type_name: '短剧', type_id: '26' }
];
var NM_PIC_MAIN = 'https://img.lzipic.com';
var NM_PIC_DEAD_RE = /^https?:\/\/(?:iimg|mg|pic)\.lzipic\.com/;
var NM_SCAN_PAGES = 6;   // 搜索回退扫描：每分类最近 6 页（py 版 12 页，JS 收敛减载）

function nmTxt(s) {
  if (!s) return '';
  try { s = String(s).replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&nbsp;/g, ' '); } catch (e) { /* ignore */ }
  s = String(s).replace(/<[^>]+>/g, ' ');
  s = s.replace(/\xa0/g, ' ').replace(/\u3000/g, ' ');
  return s.replace(/\s+/g, ' ').trim();
}

function nmGet(u, timeout, retry) {
  var tries = (retry == null ? 1 : retry) + 1;
  function attempt(i) {
    return __req(u, { headers: NM_HEADERS, timeout: timeout || 12 }).then(function (res) {
      var t = String((res && res.content) || '');
      if ((res && res.code === 200) && t) return t;
      if (t && (res && res.code === 0)) return t;   // 某些宿主 code 缺省
      if (i + 1 < tries) return attempt(i + 1);
      return '';
    }).catch(function () {
      if (i + 1 < tries) return attempt(i + 1);
      return '';
    });
  }
  return attempt(0);
}

function nmGrp(key, name, pairs) {
  var vals = [{ n: '全部', v: '' }];
  for (var i = 0; i < pairs.length; i++) vals.push({ n: pairs[i][0], v: pairs[i][1] });
  return { key: key, name: name, value: vals };
}

var NM_FILTERS = (function () {
  var years = [];
  for (var y = 2026; y > 2009; y--) years.push([String(y), String(y)]);
  var areas = NM_AREAS.map(function (a) { return [a, a]; });
  var sorts = [['人气', 'hits'], ['评分', 'score']];
  var f = {};
  var tids = ['1', '2', '3', '4', '26'];
  for (var i = 0; i < tids.length; i++) {
    f[tids[i]] = [nmGrp('year', '年份', years), nmGrp('area', '地区', areas), nmGrp('by', '排序', sorts)];
  }
  for (var tid in NM_CATE_SUB) {
    if (f[tid]) f[tid] = [nmGrp('cateId', '类型', NM_CATE_SUB[tid])].concat(f[tid]);
  }
  return f;
})();

function nmNormPic(pic) {
  pic = String(pic || '').trim();
  if (!pic) return '';
  if (pic.indexOf('//') === 0) pic = 'https:' + pic;
  else if (pic.indexOf('/') === 0) pic = NM_HOST + pic;
  if (NM_PIC_DEAD_RE.test(pic)) pic = pic.replace(NM_PIC_DEAD_RE, NM_PIC_MAIN);
  return pic;
}

// 卡片：/vod-detail-id-{id}.html，封面 data-echo/data-src，备注 sBottom
function nmParseItems(html) {
  html = String(html || '');
  var videos = [], seen = {};
  var re = /<a\s+href="\/vod-detail-id-(\d+)\.html"([^>]*)>([\s\S]*?)<\/a>/g;
  var m;
  while ((m = re.exec(html)) !== null) {
    var vid = m[1], attrs = m[2], inner = m[3];
    if (seen[vid]) continue;
    // 只接受带封面/标题的卡片节点，过滤正文里偶然出现的链接
    if (inner.indexOf('vod-pic') < 0 && inner.indexOf('sBottom') < 0 &&
        inner.indexOf('sTit') < 0 && attrs.indexOf('title=') < 0) continue;
    var name = '';
    var tm = attrs.match(/title="([^"]*)"/);
    if (tm) name = nmTxt(tm[1]);
    if (!name) {
      var nm = inner.match(/<span[^>]*class="[^"]*sTit[^"]*"[^>]*>([\s\S]*?)<\/span>/);
      if (nm) name = nmTxt(nm[1]);
    }
    if (!name) {
      var nm2 = inner.match(/<img[^>]+alt="([^"]*)"/);
      if (nm2) name = nmTxt(nm2[1]);
    }
    if (!name) continue;
    var pic = '';
    var pats = [/data-echo="([^"]+)"/, /data-src="([^"]+)"/, /<img[^>]+src="([^"]+)"/];
    for (var i = 0; i < pats.length; i++) {
      var pm = inner.match(pats[i]);
      if (pm && pm[1].trim() && pm[1].trim().indexOf('data:') !== 0) { pic = pm[1].trim(); break; }
    }
    var remark = '';
    var sb = inner.match(/<span[^>]*class="[^"]*sBottom[^"]*"[^>]*>([\s\S]*?)<\/span>/);
    if (sb) remark = nmTxt(sb[1].replace(/<em>[\s\S]*?<\/em>/g, ''));
    if (!remark) {
      var ci = inner.match(/<span[^>]*class="[^"]*(?:covericon|sStyle)[^"]*"[^>]*>([\s\S]*?)<\/span>/);
      if (ci) remark = nmTxt(ci[1]);
    }
    remark = remark.replace(/^状态[:：]\s*/, '').trim();
    seen[vid] = 1;
    videos.push({ vod_id: vid, vod_name: name, vod_pic: nmNormPic(pic), vod_remarks: remark });
  }
  return videos;
}

function nmPageInfo(html, page) {
  html = String(html || '');
  var m = html.match(/当前\s*:\s*\d+\s*\/\s*(\d+)\s*页/);
  if (m) return Math.max(1, Number(m[1]) || 1);
  var tm = html.match(/共\s*(\d+)\s*条数据/);
  if (tm) return Math.max(1, Math.ceil((Number(tm[1]) || 0) / 30));
  return page;
}

function nmListUrl(cate, page, by, year, area) {
  return NM_HOST + '/vod-list-id-' + cate + '-pg-' + page + '-order--by-' + (by || '') +
    '-class-0-year-' + (year || '') + '-letter--area-' + encodeURIComponent(area || '') + '-lang-.html';
}

async function nmHome(filter) {
  var result = { class: NM_CLASSES.map(function (c) { return { type_name: c.type_name, type_id: c.type_id }; }) };
  if (filter) result.filters = NM_FILTERS;
  var html = await nmGet(NM_HOST);
  result.list = nmParseItems(html);
  return JSON.stringify(result);
}

async function nmHomeVod() {
  var html = await nmGet(NM_HOST);
  return JSON.stringify({ list: nmParseItems(html) });
}

async function nmCategory(tid, pg, filter, extend) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : {};
  function cl(v) {
    var s = String(v == null ? '' : v).trim();
    if (!s) return '';
    var low = s.toLowerCase();
    if (low === 'all' || low === '0' || low === 'null' || low === 'undefined') return '';
    return s;
  }
  var cate = cl(ext.cateId) || String(tid || '');
  var by = cl(ext.by), year = cl(ext.year), area = cl(ext.area);
  var html = await nmGet(nmListUrl(cate, page, by, year, area));
  var videos = nmParseItems(html);
  var pc = nmPageInfo(html, page);
  if (!videos.length && page > 1) pc = Math.max(1, page - 1);
  return JSON.stringify({
    list: videos, page: page, pagecount: pc,
    limit: videos.length || 30, total: pc * 30
  });
}

function nmMeta(html) {
  var meta = {};
  var re = /<div[^>]*class="desc_item"[^>]*>([\s\S]*?)<\/div>/g, dm;
  while ((dm = re.exec(html)) !== null) {
    var blk = dm[1];
    var lm = blk.match(/<span[^>]*>([\s\S]*?)<\/span>/);
    if (!lm) continue;
    var key = nmTxt(lm[1]).replace(/[:：]/g, '').trim();
    var val = nmTxt(blk.slice(lm.index + lm[0].length)).replace(/^[:：]\s*/, '').trim();
    if (key) meta[key] = val;
  }
  return meta;
}

async function nmDetail(id) {
  var sid = String(id || '').trim();
  if (sid.indexOf('$') >= 0) sid = sid.split('$').pop();
  var vm = sid.match(/\/vod-detail-id-(\d+)/) || sid.match(/(\d+)/);
  var vid = vm ? vm[1] : sid;
  var html = await nmGet(NM_HOST + '/vod-detail-id-' + vid + '.html');
  if (!html) return JSON.stringify({ list: [] });
  var name = '';
  var nm = html.match(/<h1[^>]*class="title"[^>]*>\s*<a[^>]*>([\s\S]*?)<\/a>/) ||
           html.match(/<h1[^>]*class="title"[^>]*>([\s\S]*?)<\/h1>/);
  if (nm) name = nmTxt(nm[1]);
  if (!name) {
    var tm = html.match(/<title>([\s\S]*?)<\/title>/);
    if (tm) {
      var t = nmTxt(tm[1]);
      var mm = t.match(/《(.+?)》/);
      name = mm ? mm[1] : t.split('-')[0].trim();
    }
  }
  var pic = '';
  var pm = html.match(/<section[^>]*class="page-hd"[^>]*>[\s\S]*?<img[^>]+src="([^"]+)"/) ||
           html.match(/<img[^>]+src="([^"]+)"/);
  if (pm) pic = nmNormPic(pm[1]);
  var meta = nmMeta(html);
  var content = '';
  var cm = html.match(/<article[^>]*class="detail-con"[^>]*>([\s\S]*?)<\/article>/);
  if (cm) {
    var p2 = cm[1].match(/<p[^>]*>([\s\S]*?)<\/p>/);
    content = nmTxt(p2 ? p2[1] : cm[1]).replace(/^简\s*介\s*[:：]\s*/, '').trim();
  }
  var year = meta['年代'] || meta['年份'] || '';
  if (!year) {
    var ym = html.match(/年代\s*[:：]\s*<em[^>]*>(\d{4})<\/em>/);
    if (ym) year = ym[1];
  }
  var typeName = '';
  var tm2 = html.match(/<h1[^>]*class="type-title"[^>]*>([\s\S]*?)<\/h1>/);
  if (tm2) typeName = nmTxt(tm2[1]);

  // 线路与集数（#leftTabBox）：.hd li 线路名 + numList 块（集数倒序需反转）
  var idx = html.indexOf('id="leftTabBox"');
  var seg = idx >= 0 ? html.slice(idx, idx + 12000) : '';
  var froms = [], urls = [];
  var names = [];
  var hd = seg.match(/<div[^>]*class="hd"[^>]*>([\s\S]*?)<\/div>/);
  if (hd) {
    var liRe = /<li[^>]*>([\s\S]*?)<\/li>/g, lm2;
    while ((lm2 = liRe.exec(hd[1])) !== null) {
      var n = nmTxt(lm2[1]);
      if (n) names.push(n);
    }
  }
  var blocks = [], blRe = /<div[^>]*class="[^"]*numList[^"]*"[^>]*>([\s\S]*?)<\/div>/g, blm;
  while ((blm = blRe.exec(seg)) !== null) blocks.push(blm[1]);
  if (!blocks.length && seg) {
    var bd = seg.match(/<div[^>]*class="bd"[^>]*>([\s\S]*)/);
    if (bd) blocks = [bd[1]];
  }
  for (var i = 0; i < blocks.length; i++) {
    var eps = [];
    var aRe = /<a[^>]+href="\/vod-play-id-(\d+)-src-(\d+)-num-(\d+)\.html"[^>]*>([\s\S]*?)<\/a>/g, am;
    while ((am = aRe.exec(blocks[i])) !== null) {
      var label = nmTxt(am[4]) || ('第' + am[3] + '集');
      label = label.replace(/[$#]/g, ' ');
      eps.push(label + '$' + am[1] + '-' + am[2] + '-' + am[3]);
    }
    if (!eps.length) continue;
    eps.reverse();   // 页面集数倒序（最新在前），反转为正序
    froms.push(i < names.length ? names[i] : ('线路' + (i + 1)));
    urls.push(eps.join('#'));
  }
  if (!froms.length) return JSON.stringify({ list: [] });
  return JSON.stringify({
    list: [{
      vod_id: vid, vod_name: name, vod_pic: pic,
      type_name: typeName, vod_year: year,
      vod_area: meta['地区'] || '', vod_remarks: meta['状态'] || '',
      vod_actor: meta['主演'] || '', vod_director: meta['导演'] || '',
      vod_content: content,
      vod_play_from: froms.join('$$$'),
      vod_play_url: urls.join('$$$')
    }]
  });
}

// 搜索回退：并发扫描各主分类最近更新页，按片名子串过滤
async function nmScanSearch(kw) {
  kw = String(kw || '').trim().toLowerCase();
  if (!kw) return [];
  var urls = [];
  var cats = NM_CLASSES.map(function (c) { return c.type_id; });
  for (var i = 0; i < cats.length; i++) {
    for (var p = 1; p <= NM_SCAN_PAGES; p++) {
      urls.push(nmListUrl(cats[i], p, 'time', '0', ''));
    }
  }
  var found = [], seen = {};
  await Promise.all(urls.map(function (u) {
    return nmGet(u, 10, 0).then(function (html) {
      var items = nmParseItems(html);
      for (var j = 0; j < items.length; j++) {
        var it = items[j];
        if (seen[it.vod_id]) continue;
        if ((it.vod_name || '').toLowerCase().indexOf(kw) >= 0) {
          seen[it.vod_id] = 1;
          found.push(it);
        }
      }
    }).catch(function () { });
  }));
  found.sort(function (a, b) {
    return ((a.vod_name || '').toLowerCase() === kw ? 0 : 1) - ((b.vod_name || '').toLowerCase() === kw ? 0 : 1);
  });
  return found.slice(0, 30);
}

async function nmSearch(wd, quick, pg) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  var videos = [];
  if (page <= 1) {
    var html = await nmGet(NM_HOST + '/index.php?m=vod-search&wd=' + encodeURIComponent(String(wd || '')), 10, 0);
    videos = nmParseItems(html);
    if (!videos.length) videos = await nmScanSearch(wd);   // 站点搜索模板缺失 → 本地扫描
  }
  return JSON.stringify({ list: videos, page: page, pagecount: 1, limit: videos.length || 20, total: videos.length });
}

// mac_url 只按 vid 缓存（与 src/num 无关）
var NM_PLAY_CACHE = {};

async function nmPlay(flag, id, flags) {
  var s = String(id || '').trim();
  // 部分壳把整条 "集名$token" 传进来，仅当 "$" 前是纯集名时才剥
  if (s.indexOf('$') >= 0) {
    var pair = s.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) s = t;
  }
  var result = { parse: 0, playUrl: '', url: '', header: NM_HEADERS };
  var m = s.match(/(\d+)[-_@]+(\d+)[-_@]+(\d+)/);
  if (!m) {
    result.parse = 1;
    result.url = s;
    return JSON.stringify(result);
  }
  var vid = m[1], src = Number(m[2]), num = Number(m[3]);
  var mac = NM_PLAY_CACHE[vid];
  if (mac == null) {
    var html = await nmGet(NM_HOST + '/vod-play-id-' + vid + '-src-1-num-1.html');
    var mm = String(html).match(/mac_url\s*=\s*'([^']*)'/);
    if (!mm) {
      result.parse = 1;
      result.url = NM_HOST + '/vod-play-id-' + vid + '-src-' + (src || 1) + '-num-' + (num || 1) + '.html';
      return JSON.stringify(result);
    }
    mac = mm[1];
    NM_PLAY_CACHE[vid] = mac;
    var keys = Object.keys(NM_PLAY_CACHE);
    if (keys.length > 60) NM_PLAY_CACHE = {};
  }
  var lines = mac.split('$$$').filter(function (x) { return String(x).trim(); });
  if (!lines.length) {
    result.parse = 1;
    result.url = NM_HOST + '/vod-play-id-' + vid + '-src-' + src + '-num-' + num + '.html';
    return JSON.stringify(result);
  }
  var line = (src > 0 && src <= lines.length) ? lines[src - 1] : lines[0];
  var eps = line.split('#').filter(function (x) { return String(x).trim(); });
  var ep = (num > 0 && num <= eps.length) ? eps[num - 1] : (eps[0] || '');
  var i = ep.indexOf('http');
  if (i < 0) {
    result.parse = 1;
    result.url = NM_HOST + '/vod-play-id-' + vid + '-src-' + src + '-num-' + num + '.html';
    return JSON.stringify(result);
  }
  result.url = ep.slice(i).trim();
  return JSON.stringify(result);
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: nmHome,
  homeVod: nmHomeVod,
  category: nmCategory,
  detail: nmDetail,
  search: nmSearch,
  play: nmPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
