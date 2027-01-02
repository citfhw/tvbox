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

// CupO-X（CatVodOpen 猫源）：金牌 lwdys.com（Next.js + mw-movie API）
// 由 py/[高清]金牌.py 转换：sign = sha1(md5('key=..&t=ms'))，分类页从 Next.js
// self.__next_f 载荷里按括号配对提取 list 数组（含一层 JSON 转义还原）。
// ★ CupO-X 只把 by/class/area/year 四个键传进 extend，py 版的 type/lang 两组
//   筛选无法下发，故省略（站点 URL 方案无排序维度，py 版 by 组本就是死项未下发）。
(function () {
  'use strict';

  var HOME = 'https://www.lwdys.com';
  var UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';
  var KEY = 'cb808529bae6b6be45ecfab29a4889bc';
  var PAGE_SIZE = 48;   // 分类页每页条数（实测）

  var TYPES = [['1', '电影'], ['2', '电视剧'], ['3', '综艺'], ['4', '动漫']];

  // 筛选值与 py 版一致：直接拼进 /vod/show/id/{t}{class}{area}{year}/page/{pg}
  // （值自带前导斜杠；type/lang 维度 CupO-X 不传，省略）
  var FILTERS = {
    '1': [
      { key: 'class', name: '类型', value: [
        { n: '全部', v: '' }, { n: '喜剧', v: '/class/喜剧' }, { n: '动作', v: '/class/动作' },
        { n: '科幻', v: '/class/科幻' }, { n: '爱情', v: '/class/爱情' }, { n: '悬疑', v: '/class/悬疑' },
        { n: '奇幻', v: '/class/奇幻' }, { n: '剧情', v: '/class/剧情' }, { n: '恐怖', v: '/class/恐怖' },
        { n: '犯罪', v: '/class/犯罪' }, { n: '动画', v: '/class/动画' }, { n: '惊悚', v: '/class/惊悚' },
        { n: '战争', v: '/class/战争' }, { n: '冒险', v: '/class/冒险' }, { n: '灾难', v: '/class/灾难' },
        { n: '伦理', v: '/class/伦理' }, { n: '其他', v: '/class/其他' }] },
      { key: 'area', name: '地区', value: [
        { n: '全部', v: '' }, { n: '中国大陆', v: '/area/中国大陆' }, { n: '中国香港', v: '/area/中国香港' },
        { n: '中国台湾', v: '/area/中国台湾' }, { n: '美国', v: '/area/美国' }, { n: '日本', v: '/area/日本' },
        { n: '韩国', v: '/area/韩国' }, { n: '印度', v: '/area/印度' }, { n: '泰国', v: '/area/泰国' },
        { n: '其他', v: '/area/其他' }] },
      { key: 'year', name: '年份', value: (function () {
        var vs = [{ n: '全部', v: '' }];
        for (var y = 2026; y >= 2010; y--) vs.push({ n: String(y), v: '/year/' + y });
        vs.push({ n: '2009~2000', v: '/year/2009~2000' });
        return vs; })() },
    ],
    '2': [
      { key: 'class', name: '剧情', value: [
        { n: '全部', v: '' }, { n: '古装', v: '/class/古装' }, { n: '战争', v: '/class/战争' },
        { n: '喜剧', v: '/class/喜剧' }, { n: '家庭', v: '/class/家庭' }, { n: '犯罪', v: '/class/犯罪' },
        { n: '动作', v: '/class/动作' }, { n: '奇幻', v: '/class/奇幻' }, { n: '剧情', v: '/class/剧情' },
        { n: '历史', v: '/class/历史' }, { n: '短片', v: '/class/短片' }] },
      { key: 'area', name: '地区', value: [
        { n: '全部', v: '' }, { n: '中国大陆', v: '/area/中国大陆' }, { n: '中国香港', v: '/area/中国香港' },
        { n: '中国台湾', v: '/area/中国台湾' }, { n: '日本', v: '/area/日本' }, { n: '韩国', v: '/area/韩国' },
        { n: '美国', v: '/area/美国' }, { n: '泰国', v: '/area/泰国' }, { n: '其他', v: '/area/其他' }] },
      { key: 'year', name: '时间', value: (function () {
        var vs = [{ n: '全部', v: '' }];
        for (var y = 2026; y >= 2010; y--) vs.push({ n: String(y), v: '/year/' + y });
        return vs; })() },
    ],
    '3': [
      { key: 'class', name: '剧情', value: [
        { n: '全部', v: '' }, { n: '真人秀', v: '/class/真人秀' }, { n: '音乐', v: '/class/音乐' },
        { n: '脱口秀', v: '/class/脱口秀' }] },
      { key: 'area', name: '地区', value: [
        { n: '全部', v: '' }, { n: '中国大陆', v: '/area/中国大陆' }, { n: '中国香港', v: '/area/中国香港' },
        { n: '中国台湾', v: '/area/中国台湾' }, { n: '日本', v: '/area/日本' }, { n: '韩国', v: '/area/韩国' },
        { n: '美国', v: '/area/美国' }, { n: '其他', v: '/area/其他' }] },
      { key: 'year', name: '时间', value: (function () {
        var vs = [{ n: '全部', v: '' }];
        for (var y = 2026; y >= 2020; y--) vs.push({ n: String(y), v: '/year/' + y });
        return vs; })() },
    ],
    '4': [
      { key: 'class', name: '剧情', value: [
        { n: '全部', v: '' }, { n: '喜剧', v: '/class/喜剧' }, { n: '科幻', v: '/class/科幻' },
        { n: '热血', v: '/class/热血' }, { n: '冒险', v: '/class/冒险' }, { n: '动作', v: '/class/动作' },
        { n: '运动', v: '/class/运动' }, { n: '战争', v: '/class/战争' }, { n: '动画', v: '/class/动画' }] },
      { key: 'area', name: '地区', value: [
        { n: '全部', v: '' }, { n: '中国大陆', v: '/area/中国大陆' }, { n: '日本', v: '/area/日本' },
        { n: '美国', v: '/area/美国' }, { n: '其他', v: '/area/其他' }] },
      { key: 'year', name: '时间', value: (function () {
        var vs = [{ n: '全部', v: '' }];
        for (var y = 2026; y >= 2010; y--) vs.push({ n: String(y), v: '/year/' + y });
        return vs; })() },
    ],
  };

  // ---------- 传输层 ----------
  function remarkOf(i) {
    return String(i && (i.typeId1 === 1 ? i.vodVersion : i.vodRemarks) || '');
  }

  function toVod(i) {
    return {
      vod_id: String(i.vodId),
      vod_name: String(i.vodName || ''),
      vod_pic: String(i.vodPic || ''),
      vod_remarks: remarkOf(i),
    };
  }

  function signedHeaders(extraParams) {
    var t = String(Date.now());
    var data = (extraParams ? extraParams + '&' : '') + 'key=' + KEY + '&t=' + t;
    var sign = CryptoJS.SHA1(CryptoJS.MD5(data).toString(CryptoJS.enc.Hex)).toString(CryptoJS.enc.Hex);
    return { 'User-Agent': UA, 'referer': HOME, 't': t, 'sign': sign };
  }

  async function apiGet(fullPath, extraParams) {
    var res = await __req(HOME + fullPath, { method: 'GET', headers: signedHeaders(extraParams), timeout: 15 });
    if (!res || res.code >= 400 || !res.content) throw new Error('HTTP ' + (res ? res.code : 0));
    return JSON.parse(res.content);
  }

  // ---------- Next.js 转义 JSON 提取（对齐 py 版 _unescape_once/_slice_array） ----------
  function unescapeOnce(s) {
    var out = '';
    var i = 0, n = s.length;
    while (i < n) {
      var c = s.charAt(i);
      if (c === '\\' && i + 1 < n) {
        var nx = s.charAt(i + 1);
        if (nx === '\\' || nx === '"' || nx === '/') { out += nx; i += 2; continue; }
        if (nx === 'n') { out += '\n'; i += 2; continue; }
        if (nx === 'r') { out += '\r'; i += 2; continue; }
        if (nx === 't') { out += '\t'; i += 2; continue; }
        if (nx === 'b') { out += '\b'; i += 2; continue; }
        if (nx === 'f') { out += '\f'; i += 2; continue; }
        if (nx === 'u' && i + 6 <= n) {
          var hex = s.substr(i + 2, 4);
          if (/^[0-9a-fA-F]{4}$/.test(hex)) { out += String.fromCharCode(parseInt(hex, 16)); i += 6; continue; }
        }
      }
      out += c;
      i += 1;
    }
    return out;
  }

  function sliceArray(text, start) {
    var depth = 0, i = start, n = text.length;
    while (i < n) {
      var c = text.charAt(i);
      if (c === '\\') { i += 2; continue; }
      if (c === '[') depth += 1;
      else if (c === ']') {
        depth -= 1;
        if (depth === 0) return text.slice(start, i + 1);
      }
      i += 1;
    }
    return '';
  }

  function extractList(html) {
    if (!html) return null;
    var pats = [/\\\"list\\\":\s*/g, /\"list\":\s*/g];
    for (var p = 0; p < pats.length; p++) {
      var re = pats[p], m;
      while ((m = re.exec(html)) !== null) {
        var j = m.index + m[0].length;
        if (j < html.length && html.charAt(j) === '[') {
          var seg = sliceArray(html, j);
          if (!seg) continue;
          try {
            var d = JSON.parse(unescapeOnce(seg));
            if (d && d.length) return d;
          } catch (e) { /* 逐候选尝试 */ }
        }
      }
    }
    return null;
  }

  // ---------- CatVod 接口 ----------
  async function init(ext) { return ''; }

  async function home(filter) {
    var classes = [];
    for (var i = 0; i < TYPES.length; i++) classes.push({ type_id: TYPES[i][0], type_name: TYPES[i][1] });
    return { class: classes, filters: FILTERS };
  }

  async function homeVod() {
    var out = { list: [] };
    try {
      var d = await apiGet('/api/mw-movie/anonymous/home/hotSearch');
      var arr = d && d.data || [];
      for (var i = 0; i < arr.length; i++) {
        try { out.list.push(toVod(arr[i])); } catch (e) { /* 单条容错 */ }
      }
    } catch (e) { /* 返回空列表 */ }
    return out;
  }

  async function category(tid, pg, filter, extend) {
    var out = { list: [] };
    try { pg = parseInt(pg, 10) || 1; } catch (e) { pg = 1; }
    if (pg < 1) pg = 1;
    var ext = extend && typeof extend === 'object' ? extend : {};
    var cid = String(tid || '1');
    var segs = [
      String(ext.class || ''), String(ext.area || ''), String(ext.year || ''), String(ext.by || ''),
    ].join('');
    try {
      var res = await __req(HOME + '/vod/show/id/' + cid + segs + '/page/' + pg, {
        method: 'GET',
        headers: { 'User-Agent': UA, 'referer': HOME },
        timeout: 15,
      });
      var html = res && res.content || '';
      var data_list = extractList(html) || [];
      for (var i = 0; i < data_list.length; i++) {
        try { out.list.push(toVod(data_list[i])); } catch (e) { /* 单条容错 */ }
      }
    } catch (e) { /* 分类失败不崩源 */ }
    return out;
  }

  async function search(wd, quick, pg) {
    var out = { list: [] };
    try { pg = parseInt(pg, 10) || 1; } catch (e) { pg = 1; }
    if (pg < 1) pg = 1;
    var kw = String(wd || '').trim();
    if (!kw) return out;
    var q = encodeURIComponent(kw);
    var extra = 'keyword=' + kw + '&pageNum=' + pg + '&pageSize=12';   // 签名串用原文
    try {
      var d = await apiGet('/api/mw-movie/anonymous/video/searchByWord?keyword=' + q + '&pageNum=' + pg + '&pageSize=12', extra);
      var arr = d && d.data && d.data.result && d.data.result.list || [];
      for (var i = 0; i < arr.length; i++) {
        try { out.list.push(toVod(arr[i])); } catch (e) { /* 单条容错 */ }
      }
    } catch (e) { /* 返回空列表 */ }
    return out;
  }

  async function detail(id) {
    var ids = String((id || '') + '').split(',')[0].trim();
    if (!ids) return { list: [] };
    try {
      var d = await apiGet('/api/mw-movie/anonymous/video/detail?id=' + ids, 'id=' + ids);
      var data = d && d.data || {};
      var eps = data.episodeList || [];
      var segs = [];
      for (var i = 0; i < eps.length; i++) {
        segs.push(String(eps[i].name) + '$' + ids + '/' + eps[i].nid);
      }
      return { list: [{
        type_name: String(data.typeName || ''),
        vod_id: ids,
        vod_name: String(data.vodName || ''),
        vod_pic: String(data.vodPic || ''),
        vod_remarks: String(data.vodRemarks || ''),
        vod_year: String(data.vodYear || ''),
        vod_area: String(data.vodArea || ''),
        vod_actor: String(data.vodActor || ''),
        vod_director: String(data.vodDirector || ''),
        vod_content: String(data.vodContent || ''),
        vod_play_from: '金牌',
        vod_play_url: segs.join('#'),
      }] };
    } catch (e) {
      return { list: [] };
    }
  }

  async function play(flag, id, flags) {
    // 部分壳会把整个选集条目 "名称$token" 传进来：$ 前是纯集名（无 URL 特征）才剥
    var pid = String(id || '');
    var dollar = pid.lastIndexOf('$');
    if (dollar > 0) {
      var head = pid.slice(0, dollar);
      if (head.length <= 40 && !/[:\/?&=]/.test(head)) pid = pid.slice(dollar + 1);
    }
    var parts = pid.split('/');
    var vid = parts[0], nid = parts[1];
    if (!vid || !nid) return { parse: 0, url: '', header: { 'User-Agent': UA } };
    try {
      var d = await apiGet('/api/mw-movie/anonymous/v2/video/episode/url?id=' + vid + '&nid=' + nid, 'id=' + vid + '&nid=' + nid);
      var url = d && d.data && d.data.list && d.data.list[0] && d.data.list[0].url || '';
      return { parse: 0, url: String(url), header: { 'User-Agent': UA } };
    } catch (e) {
      return { parse: 0, url: '', header: { 'User-Agent': UA } };
    }
  }

  __ESM_SPIDER__ = {
    init: init,
    home: home,
    homeVod: homeVod,
    category: category,
    detail: detail,
    search: search,
    play: play,
  };
}).call(this);

export function __jsEvalReturn() {
    var sp = __ESM_SPIDER__ || {};
    function jstr(v) {
        if (v && typeof v === 'object') { try { return JSON.stringify(v); } catch (e) { return ''; } }
        return v;
    }
    var out = {};
    for (var k in sp) {
        if (typeof sp[k] === 'function') {
            out[k] = (function (fn) {
                return function () {
                    var r = fn.apply(sp, arguments);
                    if (r && typeof r.then === 'function') return r.then(jstr);
                    return jstr(r);
                };
            })(sp[k]);
        } else {
            out[k] = sp[k];
        }
    }
    return out;
}
