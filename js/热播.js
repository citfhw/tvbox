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

// 热播.js —— CupO-X 猫源（移植自 py/[高清]热播.py，2027-01-01）
// v.rbotv.cn /v3：POST form + sign=md5("7gp0bnd…"+ts) + timestamp。
// 详情线路按「明文直链优先」排序；播放：同步取流(pfx+url&sign&timestamp)失败退明文直链。
// 限制：CupO-X 无 localProxy，密文 token 线中转失败时直接 msg 提示换线。

var RB_HOST = 'http://v.rbotv.cn';
var RB_HDR = { 'User-Agent': 'okhttp-okgo/jeasonlzy', 'Accept-Language': 'zh-CN,zh;q=0.8' };
var RB_SECRET = '7gp0bnd2sr85ydii2j32pcypscoc4w6c7g5spl';
var RB_DROP = ['韩剧', '泰剧', '港剧', '美剧'];

function rbMd5(s) {
    return CryptoJS.MD5(String(s)).toString();
}

function rbB64e(text) {
    return CryptoJS.enc.Base64.stringify(CryptoJS.enc.Utf8.parse(String(text)));
}
function rbB64d(b64) {
    try { return CryptoJS.enc.Utf8.stringify(CryptoJS.enc.Base64.parse(String(b64))); } catch (e) { return ''; }
}

function rbPost(path, fields) {
    var ts = String(Math.floor(Date.now() / 1000));
    var sign = rbMd5(RB_SECRET + ts);
    var f = {};
    for (var k in (fields || {})) f[k] = String(fields[k] == null ? '' : fields[k]);
    f.sign = sign;
    f.timestamp = ts;
    var body = Object.keys(f).map(function (k2) {
        return encodeURIComponent(k2) + '=' + encodeURIComponent(f[k2]);
    }).join('&');
    return __req(RB_HOST + path, { method: 'POST', headers: { 'User-Agent': RB_HDR['User-Agent'], 'Accept-Language': RB_HDR['Accept-Language'], 'Content-Type': 'application/x-www-form-urlencoded' }, body: body, postType: 'form' }, 15000)
        .then(function (r) {
            if (!r || (r.code && r.code !== 200)) return {};
            try { return JSON.parse(r.content); } catch (e) { return {}; }
        })
        .catch(function () { return {}; });
}

function rbHttps(u) {
    u = String(u || '');
    if (!u) return '';
    if (u.indexOf('http://') !== 0) return u;
    var host = u.slice(7).split('/')[0];
    if (/^\d+\.\d+\.\d+\.\d+(:\d+)?$/.test(host)) return u;
    return 'https://' + u.slice(7);
}

function rbVods(list) {
    var out = [];
    (list || []).forEach(function (i) {
        if (!i || !i.vod_id || String(i.vod_id) === '0') return;
        out.push({
            vod_id: String(i.vod_id),
            vod_name: i.vod_name || '',
            vod_pic: rbHttps(i.vod_pic || i.vod_pic_thumb),
            vod_year: i.tag || '',
            vod_remarks: i.vod_remarks || '',
        });
    });
    return out;
}

function rbHome() {
    return rbPost('/v3/type/top_type', {}).then(function (data) {
        var classes = [], filters = {};
        var list = (data && data.data && data.data.list) || [];
        for (var i = 0; i < list.length; i++) {
            var k = list[i];
            var tn = String(k.type_name || '');
            var dropped = false;
            for (var d = 0; d < RB_DROP.length; d++) if (tn.indexOf(RB_DROP[d]) >= 0) dropped = true;
            if (dropped) continue;
            classes.push({ type_name: tn, type_id: String(k.type_id) });
            var fts = [];
            for (var key in k) {
                if (key === 'lang') continue;
                var x = k[key];
                if (Array.isArray(x) && x.length > 2) {
                    fts.push({ name: key, key: key, value: x.filter(function (j) { return j && j !== '全部'; }).map(function (j) { return { n: j, v: j }; }) });
                }
            }
            if (fts.length) filters[String(k.type_id)] = fts;
        }
        // 安全阀：全部被剔 = 规则失效，原样返回
        if (!classes.length) {
            for (var i2 = 0; i2 < list.length; i2++) classes.push({ type_name: String(list[i2].type_name || ''), type_id: String(list[i2].type_id) });
        }
        var alive = {};
        classes.forEach(function (c) { alive[c.type_id] = 1; });
        var f2 = {};
        for (var kk in filters) if (alive[kk]) f2[kk] = filters[kk];
        return JSON.stringify({ class: classes, filters: f2 });
    });
}

function rbHomeVod() {
    return rbPost('/v3/type/tj_vod', {}).then(function (data) {
        var d = (data && data.data) || {};
        return JSON.stringify({ list: rbVods((d.cai || []).concat(d.loop || [])) });
    });
}

function rbCategory(tid, pg, filter, extend) {
    extend = extend || {};
    var page = Math.max(1, parseInt(pg) || 1);
    var fields = { type_id: String(tid), limit: '12', page: String(page) };
    for (var k in extend) {
        var kk = (k === 'extend') ? 'class' : k;
        fields[kk] = String(extend[k] || '');
    }
    return rbPost('/v3/home/type_search', fields).then(function (data) {
        var list = rbVods(((data && data.data) || {}).list);
        // 不足一页 = 到底，pagecount 收敛当前页防翻空页
        return JSON.stringify({ list: list, page: page, pagecount: list.length < 12 ? page : 9999, limit: 12, total: 999999 });
    });
}

function rbStripHtml(s) {
    return String(s || '无').replace(/<[^>]+>/g, ' ').replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim() || '无';
}

function rbDetail(ids) {
    var did = String(Array.isArray(ids) ? ids[0] : ids || '');
    return rbPost('/v3/home/vod_details', { vod_id: did }).then(function (data) {
        var v = (data && data.data) || {};
        var pl = (v.vod_play_list || []).slice();
        // 明文直链线在前（中转挂了也能退直链），密文 token 线在后
        pl.sort(function (a, b) {
            var ua = ((a.urls || [])[0] || {}).url || '';
            var ub = ((b.urls || [])[0] || {}).url || '';
            return (String(ua).indexOf('http') === 0 ? 0 : 1) - (String(ub).indexOf('http') === 0 ? 0 : 1);
        });
        var n = [], p = [];
        for (var o = 0; o < pl.length; o++) {
            var i = pl[o];
            n.push('线路' + (o + 1) + '(' + (i.flag || '') + ')');
            var c = [];
            var us = i.urls || [];
            for (var j = 0; j < us.length; j++) {
                var tk = { url: us[j].url, p: i.parse_urls, r: i.referer, u: i.ua };
                c.push((us[j].name || '') + '$' + rbB64e(JSON.stringify(tk)));
            }
            p.push(c.join('#'));
        }
        var vod = {
            vod_id: did,
            vod_name: v.vod_name || '',
            type_name: v.type_name || v.vod_class || '',
            vod_year: v.vod_year || '',
            vod_area: v.vod_area || '',
            vod_remarks: v.vod_remarks || '',
            vod_actor: v.vod_actor || '',
            vod_director: v.vod_director || '',
            vod_pic: rbHttps(v.vod_pic || v.vod_pic_thumb || ''),
            vod_content: rbStripHtml(v.vod_content),
            vod_play_from: n.join('$$$'),
            vod_play_url: p.join('$$$'),
        };
        return JSON.stringify({ list: [vod] });
    });
}

function rbSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    return rbPost('/v3/home/search', { limit: '12', page: String(page), keyword: String(wd || '') }).then(function (data) {
        var lst = rbVods(((data && data.data) || {}).list);
        return JSON.stringify({ list: lst, page: page, pagecount: lst.length < 12 ? page : 9999, limit: 12, total: 999999 });
    });
}

function rbPlay(flag, id, vipFlags) {
    var rid = String(id || '');
    if (rid.indexOf('$') >= 0) {
        var idx$ = rid.lastIndexOf('$');
        var head = rid.slice(0, idx$), tail = rid.slice(idx$ + 1);
        if (head && head.length <= 40 && !/[:\/?&=]/.test(head)) rid = tail;
    }
    var ids;
    try { ids = JSON.parse(rbB64d(rid)); } catch (e) { ids = null; }
    if (!ids) return Promise.resolve(JSON.stringify({ parse: 0, url: rid, header: {} }));
    var h = {};
    if (ids.r) h['Referer'] = ids.r;
    if (ids.u) h['User-Agent'] = ids.u;
    var pfxList = Array.isArray(ids.p) ? ids.p : (ids.p ? [ids.p] : []);
    var rawUrl = String(ids.url || '');
    var tokenLine = !!rawUrl && rawUrl.indexOf('http') !== 0;
    var timeoutMs = tokenLine ? 6000 : 2500;
    var idx = 0;
    function tryNext() {
        if (idx >= pfxList.length) return Promise.resolve(null);
        var pfx = pfxList[idx++];
        var ts = String(Math.floor(Date.now() / 1000));
        var full = pfx + rawUrl + '&sign=' + rbMd5(RB_SECRET + ts) + '&timestamp=' + ts;
        return __req(full, { method: 'GET', headers: h }, timeoutMs).then(function (r) {
            if (!r || (r.code && r.code !== 200)) return null;
            var rj = {};
            try { rj = JSON.parse(r.content); } catch (e) { return null; }
            var u = (rj && rj.url) || (rj && rj.data && rj.data.url) || '';
            if (u && String(u).indexOf('http') === 0) {
                var realUa = (rj.UA || rj.ua || ids.u || '');
                var h2 = {};
                for (var k in h) h2[k] = h[k];
                if (realUa) h2['User-Agent'] = realUa;
                return { parse: 0, url: String(u), header: h2 };
            }
            return null;
        }).catch(function () { return null; });
    }
    function chain() {
        return tryNext().then(function (hit) {
            if (hit) return hit;
            if (idx < pfxList.length) return chain();
            // 中转全挂：明文直链直接交出去（能播 > 不能播）
            if (rawUrl.indexOf('http') === 0) {
                var h3 = {};
                for (var k2 in h) h3[k2] = h[k2];
                return { parse: 0, url: rawUrl, header: h3 };
            }
            return {
                parse: 0, url: '', header: h,
                msg: tokenLine ? '该线路是密文 token，只能靠站点中转解密，当前中转不可用，请换其他线路' : '解析接口暂不可用(站点取流服务异常)',
            };
        });
    }
    return chain().then(function (res) { return JSON.stringify(res); });
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: rbHome,
    homeVod: rbHomeVod,
    category: rbCategory,
    detail: rbDetail,
    search: rbSearch,
    play: rbPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
