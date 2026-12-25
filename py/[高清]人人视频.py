# -*- coding: utf-8 -*-
# 人人视频 - TVBox / 追剧影视 通用 Python 爬虫
# 来源：https://github.com/margbug01/MyDouyin @main (internal/rr + guides/youtube-renren.md)
# 站点：https://mh.yichengwlkj.com，API：https://api.yichengwlkj.com（备 https://api.rrmj.plus）
# 接口：/m-station/*，HMAC-SHA256(x-ca-sign) 签名 + AES-128-ECB 响应解密 + AES-128-CBC 播放地址解密
# 2026-12-26 实测打通：category / page / filter / search / drama/page / drama/play / 媒体直链
import sys
import re
import json
import time
import hmac
import base64
import hashlib
import threading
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
# 纯 Python AES-128（SBOX/密钥扩展/解密块取自本地 [4K]咕噜咕噜.py，零第三方依赖）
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


def _key_expansion(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [SBOX[x] for x in t]
            t[0] ^= RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [SBOX[x] for x in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [w[4 * i] + w[4 * i + 1] + w[4 * i + 2] + w[4 * i + 3] for i in range(nr + 1)], nr


def _aes_dec_block(block, rk, nr):
    s = [block[i] ^ rk[nr][i] for i in range(16)]
    for rnd in range(nr - 1, 0, -1):
        s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
        s = [INV_SBOX[x] for x in s]
        s = [s[i] ^ rk[rnd][i] for i in range(16)]
        out = s[:]
        for c in range(4):
            a = [s[r + 4 * c] for r in range(4)]
            out[0 + 4 * c] = _gmul(a[0], 14) ^ _gmul(a[1], 11) ^ _gmul(a[2], 13) ^ _gmul(a[3], 9)
            out[1 + 4 * c] = _gmul(a[0], 9) ^ _gmul(a[1], 14) ^ _gmul(a[2], 11) ^ _gmul(a[3], 13)
            out[2 + 4 * c] = _gmul(a[0], 13) ^ _gmul(a[1], 9) ^ _gmul(a[2], 14) ^ _gmul(a[3], 11)
            out[3 + 4 * c] = _gmul(a[0], 11) ^ _gmul(a[1], 13) ^ _gmul(a[2], 9) ^ _gmul(a[3], 14)
        s = out
    s = [s[r + 4 * ((c - r) % 4)] for c in range(4) for r in range(4)]
    s = [INV_SBOX[x] for x in s]
    return bytes(s[i] ^ rk[0][i] for i in range(16))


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
    rk, nr = _key_expansion(key)
    out = b''.join(_aes_dec_block(ct[i:i + 16], rk, nr) for i in range(0, len(ct), 16))
    return _unpad(out)


def aes_cbc_decrypt(key, iv, ct):
    rk, nr = _key_expansion(key)
    out, prev = b'', iv
    for i in range(0, len(ct), 16):
        blk = ct[i:i + 16]
        dec = _aes_dec_block(blk, rk, nr)
        out += bytes(a ^ b for a, b in zip(dec, prev))
        prev = blk
    return _unpad(out)


class Spider(BaseSpider):
    SIGN_SECRET = "ES513W0B1CsdUrR13Qk5EgDAKPeeKZY"
    RESP_AES_KEY = b"3b744389882a4067"
    PLAY_URL_IV = b"b1da7878016e4e2b"
    API_BASES = ("https://api.yichengwlkj.com", "https://api.rrmj.plus")
    ORIGIN = "https://mh.yichengwlkj.com"
    UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
          "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
    CLIENT_TYPE = "web_pc"
    CLIENT_VERSION = "1.0.0"
    # VIP / 高清线路由服务端按账号 token 鉴权；填入自己账号的 token 即自动解锁
    # （也可在 TVBox 源配置的 extend 中写 token=xxx 或 {"token":"xxx"}）
    USER_TOKEN = ""

    # 与官方 /m-station/app/category 一致（2026-12-26 实测）
    CHANNELS = [
        ("index", "精选", "CHANNEL_INDEX"),
        ("movie", "电影", "CHANNEL_MOVIE"),
        ("us", "美剧", "CHANNEL_USK"),
        ("kr", "韩剧", "CHANNEL_KR"),
        ("playlet", "短剧", "CHANNEL_PLAYLET"),
        ("jp", "日剧", "CHANNEL_JP"),
        ("uk", "英剧", "CHANNEL_UK"),
    ]
    POS_BY_TID = dict((tid, pos) for tid, _, pos in CHANNELS)
    DEFAULT_FILTERS = {
        "dramaType": [("全部", ""), ("电视剧", "TV"), ("电影", "MOVIE"), ("短剧", "PLAYLET"), ("动漫", "COMIC"), ("综艺", "VARIETY")],
        "area": [("全部地区", ""), ("中国大陆", "中国大陆"), ("美国", "美国"), ("韩国", "韩国"), ("日本", "日本"), ("英国", "英国"), ("泰国", "泰国")],
        "year": [("全部年份", ""), ("2026", "2026"), ("2025", "2025"), ("2024", "2024"), ("2023", "2023"), ("2022", "2022")],
        "sort": [("最热", "hot"), ("最新", "new"), ("讨论最多", "discuss")],
    }
    FILTER_LABELS = {
        "dramaType": "类型", "area": "地区", "plotType": "剧情", "year": "年代",
        "sort": "排序", "contentLabel": "标签", "audience": "偏好",
        "eraBackground": "背景", "theme": "主题",
    }

    def __init__(self):
        super().__init__()
        self.device_id = str(uuid.uuid4()).upper()
        self.token = self.USER_TOKEN
        self.clock_offset = 0
        self.clock_synced_at = 0
        self.next_play_at = 0
        self._lock = threading.Lock()
        self._filters = None
        self._search_cursors = {}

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

    # ---------- 底层签名请求 ----------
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

    def _raw(self, base, path, qs, method, body, headers):
        url = base + path + (('?' + qs) if qs else '')
        data = None
        if body is not None:
            data = json.dumps(body, separators=(',', ':')).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, headers=headers, data=data, method=method)
        try:
            r = _OPENER.open(req, timeout=20)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)
        return r.status, r.read(), dict(r.headers)

    def _request(self, path, query=None, method='GET', body=None, pace=False):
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

    @classmethod
    def _img(cls, url):
        u = cls._str(url)
        if u.startswith('//'):
            u = 'https:' + u
        if u.startswith('http://img.bwcgee.cn'):
            u = 'https://' + u[7:]
        return u

    @classmethod
    def _card(cls, d):
        if not isinstance(d, dict):
            return None
        vid = cls._str(d.get('dramaId') or d.get('id'))
        title = re.sub(r'<[^>]+>', '', cls._str(d.get('title') or d.get('name')))
        if not vid or not title:
            return None
        cover = cls._img(d.get('coverUrl') or d.get('cover3Url') or d.get('cover') or d.get('verticalUrl') or d.get('cover3'))
        types = d.get('plotTypeList') or []
        tags = d.get('tag_special') or d.get('normalTagList') or []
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
            'vod_tag': ','.join([x for x in tags if x]),
            'vod_content': re.sub(r'<[^>]+>', '', cls._str(d.get('brief') or d.get('description') or d.get('shortDesc'))),
            'vod_actor': cls._str(d.get('actor')),
            'vod_director': cls._str(d.get('director')),
        }

    @staticmethod
    def _clean_card(c):
        """卡片列表不预置线路名，避免与选集列表长度不一致。"""
        c.pop('vod_play_from', None)
        return c

    @classmethod
    def _sections(cls, data):
        out, seen = [], set()
        for s in (data.get('sections') or []):
            if not isinstance(s, dict):
                continue
            st = cls._str(s.get('sectionType'))
            if st in ('INFO_FLOW', 'PLAYLET_INFO_FLOW'):
                continue
            raw_list = []
            for item in (s.get('sectionContents') or []):
                if isinstance(item, dict) and item.get('series'):
                    raw_list.extend(item['series'])
                elif isinstance(item, dict):
                    raw_list.append(item)
            raw_list.extend(s.get('content') or [])
            raw_list.extend(s.get('dramaList') or [])
            for r in raw_list:
                c = cls._card(r)
                if c and c['vod_id'] not in seen:
                    seen.add(c['vod_id'])
                    out.append(cls._clean_card(c))
        return out

    def _load_filters(self):
        if self._filters is not None:
            return self._filters
        try:
            env = self._request('/m-station/drama/get_drama_filter')
            rows = []
            for r in (env.get('data') or []):
                ft = self._str(r.get('filterType'))
                if not ft:
                    continue
                opts = [(self._str(x.get('displayName')), self._str(x.get('value')))
                        for x in (r.get('dramaFilterItemList') or []) if x.get('displayName')]
                if opts:
                    rows.append((ft, opts))
            self._filters = rows or [(k, v) for k, v in self.DEFAULT_FILTERS.items()]
        except Exception:
            self._filters = [(k, v) for k, v in self.DEFAULT_FILTERS.items()]
        return self._filters

    def homeContent(self, filter):
        classes = [{'type_id': tid, 'type_name': name} for tid, name, _ in self.CHANNELS]
        classes.append({'type_id': 'filter', 'type_name': '片库'})
        classes.append({'type_id': 'rank', 'type_name': '榜单'})
        filters = {}
        for ft, opts in self._load_filters():
            if ft in self.FILTER_LABELS:
                filters[ft] = [{'n': n, 'v': v} for n, v in opts]
        for k, v in self.DEFAULT_FILTERS.items():
            filters.setdefault(k, [{'n': n, 'v': val} for n, val in v])
        try:
            env = self._request('/m-station/app/page',
                                {'position': 'CHANNEL_INDEX', 'pageNum': '1', 'personalRecommend': '0'})
            vlist = self._sections(env.get('data') or {})
        except Exception:
            vlist = []
        return {'class': classes, 'filters': filters, 'list': vlist}

    def homeVideoContent(self):
        try:
            env = self._request('/m-station/app/page',
                                {'position': 'CHANNEL_INDEX', 'pageNum': '1', 'personalRecommend': '0'})
            return {'list': self._sections(env.get('data') or {})}
        except Exception:
            return {'list': []}

    def categoryContent(self, tid, pg, filter, extend):
        extend = extend or {}
        pg = max(1, int(pg or 1))
        vlist = []
        if tid == 'filter' or any(extend.get(k) for k in self.DEFAULT_FILTERS):
            body = {
                'area': self._str(extend.get('area')),
                'sort': self._str(extend.get('sort')) or 'hot',
                'year': self._str(extend.get('year')),
                'dramaType': self._str(extend.get('dramaType')),
                'plotType': self._str(extend.get('plotType')),
                'contentLabel': self._str(extend.get('contentLabel')),
                'page': pg,
                'rows': 30,
            }
            env = self._request('/m-station/drama/drama_filter_search', method='POST', body=body)
            for r in (env.get('data') or []):
                c = self._card(r)
                if c:
                    vlist.append(self._clean_card(c))
            total = int(env.get('recordsTotal') or 0)
            return {'list': vlist, 'page': pg, 'pagecount': max(1, (total + 29) // 30) if total else pg + 1,
                    'limit': 30, 'total': total}
        if tid == 'rank':
            top_id = self._str(extend.get('topId')) or '9'
            env = self._request('/m-station/top/drama/list',
                                {'topId': top_id, 'pageNum': str(pg), 'pageSize': '30'})
            data = env.get('data') or {}
            for r in (data.get('content') or []):
                c = self._card(r)
                if c:
                    vlist.append(self._clean_card(c))
            total = int(data.get('total') or 0)
            return {'list': vlist, 'page': pg, 'pagecount': max(1, (total + 29) // 30) if total else pg + 1,
                    'limit': 30, 'total': total}
        pos = self.POS_BY_TID.get(tid, 'CHANNEL_INDEX')
        env = self._request('/m-station/app/page',
                            {'position': pos, 'pageNum': str(pg), 'personalRecommend': '0'})
        data = env.get('data') or {}
        vlist = self._sections(data)
        return {'list': vlist, 'page': pg,
                'pagecount': pg + 1 if not data.get('isEnd') else pg,
                'limit': len(vlist), 'total': 0}

    def searchContent(self, key, quick=False, pg=1):
        pg = max(1, int(pg or 1))
        q = {'keywords': key, 'size': '20', 'order': 'match', 'isExecuteVipActivity': 'true'}
        if pg > 1:
            cur = self._search_cursors.get((key, pg - 1))
            if not cur:
                return {'list': [], 'page': pg, 'pagecount': pg, 'limit': 20, 'total': 0}
            q['search_after'] = cur
        env = self._request('/m-station/search/drama', q)
        data = env.get('data') or {}
        vlist = []
        nxt = ''
        for r in (data.get('searchDramaList') or []):
            c = self._card(r)
            if c:
                vlist.append(self._clean_card(c))
            if r.get('search_after'):
                nxt = self._str(r['search_after'])
        if nxt:
            self._search_cursors[(key, pg)] = nxt
        return {'list': vlist, 'page': pg, 'pagecount': pg + 1 if nxt else pg,
                'limit': 20, 'total': 0}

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
        return '人人'

    def localProxy(self, param):
        return None

    def isVideoFormat(self, url):
        return False

    def manualVideoCheck(self):
        return False

    def destroy(self):
        pass
