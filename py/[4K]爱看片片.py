# -*- coding: utf-8 -*-
"""
[4K]爱看 — 爱看片片（iKanPP, https://www.ikanpp.com）TVBox Python 爬虫源

来源：GitHub 7788dev/PandaTv 内置 DRPY 线路 resources/drpy/ikanpp.js
      （official-routes.json / ikanpp-official.json 中 key=ikanpp-official 的「爱看（官方）」）
      按 2026-12-26 官网实时抓包复核后移植为单文件 Python 源（仅标准库，无第三方依赖）。

实测接口形态（2026-12-26，www.ikanpp.com）:
  - 首页/分类：GET / 或 /movie /tv /anime /variety /documentary /short /ranking
    分类页为 SSR 卡片墙（<article class="ik-col-poster">），无 ?page= 翻页；
    筛选走 query：?genre=<类型> / ?region=<地区>（值与站点导航一致）。
    注意：PandaTv 规则里的 /fyclass?page=N 现已 404，本站已改为频道路径。
  - 搜索：GET /search?q=<关键词>&page=<页>，结果在 RSC self.__next_f.push 的
    initialResults 里（SSR HTML 卡片可能为空），需解析 RSC 流；无 /api/search 接口。
  - 详情：GET /title/ik<id>（自动 302 到带 slug 的规范地址）+ JSON-LD 元数据。
  - 选集：GET /api/lines?title=ik<id>，需同源头（Referer=/title/ik<id>，
    Sec-Fetch-Site: same-origin, Accept: application/json）；pending=true 时
    重试 &wait=1。返回 {pending, seasons, defaultSeason, lines:[{sourceId,
    sourceName, season, adIntro, episodes:[{name,url}]}]}。
  - 播放：POST /__fortress/play-session（JSON body {"wd":false,"ts":<ms>}）
    取 Set-Cookie: fp_ps=...，再带此 Cookie GET /api/play?...&exact=1&line=official:*
    返回 {"url":"https://...","kind":"mp4|hls","line":"official:*"}。
    每次切集/重试必须开全新会话，沿用旧 Cookie 会 424。

关键实测坑（详见影视脚本开发指南 附录二）:
  1. HTML 请求必须带完整浏览器头（Sec-Fetch-Dest/Mode/Site + Upgrade-Insecure-Requests），
     否则 Cloudflare 返回 403（只有 UA 不够）。JSON 接口缺 Referer 也 403。
  2. 媒体直链（ByteDance 签名 mp4 等）带 Referer: https://www.ikanpp.com/ 会 403，
     不带 Referer 才 206；因此 playerContent 的 header 必须为空 {}。
  3. 只保留 official:* 官方无广告线路（4K极速/蓝光专线/4K备用/海外专线/4K超清/海外4K…）；
     实测 baofeng/feifan/modu/liangzi/ikun 等非官方采集线路大多返回非 JSON 或线路名不一致，
     与 PandaTv「只保留 official:*，不回退到普通采集线路」的结论一致。
  4. PandaTv 的「自动适应线路播放」由 App 端播放服务实现（健康评分/冷却/候选并发竞速/
     失败换源），不是内置源脚本能力；本源只负责提供稳定的 official:* 线路与直链。
"""

# @header({"searchable":1,"filterable":1,"quickSearch":1,"title":"爱看","lang":"py"})

import html as _html
import json
import re
import ssl
import sys
import time
from urllib.parse import quote, unquote, urlencode, urljoin
from urllib.request import Request, urlopen

sys.path.append('..')
try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = object

HOST = 'https://www.ikanpp.com'
UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/114.0.0.0 Safari/537.36')

DOC_HEADERS = {
    'User-Agent': UA,
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none',
    'Upgrade-Insecure-Requests': '1',
}

CATEGORIES = [
    ('movie', '电影'),
    ('tv', '剧集'),
    ('anime', '动漫'),
    ('variety', '综艺'),
    ('documentary', '纪录片'),
    ('short', '短剧'),
    ('ranking', '榜单'),
]

FILTERS = {
    'movie': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['动作', '动画', '最新', '科幻']]},
        {'key': 'region', 'name': '地区', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['华语', '欧美']]},
    ],
    'tv': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['古装', '悬疑']]},
        {'key': 'region', 'name': '地区', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['国产剧', '日剧', '美剧', '韩剧']]},
    ],
    'anime': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': '热血', 'v': '热血'}]},
        {'key': 'region', 'name': '地区', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['国产动画', '日本动画']]},
    ],
    'variety': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['恋爱', '脱口秀', '音乐']]},
    ],
    'documentary': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['历史', '科学', '美食', '自然']]},
    ],
    'short': [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': [{'n': v, 'v': v} for v in ['修真', '古装', '战神', '豪门', '重生']]},
    ],
}

OFFICIAL_ID = re.compile(r'^official:[a-z0-9_-]{1,24}$')
TITLE_ID = re.compile(r'/title/(ik\d+)')
COOKIE_ATTR = re.compile(
    r'^(expires|max-age|domain|path|samesite|priority|version|httponly|secure)$', re.I)
NEXT_F = re.compile(
    r'<script\b[^>]*>\s*self\.__next_f\.push\(([\s\S]*?)\)\s*;?\s*</script>', re.I)

try:
    _SSL_CTX = ssl._create_unverified_context()
except Exception:
    _SSL_CTX = None


def _clean(text):
    """清理分隔符与空白，避免 $$$ / # / $ 错位（指南 05 分隔符铁律）。"""
    s = re.sub(r'<[^>]+>', '', str(text or ''))
    s = _html.unescape(s)
    return re.sub(r'\s+', ' ', s).strip().replace('$', '＄').replace('#', '＃')


def _abs(path):
    if not path:
        return ''
    try:
        return urljoin(HOST, str(path))
    except Exception:
        return str(path)


def _decode(s):
    try:
        return _html.unescape(str(s or ''))
    except Exception:
        return str(s or '')


class _Resp(object):
    def __init__(self, status, text, headers, set_cookies, url):
        self.status_code = status
        self.text = text
        self.headers = headers
        self.set_cookies = set_cookies
        self.url = url


class Spider(BaseSpider):
    def init(self, extend=''):
        self.host = HOST
        self.headers = dict(DOC_HEADERS)
        self.options = {}
        if isinstance(extend, dict):
            self.options = extend
        elif extend:
            try:
                self.options = json.loads(extend)
            except Exception:
                self.options = {}

    def getName(self):
        return '爱看'

    # -------------------- HTTP --------------------

    def _http(self, path, headers=None, data=None, method='GET', timeout=12):
        url = path if str(path).startswith('http') else HOST + str(path)
        hd = dict(headers or DOC_HEADERS)
        hd.setdefault('User-Agent', UA)
        last_err = None
        for _ in range(2):
            try:
                req = Request(url, data=data, headers=hd, method=method)
                r = urlopen(req, timeout=timeout, context=_SSL_CTX)
            except Exception as e:
                if hasattr(e, 'read') and getattr(e, 'code', 0):
                    r = e
                else:
                    last_err = e
                    time.sleep(0.2)
                    continue
            try:
                body = r.read()
            except Exception as e:
                last_err = e
                time.sleep(0.2)
                continue
            text = body.decode('utf-8', 'replace') if isinstance(body, bytes) else str(body or '')
            raw = getattr(r, 'headers', {}) or {}
            hdrs = {}
            try:
                for k, v in raw.items():
                    hdrs[str(k).lower()] = str(v)
            except Exception:
                pass
            cookies = []
            try:
                cookies = raw.get_all('Set-Cookie') or []
            except Exception:
                if hdrs.get('set-cookie'):
                    cookies = [hdrs['set-cookie']]
            code = getattr(r, 'code', 0) or getattr(r, 'status', 0)
            if code in (502, 503, 504):
                last_err = RuntimeError('HTTP %s' % code)
                time.sleep(0.2)
                continue
            return _Resp(code, text, hdrs, cookies, getattr(r, 'geturl', lambda: url)())
        return _Resp(0, '', {}, [], url)

    def _doc(self, path):
        return self._http(path, headers=DOC_HEADERS)

    def _json_headers(self, referer):
        return {
            'User-Agent': UA,
            'Accept': 'application/json',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Referer': referer,
            'Sec-Fetch-Dest': 'empty',
            'Sec-Fetch-Mode': 'cors',
            'Sec-Fetch-Site': 'same-origin',
        }

    def _api(self, path, referer, cookie=None):
        hd = self._json_headers(referer)
        if cookie:
            hd['Cookie'] = cookie
        return self._http(path, headers=hd)

    @staticmethod
    def _cookies(raw_list):
        pairs = []
        order = []
        for raw in raw_list or []:
            for line in str(raw).split('\n'):
                for m in re.finditer(
                        r"(?:^|[,;]\s*)([!#$%&'*+.^_`|~\w-]+)=([^;,\r\n]*)", line.strip()):
                    key = m.group(1)
                    if COOKIE_ATTR.match(key):
                        continue
                    if key not in order:
                        order.append(key)
                    pairs.append((key, m.group(2)))
        lookup = dict(pairs)
        return '; '.join(k + '=' + lookup[k] for k in order)

    def _play_session(self, referer):
        hd = self._json_headers(referer)
        hd['Content-Type'] = 'application/json'
        body = json.dumps({'wd': False, 'ts': int(time.time() * 1000)}).encode('utf-8')
        r = self._http('/__fortress/play-session', headers=hd, data=body, method='POST')
        if r.status_code < 200 or r.status_code >= 300:
            return ''
        try:
            if json.loads(r.text).get('ok') is not True:
                return ''
        except Exception:
            return ''
        return self._cookies(r.set_cookies)

    # -------------------- 解析 --------------------

    @staticmethod
    def _rsc_stream(html):
        chunks = []
        for m in NEXT_F.finditer(html or ''):
            try:
                row = json.loads(m.group(1))
                if isinstance(row, list) and len(row) > 1 and row[0] == 1 and isinstance(row[1], str):
                    chunks.append(row[1])
            except Exception:
                continue
        return ''.join(chunks)

    @staticmethod
    def _rsc_results(html):
        """提取搜索页 RSC 流里的 initialResults。"""
        stream = Spider._rsc_stream(html)
        out = []
        if '"initialResults"' not in stream:
            return out

        def hook(pairs):
            d = dict(pairs)
            val = d.get('initialResults')
            if isinstance(val, list):
                for row in val:
                    if isinstance(row, dict):
                        out.append(row)
            return d

        for rec in stream.split('\n'):
            if '"initialResults"' not in rec:
                continue
            try:
                json.loads(re.sub(r'^[\da-f]+:', '', rec), object_pairs_hook=hook)
            except Exception:
                continue
        return out

    @staticmethod
    def _rsc_catalog(html):
        """提取 RSC 流里的片库实体（entityId/title/cover/year/updateBadge 等）。"""
        stream = Spider._rsc_stream(html)
        if '"entityId"' not in stream:
            return {}
        found = {}

        def hook(pairs):
            d = dict(pairs)
            eid = d.get('entityId')
            if isinstance(eid, str) and re.match(r'^ik\d+$', eid) and isinstance(d.get('title'), str):
                if eid not in found or len(d) > len(found[eid]):
                    found[eid] = d
            return d

        for rec in stream.split('\n'):
            if '"entityId"' not in rec:
                continue
            try:
                json.loads(re.sub(r'^[\da-f]+:', '', rec), object_pairs_hook=hook)
            except Exception:
                continue
        return found

    def _cards(self, page):
        """解析 SSR 海报卡片墙；返回按片名去重的 Vod 列表。"""
        items = []
        seen = set()
        catalog = self._rsc_catalog(page)
        blocks = re.findall(r'<article\b[^>]*>([\s\S]*?)</article>', page or '')
        for block in blocks:
            m = TITLE_ID.search(block)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            name = ''
            t = re.search(r'<h3[^>]*class="[^"]*ik-card-title[^"]*"[^>]*>([\s\S]*?)</h3>', block)
            if t:
                name = _decode(t.group(1))
            if not name:
                t = re.search(r'<img[^>]*alt="([^"]*)"', block)
                if t:
                    name = _decode(t.group(1))
            if not name:
                t = re.search(r'<a[^>]*title="([^"]*)"', block)
                if t:
                    name = _decode(t.group(1).split(' (')[0])
            name = _clean(name)
            if not name or name.startswith('立即播放《'):
                continue
            if name.startswith('立即播放《') and name.endswith('》'):
                name = name[5:-1]
            seen.add(vid)
            pic = ''
            t = re.search(r'<img[^>]*src="([^"]+)"', block)
            if t:
                pic = _abs(_decode(t.group(1)))
            remarks, year = '', ''
            t = re.search(r'<div[^>]*class="[^"]*ik-card-meta[^"]*"[^>]*>([\s\S]*?)</div>', block)
            if t:
                remarks = _clean(_decode(t.group(1)))
                y = re.search(r'(19|20)\d{2}', remarks)
                if y:
                    year = y.group(0)
            if not year and vid in catalog:
                year = str(catalog[vid].get('year') or '')
            items.append({
                'vod_id': HOST + '/title/' + vid,
                'vod_name': name,
                'vod_pic': pic,
                'vod_remarks': remarks,
                'vod_year': year,
            })
        if items:
            return items
        # 兜底：无 article 卡片时扫普通链接
        for m in re.finditer(r'<a\b[^>]*href="(/title/(ik\d+)[^"]*)"[^>]*>([\s\S]*?)</a>', page or ''):
            vid = m.group(2)
            if vid in seen:
                continue
            name = _clean(m.group(3)) or (catalog.get(vid, {}).get('title') or '')
            if not name or name.startswith('立即播放'):
                continue
            seen.add(vid)
            items.append({'vod_id': HOST + '/title/' + vid, 'vod_name': name, 'vod_pic': ''})
        return items

    @staticmethod
    def _metadata(page):
        for m in re.finditer(
                r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>([\s\S]*?)</script>',
                page or '', re.I):
            try:
                data = json.loads(m.group(1))
            except Exception:
                continue
            rows = data if isinstance(data, list) else (
                data.get('@graph') if isinstance(data, dict) else None) or [data]
            for row in rows:
                if isinstance(row, dict) and str(row.get('@type')) in ('Movie', 'TVSeries'):
                    return row
        return {}

    @staticmethod
    def _official_path(value, line):
        if not OFFICIAL_ID.match(str(line or '')) or not isinstance(value, str):
            return False
        path = value[len(HOST):] if value.startswith(HOST + '/') else value
        if not path.startswith('/api/play?') or not re.search(r'[?&]exact=1(?:&|$)', path):
            return False
        m = re.search(r'[?&]line=([^&]*)', path)
        try:
            return bool(m) and unquote(m.group(1)) == line
        except Exception:
            return False

    # -------------------- Spider 契约 --------------------

    def homeContent(self, filter):
        result = {'class': [{'type_id': k, 'type_name': n} for k, n in CATEGORIES]}
        if filter:
            result['filters'] = FILTERS
        return result

    def homeVideoContent(self):
        r = self._doc('/')
        return {'list': self._cards(r.text)}

    def categoryContent(self, tid, pg, filter, extend):
        cid = str(tid or 'movie')
        if cid not in dict(CATEGORIES):
            cid = 'movie'
        path = '/' + cid
        q = {}
        if isinstance(extend, dict):
            for key in ('genre', 'region', 'year'):
                val = str(extend.get(key) or '').strip()
                if val and val != '全部':
                    q[key] = val
        if q:
            path += '?' + urlencode(q)
        r = self._doc(path)
        items = self._cards(r.text)
        page = int(pg or 1)
        return {'list': items, 'page': page, 'pagecount': page, 'limit': len(items)}

    def searchContent(self, key, quick, pg='1'):
        page = int(pg or 1)
        r = self._doc('/search?' + urlencode({'q': str(key or ''), 'page': page}))
        items = []
        seen = set()
        # 搜索主结果在 RSC initialResults 中，字段比 SSR 卡片更完整
        for row in self._rsc_results(r.text):
            vid = str(row.get('vod_id') or '')
            m = re.search(r'(ik\d+)', vid)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            seen.add(vid)
            items.append({
                'vod_id': HOST + '/title/' + vid,
                'vod_name': _clean(row.get('vod_name')),
                'vod_pic': _abs(row.get('vod_pic')),
                'vod_remarks': _clean(row.get('vod_remarks')),
                'vod_year': _clean(row.get('vod_year')),
                'vod_actor': _clean(row.get('vod_actor')),
                'vod_director': _clean(row.get('vod_director')),
                'type_name': _clean(row.get('type_name')),
            })
        for card in self._cards(r.text):
            vid = re.search(r'(ik\d+)$', card['vod_id'])
            if vid and vid.group(1) not in seen:
                seen.add(vid.group(1))
                items.append(card)
        return {'list': items, 'page': page, 'pagecount': page, 'limit': len(items)}

    def detailContent(self, ids):
        raw = str(ids[0] if ids else '')
        m = TITLE_ID.search(raw) or re.search(r'(ik\d+)', raw)
        if not m:
            return {'list': []}
        vid = m.group(1)
        canonical = HOST + '/title/' + vid
        page = self._doc('/title/' + vid).text
        meta = self._metadata(page)
        lines_url = '/api/lines?title=' + vid
        state = {}
        for attempt in range(4):
            r = self._api(lines_url, canonical)
            if r.status_code < 200 or r.status_code >= 300:
                break
            try:
                state = json.loads(r.text)
            except Exception:
                state = {}
                break
            if not state.get('pending'):
                break
            time.sleep(0.3)
            lines_url = '/api/lines?title=' + vid + '&wait=1'

        seasons = state.get('seasons') or []
        season_names = {}
        for s in seasons:
            if isinstance(s, dict) and s.get('number') is not None:
                season_names[str(s.get('number'))] = _clean(s.get('name'))
        multi = len(season_names) > 1
        names, playlists = [], []
        for line in (state.get('lines') or []):
            if not isinstance(line, dict):
                continue
            sid = str(line.get('sourceId') or '')
            if not OFFICIAL_ID.match(sid) or line.get('adIntro'):
                continue
            label = _clean(line.get('sourceName') or sid)
            if multi and line.get('season') is not None:
                sn = str(line.get('season'))
                label = season_names.get(sn, '第%s季' % sn) + '·' + label
            eps = []
            for ep in (line.get('episodes') or []):
                if not isinstance(ep, dict):
                    continue
                ep_name = _clean(ep.get('name'))
                if not ep_name or not self._official_path(ep.get('url'), sid):
                    continue
                token = quote(json.dumps(
                    {'path': ep['url'], 'referer': canonical, 'line': sid},
                    separators=(',', ':')), safe='')
                eps.append(ep_name + '$' + token)
            if not eps:
                continue
            names.append(label)
            playlists.append('#'.join(eps))
            if len(names) >= 64:
                break

        title = _clean(meta.get('name'))
        if not title:
            t = re.search(r'<h1[^>]*>([\s\S]*?)</h1>', page)
            title = _clean(t.group(1)) if t else ''
        if not title:
            t = re.search(r'<title>([\s\S]*?)</title>', page)
            title = _clean(t.group(1)).split(' - ')[0] if t else vid
        ym = re.search(r'((?:19|20)\d{2})', str(meta.get('datePublished') or ''))
        if not ym:
            t = re.search(r'<title>[\s\S]*?\((\d{4})\)', page)
            ym = t or re.search(r'((?:19|20)\d{2})', title)
        year = ym.group(1) if ym else ''
        genres = meta.get('genre')
        genres = ' '.join(map(str, genres)) if isinstance(genres, list) else str(genres or '')
        country = meta.get('countryOfOrigin')
        if isinstance(country, list):
            area = ' '.join(_clean(c.get('name') if isinstance(c, dict) else c) for c in country)
        elif isinstance(country, dict):
            area = _clean(country.get('name'))
        else:
            area = _clean(country)
        image = meta.get('image')
        if isinstance(image, list):
            pic = _abs(image[0].get('url') if isinstance(image[0], dict) else image[0])
        elif isinstance(image, dict):
            pic = _abs(image.get('url'))
        else:
            pic = _abs(image)
        if not pic:
            t = re.search(r'<meta[^>]+property="og:image"[^>]+content="([^"]+)"', page)
            pic = _abs(_decode(t.group(1))) if t else ''
        vod_type = ('动漫' if re.search(r'动漫|动画', genres)
                    else '电影' if meta.get('@type') == 'Movie' else '电视剧')
        vod = {
            'vod_id': canonical,
            'vod_name': title,
            'vod_year': year,
            'type_name': vod_type,
            'vod_area': area,
            'vod_pic': pic,
            'vod_content': _clean(meta.get('description')),
            'vod_play_from': '$$$'.join(names),
            'vod_play_url': '$$$'.join(playlists),
        }
        return {'list': [vod]}

    @staticmethod
    def _decode_entry(value):
        raw = unquote(value) if '%' in value else value
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                return obj
        except Exception:
            pass
        return None

    def playerContent(self, flag, id, vipFlags):
        empty = {'parse': 0, 'url': '', 'header': {}, 'msg': '爱看官方线路暂时不可用'}
        entry = self._decode_entry(str(id or ''))
        if not entry:
            empty['msg'] = '爱看播放入口无效'
            return empty
        path = str(entry.get('path') or '')
        line = str(entry.get('line') or '')
        referer = str(entry.get('referer') or '')
        if (not self._official_path(path, line)
                or not referer.startswith(HOST + '/title/ik')):
            empty['msg'] = '爱看官方播放入口无效'
            return empty
        media = None
        # 每次尝试都用全新的播放会话，旧 Cookie 会导致 /api/play 返回 424
        for _ in range(2):
            cookie = self._play_session(referer)
            if not cookie:
                continue
            r = self._api(path, referer, cookie=cookie)
            if r.status_code in (401, 403, 424):
                continue
            if r.status_code < 200 or r.status_code >= 300:
                continue
            try:
                data = json.loads(r.text)
            except Exception:
                continue
            if not isinstance(data, dict) or data.get('error') == 'unavailable':
                continue
            if (data.get('line') == line and OFFICIAL_ID.match(str(data.get('line')))
                    and str(data.get('url') or '').startswith('https://')):
                media = data
                break
        if not media:
            return empty
        # 关键：不要给媒体直链加 Referer，否则 403
        headers = media.get('headers') or media.get('header') or {}
        result = {'parse': 0, 'url': media['url'], 'header': headers}
        kind = str(media.get('kind') or '').lower()
        if kind == 'mp4':
            result['type'] = 'mp4'
        elif kind in ('hls', 'm3u8'):
            result['type'] = 'hls'
        return result

    def localProxy(self, param):
        return [404, 'text/plain', 'Not Found', {}]

    def liveContent(self, url=''):
        return {'list': []}

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
