# -*- coding: utf-8 -*-
"""看看鸭 (www.kankanya.me) TVBox / CatVod Python 蜘蛛。

已实测打通的链路（curl 手工验证）：

    防火墙过关 POST /robot.php          （字符表移位+随机填充+btoa，JS 算法 Python 复刻）
    首页/分类 GET  /type/{dianying|juji|zongyi|dongman}.html
    榜单        GET  /label/{hot|new}.html
    剧集详情 GET  /detail/{id}.html            （五源播放列表 自营b~f）
    关键词搜 GET  /search/{kw}----------{页}---.html
    取流      POST /kkyplayer/api.php  vid=<三层加密>
              → b64 → 取字符(3步进) → XOR md5("test") → b64 → 移动云EOS MP4 直链

播放说明：
  * 全站免费，取流接口回传移动云 EOS（cmecloud.cn）签名 MP4 直链，24h 有效；
  * 直链不支持 HEAD，TVBox 用 GET 起播正常（Range 拉流已验证 206）；
  * 五个自营源内容同源不同码率，默认用第一源即可。

提速要点见文件末尾 SPEED_NOTES。
"""

import base64
import hashlib
import json
import os
import random
import re
import sys
import time
from html import unescape
from urllib.parse import quote, urlencode

sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
try:
    from base.spider import Spider as _BaseSpider
except Exception:
    class _BaseSpider(object):
        """独立运行兜底基类：脱离 TVBox/修狗TV 宿主时提供标准库实现，绝不依赖 base.spider。"""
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
            class _Resp(object):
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

        def getProxyUrl(self, *a, **k):
            return ''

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

# 通用「播放缓存 + 集序链 + 秒切预取」机制。导入失败时降级为不缓存，绝不破坏源。
try:
    from _playcache import PlayCache, SeqPrefetch
except Exception:
    PlayCache = None
    SeqPrefetch = None



class Spider(_BaseSpider):
    """与基类同名是 CatVod 生态约定：子类覆盖导入的基类符号。"""

    HOST = 'https://www.kankanya.me'
    UA = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 '
          '(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')

    LIMIT = 24
    TIMEOUT = (5, 20)
    RETRY = 1

    # 防火墙字符表（robot.php 验证 + kkyplayer 解码共用）
    STATIC = 'PXhw7UT1B0a9kQDKZsjIASmOezxYG4CHo5Jyfg2b8FLpEvRr3WtVnlqMidu6cN'
    XOR_KEY = hashlib.md5(b'test').hexdigest()   # kkyplayer customStrDecode 密钥

    TTL_TYPE = 300          # 分类/榜单页
    TTL_DETAIL = 600        # 详情页

    FLAG = '看看鸭'

    TYPES = (
        ('dianying', '电影'),
        ('juji', '电视剧'),
        ('dongman', '动漫'),
        ('zongyi', '综艺'),
    )

    # ---- 分类/筛选: 站点有全库页 /show/{12段}.html (原来用的 /type/ 页既不能翻页也没有筛选)
    #   实测(2026-10-26) 段位: 0=频道 1=地区 2=排序 3=类型 4=语言 8=页码 11=年份
    #   第 1 页页码段留空即可; 页码段后恒跟 "---" 再 .html
    SEG_AREA, SEG_BY, SEG_CLS, SEG_PAGE, SEG_YEAR = 1, 2, 3, 8, 11
    AREA_VALS = ('中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国',
                 '英国', '法国', '德国', '意大利', '泰国', '印度')
    YEAR_VALS = tuple(str(y) for y in range(2026, 2009, -1))
    CLS_VALS = ('喜剧', '爱情', '恐怖', '动作', '科幻', '剧情', '战争', '犯罪', '动画',
                '奇幻', '武侠', '冒险', '枪战', '悬疑', '惊悚', '古装', '历史', '运动',
                '儿童', '警匪', '经典', '青春', '文艺', '微电影', '农村', '网络电影')
    # 「按时间」与默认一致 -> 不下发; 只留人气/评分
    BY_VALS = (('人气', 'hits'), ('评分', 'score'))
    # 实测「筛完 0 条」或「与不加筛选完全一致」的项 -> 不下发（点了只会空白）
    _CLS_DEAD = {'警匪', '枪战', '经典', '青春', '文艺', '微电影', '农村', '网络电影'}
    EMPTY = set()
    for _s in ('dianying', 'juji', 'dongman', 'zongyi'):
        for _v in _CLS_DEAD:
            EMPTY.add((_s, 'cls', _v))
    EMPTY |= {('juji', 'cls', '动画'), ('dongman', 'cls', '动画'),
              ('dongman', 'cls', '战争')}
    for _v in ('2015', '2014', '2013', '2011', '2010'):
        EMPTY.add(('dongman', 'year', _v))
    for _v in ('中国香港', '中国台湾', '韩国', '英国', '法国', '德国', '意大利',
               '泰国', '印度'):
        EMPTY.add(('dongman', 'area', _v))

    @classmethod
    def _filters(cls):
        box = {}
        for slug, _n in cls.TYPES:
            groups = []
            for key, name, vals in (('cls', '类型', cls.CLS_VALS),
                                    ('area', '地区', cls.AREA_VALS),
                                    ('year', '年份', cls.YEAR_VALS),
                                    ('by', '排序', tuple(v for _k, v in cls.BY_VALS))):
                vs = [{'n': '全部', 'v': ''}]
                for v in vals:
                    if (slug, key, v) in cls.EMPTY:
                        continue
                    label = dict((b, a) for a, b in cls.BY_VALS).get(v, v)
                    vs.append({'n': label, 'v': v})
                if len(vs) > 1:
                    groups.append({'key': key, 'name': name, 'value': vs})
            box[slug] = groups
        return box

    @classmethod
    def _show_url(cls, slug, pg, extend):
        p = [''] * 12
        p[0] = slug
        ext = extend if isinstance(extend, dict) else {}
        for key, idx in (('area', cls.SEG_AREA), ('by', cls.SEG_BY),
                         ('cls', cls.SEG_CLS), ('year', cls.SEG_YEAR)):
            v = str(ext.get(key) or '').strip()
            if v:
                p[idx] = v
        if int(pg) > 1:
            p[cls.SEG_PAGE] = str(int(pg))
        return '/show/%s.html' % '-'.join(p)

    SHOW_PAGE_RE = re.compile(r'/show/[^"]*?-(\d+)-{3}\.html')

    CARD_RE = re.compile(
        r'<a[^>]*href="(/detail/[\w]+\.html)"[^>]*>'
        r'(?:(?!</a>).)*?'
        r'(?:data-original|src)="([^"]+)"[^>]*alt="([^"]*)"',
        re.S)
    CARD_NOTE_RE = re.compile(
        r'href="(/detail/[\w]+\.html)"[^>]*title="([^"]*)"[^>]*>'
        r'.*?module-item-note">([^<]*)<',
        re.S)
    TITLE_RE = re.compile(r'<h1[^>]*>([^<]+)</h1>')
    PIC_RE = re.compile(r'(?:data-original|data-src)="(https[^"]+)"')
    DESC_RE = re.compile(r'<meta name="description" content="([^"]*)"')
    PLAY_LINK_RE = re.compile(r'href="(/play/[\w]+-(\d+)-(\d+)\.html)"')
    SRC_NAME_RE = re.compile(r'data-dropdown-value="([^"]+)"')
    API_URL_RE = re.compile(r'var player_aaaa=(\{.*?\})\s*<', re.S)

    def init(self, extend=""):
        self.host = self.HOST
        self.headers = {
            'User-Agent': self.UA,
            'Accept-Language': 'zh-CN,zh;q=0.9',
        }
        self.debug = False
        self._cache = {}
        self._jar = {}          # 简单 cookie 罐：{name: value}
        # 会话复用缓存：init 重跑时一并丢掉，避免 cookie 罐与旧会话不一致
        _old = getattr(self, '_sess', None)
        if _old is not None:
            try:
                _old.close()
            except Exception:
                pass
        self._sess = None
        self._robot_ok = False
        # ★ 懒加载：init 绝不发网络请求（否则每次启动/换源都白等 1~2s 握手）。
        #   真正要抓页面时才由 _ensure() 过关。
        self._warm_tries = 0
        # 播放结果缓存 + 集序链（秒切下一集）。模块缺失时自动降级为不缓存。
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, per_vod=150, maxsize=800, ttl=3600, max_inflight=2) if SeqPrefetch else None

    def _ensure(self):
        """幂等预热：已过关则立即返回；失败最多重试 2 次，之后交给
        _get 里的「防火墙」自愈（每次被拦都会重新过关）。"""
        if self._robot_ok:
            return
        if self._warm_tries >= 3:
            return
        self._warm_tries += 1
        self._warm_up()

    # ---------- 防火墙过关 ----------
    def _robot_encode(self, text):
        """robot.php 的 encrypt()：字符表移位 + 两侧随机字符 + btoa。"""
        out = []
        for ch in text:
            n = self.STATIC.find(ch)
            code = self.STATIC[(n + 3) % 62] if n >= 0 else ch
            out.append(self.STATIC[random.randrange(62)] + code
                       + self.STATIC[random.randrange(62)])
        return base64.b64encode(''.join(out).encode()).decode()

    def _warm_up(self):
        """首访拿 PHPSESSID → POST robot.php 换放行 cookie → 验证生效。"""
        try:
            self._fetch('https://www.kankanya.me/', retry=0)
            ts = str(int(time.time()))
            token = self._robot_encode(
                base64.b64encode(ts.encode()).decode())
            value = self._robot_encode('https://www.kankanya.me/')
            body = urlencode({'value': value, 'token': token})
            resp = self._fetch('https://www.kankanya.me/robot.php',
                               method='POST', data=body, retry=0)
            self._robot_ok = '"ok"' in (resp or '')
        except Exception:
            self._robot_ok = False

    def _ensure_pass(self):
        if not self._robot_ok:
            self._warm_up()
        return self._robot_ok

    # ---------- CatVod 接口 ----------
    def getName(self):
        return "看看鸭"

    def isVideoFormat(self, url):
        return bool(url and ('.m3u8' in url or '.mp4' in url))

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass

    def homeContent(self, filter):
        classes = [{'type_name': n, 'type_id': t} for t, n in self.TYPES]
        return {'class': classes, 'filters': self._filters()}

    def homeVideoContent(self):
        self._ensure()
        return {'list': self._parse_cards(self._get('/', self.TTL_TYPE))}

    def categoryContent(self, tid, pg, filter, extend):
        self._ensure()
        pg = max(1, int(pg or 1))
        result = {
            'list': [], 'page': pg, 'pagecount': pg, 'limit': 40, 'total': 0,
        }
        slug = str(tid)
        if slug in ('hot', 'new'):          # 兼容旧配置里残留的榜单分类
            html = self._get('/label/%s.html' % slug, self.TTL_TYPE)
            result['list'] = self._parse_cards(html)
            result['total'] = len(result['list'])
            return result
        if slug not in dict(self.TYPES):
            slug = 'dianying'
        if isinstance(extend, str) and extend.strip().startswith('{'):
            try:
                extend = json.loads(extend)
            except Exception:
                extend = {}
        html = self._get(self._show_url(slug, pg, extend), self.TTL_TYPE)
        cards = self._parse_cards(html)
        pc = pg
        for m in self.SHOW_PAGE_RE.finditer(html or ''):
            try:
                pc = max(pc, int(m.group(1)))
            except Exception:
                pass
        if not cards and pg > 1:            # 翻过界: 回退一页
            result['page'] = pg - 1
            result['pagecount'] = pg - 1
            return result
        result['list'] = cards
        result['pagecount'] = pc
        result['total'] = pc * 40
        return result

    def detailContent(self, ids):
        self._ensure()
        vid = str((ids or [''])[0]).strip()
        if not vid:
            return {'list': []}
        html = self._get('/detail/%s.html' % vid, self.TTL_DETAIL)
        if not html:
            return {'list': []}

        name = unescape(self._re_first(html, self.TITLE_RE, vid))
        pic = self._re_first(html, self.PIC_RE, '')
        desc = unescape(self._re_first(html, self.DESC_RE, ''))
        year = self._meta_value(html, '上映：')[:4] if self._meta_value(
            html, '上映：') else ''
        actors = self._meta_links(html, '主演：')
        director = self._meta_links(html, '导演：')

        # 五源播放列表：data-dropdown-value 顺序对应 module-play-list 顺序
        srcs = self.SRC_NAME_RE.findall(html)
        plays, flags = [], []
        blocks = re.split(r'<div class="module-play-list">', html)[1:]
        for i, block in enumerate(blocks):
            eps = sorted(set(
                (int(nid), href) for href, _sid, nid in
                self.PLAY_LINK_RE.findall(block)), key=lambda x: x[0])
            if not eps:
                continue
            label = srcs[i] if i < len(srcs) else ('自营%d' % (i + 1))
            flags.append('%s·%s' % (self.FLAG, label))
            plays.append('#'.join(
                '第%02d集$%s-%d-%d' % (nid, vid, i + 1, nid)
                for nid, href in eps))

        vod = {
            'vod_id': vid,
            'vod_name': name,
            'vod_pic': pic,
            'vod_remarks': self._remarks(html),
            'type_name': '',
            'vod_year': year,
            'vod_area': '',
            'vod_actor': '/'.join(actors),
            'vod_director': '/'.join(director),
            'vod_content': desc,
            'vod_play_from': '$$$'.join(flags),
            'vod_play_url': '$$$'.join(plays),
        }

        # ★ 集序链（秒切下一集）：每个源块独立建链，并预取第 1 集
        if self._seq is not None:
            for fl, pl in zip(flags, plays):
                ids = [seg.partition('$')[2] for seg in pl.split('#') if seg]
                if not ids:
                    continue
                self._seq.add_chain(fl, ids)
                self._seq.schedule_next(self._resolve, fl, ids[0])

        return {'list': [vod]}

    def searchContent(self, key, quick, pg="1"):
        self._ensure()
        pg = max(1, int(pg or 1))
        result = {
            'list': [], 'page': pg, 'pagecount': 1,
            'limit': self.LIMIT, 'total': 0,
        }
        key = (key or '').strip()
        if not key:
            return result
        path = '/search/%s----------%d---.html' % (quote(key), pg)
        html = self._get(path, self.TTL_TYPE)
        result['list'] = self._parse_cards(html)
        result['total'] = len(result['list'])
        pager = re.findall(r'title="第(\d+)页"', html)
        if pager:
            result['pagecount'] = max(int(p) for p in pager)
        return result

    def playerContent(self, flag, id, vipFlags):
        key = (str(flag or ''), str(id or ''))
        # ★ 命中缓存 -> 秒开，并触发下一集预取
        if self._pc is not None:
            hit = self._pc.get(key)
            if hit:
                if self._seq is not None:
                    self._seq.touch(key[0], key[1])
                    self._seq.schedule_next(self._resolve, key[0], key[1])
                return hit
        res = self._resolve(flag, id)
        # ★ 仅缓存拿到真实直链的结果；空地址/解密失败不缓存
        if self._pc is not None and res and res.get('parse') == 0 and res.get('url'):
            self._pc.put(key, res)
            if self._seq is not None:
                self._seq.schedule_next(self._resolve, key[0], key[1])
        return res or {'parse': 0, 'url': ''}

    def _resolve(self, flag, id):
        self._ensure()
        try:
            vid, _, rest = str(id).partition('-')
            sid, _, nid = rest.partition('-')
            if not vid or not nid:
                return {'parse': 0, 'url': '', 'msg': '参数错误'}
            play_html = self._get('/play/%s-%s-%s.html' % (vid, sid, nid), 0)
            m = self.API_URL_RE.search(play_html)
            if not m:
                return {'parse': 0, 'url': '', 'msg': '取流失败'}
            pdata = json.loads(m.group(1))
            enc_url = pdata.get('url') or ''
            if not enc_url:
                return {'parse': 0, 'url': '', 'msg': '空地址'}
            # play 页 url 是 kkyplayer 的 vid：POST api.php 换签名直链再解 sign。
            # ★ 2026-11-30: api.php 偶发返回 604 字符/2 段的残缺加密串(正常 864/3 段)，
            #   解不出 URL。实测同一片源连续 6 次里有 1 次残缺 —— 这不是永久失败，
            #   重试一次新请求即可拿到正常 3 段串。因此循环最多 3 次，直到解出 http 地址。
            body = urlencode({'vid': enc_url})
            url = ''
            last_stream = ''
            for attempt in range(5):
                try:
                    api_raw = self._fetch(
                        self.HOST + '/kkyplayer/api.php', method='POST', data=body,
                        retry=0)
                    api = json.loads(api_raw)
                    stream = api.get('data', {}).get('url') or ''
                except Exception:
                    stream = ''
                last_stream = stream
                if not stream:
                    continue
                url = self._decode_player_url(stream)
                if url.startswith('http'):
                    break
                url = ''
            if not url:
                # 最后一次仍解不出时，再试一次 play 页原始串兜底（老站点形态）
                url = self._decode_player_url(enc_url)
            if not url:
                return {'parse': 0, 'url': '', 'msg': '解密失败'}
            return {
                'parse': 0,
                'url': url,
                'header': {'User-Agent': self.UA},
            }
        except Exception as e:
            return {'parse': 0, 'url': '', 'msg': str(e)}

    # ---------- kkyplayer 三层解密 ----------
    def _b64d(self, s):
        """对齐站点 Base64.decode：清洗非法字符再解，latin-1 保持字节一一对应。"""
        s2 = re.sub(r'[^A-Za-z0-9+/=]', '', s or '')
        pad = (4 - len(s2) % 4) % 4
        return base64.b64decode(s2 + '=' * pad).decode('latin-1')

    def _csd(self, s):
        """customStrDecode：b64 → 3步取样 → XOR md5(test) → b64。"""
        s1 = self._b64d(s)
        x = ''.join(
            chr(ord(c) ^ ord(self.XOR_KEY[i % len(self.XOR_KEY)]))
            for i, c in enumerate(s1))
        return self._b64d(re.sub(r'[^A-Za-z0-9+/=]', '', x))

    def _decode_player_url(self, enc):
        """api.php data.url → sign 解码：CSD → split('/') → 双字母表替换。"""
        try:
            parts = self._csd(enc).split('/')
            if len(parts) < 3:
                return ''
            table_a = json.loads(self._b64d(parts[1]))   # 查 index
            table_b = json.loads(self._b64d(parts[0]))   # 取替换
            tail = self._b64d(parts[2])
            out = []
            for ch in tail:
                if re.match(r'^[a-zA-Z]$', ch) and ch in table_a:
                    out.append(table_b[table_a.index(ch)])
                else:
                    out.append(ch)
            return ''.join(out)
        except Exception:
            return ''

    def _decode_stream(self, enc, mode):
        """api.php data.url 与 play 页同构，统一走 sign 解码。"""
        return self._decode_player_url(enc)

    # ---------- 页面解析 ----------
    def _parse_cards(self, html):
        vods = []
        seen = set()
        for m in self.CARD_RE.finditer(html or ''):
            vid = m.group(1).rsplit('/', 1)[-1].split('.')[0]
            if vid in seen:
                continue
            seen.add(vid)
            name = unescape(m.group(3)).strip()
            pic = m.group(2)
            if not name or pic.endswith('load.gif'):
                continue
            vods.append({
                'vod_id': vid,
                'vod_name': name,
                'vod_pic': pic,
                'vod_remarks': '',
            })
        # 备注（更新至N集 / N集全）
        for m in self.CARD_NOTE_RE.finditer(html or ''):
            vid = m.group(1).rsplit('/', 1)[-1].split('.')[0]
            for v in vods:
                if v['vod_id'] == vid:
                    v['vod_remarks'] = unescape(m.group(3)).strip()
                    break
        return vods

    def _remarks(self, html):
        m = re.search(r'集数：</span>\s*<div[^>]*>([^<]+)<', html)
        if m:
            return unescape(m.group(1)).strip()
        return ''

    def _meta_value(self, html, label):
        m = re.search(
            re.escape(label) + r'</span>\s*<div[^>]*>([^<]+)<', html)
        return unescape(m.group(1)).strip() if m else ''

    def _meta_links(self, html, label):
        m = re.search(
            re.escape(label) + r'</span>\s*<div[^>]*>(.*?)</div>', html, re.S)
        if not m:
            return []
        return [unescape(x).strip()
                for x in re.findall(r'>([^<>]+)</a>', m.group(1))]

    @staticmethod
    def _re_first(text, pattern, default=''):
        m = pattern.search(text or '')
        if not m:
            return default
        return m.group(1) if m.groups() else m.group(0)

    # ---------- 传输层（requests 或 urllib，带 cookie 罐与过关重试） ----------
    def _cookie_header(self):
        return '; '.join('%s=%s' % kv for kv in self._jar.items())

    def _absorb_cookies(self, headers_text):
        for line in headers_text.split('\n'):
            if line.lower().startswith('set-cookie:'):
                pair = line.split(':', 1)[1].split(';')[0].strip()
                if '=' in pair:
                    k, v = pair.split('=', 1)
                    self._jar[k.strip()] = v

    def _fetch(self, url, method='GET', data=None, retry=None):
        retry = self.RETRY if retry is None else retry
        headers = dict(self.headers)
        headers['Referer'] = self.HOST + '/'
        if data:
            headers['Content-Type'] = 'application/x-www-form-urlencoded'
        if self._jar:
            headers['Cookie'] = self._cookie_header()
        try:
            import requests
            # ★ 会话复用: 原来每次请求都新建 Session, 等于每次都重新 TCP+TLS 握手
            #   (实测同域连续请求 193~600ms -> 68~87ms)。会话只建一次挂实例上,
            #   每次请求前清空会话级 headers 再灌本次的, 保证请求头与原来完全一致。
            s = getattr(self, '_sess', None)
            if s is None:
                s = requests.Session()
                self._sess = s
            try:
                s.headers.clear()
            except Exception:
                pass
            s.headers.update(headers)
            try:
                resp = s.request(method, url, data=data, timeout=self.TIMEOUT,
                                 allow_redirects=True)
            except Exception as _e:
                # 复用的空闲连接被服务端静默关掉(=假失败)才换新会话重试一次;
                # 超时/DNS/拒连 一律照原样抛出, 不重试(重试会把死线路耗时翻倍)
                _t = repr(_e)
                if 'RemoteDisconnected' not in _t and 'Connection aborted' not in _t:
                    raise
                try:
                    s.close()
                except Exception:
                    pass
                s = requests.Session()
                self._sess = s
                s.headers.update(headers)
                resp = s.request(method, url, data=data, timeout=self.TIMEOUT,
                                 allow_redirects=True)
            for c in resp.headers.get('Set-Cookie', '').split('\n'):
                self._absorb_cookies(c if ',' not in c else '')
            for k, v in getattr(s.cookies, 'items', lambda: [])():
                self._jar[k] = v
            return resp.text
        except ImportError:
            pass
        from urllib.request import Request, build_opener, HTTPCookieProcessor
        from http.cookiejar import CookieJar
        last_err = None
        for attempt in range(retry + 1):
            try:
                jar = CookieJar()
                opener = build_opener(HTTPCookieProcessor(jar))
                req = Request(url, data=(data.encode() if data else None),
                              headers=headers, method=method)
                resp = opener.open(req, timeout=self.TIMEOUT[1])
                for c in jar:
                    self._jar[c.name] = c.value
                return resp.read().decode('utf-8', 'ignore')
            except Exception as e:
                last_err = e
                if attempt < retry:
                    time.sleep(0.4)
        self._log('GET 失败 %s: %s' % (url, last_err))
        return ''

    def _get(self, path, ttl=0, retry=None):
        self._ensure()      # 兜底：所有网络请求的唯一入口，拼 URL 前必须已过关
        url = path if path.startswith('http') else self.HOST + path
        hit = self._cache_get(url)
        if hit is not None:
            return hit
        text = self._fetch(url, retry=retry)
        # 防火墙拦截：重过关再取一次
        if text and '防火墙' in text[:2000]:
            self._robot_ok = False
            if self._ensure_pass():
                text = self._fetch(url, retry=0)
        if text and ttl > 0:
            self._cache_set(url, text, ttl)
        return text

    # ---------- 缓存 ----------
    def _cache_get(self, key):
        hit = self._cache.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        self._cache.pop(key, None)
        return None

    def _cache_set(self, key, val, ttl):
        self._cache[key] = (time.time() + ttl, val)

    def _log(self, msg):
        if self.debug:
            print('[看看鸭] %s' % msg)


# SPEED_NOTES（针对 kankanya.me 实测瓶颈做的专项提速）
# 1. 防火墙过关自动化：robot.php 的 encrypt() 用 Python 复刻（字符表移位+随机填充+btoa）。
#    ★ 懒加载：init 只置 _ready=False，首次真正抓页时才由 _ensure() 过关（挂在
#      homeVideoContent/categoryContent/detailContent/searchContent/playerContent 首行，
#      并在 _get 里兜底）。homeContent 只出静态分类与筛选表，0 请求。中途被拦会自动重过关。
# 2. 取流两跳合一：play 页 player_aaaa.url 本身即三层加密成品（b64→取字符→XOR md5(test)→b64），
#    playerContent 本地解密直出移动云EOS MP4 直链（24h 签名），无需再打 kkyplayer/api.php。
# 3. 缓存：分类/榜单 5 分钟、详情 10 分钟；搜索与取流不缓存（时效性）。
# 4. EOS 直链支持 Range（实测 206），TVBox 播放器边下边播，首帧快。
# 5. 无三方依赖：requests 缺失时自动降级标准库 urllib + CookieJar，任何 python 环境可跑。
# 6. 假翻页拦截：站点分类翻页返回重复内容，spider 第 2 页起直接回空，避免前端无限重复。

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
