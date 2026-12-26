# -*- coding: utf-8 -*-
"""
[4K]爱看 — 爱看片片（iKanPP, https://www.ikanpp.com）TVBox Python 爬虫源

来源：GitHub 7788dev/PandaTv 内置 DRPY 线路 resources/drpy/ikanpp.js
      （official-routes.json / ikanpp-official.json 中 key=ikanpp-official 的「爱看（官方）」）
      按 2026-12-26 官网实时抓包复核后移植为单文件 Python 源（仅标准库，无第三方依赖）。

实测接口形态（2026-12-26，www.ikanpp.com）:
  - 首页：GET / 的 SSR 海报墙（article 卡片，含 /title/ik* 与 /short/kp* 两种）。
  - 分类/筛选/翻页：GET /api/library/browse?type=<movie|tv|anime|variety|documentary|all>
    &page=N&limit=48[&genre=&area=&lang=&year=&status=&sort=]
    返回 {page,pagecount,total,list:[{id,title,cover,rate,year,types,remarks,area,url}]}；
    短剧走独立接口 GET /api/short-dramas/browse?category=<类型|all>&page=N&limit=48
    [&year=2026&sort=hot]。
    注意后端怪癖：带筛选时 total/pagecount 会随页码漂移（每页 +48），翻页只看本页是否满 48；
    画质(quality) 与相对年份(今年/更早/90年代…) 后端直接忽略，故筛选里不暴露，年份用数字。
  - 搜索：优先 GET /api/suggest?q=<词>&limit=10（JSON，含海报/年份/状态/演员，最多 10 条）；
    失败才回退 /search 页 RSC initialResults + SSR 卡片。
  - 榜单：GET /ranking，解析 li 榜单行（名次/海报/片名/年份·类型），兜底 JSON-LD ItemList。
  - 详情：GET /title/ik<id>（自动 302 到带 slug 的规范地址）+ JSON-LD 元数据；
    短剧 GET /short/kp<id>（同样 302 到 slug 地址）+ JSON-LD @graph TVSeries。
  - 选集：GET /api/lines?title=ik<id> 或 kp<id>（加 &wait=1 可让服务端等结果，约 1s），
    需同源头（Referer=详情页，Sec-Fetch-Site: same-origin, Accept: application/json）。
    返回 {pending, seasons, defaultSeason, lines:[{sourceId, sourceName, season,
    adIntro, episodes:[{name,url}]}]}。详情页下载与选集接口并发拉取（页偶发 3~8s）。
  - 播放（影视）：只保留 official:* 官方线路（详见附录二），POST /__fortress/play-session
    （JSON {"wd":false,"ts":<ms>}）取 Set-Cookie: fp_ps=...，再带此 Cookie GET
    /api/play?...&exact=1&line=official:* 返回 {"url":...,"kind":"mp4|hls"}；每次切集/
    重试必须开全新会话，沿用旧 Cookie 会 424。
  - 播放（短剧）：/api/lines 给出的线路是暴风/非凡/魔都等直链 m3u8，另有站内
    /api/play?...&src=dpd_* 形式（bytevod，同样要 play-session Cookie 换 m3u8）；
    两类都在 detailContent 的 token 里区分（u=直链 / p=站内 play）。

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
import threading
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

FILTERS = {}

PAGE_SIZE = 48          # 站点 /api/library/browse 单页上限（实测 limit=60 会被钳到 48）

# 站点筛选面板的选项（2026-12-26 按 www.ikanpp.com 实测校准）：
#   * 只暴露后端真正生效的参数：genre / area / lang / year / status；
#     站点 UI 的「画质(4K/1080P/…)」实测后端直接忽略（传了与不传返回同一批），不放进筛选以免
#     「点了没变化」；站点 UI 的相对年份（今年/去年/更早/90年代/怀旧）同样被忽略，
#     这里换成年份数字（后端按 year=2026 才真正过滤）。
#   * 排序只有 人气高低(popularity) / 评分高低(rating) 生效；时间类与默认顺序一致，不单列。
_GENRES = {
    'movie': ['动作', '喜剧', '爱情', '科幻', '悬疑', '犯罪', '警匪', '枪战', '谍战',
              '惊悚', '恐怖', '战争', '灾难', '冒险', '奇幻', '魔幻', '武侠', '历史',
              '剧情', '传记', '动画', '歌舞'],
    'tv': ['古装', '仙侠', '都市', '悬疑', '刑侦', '谍战', '言情', '年代', '商战', '军旅',
           '武侠', '科幻', '律政', '医疗', '家庭', '偶像', '历史', '奇幻', '青春', '情景'],
    'anime': ['热血', '修真', '玄幻', '冒险', '科幻', '搞笑', '奇幻', '穿越', '异世界',
              '战斗', '校园', '恋爱', '日常', '治愈', '机战', '推理', '古风', '萌系',
              '游戏', '悬疑'],
    'variety': ['真人秀', '脱口秀', '音乐', '搞笑', '竞技', '恋爱', '访谈', '相声', '生活',
                '美食', '情感', '选秀', '游戏', '文化', '晚会', '亲子', '职场'],
    'documentary': ['自然', '地理', '宇宙', '历史', '人文', '美食', '军事', '考古', '科学',
                    '探险', '动物', '社会', '传记', '旅行', '科技', '灾难', '艺术'],
    'short': ['甜宠', '逆袭', '都市', '古装', '重生', '穿越', '年代', '战神', '悬疑', '漫剧'],
}
_AREAS = ['大陆', '香港', '台湾', '日本', '韩国', '欧美', '英国', '泰国', '其它']
_LANGS = ['国语', '粤语', '英语', '韩语', '日语', '西班牙语', '法语', '德语', '意大利语',
          '泰国语', '其它']
_YEARS = [str(y) for y in range(2026, 1999, -1)]
_STATUS = ['全集', '连载中']
_SORTS = [('默认', ''), ('人气高低', 'popularity'), ('评分高低', 'rating')]
_SHORT_YEARS = ['2026', '2025', '2024']
_SHORT_SORTS = [('默认', ''), ('人气高低', 'hot')]


def _opts(items):
    return [{'n': x, 'v': x} for x in items]


def _all_opts(items):
    return [{'n': '全部', 'v': ''}] + _opts(items)


for _cid in ('movie', 'tv', 'anime', 'variety', 'documentary'):
    FILTERS[_cid] = [
        {'key': 'genre', 'name': '类型', 'init': '全部',
         'value': _all_opts(_GENRES[_cid])},
        {'key': 'area', 'name': '地区', 'init': '全部',
         'value': _all_opts(_AREAS)},
        {'key': 'lang', 'name': '语言', 'init': '全部',
         'value': _all_opts(_LANGS)},
        {'key': 'year', 'name': '年份', 'init': '全部',
         'value': _all_opts(_YEARS)},
        {'key': 'status', 'name': '状态', 'init': '全部',
         'value': _all_opts(_STATUS)},
        {'key': 'sort', 'name': '排序', 'init': '默认',
         'value': [{'n': n, 'v': v} for n, v in _SORTS]},
    ]
FILTERS['short'] = [
    {'key': 'genre', 'name': '类型', 'init': '全部',
     'value': _all_opts(_GENRES['short'])},
    {'key': 'year', 'name': '年份', 'init': '全部',
     'value': _all_opts(_SHORT_YEARS)},
    {'key': 'sort', 'name': '排序', 'init': '默认',
     'value': [{'n': n, 'v': v} for n, v in _SHORT_SORTS]},
]

OFFICIAL_ID = re.compile(r'^official:[a-z0-9_-]{1,24}$')
TITLE_ID = re.compile(r'/title/(ik\d+)')
SHORT_PATH = re.compile(r'/short/(kp\d+)')
SHORT_ID = re.compile(r'^(?:kp)?(\d+)$')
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

    def _api_json(self, path, referer):
        """GET 同源 JSON 接口并解析；失败返回 None（调用方自行回退 SSR）。"""
        try:
            r = self._api(path, referer)
            if r.status_code < 200 or r.status_code >= 300:
                return None
            data = json.loads(r.text)
            return data if isinstance(data, dict) else None
        except Exception:
            return None

    @staticmethod
    def _library_cards(data):
        """把 /api/library/browse 的 list 转成 TVBox 卡片（站点主列表接口，48 条/页）。"""
        items, seen = [], set()
        for row in (data or {}).get('list') or []:
            if not isinstance(row, dict):
                continue
            vid = str(row.get('id') or '').strip()
            if not vid or vid in seen:
                continue
            name = _clean(row.get('title'))
            if not name:
                continue
            seen.add(vid)
            types = row.get('types') or []
            remarks = _clean(row.get('remarks'))
            if not remarks:
                rate = _clean(row.get('rate') or row.get('score'))
                remarks = (rate + '分') if rate else ''
            items.append({
                'vod_id': HOST + '/title/' + vid,
                'vod_name': name,
                'vod_pic': _abs(row.get('cover') or row.get('poster')),
                'vod_remarks': remarks,
                'vod_year': _clean(row.get('year')),
                'type_name': _clean(types[0]) if isinstance(types, list) and types else '',
                'vod_area': _clean(row.get('area')),
            })
        return items

    @staticmethod
    def _short_cards(data):
        """把 /api/short-dramas/browse 的 list 转成 TVBox 卡片。"""
        items, seen = [], set()
        for row in (data or {}).get('list') or []:
            if not isinstance(row, dict):
                continue
            raw = str(row.get('slug') or row.get('url') or row.get('id') or '')
            m = re.search(r'(kp\d+)', raw) or re.search(r'(\d+)', raw)
            if not m:
                continue
            key = m.group(1) if m.group(1).startswith('kp') else ('kp' + m.group(1))
            if key in seen:
                continue
            name = _clean(row.get('title'))
            if not name:
                continue
            seen.add(key)
            remarks = _clean(row.get('remarks'))
            if not remarks and row.get('episodes'):
                remarks = '全%s集' % row.get('episodes')
            items.append({
                'vod_id': HOST + '/short/' + key,
                'vod_name': name,
                'vod_pic': _abs(row.get('cover') or row.get('poster')),
                'vod_remarks': remarks,
                'vod_year': _clean(row.get('year')),
                'type_name': '短剧',
            })
        return items

    @staticmethod
    def _ranking(page):
        """解析 /ranking 榜单行（li 行含名次、h3 片名、img 海报、meta 年份·类型）。"""
        items, seen = [], set()
        for block in re.findall(r'<li\b[^>]*>([\s\S]*?)</li>', page or ''):
            m = TITLE_ID.search(block)
            if not m:
                continue
            vid = m.group(1)
            if vid in seen:
                continue
            h3 = re.search(r'<h3[^>]*>([\s\S]*?)</h3>', block)
            name = _clean(_decode(h3.group(1))) if h3 else ''
            if not name:
                im = re.search(r'<img[^>]*alt="([^"]*)"', block)
                name = _clean(_decode(im.group(1))) if im else ''
            if not name:
                continue
            seen.add(vid)
            rank = re.search(r'class="[^"]*\btext-amber-400\b[^"]*"[^>]*>\s*(\d{1,2})\s*<', block)
            if not rank:
                rank = re.search(r'>\s*(\d{1,2})\s*</div>', block)
            remarks = ('TOP%s' % rank.group(1)) if rank else ''
            meta = re.search(
                r'<span[^>]*class="[^"]*\btruncate\b[^"]*"[^>]*>([\s\S]*?)</span>', block)
            meta_t = _clean(_decode(meta.group(1))) if meta else ''
            ym = re.search(r'(?:19|20)\d{2}', meta_t)
            img = re.search(r'<img[^>]*src="([^"]+)"', block)
            parts = [x.strip() for x in meta_t.split('·') if x.strip()]
            items.append({
                'vod_id': HOST + '/title/' + vid,
                'vod_name': name,
                'vod_pic': _abs(_decode(img.group(1))) if img else '',
                'vod_remarks': remarks,
                'vod_year': ym.group(0) if ym else '',
                'type_name': parts[-1] if len(parts) > 1 else '',
            })
        if items:
            return items
        # 兜底：JSON-LD ItemList（日榜 10 条，字段最干净）
        for m in re.finditer(
                r'<script[^>]*application/ld\+json[^>]*>([\s\S]*?)</script>', page or ''):
            try:
                data = json.loads(m.group(1))
            except Exception:
                continue
            if not isinstance(data, dict) or data.get('@type') != 'ItemList':
                continue
            for pos, row in enumerate(data.get('itemListElement') or [], 1):
                if not isinstance(row, dict):
                    continue
                mm = TITLE_ID.search(str(row.get('url') or ''))
                name = _clean(row.get('name'))
                if not mm or not name or mm.group(1) in seen:
                    continue
                seen.add(mm.group(1))
                items.append({
                    'vod_id': HOST + '/title/' + mm.group(1),
                    'vod_name': name,
                    'vod_pic': _abs(row.get('image')),
                    'vod_remarks': 'TOP%d' % pos,
                })
        return items

    @staticmethod
    def _short_meta(page):
        """短剧详情页 JSON-LD（@graph 里的 TVSeries）+ meta description。"""
        meta = {}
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
                if isinstance(row, dict) and row.get('@type') == 'TVSeries':
                    meta = row
                    break
            if meta:
                break
        if not meta.get('description'):
            d = re.search(r'<meta[^>]+name="description"[^>]+content="([^"]*)"', page or '')
            if d:
                meta = dict(meta)
                meta['description'] = _decode(d.group(1))
        return meta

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
        """解析 SSR 海报卡片墙（影视 /title/ik* + 短剧 /short/kp*）；按 vid 去重。"""
        items = []
        seen = set()
        catalog = self._rsc_catalog(page)
        blocks = re.findall(r'<article\b[^>]*>([\s\S]*?)</article>', page or '')
        for block in blocks:
            m = TITLE_ID.search(block)
            short = False
            if not m:
                m = SHORT_PATH.search(block)
                short = True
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
            name = re.sub(r'^立即播放《(.*)》$', r'\1', name.strip())
            name = _clean(name)
            if not name:
                continue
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
                    remarks = _clean(re.sub(r'(19|20)\d{2}', '', remarks)).strip(' ·')
                    remarks = re.sub(r'(?:\s*·\s*){2,}', ' · ', remarks).strip(' ·')
            if not year and not short and vid in catalog:
                year = str(catalog[vid].get('year') or '')
            items.append({
                'vod_id': HOST + ('/short/' if short else '/title/') + vid,
                'vod_name': name,
                'vod_pic': pic,
                'vod_remarks': remarks,
                'vod_year': year,
                'type_name': '短剧' if short else '',
            })
        if items:
            return items
        # 兜底：无 article 卡片时扫普通链接
        for m in re.finditer(
                r'<a\b[^>]*href="(/(?:title|short)/((?:ik|kp)\d+)[^"]*)"[^>]*>([\s\S]*?)</a>',
                page or ''):
            vid = m.group(2)
            if vid in seen:
                continue
            name = _clean(m.group(3)) or (catalog.get(vid, {}).get('title') or '')
            if not name or name.startswith('立即播放'):
                continue
            seen.add(vid)
            items.append({
                'vod_id': HOST + ('/short/' if vid.startswith('kp') else '/title/') + vid,
                'vod_name': name,
                'vod_pic': '',
            })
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
        try:
            page = max(1, int(pg or 1))
        except Exception:
            page = 1
        ext = extend if isinstance(extend, dict) else {}

        def pick(key):
            v = str(ext.get(key) or '').strip()
            return '' if v in ('', '全部', '默认', '不限', 'all') else v

        # 榜单：解析 /ranking 榜单行（不再把名次/评分/年份拼成一坨）
        if cid == 'ranking':
            r = self._doc('/ranking')
            items = self._ranking(r.text)
            return {'list': items, 'page': 1, 'pagecount': 1, 'limit': len(items)}

        # 短剧：站点走独立列表接口 /api/short-dramas/browse（旧版 SSR 卡片墙解析不到 /short/kp* → 0 条）
        if cid == 'short':
            q = {'category': pick('genre') or 'all', 'page': page, 'limit': PAGE_SIZE}
            y = pick('year')
            if y:
                q['year'] = y
            if pick('sort') == 'hot':
                q['sort'] = 'hot'
            data = self._api_json('/api/short-dramas/browse?' + urlencode(q),
                                  HOST + '/short')
            if data and data.get('list'):
                items = self._short_cards(data)
                pc = int(data.get('pagecount') or 0)
                full = len(items) >= PAGE_SIZE
                if pc < page:
                    pc = page + 1 if full else page
                return {'list': items, 'page': page, 'pagecount': max(page, pc),
                        'limit': len(items)}
            items = self._cards(self._doc('/short').text)
            return {'list': items, 'page': page,
                    'pagecount': page + 1 if len(items) >= PAGE_SIZE else page,
                    'limit': len(items)}

        # 影视/动漫/综艺/纪录片：主列表接口 /api/library/browse（48 条/页、真分页，
        # 支持 genre/area/lang/year/status/sort；旧版 SSR 只有 32~41 条且无翻页）
        q = {'type': cid, 'page': page, 'limit': PAGE_SIZE}
        filtered = False
        for key in ('genre', 'area', 'lang', 'year', 'status'):
            v = pick(key)
            if v:
                q[key] = v
                filtered = True
        sort = pick('sort')
        if sort:
            q['sort'] = sort
        data = self._api_json('/api/library/browse?' + urlencode(q), HOST + '/' + cid)
        if data and data.get('list'):
            items = self._library_cards(data)
            full = len(items) >= PAGE_SIZE
            if filtered:
                # 实测带筛选/排序时后端 total/pagecount 会随页码漂移（每页 +48），不可信；
                # 以「本页是否满页」判断是否还有下一页，页数只增到 page+1 供壳翻页。
                pc = page + 1 if full else page
            else:
                try:
                    pc = int(data.get('pagecount') or 0)
                except Exception:
                    pc = 0
                if pc < page:
                    pc = page + 1 if full else page
            return {'list': items, 'page': page, 'pagecount': max(page, pc),
                    'limit': len(items)}

        # 兜底：接口异常时回退 SSR 卡片墙（保持旧行为）
        legacy = {}
        if pick('genre'):
            legacy['genre'] = pick('genre')
        if pick('area'):
            legacy['region'] = pick('area')
        if pick('year'):
            legacy['year'] = pick('year')
        path = '/' + cid + (('?' + urlencode(legacy)) if legacy else '')
        items = self._cards(self._doc(path).text)
        return {'list': items, 'page': page,
                'pagecount': page + 1 if len(items) >= PAGE_SIZE else page,
                'limit': len(items)}

    def searchContent(self, key, quick, pg='1'):
        kw = str(key or '').strip()
        page = int(pg or 1)
        items, seen = [], set()

        def add(vid, name, pic='', remarks='', year='', type_name='', actor=''):
            if not vid or vid in seen:
                return
            name = _clean(name)
            if not name:
                return
            seen.add(vid)
            row = {
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': _abs(pic),
                'vod_remarks': _clean(remarks),
                'vod_year': _clean(year),
                'type_name': _clean(type_name),
            }
            if actor:
                row['vod_actor'] = _clean(actor)
            items.append(row)

        # 站点搜索建议接口（同源 JSON）：带海报/年份/状态/演员，比搜索页 SSR 更全更快
        if kw:
            data = self._api_json('/api/suggest?' + urlencode({'q': kw, 'limit': 10}),
                                  HOST + '/')
            for row in (data or {}).get('items') or []:
                if not isinstance(row, dict):
                    continue
                raw = '%s %s' % (row.get('id') or '', row.get('href') or '')
                m = re.search(r'(ik\d+)', raw)
                k = re.search(r'(kp\d+)', raw)
                if m:
                    add(HOST + '/title/' + m.group(1), row.get('title'),
                        row.get('poster'), row.get('status'), row.get('year'),
                        row.get('typeLabel'), ' '.join(row.get('actors') or []))
                elif k:
                    add(HOST + '/short/' + k.group(1), row.get('title'),
                        row.get('poster'), row.get('status'), row.get('year'),
                        row.get('typeLabel') or '短剧',
                        ' '.join(row.get('actors') or []))
        if items:
            return {'list': items, 'page': 1, 'pagecount': 1, 'limit': len(items)}

        # 兜底：搜索页 RSC initialResults + SSR 卡片（旧行为）
        r = self._doc('/search?' + urlencode({'q': kw, 'page': page}))
        for row in self._rsc_results(r.text):
            vid = str(row.get('vod_id') or '')
            m = re.search(r'(ik\d+)', vid)
            if not m:
                continue
            add(HOST + '/title/' + m.group(1), row.get('vod_name'), row.get('vod_pic'),
                row.get('vod_remarks'), row.get('vod_year'), row.get('type_name'),
                row.get('vod_actor'))
        for card in self._cards(r.text):
            vid = card['vod_id'].rsplit('/', 1)[-1]
            add(card['vod_id'], card['vod_name'], card.get('vod_pic'),
                card.get('vod_remarks'), card.get('vod_year'), card.get('type_name'))
        return {'list': items, 'page': page, 'pagecount': page, 'limit': len(items)}

    def _short_detail(self, raw, sid):
        """短剧详情：/short/kp<id> 页 JSON-LD + /api/lines?title=kp<id>。

        短剧线路不是 official:*（暴风/非凡/魔都等采集线直链 m3u8，另有些是站内
        /api/play?... 需播放会话）；选集 token 分两类：
          {'u': 直链, 'r': 详情页}            → playerContent 直接返回直链
          {'p': '/api/play?...', 'r': 详情页} → playerContent 开新会话换 m3u8
        """
        canonical = HOST + '/short/' + sid
        # 详情页体积大（~140KB）且偶发 3~8s；选集接口加 wait=1 约 1s 直接出结果。
        # 两者并发拉，详情总耗时从「页 + 选集串行」压到「较慢的那一个」。
        page_box = {}

        def _load_page():
            try:
                page_box['page'] = self._doc('/short/' + sid).text
            except Exception:
                page_box['page'] = ''

        th = threading.Thread(target=_load_page)
        th.daemon = True
        th.start()
        lines_url = '/api/lines?title=' + sid + '&wait=1'
        state = {}
        for attempt in range(3):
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
            time.sleep(0.2)
        th.join(12)
        page = page_box.get('page', '')
        meta = self._short_meta(page)

        names, playlists = [], []
        for line in (state.get('lines') or []):
            if not isinstance(line, dict) or line.get('adIntro'):
                continue
            label = _clean(line.get('sourceName') or line.get('sourceId') or '线路')
            eps = []
            for ep in (line.get('episodes') or []):
                if not isinstance(ep, dict):
                    continue
                ep_name = _clean(ep.get('name'))
                url = str(ep.get('url') or '')
                if not ep_name or not url:
                    continue
                if url.startswith('https://'):
                    token = {'u': url, 'r': canonical}
                elif url.startswith('/api/play?'):
                    token = {'p': url, 'r': canonical}
                else:
                    continue
                eps.append(ep_name + '$' + quote(
                    json.dumps(token, separators=(',', ':')), safe=''))
            if not eps:
                continue
            lab, k = label, 2
            while lab in names:
                lab = '%s%d' % (label, k)
                k += 1
            names.append(lab)
            playlists.append('#'.join(eps))
            if len(names) >= 32:
                break

        if not names:
            return {'list': []}
        title = _clean(meta.get('name'))
        if not title:
            t = re.search(r'<h1[^>]*>([\s\S]*?)</h1>', page)
            title = _clean(t.group(1)) if t else ''
        if not title:
            t = re.search(r'<title>([\s\S]*?)</title>', page)
            title = _clean(t.group(1)).split('（')[0].split('(')[0].strip() if t else sid
        ym = re.search(r'((?:19|20)\d{2})', str(meta.get('datePublished') or ''))
        year = ym.group(1) if ym else ''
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
        genres = meta.get('genre')
        content = _clean(meta.get('description'))
        if genres and not content:
            content = '类型：' + (' '.join(genres) if isinstance(genres, list) else str(genres))
        vod = {
            'vod_id': canonical,
            'vod_name': title,
            'vod_year': year,
            'type_name': '短剧',
            'vod_area': '',
            'vod_pic': pic,
            'vod_content': content,
            'vod_play_from': '$$$'.join(names),
            'vod_play_url': '$$$'.join(playlists),
        }
        return {'list': [vod]}

    def detailContent(self, ids):
        raw = str(ids[0] if ids else '')
        sm = SHORT_PATH.search(raw) or re.search(r'(kp\d+)', raw)
        if sm:
            return self._short_detail(raw, sm.group(1))
        m = TITLE_ID.search(raw) or re.search(r'(ik\d+)', raw)
        if not m:
            return {'list': []}
        vid = m.group(1)
        canonical = HOST + '/title/' + vid
        page_box = {}

        def _load_page():
            try:
                page_box['page'] = self._doc('/title/' + vid).text
            except Exception:
                page_box['page'] = ''

        th = threading.Thread(target=_load_page)
        th.daemon = True
        th.start()
        lines_url = '/api/lines?title=' + vid + '&wait=1'
        state = {}
        for attempt in range(3):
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
            time.sleep(0.2)
        th.join(12)
        page = page_box.get('page', '')
        meta = self._metadata(page)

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

        # ---- 短剧直链（暴风/非凡/魔都等 m3u8/mp4）----
        direct = str(entry.get('u') or '')
        if direct:
            referer = str(entry.get('r') or '')
            if (not direct.startswith('https://')
                    or not referer.startswith(HOST + '/short/kp')):
                empty['msg'] = '爱看短剧播放入口无效'
                return empty
            result = {'parse': 0, 'url': direct, 'header': {'User-Agent': UA}}
            low = direct.split('?', 1)[0].lower()
            if low.endswith('.mp4'):
                result['type'] = 'mp4'
            elif low.endswith('.m3u8') or low.endswith('.m3u'):
                result['type'] = 'hls'
            return result

        # ---- 短剧站内 /api/play?...（bytevod 等，同样要 play-session 换会话）----
        short_path = str(entry.get('p') or '')
        if short_path:
            referer = str(entry.get('r') or '')
            if (not short_path.startswith('/api/play?')
                    or not referer.startswith(HOST + '/short/kp')):
                empty['msg'] = '爱看短剧播放入口无效'
                return empty
            for _ in range(2):
                cookie = self._play_session(referer)
                if not cookie:
                    continue
                r = self._api(short_path, referer, cookie=cookie)
                if r.status_code in (401, 403, 424):
                    continue
                if r.status_code < 200 or r.status_code >= 300:
                    continue
                try:
                    data = json.loads(r.text)
                except Exception:
                    continue
                if (isinstance(data, dict) and data.get('error') != 'unavailable'
                        and str(data.get('url') or '').startswith('https://')):
                    result = {'parse': 0, 'url': data['url'], 'header': {}}
                    kind = str(data.get('kind') or '').lower()
                    if kind == 'mp4':
                        result['type'] = 'mp4'
                    elif kind in ('hls', 'm3u8'):
                        result['type'] = 'hls'
                    return result
            empty['msg'] = '爱看短剧线路暂时不可用'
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
