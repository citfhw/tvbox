// CupO-X（CatVodOpen 猫源）：厂长资源 www.4kcz.com
// 由 PandaTv 规则 changzhang.js 转换；选择器与取流逻辑保持一致。
// 分类与筛选：class_name/class_url 静态烘焙（Panda 版相同）。
(function () {
  'use strict';

  var CZ_HOST = 'https://www.4kcz.com';
  var CZ_UA = 'Mozilla/5.0 (Linux; Android 10) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36';
  var CZ_CLASSES = [
    ['zuixindianying', '最新电影'], ['dbtop250', '豆瓣Top250'], ['gaofenyingshi', '高分影视'],
    ['huayudianying', '华语电影'], ['oumeidianying', '欧美电影'], ['hanguodianying', '韩国电影'],
    ['ribendianying', '日本电影'], ['meijutt', '美剧'], ['hanjutv', '韩剧'], ['riju', '日剧'],
    ['gcj', '国产剧'], ['fanju', '番剧'], ['haiwaijuqita', '海外剧'], ['dongmanjuchangban', '剧场版'],
    ['movie_bt', '全部影片'],
  ];

  function czAbs(u, base) {
    u = String(u || '').trim();
    if (!u) return '';
    if (u.indexOf('//') === 0) return 'https:' + u;
    if (/^https?:/i.test(u)) return u;
    if (u.charAt(0) !== '/') u = '/' + u;
    return (base || CZ_HOST) + u;
  }

  function czReq(path, referer) {
    var headers = { 'User-Agent': CZ_UA, 'Accept-Language': 'zh-CN,zh;q=0.9', 'Referer': referer || (CZ_HOST + '/') };
    return req(path.indexOf('http') === 0 ? path : CZ_HOST + path, { headers: headers, timeout: 15000 });
  }

  function czMedia(url) {
    return /^https?:\/\/[^?#\s]+\.(?:m3u8|mp4)(?:[?#]|$)/i.test(String(url || ''));
  }

  function czDirect(url, referer, type) {
    return {
      parse: 0,
      url: String(url || '').replace(/&(?:amp|#0*38);/g, '&'),
      header: { Referer: referer || (CZ_HOST + '/'), 'User-Agent': CZ_UA },
    };
  }

  function czCards(html, page) {
    var seen = {};
    var list = [];
    var cards = pdfa(String(html || ''), 'li');
    for (var i = 0; i < cards.length; i++) {
      var card = cards[i];
      var pathM = String(pdfh(card, 'a[href*="/movie/"]&&href') || '').match(/\/movie\/\d+\.html/);
      if (!pathM || seen[pathM[0]]) continue;
      var name = String(pdfh(card, '.dytit a&&Text') || pdfh(card, 'img&&alt') || '').trim();
      if (!name) continue;
      seen[pathM[0]] = 1;
      var pic = pdfh(card, 'img&&data-original') || pdfh(card, 'img&&src') || '';
      list.push({
        vod_id: CZ_HOST + pathM[0],
        vod_name: name,
        vod_pic: pic && pic.indexOf('blank.gif') < 0 ? czAbs(pic) : '',
        vod_remarks: String(pdfh(card, '.jidi span&&Text') || pdfh(card, '.hdinfo span&&Text') || '').trim(),
      });
    }
    var pagecount = Number(page) || 1;
    var matches = String(html || '').match(/\/page\/(\d+)/g) || [];
    for (var m = 0; m < matches.length; m++) {
      var n = Number(matches[m].replace(/\D/g, '')) || 0;
      if (n > pagecount) pagecount = n;
    }
    return { page: Number(page) || 1, pagecount: pagecount, list: list };
  }

  function init(ext) { return ok(); }
  function home(filter) {
    var classes = [];
    for (var i = 0; i < CZ_CLASSES.length; i++) {
      classes.push({ type_id: CZ_CLASSES[i][0], type_name: CZ_CLASSES[i][1] });
    }
    return ok({ class: classes });
  }
  async function homeVod() {
    var res = await czReq('/zuixindianying');
    if (res.code !== 200) return ok({ list: [] });
    return ok({ list: czCards(res.content, 1).list.slice(0, 40) });
  }
  async function category(tid, pg, filter, extend) {
    var page = Math.max(1, Number(pg) || 1);
    var res = await czReq('/' + tid + '/page/' + page);
    return ok(czCards(res.content || '', page));
  }
  async function search(wd, quick, pg) {
    var page = Math.max(1, Number(pg) || 1);
    var res = await czReq('/nimasile?q=' + encodeURIComponent(String(wd || '').trim()));
    return ok(czCards(res.content || '', page));
  }
  async function detail(id) {
    var url = String(id || '');
    if (url.indexOf('http') !== 0) url = czAbs(url);
    var res = await czReq(url);
    var html = String(res.content || '');
    var name = String(pdfh(html, '.moviedteail_tt h1&&Text') || '').trim();
    if (!name) {
      var t = String(pdfh(html, 'title&&Text') || '');
      var tm = t.match(/《([^》]+)》/);
      if (tm) name = tm[1];
    }
    var info = {};
    var lis = pdfa(html, '.moviedteail_list li');
    for (var i = 0; i < lis.length; i++) {
      var text = String(pdfh(lis[i], 'li&&Text') || '').trim();
      var fm = text.match(/^([^：:]+)[：:]([\s\S]*)$/);
      if (fm) info[fm[1].trim()] = fm[2].replace(/\s+/g, ' ').trim();
    }
    var seen = {};
    var eps = [];
    var links = pdfa(html, '.paly_list_btn a[href]');
    for (var j = 0; j < links.length; j++) {
      var href = String(pdfh(links[j], 'a&&href') || '').trim();
      if (!href || /^(?:#|javascript:)/i.test(href)) continue;
      var full = czAbs(href);
      if (seen[full]) continue;
      seen[full] = 1;
      var label = String(pdfh(links[j], 'a&&Text') || '').replace(/[$#]/g, ' ').trim() || ('第' + (eps.length + 1) + '集');
      eps.push(label + '$' + full);
    }
    var pic = pd(html, '.dyimg img&&data-original', url) || pd(html, '.dyimg img&&src', url) || '';
    return ok({
      list: [{
        vod_id: url,
        vod_name: name,
        vod_year: info['年份'] || '',
        vod_area: info['地区'] || '',
        type_name: info['类型'] || '',
        vod_actor: info['主演'] || '',
        vod_director: info['导演'] || '',
        vod_content: String(pdfh(html, '.yp_context&&Text') || '').trim(),
        vod_pic: pic,
        vod_play_from: eps.length ? '厂长资源' : '',
        vod_play_url: eps.join('#'),
      }],
    });
  }
  async function play(flag, id, flags) {
    var input = String(id || '');
    if (czMedia(input)) return ok(czDirect(input, CZ_HOST + '/'));
    var res = await czReq(input);
    var html = String(res.content || '');
    var src = pdfh(html, '.videoplay iframe&&src') || pdfh(html, 'iframe.viframe&&src') || pdfh(html, 'iframe&&src') || '';
    var referer = input;
    if (src) {
      var frame = czAbs(src);
      if (czMedia(frame)) return ok(czDirect(frame, input));
      referer = frame.split(/[?#]/)[0].replace(/\/[^\/]*$/, '/');
      var param = frame.match(/[?&]url=([^&]+)/i);
      if (param) {
        var target = param[1];
        if (!czMedia(target)) { try { target = decodeURIComponent(target); } catch (e) { /* 播放器页面兜底 */ } }
        if (czMedia(target)) return ok(czDirect(target, referer));
      }
      var fres = await czReq(frame, input);
      html = String(fres.content || '');
    }
    html = html.replace(/\\\//g, '/');
    var file = html.match(/\b(?:const|var|let)\s+mysvg\s*=\s*['"](https?:\/\/[^'"\s<>]+)['"]/i);
    var kind = html.match(/\bart\.type\s*=\s*['"](mp4|hls|m3u8)['"]/i);
    if (file && kind && /\bart\.url\s*=\s*mysvg\b/.test(html)) return ok(czDirect(file[1], referer));
    var media = html.match(/https?:\/\/[^"'\s<>?#]+\.(?:m3u8|mp4)(?:\?[^"'\s<>]*)?(?=["'\s<>]|$)/i);
    if (media) return ok(czDirect(media[0], referer));
    return ok({ parse: 1, url: input, header: { Referer: CZ_HOST + '/', 'User-Agent': CZ_UA } });
  }

  function ok(data) { return data || {}; }

  globalThis.__JS_SPIDER__ = { init: init, home: home, homeVod: homeVod, category: category, detail: detail, search: search, play: play };
})();
