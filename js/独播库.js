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

// CupO-X（CatVodOpen 猫源）蜘蛛：独播库（移植自本地 py/[高清]独播库.py）
// 站点：https://www.dbku.tv/  苹果CMS myui 模板，播放页 player_data，encrypt=2
// 路由：/vodshow/{12段}.html（段位 0=分类 1=地区 2=排序 3=剧情 4=语言 5=字母 8=页码 11=年份）
var DK_HOST = 'https://www.dbku.tv';
var DK_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';
var DK_HEADERS = { 'User-Agent': DK_UA, 'Referer': DK_HOST + '/', 'Accept-Language': 'zh-CN,zh;q=0.9' };
var DK_CATEGORIES = [
  ['1', '电影'], ['2', '连续剧'], ['3', '综艺'], ['4', '动漫'],
  ['13', '陆剧'], ['14', '台泰剧'], ['15', '日韩剧'], ['21', '短剧']
];
// 站点静默忽略的值（下发就是死选项，直接剔除）
var DK_DEAD = { '排序|时间': 1, '年份|2021': 1 };
var DK_PAGE_SEG = 8;
var DK_PER_PAGE = 48;
var DK_FLT_CACHE = null;
var DK_FLT_TS = 0;

function dkGet(u, timeout) {
  return __req(u, { headers: DK_HEADERS, timeout: timeout || 15 }).then(function (res) {
    return String((res && res.content) || '');
  }).catch(function () { return ''; });
}

function dkFix(u) {
  u = String(u || '');
  if (!u) return '';
  if (u.indexOf('//') === 0) return 'https:' + u;
  if (u.indexOf('http') === 0) return u;
  return DK_HOST + '/' + u.replace(/^\/+/, '');
}

function dkWrap(url, segStr) {
  return DK_HOST + '/vodshow/' + segStr + '.html';
}

function dkUrl(tid, pg, ext) {
  var s = ['', '', '', '', '', '', '', '', '', '', '', ''];
  s[0] = String(tid || '');
  s[DK_PAGE_SEG] = String(pg || 1);
  if (ext) {
    var segMap = { area: 1, by: 2, class: 3, lang: 4, letter: 5, year: 11 };
    for (var k in segMap) {
      var v = ext[k];
      if (v) s[segMap[k]] = encodeURIComponent(String(v));
    }
  }
  return dkWrap(tid, s.join('-'));
}

function dkSeg(u) {
  var m = String(u || '').match(/\/vodshow\/([^/?"]*)\.html/);
  if (!m) return null;
  var s = m[1].split('-');
  if (s.length < 12) return null;
  for (var i = 0; i < s.length; i++) s[i] = decodeURIComponent(s[i]);
  return s.slice(0, 12);
}

function dkPagecount(html, pg, n) {
  var mx = 0, m;
  var re = /href="([^"]*\/vodshow\/[^"]+\.html)"/g;
  while ((m = re.exec(String(html || ''))) !== null) {
    var seg = dkSeg(m[1]);
    if (seg && /^\d+$/.test(seg[DK_PAGE_SEG])) mx = Math.max(mx, Number(seg[DK_PAGE_SEG]));
  }
  if (mx) return mx;
  return n < DK_PER_PAGE ? pg : pg + 1;
}

// myui 卡片：a[href=/voddetail/{id}.html]，封面在 <a> 自己的 data-original（懒加载）
function dkParseList(html) {
  var vods = {}, seen = {}, order = [];
  var re = /<a\s[^>]*href="(\/voddetail\/(\d+)\.html)"[^>]*>([\s\S]*?)<\/a>/gi;
  var m;
  while ((m = re.exec(String(html || ''))) !== null) {
    var tag = m[0], vid = m[2], blk = m[3];
    if (seen[vid]) continue;
    seen[vid] = 1;
    var name = '';
    var tm = tag.match(/\stitle="([^"]{1,60})"/);
    if (tm && tm[1].trim()) name = tm[1].trim();
    if (!name) {
      tm = blk.match(/class="[^"]*(?:^|\s)title[^"]*"[^>]*>\s*([^<]{1,60})/);
      if (tm) name = tm[1].trim();
    }
    if (!name) {
      tm = blk.match(/alt="([^"]{1,60})"/);
      if (tm) name = tm[1].trim();
    }
    if (!name) continue;
    var pic = '';
    var head = tag.match(/^<a\s[^>]*>/);
    if (head) {
      var hm = head[0].match(/(?:data-original|data-src|data-echo|data-lazy-src|src)="([^"]+)"/);
      if (hm && !/(loading\.png|load\.gif|placeholder|nopic|logo)/i.test(hm[1])) pic = hm[1];
    }
    if (!pic) {
      var imRe = /<img[^>]+(?:data-original|data-src|src)="([^"]+)"/g, im;
      while ((im = imRe.exec(blk)) !== null) {
        if (/(loading\.png|load\.gif|placeholder|nopic)/i.test(im[1])) continue;
        pic = im[1];
        break;
      }
    }
    var remark = '';
    var rm = blk.match(/class="[^"]*(?:pic-tag|pic-text|remarks|subtitle|note)[^"]*"[^>]*>\s*([^<]{1,40})/);
    if (rm) remark = rm[1].replace(/\s+/g, ' ').trim();
    if (!remark) {
      var txt = blk.replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
      remark = txt.replace(name, '').trim().slice(0, 26);
    }
    order.push({ vod_id: vid, vod_name: name, vod_pic: dkFix(pic), vod_remarks: remark });
  }
  return order;
}

async function dkFilters() {
  if (DK_FLT_CACHE && (Date.now() - DK_FLT_TS) < 600000) return DK_FLT_CACHE;
  var SEG = { area: 1, by: 2, class: 3, lang: 4, letter: 5, year: 11 };
  var SEG_KEY = { 1: 'area', 2: 'by', 3: 'class', 4: 'lang', 5: 'letter', 11: 'year' };
  var SEG_NAME = { area: '地区', by: '排序', class: '剧情', lang: '语言', letter: '字母', year: '年份' };
  var box = {};
  await Promise.all(DK_CATEGORIES.map(function (c) {
    return dkGet(DK_HOST + '/vodtype/' + c[0] + '.html').then(function (html) {
      if (!html) return;
      var groups = [];
      var ulRe = /<ul class="myui-screen__list[^"]*"[^>]*>([\s\S]*?)<\/ul>/g, um;
      while ((um = ulRe.exec(html)) !== null) {
        var blk = um[1];
        var gm = blk.match(/<li>\s*<a[^>]*class="[^"]*text-muted[^"]*"[^>]*>([^<]*)<\/a>/);
        var gname = gm ? gm[1].trim() : '';
        var vals = [], key = '';
        var aRe = /<li>\s*<a[^>]*href="([^"]*)"[^>]*>([^<]*)<\/a>/g, am;
        while ((am = aRe.exec(blk)) !== null) {
          var n = am[2].trim();
          var seg = dkSeg(am[1]);
          if (!seg || !n || n === '全部') continue;
          var hit = [];
          for (var i = 1; i < seg.length; i++) if (seg[i]) hit.push(i);
          if (hit.length !== 1) continue;
          var idx = hit[0];
          key = SEG_KEY[idx] || key;
          if (!key || idx !== SEG[key]) continue;
          if (DK_DEAD[key + '|' + n]) continue;
          vals.push({ n: n, v: n });
        }
        if (key && vals.length) {
          groups.push({ key: key, name: gname || SEG_NAME[key] || key, value: [{ n: '全部', v: '' }].concat(vals) });
        }
      }
      if (groups.length) box[c[0]] = groups;
    }).catch(function () { });
  }));
  if (Object.keys(box).length) {
    DK_FLT_CACHE = box;
    DK_FLT_TS = Date.now();
  }
  return DK_FLT_CACHE || {};
}

async function dkHome(filter) {
  var result = { class: DK_CATEGORIES.map(function (c) { return { type_id: c[0], type_name: c[1] }; }) };
  if (filter) {
    try { result.filters = await dkFilters(); } catch (e) { /* ignore */ }
  }
  return JSON.stringify(result);
}

async function dkHomeVod() {
  var html = await dkGet(DK_HOST + '/');
  return JSON.stringify({ list: dkParseList(html) });
}

async function dkCategory(tid, pg, filter, extend) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  if (page < 1) page = 1;
  var ext = (extend && typeof extend === 'object') ? extend : null;
  var html = await dkGet(dkUrl(tid, page, ext));
  var vods = dkParseList(html);
  if (!vods.length) return JSON.stringify({ list: [], page: page });
  var pc = dkPagecount(html, page, vods.length);
  return JSON.stringify({ list: vods, page: page, pagecount: pc, limit: DK_PER_PAGE, total: DK_PER_PAGE * pc });
}

function dkMeta(html, labels) {
  for (var i = 0; i < labels.length; i++) {
    var re = new RegExp(labels[i] + '[:：]\\s*(?:<[^>]+>)*\\s*([^<]{1,80})');
    var m = html.match(re);
    if (m && m[1].trim()) return m[1].trim().replace(/[，,、 ]+$/, '');
  }
  return '';
}

function dkDesc(html) {
  var m = html.match(/<span[^>]*class="[^"]*\bsketch\b[^"]*"[^>]*>([\s\S]*?)<\/span>/);
  if (!m) m = html.match(/class="[^"]*(?:sketch|desc|intro|blurb)[^"]*"[^>]*>([\s\S]*?)<\/(?:div|p|span)>/);
  if (!m) return '';
  var txt = m[1].replace(/<[^>]+>/g, ' ').replace(/\s+/g, ' ').trim();
  if (txt.length > 40) txt = txt.replace(/^.*?(?:简介|剧情)[:：]\s*/, '').trim();
  return txt.slice(0, 300);
}

async function dkDetail(id) {
  var vid = String(id || '').trim();
  if (vid.indexOf('$') >= 0) vid = vid.split('$').pop();
  if (/^\d+-/.test(vid)) vid = vid.split('-')[0];
  var html = await dkGet(DK_HOST + '/voddetail/' + vid + '.html');
  if (!html) return JSON.stringify({ list: [] });
  var name = '';
  var t = html.match(/<h1[^>]*class="[^"]*title[^"]*"[^>]*>([\s\S]*?)<\/h1>/) || html.match(/<h1[^>]*>([\s\S]*?)<\/h1>/);
  if (t) {
    var seg = t[1].replace(/<span[^>]*>[\s\S]*?<\/span>/g, '');
    name = seg.replace(/<[^>]+>/g, '').trim();
  }
  if (!name) name = dkMeta(html, ['片名', '名称']);
  var pic = '';
  var imRe = /<img[^>]+data-original="([^"]+)"/g, im;
  while ((im = imRe.exec(html)) !== null) {
    if (/(loading\.png|load\.gif|placeholder)/i.test(im[1])) continue;
    pic = im[1];
    break;
  }
  var fromMap = {};
  var tabRe = /<a[^>]+href="#playlist(\d+)"[^>]*>([^<]{1,20})<\/a>/g, tm2;
  while ((tm2 = tabRe.exec(html)) !== null) fromMap[tm2[1]] = tm2[2].trim();
  var fromList = [], urlList = [];
  // 注意：JS 正则没有 Python 的 \Z（JS 里 \Z 是字面量 Z），末尾断言用 $
  var plRe = /id="playlist(\d+)"([\s\S]*?)(?=id="playlist\d+"|$)/g, pm;
  while ((pm = plRe.exec(html)) !== null) {
    var sid = pm[1], blk = pm[2];
    var eps = [], epRe = /href="\/vodplay\/\d+-\d+-(\d+)\.html"[^>]*>\s*([^<]{1,30})\s*<\/a>/g, em;
    while ((em = epRe.exec(blk)) !== null) {
      var epName = em[2].replace(/[$#]/g, ' ').trim();
      eps.push(epName + '$' + vid + '-' + sid + '-' + em[1]);
    }
    if (!eps.length) continue;
    urlList.push(eps.join('#'));
    fromList.push(fromMap[sid] || '独播源');
  }
  if (!urlList.length) return JSON.stringify({ list: [] });
  return JSON.stringify({
    list: [{
      vod_id: vid, vod_name: name, vod_pic: dkFix(pic),
      type_name: dkMeta(html, ['类型', '分类', '影片类型']),
      vod_year: dkMeta(html, ['年份', '年代', '上映']),
      vod_area: dkMeta(html, ['地区', '国家', '产地']),
      vod_remarks: dkMeta(html, ['更新', '状态', '备注', '连载']),
      vod_actor: dkMeta(html, ['主演', '演员']),
      vod_director: dkMeta(html, ['导演']),
      vod_content: dkDesc(html),
      vod_play_from: fromList.join('$$$'),
      vod_play_url: urlList.join('$$$')
    }]
  });
}

async function dkSearch(wd, quick, pg) {
  var page = (String(pg || '').match(/^\d+$/) ? Number(pg) : 1) || 1;
  var url = DK_HOST + '/vodsearch/-------------.html?wd=' + encodeURIComponent(String(wd || ''));
  if (page > 1) url += '&page=' + page;
  var html = await dkGet(url);
  return JSON.stringify({ list: dkParseList(html), page: page });
}

// 苹果CMS 播放地址解码：encrypt=2 base64（可能再套一层 urlencode），多路径取 http 开头者
function dkDecode(u, enc) {
  u = String(u || '');
  if (!u) return '';
  var mode = 0;
  try { mode = Number(enc || 0) || 0; } catch (e) { mode = 0; }
  if (mode === 0) return u;
  function b64(s) {
    try { return atob(s + '='.repeat((4 - s.length % 4) % 4)); } catch (e) { return ''; }
  }
  function unq(s) {
    try { return decodeURIComponent(s); } catch (e) { return ''; }
  }
  var cands = [];
  function add(s) { if (s && cands.indexOf(s) < 0) cands.push(s); }
  if (mode === 1) {
    add(unq(u));
  } else if (mode === 2) {
    var d = b64(u);
    add(unq(d));
    add(d);
  } else if (mode === 3) {
    var t2 = u.length > 16 ? u.slice(8) : u;
    var d3 = b64(t2);
    add(d3.length > 16 ? d3.slice(8, -8) : d3);
  }
  var pres = [u, unq(u)];
  for (var i = 0; i < pres.length; i++) {
    var raws = [pres[i], b64(pres[i])];
    for (var j = 0; j < raws.length; j++) {
      if (!raws[j]) continue;
      add(unq(raws[j]));
      add(raws[j]);
    }
  }
  add(unq(b64(unq(u))));
  add(u);
  for (var k = 0; k < cands.length; k++) {
    if (cands[k].indexOf('http') === 0) return cands[k];
  }
  return u;
}

async function dkPlay(flag, id, flags) {
  var s = String(id || '').trim();
  // 部分壳会把整条 "集名$token" 传进来；仅当 "$" 前是纯集名（无 URL 特征字符）时才剥
  if (s.indexOf('$') >= 0) {
    var pair = s.split('$');
    var h = pair.slice(0, -1).join('$'), t = pair[pair.length - 1];
    if (h && h.length <= 40 && !/[:\/?&=]/.test(h)) s = t;
  }
  var url = DK_HOST + '/vodplay/' + s + '.html';
  var result = { parse: 0, playUrl: '', url: url, header: DK_HEADERS };
  try {
    var html = await dkGet(url);
    var m = html.match(/var\s+(?:player_data|player_aaaa|mac_url)\s*=\s*(\{[\s\S]*?\})\s*<\/script>/) ||
            html.match(/var\s+(?:player_data|player_aaaa)\s*=\s*(\{[\s\S]*?\});/);
    if (m) {
      var data = null;
      try { data = JSON.parse(m[1]); } catch (e) { data = null; }
      if (data) {
        var play = dkDecode(String(data.url || ''), data.encrypt);
        if (play) {
          if (/\.(m3u8|mp4|flv)(\?|$)/i.test(play)) {
            result.parse = 0;
            result.url = play;
          } else {
            result.parse = 1;
            result.url = play;
          }
        }
      }
    }
  } catch (e) { /* fallthrough */ }
  return JSON.stringify(result);
}

__ESM_SPIDER__ = {
  init: function (ext) { },
  home: dkHome,
  homeVod: dkHomeVod,
  category: dkCategory,
  detail: dkDetail,
  search: dkSearch,
  play: dkPlay
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
