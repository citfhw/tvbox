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

// CupO-X（CatVodOpen 猫源）：豆花 dhvideo.cc
// 由 py/[高清]豆花.py 转换。筛选器按 CupO-X 四键约束静态烘焙（分类→class、地区→area、年份→year、排序→by，
// 站点查询参数 sort_field 由 by 映射回来），数据取自 2026-12-31 站点 filter-scroll。
// 线路名按站点 origin 源映射；播放取流 aa:JSON.parse(...) 的双重转义照 py 处理。
(function () {
  'use strict';

  var DH_HOST = 'https://dhvideo.cc';
  var DH_UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36';
  var DH_IMG = 'https://pic2.tupian.click';
  var DH_CLASSES = [['dianying', '电影'], ['dianshiju', '电视剧'], ['zongyi', '综艺'], ['dongman', '动漫'], ['duanju', '短剧']];
  var DH_FILTERS = {"dianying":[{"key":"class","name":"分类","value":[{"n":"全部","v":""},{"n":"剧情","v":"剧情"},{"n":"喜剧","v":"喜剧"},{"n":"动作","v":"动作"},{"n":"爱情","v":"爱情"},{"n":"惊悚","v":"惊悚"},{"n":"犯罪","v":"犯罪"},{"n":"恐怖","v":"恐怖"},{"n":"悬疑","v":"悬疑"},{"n":"冒险","v":"冒险"},{"n":"奇幻","v":"奇幻"},{"n":"科幻","v":"科幻"},{"n":"院线","v":"院线"},{"n":"家庭","v":"家庭"},{"n":"历史","v":"历史"},{"n":"战争","v":"战争"},{"n":"纪录片","v":"纪录片"},{"n":"古装","v":"古装"},{"n":"音乐","v":"音乐"},{"n":"动画","v":"动画"},{"n":"传记","v":"传记"},{"n":"武侠","v":"武侠"},{"n":"运动","v":"运动"},{"n":"西部","v":"西部"},{"n":"短片","v":"短片"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"中国大陆","v":"中国大陆"},{"n":"美国","v":"美国"},{"n":"日本","v":"日本"},{"n":"英国","v":"英国"},{"n":"中国香港","v":"中国香港"},{"n":"法国","v":"法国"},{"n":"韩国","v":"韩国"},{"n":"加拿大","v":"加拿大"},{"n":"印度","v":"印度"},{"n":"德国","v":"德国"},{"n":"意大利","v":"意大利"},{"n":"中国台湾","v":"中国台湾"},{"n":"西班牙","v":"西班牙"},{"n":"泰国","v":"泰国"},{"n":"俄罗斯","v":"俄罗斯"},{"n":"澳大利亚","v":"澳大利亚"},{"n":"比利时","v":"比利时"},{"n":"菲律宾","v":"菲律宾"},{"n":"墨西哥","v":"墨西哥"},{"n":"丹麦","v":"丹麦"},{"n":"波兰","v":"波兰"},{"n":"印度尼西亚","v":"印度尼西亚"},{"n":"土耳其","v":"土耳其"},{"n":"巴西","v":"巴西"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"},{"n":"2020年代","v":"2020年代"},{"n":"2010年代","v":"2010年代"},{"n":"2000年代","v":"2000年代"},{"n":"90年代","v":"90年代"},{"n":"80年代","v":"80年代"},{"n":"70年代","v":"70年代"},{"n":"60年代","v":"60年代"},{"n":"50年代","v":"50年代"},{"n":"更早","v":"更早"}]},{"key":"by","name":"排序","value":[{"n":"全部","v":""},{"n":"豆瓣评分","v":"group_douban"},{"n":"热度最高","v":"play_hot"}]}],"dianshiju":[{"key":"class","name":"分类","value":[{"n":"全部","v":""},{"n":"剧情","v":"剧情"},{"n":"喜剧","v":"喜剧"},{"n":"爱情","v":"爱情"},{"n":"犯罪","v":"犯罪"},{"n":"悬疑","v":"悬疑"},{"n":"家庭","v":"家庭"},{"n":"古装","v":"古装"},{"n":"惊悚","v":"惊悚"},{"n":"动作","v":"动作"},{"n":"奇幻","v":"奇幻"},{"n":"科幻","v":"科幻"},{"n":"都市","v":"都市"},{"n":"历史","v":"历史"},{"n":"战争","v":"战争"},{"n":"冒险","v":"冒险"},{"n":"武侠","v":"武侠"},{"n":"恐怖","v":"恐怖"},{"n":"青春","v":"青春"},{"n":"传记","v":"传记"},{"n":"谍战","v":"谍战"},{"n":"情感","v":"情感"},{"n":"纪录","v":"纪录"},{"n":"军旅","v":"军旅"},{"n":"时装","v":"时装"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"中国大陆","v":"中国大陆"},{"n":"美国","v":"美国"},{"n":"日本","v":"日本"},{"n":"英国","v":"英国"},{"n":"中国香港","v":"中国香港"},{"n":"韩国","v":"韩国"},{"n":"泰国","v":"泰国"},{"n":"中国台湾","v":"中国台湾"},{"n":"加拿大","v":"加拿大"},{"n":"西班牙","v":"西班牙"},{"n":"法国","v":"法国"},{"n":"印度","v":"印度"},{"n":"新加坡","v":"新加坡"},{"n":"澳大利亚","v":"澳大利亚"},{"n":"德国","v":"德国"},{"n":"俄罗斯","v":"俄罗斯"},{"n":"意大利","v":"意大利"},{"n":"墨西哥","v":"墨西哥"},{"n":"巴西","v":"巴西"},{"n":"土耳其","v":"土耳其"},{"n":"瑞典","v":"瑞典"},{"n":"丹麦","v":"丹麦"},{"n":"波兰","v":"波兰"},{"n":"挪威","v":"挪威"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"},{"n":"2020年代","v":"2020年代"},{"n":"2010年代","v":"2010年代"},{"n":"2000年代","v":"2000年代"},{"n":"90年代","v":"90年代"},{"n":"80年代","v":"80年代"},{"n":"70年代","v":"70年代"},{"n":"60年代","v":"60年代"},{"n":"50年代","v":"50年代"},{"n":"更早","v":"更早"}]},{"key":"by","name":"排序","value":[{"n":"全部","v":""},{"n":"热度最高","v":"play_hot"}]}],"zongyi":[{"key":"class","name":"分类","value":[{"n":"全部","v":""},{"n":"真人秀","v":"真人秀"},{"n":"脱口秀","v":"脱口秀"},{"n":"国产综艺","v":"国产综艺"},{"n":"喜剧","v":"喜剧"},{"n":"晚会","v":"晚会"},{"n":"综艺","v":"综艺"},{"n":"音乐","v":"音乐"},{"n":"纪录","v":"纪录"},{"n":"游戏","v":"游戏"},{"n":"生活","v":"生活"},{"n":"港台综艺","v":"港台综艺"},{"n":"日韩综艺","v":"日韩综艺"},{"n":"剧情","v":"剧情"},{"n":"文化","v":"文化"},{"n":"相声","v":"相声"},{"n":"情感","v":"情感"},{"n":"悬疑","v":"悬疑"},{"n":"欧美综艺","v":"欧美综艺"},{"n":"美食","v":"美食"},{"n":"竞技","v":"竞技"},{"n":"爱情","v":"爱情"},{"n":"犯罪","v":"犯罪"},{"n":"家庭","v":"家庭"},{"n":"历史","v":"历史"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"中国大陆","v":"中国大陆"},{"n":"韩国","v":"韩国"},{"n":"美国","v":"美国"},{"n":"中国香港","v":"中国香港"},{"n":"英国","v":"英国"},{"n":"中国台湾","v":"中国台湾"},{"n":"泰国","v":"泰国"},{"n":"加拿大","v":"加拿大"},{"n":"法国","v":"法国"},{"n":"印度","v":"印度"},{"n":"澳大利亚","v":"澳大利亚"},{"n":"巴西","v":"巴西"},{"n":"西班牙","v":"西班牙"},{"n":"德国","v":"德国"},{"n":"意大利","v":"意大利"},{"n":"墨西哥","v":"墨西哥"},{"n":"瑞典","v":"瑞典"},{"n":"新加坡","v":"新加坡"},{"n":"波兰","v":"波兰"},{"n":"俄罗斯","v":"俄罗斯"},{"n":"阿联酋","v":"阿联酋"},{"n":"爱尔兰","v":"爱尔兰"},{"n":"菲律宾","v":"菲律宾"},{"n":"阿根廷","v":"阿根廷"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"},{"n":"2020年代","v":"2020年代"},{"n":"2010年代","v":"2010年代"},{"n":"2000年代","v":"2000年代"},{"n":"90年代","v":"90年代"},{"n":"80年代","v":"80年代"},{"n":"70年代","v":"70年代"},{"n":"60年代","v":"60年代"},{"n":"50年代","v":"50年代"},{"n":"更早","v":"更早"}]},{"key":"by","name":"排序","value":[{"n":"全部","v":""},{"n":"热度最高","v":"play_hot"}]}],"dongman":[{"key":"class","name":"分类","value":[{"n":"全部","v":""},{"n":"动画","v":"动画"},{"n":"冒险","v":"冒险"},{"n":"喜剧","v":"喜剧"},{"n":"奇幻","v":"奇幻"},{"n":"剧情","v":"剧情"},{"n":"科幻","v":"科幻"},{"n":"动作","v":"动作"},{"n":"儿童","v":"儿童"},{"n":"悬疑","v":"悬疑"},{"n":"都市","v":"都市"},{"n":"家庭","v":"家庭"},{"n":"国漫","v":"国漫"},{"n":"日常","v":"日常"},{"n":"爱情","v":"爱情"},{"n":"玄幻","v":"玄幻"},{"n":"日漫","v":"日漫"},{"n":"音乐","v":"音乐"},{"n":"治愈","v":"治愈"},{"n":"短片","v":"短片"},{"n":"古风","v":"古风"},{"n":"犯罪","v":"犯罪"},{"n":"武侠","v":"武侠"},{"n":"运动","v":"运动"},{"n":"校园","v":"校园"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"日本","v":"日本"},{"n":"中国大陆","v":"中国大陆"},{"n":"美国","v":"美国"},{"n":"英国","v":"英国"},{"n":"法国","v":"法国"},{"n":"加拿大","v":"加拿大"},{"n":"韩国","v":"韩国"},{"n":"中国台湾","v":"中国台湾"},{"n":"俄罗斯","v":"俄罗斯"},{"n":"西班牙","v":"西班牙"},{"n":"意大利","v":"意大利"},{"n":"中国香港","v":"中国香港"},{"n":"澳大利亚","v":"澳大利亚"},{"n":"德国","v":"德国"},{"n":"比利时","v":"比利时"},{"n":"印度","v":"印度"},{"n":"挪威","v":"挪威"},{"n":"马来西亚","v":"马来西亚"},{"n":"墨西哥","v":"墨西哥"},{"n":"泰国","v":"泰国"},{"n":"芬兰","v":"芬兰"},{"n":"丹麦","v":"丹麦"},{"n":"荷兰","v":"荷兰"},{"n":"新西兰","v":"新西兰"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"},{"n":"2020年代","v":"2020年代"},{"n":"2010年代","v":"2010年代"},{"n":"2000年代","v":"2000年代"},{"n":"90年代","v":"90年代"},{"n":"80年代","v":"80年代"},{"n":"70年代","v":"70年代"},{"n":"60年代","v":"60年代"},{"n":"50年代","v":"50年代"},{"n":"更早","v":"更早"}]},{"key":"by","name":"排序","value":[{"n":"全部","v":""},{"n":"热度最高","v":"play_hot"}]}],"duanju":[{"key":"class","name":"分类","value":[{"n":"全部","v":""},{"n":"AI漫剧","v":"AI漫剧"},{"n":"短剧","v":"短剧"},{"n":"剧情","v":"剧情"},{"n":"爱情","v":"爱情"},{"n":"爽文","v":"爽文"},{"n":"古装","v":"古装"},{"n":"短片","v":"短片"},{"n":"悬疑","v":"悬疑"},{"n":"喜剧","v":"喜剧"},{"n":"奇幻","v":"奇幻"},{"n":"都市","v":"都市"},{"n":"玄幻","v":"玄幻"},{"n":"犯罪","v":"犯罪"},{"n":"家庭","v":"家庭"},{"n":"穿越","v":"穿越"},{"n":"惊悚","v":"惊悚"},{"n":"武侠","v":"武侠"},{"n":"科幻","v":"科幻"},{"n":"动作","v":"动作"},{"n":"冒险","v":"冒险"},{"n":"恐怖","v":"恐怖"},{"n":"青春","v":"青春"},{"n":"历史","v":"历史"},{"n":"动画","v":"动画"},{"n":"战争","v":"战争"}]},{"key":"area","name":"地区","value":[{"n":"全部","v":""},{"n":"中国大陆","v":"中国大陆"},{"n":"韩国","v":"韩国"},{"n":"日本","v":"日本"},{"n":"美国","v":"美国"},{"n":"泰国","v":"泰国"},{"n":"印度","v":"印度"},{"n":"中国台湾","v":"中国台湾"},{"n":"加拿大","v":"加拿大"},{"n":"墨西哥","v":"墨西哥"},{"n":"俄罗斯","v":"俄罗斯"},{"n":"西班牙","v":"西班牙"},{"n":"巴西","v":"巴西"},{"n":"意大利","v":"意大利"},{"n":"英国","v":"英国"},{"n":"印度尼西亚","v":"印度尼西亚"},{"n":"法国","v":"法国"},{"n":"中国香港","v":"中国香港"}]},{"key":"year","name":"年份","value":[{"n":"全部","v":""},{"n":"2026","v":"2026"},{"n":"2025","v":"2025"},{"n":"2024","v":"2024"},{"n":"2023","v":"2023"},{"n":"2022","v":"2022"},{"n":"2021","v":"2021"},{"n":"2020","v":"2020"},{"n":"2019","v":"2019"},{"n":"2018","v":"2018"},{"n":"2017","v":"2017"},{"n":"2016","v":"2016"},{"n":"2015","v":"2015"},{"n":"2014","v":"2014"},{"n":"2013","v":"2013"},{"n":"2012","v":"2012"},{"n":"2011","v":"2011"},{"n":"2010","v":"2010"},{"n":"2009","v":"2009"},{"n":"2008","v":"2008"},{"n":"2007","v":"2007"},{"n":"2006","v":"2006"},{"n":"2005","v":"2005"},{"n":"2004","v":"2004"},{"n":"2003","v":"2003"},{"n":"2002","v":"2002"},{"n":"2001","v":"2001"},{"n":"2000","v":"2000"},{"n":"2020年代","v":"2020年代"},{"n":"2010年代","v":"2010年代"},{"n":"2000年代","v":"2000年代"},{"n":"90年代","v":"90年代"},{"n":"80年代","v":"80年代"},{"n":"70年代","v":"70年代"},{"n":"60年代","v":"60年代"},{"n":"50年代","v":"50年代"},{"n":"更早","v":"更早"}]},{"key":"by","name":"排序","value":[{"n":"全部","v":""},{"n":"热度最高","v":"play_hot"}]}]};

  function dhAbs(u) {
    if (!u) return DH_HOST;
    u = String(u);
    if (u.indexOf('http') === 0) return u;
    if (u.charAt(0) !== '/') u = '/' + u;
    return DH_HOST + u;
  }

  async function dhFetch(path, referer, timeoutMs) {
    var headers = { 'User-Agent': DH_UA, 'Accept-Language': 'zh-CN,zh;q=0.9' };
    if (referer) headers['Referer'] = referer;
    try {
      var res = await __req(dhAbs(path), { headers: headers, timeout: timeoutMs || 15000 });
      var text = String((res && res.content) || '');
      if (res.code === 200 && text.length >= 20) return text;
    } catch (e) { /* 返回空串 */ }
    return '';
  }

  function dhClean(s) {
    s = String(s || '').replace(/<[^>]+>/g, '');
    var map = { '&nbsp;': ' ', '&amp;': '&', '&lt;': '<', '&gt;': '>', '&quot;': '"', '&#39;': "'", '&hellip;': '…', '&#160;': ' ', '&middot;': '·' };
    for (var k in map) s = s.split(k).join(map[k]);
    return s.replace(/\s+/g, ' ').trim();
  }

  function dhPic(u) {
    u = String(u || '').trim();
    if (!u || u.indexOf('nopic') >= 0 || u.indexOf('placeholder') >= 0) return '';
    if (u.indexOf('//') === 0) return 'https:' + u;
    if (u.charAt(0) === '/') return DH_IMG + u;
    return u;
  }

  function dhCards(html) {
    var out = [], seen = {};
    var re = /<a href="\/(movie|tv)\/([0-9a-f]{24})-(\d+)\.html"/g;
    var htmlStr = String(html || '');
    var m;
    while ((m = re.exec(htmlStr)) !== null) {
      var kind = m[1], hid = m[2], vid = m[3];
      var seg = htmlStr.slice(m.index, m.index + 1800);
      if (seg.indexOf('alt=') < 0) continue;
      var nm = seg.match(/alt="([^"]*)"/);
      var pic = seg.match(/data-src="([^"]+)"/) || seg.match(/src="([^"]+)"/);
      if (!nm || seen[vid]) continue;
      seen[vid] = 1;
      var badges = seg.match(/backdrop-blur-sm[^>]*>\s*([^<]{1,24}?)\s*<\/span>/g) || [];
      var remark = '', score = '';
      for (var i = 0; i < badges.length; i++) {
        var b = badges[i].replace(/backdrop-blur-sm[^>]*>\s*/, '').replace(/\s*<\/span>$/, '').trim();
        if (/^\d+(\.\d+)?$/.test(b)) { if (!score) score = b; }
        else if (b && !remark) remark = b;
      }
      var ctype = '', year = '';
      var tail = seg.match(/<\/a>\s*<div class="px-1[^"]*">([\s\S]*?)<\/div>\s*<\/div>/);
      if (tail) {
        var t = tail[1].match(/<div class="truncate">([^<]*)<\/div>\s*<span>([^<]*)<\/span>/);
        if (t) { ctype = dhClean(t[1]); year = dhClean(t[2]); }
      }
      out.push({ vod_id: kind + ':' + hid + '-' + vid, vod_name: dhClean(nm[1]), vod_pic: dhPic(pic ? pic[1] : ''), vod_remarks: remark, vod_year: year, type_name: ctype });
    }
    return out;
  }

  function dhPaged(page, html, list) {
    var total = 0;
    var tm = String(html || '').match(/共有(\d+)条视频/);
    if (tm) total = Number(tm[1]) || 0;
    var pagecount = 1;
    if (total) pagecount = Math.ceil(total / 24);
    else {
      var pages = String(html || '').match(/[?&](?:amp;)?page=(\d+)/g) || [];
      for (var i = 0; i < pages.length; i++) {
        var n = Number(pages[i].replace(/\D/g, '')) || 0;
        if (n + 1 > pagecount) pagecount = n + 1;
      }
    }
    return { page: Number(page) || 1, pagecount: Math.max(pagecount, 1), list: list };
  }

  function init(ext) { return {}; }
  function home(filter) {
    var classes = [];
    for (var i = 0; i < DH_CLASSES.length; i++) classes.push({ type_id: DH_CLASSES[i][0], type_name: DH_CLASSES[i][1] });
    return { class: classes, filters: DH_FILTERS };
  }
  async function homeVod() {
    var html = await dhFetch('/');
    var cards = html ? dhCards(html) : [];
    var seen = {}, list = [];
    for (var i = 0; i < cards.length && list.length < 60; i++) {
      if (seen[cards[i].vod_id]) continue;
      seen[cards[i].vod_id] = 1;
      list.push(cards[i]);
    }
    return { list: list };
  }
  async function category(tid, pg, filter, extend) {
    var known = false;
    for (var i = 0; i < DH_CLASSES.length; i++) if (DH_CLASSES[i][0] === tid) known = true;
    var t = known ? tid : 'dianying';
    var page = Math.max(1, Number(pg) || 1);
    var q = [];
    var ext = extend || {};
    if (typeof ext !== 'object') ext = {};
    var by = String(ext.by || '').trim();
    var cls = String(ext['class'] || '').trim();
    var area = String(ext.area || '').trim();
    var year = String(ext.year || '').trim();
    if (cls) q.push('class=' + encodeURIComponent(cls));
    if (area) q.push('area=' + encodeURIComponent(area));
    if (year) q.push('year=' + encodeURIComponent(year));
    if (by) q.push('sort_field=' + encodeURIComponent(by));
    if (page > 1) q.push('page=' + (page - 1));   // 站点 0 基翻页
    var path = '/' + t + '.html';
    if (q.length) path += '?' + q.join('&');
    var html = await dhFetch(path);
    return dhPaged(page, html, html ? dhCards(html) : []);
  }
  async function search(wd, quick, pg) {
    var key = String(wd || '').trim();
    if (!key) return { page: 1, pagecount: 1, list: [] };
    var html = await dhFetch('/s?name=' + encodeURIComponent(key));
    var vlist = html ? dhCards(html) : [];
    var kw = key.toLowerCase();
    var hit = [];
    for (var i = 0; i < vlist.length; i++) {
      if ((vlist[i].vod_name || '').toLowerCase().indexOf(kw) >= 0) hit.push(vlist[i]);
    }
    return { page: 1, pagecount: 1, list: hit };
  }
  async function detail(id) {
    var vid = String(id || '');
    if (vid.indexOf(':') < 0) return { list: [{ vod_id: vid, vod_name: vid }] };
    var kind = vid.split(':')[0];
    var rest = vid.split(':').slice(1).join(':');
    var dash = rest.indexOf('-');
    var hid = rest.slice(0, dash), mid = rest.slice(dash + 1);
    var html = await dhFetch('/' + kind + '/' + hid + '-' + mid + '.html', dhAbs('/'));
    if (!html) return { list: [{ vod_id: vid, vod_name: '', vod_content: '页面获取失败' }] };
    var t = html.match(/<h1 style="all: unset;">([\s\S]*?)<\/h1>\s*<span[^>]*>\((\d{4})\)<\/span>/);
    var name = t ? dhClean(t[1]) : '';
    var year = t ? t[2] : '';
    if (!name) return { list: [{ vod_id: vid, vod_name: '', vod_content: '影片不存在或已下架' }] };
    var remark = '', score = '';
    var badges = html.match(/vk-badge[^>]*>\s*([^<]{1,24}?)\s*<\/div>/g) || [];
    for (var i = 0; i < badges.length; i++) {
      var b = dhClean(badges[i].replace(/vk-badge[^>]*>\s*/, '').replace(/\s*<\/div>$/, ''));
      if (/^\d+(\.\d+)?$/.test(b)) { if (!score) score = b; }
      else if (b && !remark) remark = b;
    }
    var pic = '';
    var pm = html.match(new RegExp('<img[^>]*alt="' + name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&') + '"[^>]*>'));
    if (pm) {
      var pm2 = pm[0].match(/(?:data-src|src)="([^"]+)"/);
      if (pm2) pic = dhPic(pm2[1]);
    }
    var area = html.match(/href="\/[a-z]+\.html\?area=([^"]+)"/);
    var clsSeen = {}, clsArr = [];
    var clsRe = /href="\/[a-z]+\.html\?class=([^"]+)"/g, cm;
    while ((cm = clsRe.exec(html)) !== null) {
      var cv = cm[1];
      try { cv = decodeURIComponent(cv); } catch (e) { /* 原值 */ }
      if (!clsSeen[cv]) { clsSeen[cv] = 1; clsArr.push(cv); }
    }
    clsArr = clsArr.slice(0, 3);
    var dr = html.match(/font-bold">导演<\/span><span[^>]*>\s*([\s\S]*?)<\/span>/);
    var ac = html.match(/font-bold">主演<\/span><span[^>]*>\s*([\s\S]*?)<\/span>/);
    var intro = html.match(/leading-relaxed reset-style">\s*([\s\S]*?)\s*<\/div>/);
    // 选集（两种样式共用一个锚点正则），按 origin 分组
    var order = [], data = {};
    var pat = new RegExp('<a href="\/' + kind + '\/' + hid + '\/' + mid + '\\.html\\?origin=([^&"]+)(?:&amp;|&)p=(\\d+)"([\\s\\S]*?)<\\/a>', 'g');
    var em;
    while ((em = pat.exec(html)) !== null) {
      var origin = em[1], p = em[2], inner = em[3];
      var title = '';
      var tm2 = inner.match(/data-title="([^"]*)"/);
      if (tm2) title = dhClean(tm2[1]);
      if (!title) {
        var txt = dhClean(inner);
        title = (txt.length > 0 && txt.length <= 16) ? txt : (kind === 'movie' ? '正片' : ('第' + p + '集'));
      }
      if (!data[origin]) { data[origin] = []; order.push(origin); }
      var pid = kind + '|' + hid + '|' + mid + '|' + origin + '|' + p;
      var dup = false;
      for (var j = 0; j < data[origin].length; j++) if (data[origin][j].pid === pid) dup = true;
      if (dup) continue;
      data[origin].push({ title: title, pid: pid });
    }
    if (!order.length) return { list: [{ vod_id: vid, vod_name: '', vod_content: '影片不存在或暂无播放源' }] };
    var froms = [], urls = [];
    var LINE_NAMES = { xiguam3u8: '西瓜资源', modum3u8: '魔都资源', jsm3u8: '极速资源', '1080zyk': '优质资源', lzm3u8: '量子资源', bfzym3u8: '暴风资源', dyttm3u8: '电影天堂', ffm3u8: '非凡资源', rym3u8: '如意资源', vip: '超级线路', wztv: 'WZ中转' };
    for (var oi = 0; oi < order.length; oi++) {
      var o = order[oi];
      froms.push(LINE_NAMES[o] || o);
      var parts = [];
      for (var pi = 0; pi < data[o].length; pi++) parts.push(data[o][pi].title + '$' + data[o][pi].pid);
      urls.push(parts.join('#'));
    }
    return {
      list: [{
        vod_id: vid, vod_name: name, vod_pic: pic, vod_year: year,
        vod_area: area ? (function () { try { return decodeURIComponent(area[1]); } catch (e) { return area[1]; } })() : '',
        type_name: clsArr.length ? clsArr.join(' / ') : (kind === 'movie' ? '电影' : '电视剧'),
        vod_actor: ac ? dhClean(ac[1]).replace(/[ ,]+$/, '') : '',
        vod_director: dr ? dhClean(dr[1]).replace(/[ ,]+$/, '') : '',
        vod_remarks: remark,
        vod_content: intro ? dhClean(intro[1]) : '',
        vod_play_from: froms.join('$$$'),
        vod_play_url: urls.join('$$$'),
      }],
    };
  }
  async function dhPlayCfg(kind, hid, mid, origin, p) {
    var url = '/' + kind + '/' + hid + '/' + mid + '.html?origin=' + encodeURIComponent(origin) + '&p=' + encodeURIComponent(p);
    var html = await dhFetch(url, dhAbs('/' + kind + '/' + hid + '-' + mid + '.html'));
    var m = String(html || '').match(/aa:\s*JSON\.parse\('([\s\S]*?)'\),/);
    if (!m) return '';
    var raw = m[1].replace(/\\u0022/g, '"').replace(/\\\//g, '/');
    var obj;
    try { obj = JSON.parse(raw); } catch (e) { return ''; }
    var u = String(obj.url || '');
    u = u.replace(/\\u0026/g, '&').replace(/\\u0022/g, '"').replace(/\\u0027/g, "'").replace(/\\\//g, '/');
    if (u && u.indexOf('http') !== 0) u = dhAbs(u);
    return u;
  }
  async function dhProbe(u) {
    // 文本级探活：playlist 可读且带分片行（CupO-X req 无二进制首片验证）
    try {
      var res = await __req(u, { headers: { 'User-Agent': DH_UA, 'Referer': dhAbs('/') }, timeout: 8000 });
      if (res.code !== 200 && res.code !== 206) return false;
      var text = String((res && res.content) || '');
      if (text.indexOf('#EXTM3U') < 0) return false;
      var lines = text.split('\n').filter(function (x) { var t = x.trim(); return t && t.charAt(0) !== '#'; });
      return lines.length > 0;
    } catch (e) { return false; }
  }
  async function play(flag, id, flags) {
    var parts = String(id || '').split('|');
    var header = { 'User-Agent': DH_UA, 'Referer': dhAbs('/') };
    if (parts.length < 5) return { parse: 1, url: String(id || ''), header: header };
    var kind = parts[0], hid = parts[1], mid = parts[2], origin = parts[3], p = parts[4];
    if (kind !== 'movie' && kind !== 'tv') kind = 'movie';
    var entry = await dhPlayCfg(kind, hid, mid, origin, p);
    var pageUrl = dhAbs('/' + kind + '/' + hid + '/' + mid + '.html?origin=' + encodeURIComponent(origin) + '&p=' + encodeURIComponent(p));
    if (!entry) return { parse: 1, url: pageUrl, header: header };
    if (await dhProbe(entry)) return { parse: 0, url: entry, header: header };
    return { parse: 1, url: entry, header: header };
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
