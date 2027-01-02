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

// ppnix.js —— CupO-X 猫源（移植自 py/[高清]ppnix.py，2027-01-01）
// www.ppnix.com HTML 抓站：分类 URL 固定 5 段（类型-国家-年代-页码-排序，页码 0 基），
// 详情内联脚本 m3u8=[...] 即选集列表；取流 /info/m3u8/{id}/{param}.m3u8。
// 无 localProxy：直连原 m3u8 + adblock:0（防壳代理改写坏相对 KEY 路径）。
// 限制：py 版靠代理把 m3u8 AES KEY 裁 16 字节 + 分片 host 换 CDN；CupO-X 直连时
//   分片跟 ipfs 两跳 301 较慢；KEY 32B 在 WebCrypto 系播放器可播（AES-256 巧合匹配），
//   ExoPlayer 系可能解不出 —— 播放可靠性取决于宿主播放器。

var PX_HOST = 'https://www.ppnix.com';
var PX_LANG = 'cn';
var PX_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';
var PX_PAGE_SIZE = 24;

var PX_CATEGORIES = [{ type_id: 'movie', type_name: '电影' }, { type_id: 'tv', type_name: '电视剧' }];
var PX_HOME_CLASSES = [
    { type_id: 'home_movie_now', type_name: '正在上映(电影)' },
    { type_id: 'home_rank_month', type_name: '本月排行榜' },
    { type_id: 'home_movie_hot', type_name: '热门电影' },
    { type_id: 'home_movie_rank', type_name: '电影排行榜' },
    { type_id: 'home_tv_hot', type_name: '热门电视剧' },
    { type_id: 'home_tv_rank', type_name: '电视剧排行榜' },
];
var PX_HOME_SECTIONS = {
    home_movie_now: '正在上映', home_rank_month: '本月排行榜',
    home_movie_hot: '热门电影', home_movie_rank: '电影排行榜',
    home_tv_hot: '热门电视剧', home_tv_rank: '电视剧排行榜',
};
var PX_GENRES = ['全部', '剧情', '喜剧', '动作', '惊悚', '爱情', '犯罪', '冒险', '恐怖', '悬疑', '奇幻', '科幻', '动画', '战争', '传记', '历史', '家庭', '音乐', '同性', '纪录片', '歌舞', '运动', '古装', '灾难', '武侠', '西部', '儿童', '短片', '黑色电影', '戏曲'];
var PX_AREAS = ['全部', '美国', '英国', '日本', '中国大陆', '法国', '中国香港', '韩国', '德国', '加拿大', '意大利', '西班牙', '澳大利亚', '台湾', '印度', '比利时', '瑞典', '泰国', '爱尔兰', '丹麦', '俄罗斯', '墨西哥', '瑞士', '新加坡', '挪威', '荷兰', '新西兰', '芬兰', '波兰', '巴西', '西德', '南非', '不丹'];
var PX_YEARS = ['全部'].concat((function () { var a = []; for (var y = 2026; y >= 1915; y--) a.push(String(y)); return a; })());
var PX_BYS = [{ n: '按时间排序', v: 'newstime' }, { n: '按人气排序', v: 'onclick' }, { n: '按评分排序', v: 'rating' }];

var PX_RE_ITEM = /<li>\s*<a href="(?<url>\/(?:cn\/|tw\/)?(?<kind>movie|tv)\/(?<id>\d+)\.html)"[^>]*class="thumbnail"[^>]*>(?:<img[^>]*src="(?<pic>[^"]*)"[^>]*>)?[\s\S]*?<h2>\s*<a[^>]*>(?<name>[^<]*)<\/a>\s*<\/h2>(?:<footer>[\s\S]*?<span class="rate">(?<rate>[^<]*)<\/span>[\s\S]*?<\/footer>)?/g;
var PX_RE_STAR = /<span class="star star(\d+)">/;
var PX_RE_RANK = /<li>\s*<span>(?<rank>\d+)<\/span>\s*<h2>\s*<a href="(?<url>\/(?:cn\/|tw\/)?(?<kind>movie|tv)\/(?<id>\d+)\.html)"[^>]*>(?<name>[^<]*)<\/a>\s*<\/h2>(?:\s*<time>(?<date>[^<]*)<\/time>)?/g;

function pxStrip(s) {
    return String(s || '').replace(/<[^>]+>/g, ' ').replace(/&nbsp;|&amp;/g, ' ').replace(/\s+/g, ' ').trim();
}

function pxGet(url, retries, referer) {
    retries = retries || 2;
    var hdr = { 'User-Agent': PX_UA, 'Referer': referer || (PX_HOST + '/' + PX_LANG + '/') };
    var i = 0;
    function once() {
        return __req(url, { method: 'GET', headers: hdr }, 8000).then(function (r) {
            if (r && r.code === 200 && r.content) return r.content;
            return '';
        }).catch(function () { return ''; });
    }
    function loop() {
        return once().then(function (html) {
            if (html) return html;
            if (i < retries) { i++; return loop(); }
            return '';
        });
    }
    return loop();
}

function pxParseItems(html) {
    var out = [], seen = {};
    if (!html) return out;
    var m;
    PX_RE_ITEM.lastIndex = 0;
    while ((m = PX_RE_ITEM.exec(html)) !== null) {
        var vid = m.groups.kind + '_' + m.groups.id;
        if (seen[vid]) continue;
        seen[vid] = 1;
        var rate = pxStrip(m.groups.rate || '');
        if (!rate) {
            var sm = PX_RE_STAR.exec(m[0]);
            if (sm) rate = sm[1];
        }
        out.push({
            vod_id: vid, vod_name: pxStrip(m.groups.name), vod_pic: m.groups.pic || '',
            vod_remarks: rate ? ('评分 ' + rate) : '',
        });
    }
    PX_RE_RANK.lastIndex = 0;
    while ((m = PX_RE_RANK.exec(html)) !== null) {
        var vid2 = m.groups.kind + '_' + m.groups.id;
        if (seen[vid2]) continue;
        seen[vid2] = 1;
        var date = (m.groups.date || '').trim();
        out.push({
            vod_id: vid2, vod_name: pxStrip(m.groups.name), vod_pic: '',
            vod_remarks: ('NO.' + m.groups.rank) + (date ? (' · ' + date) : ''),
        });
    }
    return out;
}

function pxPicMap(html) {
    var map = {};
    pxParseItems(html).forEach(function (it) { if (it.vod_pic) map[it.vod_id] = it.vod_pic; });
    return map;
}

function pxPageCount(html) {
    if (!html) return 1;
    var re = /<li><a href="([^"]+)">尾页<\/a><\/li>/g;
    var m;
    while ((m = re.exec(html)) !== null) {
        var nums = String(m[1]).match(/-(\d+)-\.html/g);
        if (nums && nums.length) {
            var tail = nums[nums.length - 1].match(/-(\d+)-\.html/);
            if (tail) return parseInt(tail[1]) + 1;
        }
    }
    var all = [], re2 = /<li[^>]*><a href="[^"]*?-(\d+)-\.html"/g, mm;
    while ((mm = re2.exec(html)) !== null) all.push(parseInt(mm[1]));
    if (all.length) return Math.max.apply(null, all) + 1;
    return 1;
}

function pxCatUrl(tid, genre, area, year, by, page) {
    // 固定 5 段：类型-国家-年代-页码-排序；页码 0 基，第 1 页留空
    var segs = [genre || '', area || '', year || ''];
    segs.push(page > 1 ? String(page - 1) : '');
    segs.push(by || '');
    return PX_HOST + '/' + PX_LANG + '/' + tid + '/' + segs.join('-') + '.html';
}

function pxDetailUrl(kind, vid) {
    return PX_HOST + '/' + PX_LANG + '/' + kind + '/' + vid + '.html';
}

function pxFiltersFor() {
    return [
        { key: 'genre', name: '类型', value: PX_GENRES.map(function (g) { return { n: g, v: g === '全部' ? '' : g }; }) },
        { key: 'area', name: '国家', value: PX_AREAS.map(function (a) { return { n: a, v: a === '全部' ? '' : a }; }) },
        { key: 'year', name: '年代', value: PX_YEARS.map(function (y) { return { n: y, v: y === '全部' ? '' : y }; }) },
        { key: 'by', name: '排序', value: PX_BYS.map(function (b) { return { n: b.n, v: b.v }; }) },
    ];
}

function pxHome() {
    var classes = PX_CATEGORIES.concat(PX_HOME_CLASSES);
    var filters = {};
    PX_CATEGORIES.forEach(function (c) { filters[c.type_id] = pxFiltersFor(); });
    return Promise.resolve(JSON.stringify({ class: classes, filters: filters }));
}

function pxHomeVod() {
    return pxGet(PX_HOST + '/' + PX_LANG + '/').then(function (html) {
        if (!html) return JSON.stringify({ list: [] });
        var blocks = {}, picMap = null;
        var parts = html.split(/<h3>([\s\S]*?)<\/h3>/);
        for (var i = 1; i < parts.length - 1; i += 2) {
            var title = pxStrip(parts[i]);
            var items = pxParseItems(parts[i + 1]);
            if (items.length) blocks[title] = items;
        }
        var out = [];
        for (var hid in PX_HOME_SECTIONS) {
            var its = blocks[PX_HOME_SECTIONS[hid]] || [];
            for (var k = 0; k < its.length; k++) {
                var v = its[k];
                if (!v.vod_pic) {
                    if (picMap === null) picMap = pxPicMap(html);
                    v.vod_pic = picMap[v.vod_id] || '';
                }
                out.push(v);
            }
        }
        return JSON.stringify({ list: out });
    });
}

function pxCategory(tid, pg, filter, extend) {
    extend = extend || {};
    var page = Math.max(1, parseInt(pg) || 1);
    var picked = (extend.genre || extend.area || extend.year || extend.by) ? true : false;
    // 首页板块 tab：站点固定列表，本身不可筛
    if (PX_HOME_SECTIONS[tid] && !picked) {
        return pxGet(PX_HOST + '/' + PX_LANG + '/').then(function (html) {
            if (!html) return JSON.stringify({ list: [], page: page, pagecount: 1, limit: PX_PAGE_SIZE });
            var parts = html.split(/<h3>([\s\S]*?)<\/h3>/);
            var items = [], picMap = null;
            for (var i = 1; i < parts.length - 1; i += 2) {
                if (pxStrip(parts[i]) === PX_HOME_SECTIONS[tid]) {
                    items = pxParseItems(parts[i + 1]);
                    break;
                }
            }
            if (items.some(function (it) { return !it.vod_pic; })) {
                picMap = pxPicMap(html);
                items.forEach(function (it) { if (!it.vod_pic) it.vod_pic = picMap[it.vod_id] || ''; });
            }
            return JSON.stringify({ list: items, page: page, pagecount: 1, limit: PX_PAGE_SIZE });
        });
    }
    var catTid = (PX_HOME_SECTIONS[tid]) ? (tid.indexOf('tv') >= 0 ? 'tv' : 'movie') : tid;
    if (catTid !== 'movie' && catTid !== 'tv') catTid = 'movie';
    var url = pxCatUrl(catTid, extend.genre, extend.area, extend.year, extend.by, page);
    return pxGet(url).then(function (html) {
        if (!html) return pxGet(pxCatUrl(catTid, '', '', '', '', page)).then(function (h2) {
            var items = pxParseItems(h2);
            return JSON.stringify({ list: items, page: page, pagecount: pxPageCount(h2), limit: PX_PAGE_SIZE });
        });
        var items = pxParseItems(html);
        return JSON.stringify({ list: items, page: page, pagecount: pxPageCount(html), limit: PX_PAGE_SIZE });
    });
}

function pxField(html, label) {
    var re = new RegExp('<div class="product-excerpt">\\s*' + label + '[:：]\\s*<span>([\\s\\S]*?)<\\/span>');
    var m = html.match(re);
    return m ? pxStrip(m[1]) : '';
}

function pxSearchVodFallback(num, kind, name, pic) {
    var params = kind === 'movie' ? ['1080P'] : ['1'];
    var eps = [];
    for (var i = 0; i < params.length; i++) {
        var p = params[i];
        eps.push((p === '1080P' ? '正片' : ('第' + p + '集')) + '$' + kind + '_' + num + '_' + p);
    }
    return {
        vod_id: kind + '_' + num, vod_name: name || num, vod_pic: pic || '',
        vod_remarks: '详情受风控限制',
        vod_play_from: 'PPnix', vod_play_url: eps.join('#'),
    };
}

function pxDetail(ids) {
    var vid = String(Array.isArray(ids) ? ids[0] : ids || '').trim();
    if (!vid) return Promise.resolve(JSON.stringify({ list: [] }));
    var kind = 'movie', num = vid;
    if (vid.indexOf('_') >= 0) {
        var segs = vid.split('_');
        kind = segs[0]; num = segs.slice(1).join('_');
    }
    if (kind !== 'movie' && kind !== 'tv') kind = 'movie';
    return pxGet(pxDetailUrl(kind, num), 3).then(function (html) {
        if (!html || html.indexOf('product-title') < 0) {
            // 风控拦截 → 搜索页兜底
            return pxGet(PX_HOST + '/' + PX_LANG + '/search/' + encodeURIComponent(num) + '--.html', 1)
                .then(function (sh) {
                    var name = num, pic = '';
                    var its = pxParseItems(sh);
                    for (var i = 0; i < its.length; i++) {
                        if (its[i].vod_id === kind + '_' + num) { name = its[i].vod_name || num; pic = its[i].vod_pic; break; }
                    }
                    return JSON.stringify({ list: [pxSearchVodFallback(num, kind, name, pic)] });
                });
        }
        var mv = html.match(/m3u8\s*=\s*\[([\s\S]*?)\]/);
        var params = [];
        if (mv) {
            var re = /['"]([^'"]*)['"]/g, m2;
            while ((m2 = re.exec(mv[1])) !== null) if (m2[1] !== '') params.push(m2[1]);
        }
        if (!params.length) params = kind === 'movie' ? ['1080P'] : ['1'];
        var title = '';
        var mt = html.match(/<h1 class="product-title">([\s\S]*?)<\/h1>/);
        if (mt) {
            var raw = mt[1]
                .replace(/<span class="star[^"]*"><\/span>/g, '')
                .replace(/<span class="rate">[^<]*<\/span>/g, '')
                .replace(/<span>\(\d{4}\)<\/span>/g, '');
            title = pxStrip(raw);
        }
        var mp = html.match(/<header class="product-header"><img[^>]*src="([^"]*)"/);
        var pic = mp ? mp[1] : '';
        var mr = html.match(/<span class="rate">([^<]*)<\/span>/);
        var rate = mr ? mr[1].trim() : '';
        var my = html.match(/product-title">[\s\S]*?<span>\((\d{4})\)<\/span>/);
        var year = my ? my[1] : '';
        var remark = rate ? ('评分 ' + rate) : '';
        if (year) remark += (remark ? ' ' : '') + year;
        var eps = [];
        for (var i2 = 0; i2 < params.length; i2++) {
            var p = params[i2];
            eps.push((p === '1080P' ? '正片' : ('第' + p + '集')) + '$' + kind + '_' + num + '_' + p);
        }
        var vod = {
            vod_id: vid,
            vod_name: title || num,
            vod_pic: pic,
            vod_remarks: remark,
            vod_year: year,
            vod_director: pxField(html, '导演'),
            vod_actor: pxField(html, '主演').replace(/ \/ /g, ','),
            vod_area: pxField(html, '国家'),
            vod_class: pxField(html, '类型').replace(/ \/ /g, ','),
            vod_content: pxField(html, '简介'),
            vod_play_from: 'PPnix',
            vod_play_url: eps.join('#'),
        };
        return JSON.stringify({ list: [vod] });
    });
}

function pxSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    var url = PX_HOST + '/' + PX_LANG + '/search/' + encodeURIComponent(String(wd || '').trim()) + '--.html';
    return pxGet(url, 2).then(function (html) {
        var items = pxParseItems(html);
        // 搜索页不带分页，一次给全部结果
        return JSON.stringify({ list: items, page: page, pagecount: 1, limit: PX_PAGE_SIZE });
    });
}

function pxPlay(flag, id, vipFlags) {
    var rid = String(id || '');
    if (rid.indexOf('$') >= 0) {
        var idx$ = rid.lastIndexOf('$');
        var head = rid.slice(0, idx$), tail = rid.slice(idx$ + 1);
        if (head && head.length <= 40 && !/[:\/?&=]/.test(head)) rid = tail;
    }
    var parts = rid.split('_');
    var kind = parts[0] || 'movie';
    var num = parts[1] || '';
    var param = parts[2] || (kind === 'movie' ? '1080P' : '1');
    var m3u8Url = PX_HOST + '/info/m3u8/' + num + '/' + encodeURIComponent(param) + '.m3u8';
    var referer = pxDetailUrl(kind, num);
    var header = { 'User-Agent': PX_UA, 'Referer': referer };
    // 直连原 m3u8；adblock:0 防壳代理改写坏相对 KEY 路径（py 版实机结论）
    return pxGet(m3u8Url, 2, referer).then(function (html) {
        if (!html || html.indexOf('#EXTM3U') < 0) {
            return JSON.stringify({ parse: 0, url: m3u8Url, adblock: 0, header: header });
        }
        return JSON.stringify({ parse: 0, url: m3u8Url, header: header, adblock: 0 });
    });
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: pxHome,
    homeVod: pxHomeVod,
    category: pxCategory,
    detail: pxDetail,
    search: pxSearch,
    play: pxPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
