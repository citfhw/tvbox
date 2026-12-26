# -*- coding: utf-8 -*-
# 人人视频 - TVBox / 追剧影视 通用 Python 爬虫（标清）
# 站点：https://mh.yichengwlkj.com （参考 /pc/sort 筛选页与 /m-station/* 接口）
# API：https://api.yichengwlkj.com（备 https://api.rrmj.plus）
# 签名：HMAC-SHA256(x-ca-sign) + AES-128-ECB 响应解密 + AES-128-CBC 播放地址解密
# 线路：服务端按账号 token 鉴权（游客只有标清/试看 5 分钟），如需解锁在源 ext 填 token=xxx
#       （login 后的 4 个 0 成本规避参数已由原源验证无效，不在此重复尝试）
#
# 2026-12-26 优化（对照官网 /pc/sort / 筛选接口实测）：
#   1) 速度：原纯 Python AES 逐字节查 gf 乘法（10 轮 16 字节），单个 108KB 首页响应解密要 4.3s；
#      改为 T-table（Td0~Td3）解密块，同数据 ~0.2s（实测 ~24x），并给退化的 TLB 做 key cache；
#      HTTP 改用 http.client 长连接复用（省 TLS/TCP 握手），页面/筛选结果 45s 内存缓存；
#      筛选表内置（与 get_drama_filter 实测一致），首页不再先请求一次筛选配置。
#   2) tab：13 个分类（精选/电视剧/电影/美剧/韩剧/日剧/英剧/短剧/动漫/综艺/纪录片/片库/榜单），
#      TVBox filters 改为按 tid 分组的 [{'key','name','init','value':[{'n','v'}]}]；
#      频道页/片库/榜单统一走 drama_filter_search / top/drama/list，48 条一页、真分页；
#      原 CHANNEL_MOVIE 等 app/page 首屏只给 60~85 条且无翻页、短剧页直接 0 条，已弃用。
#   3) 筛选：官网 6 组筛选全量落地——排序(5)/地区(9)/类型(21)/年份(11)/标签(9)/频道(6)，
#      实测后端忽略的假筛选项（如 broken 标签 14723/15077 返 0 条）不放入。
#   4) 海报：img.bwcgee.cn 有防盗链（无 Referer 403），且原图 0.5~1.3MB；
#      加本地图片代理（127.0.0.1 随机端口）补 Referer 并走 CDN 缩略图
#      `?imageMogr2/thumbnail/400x/strip/quality/70/format/webp`（~36KB），带内存 LRU。
#   5) 去除「即将上线」：排序筛选删掉 season_new、榜单筛选删掉「期待榜·全部」、
#      首页「排行榜」跳过 期待榜 分组，列表/搜索过滤未开播条目（年份大于今年或属期待榜），
#      避免出现点进去无正片的 "即将上线" 海报。
import sys
import re
import json
import time
import hmac
import base64
import hashlib
import threading
import http.client
import collections
import urllib.request
import urllib.parse
import urllib.error
import ssl
import uuid

_SSL_CTX = ssl._create_unverified_context()
_OPENER = urllib.request.build_opener(urllib.request.HTTPSHandler(context=_SSL_CTX))

sys.path.append('..')

try:
    from base.spider import Spider as BaseSpider
except Exception:
    BaseSpider = None

if BaseSpider is None:
    class BaseSpider(object):
        def __init__(self):
            self.extend = ''

        def init(self, extend=""):
            pass

        def getName(self):
            return ""

        def isVideoFormat(self, url):
            return False

        def manualVideoCheck(self):
            return False

        def destroy(self):
            pass

        def localProxy(self, param):
            return None


# ============================================================================
# 纯 Python AES-128（T-table 解密块，零第三方依赖）
# ============================================================================
SBOX = [
    0x63, 0x7c, 0x77, 0x7b, 0xf2, 0x6b, 0x6f, 0xc5, 0x30, 0x01, 0x67, 0x2b, 0xfe, 0xd7, 0xab, 0x76,
    0xca, 0x82, 0xc9, 0x7d, 0xfa, 0x59, 0x47, 0xf0, 0xad, 0xd4, 0xa2, 0xaf, 0x9c, 0xa4, 0x72, 0xc0,
    0xb7, 0xfd, 0x93, 0x26, 0x36, 0x3f, 0xf7, 0xcc, 0x34, 0xa5, 0xe5, 0xf1, 0x71, 0xd8, 0x31, 0x15,
    0x04, 0xc7, 0x23, 0xc3, 0x18, 0x96, 0x05, 0x9a, 0x07, 0x12, 0x80, 0xe2, 0xeb, 0x27, 0xb2, 0x75,
    0x09, 0x83, 0x2c, 0x1a, 0x1b, 0x6e, 0x5a, 0xa0, 0x52, 0x3b, 0xd6, 0xb3, 0x29, 0xe3, 0x2f, 0x84,
    0x53, 0xd1, 0x00, 0xed, 0x20, 0xfc, 0xb1, 0x5b, 0x6a, 0xcb, 0xbe, 0x39, 0x4a, 0x4c, 0x58, 0xcf,
    0xd0, 0xef, 0xaa, 0xfb, 0x43, 0x4d, 0x33, 0x85, 0x45, 0xf9, 0x02, 0x7f, 0x50, 0x3c, 0x9f, 0xa8,
    0x51, 0xa3, 0x40, 0x8f, 0x92, 0x9d, 0x38, 0xf5, 0xbc, 0xb6, 0xda, 0x21, 0x10, 0xff, 0xf3, 0xd2,
    0xcd, 0x0c, 0x13, 0xec, 0x5f, 0x97, 0x44, 0x17, 0xc4, 0xa7, 0x7e, 0x3d, 0x64, 0x5d, 0x19, 0x73,
    0x60, 0x81, 0x4f, 0xdc, 0x22, 0x2a, 0x90, 0x88, 0x46, 0xee, 0xb8, 0x14, 0xde, 0x5e, 0x0b, 0xdb,
    0xe0, 0x32, 0x3a, 0x0a, 0x49, 0x06, 0x24, 0x5c, 0xc2, 0xd3, 0xac, 0x62, 0x91, 0x95, 0xe4, 0x79,
    0xe7, 0xc8, 0x37, 0x6d, 0x8d, 0xd5, 0x4e, 0xa9, 0x6c, 0x56, 0xf4, 0xea, 0x65, 0x7a, 0xae, 0x08,
    0xba, 0x78, 0x25, 0x2e, 0x1c, 0xa6, 0xb4, 0xc6, 0xe8, 0xdd, 0x74, 0x1f, 0x4b, 0xbd, 0x8b, 0x8a,
    0x70, 0x3e, 0xb5, 0x66, 0x48, 0x03, 0xf6, 0x0e, 0x61, 0x35, 0x57, 0xb9, 0x86, 0xc1, 0x1d, 0x9e,
    0xe1, 0xf8, 0x98, 0x11, 0x69, 0xd9, 0x8e, 0x94, 0x9b, 0x1e, 0x87, 0xe9, 0xce, 0x55, 0x28, 0xdf,
    0x8c, 0xa1, 0x89, 0x0d, 0xbf, 0xe6, 0x42, 0x68, 0x41, 0x99, 0x2d, 0x0f, 0xb0, 0x54, 0xbb, 0x16,
]
INV_SBOX = [0] * 256
for _i in range(256):
    INV_SBOX[SBOX[_i]] = _i
RCON = [0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36]


def _gmul(a, b):
    p = 0
    for _ in range(8):
        if b & 1:
            p ^= a
        hi = a & 0x80
        a = (a << 1) & 0xFF
        if hi:
            a ^= 0x1B
        b >>= 1
    return p


def _mk_mul(c):
    return [_gmul(x, c) for x in range(256)]


_M9, _M11, _M13, _M14 = _mk_mul(9), _mk_mul(11), _mk_mul(13), _mk_mul(14)
# Td0~Td3：InvSubBytes + InvShiftRows + InvMixColumns 合并查表（每轮 16 次查表 vs 原先 64 次 gf 乘法）
_TD0 = [0] * 256
_TD1 = [0] * 256
_TD2 = [0] * 256
_TD3 = [0] * 256
for _x in range(256):
    _s = INV_SBOX[_x]
    _a, _b, _c, _d = _M14[_s], _M9[_s], _M13[_s], _M11[_s]
    _TD0[_x] = (_a << 24) | (_b << 16) | (_c << 8) | _d
    _TD1[_x] = (_d << 24) | (_a << 16) | (_b << 8) | _c
    _TD2[_x] = (_c << 24) | (_d << 16) | (_a << 8) | _b
    _TD3[_x] = (_b << 24) | (_c << 16) | (_d << 8) | _a

_DK_CACHE = {}


def _key_expansion(key):
    nk = 4
    nr = 10
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [SBOX[x] for x in t]
            t[0] ^= RCON[i // nk - 1]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [w[4 * i] + w[4 * i + 1] + w[4 * i + 2] + w[4 * i + 3] for i in range(nr + 1)], nr


def _dec_keys(key):
    """等价逆密钥（中间轮先做 InvMixColumns）+ 打包成 32bit 字；按 key 缓存。"""
    key = bytes(key)
    dk = _DK_CACHE.get(key)
    if dk is not None:
        return dk
    rk, nr = _key_expansion(key)
    out = []
    for r in range(nr + 1):
        w = rk[r]
        if 0 < r < nr:
            mw = []
            for c in range(4):
                a0, a1, a2, a3 = w[4 * c], w[4 * c + 1], w[4 * c + 2], w[4 * c + 3]
                mw.extend((
                    _M14[a0] ^ _M11[a1] ^ _M13[a2] ^ _M9[a3],
                    _M9[a0] ^ _M14[a1] ^ _M11[a2] ^ _M13[a3],
                    _M13[a0] ^ _M9[a1] ^ _M14[a2] ^ _M11[a3],
                    _M11[a0] ^ _M13[a1] ^ _M9[a2] ^ _M14[a3],
                ))
            w = mw
        out.append([(w[4 * c] << 24) | (w[4 * c + 1] << 16) | (w[4 * c + 2] << 8) | w[4 * c + 3]
                    for c in range(4)])
    _DK_CACHE[key] = out
    return out


def _aes_dec_block(block, dk):
    s0 = (block[0] << 24) | (block[1] << 16) | (block[2] << 8) | block[3]
    s1 = (block[4] << 24) | (block[5] << 16) | (block[6] << 8) | block[7]
    s2 = (block[8] << 24) | (block[9] << 16) | (block[10] << 8) | block[11]
    s3 = (block[12] << 24) | (block[13] << 16) | (block[14] << 8) | block[15]
    k = dk[10]
    s0 ^= k[0]
    s1 ^= k[1]
    s2 ^= k[2]
    s3 ^= k[3]
    td0, td1, td2, td3 = _TD0, _TD1, _TD2, _TD3
    for r in range(9, 0, -1):
        k = dk[r]
        t0 = (td0[(s0 >> 24) & 255] ^ td1[(s3 >> 16) & 255] ^ td2[(s2 >> 8) & 255]
              ^ td3[s1 & 255] ^ k[0]) & 0xFFFFFFFF
        t1 = (td0[(s1 >> 24) & 255] ^ td1[(s0 >> 16) & 255] ^ td2[(s3 >> 8) & 255]
              ^ td3[s2 & 255] ^ k[1]) & 0xFFFFFFFF
        t2 = (td0[(s2 >> 24) & 255] ^ td1[(s1 >> 16) & 255] ^ td2[(s0 >> 8) & 255]
              ^ td3[s3 & 255] ^ k[2]) & 0xFFFFFFFF
        t3 = (td0[(s3 >> 24) & 255] ^ td1[(s2 >> 16) & 255] ^ td2[(s1 >> 8) & 255]
              ^ td3[s0 & 255] ^ k[3]) & 0xFFFFFFFF
        s0, s1, s2, s3 = t0, t1, t2, t3
    b = [(s0 >> 24) & 255, (s0 >> 16) & 255, (s0 >> 8) & 255, s0 & 255,
         (s1 >> 24) & 255, (s1 >> 16) & 255, (s1 >> 8) & 255, s1 & 255,
         (s2 >> 24) & 255, (s2 >> 16) & 255, (s2 >> 8) & 255, s2 & 255,
         (s3 >> 24) & 255, (s3 >> 16) & 255, (s3 >> 8) & 255, s3 & 255]
    k0 = dk[0]
    kb = [(k0[0] >> 24) & 255, (k0[0] >> 16) & 255, (k0[0] >> 8) & 255, k0[0] & 255,
          (k0[1] >> 24) & 255, (k0[1] >> 16) & 255, (k0[1] >> 8) & 255, k0[1] & 255,
          (k0[2] >> 24) & 255, (k0[2] >> 16) & 255, (k0[2] >> 8) & 255, k0[2] & 255,
          (k0[3] >> 24) & 255, (k0[3] >> 16) & 255, (k0[3] >> 8) & 255, k0[3] & 255]
    inv = INV_SBOX
    # InvShiftRows + InvSubBytes：行 r 右移 r 列 → 输出列 c 的第 r 行取输入列 (c-r)%4
    return bytes(inv[b[r + 4 * ((c - r) % 4)]] ^ kb[r + 4 * c]
                 for c in range(4) for r in range(4))


def _unpad(data):
    if not data:
        return data
    pad = data[-1]
    return data[:-pad] if 1 <= pad <= 16 else data


def _b64(s):
    s = re.sub(r'[\r\n\t ]', '', str(s).strip('"'))
    try:
        return base64.b64decode(s)
    except Exception:
        return base64.b64decode(s + '=' * (-len(s) % 4))


def aes_ecb_decrypt(key, ct):
    dk = _dec_keys(key)
    n = len(ct) - (len(ct) % 16)
    out = b''.join(_aes_dec_block(ct[i:i + 16], dk) for i in range(0, n, 16))
    return _unpad(out)


def aes_cbc_decrypt(key, iv, ct):
    dk = _dec_keys(key)
    n = len(ct) - (len(ct) % 16)
    out = []
    prev = iv
    for i in range(0, n, 16):
        blk = ct[i:i + 16]
        dec = _aes_dec_block(blk, dk)
        out.append(bytes(a ^ b for a, b in zip(dec, prev)))
        prev = blk
    return _unpad(b''.join(out))


# ============================================================================
# 海报图片本地代理（补 Referer + CDN 缩略图 + LRU 缓存）
# ============================================================================
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36')
ORIGIN = 'https://mh.yichengwlkj.com'
_IMG_REFERER = ORIGIN + '/'
_IMG_THUMB_WEBP = '?imageMogr2/thumbnail/400x/strip/quality/70/format/webp'
_IMG_THUMB_JPG = '?imageMogr2/thumbnail/400x/strip/quality/70/format/jpg'
_IMG_CACHE = collections.OrderedDict()
_IMG_CACHE_LOCK = threading.Lock()
_IMG_CACHE_MAX = 300
_PX_LOCK = threading.Lock()
_PX_PORT = 0

try:
    from http.server import BaseHTTPRequestHandler as _BHR
    from socketserver import ThreadingTCPServer as _TTS
    _HAS_PX = True
except Exception:
    _BHR = object
    _TTS = None
    _HAS_PX = False


def _img_norm(url):
    u = str(url or '').strip()
    if not u:
        return ''
    if u.startswith('//'):
        u = 'https:' + u
    if u.startswith('http://'):
        u = 'https://' + u[7:]
    return u


def _img_fetch(url):
    """带 Referer 抓图；img.bwcgee.cn 优先要 CDN 缩略图（webp→jpg→原图）。"""
    hd = {
        'User-Agent': UA,
        'Referer': _IMG_REFERER,
        'Accept': 'image/avif,image/webp,image/apng,image/*,*/*;q=0.8',
    }
    cands = []
    if 'img.bwcgee.cn' in url and '?' not in url and 'imageMogr2' not in url:
        cands.append(url + _IMG_THUMB_WEBP)
        cands.append(url + _IMG_THUMB_JPG)
    if url not in cands:
        cands.append(url)
    last = None
    for u in cands:
        try:
            r = _OPENER.open(urllib.request.Request(u, headers=hd), timeout=10)
            data = r.read()
            ct = (r.headers.get('Content-Type') or '').split(';')[0].strip()
            if data and (ct.startswith('image/') or data[:3] == b'\xff\xd8\xff' or data[:4] == b'\x89PNG'
                         or data[:4] == b'RIFF'):
                return ct or 'image/jpeg', data
            last = RuntimeError('not image')
        except Exception as e:
            last = e
    if last:
        raise last
    raise RuntimeError('img empty')


def _img_cache_get(u):
    with _IMG_CACHE_LOCK:
        v = _IMG_CACHE.get(u)
        if v is not None:
            _IMG_CACHE.move_to_end(u)
        return v


def _img_cache_put(u, v):
    with _IMG_CACHE_LOCK:
        _IMG_CACHE[u] = v
        _IMG_CACHE.move_to_end(u)
        while len(_IMG_CACHE) > _IMG_CACHE_MAX:
            _IMG_CACHE.popitem(last=False)


def _px_handler():
    class _H(_BHR):
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):
            pass

        def do_GET(self):
            from urllib.parse import urlparse, parse_qs
            try:
                pr = urlparse(self.path)
                q = parse_qs(pr.query)
                if pr.path != '/i' or not q.get('u'):
                    body = b'rr img proxy'
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/plain')
                    self.send_header('Content-Length', str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                u = base64.urlsafe_b64decode(q['u'][0] + '=' * (-len(q['u'][0]) % 4)).decode('utf-8')
                hit = _img_cache_get(u)
                if hit is None:
                    try:
                        hit = _img_fetch(u)
                    except Exception:
                        hit = ('', b'')
                    if hit[1]:
                        _img_cache_put(u, hit)
                if not hit[1]:
                    self.send_response(302)
                    self.send_header('Location', u)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                    return
                ct, data = hit
                self.send_response(200)
                self.send_header('Content-Type', ct)
                self.send_header('Content-Length', str(len(data)))
                self.send_header('Cache-Control', 'public, max-age=604800')
                self.send_header('Access-Control-Allow-Origin', '*')
                self.end_headers()
                self.wfile.write(data)
            except Exception:
                try:
                    self.send_response(500)
                    self.send_header('Content-Length', '0')
                    self.end_headers()
                except Exception:
                    pass

    return _H


def _px_start():
    global _PX_PORT
    with _PX_LOCK:
        if _PX_PORT:
            return _PX_PORT
        if not _HAS_PX:
            return 0
        try:
            srv = _TTS(('127.0.0.1', 0), _px_handler())
            srv.daemon_threads = True
            srv.allow_reuse_address = True
            _PX_PORT = srv.server_address[1]
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        except Exception:
            _PX_PORT = 0
        return _PX_PORT


def _img_wrap(url):
    """海报 URL → 本地代理地址；起代理失败则退回原图 https 地址。"""
    u = _img_norm(url)
    if not u:
        return ''
    try:
        p = _px_start()
        if not p:
            return u
        key = base64.urlsafe_b64encode(u.encode('utf-8')).decode('ascii')
        return 'http://127.0.0.1:%d/i?u=%s' % (p, key)
    except Exception:
        return u


# ============================================================================
# 站点筛选表（2026-12-26 对照 https://mh.yichengwlkj.com/pc/sort 与
# /m-station/drama/get_drama_filter 实测校准；只保留后端真正生效的取值）
# ============================================================================
# 「即将上线」(season_new) 全是未开播剧（无正片集），2026-12-26 按用户要求下线
F_SORT = [('最热', 'hot'), ('最新', 'new'), ('好评', 'score'),
          ('讨论最多', 'discuss')]
F_AREA = [('全部', ''), ('美国', '美国'), ('英国', '英国'), ('韩国', '韩国'),
          ('日本', '日本'), ('泰国', '泰国'), ('中国大陆', '中国大陆'),
          ('中国香港', '中国香港'), ('中国台湾', '中国台湾'), ('其他', '其他')]
F_PLOT = [('全部', '')] + [(x, x) for x in (
    '剧情', '喜剧', '动作', '冒险', '爱情', '动画', '歌舞', '医疗', '科幻', '奇幻',
    '悬疑', '惊悚', '犯罪', '传记', '历史', '战争', '灾难', '美食', '真人秀', '脱口秀')]
F_YEAR = [('全部', ''), ('2026', '2026'), ('2025', '2025'), ('2024', '2024'),
          ('2023', '2023'), ('2022', '2022'), ('2021', '2021'),
          ('2011-2020', '2011-2020'), ('2000-2010', '2000-2010'),
          ('90年代', '90年代'), ('80年代', '80年代')]
# 官网标签里「外冷内热(14723)」「完美主义(15077)」实测返回 0 条（已失效），不放入筛选
F_LABEL = [('不限', ''), ('完结', 'serializedStatus1'), ('剧情', '2679'), ('奇幻', '2878'),
           ('漫改', '2498'), ('治愈', '2133'), ('喜剧', '2936'), ('豪门恩怨', '2670'),
           ('权谋', '2615'), ('娱乐圈', '2581')]
# 2026-12-26 逐 (dramaType × 标签) 实测：标签落到具体类型时大量组合 0 条（电影没有「完结」、
# 综艺没有「悬疑」类标签…），按类型裁出真正有结果的标签，避免点了空白页
F_LABEL_MOVIE = [('不限', ''), ('剧情', '2679'), ('奇幻', '2878'), ('漫改', '2498'),
                 ('治愈', '2133'), ('喜剧', '2936'), ('权谋', '2615')]
F_LABEL_PLAYLET = [('不限', ''), ('完结', 'serializedStatus1'), ('奇幻', '2878'),
                   ('豪门恩怨', '2670'), ('权谋', '2615')]
F_LABEL_COMIC = [('不限', ''), ('完结', 'serializedStatus1'), ('奇幻', '2878'),
                 ('喜剧', '2936'), ('漫改', '2498'), ('剧情', '2679')]
F_LABEL_VARIETY = [('不限', ''), ('完结', 'serializedStatus1'), ('治愈', '2133'),
                   ('娱乐圈', '2581')]
F_LABEL_DOC = [('不限', ''), ('完结', 'serializedStatus1'), ('剧情', '2679'),
               ('娱乐圈', '2581')]
LABEL_BY_TYPE = {
    'TV': F_LABEL, 'MOVIE': F_LABEL_MOVIE, 'PLAYLET': F_LABEL_PLAYLET,
    'COMIC': F_LABEL_COMIC, 'VARIETY': F_LABEL_VARIETY, 'DOCUMENTARY': F_LABEL_DOC,
}
F_DRAMA = [('全部', ''), ('电视剧', 'TV'), ('电影', 'MOVIE'), ('短剧', 'PLAYLET'),
           ('动漫', 'COMIC'), ('综艺', 'VARIETY'), ('纪录片', 'DOCUMENTARY')]
# 「期待榜·全部」(topId=254) 即即将上线榜，2026-12-26 按用户要求下线
F_TOP = [('热播榜·全部', '9'), ('热播榜·电影', '13'), ('热播榜·美剧', '16'),
         ('热播榜·韩剧', '12'), ('热播榜·日剧', '11'), ('热播榜·英剧', '15'),
         ('热播榜·泰剧', '14'), ('热搜榜·全部', '156'), ('飙升榜·全部', '213'),
         ('经典榜·全部', '278')]

_CONN_LOCK = threading.Lock()


class Spider(BaseSpider):
    SIGN_SECRET = "ES513W0B1CsdUrR13Qk5EgDAKPeeKZY"
    RESP_AES_KEY = b"3b744389882a4067"
    PLAY_URL_IV = b"b1da7878016e4e2b"
    API_BASES = ("https://api.yichengwlkj.com", "https://api.rrmj.plus")
    ORIGIN = ORIGIN
    UA = UA
    CLIENT_TYPE = "web_pc"
    CLIENT_VERSION = "1.0.0"
    # VIP / 高清线路由服务端按账号 token 鉴权；填入自己账号的 token 即自动解锁
    # （也可在 TVBox 源配置的 extend 中写 token=xxx 或 {"token":"xxx"}）
    USER_TOKEN = ""
    ROWS = 48
    CACHE_TTL = 45

    # (tid, name, mode, dramaType, baseArea)
    CHANNELS = [
        ("index", "精选", "page", "", ""),
        ("tv", "电视剧", "filter", "TV", ""),
        ("movie", "电影", "filter", "MOVIE", ""),
        ("us", "美剧", "filter", "TV", "美国"),
        ("kr", "韩剧", "filter", "TV", "韩国"),
        ("jp", "日剧", "filter", "TV", "日本"),
        ("uk", "英剧", "filter", "TV", "英国"),
        ("playlet", "短剧", "filter", "PLAYLET", ""),
        ("anime", "动漫", "filter", "COMIC", ""),
        ("variety", "综艺", "filter", "VARIETY", ""),
        ("documentary", "纪录片", "filter", "DOCUMENTARY", ""),
        ("filter", "片库", "filter", "", ""),
        ("rank", "榜单", "rank", "", ""),
    ]
    CH_META = dict((c[0], c) for c in CHANNELS)

    def __init__(self):
        super().__init__()
        self.device_id = str(uuid.uuid4()).upper()
        self.token = self.USER_TOKEN
        self.clock_offset = 0
        self.clock_synced_at = 0
        self.next_play_at = 0
        self._lock = threading.Lock()
        self._search_cursors = {}
        self._cache = {}
        self._conns = {}

    def init(self, extend=""):
        super().init(extend)
        ext = self._str(extend).strip()
        if ext:
            tok = ''
            if ext.startswith('{'):
                try:
                    tok = self._str(json.loads(ext).get('token'))
                except Exception:
                    tok = ''
            elif 'token=' in ext:
                for part in ext.replace('&', ';').split(';'):
                    if part.strip().startswith('token='):
                        tok = part.strip().split('=', 1)[1].strip()
                        break
            if tok:
                self.token = tok

    # ---------- 底层签名请求（http.client 长连接复用 + 响应缓存） ----------
    def _ts(self):
        now = time.time()
        if self.clock_synced_at and now - self.clock_synced_at < 300:
            return int(now * 1000) + self.clock_offset
        return int(now * 1000)

    def _wait_play_slot(self, pace):
        if not pace:
            return
        with self._lock:
            now = time.time()
            if now < self.next_play_at:
                wait = self.next_play_at - now
                self.next_play_at += 0.9
            else:
                wait = 0
                self.next_play_at = now + 0.9
        if wait > 0:
            time.sleep(wait)

    def _conn(self, base):
        scheme, rest = base.split('://', 1)
        host = rest.split('/', 1)[0]
        key = (scheme, host)
        with _CONN_LOCK:
            conn = self._conns.get(key)
            if conn is None:
                if scheme == 'https':
                    conn = http.client.HTTPSConnection(host, timeout=15, context=_SSL_CTX)
                else:
                    conn = http.client.HTTPConnection(host, timeout=15)
                self._conns[key] = conn
            return key, conn

    def _drop_conn(self, key):
        with _CONN_LOCK:
            conn = self._conns.pop(key, None)
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass

    def _raw(self, base, path, qs, method, body, headers):
        url_path = path + (('?' + qs) if qs else '')
        data = None
        if body is not None:
            data = json.dumps(body, separators=(',', ':')).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        last_err = None
        for _ in range(2):
            key, conn = self._conn(base)
            try:
                with _CONN_LOCK:
                    conn.request(method, url_path, body=data, headers=headers)
                    r = conn.getresponse()
                    raw = r.read()
                    code = r.status
                    hd = {}
                    for k, v in r.getheaders():
                        hd[k] = v
                    for k, v in list(hd.items()):
                        hd[k.lower()] = v
                return code, raw, hd
            except Exception as e:
                last_err = e
                self._drop_conn(key)
        return 0, b'', {'__err__': last_err}

    @staticmethod
    def _cache_key(path, query, method, body):
        return (path, method, tuple(sorted((query or {}).items())),
                json.dumps(body, sort_keys=True, ensure_ascii=False) if body is not None else '')

    def _request(self, path, query=None, method='GET', body=None, pace=False, ttl=0):
        ckey = None
        if ttl and not pace:
            ckey = self._cache_key(path, query, method, body)
            hit = self._cache.get(ckey)
            if hit and hit[0] > time.time():
                return hit[1]
        self._wait_play_slot(pace)
        qs = urllib.parse.urlencode(sorted((query or {}).items()))
        sign_path = path + (('?' + qs) if qs else '')
        method = method.upper()
        last_err = None
        for base_idx, base in enumerate(self.API_BASES):
            for attempt in range(2):
                ts = str(self._ts())
                msg = '%s\naliId:%s\nct:%s\ncv:%s\nt:%s\n%s' % (
                    method, self.device_id, self.CLIENT_TYPE, self.CLIENT_VERSION, ts, sign_path)
                sig = base64.b64encode(hmac.new(
                    self.SIGN_SECRET.encode('utf-8'), msg.encode('utf-8'), hashlib.sha256).digest()).decode('ascii')
                headers = {
                    'Accept': 'application/json, text/plain, */*',
                    'User-Agent': self.UA,
                    'Origin': self.ORIGIN,
                    'Referer': self.ORIGIN + '/',
                    'clientType': self.CLIENT_TYPE,
                    'ct': self.CLIENT_TYPE,
                    'clientVersion': self.CLIENT_VERSION,
                    'cv': self.CLIENT_VERSION,
                    'deviceId': self.device_id,
                    'umid': self.device_id,
                    'aliId': self.device_id,
                    'uet': '9',
                    'token': self.token,
                    't': ts,
                    'x-ca-sign': sig,
                }
                code, raw, rheaders = self._raw(base, path, qs, method, body, headers)
                srv = rheaders.get('servertimestamp') or rheaders.get('ServerTimestamp')
                if srv and str(srv).isdigit():
                    self.clock_offset = int(srv) - int(time.time() * 1000)
                    self.clock_synced_at = time.time()
                if code == 429 and attempt == 0:
                    time.sleep(1.2)
                    continue
                if code == 429:
                    raise RuntimeError('人人接口限流 (429)')
                if code >= 500 or (code != 200 and base_idx + 1 < len(self.API_BASES)):
                    last_err = RuntimeError('人人 HTTP %s' % code)
                    break
                if code != 200:
                    raise RuntimeError('人人 HTTP %s' % code)
                try:
                    text = raw.decode('utf-8', 'replace').strip()
                    if text.startswith('{') or text.startswith('['):
                        env = json.loads(text)
                    else:
                        plain = aes_ecb_decrypt(self.RESP_AES_KEY, _b64(text))
                        env = json.loads(plain.decode('utf-8', 'replace'))
                    ec = str(env.get('code') or '')
                    if ec and ec not in ('0000', '00000'):
                        raise RuntimeError('人人(%s): %s' % (ec, env.get('msg') or ''))
                    if ckey:
                        if len(self._cache) > 96:
                            self._cache.clear()
                        self._cache[ckey] = (time.time() + ttl, env)
                    return env
                except ValueError:
                    raise RuntimeError('人人响应解析失败')
            if last_err and base_idx + 1 < len(self.API_BASES):
                continue
            if last_err:
                raise last_err
        raise RuntimeError('人人接口不可用')

    @staticmethod
    def _str(v):
        if v is None:
            return ''
        if isinstance(v, bool):
            return 'true' if v else 'false'
        return str(v).strip()

    # ---------- 卡片 ----------
    @classmethod
    def _card(cls, d):
        if not isinstance(d, dict):
            return None
        vid = cls._str(d.get('dramaId') or d.get('id'))
        title = re.sub(r'<[^>]+>', '', cls._str(d.get('title') or d.get('name')))
        if not vid or not title:
            return None
        cover = _img_wrap(d.get('coverUrl') or d.get('cover3Url') or d.get('cover')
                          or d.get('verticalUrl') or d.get('cover3'))
        tags = d.get('tag_special') or d.get('normalTagList') or d.get('plotTypeList') or []
        if isinstance(tags, list):
            tags = [cls._str(t.get('name')) if isinstance(t, dict) else cls._str(t) for t in tags]
        else:
            tags = []
        type_name = cls._str(d.get('dramaType') or d.get('classify')) or '影视'
        return {
            'vod_id': vid,
            'vod_name': title,
            'vod_sub': re.sub(r'<[^>]+>', '', cls._str(d.get('subtitle'))),
            'vod_pic': cover,
            'vod_year': cls._str(d.get('year')),
            'vod_area': cls._str(d.get('area')),
            'vod_score': cls._str(d.get('score')),
            'vod_remarks': cls._str(d.get('cornerMark')) or cls._str(d.get('subtitle')),
            'type_name': type_name,
            'vod_tag': ','.join([x for x in tags if x][:6]),
            'vod_content': re.sub(r'<[^>]+>', '', cls._str(
                d.get('brief') or d.get('description') or d.get('shortDesc') or d.get('sortDesc'))),
            'vod_actor': cls._str(d.get('actor')),
            'vod_director': cls._str(d.get('director')),
        }

    @staticmethod
    def _clean_card(c):
        """卡片列表不预置线路名，避免与选集列表长度不一致。"""
        c.pop('vod_play_from', None)
        return c

    @classmethod
    def _is_upcoming_group(cls, it):
        """首页排行榜内的「期待榜」分组（即将上线，全部无正片集）"""
        if not isinstance(it, dict):
            return False
        if cls._str(it.get('seriesName')) == '期待榜':
            return True
        if cls._str(it.get('seriesId')) == '254':
            return True
        return 'seriesId=254' in cls._str(it.get('targetId'))

    def _expectation_ids(self):
        """期待榜全量 id（topId=254 共 50 条，含年份标注为当年的未开播剧），1h 内存缓存"""
        now = time.time()
        hit = getattr(self, '_expect_cache', None)
        if hit and now - hit[0] < 3600:
            return hit[1]
        ids = set()
        try:
            env = self._request('/m-station/top/drama/list',
                                {'topId': '254', 'pageNum': '1', 'pageSize': '50'},
                                ttl=3600)
            for r in ((env.get('data') or {}).get('content') or []):
                vid = self._str(r.get('dramaId') or r.get('id'))
                if vid:
                    ids.add(vid)
        except Exception:
            pass
        self._expect_cache = (now, ids)
        return ids

    def _is_upcoming(self, d, check_expect=False):
        """未开播/即将上线条目：年份大于今年；搜索场景再核对期待榜 id（部分当年标注）"""
        if not isinstance(d, dict):
            return False
        y = self._str(d.get('year'))
        if y.isdigit() and int(y) > time.localtime().tm_year:
            return True
        if check_expect:
            vid = self._str(d.get('dramaId') or d.get('id'))
            if vid and vid in self._expectation_ids():
                return True
        return False

    def _sections(self, data):
        out, seen = [], set()
        for s in (data.get('sections') or []):
            if not isinstance(s, dict):
                continue
            st = self._str(s.get('sectionType'))
            if st in ('INFO_FLOW', 'PLAYLET_INFO_FLOW'):
                continue
            raw_list = []
            for item in (s.get('sectionContents') or []):
                if isinstance(item, dict) and item.get('series'):
                    if self._is_upcoming_group(item):
                        continue        # 期待榜（即将上线）整组跳过，海报与内容一并去掉
                    raw_list.extend(item['series'])
                elif isinstance(item, dict):
                    raw_list.append(item)
            raw_list.extend(s.get('content') or [])
            raw_list.extend(s.get('dramaList') or [])
            for r in raw_list:
                if self._is_upcoming(r):
                    continue
                c = self._card(r)
                if c and c['vod_id'] not in seen:
                    seen.add(c['vod_id'])
                    out.append(self._clean_card(c))
        return out

    # ---------- 筛选表（按 tid 分组，TVBox filters 契约） ----------
    @staticmethod
    def _mk_filter(key, name, pairs):
        return {'key': key, 'name': name, 'init': pairs[0][0],
                'value': [{'n': n, 'v': v} for n, v in pairs]}

    @classmethod
    def _tab_filters(cls, tid):
        meta = cls.CH_META.get(tid)
        if not meta:
            meta = ('filter', '片库', 'filter', '', '')
        mode, dtype, barea = meta[2], meta[3], meta[4]
        if mode == 'rank':
            return [cls._mk_filter('topId', '榜单', F_TOP)]
        items = []
        if tid == 'filter':
            items.append(cls._mk_filter('dramaType', '分类', F_DRAMA))
        items.append(cls._mk_filter('sort', '排序', F_SORT))
        # 地区固定频道（美剧/韩剧/日剧/英剧）与短剧不重复给地区筛选，避免 tab 语义打架
        if not barea and tid != 'playlet':
            items.append(cls._mk_filter('area', '地区', F_AREA))
        items.append(cls._mk_filter('plotType', '类型', F_PLOT))
        items.append(cls._mk_filter('year', '年份', F_YEAR))
        labels = LABEL_BY_TYPE.get(dtype or '', F_LABEL)
        items.append(cls._mk_filter('contentLabel', '标签', labels))
        return items

    @classmethod
    def _pick(cls, ext, key):
        v = cls._str(ext.get(key))
        if v in ('全部', '不限', '地区', '类型', '年份', '分类', '默认', '全部地区', '片库'):
            return ''
        return v

    @classmethod
    def _has_filter(cls, ext):
        if not isinstance(ext, dict):
            return False
        if cls._pick(ext, 'sort') not in ('', 'hot'):
            return True
        for k in ('area', 'plotType', 'year', 'contentLabel', 'dramaType', 'topId'):
            if cls._pick(ext, k):
                return True
        return False

    # ---------- TVBox 入口 ----------
    def homeContent(self, filter):
        classes = [{'type_id': c[0], 'type_name': c[1]} for c in self.CHANNELS]
        filters = dict((c[0], self._tab_filters(c[0])) for c in self.CHANNELS)
        try:
            vlist, _ = self._page_index(1)
        except Exception:
            vlist = []
        return {'class': classes, 'filters': filters, 'list': vlist}

    def homeVideoContent(self):
        try:
            vlist, _ = self._page_index(1)
            return {'list': vlist}
        except Exception:
            return {'list': []}

    def _page_index(self, pg):
        env = self._request('/m-station/app/page',
                            {'position': 'CHANNEL_INDEX', 'pageNum': str(pg), 'personalRecommend': '0'},
                            ttl=self.CACHE_TTL)
        data = env.get('data') or {}
        return self._sections(data), bool(data.get('isEnd'))

    def categoryContent(self, tid, pg, filter, extend):
        tid = self._str(tid) or 'filter'
        extend = extend if isinstance(extend, dict) else {}
        pg = max(1, int(pg or 1))
        if tid not in self.CH_META:
            tid = 'filter'
        mode = self.CH_META[tid][2]
        if mode == 'rank':
            top = self._pick(extend, 'topId') or '9'
            if top not in tuple(v for _n, v in F_TOP):
                top = '9'      # 已下线的期待榜(254)等旧筛选值回落到热播榜
            env = self._request('/m-station/top/drama/list',
                                {'topId': top, 'pageNum': str(pg), 'pageSize': str(self.ROWS)},
                                ttl=self.CACHE_TTL)
            data = env.get('data') or {}
            vlist, seen = [], set()
            for r in (data.get('content') or []):
                if self._is_upcoming(r):
                    continue
                c = self._card(r)
                if c and c['vod_id'] not in seen:
                    seen.add(c['vod_id'])
                    vlist.append(self._clean_card(c))
            total = int(data.get('total') or 0)
            pc = (total + self.ROWS - 1) // self.ROWS if total else (pg + 1 if len(vlist) >= self.ROWS else pg)
            return {'list': vlist, 'page': pg, 'pagecount': max(1, pc), 'limit': self.ROWS, 'total': total}
        if tid == 'index' and not self._has_filter(extend):
            vlist, is_end = self._page_index(pg)
            return {'list': vlist, 'page': pg, 'pagecount': pg if is_end else pg + 1,
                    'limit': len(vlist), 'total': 0}
        meta = self.CH_META[tid]
        base_type, base_area = meta[3], meta[4]
        sort = self._pick(extend, 'sort') or 'hot'
        if sort not in tuple(v for _n, v in F_SORT):
            sort = 'hot'       # 已下线的 season_new 等旧筛选值回落最热
        body = {
            'area': self._pick(extend, 'area') or base_area,
            'sort': sort,
            'year': self._pick(extend, 'year'),
            'dramaType': (self._pick(extend, 'dramaType') if tid == 'filter' else '') or base_type,
            'plotType': self._pick(extend, 'plotType'),
            'contentLabel': self._pick(extend, 'contentLabel'),
            'page': pg,
            'rows': self.ROWS,
        }
        env = self._request('/m-station/drama/drama_filter_search', method='POST', body=body,
                            ttl=self.CACHE_TTL)
        vlist, seen = [], set()
        for r in (env.get('data') or []):
            if self._is_upcoming(r):
                continue
            c = self._card(r)
            if c and c['vod_id'] not in seen:
                seen.add(c['vod_id'])
                vlist.append(self._clean_card(c))
        total = int(env.get('recordsTotal') or 0)
        if total:
            pc = (total + self.ROWS - 1) // self.ROWS
        else:
            pc = pg + 1 if len(vlist) >= self.ROWS else pg
        return {'list': vlist, 'page': pg, 'pagecount': max(1, pc), 'limit': self.ROWS, 'total': total}

    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        key = self._str(key)
        q = {'keywords': key, 'size': '30', 'order': 'match', 'isExecuteVipActivity': 'true'}
        if pg > 1:
            cur = self._search_cursors.get((key, pg - 1))
            if not cur:
                return {'list': [], 'page': pg, 'pagecount': pg, 'limit': 30, 'total': 0}
            q['search_after'] = cur
        env = self._request('/m-station/search/drama', q, ttl=self.CACHE_TTL)
        data = env.get('data') or {}
        vlist, seen = [], set()
        nxt = ''
        for r in (data.get('searchDramaList') or []):
            if self._is_upcoming(r, check_expect=True):
                continue
            c = self._card(r)
            if c and c['vod_id'] not in seen:
                seen.add(c['vod_id'])
                vlist.append(self._clean_card(c))
            if r.get('search_after'):
                nxt = self._str(r['search_after'])
        if nxt:
            self._search_cursors[(key, pg)] = nxt
        return {'list': vlist, 'page': pg, 'pagecount': pg + 1 if nxt else pg,
                'limit': 30, 'total': 0}

    def _decrypt_url(self, raw, sign):
        raw = self._str(raw)
        if not raw:
            return ''
        if raw.startswith('http://') or raw.startswith('https://'):
            return raw
        sign = self._str(sign)
        if len(sign) < 20:
            return ''
        try:
            return aes_cbc_decrypt(sign[4:20].encode('utf-8'), self.PLAY_URL_IV, _b64(raw)).decode('utf-8')
        except Exception:
            return ''

    def detailContent(self, ids):
        if not ids:
            return {'list': []}
        vid = self._str(ids[0]).split('|')[0].split('/')[-1]
        try:
            env = self._request('/m-station/drama/page', {
                'dramaId': vid, 'hsdrOpen': '0', 'isAgeLimit': '0',
                'hevcOpen': '0', 'quality': 'AI4K', 'tria4k': '0', 'retryFlag': '3',
            }, pace=True)
        except Exception:
            return {'list': []}
        data = env.get('data') or {}
        info = data.get('dramaInfo') or {}
        card = self._card(info) or {'vod_id': vid, 'vod_name': '', 'vod_pic': '', 'type_name': '影视'}
        eps = data.get('episodeList') or []
        wi = data.get('watchInfo') or {}
        sign = self._str(data.get('newSign')) or self._str(wi.get('newSign'))
        if not eps:
            # 网页受限剧集（playRestricted=3）无正片集，回退预告片，避免详情页空白
            trs = data.get('trailerList') or []
            urls = []
            for i, tr in enumerate(trs):
                u = self._decrypt_url(tr.get('url') or tr.get('playUrl') or tr.get('videoPlayLink'), sign)
                if u:
                    label = self._str(tr.get('title')) or self._str(tr.get('name')) or ('预告%d' % (i + 1))
                    urls.append('%s$%s' % (label, u))
            if not urls:
                return {'list': []}
            card['vod_play_from'] = '预告'
            card['vod_play_url'] = '#'.join(urls)
            return {'list': [card]}
        quals = wi.get('sortedItems') or data.get('sortedItems') or []
        playable = [self._str(q.get('qualityCode')) for q in quals
                    if q.get('canPlay') and self._str(q.get('qualityCode'))]
        if not playable:
            playable = ['SD']
        from_names, from_urls = [], []
        for qc in playable:
            qname = ''
            for q in quals:
                if self._str(q.get('qualityCode')) == qc:
                    qname = self._str(q.get('qualityDescription'))
                    break
            from_names.append(qname or qc)
            urls = []
            for i, ep in enumerate(eps):
                sid = self._str(ep.get('sid') or ep.get('id'))
                if not sid:
                    continue
                label = self._str(ep.get('title')) or self._str(ep.get('text')) or ('第%d集' % (i + 1))
                if not self.token and self._str(ep.get('feeMode')) == 'vip' and data.get('fiveMinutePlayInfo'):
                    label += '·试看5分钟'
                urls.append('%s$%s|%s|%s' % (label, vid, sid, qc))
            from_urls.append('#'.join(urls))
        card['vod_play_from'] = '$$$'.join(from_names)
        card['vod_play_url'] = '$$$'.join(from_urls)
        return {'list': [card]}

    def playerContent(self, flag, id, vipFlags=None):
        raw = self._str(id)
        if '|' not in raw:
            u = self._decrypt_url(raw, '')
            return {'parse': 0, 'url': u, 'header': {'Referer': self.ORIGIN + '/', 'User-Agent': self.UA},
                    'type': 'm3u8' if '.m3u8' in u.split('?')[0] else 'mp4'} if u else {'parse': 0, 'url': '', 'header': {}}
        parts = raw.split('|')
        if len(parts) < 3:
            return {'parse': 0, 'url': '', 'header': {}}
        vid, sid, quality = parts[0], parts[1], parts[2]
        try:
            env = self._request('/m-station/drama/play', {
                'dramaId': vid, 'episodeSid': sid, 'quality': quality,
                'hsdrOpen': '0', 'hevcOpen': '0', 'tria4k': '0', 'retryFlag': '3',
            }, pace=True)
        except Exception:
            return {'parse': 0, 'url': '', 'header': {}}
        data = env.get('data') or {}
        m3u8 = data.get('m3u8') or {}
        raw_url = self._str(m3u8.get('url'))
        sign = self._str(data.get('newSign'))
        if not raw_url:
            return {'parse': 0, 'url': '', 'header': {}}
        if raw_url.startswith('http://') or raw_url.startswith('https://'):
            url = raw_url
        else:
            if len(sign) < 20:
                return {'parse': 0, 'url': '', 'header': {}}
            try:
                url = aes_cbc_decrypt(sign[4:20].encode('utf-8'), self.PLAY_URL_IV, _b64(raw_url)).decode('utf-8')
            except Exception:
                return {'parse': 0, 'url': '', 'header': {}}
        return {
            'parse': 0,
            'url': url,
            'header': {'Referer': self.ORIGIN + '/', 'User-Agent': self.UA},
            'type': 'm3u8' if '.m3u8' in url.split('?')[0] else 'mp4',
        }

    def getName(self):
        return '人人视频'

    def localProxy(self, param):
        return None

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        try:
            for k in list(self._conns.keys()):
                self._drop_conn(k)
        except Exception:
            pass
