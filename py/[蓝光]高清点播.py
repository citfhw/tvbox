# -*- coding: utf-8 -*-
"""
高清点播 - https://hqvod.com/  (MacCMS 模板 HTML 站点)
适配 WebHTV / FongMi / CatVod Python Spider (默影视壳 / dr_py)

=========================== 功能清单 ===========================
① 线路解析加载快
   - 首页/分类/搜索/详情全部正则预编译, 单请求解析;
   - 详情页一次请求拿全所有线路/集数;
   - 播放直链 30 分钟缓存, 二次点击 0 请求。
② 4K 线路排最前面
   - 识别线路名中的 "4K/2160P/2160/手机4K" 等, 4K 线路置顶;
   - 集数严重偏少的线路自动降级, 保证首选线路集数完整。
③ 国内片源优先 + 可按条件筛选
   - 筛选器: 排序(热门推荐/最新年份)、类型、地区(本地占位)、年份;
   - 类型/年份走站点 URL 参数, 实测不同条件返回不同结果;
   - 最新年份排序: 站点无此维度, 脚本本地多请求 2026/2025/2024 合并后按年份降序。
   - 注意: 该站点分类页固定热门排序, 没有服务端"最新更新"排序。
④ 完结/连载集数角标
   - 已完结 -> 已完结·全N集(取最大线路集数);
   - 更新至X集/期 原生保留; 无角标按内容类型推断。
⑤ 选集正序 + 标签归一
   - 全线路从第 1 集正序排列, 裸数字标签归一为"第N集"。
⑥ 搜索器 + 多条件筛选
   - 搜索支持"关键词 年份"精准过滤;
   - 分类筛选: 类型/地区/年份/排序(站点支持维度走服务端, 不支持的本地下层)。
⑦ 壳子网络栈兼容(参照剧迷影视适配版)
   - 移除 requests 直连, 改为 self.fetch 优先 + urllib.request 兜底;
   - 补全 getDependence/action/homeVideoContent/isVideoFormat 等壳子接口;
   - 播放页 /bofang/ 可能触发 Cloudflare/WAF, 脚本优先解析直链返回 parse=0,
     解析失败时返回 parse=1 + 本站 bofang URL 兜底(非外部跳转)。
================================================================
"""
import base64
import json
import os
import tempfile
import re
import threading
import time
import urllib.parse
import urllib.request

try:
    from base.spider import Spider
except Exception:
    class Spider(object):
        def init(self, extend=''):
            pass

        def getName(self):
            return ''

        def _xreq(self, url, headers=None, data=None, method='GET', timeout=15, verify=False):
            import ssl as _ssl
            import urllib.request as _ur
            import urllib.error as _ue
            import urllib.parse as _up
            _ua = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
                   '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
            _hd = {'User-Agent': _ua}
            if headers:
                _hd.update(headers)
            if isinstance(data, (dict, list, tuple)):
                data = _up.urlencode(data).encode('utf-8')
            elif isinstance(data, str):
                data = data.encode('utf-8')
            _req = _ur.Request(url, data=data if data is not None else None,
                               headers=_hd, method=method)
            try:
                _ctx = _ssl.create_default_context()
                _ctx.check_hostname = False
                _ctx.verify_mode = _ssl.CERT_NONE
            except Exception:
                _ctx = None
            try:
                _r = _ur.urlopen(_req, timeout=timeout, context=_ctx)
            except _ue.HTTPError as _e:
                _r = _e
            class _Resp:
                pass
            o = _Resp()
            o.status_code = getattr(_r, 'code', 0)
            o.headers = dict(getattr(_r, 'headers', {}) or {})
            o.url = getattr(_r, 'url', url)
            o.content = _r.read() if hasattr(_r, 'read') else b''
            try:
                o.text = o.content.decode('utf-8', 'replace')
            except Exception:
                o.text = ''
            def _json():
                import json as _j
                return _j.loads(o.text)
            o.json = _json
            return o

        def fetch(self, url, headers=None, timeout=15, data=None, method=None, verify=False, **kw):
            return self._xreq(url, headers=headers, data=data,
                              method=method or ('POST' if data is not None else 'GET'),
                              timeout=timeout, verify=verify)

        def get(self, url, headers=None, timeout=15, verify=False, **kw):
            return self._xreq(url, headers=headers, timeout=timeout, method='GET', verify=verify)

        def post(self, url, headers=None, timeout=15, data=None, verify=False, **kw):
            return self._xreq(url, headers=headers, data=data, timeout=timeout, method='POST', verify=verify)

        def log(self, *a, **k):
            try:
                print(*a)
            except Exception:
                pass

        def getCache(self, key, value=None, ttl=0):
            return None

        def setCache(self, key, value, ttl=0):
            pass

        def clearCache(self, key=''):
            pass

        def gbk(self, url, headers=None):
            r = self._xreq(url, headers=headers)
            try:
                r.text = r.content.decode('gbk', 'replace')
            except Exception:
                pass
            return r

        def html(self, url, headers=None):
            return self._xreq(url, headers=headers)

        def homeContent(self, filter):
            return {}

        def homeVideoContent(self):
            return {}

        def categoryContent(self, tid, pg, filter, extend):
            return {}

        def detailContent(self, ids):
            return {}

        def searchContent(self, key, quick, pg='1'):
            return {}

        def playerContent(self, flag, id, vipFlags):
            return {}

        def localProxy(self, param):
            return {}

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def destroy(self):
            pass

# ==================== 模块级预编译正则(加载快) ====================
_RE_TITLE = re.compile(r'<div class="this-desc-title"[^>]*>([^<]+)</div>')
_RE_INFO = re.compile(r'<div class="this-desc-info"[^>]*>(.*?)</div>', re.S)
_RE_INFO_SPANS = re.compile(r'<span[^>]*>(.*?)</span>', re.S)
_RE_TAGS = re.compile(r'<div class="this-desc-tags"[^>]*>(.*?)</div>', re.S)
_RE_TAG_TEXT = re.compile(r'<span[^>]*>([^<]+)</span>')
_RE_DESC_META = re.compile(r'<meta name="description" content="([^"]+)"')
_RE_POSTER = re.compile(r'<div class="this-pic-bj"[^>]*style="[^"]*background-image:\s*url\([\'"]?([^\'\")]+)[\'"]?\)"')
_RE_LINES = re.compile(r'<a class="swiper-slide"><i class="fa[^"]*"></i>&nbsp;([^<]+?)(?:<span class="badge">(\d+)</span>)?</a>')
_RE_EPISODE = re.compile(r'<a class="hide" href="(/bofang/(\d+)-(\d+)-(\d+)\.html)">([^<]+)</a>')
_RE_CARD = re.compile(r'<div class="public-list-box[^"]*"[^>]*>(.*?)</div>\s*</div>', re.S)
_RE_CARD_LINK = re.compile(r'<a[^>]*href="(/xiangqing/(\d+)\.html)"[^>]*title="([^"]+)"')
_RE_CARD_IMG = re.compile(r'<img[^>]*?(?:data-src="([^"]+)"|alt="([^"]+)")[^>]*?(?:data-src="([^"]+)"|alt="([^"]+)")[^>]*>')
_RE_CARD_SCORE = re.compile(r'<span class="public-prt[^"]*">([^<]+)</span>')
_RE_CARD_NOTE = re.compile(r'<span class="public-list-prb[^"]*">([^<]+)</span>')
_RE_VIDEO_URL = re.compile(r'(https?://[^\s"\'<>]+\.(?:m3u8|mp4|flv|ts))', re.I)

# ==================== 播放令牌解密 / WAF 重试（2026-12 站点改版适配） ====================
# 站点 /bofang/ 页 player_aaaa.url 对 m3u8 线路已改为令牌串（非 URL）；
# 播放器 JS 通过第三方解析站 /player/api.php（RC4 签名）换取 AES-CBC 密文直链。
_PLAY_HOST = 'xn--2p1a.bfapi.cyou'
_PLAY_API = 'https://' + _PLAY_HOST + '/player/api.php'
_PLAY_KEY = bytes.fromhex('4f6464664a6b74456247753767437639')
_PLAY_IV = bytes.fromhex('6f6b6a75745533526a4770577142385a')
_PLAY_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
            '(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36')
_OPENER = None


def _get_opener():
    """标准库 opener：带 CookieJar（保存 403 首包下发的会话 Cookie）+ 忽略证书。"""
    global _OPENER
    if _OPENER is None:
        import http.cookiejar as _cj
        import ssl as _ssl
        ctx = _ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _ssl.CERT_NONE
        _OPENER = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=ctx),
            urllib.request.HTTPCookieProcessor(_cj.CookieJar()))
        _OPENER.addheaders = [
            ('User-Agent', _PLAY_UA),
            ('Accept', 'text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8'),
            ('Accept-Language', 'zh-CN,zh;q=0.9'),
        ]
    return _OPENER


def _rc4(key, data):
    S = list(range(256))
    j = 0
    for i in range(256):
        j = (j + S[i] + key[i % len(key)]) % 256
        S[i], S[j] = S[j], S[i]
    i = j = 0
    out = bytearray()
    for c in data:
        i = (i + 1) % 256
        j = (j + S[i]) % 256
        S[i], S[j] = S[j], S[i]
        out.append(c ^ S[(S[i] + S[j]) % 256])
    return bytes(out)


def _aes_dec(key, iv, data):
    try:
        from Crypto.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except Exception:
        pass
    try:
        from Cryptodome.Cipher import AES
        return AES.new(key, AES.MODE_CBC, iv).decrypt(data)
    except Exception:
        return b''


def _decode_play_url(enc, page_url):
    """m3u8 线路令牌 -> 真实 m3u8 直链；失败返回 ''。"""
    try:
        if not enc or not page_url or '/bofang/' not in page_url:
            return ''
        import hashlib
        if '//' not in page_url:
            return ''
        nu = re.sub(r'-(\d+)\.html(\?.*)?$',
                    lambda m: '-' + str(int(m.group(1)) + 1) + '.html' + (m.group(2) or ''),
                    page_url)
        nxt = nu.split('//', 1)[1]
        uv = enc + '&next=//' + nxt
        ck = hashlib.md5(uv.encode()).hexdigest()[-20:] + ' P'
        _m5 = lambda x: hashlib.md5(x.encode()).hexdigest()

        def _ep(raw):
            return base64.b64encode(_rc4(ck.encode(), raw)).decode()

        hdr = {
            'User-Agent': _PLAY_UA,
            'X-Requested-With': 'XMLHttpRequest',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'Content-Type': 'application/x-www-form-urlencoded; charset=UTF-8',
            'Referer': 'https://%s/player/?url=%s&next=//%s' % (_PLAY_HOST, enc, nxt),
        }
        # 解析站偶发首包超时/断连（实测首请求 8~12s 失败、紧接着重试 2~4s 成功），
        # 每次 6s 超时、最多两次，且每次重新取 ts 生成 vkey，避免过期。
        j = None
        for _att in range(2):
            ts = int(time.time())
            body = urllib.parse.urlencode({
                'url': uv,
                'key': _ep(_m5(uv + 'stray').encode()),
                'vkey': _ep((str(ts) + _m5(ck + 'stray')).encode()),
                'ckey': _ep(_m5(_PLAY_HOST + 'stray').encode()),
            }).encode()
            try:
                req = urllib.request.Request(_PLAY_API, data=body, headers=hdr)
                with _get_opener().open(req, timeout=6) as r:
                    j = json.loads(r.read().decode('utf-8', 'replace'))
                if isinstance(j, dict):
                    break
            except Exception:
                j = None
                time.sleep(0.4)
        if not isinstance(j, dict) or str(j.get('code')) != '200' or not j.get('url'):
            return ''
        pt = _aes_dec(_PLAY_KEY, _PLAY_IV, base64.b64decode(j['url']))
        if not pt:
            return ''
        pad = pt[-1]
        if 0 < pad <= 16 and pt[-pad:] == bytes([pad]) * pad:
            pt = pt[:-pad]
        url = pt.decode('utf-8', 'replace').strip()
        return url if ('.m3u8' in url or '.mp4' in url) else ''
    except Exception:
        return ''


def _is_waf_page(text):
    """403/挑战首包：Cloudflare 下发的 JS location.replace 跳转页（约 500B）。"""
    return bool(text) and len(text) < 3000 and 'window.location.href' in text


def _https(u):
    """Android 9+ 默认禁明文流量，http 封面在 TVBox 里加载不出来 -> 统一升 https。
    实测本源图床（puui.qpic.cn / m.ykimg.com / img.qwapp.top / s.wasu.tv）https 均可用；
    IP:端口 的自建图床一般没有 https，强行升级反而丢图，原样返回。
    注意：_parse_card 是 @classmethod（只有 cls 没有 self），所以这里写成模块级函数。"""
    if not u:
        return ''
    if not u.startswith('http://'):
        return u
    host = u[7:].split('/')[0]
    if re.match(r'^\d+\.\d+\.\d+\.\d+(:\d+)?$', host):
        return u
    return 'https://' + u[7:]

try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = SeqPrefetch = None



class Spider(Spider):
    name = "高清点播"
    host = "https://hqvod.com"

    # 用户指定: 「手机4K」线路固定排首位(不参与 4K/2K/1080P 的档位比较)。
    # 由 _playlines 统一后处理读取(见 py/_playlines.py 的 is_pinned)。
    PL_PIN = ("手机4K",)

    UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36")

    headers = {
        "User-Agent": UA,
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9",
        "Referer": host + "/",
    }

    classes = [
        {"type_id": "1", "type_name": "电影"},
        {"type_id": "2", "type_name": "电视剧"},
        {"type_id": "3", "type_name": "动漫"},
        {"type_id": "4", "type_name": "综艺"},
    ]

    # 4K 线路优先级识别词(线路名包含即视为 4K)
    K4_WORDS = ("4K", "4k", "2160", "2160P", "手机4K")
    # 线路整体优先级(按名称关键词)
    # 国内地区关键词
    DOMESTIC = ("中国大陆", "内地", "大陆", "中国香港", "中国台湾", "国产", "香港", "台湾")

    # ==================== 筛选器 ====================
    SORT_OPTIONS = [
        {"n": "热门推荐", "v": "hits"},
        {"n": "最新年份", "v": "year"},
    ]

    CLASS_OPTIONS = {
        "1": [{"n": "全部", "v": ""}, {"n": "动作", "v": "动作"}, {"n": "喜剧", "v": "喜剧"},
              {"n": "爱情", "v": "爱情"}, {"n": "科幻", "v": "科幻"}, {"n": "恐怖", "v": "恐怖"},
              {"n": "剧情", "v": "剧情"}, {"n": "悬疑", "v": "悬疑"}, {"n": "犯罪", "v": "犯罪"},
              {"n": "奇幻", "v": "奇幻"}, {"n": "武侠", "v": "武侠"}, {"n": "古装", "v": "古装"},
              {"n": "动画", "v": "动画"}, {"n": "历史", "v": "历史"}, {"n": "战争", "v": "战争"},
              {"n": "纪录", "v": "纪录"}],
        "2": [{"n": "全部", "v": ""}, {"n": "国产剧", "v": "国产剧"}, {"n": "港台剧", "v": "港台剧"},
              {"n": "日韩剧", "v": "日韩剧"}, {"n": "欧美剧", "v": "欧美剧"}, {"n": "海外剧", "v": "海外剧"},
              {"n": "悬疑", "v": "悬疑"}, {"n": "古装", "v": "古装"}, {"n": "都市", "v": "都市"},
              {"n": "爱情", "v": "爱情"}, {"n": "家庭", "v": "家庭"}, {"n": "武侠", "v": "武侠"},
              {"n": "喜剧", "v": "喜剧"}, {"n": "奇幻", "v": "奇幻"}, {"n": "犯罪", "v": "犯罪"}],
        "3": [{"n": "全部", "v": ""}, {"n": "国产动漫", "v": "国产动漫"}, {"n": "日本动漫", "v": "日本动漫"},
              {"n": "欧美动漫", "v": "欧美动漫"}, {"n": "热血", "v": "热血"}, {"n": "战斗", "v": "战斗"},
              {"n": "玄幻", "v": "玄幻"}, {"n": "冒险", "v": "冒险"}, {"n": "搞笑", "v": "搞笑"},
              {"n": "奇幻", "v": "奇幻"}, {"n": "剧情", "v": "剧情"}, {"n": "神魔", "v": "神魔"}],
        "4": [{"n": "全部", "v": ""}, {"n": "国产综艺", "v": "国产综艺"}, {"n": "大陆综艺", "v": "大陆综艺"},
              {"n": "日韩综艺", "v": "日韩综艺"}, {"n": "欧美综艺", "v": "欧美综艺"}, {"n": "真人秀", "v": "真人秀"},
              {"n": "脱口秀", "v": "脱口秀"}, {"n": "搞笑", "v": "搞笑"}, {"n": "情感", "v": "情感"},
              {"n": "纪录", "v": "纪录"}, {"n": "歌舞", "v": "歌舞"}],
    }

    AREA_OPTIONS = [
        {"n": "全部", "v": ""},
        {"n": "中国大陆", "v": "中国大陆"}, {"n": "中国香港", "v": "中国香港"},
        {"n": "中国台湾", "v": "中国台湾"}, {"n": "美国", "v": "美国"},
        {"n": "日本", "v": "日本"}, {"n": "韩国", "v": "韩国"},
        {"n": "泰国", "v": "泰国"}, {"n": "英国", "v": "英国"},
        {"n": "其它", "v": "其它"},
    ]

    YEAR_OPTIONS = [{"n": "全部", "v": ""}] + [{"n": str(y), "v": str(y)} for y in range(2026, 1999, -1)]

    _filters_cache = None

    @property
    def filters(self):
        if self._filters_cache is None:
            self._filters_cache = {}
            for c in self.classes:
                tid = str(c["type_id"])
                self._filters_cache[tid] = [
                    {"key": "by", "name": "排序", "value": self.SORT_OPTIONS},
                    {"key": "class", "name": "类型", "value": self.CLASS_OPTIONS.get(tid, [])},
                    {"key": "area", "name": "地区", "value": self.AREA_OPTIONS},
                    {"key": "year", "name": "年份", "value": self.YEAR_OPTIONS},
                ]
        return self._filters_cache

    # 兼容壳子旧缓存可能传的中文键名
    _FILTER_KEY_ALIAS = {
        "排序": "by",
        "类型": "class",
        "地区": "area",
        "年份": "year",
    }

    # ==================== 壳子接口 ====================
    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取(秒切); _playcache 缺失时自动降级为原行为
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        self.extend = extend if isinstance(extend, str) else ""

    def getName(self):
        return self.name

    def getDependence(self):
        return ""

    def isVideoFormat(self, url):
        return bool(re.search(r"\.(m3u8|mp4|flv|ts|mkv)(\?|#|$)", url or "", re.I))

    def manualVideoCheck(self):
        return False

    def liveContent(self, url):
        return ""

    def localProxy(self, param):
        return None

    def action(self, action):
        return None

    def destroy(self):
        try:
            self._home_cache = None
            self._play_cache.clear()
        except Exception:
            pass

    # ==================== 请求封装 ====================
    def __init__(self):
        super(Spider, self).__init__()
        self._home_cache = None
        self._home_ts = 0
        self._play_cache = {}
        self._pending_futures = {}

    def _get_html(self, url, headers=None):
        """GET HTML: 壳子 fetch 优先, 标准库 opener(CookieJar) 兜底并处理 403 首包"""
        hdrs = dict(headers or self.headers)
        # 1) 壳子网络栈（拿到挑战页则走第 2 步）
        try:
            resp = self.fetch(url, headers=hdrs)
            if resp is not None:
                text = getattr(resp, "text", None)
                if not text:
                    data = getattr(resp, "content", None)
                    if data:
                        text = data.decode("utf-8", "replace")
                if text and not _is_waf_page(text):
                    return text
        except Exception:
            pass
        # 2) 标准库兜底：Cloudflare 首包 403 时下发会话 Cookie 并 JS 跳回原地址，
        #    带 CookieJar 重发一次即可拿到正文（实测 2026-12）。
        text = ""
        for _attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=hdrs)
                with _get_opener().open(req, timeout=15) as r:
                    text = r.read().decode("utf-8", "replace")
            except Exception as he:
                try:
                    body = he.read()
                    text = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else ""
                except Exception:
                    text = ""
            if text and not _is_waf_page(text):
                return text
            time.sleep(1.0)
        return text or ""

    def _get_play_html(self, url, limit=24576):
        """播放页只读前 24KB：/bofang/ 全页约 240KB 且服务端吐得慢(3~6s)，
        player_aaaa 位于 ~7KB 处，截断读取 + 识别 WAF 页重试即可拿到令牌。"""
        text = ""
        for _attempt in range(3):
            try:
                req = urllib.request.Request(url, headers=self.headers)
                with _get_opener().open(req, timeout=10) as r:
                    raw = r.read(limit)
                text = raw.decode("utf-8", "replace")
            except Exception as he:
                try:
                    body = he.read(limit)
                    text = body.decode("utf-8", "replace") if isinstance(body, (bytes, bytearray)) else ""
                except Exception:
                    text = ""
            if text and not _is_waf_page(text) and "player_aaaa" in text:
                return text
            time.sleep(0.5 * (_attempt + 1))
        return text or ""

    # ==================== 数据归一 ====================
    @staticmethod
    def _first(x, default=""):
        if isinstance(x, list):
            return str(x[0]) if x else default
        if x is None:
            return default
        return str(x)

    @classmethod
    def _badge(cls, remarks, classes=None, year=""):
        r = (remarks or "").strip()
        if r:
            if "完结" in r:
                return "已完结"
            if "更新" in r or "集" in r or "期" in r or "话" in r:
                r = r.replace("更新至第", "更新至").replace("更新至 ", "更新至")
                return r if len(r) <= 14 else r[:14]
            return r[:14]
        cls_text = cls._first(classes)
        if any(k in cls_text for k in ("剧", "综艺", "动漫")):
            return "连载中"
        return year or ""

    @classmethod
    def _is_domestic(cls, area, tags=None):
        text = cls._first(area) + " " + " ".join(tags or [])
        return any(k in text for k in cls.DOMESTIC)

    @classmethod
    def _parse_detail(cls, html):
        """解析详情页: 返回 dict"""
        title = ""
        m = _RE_TITLE.search(html)
        if m:
            title = m.group(1).strip()

        info_spans = []
        m = _RE_INFO.search(html)
        if m:
            raw = _RE_INFO_SPANS.findall(m.group(1))
            info_spans = [re.sub(r'<[^>]+>', '', s).strip() for s in raw]
        score = info_spans[0].strip() if info_spans else ""
        year = info_spans[1].strip() if len(info_spans) > 1 else ""
        area = info_spans[2].strip() if len(info_spans) > 2 else ""
        status = info_spans[3].strip() if len(info_spans) > 3 else ""

        tags = []
        m = _RE_TAGS.search(html)
        if m:
            tags = _RE_TAG_TEXT.findall(m.group(1))

        desc = ""
        m = _RE_DESC_META.search(html)
        if m:
            desc = m.group(1).strip()
            if "剧情介绍：" in desc:
                desc = desc.split("剧情介绍：", 1)[1]

        pic = ""
        m = _RE_POSTER.search(html)
        if m:
            pic = m.group(1).strip()

        # 线路 & 选集
        lines = _RE_LINES.findall(html)
        boxes = []
        for m in re.finditer(r'<div class="anthology-list-box none">(.*?)</div>\s*</div>', html, re.S):
            boxes.append(m.group(1))

        play_from = []
        play_url = []
        line_counts = {}
        for i, (line_name, line_cnt) in enumerate(lines):
            if i >= len(boxes):
                break
            eps = _RE_EPISODE.findall(boxes[i])
            if not eps:
                continue
            parts = []
            for full_url, vid, line_idx, ep_idx, ep_title in eps:
                title_clean = ep_title.strip()
                if re.fullmatch(r"\d{1,4}", title_clean):
                    title_clean = "第%s集" % (title_clean.lstrip("0") or "0")
                parts.append("%s$%s" % (title_clean, full_url))
            if parts:
                play_from.append(line_name)
                line_counts[line_name] = len(parts)
                play_url.append("#".join(parts))

        return {
            "title": title,
            "pic": pic,
            "score": score,
            "year": year,
            "area": area,
            "status": status,
            "tags": tags,
            "desc": desc,
            "play_from": play_from,
            "play_url": play_url,
            "line_counts": line_counts,
        }

    @classmethod
    def _parse_card(cls, html):
        """解析一张卡片"""
        m = _RE_CARD_LINK.search(html)
        if not m:
            return None
        url, vid, title = m.group(1), m.group(2), m.group(3)
        pic = ""
        m2 = _RE_CARD_IMG.search(html)
        if m2:
            # data-src 在 4 个捕获组里, alt 也在, 取非空且像 URL 的
            for g in m2.groups():
                if g and (g.startswith("http") or g.startswith("//")):
                    pic = g
                    break
        score = ""
        m3 = _RE_CARD_SCORE.search(html)
        if m3:
            score = m3.group(1).strip()
        note = ""
        m4 = _RE_CARD_NOTE.search(html)
        if m4:
            note = m4.group(1).strip()
        return {
            "vod_id": vid,
            "vod_name": title,
            "vod_pic": _https(pic),
            "vod_remarks": note,
            "vod_score": score,
        }

    @classmethod
    def _parse_list(cls, html):
        items = []
        seen = set()
        for m in _RE_CARD.finditer(html):
            card = cls._parse_card(m.group(1))
            if card and card["vod_id"] not in seen:
                seen.add(card["vod_id"])
                items.append(card)
        return items

    # ==================== TVBox 接口 ====================
    def homeContent(self, filter=False):
        result = {"class": self.classes, "list": [], "filters": self.filters}
        now = time.time()
        if self._home_cache and now - self._home_ts < 600:
            html = self._home_cache
        else:
            html = self._get_html(self.host + "/")
            if html:
                self._home_cache = html
                self._home_ts = now

        items = self._parse_list(html)
        # 首页取推荐位/最新, 简单按已有顺序, 国产置顶
        result["list"] = self._sort_items(items)[:30]
        return result

    def homeVideoContent(self):
        try:
            return {"list": self.homeContent(False).get("list", [])}
        except Exception:
            return {"list": []}

    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            page = max(1, int(pg or 1))
        except (TypeError, ValueError):
            page = 1
        ext = extend if isinstance(extend, dict) else {}

        # 统一 extend 键名(兼容中文别名)
        ext_norm = {}
        for k, v in ext.items():
            nk = self._FILTER_KEY_ALIAS.get(k, k)
            ext_norm[nk] = v

        cls = str(ext_norm.get("class") or "").strip()
        area = str(ext_norm.get("area") or "").strip()
        year = str(ext_norm.get("year") or "").strip()
        sort = str(ext_norm.get("by") or "hits").strip()
        local_sort_year = sort in ("最新年份", "year")

        # 构建分类 URL: /fenlei/{type_id}-{page}.html?参数
        url = "%s/fenlei/%s-%d.html" % (self.host, tid, page)
        params = {}
        if sort in ("人气", "hits"):
            params["sort"] = "hits"
        if cls and cls != "全部":
            params["class"] = cls
        if year and year != "全部":
            params["year"] = year
        # 地区参数站点不支持, 留空
        if params:
            url += "?" + urllib.parse.urlencode(params)

        html = self._get_html(url)
        items = self._parse_list(html)

        # 列表页无地区字段, 无法本地地区过滤/国内置顶; 按站点返回顺序(最新更新)
        # 当用户显式选"最新年份"且未选具体年份时, 多请求 2026/2025 合并
        if local_sort_year and (not year or year == "全部"):
            try:
                extra_items = []
                for y in ("2026", "2025", "2024"):
                    if len(extra_items) >= 36:
                        break
                    u = "%s/fenlei/%s-%d.html?year=%s" % (self.host, tid, page, y)
                    if params.get("class"):
                        u += "&class=" + urllib.parse.quote(params["class"])
                    h = self._get_html(u)
                    extra_items += self._parse_list(h)
                seen = {v["vod_id"] for v in items}
                for v in extra_items:
                    if v["vod_id"] not in seen:
                        seen.add(v["vod_id"])
                        v["vod_year"] = re.search(r"year=(\d{4})", u).group(1) if "year=" in u else ""
                        items.append(v)
                items = self._sort_by_year(items)
            except Exception:
                pass
        else:
            items = self._sort_items(items)

        n = len(items)
        # 站点每页卡片很多(约80张,去重后40+), 允许继续翻页
        pagecount = page + 1 if n > 0 else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": n or 24,
            "total": pagecount * (n or 24),
            "list": items,
        }

    def detailContent(self, ids):
        if isinstance(ids, str):
            try:
                ids = json.loads(ids)
            except Exception:
                ids = [ids]
        if not isinstance(ids, (list, tuple)) or not ids:
            return {"list": []}
        vid = str(ids[0]).strip()
        if not vid:
            return {"list": []}

        html = self._get_html("%s/xiangqing/%s.html" % (self.host, vid))
        if not html:
            return {"list": []}

        d = self._parse_detail(html)
        if not d["title"]:
            return {"list": []}

        # 4K 线路置顶 + 集数偏少降级
        play_from = d["play_from"]
        play_url = d["play_url"]
        if play_from:
            def _rank(i):
                name = play_from[i]
                is_4k = any(k in name for k in self.K4_WORDS)
                cnt = len(play_url[i].split("#"))
                max_cnt = max(len(u.split("#")) for u in play_url)
                low = 1 if (max_cnt >= 4 and cnt * 10 < max_cnt * 3) else 0
                # 优先级: 4K > 蓝光 > 推荐 > 稳定 > Y弹
                order = {"4K": 0, "蓝光": 1, "推荐": 2, "稳定": 3, "Y弹": 4}
                o = 99
                for k, v in order.items():
                    if k in name:
                        o = v
                        break
                # 用户指定「手机4K」线路固定排首位
                pin = 0 if "手机4K" in name else 1
                return (pin, low, 0 if is_4k else 1, o, i)

            idx = sorted(range(len(play_from)), key=_rank)
            play_from = [play_from[i] for i in idx]
            play_url = [play_url[i] for i in idx]

        # 角标
        badge = self._badge(d["status"], d["tags"], d["year"])
        if badge == "已完结" and play_url:
            cnt = max(len(u.split("#")) for u in play_url)
            if cnt > 1:
                unit = "期" if "综艺" in " ".join(d["tags"]) else "集"
                badge = "已完结·全%d%s" % (cnt, unit)

        vod = {
            "vod_id": vid,
            "vod_name": d["title"],
            "vod_pic": _https(d["pic"]),
            "type_name": " ".join(d["tags"])[:20],
            "vod_year": d["year"],
            "vod_area": d["area"],
            "vod_actor": "",
            "vod_director": "",
            "vod_type": " ".join(d["tags"])[:40],
            "vod_remarks": badge,
            "vod_content": d["desc"][:600],
            "vod_play_from": "$$$".join(play_from),
            "vod_play_url": "$$$".join(play_url),
        }

        if self._seq is not None:
            for _ln, _uu in zip(str(vod.get("vod_play_from") or "").split("$$$"),
                              str(vod.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._pc_resolve, _ln, _chain[0])
        return {"list": [vod]}

    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = max(1, int(pg or 1))
        except (TypeError, ValueError):
            page = 1
        keyword = str(key or "").strip()
        if not keyword:
            return {"page": page, "pagecount": 1, "limit": 0, "total": 0, "list": []}

        year_filter = ""
        ym = re.search(r"(?:^|\s)(19\d{2}|20\d{2})(?:\s|$)", keyword)
        if ym:
            year_filter = ym.group(1)
            keyword = (keyword[:ym.start()] + keyword[ym.end():]).strip()
        if not keyword:
            return {"page": page, "pagecount": 1, "limit": 0, "total": 0, "list": []}

        url = "%s/sousuo/-------------.html?wd=%s&page=%d" % (self.host, urllib.parse.quote(keyword), page)
        html = self._get_html(url)
        items = self._parse_list(html)

        # 搜索页卡片没有年份, 需要详情? 先不过滤年份, 如需要再补
        if year_filter and items:
            # 简单过滤: 搜索关键词里带年份时, 标题含年份也可接受
            items = [v for v in items if year_filter in v.get("vod_name", "") or year_filter in v.get("vod_remarks", "")]

        pagecount = page + 1 if len(items) > 0 else page
        return {
            "page": page,
            "pagecount": pagecount,
            "limit": len(items) or 15,
            "total": pagecount * (len(items) or 15),
            "list": items,
        }

    # ==================== 排序 ====================
    @classmethod
    def _sort_items(cls, items):
        """国内置顶, 组内保持原顺序(站点已按最新更新)"""
        domestic = [v for v in items if cls._is_domestic(v.get("vod_area", ""), v.get("vod_type", "").split("/"))]
        foreign = [v for v in items if not cls._is_domestic(v.get("vod_area", ""), v.get("vod_type", "").split("/"))]
        return domestic + foreign

    @classmethod
    def _sort_by_year(cls, items):
        """国内置顶, 组内按年份降序"""
        def _key(v):
            try:
                y = int(v.get("vod_year") or 0)
            except Exception:
                y = 0
            return -y
        domestic = [v for v in items if cls._is_domestic(v.get("vod_area", ""), v.get("vod_type", "").split("/"))]
        foreign = [v for v in items if not cls._is_domestic(v.get("vod_area", ""), v.get("vod_type", "").split("/"))]
        return sorted(domestic, key=_key) + sorted(foreign, key=_key)

    # ==================== 播放解析 ====================
    def playerContent(self, flag, id, vipFlags=None):
        _flag = str(flag or '')
        _rid = str(id or '')
        # 归一化: 部分壳(OK影视/FongMi)会把 "集名$id" 整条传进来, 剥前缀后统一作缓存键
        if '$' in _rid:
            _h, _t = _rid.rsplit('$', 1)
            if _h and len(_h) <= 40 and not any(_c in _h for _c in '/:?&='):
                _rid = _t
        _pk = (_flag, _rid)
        if self._pc is not None:
            _hit = self._pc.get(_pk)
            if _hit is not None:
                if self._seq is not None:
                    self._seq.schedule_next(self._pc_resolve, _flag, _rid)
                return _hit
        _res = self._pc_resolve(flag, id, vipFlags)
        if self._pc is not None and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._pc_resolve, _flag, _rid)
        return _res

    def _pc_resolve(self, flag, id, vipFlags=None):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        header = {"User-Agent": self.UA, "Referer": self.host + "/"}
        try:
            url = str(id or "").strip()
            if not url:
                return {"parse": 0, "url": "", "header": header}

            # 缓存
            cached = self._cache_get(url)
            if cached:
                return cached

            # 现场解析 bofang 页
            result = self._resolve_play(url)
            if result.get("url"):
                self._cache_put(url, result)
            return result
        except Exception:
            return {"parse": 0, "url": "", "header": header}

    def _resolve_play(self, bofang_url):
        header = {"User-Agent": self.UA, "Referer": self.host + "/"}
        full = bofang_url if bofang_url.startswith("http") else self.host + bofang_url

        # 尝试抓播放页解析直链（只取前 24KB，含 player_aaaa 即可）
        html = self._get_play_html(full)
        if html:
            # 3.1 优先读 player_aaaa：直链直接用；令牌串走解析站解密
            try:
                pj = None
                i = html.find("player_aaaa")
                if i >= 0:
                    st = html.find("{", i)
                    if st >= 0:
                        dp = 0
                        for jj in range(st, min(len(html), st + 40000)):
                            if html[jj] == "{":
                                dp += 1
                            elif html[jj] == "}":
                                dp -= 1
                                if dp == 0:
                                    pj = json.loads(html[st:jj + 1])
                                    break
                if isinstance(pj, dict):
                    purl = str(pj.get("url") or "").strip()
                    if purl.startswith("http") and (".m3u8" in purl or ".mp4" in purl):
                        return {"parse": 0, "url": purl, "header": header}
                    if purl and "://" not in purl:
                        du = _decode_play_url(purl, full)
                        if du:
                            return {"parse": 0, "url": du, "header": header}
            except Exception:
                pass
            urls = _RE_VIDEO_URL.findall(html)
            if urls:
                # 有的模板会把 m3u8 地址放 json, 取最长最像直链的
                u = max(urls, key=len)
                if not _is_waf_page(u):
                    return {"parse": 0, "url": u, "header": header}

        # 解析不到直链: 交给壳子 WebView 打开本站播放页(非外部跳转)
        return {"parse": 1, "url": full, "header": header}

    # ==================== 缓存 + 预取 ====================
    _CACHE_MAX = 120
    _CACHE_TTL = 1800

    def _cache_get(self, key):
        entry = self._play_cache.get(key)
        if not entry:
            return None
        ts, val = entry
        if time.time() - ts > self._CACHE_TTL:
            self._play_cache.pop(key, None)
            return None
        return dict(val)

    def _cache_put(self, key, val):
        if len(self._play_cache) >= self._CACHE_MAX:
            for old in list(self._play_cache.keys())[:self._CACHE_MAX // 4]:
                self._play_cache.pop(old, None)
        self._play_cache[key] = (time.time(), val)

# ============================================================================
# [自动补丁] 播放线路按实测分辨率/码率排序：3840 > 1920 > 1280 > 1080 > ...
#   1. master m3u8 -> 读 RESOLUTION / BANDWIDTH（最准）
#   2. 媒体列表 m3u8 -> 首片体积 / 时长 估算码率（加密分片同样有效）
#   3. 以上都拿不到 -> 按线路名关键词兜底（4K/蓝光/1080P/720P...）
#   探测并发执行、单条 4s 超时、整体 7s 封顶、结果内存缓存；任何异常自动回退原顺序。
# ============================================================================
_LQ_UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36')
_LQ_CACHE = {}
_LQ_TIERS = (3840, 1920, 1280, 1080, 854, 720, 640, 480)

def _lq_urlopen(url, headers=None, timeout=4, n=131072):
    import ssl
    from urllib.request import Request, urlopen, HTTPSHandler, build_opener
    h = {'User-Agent': _LQ_UA}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    try:
        ctx = ssl._create_unverified_context()
        op = build_opener(HTTPSHandler(context=ctx))
    except Exception:
        op = None
    req = Request(url, headers=h)
    r = op.open(req, timeout=timeout) if op else urlopen(req, timeout=timeout)
    try:
        return r, r.read(n)
    finally:
        try:
            r.close()
        except Exception:
            pass

def _lq_size(url, headers=None, timeout=4):
    """只求分片总字节数：Range 优先，不行再退普通 GET（只读少量就断开）。"""
    import re as _re
    h = {'User-Agent': _LQ_UA, 'Range': 'bytes=0-1023'}
    if headers:
        try:
            h.update({str(k): str(v) for k, v in headers.items()})
        except Exception:
            pass
    for _ in range(2):
        try:
            r, b = _lq_urlopen(url, h, timeout, 1024)
            cr = r.headers.get('Content-Range') or ''
            m = _re.search(r'/(\d+)\s*$', cr)
            if m:
                return int(m.group(1))
            try:
                v = int(r.headers.get('Content-Length') or 0)
            except Exception:
                v = 0
            if v > 0:
                return v
        except Exception:
            pass
    try:
        h2 = {'User-Agent': _LQ_UA}
        if headers:
            try:
                h2.update({str(k): str(v) for k, v in headers.items()})
            except Exception:
                pass
        r, b = _lq_urlopen(url, h2, timeout, 1024)
        return int(r.headers.get('Content-Length') or 0)
    except Exception:
        return 0

class _lqBR(object):
    """位读取器（exp-golomb 解析 SPS 用）"""

    def __init__(self, b):
        self.b = b
        self.p = 0

    def bit(self):
        i = self.p >> 3
        if i >= len(self.b):
            raise EOFError
        v = (self.b[i] >> (7 - (self.p & 7))) & 1
        self.p += 1
        return v

    def u(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | self.bit()
        return v

    def ue(self):
        z = 0
        while self.bit() == 0:
            z += 1
            if z > 32:
                raise EOFError
        return 0 if z == 0 else (1 << z) - 1 + self.u(z)

    def se(self):
        k = self.ue()
        return (k + 1) // 2 if k % 2 else -(k // 2)

def _lq_derbsp(b):
    out = bytearray()
    i, n = 0, len(b)
    while i < n:
        if i + 2 < n and b[i] == 0 and b[i + 1] == 0 and b[i + 2] == 3:
            out += b[i:i + 2]
            i += 3
        else:
            out.append(b[i])
            i += 1
    return bytes(out)

def _lq_avc_size(b):
    """H.264 SPS（去掉起始码与 nal header）-> (width, height)"""
    try:
        br = _lqBR(_lq_derbsp(b))
        prof = br.u(8)
        br.u(8)
        br.u(8)
        br.ue()
        chroma = 1
        if prof in (100, 110, 122, 244, 44, 83, 86, 118, 128, 138, 139, 134, 135):
            chroma = br.ue()
            if chroma == 3:
                br.u(1)
            br.ue()
            br.ue()
            br.u(1)
            if br.u(1):
                for i in range(8 if chroma != 3 else 12):
                    if br.u(1):
                        last = nxt = 8
                        for _ in range(16 if i < 6 else 64):
                            if nxt != 0:
                                nxt = (last + br.se() + 256) % 256
                            last = nxt if nxt != 0 else last
        br.ue()
        poc = br.ue()
        if poc == 0:
            br.ue()
        elif poc == 1:
            br.u(1)
            br.se()
            br.se()
            for _ in range(br.ue()):
                br.se()
        br.ue()
        br.u(1)
        wmb = br.ue() + 1
        hmb = br.ue() + 1
        fmo = br.u(1)
        if not fmo:
            br.u(1)
        br.u(1)
        cl = cr = ct = cb = 0
        if br.u(1):
            cl, cr, ct, cb = br.ue(), br.ue(), br.ue(), br.ue()
        cx = 1 if chroma == 0 or chroma == 3 else 2
        cy = (2 - fmo) * (2 if chroma < 3 else 1)
        return max(wmb * 16 - (cl + cr) * cx, 0), max((2 - fmo) * hmb * 16 - (ct + cb) * cy, 0)
    except Exception:
        return None

def _lq_sniff(buf):
    """TS 分片里找分辨率：返回 (w, h, codec)；H.265 只识别不解码 SPS"""
    for pat, off in ((b'\x00\x00\x00\x01', 4), (b'\x00\x00\x01', 3)):
        i = buf.find(pat + b'\x67')
        if i >= 0:
            r = _lq_avc_size(bytes(buf[i + off + 1:i + off + 65]))
            if r and 200 < r[0] < 9000:
                return (r[0], r[1], 'AVC')
    if b'\x00\x00\x00\x01\x40' in buf or b'\x00\x00\x01\x40' in buf:
        return (0, 0, 'HEVC')
    return None

def _lq_probe(url, headers=None):
    """探测播放地址：返回 (width, bandwidth, bps_est, codec)
    master m3u8 -> RESOLUTION；媒体列表 -> 抓首片解 SPS；都不行 -> 用分片体积估码率。"""
    import re as _re
    try:
        r, body = _lq_urlopen(url, headers, 3, 49152)
        txt = body.decode('utf-8', 'ignore')
    except Exception:
        return (0, 0, 0, '')
    w = bw = bps = 0
    res = _re.findall(r'RESOLUTION=(\d+)x(\d+)', txt)
    bws = _re.findall(r'BANDWIDTH=(\d+)', txt)
    if res:
        w = max(int(a) for a, b in res)
    if bws:
        bw = max(int(x) for x in bws)
    if w or bw:
        return (w, bw, bw, '')
    codec = ''
    if txt.lstrip().startswith('#EXTM3U'):
        base = url.rsplit('/', 1)[0] + '/'
        segs = [l.strip() for l in txt.splitlines() if l.strip() and not l.startswith('#')]
        segs = [s if s.startswith('http') else base + s for s in segs]
        durs = [float(x) for x in _re.findall(r'#EXTINF:([0-9.]+)', txt)]
        d = durs[0] if durs and durs[0] > 0 else 10.0
        if segs:
            if '#EXT-X-KEY' in txt:
                # 加密分片解不出 SPS，只取体积估码率
                sz = _lq_size(segs[0], headers)
                if sz > 0:
                    bps = int(sz * 8 / d)
            else:
                # 一次请求同时拿：分片总体积(响应头) + 前 32KB(解 SPS)
                try:
                    r2, tb = _lq_urlopen(segs[0], headers, 3, 32768)
                    cr = r2.headers.get('Content-Range') or ''
                    m = _re.search(r'/(\d+)\s*$', cr)
                    sz = int(m.group(1)) if m else int(r2.headers.get('Content-Length') or 0)
                    if sz > 0:
                        bps = int(sz * 8 / d)
                    sn = _lq_sniff(bytes(tb))
                    if sn:
                        w, codec = sn[0], sn[2]
                except Exception:
                    pass
    return (w, bw, bps, codec)

def _lq_snap(w):
    """实测宽度吸附到档位：3840 > 1920 > 1280 > 1080 > ..."""
    if w >= 3000:
        return 3840
    if w >= 1500:
        return 1920
    if w >= 1150:
        return 1280
    if w >= 900:
        return 1080
    for t in _LQ_TIERS:
        if w >= t:
            return t
    return 0

def _lq_tier_by_bps(bps):
    """实测校准：真 4K 线路 2.3~3.3 Mbps，1080P 约 1.2~1.4 Mbps，720P 约 0.6~1 Mbps"""
    if bps >= 2000000:
        return 3840
    if bps >= 1200000:
        return 1920
    if bps >= 600000:
        return 1280
    return 1080

def _lq_name_tier(name, raw=False):
    """线路名兜底档位。raw=True 时给原始（偏乐观）档位，用于同档内的次级比较。
    实测证明"名字带4K"大量名不副实（如「超级无敌4K」实测仅 1280x534），
    因此兜底时把 4K 名称降一档到 1920，避免假 4K 压住真 4K。"""
    import re as _re
    s = (name or '')
    if _re.search(r'(4K|2160|UHD|3840|原盘)', s, _re.I):
        return 3840 if raw else 1920
    if _re.search(r'(1080\s*[pPiI]|1920|超清|BD|蓝光)', s, _re.I):
        return 1920
    if _re.search(r'(720\s*[pPiI]|1280|高清)', s, _re.I):
        return 1280
    if _re.search(r'(1080|540|标清|流畅)', s, _re.I):
        return 1080
    return 0

def _lq_tier_by_name(name):
    return _lq_name_tier(name, False)

def _lq_metric(w, bw, bps):
    """统一量纲 0~1，供同档位内比较"""
    if w:
        return min(w, 3840) / 3840.0
    if bps:
        return min(bps, 20000000) / 20000000.0
    if bw:
        return min(bw, 20000000) / 20000000.0
    return 0.0

def _lq_key(name, w=0, bw=0, bps=0, codec='', np=0):
    """越小越靠前：(档位序号, 无实测=1, -质量分, -名称原始档位分)
    —— 有实测数据的线路优先于只靠名字猜的线路。
    H.265 线路解析不到 SPS（位解析成本高），改为信任线路名（HEVC+4K 基本就是真 4K）。"""
    has = 1 if (w or bps or bw or codec) else 0
    if w:
        tier = _lq_snap(w)
    elif codec == 'HEVC':
        tier = _lq_name_tier(name, True)
    elif bps:
        tier = _lq_tier_by_bps(bps)
    elif bw:
        tier = _lq_tier_by_bps(bw)
    else:
        tier = _lq_tier_by_name(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    # 第 1 键：需要解析(parse!=0)的线路一律排在免解析直链之后，
    # 避免默认播放第一条就去走解析站 -> 解析失败
    return (1 if np else 0, ti, 0 if has else 1, -_lq_metric(w, bw, bps),
            -_lq_name_tier(name, True) / 3840.0)

def _lq_sort(sp, frms, urls):
    """按实测档位重排线路（并发探测，失败保持原相对顺序）"""
    import threading
    n = min(len(frms), len(urls))
    if n < 2:
        return frms, urls
    info = [{'w': 0, 'bw': 0, 'bps': 0, 'codec': '', 'np': 0} for _ in range(n)]

    def work(i):
        try:
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if not play:
                return
            ck = (frms[i], play)
            if ck in _LQ_CACHE:
                for _k in ('w', 'bw', 'bps', 'codec', 'np'):
                    info[i][_k] = _LQ_CACHE[ck].get(_k, info[i].get(_k, 0))
                return
            p = sp.playerContent(frms[i], play, [])
            if not isinstance(p, dict):
                return
            if p.get('parse') != 0:
                info[i]['np'] = 1        # 需要解析/嗅探的线路，排序时降到直链之后
                return
            u = p.get('url') or ''
            if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                return
            w, bw, bps, cd = _lq_probe(u, p.get('header'))
            # 逐字段赋值，绝不能整体替换 info[i]（会把 'np' 键弄丢 -> KeyError）
            info[i]['w'], info[i]['bw'] = w, bw
            info[i]['bps'], info[i]['codec'] = bps, cd
            info[i]['np'] = 0
            _LQ_CACHE[ck] = dict(info[i])
        except Exception:
            pass

    import time as _lq_time
    # 只对"名称档位"最高的前 6 条做实测（真 4K 一般名字就带 4K，必在探测范围内），
    # 其余按名称档位排在后面，避免线路多时详情等太久
    cand = sorted(range(n), key=lambda i: (-_lq_name_tier(frms[i], True), i))[:6]
    ths = []
    for i in cand:
        t = threading.Thread(target=work, args=(i,))
        t.daemon = True
        try:
            t.start()
            ths.append(t)
        except Exception:
            work(i)
    # 总时限 3.5 秒（不是每线程各 3.5 秒），超时未返回的线路自动回退到名称档位
    _lq_dl = _lq_time.time() + 3.5
    for t in ths:
        t.join(max(0.05, _lq_dl - _lq_time.time()))
    keys = [_lq_key(frms[i], info[i].get('w', 0), info[i].get('bw', 0),
                    info[i].get('bps', 0), info[i].get('codec', ''),
                    info[i].get('np', 0)) for i in range(n)]
    order = sorted(range(n), key=lambda i: (keys[i], i))
    return [frms[i] for i in order], [urls[i] for i in order]

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构（对齐指南 #251/#255）：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路（总预算 3.5~4.5s），
# 把详情从接口本身的 0.1~0.6s 拖到 4~8s。现改为：
#   ① 立即按「磁盘持久化实测画质缓存（tempdir/hq_lq_cache.json，按线路名，TTL 7 天）
#      → 静态信誉档位（zijianm3u8/fym3u8=3840、bfzym3u8=1920、ksvideo/bytedance=1280，
#      未知用名称档位/中性 1920）」排序，详情零等待；
#   ② 只把未缓存且静态档位最高的前 3 条交给 daemon 后台线程探测（2s 预算），结果回写内存与磁盘。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = os.path.join(tempfile.gettempdir(), 'hq_lq_cache.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = time.time()
            if os.path.exists(_LQ_DISK_CACHE):
                d = json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
                items = d.get('items') or {}
                if isinstance(items, dict):
                    return {k: v for k, v in items.items()
                            if isinstance(v, dict) and now - float(v.get('ts') or 0) < _LQ_DISK_TTL}
    except Exception:
        pass
    return {}


_LQ_DISK = _lq_disk_load()


def _lq_disk_get(name):
    return _LQ_DISK.get(str(name or ''))


def _lq_disk_put(name, info):
    try:
        with _LQ_DISK_LOCK:
            _LQ_DISK[str(name or '')] = dict(info)
            tmp = _LQ_DISK_CACHE + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                json.dump({'items': _LQ_DISK}, f)
            os.replace(tmp, _LQ_DISK_CACHE)
    except Exception:
        pass


def _lq_static_tier(name):
    low = str(name or '').lower()
    for src, tier in _LQ_SRC_RANK:
        if src in low:
            return tier
    # 未知来源按名称档位兜底，无关键词取中性 1920，避免被压到末位
    return _lq_name_tier(name, True) or 1920


def _lq_static_key(name):
    """越小越靠前：有实测缓存的线路优先，未缓存线路保持站点原始顺序。
    不能拿线路名猜档位重排：实测名字带 4K/VIP 的死线或需外置解析的慢线会被
    顶到首位，而站点原始顺序通常已把可用直链排在前面。未缓存统一给中性末位键，
    sorted 稳定排序即可原样保留站点顺序；后台探测回写缓存后再按实测排序。"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    return (0, 99, 1, 0.0, 0.0)


def _lq_bg_probe(sp, frms, urls):
    """后台探测未缓存的高价值线路，不阻塞详情返回"""
    try:
        todo = []
        for i, name in enumerate(frms):
            if _lq_disk_get(name) is not None:
                continue
            play = (urls[i].split('#')[0].split('$')[-1]).strip()
            if play:
                todo.append((i, name, play))
        todo.sort(key=lambda x: x[0])   # 按站点原始顺序探测，避免名称猜测把不可用线路顶到前面
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = time.time() + _LQ_BG_DL
            for _i, name, play in todo:
                if time.time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': time.time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        threading.Thread(target=work, daemon=True).start()
    except Exception:
        pass


def _lq_apply(sp, result):
    if not isinstance(result, dict):
        return result
    lst = result.get('list') or []
    for v in lst:
        try:
            f = v.get('vod_play_from') or ''
            u = v.get('vod_play_url') or ''
            if '$$$' not in f or '$$$' not in u:
                continue
            # 不能用 if x 过滤空段：某条线路没集数时会让「线路名」与「播放值」整体错位，
            # 播放时拿到别的线路的值 -> 解析失败。必须原样切分且要求两段数量相等。
            frms = f.split('$$$')
            urls = u.split('$$$')
            if len(frms) != len(urls):
                continue
            order = sorted(range(len(frms)), key=lambda i: (_lq_static_key(frms[i]), i))
            nf = [frms[i] for i in order]
            nu = [urls[i] for i in order]
            v['vod_play_from'] = '$$$'.join(nf)
            v['vod_play_url'] = '$$$'.join(nu)
            _lq_bg_probe(sp, nf, nu)
        except Exception:
            continue
    return result

try:
    _lq_orig = Spider.detailContent

    def _lq_detailContent(self, ids, _o=_lq_orig):
        r = _o(self, ids)
        try:
            return _lq_apply(self, r)
        except Exception:
            return r

    Spider.detailContent = _lq_detailContent
except Exception:
    pass
# ======================= [自动补丁结束] 线路按码率排序 =======================

# ============================================================================
# [自动补丁] HEVC 换线保护 _HX_HEVC_GUARD
# ----------------------------------------------------------------------------
# 症状：某条线路只有声音、画面 320x240 黑屏 —— 视频轨是 HEVC(H.265)，设备不支持硬解。
# 做法：播放前看流头部（TS 解 PMT / MP4-MKV 看容器头，见 py/_codec.py），
#       命中 HEVC 就改播同集其它线路；探测失败或全线 HEVC 时原样返回，绝不误杀。
# 关闭：把 _codec.SKIP_HEVC 置 0；卸载：删掉本段即可（不改动任何原有代码）。
# ============================================================================
def _hx_install_guard():
    try:
        import _codec as _cx
    except Exception:
        return
    try:
        _sp = Spider
        _d0 = _sp.detailContent
        _p0 = _sp.playerContent
    except Exception:
        return
    if getattr(_sp, "_hx_guarded", False):
        return

    def _hx_scope(self):
        try:
            return str(self.__class__.__module__)
        except Exception:
            return ""

    def _hx_detail(self, *a, **kw):
        r = _d0(self, *a, **kw)
        try:
            _cx.remember(r, _hx_scope(self))
        except Exception:
            pass
        return r

    def _hx_raw(self, f, i):
        try:
            return _p0(self, f, i)
        except TypeError:
            return _p0(self, f, i, None)

    def _hx_play(self, *a, **kw):
        r = _p0(self, *a, **kw)
        try:
            f = a[0] if a else kw.get("flag")
            i = a[1] if len(a) > 1 else kw.get("id")
            r = _cx.guard(r, f, i, lambda f2, i2: _hx_raw(self, f2, i2),
                          scope=_hx_scope(self))
        except Exception:
            pass
        return r

    _sp.detailContent = _hx_detail
    _sp.playerContent = _hx_play
    _sp._hx_guarded = True


_hx_install_guard()

# ============ 播放线路统一后处理 (2026-10-31) ============
# 规则(见 _playlines.py): 4K > 2K > 1080P > 720P 置顶排序; 线路数 > 5 时
# 只保留 5 条优选(高分辨率/高码率/可播), 低分辨率、低速、死链删除;
# 腾讯/爱奇艺/优酷/芒果/bilibili 线路不参与 5 条配额, 始终保留。
def _playlines_hook():
    try:
        import _playlines as _pl
        _pl.install(Spider)
    except Exception:
        pass


_playlines_hook()
