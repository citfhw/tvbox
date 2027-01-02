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

/**
 * 哔哩哔哩 - 猫影视JS爬虫格式
 * 调用壳子超级解析功能
 @header({
  searchable: 1,
  filterable: 1,
  quickSearch: 1,
  title: '哩哩[官]',
  lang: 'cat'
  })
 */


// ==== CupO-X BaseSpider shim（由 convert_basespider.py 注入）====
class BaseSpider {
    async fetch(url, opts, headers) {
        const o = Object.assign({}, opts || {});
        o.headers = Object.assign({}, o.headers || {}, headers || {});
        if (/bilibili\.com/.test(url) && this.headers) {
            try {
                if (!this.cookie) {
                    const r0 = await __req('https://www.bilibili.com/', { headers: { 'User-Agent': this.headers['User-Agent'] || 'Mozilla/5.0' } });
                    const sc = String((r0.headers && (r0.headers['set-cookie'] || r0.headers['Set-Cookie'])) || '');
                    const pairs = sc.match(/(?:buvid3|buvid4|b_nut|b_lsid|_uuid|enable_web_push|CURRENT_FNVAL)=[^;]+/g) || [];
                    if (pairs.length) this.cookie = pairs.join('; ');
                }
                if (/\/x\/web-interface\/search\/type/.test(url)) {
                    url = await this.wbiSign(url);
                }
            } catch (e) {}
        }
        const r = await __req(url, o);
        let data = null;
        try { data = JSON.parse(r.content); } catch (e) { data = r.content; }
        return { code: r.code, data: data, headers: r.headers, content: r.content };
    }
    getProxy() { return ''; }
    async wbiSign(rawUrl) {
        try {
            if (!this._wbiKey) {
                const nav = await this.fetch('https://api.bilibili.com/x/web-interface/nav', {}, { 'Referer': 'https://www.bilibili.com' });
                const wbi = nav.data && nav.data.data && nav.data.data.wbi_img;
                if (!wbi) return rawUrl;
                const ik = String(wbi.img_url).split('/').pop().split('.')[0];
                const sk = String(wbi.sub_url).split('/').pop().split('.')[0];
                const raw = ik + sk;
                const TAB = [46,47,18,2,53,8,23,32,15,50,10,31,58,3,45,35,27,43,5,49,33,9,42,19,29,28,14,39,12,38,41,13,37,48,7,16,24,55,40,61,26,17,0,1,60,51,30,4,22,25,54,21,56,59,6,63,57,62,11,36,20,34,44,52];
                let s = '';
                for (const i of TAB) { if (raw[i]) s += raw[i]; }
                this._wbiKey = s.slice(0, 32);
            }
            const u = rawUrl.indexOf('?') >= 0 ? rawUrl.slice(0, rawUrl.indexOf('?')) : rawUrl;
            const qs0 = rawUrl.indexOf('?') >= 0 ? rawUrl.slice(rawUrl.indexOf('?') + 1) : '';
            const q = {};
            if (qs0) {
                for (const kv of qs0.split('&')) {
                    const eq = kv.indexOf('=');
                    if (eq > 0) q[decodeURIComponent(kv.slice(0, eq))] = decodeURIComponent(kv.slice(eq + 1));
                }
            }
            q.wts = String(Math.floor(Date.now() / 1000));
            const parts = Object.keys(q).sort().map(function (k) {
                return encodeURIComponent(k) + '=' + encodeURIComponent(String(q[k]).replace(/[!'()*]/g, function (ch) { return '%' + ch.charCodeAt(0).toString(16).toUpperCase(); }));
            });
            const qs = parts.join('&');
            const w_rid = CryptoJS.MD5(qs + this._wbiKey).toString();
            return 'https://api.bilibili.com/x/web-interface/wbi/search/type?' + qs + '&w_rid=' + w_rid;
        } catch (e) {
            return rawUrl;
        }
    }
}
// ==== shim end ====

class Spider extends BaseSpider {

    constructor() {
        super();
        this.host = 'https://www.bilibili.com';
        this.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://www.bilibili.com',
            'Accept': 'application/json, text/plain, */*',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8'
        };

        // B站Cookie（需要登录才能获取高清画质）
        this.cookie = "";
        this.isLoggedIn = () => {
            return this.cookie && this.cookie.includes("SESSDATA=");
        };
    }

    init(extend = '') {
        return '';
    }

    getName() {
        return '哔哩哔哩';
    }

    isVideoFormat(url) {
        return true;
    }

    manualVideoCheck() {
        return false;
    }

    destroy() {
        // 清理资源
    }

    homeContent(filter) {
        const classes = [
            {type_id: '1', type_name: '番剧'},
            {type_id: '4', type_name: '国创'},
            {type_id: '2', type_name: '电影'},
            {type_id: '5', type_name: '电视剧'},
            {type_id: '3', type_name: '纪录片'},
            {type_id: '7', type_name: '综艺'}
        ];

        return {
            class: classes
        };
    }

    async homeVideoContent() {
        try {
            const r = await this.categoryContent('1', '1', {}, {});
            return { list: (r && r.list) || [] };
        } catch (e) {
            return { list: [] };
        }
    }

    async categoryContent(tid, pg, filter, extend) {
        try {
            const page = parseInt(pg) || 1;
            let url = '';

            if (['1', '4'].includes(tid)) {
                url = `https://api.bilibili.com/pgc/web/rank/list?season_type=${tid}&pagesize=20&page=${page}&day=3`;
            } else {
                url = `https://api.bilibili.com/pgc/season/rank/web/list?season_type=${tid}&pagesize=20&page=${page}&day=3`;
            }

            const headers = {...this.headers};
            if (this.cookie) {
                headers.Cookie = this.cookie;
            }

            const response = await this.fetch(url, {}, headers);
            const data = response.data || {};

            const videos = [];
            if (data.code === 0) {
                const vodList = data.result ? data.result.list : (data.data ? data.data.list : []);

                for (const vod of vodList) {
                    const title = vod.title ? vod.title.trim() : '';
                    if (title.includes('预告')) {
                        continue;
                    }

                    const remark = vod.new_ep ? vod.new_ep.index_show : vod.index_show;

                    // 处理封面图片
                    let cover = vod.cover || '';
                    if (cover && cover.startsWith('//')) {
                        cover = 'https:' + cover;
                    }

                    videos.push({
                        vod_id: vod.season_id ? vod.season_id.toString() : '',
                        vod_name: title,
                        vod_pic: cover,
                        vod_remarks: remark || ''
                    });
                }
            }

            return {
                list: videos,
                page: page,
                pagecount: videos.length === 20 ? page + 1 : page,
                limit: 20,
                total: 9999
            };

        } catch (error) {
            console.error(`categoryContent error: ${error.message}`);
            return {
                list: [],
                page: pg,
                pagecount: 0,
                limit: 20,
                total: 0
            };
        }
    }

    formatCount(num) {
        if (num > 1e8) return (num / 1e8).toFixed(2) + '亿';
        if (num > 1e4) return (num / 1e4).toFixed(2) + '万';
        return num.toString();
    }

    async detailContent(ids) {
        try {
            const seasonId = ids[0];

            const headers = {...this.headers};
            if (this.cookie) {
                headers.Cookie = this.cookie;
            }

            const url = `https://api.bilibili.com/pgc/view/web/season?season_id=${seasonId}`;
            const response = await this.fetch(url, {}, headers);
            const data = response.data || {};

            if (data.code !== 0) {
                return {list: []};
            }

            const res = data.result;
            const stat = res.stat || {};

            // 处理封面图片
            let cover = res.cover || '';
            if (cover && cover.startsWith('//')) {
                cover = 'https:' + cover;
            }

            const vod = {
                vod_id: res.season_id ? res.season_id.toString() : '',
                vod_name: res.title || '',
                vod_pic: cover,
                type_name: res.share_sub_title || res.type_name || '',
                vod_year: res.publish && res.publish.pub_time ? res.publish.pub_time.substr(0, 4) : '',
                vod_area: res.areas && res.areas.length > 0 ? res.areas[0].name : '',
                vod_actor: `点赞:${this.formatCount(stat.likes || 0)} 投币:${this.formatCount(stat.coins || 0)}`,
                vod_content: res.evaluate || res.new_ep?.desc || '',
                vod_director: res.rating ? `评分:${res.rating.score}` : '暂无评分',
                vod_play_from: '哔哩哔哩',
                vod_play_url: ''
            };

            // 过滤预告片，构建播放列表
            const episodes = (res.episodes || []).filter(ep => !ep.title.includes('预告'));
            const playUrls = [];

            for (const ep of episodes) {
                const title = `${ep.title.replace(/#/g, '-')} ${ep.long_title || ''}`;
                const playId = `${res.season_id}_${ep.id}_${ep.cid}`;
                playUrls.push(`${title}$${playId}`);
            }

            vod.vod_play_url = playUrls.join('#');

            return {list: [vod]};

        } catch (error) {
            console.error(`detailContent error: ${error.message}`);
            return {list: []};
        }
    }

    async searchContent(key, quick, pg = '1') {
        try {
            const page = parseInt(pg) || 1;
            const encodedKeyword = encodeURIComponent(key);
            const searchTypes = ['media_bangumi', 'media_ft'];

            const headers = {...this.headers};
            if (this.cookie) {
                headers.Cookie = this.cookie;
            }

            const allVideos = [];

            for (const type of searchTypes) {
                try {
                    const url = `https://api.bilibili.com/x/web-interface/search/type?search_type=${type}&keyword=${encodedKeyword}&page=${page}`;
                    const response = await this.fetch(url, {}, headers);
                    const data = response.data || {};

                    if (data.code === 0 && data.data && data.data.result) {
                        for (const vod of data.data.result) {
                            const title = vod.title ? vod.title.replace(/<[^>]+>/g, '') : '';
                            if (title.includes('预告')) {
                                continue;
                            }

                            // 处理封面图片
                            let cover = vod.cover || '';
                            if (cover && cover.startsWith('//')) {
                                cover = 'https:' + cover;
                            }

                            allVideos.push({
                                vod_id: vod.season_id ? vod.season_id.toString() : '',
                                vod_name: title,
                                vod_pic: cover,
                                vod_remarks: vod.index_show || ''
                            });
                        }
                    }
                } catch (searchError) {
                    console.error(`搜索类型 ${type} 失败: ${searchError.message}`);
                }
            }

            return {
                list: allVideos,
                page: page,
                pagecount: allVideos.length > 0 ? page + 1 : page,
                limit: 20,
                total: allVideos.length
            };

        } catch (error) {
            console.error(`searchContent error: ${error.message}`);
            return {
                list: [],
                page: pg,
                pagecount: 0,
                limit: 20,
                total: 0
            };
        }
    }

    async playerContent(flag, id, vipFlags) {
        try {
            // 哔哩哔哩有自己的解析逻辑，直接返回播放链接
            // 格式：seasonId_epId_cid
            const parts = id.split('_');
            if (parts.length < 3) {
                throw new Error('无效的播放ID格式');
            }

            const seasonId = parts[0];
            const epId = parts[1];
            const cid = parts[2];

            // 构建播放链接（原版B站链接）
            const playUrl = `https://www.bilibili.com/bangumi/play/ep${epId}`;

            // 调用壳子超级解析
            const playData = {
                parse: 1,
                jx: 1,
                play_parse: true,
                parse_type: '壳子超级解析',
                parse_source: '哔哩哔哩',
                url: playUrl,
                header: JSON.stringify({
                    'User-Agent': this.headers['User-Agent'],
                    'Referer': 'https://www.bilibili.com',
                    'Origin': 'https://www.bilibili.com',
                    'Cookie': this.cookie || ''
                })
            };

            return playData;

        } catch (error) {
            console.error(`playerContent error: ${error.message}`);
            // 即使出错也返回超级解析参数
            return {
                parse: 1,
                jx: 1,
                play_parse: true,
                parse_type: '壳子超级解析',
                parse_source: '哔哩哔哩',
                url: id.includes('_') ? `https://www.bilibili.com/bangumi/play/ep${id.split('_')[1]}` : id,
                header: JSON.stringify(this.headers)
            };
        }
    }

    localProxy(param) {
        return null;
    }
}



const spider = new Spider();


// ==== CupO-X 方法名桥（由 convert_basespider.py 注入）====
(function () {
    const __inst = typeof spider === 'object' ? spider : null;
    if (!__inst) throw new Error('BaseSpider 实例未找到');
    __ESM_SPIDER__ = {
        init: async function (ext) { return await __inst.init(ext === undefined ? '' : ext); },
        home: async function (filter) {
            if (typeof __inst.homeContent === 'function') return await __inst.homeContent(filter);
            return {};
        },
        homeVod: async function () {
            if (typeof __inst.homeVideoContent === 'function') return await __inst.homeVideoContent();
            return {};
        },
        category: async function (tid, pg, filter, extend) {
            return await __inst.categoryContent(tid, pg, filter, extend === undefined ? {} : extend);
        },
        detail: async function (ids) {
            const id = Array.isArray(ids) ? ids[0] : ids;
            return await __inst.detailContent([id]);
        },
        search: async function (wd, quick, pg) {
            if (typeof __inst.searchContent !== 'function') return {};
            return await __inst.searchContent(wd, quick, pg === undefined ? '1' : String(pg));
        },
        play: async function (flag, id, flags) {
            return await __inst.playerContent(flag, id, flags === undefined ? [] : flags);
        }
    };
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
