import 'assets://js/lib/crypto-js.js';
import { cheerio } from 'assets://js/lib/cat.js';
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

// 两个BT影视 (bttwo.life) — CupO-X 单文件猫源
// 改编自 AoAoAoLion/yingxia-selfhost Bttwoo.js（去 _lite.js/Buffer 依赖，走 CupO-X prelude 内置 cheerio/CryptoJS/req）
// 签名契约：s = HMAC-SHA256(key = video id, data = "<play_id>:<ms>:<video id>") 截 32 hex；k = base64url(userlink XOR "nbmovie2024secretkey")
var BT_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
var BT_KEY = 'nbmovie2024secretkey';
var BT_CLASSES = [
  { type_id: 'filter?classify=1&page=', type_name: '电影' },
  { type_id: 'filter?classify=2&page=', type_name: '电视剧' },
  { type_id: 'filter?classify=3&page=', type_name: '动漫' }
];

var BT_HOST = 'https://www.bttwo.life/';

async function btPage(url, referer) {
  var r = await __req(url, { headers: Object.assign({ 'User-Agent': BT_UA }, referer ? { Referer: referer } : {}) });
  return cheerio.load(String(r && r.content || ''));
}

function btTextOf(node) {
  return (node && node.length ? node.text() : '').replace(/\s+/g, ' ').trim();
}

function btCards($, selector, kind) {
  var out = [];
  $(selector).toArray().forEach(function (el) {
    var item = $(el);
    if (item.find('span:contains(VIP)').length) return;
    var img = item.find('img.object-cover').first();
    var name = img.attr('alt') || '';
    if (!name.trim()) return;
    var remark = kind === 'home' ? item.find('span.text-right').first() : kind === 'cate' ? item.find('span.text-text-muted').first() : null;
    out.push({
      vod_id: (item.find('a[href*=play]').first().attr('href') || '').replace(/^\//, ''),
      vod_name: name,
      vod_pic: img.attr('data-src') || '',
      vod_remarks: remark ? btTextOf(remark) : ''
    });
  });
  return out;
}

function btPlayKey(userlink) {
  if (!userlink || userlink === '0') return '0';
  var key = [];
  for (var i = 0; i < BT_KEY.length; i++) key.push(BT_KEY.charCodeAt(i));
  var data = [];
  var ub = unescape(encodeURIComponent(String(userlink)));   // UTF-8 bytes as latin1
  for (var j = 0; j < ub.length; j++) data.push(ub.charCodeAt(j));
  var out = [];
  for (var k = 0; k < data.length; k++) out.push(data[k] ^ key[k % key.length]);
  var b64 = btoa(String.fromCharCode.apply(null, out));
  return b64.replace(/\+/g, '-').replace(/\//g, '_');
}

function btParseEpisode(text) {
  var obj = {};
  String(text).replace(/^\{|\}$/g, '').split(', ').forEach(function (p) {
    var i = p.indexOf('=');
    if (i > 0) obj[p.slice(0, i)] = p.slice(i + 1);
  });
  return obj;
}

function btHmacSha256(text, key) {
  return CryptoJS.HmacSHA256(String(text), String(key)).toString();
}

var BTTWO = {
  init: function (ext) {
    try {
      var c = JSON.parse(String(ext || '{}'));
      if (String(c.siteUrl || '').indexOf('http') === 0) BT_HOST = c.siteUrl.replace(/\/?$/, '/');
    } catch (e) {}
  },
  home: async function () {
    return JSON.stringify({ class: BT_CLASSES, list: btCards(await btPage(BT_HOST), 'div[class*="4xl:grid-cols-8"] div[data-vod-id]', 'home') });
  },
  homeVod: async function () {
    return JSON.stringify({ list: btCards(await btPage(BT_HOST), 'div[class*="4xl:grid-cols-8"] div[data-vod-id]', 'home') });
  },
  category: async function (tid, pg) {
    return JSON.stringify({ list: btCards(await btPage(BT_HOST + tid + (pg || '1')), 'div[data-vod-id]', 'cate') });
  },
  detail: async function (id) {
    var url = BT_HOST + id;
    var $ = await btPage(url, url);
    var info = { vod_director: '', vod_actor: '', vod_content: '' };
    var writer = '';
    $('div[class="grid grid-cols-3 gap-2 text-xs"] div').each(function (_, el) {
      var label = btTextOf($(el)).trim();
      var value = btTextOf($(el).next()).trim();
      if (label === '导演') info.vod_director = value;
      else if (label === '编剧') writer = value;
      else if (label === '主演') info.vod_actor = value.replace(/ /g, '');
    });
    info.vod_content = btTextOf($('p[class="text-xs text-text-secondary leading-relaxed"]').first());
    var userlink = ((($('nav[id=navbar]').attr('x-data') || '').match(/userlink:'(.*?)',/) || [])[1]) || '';
    var episodes = [];
    $('div[style] a[href*=play]').toArray().forEach(function (a) {
      var link = $(a);
      var m = (link.attr('@click.prevent') || '').match(/handleEpisodeClick\(.*?,\s*'(\d+)'.*?\)/);
      var playId = (m || [])[1] || '';
      var spanText = btTextOf(link.find('span[x-show]').first());
      episodes.push(spanText + '$' + '{play_id=' + playId + ', userlink=' + userlink + ', playUrl=' + ((link.attr('href') || '').replace(/^\//, '')) + '}');
    });
    return JSON.stringify({
      list: [{
        vod_id: id,
        vod_name: btTextOf($('h1').first()),
        vod_pic: '',
        vod_remarks: writer,
        vod_director: info.vod_director,
        vod_actor: info.vod_actor,
        vod_content: info.vod_content,
        vod_play_from: '自动',
        vod_play_url: episodes.join('#')
      }]
    });
  },
  search: async function (wd) {
    return JSON.stringify({ list: btCards(await btPage(BT_HOST + 'search?q=' + encodeURIComponent(wd)), 'div.group.relative', 'search') });
  },
  play: async function (flag, id) {
    var e = btParseEpisode(id);
    var video = String(e.playUrl || '').replace('play/', '');
    var time = String(Date.now());
    var sign = btHmacSha256(e.play_id + ':' + time + ':' + video, video).slice(0, 32);
    var url = BT_HOST + 'video/play?p=' + e.play_id + '&v=' + video + '&q=1080&s=' + sign + '&t=' + time + '&k=' + btPlayKey(e.userlink);
    var r = await __req(url, { headers: { 'User-Agent': BT_UA } });
    var data = {};
    try { data = JSON.parse(String(r && r.content || '{}')).data || {}; } catch (err) { data = {}; }
    var urls = data.quality_urls || [];
    var last = urls[urls.length - 1];
    return JSON.stringify({ parse: 0, url: last ? String(last.url || '') : '', header: { 'User-Agent': BT_UA } });
  }
};

__ESM_SPIDER__ = BTTWO;

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
