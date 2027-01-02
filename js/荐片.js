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

// 荐片.js —— CupO-X 猫源（移植自 py/[磁力]荐片.py，2027-01-01）
// 纯 GET JSON API：api.ztcgi.com 族（DNS TXT 动态域名池 + 探活兜底）
// 播放：http 直链 parse:0 带 appAuthConfig.er Referer；ftp:// 交壳 parse:1
// 线路：LINE_HI(1080P 表) 为主 + LINE_720 追加，CDN 域名映射线路名

var JP_UA = 'Mozilla/5.0 (Linux; Android 7.1.2; V2049A Build/UP1A.231005.007; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/81.0.4044.117 Mobile Safari/537.36';
var JP_TXT_NAME = 'swrdsfeiujo25sw.cc';
var JP_DEFAULT_HOST = 'https://api.whhyn.com';
var JP_FALLBACK_IMG = 'https://img.cqkgy.com';
var JP_PAGE_SIZE = 20;

// 已知可用组合（实测 http://www.zxfmj.com 存活）；TXT 动态池动态补充
var JP_HOST_ROUNDS = [
    ['http', 'www.'], ['https', 'www.'], ['https', 'api.'], ['https', ''],
];
var JP_TITLE_REMOVE = ['广告', '破解', '群'];
var JP_LINE_REMOVE = ['广告', '666', 'mymv'];
var JP_LINE_ORDER = ['蓝光', 'ft', '官', 'ace', '1080p', 'dytt'];
var JP_LINE_HI = ['如意资源', '虎牙资源', '豪华资源', '金鹰资源', '量子云资源', '魔都资源', '暴风资源', '红牛资源', '速播资源', '光速资源', '速播资源2'];
var JP_LINE_720 = ['360资源', '闪电资源', '最大资源', '无尽资源', '爱坤采集', '索尼资源'];
var JP_CDN_MAP = [
    ['cdnlz', '量子云资源'], ['ryplay', '如意资源'], ['feifei-play', '非凡资源'], ['ffzy-', '非凡资源'],
    ['dytt-', '电影天堂资源'], ['dyttzy', '电影天堂资源'], ['gsuus', '光速资源'], ['hhuus', '豪华资源'],
    ['jisuzy', '极速资源'], ['modujx', '魔都资源'], ['wlcdn', '卧龙资源'],
    ['maowushi', '360资源'], ['bdzybf', '百度资源'], ['rstu6', '索尼资源'], ['kuktxu', '金鹰资源'],
    ['bfvvs', '红牛资源'], ['huyall', '虎牙资源'], ['mzm3u8', '魔爪资源'], ['xluuss', '速播资源'],
    ['ppqrrs', '无尽资源'], ['f0cwe', '豆瓣资源'], ['oag7h', '豆瓣资源'], ['yuglf', '飘零资源'],
    ['dious', '天空资源'], ['ddbbffcdn', '暴风资源'], ['bfllvip', '暴风资源'], ['bfikun', '爱坤采集'],
    ['subokk', '速播资源'], ['qqqrst', '闪电资源'], ['zuidazy', '最大资源'], ['ly166', '爱奇艺资源'],
    ['tix8opu', '茅台资源'], ['kunyu.com.cn', '茅台资源'],
];

var JP_STATIC_CATE = [['1', '电影'], ['2', '电视剧'], ['3', '动漫'], ['4', '综艺'], ['67', '短剧']];
var JP_AREA_VALS = [['全部', ''], ['国产', '1'], ['中国香港', '3'], ['中国台湾', '6'], ['美国', '5'], ['韩国', '18'], ['日本', '2']];
var JP_YEAR_VALS = [['全部', ''], ['2026', '162'], ['2025', '107'], ['2024', '119'], ['2023', '153'], ['2022', '101'], ['2021', '118'], ['2020', '16'], ['2019', '7'], ['2018', '2'], ['2017', '3'], ['2016', '22']];
var JP_SORT_VALS = [['全部', ''], ['热门', 'hot'], ['更新', 'update'], ['评分', 'rating']];
var JP_TYPE_VALS = [['全部', ''], ['剧情', '1'], ['爱情', '2'], ['动画', '3'], ['喜剧', '4'], ['战争', '5'], ['歌舞', '6'], ['古装', '7'], ['奇幻', '8'], ['冒险', '9'], ['动作', '10'], ['科幻', '11'], ['悬疑', '12'], ['犯罪', '13'], ['家庭', '14'], ['传记', '15'], ['运动', '16'], ['惊悚', '18'], ['短片', '20'], ['历史', '21'], ['音乐', '22'], ['西部', '23'], ['武侠', '24'], ['恐怖', '25']];

// ---------------- 状态 ----------------
var jpState = {
    host: '',
    hostReady: false,
    imghost: '',
    imgTried: false,
    playRef: '',
    catCache: null,
    catTs: 0,
    txtCache: { ts: 0, doms: [] },
};

function jpEscToken(v) {
    v = String(v || '').replace(/\$/g, ' ').replace(/#/g, ' ').trim();
    return v || '播放';
}

function jpBadTitle(nm) {
    nm = String(nm || '');
    for (var i = 0; i < JP_TITLE_REMOVE.length; i++) if (nm.indexOf(JP_TITLE_REMOVE[i]) >= 0) return true;
    return false;
}

// ---------------- 传输 ----------------
function jpReq(url, timeoutMs) {
    return __req(url, { method: 'GET', headers: { 'User-Agent': JP_UA } }, timeoutMs || 12000)
        .then(function (r) {
            if (!r || (r.code && r.code !== 200)) return {};
            try { return JSON.parse(r.content); } catch (e) { return {}; }
        })
        .catch(function () { return {}; });
}

function jpTxtHosts() {
    var now = Date.now();
    if (jpState.txtCache.doms.length && now - jpState.txtCache.ts < 600000) return Promise.resolve(jpState.txtCache.doms);
    var out = [];
    var tpls = [
        'https://dns.alidns.com/resolve?name=' + JP_TXT_NAME + '&type=TXT',
        'https://dns.google/resolve?name=' + JP_TXT_NAME + '&type=TXT',
    ];
    var chain = Promise.resolve();
    return tpls.reduce(function (p, tpl) {
        return p.then(function () {
            if (out.length) return null;
            return jpReq(tpl, 7000).then(function (j) {
                var ans = (j && j.Answer) || [];
                for (var i = 0; i < ans.length; i++) {
                    var v = String(ans[i].data || '').replace(/^"|"$/g, '').replace(/\\"/g, '"');
                    var parts = v.split(/[,，;；\s]+/);
                    for (var k = 0; k < parts.length; k++) {
                        var p2 = parts[k].trim().replace(/^"|"$/g, '').replace(/\.$/, '').toLowerCase();
                        if (/^[a-z0-9][a-z0-9.\-]*\.[a-z]{2,}$/.test(p2) && out.indexOf(p2) < 0) out.push(p2);
                    }
                }
            });
        });
    }, chain).then(function () {
        if (out.length) { jpState.txtCache.ts = Date.now(); jpState.txtCache.doms = out; }
        return out;
    });
}

function jpAlive(base) {
    return __req(base + '/api/v2/settings/resourceDomainConfig', { method: 'GET', headers: { 'User-Agent': JP_UA } }, 4000)
        .then(function (r) { return r && (!r.code || r.code === 200); })
        .catch(function () { return false; });
}

function jpPickHost() {
    return jpTxtHosts().then(function (doms) {
        var cands = [];
        if (doms.length) {
            for (var ri = 0; ri < JP_HOST_ROUNDS.length; ri++) {
                var sch = JP_HOST_ROUNDS[ri][0], pre = JP_HOST_ROUNDS[ri][1];
                for (var di = 0; di < doms.length; di++) cands.push(sch + '://' + pre + doms[di]);
            }
        }
        // 已知存活域垫在动态池前（2026-12-31 实测唯一存活）
        cands = ['http://www.zxfmj.com', 'https://www.zxfmj.com', JP_DEFAULT_HOST].concat(cands);
        return cands.reduce(function (p, base) {
            return p.then(function (hit) {
                if (hit) return hit;
                return jpAlive(base).then(function (ok) { return ok ? base : null; });
            });
        }, Promise.resolve(null));
    }).then(function (hit) { return hit || JP_DEFAULT_HOST; });
}

function jpEnsureHost() {
    if (jpState.hostReady) return Promise.resolve(jpState.host);
    jpState.hostReady = true;
    return jpPickHost().then(function (h) { jpState.host = h; return h; })
        .catch(function () { jpState.host = JP_DEFAULT_HOST; return JP_DEFAULT_HOST; });
}

function jpGet(path) {
    return jpEnsureHost().then(function () {
        var url = path.indexOf('http') === 0 ? path : (jpState.host + path);
        return jpReq(url);
    });
}

// ---------------- 图床 ----------------
function jpPicOf(it) {
    var p = it && (it.path || it.tvimg || it.thumbnail || it.cover_image) || '';
    p = String(p || '');
    if (!p) return '';
    if (p.indexOf('http') === 0) return p;
    if (p.charAt(0) !== '/') p = '/' + p;
    return (jpState.imghost || JP_FALLBACK_IMG) + p;
}

function jpInitImg() {
    if (jpState.imgTried) return Promise.resolve();
    jpState.imgTried = true;
    return jpGet('/api/v2/settings/resourceDomainConfig').then(function (d) {
        var dom = d && d.data && d.data.imgDomain || '';
        var doms = String(dom).split(',').map(function (x) { return x.trim(); }).filter(Boolean);
        if (!doms.length) return null;
        // 最后一个域名实测最易通，放最前
        if (doms.length > 1) { var last = doms[doms.length - 1]; doms = [last].concat(doms.slice(0, -1)); }
        return doms.reduce(function (p, dm) {
            return p.then(function (hit) {
                if (hit) return hit;
                return __req('https://' + dm + '/', { method: 'GET', headers: { 'User-Agent': JP_UA } }, 4000)
                    .then(function (r) { return (r && (!r.code || r.code === 200)) ? 'https://' + dm : null; })
                    .catch(function () { return null; });
            });
        }, Promise.resolve(null)).then(function (hit) {
            jpState.imghost = hit || ('https://' + doms[0]);
            return null;
        });
    }).catch(function () { return null; });
}

// ---------------- 分类/筛选 ----------------
function jpCategories() {
    var now = Date.now();
    if (jpState.catCache && now - jpState.catTs < 600000) return Promise.resolve(jpState.catCache);
    return jpGet('/api/v2/settings/homeCategory').then(function (d) {
        var out = [];
        var arr = (d && d.data) || [];
        for (var i = 0; i < arr.length; i++) {
            var it = arr[i];
            var tid = String((it && it.id) || ''), nm = String((it && it.name) || '');
            if (!tid || !nm) continue;
            if (/推荐|首页/.test(nm)) continue;
            out.push({ type_id: tid, type_name: nm });
        }
        if (!out.length) out = JP_STATIC_CATE.map(function (x) { return { type_id: x[0], type_name: x[1] }; });
        jpState.catCache = out; jpState.catTs = now;
        return out;
    });
}

function jpGrp(key, name, pairs) {
    return { key: key, name: name, value: pairs.map(function (x) { return { n: x[0], v: x[1] }; }) };
}

function jpFilters(cls) {
    var base = [jpGrp('cateId', '分类', JP_TYPE_VALS), jpGrp('area', '地区', JP_AREA_VALS),
                jpGrp('year', '年份', JP_YEAR_VALS), jpGrp('sort', '排序', JP_SORT_VALS)];
    var out = {};
    for (var i = 0; i < cls.length; i++) {
        var tid = String(cls[i].type_id);
        if (tid === '99') continue;
        var g = base.map(function (x) { return JSON.parse(JSON.stringify(x)); });
        if (tid === '2') g[1] = jpGrp('area', '地区', JP_AREA_VALS.filter(function (x) { return x[1] !== '1'; }));
        out[tid] = g;
    }
    return out;
}

// ---------------- 条目 ----------------
function jpIsShortItem(it) {
    if (!it) return false;
    if (String(it.category_id || '') === '67' || String(it.cate_id || '') === '67') return true;
    if (String(it.type || '') === '2' && String(it.top_category || '').indexOf('短剧') >= 0) return true;
    if (it.top_category && typeof it.top_category === 'object' && String(it.top_category.id || '') === '67') return true;
    var keys = ['res_categories', 'types', 'categories'];
    for (var k = 0; k < keys.length; k++) {
        var arr = it[keys[k]] || [];
        if (!Array.isArray(arr)) continue;
        for (var i = 0; i < arr.length; i++) {
            var c = arr[i];
            if (c && typeof c === 'object') {
                if (String(c.id || '') === '67' || String(c.name || c.title || '').indexOf('短剧') >= 0) return true;
            } else if (String(c) === '67' || String(c).indexOf('短剧') >= 0) return true;
        }
    }
    return false;
}

function jpRows(d) {
    var out = [];
    var arr = (d && d.data) || [];
    for (var i = 0; i < arr.length; i++) {
        var it = arr[i];
        if (!it || typeof it !== 'object') continue;
        var nm = String(it.title || '');
        if (!nm || jpBadTitle(nm)) continue;
        var vid = String(it.id || '');
        if (jpIsShortItem(it)) vid += '@67';
        out.push({ vod_id: vid, vod_name: nm, vod_pic: jpPicOf(it), vod_remarks: String(it.mask || '') });
    }
    return out;
}

function jpJoin(v) {
    function one(x) {
        if (x && typeof x === 'object') return String(x.title || x.name || x.value || '');
        return String(x || '');
    }
    if (Array.isArray(v)) return v.map(one).filter(Boolean).join(', ');
    return one(v);
}

function jpHomeVodInner() {
    return jpGet('/api/slide/list?pos_id=88').then(function (d) {
        var out = [];
        var arr = (d && d.data) || [];
        for (var i = 0; i < arr.length; i++) {
            var it = arr[i];
            if (!it || typeof it !== 'object') continue;
            var jid = it.jump_id, nm = String(it.title || '');
            if (!jid || jpBadTitle(nm)) continue;
            out.push({ vod_id: String(jid), vod_name: nm || '未知标题', vod_pic: jpPicOf(it), vod_remarks: '' });
        }
        return out;
    });
}

// ---------------- 壳接口 ----------------
function jpHome() {
    return Promise.all([jpCategories(), jpInitImg(), jpHomeVodInner()]).then(function (rs) {
        var cls = rs[0], vods = rs[2];
        return JSON.stringify({ class: cls, filters: jpFilters(cls), list: vods });
    });
}

function jpHomeVod() {
    return jpHomeVodInner().then(function (vods) { return JSON.stringify({ list: vods }); });
}

function jpCategory(tid, pg, filter, extend) {
    extend = extend || {};
    var page = Math.max(1, parseInt(pg) || 1);
    tid = String(tid || '');
    var p;
    if (tid === '99') {
        p = jpGet('/api/dyTag/tpl2_data?id=70&page=' + page).then(jpRows);
    } else {
        p = jpGet('/api/crumb/list?fcate_pid=' + tid + '&category_id=&area=' + encodeURIComponent(extend.area || '') +
            '&year=' + encodeURIComponent(extend.year || '') + '&type=' + encodeURIComponent(extend.cateId || '') +
            '&sort=' + encodeURIComponent(extend.sort || '') + '&page=' + page).then(jpRows);
    }
    return Promise.all([p, jpInitImg()]).then(function (rs) {
        var videos = rs[0];
        var pagecount = videos.length ? page + 1 : Math.max(1, page - 1);
        return JSON.stringify({ list: videos, page: page, pagecount: pagecount, limit: videos.length || JP_PAGE_SIZE, total: videos.length });
    });
}

function jpDetail(ids) {
    var vid = String((ids && ids[0]) || ids || '');
    if (!vid) return Promise.resolve(JSON.stringify({ list: [] }));
    var isShort = vid.slice(-3) === '@67';
    var pGet = isShort ? jpGet('/api/detail?vid=' + vid.slice(0, -3)) : jpGet('/api/video/detailv2?id=' + vid);
    return Promise.all([pGet, jpInitImg()]).then(function (rs) {
        var d = rs[0];
        var res = (d && d.data) || {};
        if (!res || typeof res !== 'object') return JSON.stringify({ list: [] });
        var groups = [];
        if (isShort) {
            var pl = res.playlist || res.video_list || res.episodes || [];
            if (pl && !Array.isArray(pl) && typeof pl === 'object') pl = pl.list || [];
            var eps = [];
            if (Array.isArray(pl)) {
                for (var i = 0; i < pl.length; i++) {
                    var ep = pl[i];
                    if (!ep || typeof ep !== 'object') continue;
                    var nm = ep.title || ep.episode_title || ep.episode || (ep.weight ? ('第' + ep.weight + '集') : ('第' + (i + 1) + '集'));
                    var u = ep.url || ep.video_url || ep.play_url || ep.playUrl || res.url || '';
                    if (u && String(u).indexOf('ftp://') !== 0) eps.push(jpEscToken(nm) + '$' + u);
                }
            }
            if (eps.length) groups.push(['短剧', eps]);
        } else {
            var buckets = [res.vip_source_list_source || [], res.source_list_source || []];
            for (var b = 0; b < buckets.length; b++) {
                if (!Array.isArray(buckets[b])) continue;
                for (var bi = 0; bi < buckets[b].length; bi++) {
                    var item = buckets[b][bi];
                    if (!item || typeof item !== 'object') continue;
                    var form = String(item.name || '未知线路');
                    var lowForm = form.toLowerCase(), skip = false;
                    for (var w = 0; w < JP_LINE_REMOVE.length; w++) if (lowForm.indexOf(JP_LINE_REMOVE[w]) >= 0) skip = true;
                    if (skip) continue;
                    var urls = [];
                    var sl = item.source_list || [];
                    for (var si = 0; si < sl.length; si++) {
                        var s = sl[si];
                        if (!s || typeof s !== 'object') continue;
                        if (s.source_name && s.url) urls.push(jpEscToken(s.source_name) + '$' + s.url);
                    }
                    if (urls.length) groups.push([form, urls]);
                }
            }
        }
        // 磁力 / M3U8 通道
        var chan = [['ftp_list', '磁力线路'], ['m3u8_list', 'M3U8线路']];
        for (var c = 0; c < chan.length; c++) {
            var lst = res[chan[c][0]] || [];
            if (!Array.isArray(lst) || !lst.length) continue;
            var urls2 = [];
            for (var li = 0; li < lst.length; li++) {
                var s2 = lst[li], u2, nm2;
                if (s2 && typeof s2 === 'object') {
                    u2 = s2.url || '';
                    nm2 = s2.title || s2.source_name || s2.name || ('第' + (li + 1) + '集');
                } else { u2 = String(s2); nm2 = '第' + (li + 1) + '集'; }
                if (u2) urls2.push(jpEscToken(nm2) + '$' + u2);
            }
            if (urls2.length) groups.push([chan[c][1], urls2]);
        }
        // LINE_ORDER 排序 + CDN 名映射 + 同名去重
        function pri(nm) {
            var low = String(nm).toLowerCase();
            for (var i = 0; i < JP_LINE_ORDER.length; i++) if (low.indexOf(JP_LINE_ORDER[i]) >= 0) return i;
            return 999;
        }
        groups.sort(function (a, b) { return pri(a[0]) - pri(b[0]); });
        var seen = {}, g2 = [];
        for (var gi = 0; gi < groups.length; gi++) {
            var nm3 = groups[gi][0], urls3 = groups[gi][1];
            var blob = urls3.slice(0, 3).map(function (u) { return (u.split('$')[1] || '').toLowerCase(); }).join(' ');
            for (var m = 0; m < JP_CDN_MAP.length; m++) {
                if (blob.indexOf(JP_CDN_MAP[m][0]) >= 0) { nm3 = JP_CDN_MAP[m][1]; break; }
            }
            if (seen[nm3]) continue;
            seen[nm3] = 1;
            g2.push([nm3, urls3]);
        }
        // 线路质量排序：1080P 表 + 720P 追加
        var rank = {};
        JP_LINE_HI.forEach(function (n, i) { rank[n] = i; });
        JP_LINE_720.forEach(function (n, i) { rank[n] = 100 + i; });
        var hi = g2.filter(function (g) { return rank[g[0]] !== undefined && rank[g[0]] < 100; });
        var l720 = g2.filter(function (g) { return rank[g[0]] >= 100; });
        if (hi.length) {
            g2 = l720.length ? hi.concat(l720) : hi;
        } else if (l720.length) {
            g2 = l720;
        }
        g2.sort(function (a, b) { return (rank[a[0]] !== undefined ? rank[a[0]] : 999) - (rank[b[0]] !== undefined ? rank[b[0]] : 999); });
        var vod = {
            vod_id: vid,
            vod_name: String(res.title || '未知标题'),
            vod_year: String(res.year || ''),
            vod_area: String(res.area || ''),
            vod_remarks: String(res.mask || ''),
            vod_actor: jpJoin(res.actors),
            vod_director: jpJoin(res.directors),
            vod_content: String(res.description || ''),
            vod_pic: jpPicOf(res),
            vod_tag: jpJoin(res.types),
            type_name: jpJoin(res.top_category),
            vod_play_from: g2.map(function (g) { return g[0].replace('常规线路', '边下边播'); }).join('$$$'),
            vod_play_url: g2.map(function (g) { return g[1].join('#'); }).join('$$$'),
        };
        return JSON.stringify({ list: [vod] });
    });
}

function jpSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    return jpInitImg().then(function () {
        return jpGet('/api/v2/search/videoV2?key=' + encodeURIComponent(String(wd || '')) + '&category_id=88&page=' + page + '&pageSize=' + JP_PAGE_SIZE);
    }).then(function (d) {
        var rows = (d && d.data) || [];
        if (!Array.isArray(rows) && rows && typeof rows === 'object') rows = rows.list || [];
        var list = [];
        for (var i = 0; i < rows.length; i++) {
            var it = rows[i];
            if (!it || typeof it !== 'object') continue;
            var nm = String(it.title || '');
            if (!nm || jpBadTitle(nm)) continue;
            list.push({
                vod_id: String(it.id || '') + (jpIsShortItem(it) ? '@67' : ''),
                vod_name: nm, vod_pic: jpPicOf(it),
                vod_remarks: String(it.mask || ''),
                vod_content: String(it.description || ''),
            });
        }
        var pc = list.length < JP_PAGE_SIZE ? page : page + 1;
        return JSON.stringify({ list: list, page: page, pagecount: pc, limit: JP_PAGE_SIZE, total: list.length });
    });
}

function jpPlayHeader() {
    if (jpState.playRef) return { 'User-Agent': JP_UA, 'Referer': jpState.playRef };
    var er = 'www.jianpian.com';
    return jpGet('/api/appAuthConfig').then(function (cfg) {
        var v = cfg && cfg.data && cfg.data.er;
        if (v && String(v).trim()) er = String(v).trim();
    }).catch(function () { }).then(function () {
        jpState.playRef = er.indexOf('http') === 0 ? er : ('https://' + er.replace(/\/+$/, '') + '/');
        return { 'User-Agent': JP_UA, 'Referer': jpState.playRef };
    });
}

function jpPlay(flag, id, vipFlags) {
    var u = String(id || '');
    // 部分壳传 "集名$token"，剥前缀（前缀含 URL 特征字符则不剥）
    if (u.indexOf('$') >= 0) {
        var idx = u.lastIndexOf('$');
        var head = u.slice(0, idx), tail = u.slice(idx + 1);
        if (head && head.length <= 40 && !/[:\/?&=]/.test(head)) u = tail;
    }
    if (u.indexOf('ftp://') === 0) {
        return Promise.resolve(JSON.stringify({ parse: 1, playUrl: '', url: u, header: '' }));
    }
    return jpPlayHeader().then(function (hdr) {
        return JSON.stringify({ parse: 0, playUrl: '', url: u, header: hdr });
    });
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: jpHome,
    homeVod: jpHomeVod,
    category: jpCategory,
    detail: jpDetail,
    search: jpSearch,
    play: jpPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
