# -*- coding: utf-8 -*-
# ============================================================================
# [4K]多多追剧 —— 多多系（323433ssdfd.top，永久发布页 duoduozhuiju.com）唯一维护脚本
#
# 2026-12-06 合并：本源由旧「[4K]多多影视.py」派生，已吸收其全部逻辑并增强，旧脚本归档
# 至 D:/tmp/[4K]多多影视.before_merge_20261206.py（MD5 4130ce75…），不再并行维护。
# 相对旧版新增/差异（逐函数比对确认旧版无独有实现）：
#   1) _dd_discover_hosts：发布页 config.js 动态取域，6h 缓存，失败回落 HOSTS；
#   2) detailContent：按站点 vodplayer[] 的 from→show 建 _SHOW2RAW，展示名与解码 flag 解耦；
#   3) _resolve_play：先 _SHOW2RAW 反查真实 flag；CO4K 先用通用 'co' 解码以绕开
#      PLATFORM_NOT_ALLOWED（服务端只读 body.vodFrom，与 UA/头部无关）；
#   4) _dd_pin_zj4k：线路列表 ZJ4K 置顶（必须排在 _lq 码率排序补丁之后）。
# ============================================================================
#
# 2026-12-19 去内联依赖：移除 vendor_inline 块与主体对共享模块 _net/_playcache/_codec/_playlines
#   的引用，脚本单文件自包含（Marco Movie 精简 CPython 可加载）；播放缓存/HEVC 换线/线路后处理降级关闭。
import sys, re, time, json, hashlib, base64, html
from urllib.parse import quote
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

# 内置请求转发（2026-12-19 去内联依赖）：懒导入 requests，单文件自包含，不依赖外部 _net 模块
class _net(object):
    get = staticmethod(lambda *a, **k: __import__('requests').get(*a, **k))
    post = staticmethod(lambda *a, **k: __import__('requests').post(*a, **k))
    head = staticmethod(lambda *a, **k: __import__('requests').head(*a, **k))
    request = staticmethod(lambda *a, **k: __import__('requests').request(*a, **k))
HOSTS = ['https://323433ssdfd.top', 'https://duoduosdf12223234334.top', 'https://xds2435u23422342342u.top', 'https://dduotv01.top', 'https://dduotv.com']
HOST = HOSTS[0]
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126.0 Safari/537.36'
F = 'WF-2c064bc5b3400788f31b848849bc3a60f835423ba2dfe69d7ea93974c216e4f2'
SK = 'WEB-50a8e9c84a1dc05669a692ded99a2dac46527229e607a7be15db88dbc59059d1'
ID = 'com.web.player'
W = 'ddtvf65f3a83d6d9ad6f'                        # web-sign 常量（2026-12-26 服务端回退 d6；2026-12-19 d8 曾生效，两者互备）
W_ALT = 'ddtvf65f3a83d8d9ad6f'                    # 备用 web-sign（与 W 互切，服务端换值时自动命中）
_SIGN_BAD_CODES = (456, 457, 458)                 # 应用层鉴权失败码：456 无效登录 / 457、458 用户名为空
XC = '8f3d2a1c7b6e5d4c9a0b1f2e3d4c5b6a'
RELEASE_URL = 'https://duoduozhuiju.com'          # 官方永久发布页（只做线路发现，不承载接口）
_DD_HOSTS_CACHE = {'ts': 0, 'hosts': []}
_DD_SIGN_CACHE = {'ts': 0, 'sign': '', 'client': ''}   # web-sign / X-Client 动态发现缓存(6h)
_SHOW2RAW = {}                                     # 显示名 -> 接口 vod_play_from（真实解码 flag）
# ★ 2026-12-31 MisaTV 兼容：MisaTV 每个方法一个独立进程（playerContent 另起进程），
#   detailContent 里按站点 vodplayer[] 建的 _SHOW2RAW 跨不过去，playerContent 只拿到
#   展示名（如 PO蓝光）。这里内置站点稳定的 from->show 映射兜底，且 token 自带
#   `PAN1-...` 前缀可直接反推真实 from（_RAW_FLAGS）。
_SHOW2RAW_STATIC = {
    'PO蓝光': 'PAN1', 'NB蓝光': 'NBY', '青山蓝光': 'qsvip', 'BB蓝光': 'BBA',
    'ZJ4K': 'zijianm3u8', 'zijianm3u8': 'zijianm3u8', 'CO4K': 'CO4K',
}
_RAW_FLAGS = ('PAN1', 'NBY', 'qsvip', 'BBA', 'zijianm3u8', 'CO4K')


def _dd_discover_hosts(timeout=4):
    """从发布页 js/config.js 的 lines[] 取当前可用域；失败/超时回落内置 HOSTS。6 小时缓存。"""
    now = time.time()
    if _DD_HOSTS_CACHE['hosts'] and now - _DD_HOSTS_CACHE['ts'] < 21600:
        return list(_DD_HOSTS_CACHE['hosts'])
    found = []
    try:
        import ssl as _s, urllib.request as _u
        ctx = _s.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _s.CERT_NONE
        req = _u.Request(RELEASE_URL + '/js/config.js',
                         headers={'User-Agent': UA, 'Referer': RELEASE_URL + '/'})
        txt = _u.urlopen(req, timeout=timeout, context=ctx).read().decode('utf-8', 'ignore')
        for m in re.finditer(r"host\s*:\s*['\"]([^'\"]+)['\"]", txt):
            h = m.group(1).strip().rstrip('/')
            if not h.startswith('http'):
                h = 'https://' + h
            if h not in found:
                found.append(h)
    except Exception:
        pass
    for h in HOSTS:
        if h not in found:
            found.append(h)
    if found:
        _DD_HOSTS_CACHE['ts'] = now
        _DD_HOSTS_CACHE['hosts'] = list(found)
    return found or list(HOSTS)


def _dd_discover_sign(hosts=None, timeout=5, force=False):
    """动态取 web-sign / X-Client（6h 缓存）：首页 JS 提取值与内置 W/W_ALT 一起作为候选，
    逐个用 /api.php/web/index/home 实测，第一个 code==200 的才采用。
    2026-12-26 站点服务端回到 d6 而前端 JS 仍写 d8，只信 JS 会被 458 LOGIN_USERNAME_EMPTY
    卡死，故以服务端实测为准；force=True 忽略缓存（_get 鉴权失败时触发）。"""
    now = time.time()
    if not force and _DD_SIGN_CACHE['sign'] and now - _DD_SIGN_CACHE['ts'] < 21600:
        return _DD_SIGN_CACHE['sign'], _DD_SIGN_CACHE['client']
    js_sign, client = '', XC
    try:
        import ssl as _s, urllib.request as _u
        ctx = _s.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = _s.CERT_NONE

        def _get(u):
            req = _u.Request(u, headers={'User-Agent': UA})
            return _u.urlopen(req, timeout=timeout, context=ctx).read().decode('utf-8', 'ignore')

        for base in (hosts or HOSTS):
            base = str(base).rstrip('/')
            try:
                html_txt = _get(base + '/')
            except Exception:
                continue
            srcs = re.findall(r'<script[^>]+src=["\']([^"\']+?\.js[^"\']*)["\']', html_txt)
            got = False
            for src in srcs:
                if src.startswith('//'):
                    src = 'https:' + src
                elif src.startswith('/'):
                    src = base + src
                elif not src.startswith('http'):
                    continue
                try:
                    js = _get(src)
                except Exception:
                    continue
                mvar = re.search(r'\[["\']web-sign["\']\]\s*=\s*([A-Za-z_$][\w$]*)', js)
                if mvar:
                    mv = re.search(r'\b' + re.escape(mvar.group(1)) + r'\s*=\s*["\']([^"\']+)["\']', js)
                    if mv:
                        js_sign = mv.group(1)
                        got = True
                if not got:
                    m = re.search(r'["\'](ddtvf[0-9a-zA-Z]+)["\']', js)
                    if m:
                        js_sign = m.group(1)
                        got = True
                m2 = re.search(r'["\']X-Client["\']\s*:\s*["\']([^"\']+)["\']', js)
                if m2:
                    client = m2.group(1)
                if got:
                    break
            if got:
                break
    except Exception:
        pass
    cands = []
    for s in (W, js_sign, W_ALT):
        if s and s not in cands:
            cands.append(s)
    picked = ''
    try:
        import ssl as _s2, urllib.request as _u2
        ctx2 = _s2.create_default_context()
        ctx2.check_hostname = False
        ctx2.verify_mode = _s2.CERT_NONE
        for base in (hosts or HOSTS):
            b = str(base).rstrip('/')
            for s in cands:
                try:
                    req = _u2.Request(b + '/api.php/web/index/home',
                                      headers={'User-Agent': UA, 'web-sign': s, 'X-Client': client,
                                               'Accept': 'application/json'})
                    txt = _u2.urlopen(req, timeout=timeout, context=ctx2).read().decode('utf-8', 'ignore')
                    if '"code":200' in txt or '"code": 200' in txt:
                        picked = s
                        break
                except Exception:
                    continue
            if picked:
                break
    except Exception:
        pass
    if not picked:
        picked = W                    # 探测全失败：回落已知可用常量，交给 _get 换线路重试
    _DD_SIGN_CACHE.update({'ts': now, 'sign': picked, 'client': client})
    return picked, client


CATEGORIES = [{'type_id': '1', 'type_name': '电影'}, {'type_id': '2', 'type_name': '剧集'}, {'type_id': '3', 'type_name': '动漫'}, {'type_id': '4', 'type_name': '综艺'}]

# ============================================================================
# 封面 URL 归一化（2026-11-10 修复"部分图标显示异常"）
#   123 条抽样逐个实测，四类裂图原因：
#   1. 5 条 WebP（dytt-tupian / cos.hxx2023 / 43.226.53.49:6688）—— 部分渲染器不解 WebP。
#   2. img.zuoyebang.cc 用 application/octet-stream 发 PNG，按 content-type 判格式的
#      渲染器直接放弃；该域支持阿里云 OSS 转码，追加 x-oss-process 即回 image/jpeg。
#   3. img.ffzy888.com / pps.vodfeiss.com 在手机网络下不可达（adb ping 从手机侧全 FAIL），
#      经 wsrv.nl 可正常取到 jpeg，故这两域一律走 wsrv。
#   4. 明文 http:// 封面在 Android 9+ 被禁 —— 除 IP:端口 的自建图床外统一升 https。
#   注：dbzy5.com 的 11 条封面源站已删图（wsrv 也 404），无解，保持原样。
# ============================================================================
_PIC_OSS_HOSTS = ('img.zuoyebang.cc',)          # 支持 ?x-oss-process=image/format,jpg
_PIC_WSRV_SKIP = ('cos.hxx2023.cc', 'dbzy5.com')   # wsrv 也没图(400/404)，不做无谓包装
_PIC_PROXY_ONLY = ('img.ffzy888.com', 'pps.vodfeiss.com', 'lain.bgm.tv')   # 国内不可达，只能经 wsrv


def _pic_host(u):
    m = re.match(r'^https?://([^/]+)', str(u or ''), re.I)
    return m.group(1).lower() if m else ''


def _pic_in(host, seq):
    return any(host == h or host.endswith('.' + h) for h in seq)


def _norm_pic(url):
    if not url:
        return ''
    u = str(url).strip()
    for _ in range(4):                      # 站点偶发多层 &amp; 转义
        n = html.unescape(u)
        if n == u:
            break
        u = n
    if '#' in u:
        u = u.split('#', 1)[0].strip()
    if u.startswith('//'):
        u = 'https:' + u
    if not u.startswith('http'):
        return u
    tail = u.split('://', 1)[1]
    if '/' not in tail or not tail.split('/', 1)[1].strip('/'):
        return ''                            # 只有域名，请求必败
    low = u.lower()
    if 'wsrv.nl/?' in low or 'wesrv.nl/?' in low or 'x-oss-process=' in low:
        return u
    host = _pic_host(u)
    if _pic_in(host, _PIC_PROXY_ONLY):
        return 'https://wsrv.nl/?url=' + quote(re.sub(r'^https?://', '', u), safe='') + '&output=jpg'
    if low.startswith('http://') and not re.match(r'^\d+\.\d+\.\d+\.\d+(:\d+)?$', host):
        u = 'https://' + u[7:]
        low = u.lower()
    if '.webp' not in low and 'fmt=webp' not in low:
        return u
    if _pic_in(host, _PIC_OSS_HOSTS):
        return u + ('&' if '?' in u else '?') + 'x-oss-process=image/format,jpg'
    if _pic_in(host, _PIC_WSRV_SKIP):
        return u
    return 'https://wsrv.nl/?url=' + quote(re.sub(r'^https?://', '', u), safe='') + '&output=jpg'


def _years(fr, more):
    """年份档与站点前端一致: 当前年往前推到 fr, 再接分段年份"""
    y = time.localtime().tm_year
    return [str(i) for i in range(y, fr - 1, -1)] + list(more)

# 筛选面板: 取自站点前端分类页 assets/TypePage-*.js 的筛选区(类型/地区/年份 + 排序)
# ★ 每个值都实测过: 与"同分类不筛选"的 vod_id 序列逐一对比, 序列相同的即服务端静默忽略, 一律不下发
#   实测被丢弃: 剧集/综艺 的 地区=大陆(返回与不筛完全一致); 排序 hits(与不传 sort 一致, 即服务端默认)
SITE_FILTERS = {
    '电影': {'class': ['动作', '喜剧', '爱情', '科幻', '恐怖', '悬疑', '犯罪', '战争', '动画',
                      '冒险', '历史', '灾难', '纪录', '剧情'],
             'area': ['大陆', '香港', '台湾', '美国', '日本', '韩国', '泰国', '印度', '英国',
                     '法国', '德国', '加拿大', '西班牙', '意大利', '澳大利亚'],
             'year': _years(2016, ['2015-2011', '2010-2000', '90年代', '80年代', '更早'])},
    '剧集': {'class': ['爱情', '古装', '武侠', '历史', '家庭', '喜剧', '悬疑', '犯罪', '战争',
                      '奇幻', '科幻', '恐怖'],
             'area': ['香港', '台湾', '美国', '日本', '韩国', '泰国', '英国'],
             'year': _years(2021, ['2020-2016', '2015-2011', '2010-2000', '更早'])},
    '动漫': {'class': ['冒险', '奇幻', '科幻', '武侠', '悬疑'],
             'area': ['大陆', '日本', '欧美'],
             'year': _years(2011, ['更早'])},
    '综艺': {'class': ['真人秀', '音乐', '脱口秀', '歌舞', '爱情'],
             'area': ['香港', '台湾', '美国', '日本', '韩国'],
             'year': _years(2011, ['更早'])},
}
# 排序: 站点前端共 4 档, hits 实测与不传一致(默认档), 只下发真正改变列表的 3 档
SORT_FILTER = [{'n': '最新', 'v': 'time'}, {'n': '评分', 'v': 'score'}, {'n': '年份', 'v': 'year'}]

def _vint(n):
    out = b''
    while True:
        b = n & 0x7f
        n >>= 7
        if n:
            out += bytes([b | 0x80])
        else:
            out += bytes([b])
            break
    return out

def _pb(url, vf, ts):
    sig = hashlib.sha256(('finger=%s&id=%s&nonce=%s&sk=%s&time=%s&v=1' % (F, ID, '0' * 32, SK, ts)).encode()).hexdigest().upper()
    b = b'\x0a' + _vint(len(url)) + url.encode()
    b += b'\x12' + _vint(len(vf)) + vf.encode()
    b += b'\x18' + _vint(ts)
    b += b'\x22' + _vint(32) + b'0' * 32
    b += b'\x2a' + _vint(64) + sig.encode()
    b += b'\x32' + _vint(14) + b'com.web.player'
    b += b'\x38\x01'
    return b

def _parse_pb(b):
    i, fields = 0, {}
    while i < len(b):
        tag = b[i]; i += 1
        f = tag >> 3; w = tag & 7
        if w == 0:
            v = 0; s = 0
            while True:
                x = b[i]; i += 1
                v |= (x & 0x7f) << s
                if not x & 0x80: break
                s += 7
            fields[f] = v
        elif w == 2:
            ln = 0; s2 = 0
            while True:
                x = b[i]; i += 1
                ln |= (x & 0x7f) << s2
                if not x & 0x80: break
                s2 += 7
            fields[f] = b[i:i + ln].decode('utf-8', errors='replace')
            i += ln
        elif w == 5:
            i += 4
    return fields

# 2026-12-19 去内联依赖：原共享模块 _playcache 不再随脚本分发，播放缓存/集序预取降级关闭（字段保留兼容）
PlayCache = SeqPrefetch = None



class Spider(Spider):
    def __init__(self):
        self.h = {'web-sign': W, 'X-Client': XC, 'User-Agent': UA}
        self._host = HOST
        self.hosts = list(HOSTS)

    def init(self, extend=""):
        # 播放结果缓存 + 集序链预取（去内联后降级关闭，字段保留兼容）
        self._pc = PlayCache(ttl=300, maxsize=120) if PlayCache else None
        self._seq = SeqPrefetch(self._pc, max_inflight=2) if (SeqPrefetch and self._pc) else None
        self.__init__()
        try:
            self.hosts = _dd_discover_hosts()      # 发布页换域后脚本无需改
        except Exception:
            pass

    def _fetch(self, url, params=None, headers=None, data=None, method='GET'):
        now = time.time()
        bad = getattr(self, '_bad_hosts', None)
        if bad is None:
            bad = self._bad_hosts = {}
        hosts = [self._host] + [h for h in (self.hosts or HOSTS) if h != self._host]
        # 冷却中的域名排到最后，避免每次请求都等挂掉主机超时（之前 dduotv01 必等 6s）
        hosts.sort(key=lambda h: 0 if (now - bad.get(h, 0) > 300) else 1)
        try:
            import requests as _rq
            try:
                _rq.packages.urllib3.disable_warnings()
            except Exception:
                pass
        except Exception:
            _rq = None
        for host in hosts:
            u = url.replace(HOST, host, 1) if HOST in url else url
            try:
                if _rq is not None:
                    kw = dict(timeout=4, verify=False)
                    if method == 'POST':
                        r = _rq.post(u, params=params, headers=headers, data=data, **kw)
                    else:
                        r = _rq.get(u, params=params, headers=headers, **kw)
                    body = r.content
                    ok = (r.status_code == 200 or r.status_code in _SIGN_BAD_CODES)
                else:
                    import urllib.request as _ur, urllib.error as _ue, ssl
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    u2 = u
                    if params:
                        u2 += ('&' if '?' in u2 else '?') + '&'.join('%s=%s' % (k, quote(str(v))) for k, v in params.items())
                    req = _ur.Request(u2, data=data, headers=headers or {})
                    try:
                        body = _ur.urlopen(req, timeout=4, context=ctx).read()
                        ok = True
                    except _ue.HTTPError as _he:
                        ok = _he.code in _SIGN_BAD_CODES
                        body = _he.read() if ok else b''
                if ok and body:
                    self._host = host
                    bad.pop(host, None)
                    return body
                bad[host] = now
            except Exception:
                bad[host] = now
        return b''

    def _get(self, path, params=None):
        # 成功/业务错误判定：code 为 200 或响应无 code 字段才算成功；
        # 456/457/458 是应用层鉴权码（web-sign 失效），必须换签名重试而不是当数据返回。
        def _one(sign):
            h = dict(self.h)
            if sign:
                h['web-sign'] = sign
            r = self._fetch(HOST + path, params=params, headers=h)
            if not r:
                return None
            try:
                j = json.loads(r)
            except Exception:
                return None
            if isinstance(j, dict):
                c = j.get('code')
                if c in (None, 200, '200'):
                    if sign and self.h.get('web-sign') != sign:
                        self.h['web-sign'] = sign    # 记住实测可用签名，后续 player/decode 复用
                    return j
                return None
            return None

        cur = self.h.get('web-sign') or W
        j = _one(cur)
        if j is not None:
            return j
        # 1) 内置两个候选互切（d6 / d8）
        for s in (W, W_ALT):
            if s and s != cur:
                j = _one(s)
                if j is not None:
                    return j
        # 2) 强制重新发现：JS 提取值 + 内置候选逐个实测，再打目标接口
        try:
            _sg, _xc = _dd_discover_sign(self.hosts, force=True)
            if _xc:
                self.h['X-Client'] = _xc
            if _sg:
                j = _one(_sg)
                if j is not None:
                    return j
        except Exception:
            pass
        time.sleep(0.2)
        j = _one(self.h.get('web-sign') or W)      # 3) 瞬时抖动 / 换主机后再兜一次
        return j if j is not None else {}

    def _norm(self, v):
        return {'vod_id': v.get('vod_id'), 'vod_name': v.get('vod_name'),
                'vod_pic': _pg_img_wrap(self._https(v.get('vod_pic'))), 'vod_remarks': v.get('vod_remarks')}

    def _https(self, u):
        """封面归一化（2026-11-10）：明文 http -> https、WebP -> jpg、不可达图床走 wsrv。
        详细规则见文件顶部 _norm_pic 的注释块。"""
        return _norm_pic(u)

    def _filters(self, cats):
        """filters 的 key 必须是字符串 tid, 且该 tid 要真实存在于 class 里, 否则壳取不到面板"""
        out = {}
        for c in cats:
            cfg = SITE_FILTERS.get(c.get('type_name')) or {}
            if not cfg:
                continue
            groups = []
            for key, name in (('class', '类型'), ('area', '地区'), ('year', '年份')):
                vals = cfg.get(key) or []
                if not vals:
                    continue
                groups.append({'key': key, 'name': name,
                               'value': [{'n': '全部', 'v': ''}] + [{'n': v, 'v': v} for v in vals]})
            groups.append({'key': 'sort', 'name': '排序',
                           'value': [{'n': '全部', 'v': ''}] + SORT_FILTER})
            out[str(c.get('type_id'))] = groups
        return out

    def homeContent(self, filter=False):
        j = self._get('/api.php/web/index/home')
        d = j.get('data') or {}
        cats = []
        vids = []
        for c in d.get('categories') or []:
            cats.append({'type_id': str(c.get('type_id')), 'type_name': c.get('type_name')})
            for v in c.get('videos') or []:
                vids.append(self._norm(v))
        if not cats:
            cats = CATEGORIES
        return {'class': cats, 'list': vids, 'filters': self._filters(cats) if filter else {}}

    def homeVideoContent(self):
        j = self._get('/api.php/web/index/home')
        d = j.get('data') or {}
        vids = []
        for c in d.get('categories') or []:
            for v in c.get('videos') or []:
                vids.append(self._norm(v))
        return {'list': vids}

    def categoryContent(self, tid, pg=1, filter=False, extend=""):
        pg = int(pg or 1)
        name = next((c['type_name'] for c in CATEGORIES if c['type_id'] == str(tid)), '电影')
        ext = extend if isinstance(extend, dict) else {}
        p = {'type_name': name, 'page': pg, 'sort': str(ext.get('sort') or 'hits')}
        for k in ('class', 'area', 'year'):        # 空值不下发, 交给服务端默认
            v = str(ext.get(k) or '')
            if v:
                p[k] = v
        j = self._get('/api.php/web/filter/vod', p)
        data = j.get('data') or []
        vids = [self._norm(v) for v in data]
        limit = 24
        # 本页不足每页上限即为末页, pagecount 收敛到当前页(不要恒 9999)
        return {'list': vids, 'page': pg, 'pagecount': pg if len(vids) < limit else pg + 1,
                'limit': limit, 'total': 9999}

    def detailContent(self, ids):
        j = self._get('/api.php/web/vod/get_detail', {'vod_id': ids[0]})
        d = (j.get('data') or [{}])[0]
        v = {'vod_id': d.get('vod_id'), 'vod_name': d.get('vod_name'), 'vod_pic': _pg_img_wrap(self._https(d.get('vod_pic'))),
             'type_name': d.get('type_name'), 'vod_year': d.get('vod_year'), 'vod_area': d.get('vod_area'),
             'vod_remarks': d.get('vod_remarks'), 'vod_actor': d.get('vod_actor'), 'vod_director': d.get('vod_director'),
             'vod_content': d.get('vod_content'), 'vod_play_from': d.get('vod_play_from'), 'vod_play_url': d.get('vod_play_url')}
        # 线路显示名：站点 vodplayer[] 给出 from -> show 的官方映射
        #   zijianm3u8 -> ZJ4K、CO4K -> CO4K、PAN1 -> PO蓝光、NBY -> NB蓝光、qsvip -> 青山蓝光、BBA -> BB蓝光
        #   show 名只走展示层；解码仍必须用真实 from（_SHOW2RAW 反查），否则签名/vodFrom 不匹配。
        try:
            _pm = {str(p.get('from')): str(p.get('show')) for p in (j.get('vodplayer') or [])
                   if p.get('from') and p.get('show')}
            _f0 = str(v.get('vod_play_from') or '')
            _u0 = str(v.get('vod_play_url') or '')
            if _pm and '$$$' in _f0:
                _fs0 = _f0.split('$$$')
                _us0 = _u0.split('$$$')
                if len(_fs0) == len(_us0):
                    for _raw in _fs0:
                        _SHOW2RAW[_pm.get(_raw, _raw)] = _raw
                        _SHOW2RAW.setdefault(_raw, _raw)
                    v['vod_play_from'] = '$$$'.join(_pm.get(x, x) for x in _fs0)
        except Exception:
            pass
        if self._seq is not None:
            for _ln, _uu in zip(str(v.get("vod_play_from") or "").split("$$$"),
                              str(v.get("vod_play_url") or "").split("$$$")):
                _chain = [x.split('$', 1)[1] if '$' in x else x for x in _uu.split('#') if x]
                if _chain:
                    self._seq.add_chain(_ln, _chain)
                    self._seq.schedule_next(self._resolve_play, _ln, _chain[0])
        return {'list': [v]}

    def searchContent(self, key, quick=False, pg='1'):
        j = self._get('/api.php/web/search/index', {'wd': key, 'page': pg, 'limit': 15})
        data = j.get('data') or []
        return {'list': [self._norm(v) for v in data]}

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
                    self._seq.schedule_next(self._resolve_play, _flag, _rid)
                return _hit
        _res = self._resolve_play(flag, id, vipFlags)
        if self._pc is not None and isinstance(_res, dict) and _res.get('url') \
                and int(_res.get('parse', 0) or 0) == 0:
            self._pc.put(_pk, _res)
            if self._seq is not None:
                self._seq.schedule_next(self._resolve_play, _flag, _rid)
        return _res

    def _resolve_play(self, flag, id, vipFlags=None):
        # 部分壳(OK影视/FongMi)会把整个选集条目 "名称$token" 直接传给 playerContent
        # (播放内核兼容性测试实测), 不剥集名前缀会解析失败; 仅当 "$" 前是纯集名时才剥,
        # 防止误伤 token 内部合法含 $ 的 URL(前缀含 /:?&= 等 URL 特征则不剥)。
        _ep_raw = str(id or '')
        if '$' in _ep_raw:
            _ep_h, _ep_t = _ep_raw.rsplit('$', 1)
            if _ep_h and len(_ep_h) <= 40 and not any(_c in _ep_h for _c in '/:?&='):
                id = _ep_t
        # 展示名 -> 真实 from；再对 CO4K 做平台解锁
        # MisaTV 跨进程时 _SHOW2RAW 为空：先查内置映射，再用 token 前缀（`PAN1-...`）兜底
        _flag = str(flag or '')
        _raw = _SHOW2RAW.get(_flag) or _SHOW2RAW_STATIC.get(_flag) or _flag
        if _raw not in _RAW_FLAGS:
            _pref = str(id or '').split('-', 1)[0]
            if _pref in _RAW_FLAGS:
                _raw = _pref
        # CO4K 走服务端时按 vodFrom 判平台（PLATFORM_NOT_ALLOWED）；同一 token 用通用 'co'
        # 解码器可正常解出 m3u8（实测 svip.kfhhw.com），因此先试 co 再回落原 flag。
        _vfs = ['co', _raw] if _raw.upper() == 'CO4K' else [_raw]
        h = dict(self.h)
        h['Content-Type'] = 'application/x-protobuf'
        h['Accept'] = 'application/x-protobuf'
        for _vf in _vfs:
            for _ in range(2):
                try:
                    ts = int(time.time() * 1000)
                    body = _pb(id, _vf, ts)
                    r = self._fetch(HOST + '/api.php/web/decode/url', headers=h, data=body, method='POST')
                    fields = _parse_pb(r)
                    if fields.get(1) == 1 and fields.get(3):
                        return {'parse': 0, 'url': fields[3]}
                    _msg = str(fields.get(2) or '')
                    # 服务端明确业务失败（如 NB蓝光「解码失败，返回原始URL」）每次要等 ~3.5s，
                    # 重试不会变成功，直接跳出省一次等待
                    if _msg and ('失败' in _msg or '未知' in _msg or 'NOT' in _msg.upper()):
                        break
                except Exception:
                    pass
                time.sleep(0.2)
        return {}

    def destroy(self):
        pass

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
_LQ_DISK_CACHE = _lq_os.path.join(_lq_tempfile.gettempdir(), 'lq_cache_fb1e91ed.json')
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

# ======================= [自动补丁] ZJ4K 置顶（须在码率排序之后） =======================
def _dd_pin_zj4k(result):
    if not isinstance(result, dict):
        return result
    for v in (result.get('list') or []):
        try:
            f = str(v.get('vod_play_from') or '')
            u = str(v.get('vod_play_url') or '')
            if '$$$' not in f or '$$$' not in u:
                continue
            fs, us = f.split('$$$'), u.split('$$$')
            if len(fs) != len(us):
                continue
            idx = next((i for i, x in enumerate(fs) if x in ('ZJ4K', 'zijianm3u8')), None)
            if idx is not None and idx > 0:
                fs.insert(0, fs.pop(idx))
                us.insert(0, us.pop(idx))
                v['vod_play_from'] = '$$$'.join(fs)
                v['vod_play_url'] = '$$$'.join(us)
        except Exception:
            continue
    return result

try:
    _dd_prev_detail = Spider.detailContent

    def _dd_detailContent(self, ids, _o=_dd_prev_detail):
        return _dd_pin_zj4k(_o(self, ids))

    Spider.detailContent = _dd_detailContent
except Exception:
    pass
# ======================= [自动补丁结束] ZJ4K 置顶 =======================

# ----------------------------------------------------------------------------
# 本地海报代理（大图缩略 + 300 条 LRU，代理异常自动回退原 URL）
# ----------------------------------------------------------------------------
import base64 as _pg_b64
import collections as _pg_collections
import re as _pg_re
import threading as _pg_threading
import urllib.parse as _pg_uparse
import urllib.request as _pg_ureq
try:
    from http.server import BaseHTTPRequestHandler as _PG_BHR
    from socketserver import ThreadingTCPServer as _PG_TTS
    _PG_HAS_PX = True
except Exception:
    _PG_BHR = object
    _PG_TTS = None
    _PG_HAS_PX = False

_PG_IMG_DIRECT_MAX = 262144
_PG_IMG_W = 400
_PG_IMG_CACHE = _pg_collections.OrderedDict()
_PG_IMG_LOCK = _pg_threading.Lock()
_PG_IMG_CACHE_MAX = 300
_PG_PX_LOCK = _pg_threading.Lock()
_PG_PX_PORT = 0
_PG_IMG_UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36"


def _pg_img_unwrap(u):
    if u.lower().startswith(("https://wsrv.nl/?url=", "http://wsrv.nl/?url=")):
        try:
            inner = (_pg_uparse.parse_qs(_pg_uparse.urlparse(u).query).get("url") or [""])[0]
            if inner:
                return inner if inner.startswith(("http://", "https://")) else "https://" + inner
        except Exception:
            pass
    return u


def _pg_img_wsrv(orig):
    return "https://wsrv.nl/?url=" + _pg_uparse.quote(_pg_re.sub(r"^https?://", "", orig), safe="") + "&w=%d&output=jpg&q=70" % _PG_IMG_W


def _pg_img_fetch(u):
    orig = _pg_img_unwrap(u)
    hd = {"User-Agent": _PG_IMG_UA, "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"}
    r = _pg_ureq.urlopen(_pg_ureq.Request(orig, headers=hd), timeout=8)
    data = r.read()
    ct = (r.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    is_img = (ct.startswith("image/") or data[:3] == b"\xff\xd8\xff"
              or data[:4] == b"\x89PNG" or data[:4] == b"RIFF")
    if not is_img or not data:
        raise RuntimeError("not image")
    if ct == "image/jpeg" and len(data) <= _PG_IMG_DIRECT_MAX:
        return "image/jpeg", data
    try:
        r2 = _pg_ureq.urlopen(_pg_ureq.Request(_pg_img_wsrv(orig), headers=hd), timeout=10)
        d2 = r2.read()
        if d2 and d2[:2] == b"\xff\xd8":
            return "image/jpeg", d2
    except Exception:
        pass
    return (ct or "image/jpeg"), data


def _pg_img_cache_get(u):
    with _PG_IMG_LOCK:
        v = _PG_IMG_CACHE.get(u)
        if v is not None:
            _PG_IMG_CACHE.move_to_end(u)
        return v


def _pg_img_cache_put(u, v):
    with _PG_IMG_LOCK:
        _PG_IMG_CACHE[u] = v
        _PG_IMG_CACHE.move_to_end(u)
        while len(_PG_IMG_CACHE) > _PG_IMG_CACHE_MAX:
            _PG_IMG_CACHE.popitem(last=False)


def _pg_px_handler():
    class _H(_PG_BHR):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def do_GET(self):
            try:
                pr = _pg_uparse.urlparse(self.path)
                q = _pg_uparse.parse_qs(pr.query)
                if pr.path != "/i" or not q.get("u"):
                    body = b"img proxy"
                    self.send_response(200)
                    self.send_header("Content-Type", "text/plain")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                u = _pg_b64.urlsafe_b64decode(q["u"][0] + "=" * (-len(q["u"][0]) % 4)).decode("utf-8")
                hit = _pg_img_cache_get(u)
                if hit is None:
                    try:
                        hit = _pg_img_fetch(u)
                        _pg_img_cache_put(u, hit)
                    except Exception:
                        hit = None
                if not hit:
                    self.send_response(302)
                    self.send_header("Location", _pg_img_wsrv(_pg_img_unwrap(u)))
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                ct, data = hit
                self.send_response(200)
                self.send_header("Content-Type", ct)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "public, max-age=604800")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.end_headers()
                self.wfile.write(data)
            except Exception:
                try:
                    self.send_response(500)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                except Exception:
                    pass
    return _H


def _pg_px_start():
    global _PG_PX_PORT
    with _PG_PX_LOCK:
        if _PG_PX_PORT:
            return _PG_PX_PORT
        if not _PG_HAS_PX:
            return 0
        try:
            srv = _PG_TTS(("127.0.0.1", 0), _pg_px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PG_PX_PORT = srv.server_address[1]
            _pg_threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception:
            _PG_PX_PORT = 0
        return _PG_PX_PORT


def _pg_img_wrap(url):
    u = str(url or "").strip()
    if not u or "127.0.0.1" in u:
        return u
    try:
        p = _pg_px_start()
        if not p:
            return u
        key = _pg_b64.urlsafe_b64encode(u.encode("utf-8")).decode("ascii")
        return "http://127.0.0.1:%d/i?u=%s" % (p, key)
    except Exception:
        return u
