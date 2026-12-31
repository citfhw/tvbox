# -*- coding: utf-8 -*-
# by @666
import json
import re
import sys
import time
try:
    import requests  # noqa: F401  (仅为可选依赖；网络统一走 _net)
except Exception:
    requests = None
from base64 import b64decode, b64encode
# 2026-12-13 修复：MD5 / pyquery 改为「可选依赖 + 标准库兜底」。
# TVBox/OK 影视的 Chaquopy 环境常不带 pycryptodome / pyquery；原版是硬导入，
# 缺库时整个源 import 即失败（壳里表现为该源完全不可用）。这里只用来算接口
# 签名(sign)与剥简介 HTML，标准库 hashlib / re+html 完全等价。
try:
    from Crypto.Hash import MD5
except Exception:  # 无 pycryptodome → 用 hashlib.md5 提供同名接口
    import hashlib as _hashlib

    class _MD5Shim(object):
        def __init__(self):
            self._h = _hashlib.md5()

        def update(self, data):
            self._h.update(data)
            return self

        def hexdigest(self):
            return self._h.hexdigest()

        def digest(self):
            return self._h.digest()

    class _MD5Module(object):
        @staticmethod
        def new(data=None):
            m = _MD5Shim()
            if data:
                m.update(data)
            return m

    MD5 = _MD5Module
try:
    from pyquery import PyQuery as pq
except Exception:
    pq = None

    def _strip_html_text(s):
        """pq 缺失时的兜底：去 HTML 标签 + 反转义实体，等价 pq(pq(s).text()).text()。"""
        import html as _html
        return _html.unescape(re.sub(r'<[^>]+>', '', str(s or ''))).strip()
sys.path.append('..')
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

# 共享 keep-alive 连接池(减少同域重复握手); 缺 _net.py 时退化为原 requests 行为
try:
    import _net
except Exception:
    class _net(object):   # 兜底：懒导入 requests，单文件搬走也能跑
        get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
        post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
        head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
        request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))


def _encode_multipart(fields):
    """把 getfiles() 的 {name: (None, value)} 手工编码成 multipart/form-data 字节体。
    ★ 2026-12-19 兼容 Marco Movie：其精简 CPython 下 requests 会降级为纯 urllib 兜底，
      该兜底不实现 files= 参数（会被忽略 → POST 空体 → 服务端返回字符串 → 首页异常判失效）。
      手工拼 body 走 data=，真 requests 与 urllib 兜底都识别。"""
    boundary = "----TVBoxFormBoundary%08x%08x" % (int(time.time()) & 0xffffffff, id(fields) & 0xffffffff)
    parts = []
    for name, item in fields.items():
        if isinstance(item, (tuple, list)) and len(item) == 2:
            filename, value = item
        else:
            filename, value = None, item
        if isinstance(value, bytes):
            value = value.decode("utf-8", "replace")
        disp = 'Content-Disposition: form-data; name="%s"' % str(name).replace('"', '%22')
        if filename:
            disp += '; filename="%s"' % str(filename).replace('"', '%22')
        parts.append(("--%s\r\n%s\r\n\r\n%s\r\n" % (boundary, disp, value)).encode("utf-8"))
    parts.append(("--%s--\r\n" % boundary).encode("utf-8"))
    return b"".join(parts), "multipart/form-data; boundary=%s" % boundary


def _post_form(url, fields, headers=None, timeout=15):
    """表单 POST 并直接解析 JSON。

    ★ 2026-12-31 兼容 MarcoMovie：宿主 HTTP 桥禁用 multipart 请求
      （UnsupportedFeature: Multipart HTTP requests are unsupported，且一次失败整个源作废）。
      实测站点同样接受 application/x-www-form-urlencoded，且同 sign/timestamp 下返回体
      与 multipart 完全一致（200 / 4755B JSON 全等），故统一改用 urlencoded。
      _encode_multipart 保留仅作参考，不再调用。"""
    import urllib.parse as _up
    data = {}
    for name, item in (fields or {}).items():
        if isinstance(item, (tuple, list)) and len(item) == 2:
            item = item[1]
        if isinstance(item, bytes):
            item = item.decode("utf-8", "replace")
        if name == "" and (item is None or str(item) == ""):
            continue  # getfiles 里的占位空项，urlencoded 无意义
        data[str(name)] = "" if item is None else str(item)
    h = dict(headers or {})
    h["Content-Type"] = "application/x-www-form-urlencoded"
    return _net.post(url, headers=h, data=_up.urlencode(data), timeout=timeout).json()


def _safe(default):
    """★ 2026-12-31 MarcoMovie：源方法一旦抛异常，宿主会永久作废整个源
    （Failed source cannot be invoked or initialized again）。所有对外方法加兜底。"""
    def _dec(fn):
        def _w(*a, **k):
            try:
                return fn(*a, **k)
            except Exception:
                try:
                    return default(*a, **k) if callable(default) else default
                except Exception:
                    return {}
        try:
            _w.__name__ = fn.__name__
        except Exception:
            pass
        return _w
    return _dec


class Spider(Spider):

    def init(self, extend=""):
        pass

    def getName(self):
        return '热播'

    def isVideoFormat(self, url):
        pass

    def manualVideoCheck(self):
        pass

    def destroy(self):
        pass

    host='http://v.rbotv.cn'

    headers = {
        'User-Agent': 'okhttp-okgo/jeasonlzy',
        'Accept-Language': 'zh-CN,zh;q=0.8'
    }

    # 首页是否剔除「服务端当前无数据」的分类（日剧/台剧这类点了是空白屏）。
    # 置 False 则所有分类照常显示。
    HIDE_EMPTY_TYPE = True
    _empty_tids = {}

    # 首页不展示的分类（按 type_name 关键字匹配）。
    # 服务端目前返回: 内地/电影/动漫/综艺/韩剧/泰剧/港剧/日剧/台剧/美剧
    # 2026-10-23: 按需求删除「美剧」分页（它原先是置顶项），故一并进 DROP
    DROP_TYPE_KEYS = ('韩剧', '泰剧', '港剧', '美剧')
    # 提到最前面的分类（其余保持服务端原顺序）
    # ★ 唯一的置顶项「美剧」已删除 → 置顶列表清空，其余保持服务端原顺序。
    #   注意：_reorder 是「先 DROP 再置顶」，被删的分类不可能再置顶，
    #   别把已删项留在这里（会变成永远不生效的死配置）。
    TOP_TYPE_KEYS = ()

    @_safe(lambda self, filter: {'class': [], 'filters': {}})
    def homeContent(self, filter):
        data=_post_form(f'{self.host}/v3/type/top_type',self.getfiles({'': (None, '')}),headers=self.headers)
        result = {}
        classes = []
        filters = {}
        for k in data['data']['list']:
            classes.append({
                'type_name': k['type_name'],
                'type_id': k['type_id']
            })
            fts = []
            for i,x in k.items():
                # 服务端只认 extend(转 class)/area/year；lang 传了也是被忽略
                # （实测结果与不传一模一样），留着只会让用户点了"没变化"，直接剔除
                if i in ('lang',):
                    continue
                if isinstance(x, list) and len(x)>2:
                    fts.append({
                        'name': i,
                        'key': i,
                        'value': [{'n': j, 'v': j} for j in x if j and j!= '全部']
                    })
            # key 统一转字符串：壳里 JSONObject 的 key 恒为字符串，
            # 用 int 做 key 会让「按 tid 取筛选」取不到（筛选面板不显示）
            if len(fts):filters[str(k['type_id'])] = fts
        # 先按需求裁剪/排序分类，再探空 —— 少探 3 个分类，首页加载更快
        try:
            classes[:] = self._reorder(classes)
        except Exception:
            pass
        if self.HIDE_EMPTY_TYPE:
            try:
                self._drop_empty(classes)
            except Exception:
                pass
        # 被剔除的分类不能留在 filters 里，否则会出现「filters 有、class 没有」的脏数据
        alive = set(str(c['type_id']) for c in classes)
        filters = {str(kk): vv for kk, vv in filters.items() if str(kk) in alive}
        result['class'] = classes
        result['filters'] = filters
        return result

    def _reorder(self, classes):
        """① 剔除 DROP_TYPE_KEYS 命中的分类 ② TOP_TYPE_KEYS 命中的提到最前。

        ★ 必须先剔除再探活（_drop_empty），否则被删的分类还要白打一次探测请求。
        ★ 安全阀：若规则把全部分类都剔掉了（说明站点改名/规则失效），原样返回，
          绝不能让首页变成空白。
        """
        if not classes:
            return classes

        def hit(keys, c):
            n = str(c.get('type_name') or '')
            return any(x in n for x in keys)

        kept = [c for c in classes if not hit(self.DROP_TYPE_KEYS, c)]
        if not kept:
            return classes
        top = [c for c in kept if hit(self.TOP_TYPE_KEYS, c)]
        rest = [c for c in kept if not hit(self.TOP_TYPE_KEYS, c)]
        return top + rest

    def _drop_empty(self, classes):
        """服务端确实没数据的分类（如日剧/台剧）点进去是空白屏，探测一遍后剔除。

        判定很保守：只有 code=1 且 list 确实是空数组才算"服务端无数据"，
        请求失败/超时一律不算，避免网络抖动把分类误删。
        结果按天缓存（壳缓存 + 进程内缓存），不会每次进首页都多打 N 个请求。
        """
        today = time.strftime('%Y%m%d')
        cached = self._empty_tids
        if cached and cached.get('d') == today:
            dead = cached.get('tids') or set()
        else:
            dead = None
            ck = 'hot_empty_%s' % today
            raw = None
            try:
                raw = self.getCache(ck)
            except Exception:
                raw = None
            if raw:
                try:
                    dead = set(json.loads(raw))
                except Exception:
                    dead = None
            if dead is None:
                dead = set()
                tids = [str(c['type_id']) for c in classes]
                try:
                    from concurrent.futures import ThreadPoolExecutor

                    def probe(t):
                        try:
                            r = _post_form(
                                f'{self.host}/v3/home/type_search',self.getfiles({'type_id': (None, t), 'limit': (None, '12'),
                                                     'page': (None, '1')}), headers=self.headers, timeout=5)
                        except Exception:
                            return t, False
                        return t, (str(r.get('code')) == '1'
                                   and not ((r.get('data') or {}).get('list')))

                    with ThreadPoolExecutor(max_workers=8) as ex:
                        for t, empty in ex.map(probe, tids):
                            if empty:
                                dead.add(t)
                except Exception:
                    dead = set()
                # 安全阀：全部分类都被判空 = 接口异常，绝不能把分类全删光
                if dead and len(dead) >= len(tids):
                    dead = set()
                try:
                    self.setCache(ck, json.dumps(sorted(dead)))
                except Exception:
                    pass
            self._empty_tids = {'d': today, 'tids': dead}
        if dead:
            classes[:] = [c for c in classes if str(c['type_id']) not in dead]

    @_safe(lambda self: {'list': []})
    def homeVideoContent(self):
        data=_post_form(f'{self.host}/v3/type/tj_vod',self.getfiles({'': (None, '')}),headers=self.headers)
        # cai / loop 任一缺失都会让整个首页变空白（原来就是 KeyError 直接抛出），这里逐个兜底
        d=data.get('data') or {}
        lst=(d.get('cai') or [])+(d.get('loop') or [])
        return {'list':self.getv(lst)}

    @_safe(lambda self, tid, pg, filter, extend: {'list': [], 'page': pg, 'pagecount': 1, 'limit': 12, 'total': 0})
    def categoryContent(self, tid, pg, filter, extend):
        files = {
            'type_id': (None, tid),
            'limit': (None, '12'),
            'page': (None, pg)
        }
        for k,v in extend.items():
            if k=='extend':k='class'
            files[k] = (None, v)
        data=_post_form(f'{self.host}/v3/home/type_search',self.getfiles(files),headers=self.headers)
        result = {}
        result['list'] = self.getv((data.get('data') or {}).get('list') or [])
        result['page'] = pg
        # 不足一页 = 已经到底（该站很多分类只存了 2~20 条），
        # 把 pagecount 收敛到当前页，否则壳会一直往下翻出一堆空白页。
        result['pagecount'] = int(str(pg)) if len(result['list']) < 12 else 9999
        # 接口实际每页就是 limit=12，这里必须与请求一致，否则壳按 90 算页数会翻出空页
        result['limit'] = 12
        result['total'] = 999999
        return result

    @_safe(lambda self, ids: {'list': []})
    def detailContent(self, ids):
        data=_post_form(f'{self.host}/v3/home/vod_details',self.getfiles({'vod_id': (None, ids[0])}),headers=self.headers)
        v=data.get('data') or {}
        vod = {
            # 原来漏了 vod_id / vod_pic：详情页没封面，收藏与播放历史也认不出片子
            'vod_id': ids[0],
            'vod_name': v.get('vod_name'),
            # 该接口 type_name 恒为 None，实际分类在 vod_class 里
            'type_name': v.get('type_name') or v.get('vod_class'),
            'vod_year': v.get('vod_year'),
            'vod_area': v.get('vod_area'),
            'vod_remarks': v.get('vod_remarks'),
            'vod_actor': v.get('vod_actor'),
            'vod_director': v.get('vod_director'),
            'vod_pic': v.get('vod_pic') or v.get('vod_pic_thumb'),
            # 2026-12-13 修复：pyquery 缺失时 pq 为 None，直接调用会抛
            # TypeError 并被 safe_api 吞成空详情（表现为详情页打不开）。
            'vod_content': (pq(pq(v.get('vod_content', '无') or '无').text()).text()
                            if pq is not None
                            else _strip_html_text(v.get('vod_content', '无') or '无'))
        }
        # ★ 2026-12-13 线路排序(纯数据驱动, 不写死任何站点/域名):
        #   站点给的 urls[].url 只有两种形态——
        #     ① 明文 http(s)://...m3u8 : 可直连播放, 中转挂了也能退直链, 排前;
        #     ② 形如 NBY-XXXX|<md5> 的密文 token : 只能靠站点 parse_urls 中转解密,
        #        中转一挂整条线就废, 排后(仍保留, 中转恢复后照样能放)。
        #   用户最先点的就是第一条线路, 所以把「确定性可播」的排前面。
        _pl = list(v.get('vod_play_list') or [])

        def _line_needs_transit(_ln):
            _us = _ln.get('urls') or []
            _u0 = ''
            if isinstance(_us, list) and _us and isinstance(_us[0], dict):
                _u0 = str(_us[0].get('url') or '')
            return 0 if _u0.startswith('http') else 1

        try:
            _pl.sort(key=_line_needs_transit)   # 稳定排序: 同组保持站点原序
        except Exception:
            pass
        n,p=[],[]
        for o,i in enumerate(_pl):
            n.append(f"线路{o+1}({i.get('flag')})")
            c=[]
            for j in i.get('urls'):
                d={'url':j.get('url'),'p':i.get('parse_urls'),'r':i.get('referer'),'u':i.get('ua')}
                c.append(f"{j.get('name')}${self.e64(json.dumps(d))}")
            p.append('#'.join(c))
        vod.update({'vod_play_from':'$$$'.join(n),'vod_play_url':'$$$'.join(p)})
        return {'list':[vod]}

    @_safe(lambda self, key, quick, pg='1': {'list': [], 'page': pg, 'pagecount': 1, 'limit': 12, 'total': 0})
    def searchContent(self, key, quick, pg="1"):
        files = {
            'limit': (None, '12'),
            'page': (None, pg),
            'keyword': (None, key),
        }
        data=_post_form(f'{self.host}/v3/home/search',self.getfiles(files),headers=self.headers)
        # 补 pagecount/limit/total，否则搜索结果在壳里翻不了页
        lst = self.getv((data.get('data') or {}).get('list') or [])
        return {'list':lst,'page':pg,
                'pagecount':int(str(pg)) if len(lst) < 12 else 9999,
                'limit':12,'total':999999}

    def _playerContent_raw(self, flag, id, vipFlags):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        ids=json.loads(self.d64(id))
        url=ids['url']
        h={}
        if ids.get('r'):
            h['Referer'] = ids['r']
        if ids.get('u'):
            h['User-Agent'] = ids['u']
        # ★ 2026-12-13 修复「所有线路播放地址加载失败」（对照官方 csp_AppRJ = jar/spider.jar
        #   反编译 spcom/github/catvod/spider/AppRJ.java 的 playerContent）：
        #   官方是**同步**调取流接口(parse_urls 前缀 + url -> JSON{url,UA})，拿到真实 m3u8
        #   直链后 `parse=0` 直接交给播放器（再挂 appdanmu 弹幕），全程不经壳代理。
        #   本版原先把取流推给 localProxy(302)，并把 "解析N$代理&data=<b64>" 串塞进 url ——
        #   但 FongMi/OK 壳的 UrlAdapter 只认「单个 URL 字符串」或「[名称,地址,...] 成对数组」，
        #   不认这种"解析串"，每条线路都被当成一个坏 URL，于是**全部加载失败**。
        #   现改成与官方一致：同步取真实直链，parse=0 直出。
        _pfx_list = ids['p'] if isinstance(ids.get('p'), list) else (
            [ids['p']] if ids.get('p') else [])
        _raw_url = str(ids.get('url') or '')
        _real_url = ''
        _real_ua = ids.get('u') or ''
        # 密文 token 线只有中转能解 -> 值得多等; 明文线不必久等(可退直链)
        _token_line = bool(_raw_url) and not _raw_url.startswith('http')
        _to = 6.0 if _token_line else 2.5
        for _pfx in _pfx_list:
            try:
                # ★ 官方 AppRJ 的取流串是 `前缀 + url + "&sign=" + md5(密钥+ts) + "&timestamp=" + ts`。
                #   之前漏了 sign/timestamp —— 中转若校验签名就会直接 4xx, 即便恢复也取不到流。
                _ts = str(int(time.time()))
                _m = MD5.new()
                _m.update(("7gp0bnd2sr85ydii2j32pcypscoc4w6c7g5spl" + _ts).encode('utf-8'))
                _full = "%s%s&sign=%s&timestamp=%s" % (_pfx, _raw_url, _m.hexdigest(), _ts)
                _rj = self.fetch(_full, headers=h, timeout=_to).json()
            except Exception:
                continue
            _u = _rj.get('url') or (_rj.get('data') or {}).get('url') or ''
            if _u and str(_u).startswith('http'):
                _real_url = str(_u)
                _real_ua = _rj.get('UA') or _rj.get('ua') or _real_ua
                break
        if _real_url:
            h2 = dict(h)
            if _real_ua:
                h2['User-Agent'] = _real_ua
            # 直链带 time 签名, 有时效 -> 标记 _volatile, 不进播放缓存(见 playerContent)
            return {'parse': 0, 'url': _real_url, 'header': h2, '_volatile': True}
        # ★ 2026-12-13 修复「所有线路播放地址加载失败」的第二半(对照官方 csp_AppRJ 实测):
        #   站点 parse_urls 指向的 api.nbyjson.top:7788 只是「去广告中转」(/api/adv/?key=&url=),
        #   它现在 502 / 读超时, 但**上游明文 m3u8 本身完全可直连播放**:
        #   实测 v.lfthirtytwo.com 的 index.m3u8 -> 200 + master -> 分片 200 / video/mp2t / 800KB。
        #   官方拿到中转结果后也是 parse=0 直接把真实地址交给播放器, 播放器自己发 Range;
        #   所以中转挂了没有理由让整条线判死 —— 直接把原始地址交出去, 有广告就交给播放器的
        #   rules 去拦, 能播 > 不能播。仅对**明文直链**生效; 密文 token 没有可退的地址。
        if _raw_url.startswith('http'):
            h2 = dict(h)
            if _real_ua:
                h2['User-Agent'] = _real_ua
            return {'parse': 0, 'url': _raw_url, 'header': h2, '_volatile': True}
        # 取流接口全失败: 壳若有 getProxyUrl，退回「解析串」(少数支持 localProxy 的壳可再试)；
        # 没有 getProxyUrl(或该壳不认解析串) 时直接给空 url + 原因，让播放器明确报错，
        # 而不是把壳不认的串丢过去(那只会显示"加载失败"且看不出原因)。
        _gp = getattr(self, 'getProxyUrl', None)
        _px = ''
        if callable(_gp):
            try:
                _px = str(_gp() or '').strip()
            except Exception:
                _px = ''
        # ★ 2026-12-31 MisaTV 兼容：宿主地址须形如可用 http 代理；MisaTV 的 9978 中继
        #   对 do=py 直接回 400「未实现」，不会回调本脚本 localProxy()，拼出来的解析串
        #   只会让播放器失败 —— 这时宁可走下面 msg 分支明确提示换线。
        if _px and (not _px.startswith('http') or len(_px) > 300 or '?' not in _px):
            _px = ''
        if _px and not self._host_do_py_ok(_px):
            _px = ''
        if _pfx_list and _px:
            url=[]
            for i,x in enumerate(_pfx_list):
                up={'url':ids['url'],'p':x,'r':ids.get('r'),'u':ids.get('u')}
                url.extend(["解析%d" % (i+1), "%s&data=%s" % (_px, self.e64(json.dumps(up)))])
            return  {'parse': 0, 'url': url, 'header': h, '_volatile': True}
        return {'parse': 0, 'url': '', 'header': h,
                'msg': ('该线路是密文 token，只能靠站点中转解密，当前中转不可用(502/超时)，请换其他线路'
                        if _token_line else '解析接口暂不可用(站点取流服务 502)'),
                '_volatile': True}

    @_safe(lambda self, *a, **k: {'parse': 1, 'url': '', 'header': {}})
    def playerContent(self, *args, **kwargs):
        # 播放结果短 TTL 缓存: 重进同一集/来回切换免重复解析(2026-10-24 存优)
        _pk = str((args[1] if len(args) > 1 else kwargs.get('id')) or '')
        try:
            _hit = self._play_cache_get(_pk)
            if _hit is not None:
                return _hit
        except Exception:
            pass
        _res = self._playerContent_raw(*args, **kwargs)
        try:
            # 真实直链带 time 签名有时效，缓存 300s 内可能已失效 -> 打了 _volatile 的不缓存；
            # 同时把内部标记 pop 掉，保证传给壳的 dict 干净。
            _vol = bool(isinstance(_res, dict) and _res.pop('_volatile', False))
            if isinstance(_res, dict) and _res.get('parse') == 0 and _res.get('url') and not _vol:
                self._play_cache_put(_pk, _res)
        except Exception:
            pass
        return _res
    # ==================== 播放结果短 TTL 缓存(2026-10-24 存优, 对齐影探 _play_cache) ====================
    _PLAY_CACHE_TTL = 300
    _PLAY_CACHE_MAX = 60
    _play_cache = {}

    def _play_cache_get(self, key):
        ent = self._play_cache.get(key)
        if not ent:
            return None
        ts, val = ent
        if time.time() - ts > self._PLAY_CACHE_TTL:
            self._play_cache.pop(key, None)
            return None
        return val

    def _play_cache_put(self, key, val):
        if len(self._play_cache) >= self._PLAY_CACHE_MAX:
            for old in list(self._play_cache.keys())[:self._PLAY_CACHE_MAX // 4]:
                self._play_cache.pop(old, None)
        self._play_cache[key] = (time.time(), val)


    def _host_do_py_ok(self, px):
        """探测宿主 `/proxy?do=py` 是否真会路由到本脚本 localProxy（2026-12-31 MisaTV 兼容）。

        判定：连接阶段失败（端口没监听/被拒；Windows 未监听端口会挂满 connect 超时）→
        不可用；已连上但响应超时 → 保守当作可用（既有壳可能单线程排队回调脚本）；
        404/405/501 或 400+「未实现」→ 不可用。
        """
        now = time.time()
        hit = getattr(self, '_hdo_ok', None)
        if hit and hit[1] > now:
            return hit[0]
        ok = True
        try:
            import http.client as _hc
            import urllib.parse as _up
            u = _up.urlsplit(px)
            host = u.hostname or '127.0.0.1'
            port = u.port or (443 if u.scheme == 'https' else 80)
            q = (u.query + '&') if u.query else ''
            path = (u.path or '/proxy') + '?' + q + 'data='
            conn = (_hc.HTTPSConnection(host, port, timeout=0.5) if u.scheme == 'https'
                    else _hc.HTTPConnection(host, port, timeout=0.5))
            try:
                try:
                    conn.connect()
                except Exception:
                    ok = False
                else:
                    try:
                        conn.request('GET', path, headers={'User-Agent': 'Mozilla/5.0'})
                        resp = conn.getresponse()
                        code = int(resp.status)
                        body = resp.read(200) or b''
                    except Exception:
                        ok = True      # 已连上但等不到响应：保守可用
                    else:
                        if code in (404, 405, 501):
                            ok = False
                        elif code == 400 and (b"\xe6\x9c\xaa\xe5\xae\x9e\xe7\x8e\xb0" in body
                                              or b"not implemented" in body.lower()):
                            ok = False
            finally:
                try:
                    conn.close()
                except Exception:
                    pass
        except Exception:
            ok = True
        self._hdo_ok = (ok, now + (180 if ok else 30))
        return ok

    def localProxy(self, param):
        data=json.loads(self.d64(param['data']))
        h = {}
        if data.get('r'):
            h['Referer'] = data['r']
        if data.get('u'):
            h['User-Agent'] = data['u']
        # ★ 2026-12-13: 与 _playerContent_raw 同口径 —— 取流串必须带 sign/timestamp
        #   (官方 AppRJ: 前缀 + url + "&sign=md5(密钥+ts)&timestamp=ts")；
        #   中转失败时明文线路直接 302 到原始地址，不再把空 Location 丢给播放器。
        _raw = str(data.get('url') or '')
        url = ''
        try:
            _ts = str(int(time.time()))
            _m = MD5.new()
            _m.update(("7gp0bnd2sr85ydii2j32pcypscoc4w6c7g5spl" + _ts).encode('utf-8'))
            _full = "%s%s&sign=%s&timestamp=%s" % (data['p'], _raw, _m.hexdigest(), _ts)
            res = self.fetch(_full, headers=h, timeout=6.0).json()
            url = res.get('url') or (res.get('data') or {}).get('url') or ''
        except Exception:
            url = ''
        if not url and _raw.startswith('http'):
            url = _raw
        if not url:
            return [404, 'text/plain', None, {}]
        return [302,'video/MP2T',None,{'Location':url}]

    def liveContent(self, url):
        pass

    def getfiles(self, p=None):
        if p is None:p = {}
        t=str(int(time.time()))
        h = MD5.new()
        h.update(f"7gp0bnd2sr85ydii2j32pcypscoc4w6c7g5spl{t}".encode('utf-8'))
        s = h.hexdigest()
        files = {
            'sign': (None, s),
            'timestamp': (None, t)
        }
        p.update(files)
        return p

    def _https(self, u):
        """Android 9+ 默认禁明文流量，http 封面在 TVBox 里加载不出来 -> 统一升 https。
        实测本源图床（puui.qpic.cn / m.ykimg.com / iqiyipic）https 均可用；
        IP:端口 的自建图床一般没有 https，强行升级反而丢图，原样返回。"""
        if not u:
            return ''
        if not u.startswith('http://'):
            return u
        host = u[7:].split('/')[0]
        if re.match(r'^\d+\.\d+\.\d+\.\d+(:\d+)?$', host):
            return u
        return 'https://' + u[7:]

    def getv(self,data):
        videos = []
        for i in data:
            if i.get('vod_id') and str(i['vod_id']) != '0':
                videos.append({
                    'vod_id': i['vod_id'],
                    'vod_name': i.get('vod_name'),
                    'vod_pic': self._https(i.get('vod_pic') or i.get('vod_pic_thumb')),
                    'vod_year': i.get('tag'),
                    'vod_remarks': i.get('vod_remarks')
                })
        return videos

    def e64(self, text):
        try:
            text_bytes = text.encode('utf-8')
            encoded_bytes = b64encode(text_bytes)
            return encoded_bytes.decode('utf-8')
        except Exception as e:
            return ""

    def d64(self,encoded_text):
        try:
            encoded_bytes = encoded_text.encode('utf-8')
            decoded_bytes = b64decode(encoded_bytes)
            return decoded_bytes.decode('utf-8')
        except Exception as e:
            return ""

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

import json as _lq_json
import os as _lq_os
import tempfile as _lq_tempfile
import threading as _lq_threading

# ----------------------------------------------------------------------------
# 2026-12-26 详情提速重构：详情同步路径零网络探测
# 旧版 _lq_apply → _lq_sort 在详情返回前同步并发探测 6 条线路，实测「爱奇艺」
# 线路 playerContent 单独 2.72s，把详情从原始接口 0.43s 拖到 3.22s（总时限 3.5s）。
# 现改为：① 按「磁盘持久化的实测画质缓存 + 静态线路信誉档位」立即排序，详情零等待；
# ② 只把未缓存的前 3 条高价值候选交给 daemon 线程后台探测，结果写磁盘缓存
#    （tempdir/xpg_lq_cache.json，按线路名，TTL 7 天），后续任何剧集直接命中。
# ----------------------------------------------------------------------------
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_b66244b7.json')
_LQ_DISK_TTL = 7 * 86400
_LQ_DISK_LOCK = _lq_threading.Lock()
_LQ_BG_MIN = 3
_LQ_BG_DL = 2.0
# 静态信誉档位（2026-12-26 多条详情实测：zijian/fym 真高码率，Ksvideo/bytedance 常假 4K）
_LQ_SRC_RANK = (
    ('zijianm3u8', 3840), ('fym3u8', 3840), ('bfzym3u8', 1920),
    ('ksvideo', 1280), ('bytedance', 1280),
)


def _lq_disk_load():
    try:
        with _LQ_DISK_LOCK:
            now = __import__("time").time()
            if _lq_os.path.exists(_LQ_DISK_CACHE):
                d = _lq_json.load(open(_LQ_DISK_CACHE, encoding='utf-8'))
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
                _lq_json.dump({'items': _LQ_DISK}, f)
            _lq_os.replace(tmp, _LQ_DISK_CACHE)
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
    """越小越靠前：实测缓存 > 静态信誉档位 > 名称原始档位（与 _lq_key 同 5 元组口径）"""
    info = _lq_disk_get(name)
    if info:
        return _lq_key(name, info.get('w', 0), info.get('bw', 0),
                       info.get('bps', 0), info.get('codec', ''), info.get('np', 0))
    tier = _lq_static_tier(name)
    try:
        ti = _LQ_TIERS.index(tier) if tier in _LQ_TIERS else 99
    except Exception:
        ti = 99
    return (0, ti, 1, 0.0, -_lq_name_tier(name, True) / 3840.0)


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
        todo.sort(key=lambda x: (-_lq_static_tier(x[1]), x[0]))
        todo = todo[:_LQ_BG_MIN]
        if not todo:
            return

        def work():
            dl = __import__("time").time() + _LQ_BG_DL
            for _i, name, play in todo:
                if __import__("time").time() > dl:
                    break
                try:
                    p = sp.playerContent(name, play, [])
                    if not isinstance(p, dict) or p.get('parse') != 0:
                        continue
                    u = p.get('url') or ''
                    if not isinstance(u, str) or not u.startswith('http') or '127.0.0.1' in u:
                        continue
                    w, bw, bps, cd = _lq_probe(u, p.get('header'))
                    info = {'w': w, 'bw': bw, 'bps': bps, 'codec': cd, 'np': 0, 'ts': __import__("time").time()}
                    _lq_disk_put(name, info)
                    _LQ_CACHE[(name, play)] = info
                except Exception:
                    continue

        _lq_threading.Thread(target=work, daemon=True).start()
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
