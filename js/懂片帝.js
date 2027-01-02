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

// CupO-X（CatVodOpen 猫源）：懂片帝 dongpian9.com（仅官方线路）
// 由 PandaTv 规则 dongpiandi.js 转换；接口路径与 HMAC-SHA256 签名方式保持一致。
(function () {
  'use strict';

  var DPD_HOST = 'https://dongpian9.com';
  var DPD_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36';
  var DPD_SIGN_KEY = '8b9a908a05eac640e1ee06f52acaa741bfe4ba9e004eeffdbeb635e532e06666';
  var DPD_KIND_NAMES = { movie: '电影', series: '电视剧', anime: '动漫', variety: '综艺', short_drama: '短剧' };
  var dpdSessionCookie = '';

  function dpdHostName(host) { return host.replace(/^https?:\/\//i, '').replace(/\/.*$/, ''); }

  function dpdNonce() {
    var hex = '0123456789abcdef';
    var out = '';
    for (var i = 0; i < 32; i++) out += hex.charAt(Math.floor(Math.random() * 16));
    return out;
  }

  function dpdClean(value) { return String(value || '').replace(/[$#]/g, ' ').trim(); }

  function dpdIsOfficial(option) {
    if (!option || typeof option !== 'object') return false;
    if (option.resolve_mode === 'parse' || option.default_priority === true) return true;
    var text = String(option.label || '') + ' ' + String(option.display_label || '') + ' ' + String(option.provider_name || '');
    return /官方/.test(text);
  }

  function dpdTicket(option) {
    var ticket = String(option.resolve_ticket || '').trim();
    if (ticket) return ticket;
    var rawUrl = String(option.url || '').trim();
    if (rawUrl.indexOf('resolve://') === 0) return rawUrl.slice(10).trim();
    if (option.url_kind === 'resolve_ticket') return rawUrl;
    return '';
  }

  function dpdMediaType(url, kind) {
    var lowerKind = String(kind || '').toLowerCase();
    if (lowerKind === 'm3u8' || lowerKind === 'hls') return 'hls';
    if (lowerKind === 'mp4') return 'mp4';
    var path = String(url || '').split(/[?#]/)[0].toLowerCase();
    if (path.slice(-5) === '.m3u8') return 'hls';
    if (path.slice(-4) === '.mp4') return 'mp4';
    return '';
  }

  function dpdMediaHeaders(base, extra) {
    var merged = {};
    var key;
    for (key in base) if (base[key]) merged[key] = base[key];
    if (extra && typeof extra === 'object') {
      for (key in extra) if (extra[key]) merged[key] = String(extra[key]);
    }
    return merged;
  }

  async function dpdSignedRequest(method, fullPath, body, extraHeaders) {
    var verb = String(method || 'GET').toUpperCase();
    var payload = body === undefined ? undefined : JSON.stringify(body);
    var ts = String(Date.now());
    var nonce = dpdNonce();
    var message = verb + '\n' + fullPath + '\n' + ts + '\n' + nonce;
    var signature = CryptoJS.HmacSHA256(message, DPD_SIGN_KEY).toString(CryptoJS.enc.Hex);
    var headers = {
      'User-Agent': DPD_UA,
      'Accept': 'application/json',
      'Accept-Language': 'zh-CN,zh;q=0.9',
      'Origin': DPD_HOST,
      'Referer': DPD_HOST + '/',
      'X-AI-Movie-Site-Host': dpdHostName(DPD_HOST),
      'x-ai-movie-timestamp': ts,
      'x-ai-movie-nonce': nonce,
      'x-ai-movie-signature': signature,
    };
    var key;
    if (extraHeaders && typeof extraHeaders === 'object') {
      for (key in extraHeaders) if (extraHeaders[key]) headers[key] = String(extraHeaders[key]);
    }
    var options = { method: verb, headers: headers, timeout: 15000 };
    if (payload !== undefined) {
      headers['Content-Type'] = 'application/json';
      options.body = payload;
      options.postType = 'json';
    }
    return __req(DPD_HOST + fullPath, options);
  }

  function dpdExtractCookies(response) {
    var headers = (response && response.headers) || {};
    var headerKey = '';
    for (var k in headers) if (String(k).toLowerCase() === 'set-cookie') { headerKey = k; break; }
    var raw = headerKey ? headers[headerKey] : '';
    var text = Array.isArray(raw) ? raw.join('\n') : String(raw || '');
    var jar = {};
    String(text).replace(/(?:^|[\n,;]\s*)([!#$%&'*+.^_`|~\w-]+)=([^;,\r\n]*)/g, function (_, name, value) {
      if (/^(expires|max-age|domain|path|samesite|priority|version)$/i.test(name)) return _;
      var trimmed = String(value || '').trim();
      if (trimmed) jar[name] = trimmed;
      return _;
    });
    var out = [];
    for (var name in jar) out.push(name + '=' + jar[name]);
    return out.join('; ');
  }

  async function dpdEnsureSession(forceRefresh) {
    if (dpdSessionCookie && !forceRefresh) return dpdSessionCookie;
    var response = await dpdSignedRequest('POST', '/v1/users/anonymous', { anonymous_id: 'anon_' + dpdNonce().slice(0, 24) });
    if (!response || response.code < 200 || response.code >= 300) {
      throw Error('懂片帝访客会话获取失败（HTTP ' + (response ? response.code : 0) + '）');
    }
    var cookie = dpdExtractCookies(response);
    if (!cookie) throw Error('懂片帝未返回访客会话');
    dpdSessionCookie = cookie;
    return dpdSessionCookie;
  }

  async function dpdResolveLine(ticket) {
    var cookie = dpdSessionCookie;
    for (var attempt = 0; attempt < 2; attempt++) {
      var response = await dpdSignedRequest('POST', '/v1/playback/resolve-line?view=compact', { ticket: ticket }, cookie ? { Cookie: cookie } : undefined);
      if (response && response.code >= 200 && response.code < 300) {
        return JSON.parse(response.content);
      }
      if (response && (response.code === 401 || response.code === 403) && attempt === 0) {
        cookie = await dpdEnsureSession(true);
        continue;
      }
      throw Error('懂片帝官方线路解析失败（HTTP ' + (response ? response.code : 0) + '）');
    }
    throw Error('懂片帝官方线路解析失败');
  }

  async function dpdSignedJson(method, fullPath, body) {
    var lastError = null;
    for (var attempt = 0; attempt < 2; attempt++) {
      var response = await dpdSignedRequest(method, fullPath, body);
      if (response && response.code >= 200 && response.code < 300) {
        try {
          var parsed = JSON.parse(response.content);
          if (parsed !== null && parsed !== undefined) return parsed;
        } catch (err) { lastError = err; }
      } else {
        lastError = Error('懂片帝接口请求失败（HTTP ' + (response ? response.code : 0) + '）');
      }
    }
    throw lastError || Error('懂片帝接口请求失败');
  }

  async function dpdCatalog(fullPath, page) {
    var data = await dpdSignedJson('GET', fullPath);
    var cards = Array.isArray(data && data.cards) ? data.cards : [];
    var list = [];
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      if (!card) continue;
      var vid = String(card.id || card.variant_id || '').trim();
      var name = String(card.title || card.name || '').trim();
      if (!vid || !name) continue;
      var kind = String(card.content_kind || '');
      list.push({
        vod_id: vid,
        vod_name: name,
        vod_pic: String(card.poster_url || card.poster || ''),
        vod_remarks: String(card.remarks || ''),
        vod_year: card.year ? String(card.year) : '',
        type_name: DPD_KIND_NAMES[kind] || kind,
      });
    }
    var pagination = (data && data.pagination) || {};
    var total = Number(pagination.total) || 0;
    var limit = Number(pagination.limit) || 24;
    var pg = Number(page) || 1;
    var pagecount = pg;
    if (total > 0 && limit > 0) pagecount = Math.max(pg, Math.ceil(total / limit));
    else if (pagination.has_more) pagecount = pg + 1;
    return { page: pg, pagecount: pagecount, list: list };
  }

  async function dpdEpisodes(encodedId) {
    var episodes = [];
    var seen = {};
    var offset = 0;
    var limit = 48;
    for (var round = 0; round < 30; round++) {
      var path = '/v1/catalog/' + encodedId + '/episodes?limit=' + limit + '&offset=' + offset + '&fallback=default';
      var data = await dpdSignedJson('GET', path);
      var batch = Array.isArray(data && data.episodes) ? data.episodes : [];
      for (var i = 0; i < batch.length; i++) {
        var ep = batch[i];
        var key = String((ep && (ep.token || ep.id)) || '').trim();
        if (key && !seen[key]) { seen[key] = 1; episodes.push(ep); }
      }
      var pagination = (data && data.episode_pagination) || {};
      if (!pagination.has_more || !batch.length) break;
      var nextOffset = pagination.next_offset !== undefined && pagination.next_offset !== null
        ? Number(pagination.next_offset)
        : offset + batch.length;
      if (!isFinite(nextOffset) || nextOffset <= offset) break;
      offset = nextOffset;
    }
    return episodes;
  }

  function init(ext) { return {}; }
  function home(filter) {
    var classes = [];
    for (var k in DPD_KIND_NAMES) classes.push({ type_id: k, type_name: DPD_KIND_NAMES[k] });
    return { class: classes };
  }
  async function homeVod() {
    return dpdCatalog('/v1/browse/catalog?kind=movie&page=1&limit=24', 1);
  }
  async function category(tid, pg, filter, extend) {
    return dpdCatalog('/v1/browse/catalog?kind=' + encodeURIComponent(tid) + '&page=' + (Number(pg) || 1) + '&limit=24', pg);
  }
  async function search(wd, quick, pg) {
    return dpdCatalog('/v1/browse/catalog?q=' + encodeURIComponent(String(wd || '').trim()) + '&page=' + (Number(pg) || 1) + '&limit=24', pg);
  }
  async function detail(id) {
    var vid = String(id || '').trim();
    if (!vid) throw Error('懂片帝影片标识无效');
    var encodedId = encodeURIComponent(vid);
    var detail = await dpdSignedJson('GET', '/v1/catalog/' + encodedId + '/detail');
    if (!detail) throw Error('懂片帝未返回影片详情');
    var episodes = await dpdEpisodes(encodedId);
    var playUrls = [];
    for (var i = 0; i < episodes.length; i++) {
      var ep = episodes[i];
      var token = String(ep.token || ep.id || '').trim();
      if (!token) continue;
      var label = dpdClean(ep.title || ep.display_name || ep.key || ('第' + (i + 1) + '集'));
      playUrls.push(label + '$' + token);
    }
    var kind = String(detail.content_kind || '');
    var genres = Array.isArray(detail.genres) ? detail.genres : [];
    var actors = Array.isArray(detail.actors) ? detail.actors.slice(0, 8).filter(Boolean) : [];
    var directors = Array.isArray(detail.directors) ? detail.directors.filter(Boolean) : [];
    return {
      list: [{
        vod_id: vid,
        vod_name: String(detail.title || ''),
        vod_pic: String(detail.poster_url || ''),
        type_name: DPD_KIND_NAMES[kind] || (genres[0] ? String(genres[0]) : kind),
        vod_year: detail.year ? String(detail.year) : '',
        vod_area: String(detail.area || ''),
        vod_actor: actors.join(' / '),
        vod_director: directors.join(' / '),
        vod_content: String(detail.description || ''),
        vod_remarks: String(detail.remarks || detail.episode_progress_text || ''),
        vod_play_from: playUrls.length ? '懂片帝官方' : '',
        vod_play_url: playUrls.join('#'),
      }],
    };
  }
  async function play(flag, id, flags) {
    var token = String(id || '').trim();
    if (!token) throw Error('懂片帝播放标识无效');
    var data = await dpdSignedJson('GET', '/v1/playback/resolve/' + encodeURIComponent(token) + '?view=compact');
    var options = Array.isArray(data && data.line_options) ? data.line_options : [];
    var officials = options.filter(dpdIsOfficial).sort(function (left, right) {
      var sel = (right.selected ? 1 : 0) - (left.selected ? 1 : 0);
      if (sel !== 0) return sel;
      var prio = (right.default_priority ? 1 : 0) - (left.default_priority ? 1 : 0);
      if (prio !== 0) return prio;
      return (Number(right.preference_weight) || 0) - (Number(left.preference_weight) || 0);
    });
    if (!officials.length) throw Error('懂片帝暂无可用的官方线路');
    var baseHeader = { 'User-Agent': DPD_UA, 'Referer': DPD_HOST + '/' };
    var lastError = null;
    for (var i = 0; i < officials.length; i++) {
      var option = officials[i];
      var directUrl = String(option.url || '').trim();
      if (option.resolved && /^https?:\/\//i.test(directUrl)) {
        var directType = dpdMediaType(directUrl, option.url_kind);
        if (directType) return { parse: 0, url: directUrl, header: dpdMediaHeaders(baseHeader, option.headers || option.header) };
      }
      var ticket = dpdTicket(option);
      if (!ticket) continue;
      var resolved;
      try { resolved = await dpdResolveLine(ticket); } catch (err) { lastError = err; continue; }
      var line = resolved && resolved.line;
      var mediaUrl = String((line && line.url) || '').trim();
      if (!/^https?:\/\//i.test(mediaUrl)) continue;
      return { parse: 0, url: mediaUrl, header: dpdMediaHeaders(baseHeader, line.headers || line.header) };
    }
    throw lastError || Error('懂片帝官方线路暂时不可用');
  }

  __ESM_SPIDER__ = { init: init, home: home, homeVod: homeVod, category: category, detail: detail, search: search, play: play };
})();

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
