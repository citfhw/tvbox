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

// TVB云播.js —— CupO-X 猫源（移植自 py/[蓝光]TVB云播.py，2027-01-01）
// app.tuxianimg.com /api/vod：POST form + app-api-verify-sign(AES 时间戳)，
// 响应 data AES-CBC 解密（key=iv=MickwrKuMickwrKu）。
// 播放：play_data b64(JSON)，外置解析 / vodParse / 直链三分流。
// 限制：解密后 payload 若为 gzip(\x1f\x8b) 无解（引擎无 zlib），实测主流为明文 JSON。

var TVB_HOST = 'http://app.tuxianimg.com';
var TVB_PREFIX = '/api/vod';
var TVB_KEY = 'MickwrKuMickwrKu';
var TVB_IV = 'MickwrKuMickwrKu';
var TVB_HDR = {
    'User-Agent': 'okhttp/4.9.3',
    'App-Os-Type': 'android',
    'App-Version-Code': '585',
    'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
};
var TVB_LINE_ORDER = ['4K', '至臻', '臻影', '鲸宝', '爱壹帆', '玫瑰', '咖啡4K', '蓝光', '超清', '1080', '2K', 'HD', '高清', 'VIP', '精品', '极速', '标清', '流畅'];
var TVB_NAME_MAP = { 'class': '类型', 'area': '地区', 'lang': '语言', 'year': '年份', 'sort': '排序' };

var tvbState = { initData: null, initFailAt: 0, lastReq: 0 };

function tvbEncrypt(text) {
    var key = CryptoJS.enc.Utf8.parse(TVB_KEY);
    var iv = CryptoJS.enc.Utf8.parse(TVB_IV);
    var enc = CryptoJS.AES.encrypt(CryptoJS.enc.Utf8.parse(String(text)), key, {
        iv: iv, mode: CryptoJS.mode.CBC, padding: CryptoJS.pad.Pkcs7,
    });
    return enc.toString();   // base64
}

function tvbDecrypt(b64) {
    var key = CryptoJS.enc.Utf8.parse(TVB_KEY);
    var iv = CryptoJS.enc.Utf8.parse(TVB_IV);
    var dec = CryptoJS.AES.decrypt(String(b64), key, {
        iv: iv, mode: CryptoJS.mode.CBC, padding: CryptoJS.pad.Pkcs7,
    });
    var out = dec.toString(CryptoJS.enc.Utf8);
    // 站点返回体可能是 AES(明文) 或 AES(gzip(明文))；gzip 场景引擎无 zlib，返回空由调用方兜底
    if (out && out.charCodeAt(0) === 0x1f && out.charCodeAt(1) === 0x8b) return '';
    return out;
}

function tvbSign(ts) {
    return tvbEncrypt(ts);
}

/* 忙等替代 setTimeout：OK影视 5.1.6 实测正延时 setTimeout 在部分 promise 链里不回调（卡死），
 * 这里 1.5s 内的节流/退避改为同步忙等，CupO-X / OK影视 两端行为一致。 */
function tvbSleep(ms) { ms = Number(ms) || 0; if (ms > 0) { var end = Date.now() + ms; while (Date.now() < end) { } } return Promise.resolve(); }

function tvbThrottle() {
    var wait = 1200 - (Date.now() - tvbState.lastReq);
    tvbState.lastReq = Date.now();
    return wait > 0 ? tvbSleep(wait) : tvbSleep(0);
}

function tvbPost(endpoint, data, signed, retry, timeoutMs) {
    data = data || {};
    signed = signed !== false;
    retry = (retry === undefined) ? 2 : retry;
    var url = TVB_HOST + TVB_PREFIX + '/' + endpoint;
    var body = Object.keys(data).map(function (k) {
        return encodeURIComponent(k) + '=' + encodeURIComponent(String(data[k] == null ? '' : data[k]));
    }).join('&');
    var last = '';
    var attempt = 0;
    function once() {
        return tvbThrottle().then(function () {
            var hdr = {};
            for (var k in TVB_HDR) hdr[k] = TVB_HDR[k];
            if (signed) {
                var ts = String(Math.floor(Date.now() / 1000));
                hdr['app-api-verify-time'] = ts;
                hdr['app-api-verify-sign'] = tvbSign(ts);
            }
            return __req(url, { method: 'POST', headers: hdr, body: body, postType: 'form' }, timeoutMs || 15000);
        }).then(function (r) {
            if (!r) throw new Error('no resp');
            if (r.code !== 200) throw new Error('HTTP ' + r.code);
            var j = {};
            try { j = JSON.parse(r.content); } catch (e) { throw new Error('bad json'); }
            if (!j || j.code !== 0) throw new Error('code=' + (j ? j.code : '?'));
            if (!j.data) return j;
            var plain = tvbDecrypt(j.data);
            if (!plain) throw new Error('decrypt empty (gzip payload?)');
            return JSON.parse(plain);
        });
    }
    function loop() {
        return once().catch(function (e) {
            last = e && e.message;
            if (attempt < retry) {
                attempt++;
                return tvbSleep(1500 * attempt).then(loop);
            }
            return null;
        });
    }
    return loop().catch(function () { return null; });
}

function tvbEnsureInit() {
    if (tvbState.initData) return Promise.resolve(tvbState.initData);
    if (Date.now() - tvbState.initFailAt < 30000) return Promise.resolve(null);
    return tvbPost('init', {}, false, 3).then(function (data) {
        if (data) tvbState.initData = data;
        else tvbState.initFailAt = Date.now();
        return tvbState.initData;
    });
}

function tvbFixPic(pic) {
    if (!pic) return '';
    pic = String(pic);
    if (pic.indexOf('http://') === 0 || pic.indexOf('https://') === 0) return pic;
    if (pic.charAt(0) === '/') return TVB_HOST + pic;
    return TVB_HOST + '/' + pic;
}

function tvbCleanLine(name) {
    if (!name) return '';
    var clean = String(name).replace(/[【\[\(（][^】\]）)]*[】\]）)]/g, '');
    clean = clean.replace(/\(\d+\)$/, '');
    clean = clean.replace(/\s*(?:HD|VIP|备用|推荐|极速|高清|标清|蓝光|超清|试看|抢先|预告|新版|旧版)\s*$/i, '');
    return clean.replace(/\s+/g, ' ').trim();
}

function tvbLineRank(name) {
    var clean = tvbCleanLine(name);
    if (!clean) return 9999;
    var low = clean.toLowerCase();
    for (var i = 0; i < TVB_LINE_ORDER.length; i++) {
        var kl = TVB_LINE_ORDER[i].toLowerCase();
        if (low === kl || low.indexOf(kl) === 0 || low.indexOf(kl) >= 0) return i;
    }
    if (/至臻|臻影|鲸宝|爱壹帆/.test(clean)) return 100;
    return 900;
}

function tvbHome() {
    return tvbEnsureInit().then(function (data) {
        data = data || {};
        var classes = [], filters = {};
        var tl = data.type_list || [];
        for (var i = 0; i < tl.length; i++) {
            var t = tl[i];
            var tname = t.type_name || '';
            if (tname === '全部' || tname === 'QQ' || tname === 'juo.one' || tname.indexOf('企鹅群') >= 0) continue;
            var tid = String(t.type_id);
            classes.push({ type_id: tid, type_name: tname });
            var fl = [];
            var ftl = t.filter_type_list || [];
            for (var fi = 0; fi < ftl.length; fi++) {
                var f = ftl[fi];
                var vals = f.list || [];
                if (!vals.length) continue;
                fl.push({
                    key: f.name,
                    name: TVB_NAME_MAP[f.name] || f.name,
                    value: vals.map(function (v) { return { n: String(v), v: String(v) }; }),
                });
            }
            var hasSort = fl.some(function (f) { return f.key === 'sort'; });
            if (!hasSort) {
                fl.push({ key: 'sort', name: '排序', value: [{ n: '最新', v: '最新' }, { n: '最热', v: '最热' }, { n: '最赞', v: '最赞' }] });
            }
            if (fl.length) filters[tid] = fl;
        }
        return JSON.stringify({ class: classes, filters: filters });
    });
}

function tvbHomeVod() {
    return tvbEnsureInit().then(function (data) {
        data = data || {};
        var videos = [], seen = {};
        function add(v) {
            if (!v || !v.vod_id || seen[v.vod_id]) return;
            seen[v.vod_id] = 1;
            videos.push({ vod_id: String(v.vod_id), vod_name: v.vod_name || '', vod_pic: tvbFixPic(v.vod_pic || ''), vod_remarks: v.vod_remarks || '' });
        }
        (data.banner_list || []).forEach(add);
        (data.recommend_list || []).forEach(add);
        (data.type_list || []).forEach(function (t) { (t.recommend_list || []).forEach(add); });
        return JSON.stringify({ list: videos });
    });
}

function tvbCategory(tid, pg, filter, extend) {
    extend = extend || {};
    var page = Math.max(1, parseInt(pg) || 1);
    return tvbPost('typeFilterVodList', {
        area: extend.area || '全部', year: extend.year || '全部', type_id: String(tid),
        page: String(page), sort: extend.sort || '最新', lang: extend.lang || '全部', class: extend.class || '全部',
    }).then(function (data) {
        if (!data) return JSON.stringify({ list: [], page: page, pagecount: 9999, limit: 90, total: 999999 });
        var videos = [];
        (data.recommend_list || []).forEach(function (item) {
            videos.push({ vod_id: String(item.vod_id || ''), vod_name: item.vod_name || '', vod_pic: tvbFixPic(item.vod_pic || ''), vod_remarks: item.vod_remarks || '' });
        });
        return JSON.stringify({ list: videos, page: page, pagecount: 9999, limit: 90, total: data.total || 999999 });
    });
}

function tvbSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    return tvbPost('searchList', { keywords: String(wd || ''), type_id: '0', page: String(page) }).then(function (data) {
        var videos = [];
        if (data) {
            (data.search_list || []).forEach(function (i) {
                videos.push({
                    vod_id: String(i.vod_id || ''), vod_name: i.vod_name || '',
                    vod_pic: tvbFixPic(i.vod_pic || ''),
                    vod_remarks: ((i.vod_year || '') + ' ' + (i.vod_class || '')).trim(),
                });
            });
        }
        return JSON.stringify({ list: videos, page: page, pagecount: 9999, limit: 90, total: 999999 });
    });
}

function tvbDetail(ids) {
    // 宿主可能传数组 ["id"] 或裸字符串 "id"
    var did = String(Array.isArray(ids) ? ids[0] : ids || '');
    return tvbPost('vodDetail', { vod_id: did }).then(function (data) {
        if (!data) return JSON.stringify({ list: [] });
        var vod = data.vod || {};
        var pmap = {};
        (data.player_source_list || []).forEach(function (p) { pmap[p.player_code] = p; });
        var rows = [];
        (data.vod_play_url_list || []).forEach(function (itt) {
            var playerCode = itt.player_code || '';
            var pinfo = pmap[playerCode] || {};
            var playerName = pinfo.player_name || playerCode;
            if (/防走丢|群|防失群|官网/.test(playerName)) playerName = '线路';
            rows.push({ name: playerName, urls: itt.urls || [], pinfo: pinfo });
        });
        // 同名线路去重编号 + 按质量排序
        var nameCount = {};
        rows.forEach(function (r) {
            var c = (nameCount[r.name] || 0) + 1;
            nameCount[r.name] = c;
            if (c > 1) r.name = r.name + c;
        });
        rows.sort(function (a, b) { return tvbLineRank(a.name) - tvbLineRank(b.name); });
        var playFrom = [], playUrl = [];
        rows.forEach(function (r) {
            var kurls = [];
            var urls = r.urls;
            for (var idx = 0; idx < urls.length; idx++) {
                var it = urls[idx];
                var rawParse = (it.parse_api_url || '').replace(it.url || '', '');
                var parseApi = rawParse || r.pinfo.parse_api || '';
                var playData = {
                    url: it.url || '', parse_api: parseApi, token: it.token || '',
                    vod_id: did, player_source_id: r.pinfo.id || '',
                    episode_index: (it.episode_index !== undefined && it.episode_index !== null) ? it.episode_index : idx,
                    parse_type: String(r.pinfo.player_parse_type || '1'),
                    user_agent: r.pinfo.user_agent || '',
                    headers: r.pinfo.headers || {},
                };
                kurls.push((it.name || '') + '$' + CryptoJS.enc.Base64.stringify(
                    CryptoJS.enc.Utf8.parse(JSON.stringify(playData))));
            }
            if (kurls.length) {
                playFrom.push(r.name);
                playUrl.push(kurls.join('#'));
            }
        });
        var vod = {
            vod_id: did,
            vod_name: vod.vod_name || '',
            vod_pic: tvbFixPic(vod.vod_pic || ''),
            vod_actor: String(vod.vod_actor || '').replace('演员', ''),
            vod_director: String(vod.vod_director || '').replace('导演', ''),
            vod_content: vod.vod_content || '',
            vod_remarks: vod.vod_remarks || '',
            vod_year: vod.vod_year ? (vod.vod_year + '年') : '',
            vod_area: vod.vod_area || '',
            vod_play_from: playFrom.join('$$$'),
            vod_play_url: playUrl.join('$$$'),
        };
        return JSON.stringify({ list: [vod] });
    });
}

function tvbPlay(flag, id, vipFlags) {
    var rid = String(id || '');
    if (rid.indexOf('$') >= 0) {
        var idx$ = rid.lastIndexOf('$');
        var head = rid.slice(0, idx$), tail = rid.slice(idx$ + 1);
        if (head && head.length <= 40 && !/[:\/?&=]/.test(head)) rid = tail;
    }
    var playData;
    try {
        playData = JSON.parse(CryptoJS.enc.Utf8.stringify(
            CryptoJS.enc.Base64.parse(rid)));
    } catch (e) {
        return Promise.resolve(JSON.stringify({ parse: 0, url: rid, header: {} }));
    }
    var h = { 'User-Agent': playData.user_agent || 'okhttp/4.9.3' };
    var pdh = playData.headers || {};
    Object.keys(pdh).forEach(function (k) {
        var v = pdh[k];
        if (!v) return;
        var kl = k.toLowerCase();
        if (kl === 'user-agent' && !playData.user_agent) h['User-Agent'] = v;
        else if (kl === 'referer') { if (!h['Referer']) h['Referer'] = v; }
        else h[k] = v;
    });
    var url = playData.url || '';
    var parseApi = playData.parse_api || '';
    var token = playData.token || '';
    var parseType = playData.parse_type || '1';
    var vodId = playData.vod_id || '';
    var srcId = playData.player_source_id || '';
    var epIdx = playData.episode_index || 0;
    // 1) 外置解析
    if (parseApi && parseApi.indexOf('url=') >= 0 && parseApi.indexOf('http') === 0) {
        return __req(parseApi + url, { method: 'GET', headers: { 'User-Agent': 'Mozilla/5.0' } }, 10000)
            .then(function (r) {
                try {
                    var resp = JSON.parse(r.content);
                    var play = resp && resp.url;
                    if (!play && resp && resp.data && typeof resp.data === 'object') play = resp.data.url;
                    if (play) return JSON.stringify({ parse: 0, url: play, header: h });
                } catch (e) { }
                return JSON.stringify({ parse: 1, url: parseApi, header: h });
            }).catch(function () { return JSON.stringify({ parse: 1, url: parseApi, header: h }); });
    }
    // 2) 自带解析器 vodParse
    if (parseApi && url) {
        var body = 'parse_api=' + encodeURIComponent(parseApi) + '&url=' + encodeURIComponent(tvbEncrypt(url)) +
            '&player_parse_type=' + parseType + '&token=' + token + '&scene=0';
        return tvbPost('vodParse', body, true, 0, 8000).then(function (pj) {
            if (pj) {
                var play2 = pj.url;
                if (!play2 && pj.json) {
                    try { play2 = JSON.parse(pj.json).url; } catch (e) { }
                }
                if (play2) return JSON.stringify({ parse: 0, url: play2, header: h });
            }
            return JSON.stringify({ parse: 1, url: '', header: h });
        });
    }
    // 3) url 为空用 vodParse 换地址
    if (vodId && !url) {
        var body2 = 'vod_id=' + vodId + '&player_source_id=' + srcId + '&episode_index=' + epIdx + '&scene=0';
        return tvbPost('vodParse', body2, true, 0, 8000).then(function (resp) {
            if (!resp) return JSON.stringify({ parse: 1, url: '', header: h });
            var trial = resp.trial;
            if (trial && !trial.current_episode_allowed) return JSON.stringify({ parse: 1, url: '', header: h, msg: '试看限制' });
            var play3 = resp.play_url || resp.url;
            if (play3) return JSON.stringify({ parse: 0, url: play3, header: h });
            return JSON.stringify({ parse: 1, url: '', header: h });
        });
    }
    // 4) 直链
    if (url) return Promise.resolve(JSON.stringify({ parse: 0, url: url, header: h }));
    return Promise.resolve(JSON.stringify({ parse: 1, url: '', header: h }));
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: tvbHome,
    homeVod: tvbHomeVod,
    category: tvbCategory,
    detail: tvbDetail,
    search: tvbSearch,
    play: tvbPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
