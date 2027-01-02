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

// 豆瓣.js —— CupO-X 猫源（移植自 py/豆瓣推荐.py，2027-01-01）
// frodo.douban.com 小程序 API：纯 GET + 固定 Referer/UA。
// 豆瓣是影讯库非视频站：只给信息不给播放地址 —— 详情补全字段、播放线路留空，
// 看片用壳的「全网搜索」跳其它源（与 py 版行为一致）。

var DB_API = 'https://frodo.douban.com/api/v2';
var DB_API_KEY = '0ac44ae016490db2204ce0a042db2916';
var DB_UA = 'Mozilla/5.0 (Windows NT 6.1; WOW64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/53.0.2785.143 Safari/537.36 MicroMessenger/7.0.9.501 NetType/WIFI MiniProgramEnv/Windows WindowsWechat';
var DB_REFERER = 'https://servicewechat.com/wx2f9b06c1de1ccfca/84/page-frame.html';
var DB_PIC_SUFFIX = '@Referer=https://api.douban.com/@User-Agent=Mozilla/5.0%20(Windows%20NT%2010.0;%20Win64;%20x64)%20AppleWebKit/537.36%20(KHTML,%20like%20Gecko)%20Chrome/113.0.0.0%20Safari/537.36';

var DB_HEADER = { 'Referer': DB_REFERER, 'User-Agent': DB_UA };

var DB_FILTERS = {
    'hot_movie': [
        { key: 'sort', name: '排序', value: [{ n: '热度', v: 'recommend' }, { n: '最新', v: 'time' }, { n: '评分', v: 'rank' }] },
        { key: 'area', name: '地区', value: [{ n: '全部', v: '全部' }, { n: '华语', v: '华语' }, { n: '欧美', v: '欧美' }, { n: '韩国', v: '韩国' }, { n: '日本', v: '日本' }] },
    ],
    'tv_hot': [
        { key: 'type', name: '分类', value: [{ n: '综合', v: 'tv_hot' }, { n: '国产剧', v: 'tv_domestic' }, { n: '欧美剧', v: 'tv_american' }, { n: '日剧', v: 'tv_japanese' }, { n: '韩剧', v: 'tv_korean' }, { n: '动画', v: 'tv_animation' }] },
    ],
    'show_hot': [
        { key: 'type', name: '分类', value: [{ n: '综合', v: 'show_hot' }, { n: '国内', v: 'show_domestic' }, { n: '国外', v: 'show_foreign' }] },
    ],
    'movie': [
        { key: '类型', name: '类型', value: [{ n: '全部类型', v: '' }, { n: '喜剧', v: '喜剧' }, { n: '爱情', v: '爱情' }, { n: '动作', v: '动作' }, { n: '科幻', v: '科幻' }, { n: '动画', v: '动画' }, { n: '悬疑', v: '悬疑' }, { n: '犯罪', v: '犯罪' }, { n: '惊悚', v: '惊悚' }, { n: '冒险', v: '冒险' }, { n: '音乐', v: '音乐' }, { n: '历史', v: '历史' }, { n: '奇幻', v: '奇幻' }, { n: '恐怖', v: '恐怖' }, { n: '战争', v: '战争' }, { n: '传记', v: '传记' }, { n: '歌舞', v: '歌舞' }, { n: '武侠', v: '武侠' }, { n: '灾难', v: '灾难' }, { n: '西部', v: '西部' }, { n: '纪录片', v: '纪录片' }, { n: '短片', v: '短片' }] },
        { key: '地区', name: '地区', value: [{ n: '全部地区', v: '' }, { n: '华语', v: '华语' }, { n: '欧美', v: '欧美' }, { n: '韩国', v: '韩国' }, { n: '日本', v: '日本' }, { n: '中国大陆', v: '中国大陆' }, { n: '美国', v: '美国' }, { n: '中国香港', v: '中国香港' }, { n: '中国台湾', v: '中国台湾' }, { n: '英国', v: '英国' }, { n: '法国', v: '法国' }, { n: '德国', v: '德国' }, { n: '意大利', v: '意大利' }, { n: '西班牙', v: '西班牙' }, { n: '印度', v: '印度' }, { n: '泰国', v: '泰国' }, { n: '俄罗斯', v: '俄罗斯' }, { n: '加拿大', v: '加拿大' }, { n: '澳大利亚', v: '澳大利亚' }, { n: '爱尔兰', v: '爱尔兰' }, { n: '瑞典', v: '瑞典' }, { n: '巴西', v: '巴西' }, { n: '丹麦', v: '丹麦' }] },
        { key: 'sort', name: '排序', value: [{ n: '近期热度', v: 'T' }, { n: '首映时间', v: 'R' }, { n: '高分优先', v: 'S' }] },
        { key: '年代', name: '年代', value: [{ n: '全部年代', v: '' }, { n: '2026', v: '2026' }, { n: '2025', v: '2025' }, { n: '2024', v: '2024' }, { n: '2023', v: '2023' }, { n: '2022', v: '2022' }, { n: '2021', v: '2021' }, { n: '2020', v: '2020' }, { n: '2019', v: '2019' }, { n: '2010年代', v: '2010年代' }, { n: '2000年代', v: '2000年代' }, { n: '90年代', v: '90年代' }, { n: '80年代', v: '80年代' }, { n: '70年代', v: '70年代' }, { n: '60年代', v: '60年代' }, { n: '更早', v: '更早' }] },
    ],
    'tv': [
        { key: '类型', name: '类型', value: [{ n: '不限', v: '' }, { n: '电视剧', v: '电视剧' }, { n: '综艺', v: '综艺' }] },
        { key: '电视剧形式', name: '电视剧形式', value: [{ n: '不限', v: '' }, { n: '喜剧', v: '喜剧' }, { n: '爱情', v: '爱情' }, { n: '悬疑', v: '悬疑' }, { n: '动画', v: '动画' }, { n: '武侠', v: '武侠' }, { n: '古装', v: '古装' }, { n: '家庭', v: '家庭' }, { n: '犯罪', v: '犯罪' }, { n: '科幻', v: '科幻' }, { n: '恐怖', v: '恐怖' }, { n: '历史', v: '历史' }, { n: '战争', v: '战争' }, { n: '动作', v: '动作' }, { n: '冒险', v: '冒险' }, { n: '传记', v: '传记' }, { n: '剧情', v: '剧情' }, { n: '奇幻', v: '奇幻' }, { n: '惊悚', v: '惊悚' }, { n: '灾难', v: '灾难' }, { n: '歌舞', v: '歌舞' }, { n: '音乐', v: '音乐' }] },
        { key: '综艺形式', name: '综艺形式', value: [{ n: '不限', v: '' }, { n: '真人秀', v: '真人秀' }, { n: '脱口秀', v: '脱口秀' }, { n: '音乐', v: '音乐' }, { n: '歌舞', v: '歌舞' }] },
        { key: '地区', name: '地区', value: [{ n: '全部地区', v: '' }, { n: '华语', v: '华语' }, { n: '欧美', v: '欧美' }, { n: '国外', v: '国外' }, { n: '韩国', v: '韩国' }, { n: '日本', v: '日本' }, { n: '中国大陆', v: '中国大陆' }, { n: '中国香港', v: '中国香港' }, { n: '美国', v: '美国' }, { n: '英国', v: '英国' }, { n: '泰国', v: '泰国' }, { n: '中国台湾', v: '中国台湾' }, { n: '意大利', v: '意大利' }, { n: '法国', v: '法国' }, { n: '德国', v: '德国' }, { n: '西班牙', v: '西班牙' }, { n: '俄罗斯', v: '俄罗斯' }, { n: '瑞典', v: '瑞典' }, { n: '巴西', v: '巴西' }, { n: '丹麦', v: '丹麦' }, { n: '印度', v: '印度' }, { n: '加拿大', v: '加拿大' }, { n: '爱尔兰', v: '爱尔兰' }, { n: '澳大利亚', v: 'Australia' }] },
        { key: 'sort', name: '排序', value: [{ n: '近期热度', v: 'T' }, { n: '首播时间', v: 'R' }, { n: '高分优先', v: 'S' }] },
        { key: '年代', name: '年代', value: [{ n: '全部', v: '' }, { n: '2026', v: '2026' }, { n: '2025', v: '2025' }, { n: '2024', v: '2024' }, { n: '2023', v: '2023' }, { n: '2022', v: '2022' }, { n: '2021', v: '2021' }, { n: '2020', v: '2020' }, { n: '2019', v: '2019' }, { n: '2010年代', v: '2010年代' }, { n: '2000年代', v: '2000年代' }, { n: '90年代', v: '90年代' }, { n: '80年代', v: '80年代' }, { n: '70年代', v: '70年代' }, { n: '60年代', v: '60年代' }, { n: '更早', v: '更早' }] },
        { key: '平台', name: '平台', value: [{ n: '全部', v: '' }, { n: '腾讯视频', v: '腾讯视频' }, { n: '爱奇艺', v: '爱奇艺' }, { n: '优酷', v: '优酷' }, { n: '湖南卫视', v: '湖南卫视' }, { n: 'Netflix', v: 'Netflix' }, { n: 'HBO', v: 'HBO' }, { n: 'BBC', v: 'BBC' }, { n: 'NHK', v: 'NHK' }, { n: 'CBS', v: 'CBS' }, { n: 'NBC', v: 'NBC' }, { n: 'tvN', v: 'tvN' }] },
    ],
    'rank_list_movie': [
        { key: '榜单', name: '榜单', value: [{ n: '实时热门电影', v: 'movie_real_time_hotest' }, { n: '一周口碑电影榜', v: 'movie_weekly_best' }, { n: '豆瓣电影Top250', v: 'movie_top250' }] },
    ],
    'rank_list_tv': [
        { key: '榜单', name: '榜单', value: [{ n: '实时热门电视', v: 'tv_real_time_hotest' }, { n: '华语口碑剧集榜', v: 'tv_chinese_best_weekly' }, { n: '全球口碑剧集榜', v: 'tv_global_best_weekly' }, { n: '国内口碑综艺榜', v: 'show_chinese_best_weekly' }, { n: '国外口碑综艺榜', v: 'show_global_best_weekly' }] },
    ],
};

function dbToday() {
    var d = new Date();
    var m = d.getMonth() + 1, day = d.getDate();
    return d.getFullYear() + '-' + (m < 10 ? '0' + m : m) + '-' + (day < 10 ? '0' + day : day);
}

function dbReq(path, params) {
    var qs = Object.keys(params).map(function (k) {
        return encodeURIComponent(k) + '=' + encodeURIComponent(String(params[k]));
    }).join('&');
    return __req(DB_API + path + '?' + qs, { method: 'GET', headers: DB_HEADER }, 15000)
        .then(function (r) {
            if (!r || (r.code && r.code !== 200)) return {};
            try { return JSON.parse(r.content); } catch (e) { return {}; }
        })
        .catch(function () { return {} });
}

function dbIsReleased(item) {
    var today = dbToday();
    if (item.release_date) return String(item.release_date) <= today;
    if (item.date) return String(item.date) <= today;
    return true;
}

function dbBuildVod(item) {
    var rawType = String(item.type || '').trim().toLowerCase();
    var typeName = rawType.indexOf('movie') >= 0 ? '电影' : (rawType.indexOf('tv') >= 0 ? '剧集' : '');
    var cs = String(item.card_subtitle || '');
    var year = '', region = '';
    var m = cs.match(/^(\d{4})\s*\/\s*([^\/]+)/);
    if (m) { year = m[1]; region = m[2].trim(); }
    var rating = item.rating || {};
    var ratingVal = (rating && rating.value) ? String(rating.value) : '暂无';
    var picUrl = '';
    var pic = item.pic || {};
    if (pic && pic.normal) picUrl = pic.normal + DB_PIC_SUFFIX;
    return {
        vod_id: String(item.id || ''),
        vod_name: item.title || '',
        vod_pic: picUrl,
        vod_remarks: typeName + '评分 ' + ratingVal,
        vod_year: year ? (year + region) : '',
    };
}

function dbVodsFrom(arr) {
    var out = [];
    if (!Array.isArray(arr)) return out;
    for (var i = 0; i < arr.length; i++) {
        var it = arr[i];
        if (!it || typeof it !== 'object') continue;
        var t = String(it.type || '');
        if (t !== 'movie' && t !== 'tv') continue;
        if (!dbIsReleased(it)) continue;
        var vod = dbBuildVod(it);
        if (vod.vod_pic) out.push(vod);
    }
    return out;
}

function dbHome() {
    var cateManual = [['热播剧集', 'tv_hot'], ['热门电影', 'hot_movie'], ['热播综艺', 'show_hot'],
                      ['电影筛选', 'movie'], ['电视筛选', 'tv'], ['电影榜单', 'rank_list_movie'], ['电视榜单', 'rank_list_tv']];
    return JSON.stringify({
        class: cateManual.map(function (x) { return { type_name: x[0], type_id: x[1] }; }),
        filters: DB_FILTERS,
    });
}

function dbHomeVod() {
    return dbReq('/subject_collection/subject_real_time_hotest/items', { apikey: DB_API_KEY, has_schedule: true, count: 30 })
        .then(function (jo) { return JSON.stringify({ list: dbVodsFrom(jo.subject_collection_items) }); });
}

function dbCategory(tid, pg, filter, extend) {
    extend = extend || {};
    var page = Math.max(1, parseInt(pg) || 1);
    var start = (page - 1) * 30;
    var params = { apikey: DB_API_KEY, has_schedule: true, start: start, count: 30 };
    var path = '', dataKey = 'items';
    tid = String(tid || '');
    if (tid === 'hot_movie') {
        path = '/movie/hot_gaia';
        params.sort = extend.sort || 'recommend';
        params.area = extend.area || '全部';
    } else if (tid === 'tv_hot' || tid === 'show_hot') {
        path = '/subject_collection/' + (extend.type || tid) + '/items';
        dataKey = 'subject_collection_items';
    } else if (tid === 'movie') {
        var tags = [];
        if (extend['类型']) tags.push(extend['类型']);
        if (extend['地区']) tags.push(extend['地区']);
        if (extend['年代']) tags.push(extend['年代']);
        params.tags = tags.filter(function (t) { return String(t).trim(); }).join(',');
        params.sort = extend.sort || 'T';
        path = '/movie/recommend';
    } else if (tid === 'tv') {
        var tags2 = [];
        ['类型', '电视剧形式', '综艺形式', '地区', '年代', '平台'].forEach(function (k) {
            if (extend[k]) tags2.push(extend[k]);
        });
        params.tags = tags2.filter(function (t) { return String(t).trim(); }).join(',');
        params.sort = extend.sort || 'T';
        path = '/tv/recommend';
    } else if (tid === 'rank_list_movie' || tid === 'rank_list_tv') {
        var defRank = tid === 'rank_list_movie' ? 'movie_real_time_hotest' : 'tv_real_time_hotest';
        path = '/subject_collection/' + (extend['榜单'] || defRank) + '/items';
        dataKey = 'subject_collection_items';
    } else {
        return Promise.resolve(JSON.stringify({ list: [], page: page, pagecount: 9999, limit: 30, total: 999999 }));
    }
    return dbReq(path, params).then(function (jo) {
        return JSON.stringify({ list: dbVodsFrom(jo[dataKey]), page: page, pagecount: 9999, limit: 30, total: 999999 });
    });
}

function dbNames(lst) {
    var out = [];
    (lst || []).forEach(function (x) {
        var n = (x && typeof x === 'object') ? x.name : x;
        if (n) out.push(String(n).trim());
    });
    return out.join(',');
}

function dbDetailRaw(sid) {
    // /movie/{id} 对电影和剧集都有效，失败再试 /tv/{id}
    return dbReq('/movie/' + sid, { apikey: DB_API_KEY }).then(function (jo) {
        if (jo && jo.title) return jo;
        return dbReq('/tv/' + sid, { apikey: DB_API_KEY }).then(function (jo2) {
            return (jo2 && jo2.title) ? jo2 : {};
        });
    });
}

function dbDetail(ids) {
    // 宿主可能传数组 ["id"] 或裸字符串 "id"——字符串取下标会拿单字符
    var sid = String(Array.isArray(ids) ? ids[0] : ids || '').trim();
    if (!sid) return Promise.resolve(JSON.stringify({ list: [] }));
    return dbDetailRaw(sid).then(function (item) {
        if (!item || !item.title) return JSON.stringify({ list: [] });
        var pic = item.pic || {};
        var picUrl = pic.large || pic.normal || '';
        if (picUrl) picUrl += DB_PIC_SUFFIX;
        var rating = item.rating || {};
        var ratingVal = rating.value ? String(rating.value) : '暂无';
        var rawType = String(item.subtype || item.type || '').trim().toLowerCase();
        var typeName = rawType.indexOf('movie') >= 0 ? '电影' : (rawType.indexOf('tv') >= 0 ? '剧集' : '');
        if (typeName === '剧集') {
            var gl = item.genres || [];
            for (var i = 0; i < gl.length; i++) {
                if (gl[i] === '真人秀' || gl[i] === '脱口秀' || gl[i] === '综艺' || gl[i] === '歌舞') { typeName = '综艺'; break; }
            }
        }
        var parts = [];
        if (typeName) parts.push(typeName);
        if (item.episodes_count) parts.push('共' + item.episodes_count + '集');
        if (ratingVal !== '暂无') parts.push('评分' + ratingVal);
        var lines = [];
        var intro = String(item.intro || '').trim();
        if (intro) lines.push(intro);
        var meta = [];
        if (item.durations) meta.push('片长：' + item.durations.join('/'));
        if (item.pubdate) meta.push('上映：' + item.pubdate.join('/'));
        if (item.aka) meta.push('又名：' + item.aka.join(' / '));
        if (meta.length) lines.push(meta.join('　'));
        var vod = {
            vod_id: sid,
            vod_name: item.title || '',
            vod_pic: picUrl,
            vod_remarks: parts.join(' '),
            vod_year: item.year || '',
            vod_area: (item.countries || []).join(','),
            vod_lang: (item.languages || []).join(','),
            vod_actor: dbNames(item.actors),
            vod_director: dbNames(item.directors),
            vod_writer: dbNames(item.writers),
            vod_content: lines.join('\n'),
            type_name: (item.genres || []).join(','),
            vod_play_from: '',
            vod_play_url: '',
        };
        return JSON.stringify({ list: [vod] });
    });
}

function dbPoster(coverUrl) {
    if (!coverUrl) return '';
    var m = String(coverUrl).match(/\/public\/(p\d+)\.(?:jpg|png|webp)/);
    if (m) return 'https://img3.doubanio.com/view/photo/s_ratio_poster/public/' + m[1] + '.jpg';
    return coverUrl;
}

function dbSearch(wd, quick, pg) {
    var page = Math.max(1, parseInt(pg) || 1);
    var start = (page - 1) * 20;
    var q = { apikey: DB_API_KEY, q: wd, count: 20, start: start };
    var paths = ['/search/movie', '/search/weixin'];
    return paths.reduce(function (p, path) {
        return p.then(function (done) {
            if (done) return done;
            return dbReq(path, q).then(function (jo) {
                // 错误响应（如 code=103 need_login）-> 换端点；正常 0 条不回退
                if (jo && jo.code && !(jo.items && jo.items.length)) return null;
                var vods = [];
                var items = jo.items || [];
                for (var i = 0; i < items.length; i++) {
                    var it = items[i];
                    if (!it || typeof it !== 'object' || it.layout !== 'subject') continue;
                    var t = it.target || {};
                    var sid = String(t.id || it.target_id || '').trim();
                    if (!sid) continue;
                    var ttype = String(it.target_type || '').trim().toLowerCase();
                    if (!ttype) {
                        var uri = t.uri || '';
                        ttype = uri.indexOf('/movie/') >= 0 ? 'movie' : (uri.indexOf('/tv/') >= 0 ? 'tv' : '');
                    }
                    var cs = t.card_subtitle || '';
                    var year = t.year || '';
                    if (year && cs.indexOf(year) !== 0) cs = cs ? (year + ' / ' + cs) : year;
                    var vod = dbBuildVod({
                        id: sid, title: t.title || '', type: ttype,
                        card_subtitle: cs, rating: t.rating || {},
                        pic: { normal: dbPoster(t.cover_url) },
                    });
                    if (vod.vod_pic) vods.push(vod);
                }
                var result = { list: vods, page: page, pagecount: page, limit: 20, total: vods.length };
                if (vods.length < 20) {
                    result.pagecount = page;
                } else if (typeof jo.total === 'number' && jo.total > 0) {
                    result.pagecount = Math.ceil(jo.total / 20);
                    result.total = jo.total;
                } else {
                    result.pagecount = page + 1;
                }
                return JSON.stringify(result);
            });
        });
    }, Promise.resolve(null)).then(function (done) {
        return done || JSON.stringify({ list: [], page: page, pagecount: 1, limit: 20, total: 0 });
    });
}

function dbPlay(flag, id, vipFlags) {
    return Promise.resolve(JSON.stringify({ parse: 0, playUrl: '', url: '', header: {} }));
}

__ESM_SPIDER__ = {
    init: function () { return ''; },
    home: function () { return Promise.resolve(dbHome()); },
    homeVod: dbHomeVod,
    category: dbCategory,
    detail: dbDetail,
    search: dbSearch,
    play: dbPlay,
};

export function __jsEvalReturn() {
    return __ESM_SPIDER__;
}
