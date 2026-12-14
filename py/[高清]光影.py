# -*- coding: utf-8 -*-
"""
光影┃不卡 — 纯 Python 自包含 Spider

数据源: https://apibfzy.com/api.php/provide/vod/  (苹果CMS provide 标准接口, 实测 2026-12-06)
图片域: https://p.bfp261112.com/
线路:   bfzym3u8 (直链 m3u8, c1.rrcdnbf2.com / v.fengbao14.com 等, parse=0)

来源: fty.json(qist/tvbox@master) 中「🌞光影┃不卡」api=csp_T4Guard。
      运行时 SNI 抓到 API 域 apibfzy.com、图片域 p.bfp261112.com；PC 直连复核接口。
      jar 里 T4Guard 通过 DexNative 解析出的内部 spider 名是 main剧迷，
      这不等于 fty.json 中 site.key=剧迷（那条 api=csp_JumiTvGuard，名为橘猫┃多线）。

特性:
  - 只用 Python 标准库：不依赖 base.spider、requests、js2py、execjs 或外部 jar
  - 标准 macCMS provide API，全 JSON
  - tab 分类：电影/剧集/动漫/综艺/短剧/体育 六大分组
  - 筛选：API 忽略 year/area/by，采用客户端过滤 + 客户端排序
  - 详情走 ac=detail，播放组 bfzym3u8 直链 m3u8
"""
import base64
import json
import re
import ssl
import threading as _th
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import Request, urlopen

try:
    _SSL_CTX = ssl._create_unverified_context()
except Exception:
    _SSL_CTX = None

_HAS_PROXY = True
try:
    import socketserver as _ss
except Exception:
    _HAS_PROXY = False
try:
    from http.server import BaseHTTPRequestHandler as _BHR
except Exception:
    _HAS_PROXY = False

HOST = "https://apibfzy.com"
API_PATH = "/api.php/provide/vod/"
IMG_HOST = "https://p.bfp261112.com"
UA = ("Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36")

# ---------------- 本地加速代理：多连接并行预取 ----------------
# 实测（2026-12-06，雷电模拟器 127.0.0.1:5555，片《疯丫头第一季》）：
#   s3.bfllvip.com 单连接 46~107 KB/s（均值 75），而片源码率约 90~110 KB/s → 缓冲只减不增，
#   播几秒就停、最后报连接超时；同片 4 连接并行 314 KB/s（PC 端 336 KB/s）。
#   → 瓶颈不是脚本，是该 CDN 全部落在欧洲节点（eu1.abfedgecanme.com，RTT 206~231ms、丢包 33%），
#     单连接受 TCP 窗口/重传限制跑不满码率，多连接可以叠加。
# 做法：清单与分片都套到 127.0.0.1 的本地代理，代理用 4 线程预取后续分片，
#   播放器每次取片几乎瞬时命中缓存，实际网络由 4 条并行连接承担。
# 开关：ext 里 `accel=0` 关闭（回落直链）；端口起不来也自动回落直链。
_PX_PORT = 0
_PX_LOCK = _th.Lock()
_PX_SEG_MAX = 64          # 缓存上限（片），按 400KB/片约 26MB
_PX_PREFETCH = 12         # 预取窗口（片）
_PX_WORKERS = 6           # 并行连接数（实测 4 路 314KB/s，6 路再抬一档）
_PX_SEG = OrderedDict()   # 片 url -> bytes
_PX_SEG_LOCK = _th.Lock()
_PX_SEQ = {}              # 清单 url -> [片 url, ...]
_PX_SEQ_LOCK = _th.Lock()
_PX_FLIGHT = set()        # 正在预取的片
_PX_FLIGHT_LOCK = _th.Lock()
_PX_POOL = None
_PX_CT = 'application/vnd.apple.mpegurl'


def _px_pool():
    global _PX_POOL
    if _PX_POOL is None:
        _PX_POOL = ThreadPoolExecutor(max_workers=_PX_WORKERS)
    return _PX_POOL


def _b64e(s):
    return base64.urlsafe_b64encode(str(s).encode('utf-8')).decode('ascii').rstrip('=')


def _b64d(s):
    s = str(s)
    return base64.urlsafe_b64decode((s + '=' * (-len(s) % 4)).encode('ascii')).decode('utf-8')


def _px_fetch(url, ref=''):
    """带 3 次重试的取字节（该 CDN 会偶发重置连接）。"""
    last = None
    for _ in range(3):
        try:
            h = {'User-Agent': UA}
            if ref:
                h['Referer'] = ref
            req = Request(url, headers=h)
            if _SSL_CTX is not None:
                r = urlopen(req, timeout=18, context=_SSL_CTX)
            else:
                r = urlopen(req, timeout=18)
            try:
                return r.read()
            finally:
                try:
                    r.close()
                except Exception:
                    pass
        except Exception as e:
            last = e
            time.sleep(0.25)
    raise last if last is not None else Exception('proxy fetch failed')


def _px_cache_put(url, data):
    with _PX_SEG_LOCK:
        _PX_SEG[url] = data
        _PX_SEG.move_to_end(url)
        while len(_PX_SEG) > _PX_SEG_MAX:
            _PX_SEG.popitem(last=False)


def _px_cache_get(url):
    with _PX_SEG_LOCK:
        d = _PX_SEG.get(url)
        if d is not None:
            _PX_SEG.move_to_end(url)
        return d


def _px_bg(url, ref):
    try:
        d = _px_fetch(url, ref)
        _px_cache_put(url, d)
    except Exception:
        pass
    finally:
        with _PX_FLIGHT_LOCK:
            _PX_FLIGHT.discard(url)


def _px_prefetch(pl, idx):
    """请求第 idx 片时，并行预取后面的窗口。"""
    with _PX_SEQ_LOCK:
        segs = list(_PX_SEQ.get(pl) or [])
    if not segs:
        return
    ref = HOST + '/'
    end = min(len(segs), idx + 1 + _PX_PREFETCH)
    for k in range(idx + 1, end):
        u = segs[k]
        if _px_cache_get(u) is not None:
            continue
        with _PX_FLIGHT_LOCK:
            if u in _PX_FLIGHT:
                continue
            _PX_FLIGHT.add(u)
        try:
            _px_pool().submit(_px_bg, u, ref)
        except Exception:
            with _PX_FLIGHT_LOCK:
                _PX_FLIGHT.discard(u)


def _px_seg(url, ref):
    d = _px_cache_get(url)
    if d is not None:
        return d
    d = _px_fetch(url, ref)
    _px_cache_put(url, d)
    return d


def _px_rewrite(txt, base, pl, ref):
    """把清单里的片/密钥/初始化段全部指向本地代理，并记录播放顺序供预取。"""
    segs = []
    out = []

    def _psub(m):
        try:
            return 'URI="%s"' % _px_url(urljoin(base, m.group(1)), ref, pl, -1)
        except Exception:
            return m.group(0)

    for line in txt.replace('\r\n', '\n').split('\n'):
        st = line.strip()
        if not st:
            out.append('')
            continue
        if st.startswith('#'):
            if 'URI="' in st:
                st = re.sub(r'URI="([^"]+)"', _psub, st)
            out.append(st)
            continue
        try:
            u = urljoin(base, st)
            i = len(segs)
            segs.append(u)
            out.append(_px_url(u, ref, pl, i))
        except Exception:
            out.append(st)
    with _PX_SEQ_LOCK:
        _PX_SEQ[pl] = segs
    return '\n'.join(out), segs


def _px_handler():
    class _H(_BHR):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def do_GET(self):
            self._do(False)

        def do_HEAD(self):
            self._do(True)

        def _begin(self, status, ctype, length, extra=None):
            try:
                self.send_response(status)
                self.send_header('Content-Type', ctype)
                self.send_header('Content-Length', str(length))
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Access-Control-Allow-Origin', '*')
                for k, v in (extra or []):
                    self.send_header(k, v)
                self.end_headers()
            except Exception:
                pass

        def _do(self, head_only):
            from urllib.parse import urlparse, parse_qs
            try:
                pr = urlparse(self.path)
                q = parse_qs(pr.query)
                if not q.get('u'):
                    body = b'bfzym3u8 accel proxy'
                    self._begin(200, 'text/plain', len(body))
                    if not head_only:
                        self.wfile.write(body)
                    return
                u = _b64d(q['u'][0])
                ref = _b64d(q['r'][0]) if q.get('r') else ''
                pl = _b64d(q['p'][0]) if q.get('p') else ''
                idx = int(q['i'][0]) if q.get('i') else -1

                if pr.path.startswith('/a.m3u8'):
                    txt = _px_fetch(u, ref).decode('utf-8', 'ignore')
                    body = txt.encode('utf-8')
                    ctype = 'text/plain; charset=utf-8'
                    if txt.lstrip().startswith('#EXTM3U'):
                        new_txt, segs = _px_rewrite(txt, u, u, ref)
                        body = new_txt.encode('utf-8')
                        ctype = _PX_CT
                        # 起播前先并行拉前 6 片，首帧不用等
                        for k in range(0, min(len(segs), 6)):
                            with _PX_FLIGHT_LOCK:
                                if segs[k] in _PX_FLIGHT or _px_cache_get(segs[k]) is not None:
                                    continue
                                _PX_FLIGHT.add(segs[k])
                            try:
                                _px_pool().submit(_px_bg, segs[k], HOST + '/')
                            except Exception:
                                with _PX_FLIGHT_LOCK:
                                    _PX_FLIGHT.discard(segs[k])
                    self._begin(200, ctype, len(body))
                    if not head_only:
                        self.wfile.write(body)
                    return

                data = _px_seg(u, ref)
                if pl and idx >= 0:
                    _px_prefetch(pl, idx)

                rng = self.headers.get('Range')
                if rng and rng.startswith('bytes='):
                    try:
                        sp = rng[6:].split('-')
                        total = len(data)
                        a = int(sp[0]) if sp[0] else 0
                        b = int(sp[1]) if len(sp) > 1 and sp[1] else total - 1
                        a = max(0, min(a, total - 1))
                        b = max(a, min(b, total - 1))
                        part = data[a:b + 1]
                        self._begin(206, 'video/mp2t', len(part),
                                    [('Content-Range', 'bytes %d-%d/%d' % (a, b, total))])
                        if not head_only:
                            self.wfile.write(part)
                        return
                    except Exception:
                        pass
                self._begin(200, 'video/mp2t', len(data))
                if not head_only:
                    self.wfile.write(data)
            except Exception as e:
                try:
                    body = ('proxy error: %s' % e).encode('utf-8')
                    self._begin(502, 'text/plain', len(body))
                    if not head_only:
                        self.wfile.write(body)
                except Exception:
                    pass

    return _H


def _px_start():
    global _PX_PORT
    if not _HAS_PROXY:
        return 0
    if _PX_PORT:
        return _PX_PORT
    with _PX_LOCK:
        if _PX_PORT:
            return _PX_PORT
        try:
            srv = _ss.ThreadingTCPServer(('127.0.0.1', 0), _px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PX_PORT = srv.server_address[1]
            t = _th.Thread(target=srv.serve_forever)
            t.daemon = True
            t.start()
        except Exception:
            _PX_PORT = 0
    return _PX_PORT


def _px_url(u, ref='', pl='', idx=-1):
    port = _px_start()
    if not port:
        return u
    path = '/a.m3u8' if idx < 0 else '/s'
    q = 'u=' + _b64e(u)
    if ref:
        q += '&r=' + _b64e(ref)
    if pl:
        q += '&p=' + _b64e(pl) + '&i=' + str(max(0, idx))
    return 'http://127.0.0.1:%d%s?%s' % (port, path, q)


def _px_wrap(url, ref=''):
    """清单套代理；任何异常都回落原地址。"""
    try:
        port = _px_start()
        if not port:
            return url
        return _px_url(url, ref, '', -1)
    except Exception:
        return url

TAB_GROUPS = [
    ("电影", [20, 21, 22, 23, 24, 25, 26, 27, 28, 29]),
    ("剧集", [30, 31, 32, 33, 34, 35, 36, 37, 38]),
    ("动漫", [39, 40, 41, 42, 43, 44]),
    ("综艺", [45, 46, 47, 48, 49]),
    ("短剧", [58, 59, 60, 61, 62, 63, 64, 65, 66, 68]),
    ("体育", [50, 51, 52, 53, 54, 55, 56, 57]),
]
TYPE_NAMES = {
    20: "电影片", 21: "动作片", 22: "喜剧片", 23: "恐怖片", 24: "科幻片",
    25: "爱情片", 26: "剧情片", 27: "战争片", 28: "纪录片", 29: "理论片",
    30: "连续剧", 31: "国产剧", 32: "欧美剧", 33: "香港剧", 34: "韩国剧",
    35: "台湾剧", 36: "日本剧", 37: "海外剧", 38: "泰国剧",
    39: "动漫片", 40: "国产动漫", 41: "日韩动漫", 42: "欧美动漫",
    43: "港台动漫", 44: "海外动漫",
    45: "综艺片", 46: "大陆综艺", 47: "港台综艺", 48: "日韩综艺", 49: "欧美综艺",
    50: "动画片", 51: "电影解说", 52: "预告片", 53: "体育赛事", 54: "足球",
    55: "篮球", 56: "网球", 57: "斯诺克",
    58: "短剧大全", 59: "重生民国", 60: "穿越年代", 61: "现代言情",
    62: "反转爽文", 63: "女恋总裁", 64: "闪婚离婚", 65: "都市脑洞",
    66: "古装仙侠", 68: "AI漫剧",
}
YEARS = ['全部'] + [str(y) for y in range(2026, 1999, -1)]
AREAS = ['全部', '中国大陆', '中国香港', '中国台湾', '美国', '日本', '韩国',
         '泰国', '英国', '法国', '印度', 'other']
BY_LIST = [('默认', ''), ('按时间', 'time'), ('按评分', 'score'), ('按热度', 'hits')]


def _filters_for(tid):
    t = int(tid) if str(tid).isdigit() else 0
    groups = []
    if not (53 <= t <= 57 or t in (58, 68)):
        groups.append({'key': 'year', 'name': '年份',
                       'value': [{'n': y, 'v': '' if y == '全部' else y} for y in YEARS]})
        groups.append({'key': 'area', 'name': '地区',
                       'value': [{'n': a, 'v': '' if a == '全部' else a} for a in AREAS]})
    groups.append({'key': 'by', 'name': '排序',
                   'value': [{'n': n, 'v': v} for n, v in BY_LIST]})
    return groups


def _num(value):
    try:
        return float(value)
    except Exception:
        return 0.0


# 线路改名（#94）：采集 API 下发的 vod_play_from 是 origin 缩写（bfzym3u8），
# 实测 CDN s3.bfllvip.com / c1.rrcdnbf2.com / v.fengbao14.com 均为暴风资源。
# playerContent 靠 id(URL) 寻址、flag 只做 playBits 标识，改名不影响取流。
_LINE_NAME = {
    'bfzym3u8': '暴风资源',
}

def _line_name(name):
    return _LINE_NAME.get(name, name)


def _split_flags(value):
    s = value or ''
    parts = s.split('$$$') if '$$$' in s else s.split(',')
    return [_line_name(p.strip()) for p in parts if p.strip()]


def _sort_items(raw, by):
    if by == 'time':
        return sorted(raw, key=lambda v: str(v.get('vod_time') or ''), reverse=True)
    if by == 'score':
        return sorted(raw, key=lambda v: _num(v.get('vod_score')), reverse=True)
    if by == 'hits':
        return sorted(raw, key=lambda v: _num(v.get('vod_hits')), reverse=True)
    return raw


class Spider(object):
    def __init__(self):
        self.init()

    def getName(self):
        return "光影"

    def getDependence(self):
        """OK影视/FongMi 的 app.py 在 init 后必定探一次依赖；纯 py 源必须返回空串。"""
        return ""

    def init(self, extend=""):
        self.extend = extend if isinstance(extend, str) else ""
        self.accel = 'accel=0' not in str(self.extend)
        self.header = {
            "User-Agent": UA,
            "Referer": HOST + "/",
            "Accept": "application/json, text/plain, */*",
        }
        self._detail_cache = {}
        self._home_cache = None
        self._home_ts = 0

    # ---------- 网络（纯标准库） ----------
    def _text(self, url, timeout=12):
        req = Request(url, headers=self.header)
        if _SSL_CTX is not None:
            r = urlopen(req, timeout=timeout, context=_SSL_CTX)
        else:
            r = urlopen(req, timeout=timeout)
        try:
            data = r.read()
        finally:
            try:
                r.close()
            except Exception:
                pass
        return data.decode('utf-8', 'ignore')

    def _api(self, params, timeout=12):
        url = HOST + API_PATH + '?' + urlencode(params)
        try:
            text = self._text(url, timeout)
        except Exception:
            return None
        if not text:
            return None
        try:
            data = json.loads(text.strip().lstrip('\ufeff'))
        except Exception:
            return None
        return data if data.get('code') == 1 else None

    # ---------- 卡片 ----------
    def _card(self, v):
        pic = v.get('vod_pic', '') or ''
        if pic and pic.startswith('/'):
            pic = IMG_HOST + pic
        return {
            'vod_id': str(v.get('vod_id', '')),
            'vod_name': v.get('vod_name', '') or '',
            'vod_pic': pic,
            'vod_remarks': v.get('vod_remarks', '') or '',
        }

    # ---------- 首页 ----------
    def homeContent(self, filter=False):
        classes = []
        for gname, tids in TAB_GROUPS:
            for tid in tids:
                classes.append({'type_id': str(tid), 'type_name': TYPE_NAMES.get(tid, gname)})
        filters = {}
        if filter:
            for _gname, tids in TAB_GROUPS:
                for tid in tids:
                    filters[str(tid)] = _filters_for(tid)
        return {'class': classes, 'filters': filters}

    def homeVideoContent(self):
        now = int(time.time())
        if self._home_cache is not None and now - self._home_ts < 300:
            return {'list': self._home_cache[:60]}
        d = self._api({'ac': 'videolist', 'pg': 1}, timeout=10)
        vods = [self._card(v) for v in ((d or {}).get('list') or [])[:60]]
        self._home_cache = vods
        self._home_ts = now
        return {'list': vods}

    # ---------- 分类 ----------
    def categoryContent(self, tid, pg, filter=False, extend=None):
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        ext = {}
        if isinstance(extend, dict):
            ext = extend
        elif isinstance(extend, str) and extend:
            try:
                ext = json.loads(extend)
            except Exception:
                ext = {}

        d = self._api({'ac': 'videolist', 't': str(tid), 'pg': str(page)}, timeout=12)
        if not d:
            return {'page': page, 'pagecount': 1, 'limit': 20, 'total': 0, 'list': []}

        raw = list(d.get('list') or [])
        raw = _sort_items(raw, (ext.get('by') or '').strip())
        year = (ext.get('year') or '').strip()
        area = (ext.get('area') or '').strip()
        if year or area:
            out = []
            for v in raw:
                if year and year not in str(v.get('vod_year') or ''):
                    continue
                if area and area.lower() not in str(v.get('vod_area') or '').lower():
                    continue
                out.append(v)
            raw = out

        return {
            'page': page,
            'pagecount': int(d.get('pagecount') or 1),
            'limit': int(d.get('limit') or 20),
            'total': int(d.get('total') or len(raw)),
            'list': [self._card(v) for v in raw],
        }

    # ---------- 详情 ----------
    def detailContent(self, ids):
        vid = str(ids[0]) if isinstance(ids, (list, tuple)) and ids else str(ids)
        if not vid or vid in ('[]', 'None'):
            return {'list': []}

        d = self._detail_cache.get(vid)
        if d is None:
            for _ in range(2):
                d = self._api({'ac': 'detail', 'ids': quote(vid)}, timeout=12)
                if d and d.get('list'):
                    self._detail_cache[vid] = d
                    break
                time.sleep(0.3)
        if not d or not d.get('list'):
            return {'list': []}

        v = d['list'][0]
        pic = v.get('vod_pic', '') or ''
        if pic and pic.startswith('/'):
            pic = IMG_HOST + pic
        flags = _split_flags(v.get('vod_play_from'))
        urls = [u for u in str(v.get('vod_play_url') or '').split('$$$') if u]
        play_list = []
        for i, flag in enumerate(flags):
            play_list.append({
                'parse': 0,
                'playBits': flag,
                'urls': urls[i] if i < len(urls) else (urls[0] if urls else ''),
            })
        return {'list': [{
            'vod_id': vid,
            'vod_name': v.get('vod_name', '') or '',
            'vod_pic': pic,
            'vod_year': str(v.get('vod_year') or ''),
            'vod_area': str(v.get('vod_area') or ''),
            'vod_remarks': v.get('vod_remarks', '') or '',
            'vod_content': re.sub(r'<[^>]+>', '', v.get('vod_content', '') or ''),
            'vod_play_from': '$$$'.join(flags),
            'vod_play_url': '$$$'.join(urls),
            'vod_play_list': play_list,
        }]}

    # ---------- 搜索 ----------
    def searchContent(self, key, quick=False, pg="1"):
        try:
            page = int(pg) if str(pg).isdigit() else 1
        except Exception:
            page = 1
        d = self._api({'ac': 'search', 'wd': key, 'pg': str(page)}, timeout=12)
        return {'list': [self._card(v) for v in ((d or {}).get('list') or [])]}

    # ---------- 播放 ----------
    def playerContent(self, flag, id, vipFlags=None):
        url = id or ''
        if url.startswith('/'):
            url = HOST + url
        out = url
        # 该站 CDN 全在欧洲节点，单连接跑不满码率 → 套本地多连接预取代理；
        # 端口起不来 / accel=0 / 非 m3u8 一律回落直链。
        if getattr(self, 'accel', True) and url.startswith('http') \
                and '.m3u8' in url.split('?')[0]:
            out = _px_wrap(url, HOST + '/')
        return {
            'parse': 0,
            'playUrl': '',
            'url': out,
            'header': {'User-Agent': UA, 'Referer': HOST + '/'},
        }


_SP = None


def _spider():
    global _SP
    if _SP is None:
        _SP = Spider()
    return _SP


def init(s):
    sp = _spider()
    ext = ''
    if isinstance(s, dict):
        ext = str(s.get('extend', '') or '')
    elif isinstance(s, str):
        ext = s
    sp.extend = ext
    sp.accel = 'accel=0' not in ext
    return sp


def homeContent(s, filter=False):
    return _spider().homeContent(filter)


def homeVideoContent(s):
    return _spider().homeVideoContent()


def categoryContent(s, tid, pg, filter=False, extend=None):
    return _spider().categoryContent(tid, pg, filter, extend)


def detailContent(s, ids):
    return _spider().detailContent(ids)


def searchContent(s, key, quick=False, pg="1"):
    return _spider().searchContent(key, quick, pg)


def playerContent(s, flag, id, vipFlags=None):
    return _spider().playerContent(flag, id, vipFlags)
